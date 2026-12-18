"""Offline telemetry boundaries, independent of provider/CDN reachability."""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.errors import AppError
from app.main import create_app
from app.models import InternalCover
from app.parser.client import Deadline
from app.parser.providers import ProviderAdapter
from app.services import telemetry
from app.services.media_source import open_media_source
from app.services.media_tickets import MediaTickets
from app.services.parse_service import ParseService
from app.services.telemetry import Trace, current, emit, title_fragment
from tests.test_media_proxy import PNG, FakeHTTP, client_with, note, resolve, response, settings
from tests.test_parse_service import StaticDouyinAdapter


def events(caplog, event=None):
    values = [json.loads(r.getMessage()) for r in caplog.records if r.name == "parser_video"]
    return [v for v in values if event is None or v["event"] == event]


@pytest.fixture(autouse=True)
def capture(caplog):
    caplog.set_level(logging.INFO, logger="parser_video")


@pytest.mark.parametrize(
    "kind,reason,end",
    [("parse", "parse_total", 5), ("media", "first_response", 5), ("media", "media_total", 31)],
)
async def test_threshold_snapshot_once_late_close_and_success(caplog, kind, reason, end):
    now = [0.0]
    trace = Trace(settings(telemetry_sample_rate=0), kind, "caller", clock=lambda: now[0])
    async with trace:
        now[0] = end
        # Simulate delayed scheduling: close must do the first threshold check.
    assert len(events(caplog, "slow_snapshot")) == len(events(caplog, "slow_summary")) == 1
    assert reason in events(caplog, "slow_summary")[0]["reasons"]
    assert trace.watcher.done() and current.get() is None
    assert events(caplog, "slow_summary")[0]["outcome"] == "OK"


async def test_recovery_and_subsequent_reasons_do_not_repeat_snapshot(caplog):
    now = [0.0]
    trace = Trace(settings(telemetry_sample_rate=0), "media", "caller", clock=lambda: now[0])
    async with trace:
        now[0] = 6
        trace.observe()
        trace.start_sent = 6
        trace.read(b"first")
        now[0] = 17
        trace.observe()
        trace.sent(5)
        now[0] = 31
        trace.observe()
    assert len(events(caplog, "slow_snapshot")) == 1
    assert set(events(caplog, "slow_summary")[0]["reasons"]) == {
        "first_response",
        "no_progress",
        "media_total",
    }


async def test_head_and_fast_sample_zero(caplog):
    trace = Trace(settings(telemetry_sample_rate=0), "media", "caller")
    async with trace:
        trace.data["method"] = "HEAD"
        trace.start_sent = trace.clock()
    assert not events(caplog)
    assert "no_progress" not in trace.reasons


async def test_watch_runs_while_waiting_and_cancellation_propagates(caplog):
    observed = asyncio.Event()
    original = telemetry.emit

    def capture(value):
        original(value)
        if value["event"] == "slow_snapshot":
            observed.set()

    trace = Trace(settings(slow_parse_seconds=0.001, telemetry_sample_rate=0), "parse", "caller")

    async def run():
        async with trace:
            await asyncio.Event().wait()

    from unittest.mock import patch

    with patch.object(telemetry, "emit", capture):
        task = asyncio.create_task(run())
        await asyncio.wait_for(observed.wait(), 1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert trace.watcher.done()
    assert events(caplog, "slow_summary")[0]["outcome"] == "CANCELLED"


def test_title_safety_size_serialization_and_write_failure(monkeypatch, caplog):
    assert title_fragment(None) == ""
    title = title_fragment(
        "标题\n\x00\u202e https://secret.example/?sig=hidden xsec_token=private " + "中文😀" * 100
    )
    assert len(title.encode()) <= 160
    assert (
        "hidden" not in title
        and "private" not in title
        and "\n" not in title
        and "\u202e" not in title
    )
    emit(
        {
            "event": "slow_summary",
            "request_id": "caller",
            "title": title,
            "attempts": [{"huge": "😀" * 2000}],
            "outcome": "OK",
        }
    )
    line = caplog.records[-1].getMessage()
    assert len(line.encode()) <= 4096 and json.loads(line)["truncated"]

    def fail(*args, **kwargs):
        raise OSError("logging unavailable")

    monkeypatch.setattr(telemetry.logger, "info", fail)
    emit({"event": "slow_summary"})
    client, _, publication = client_with(FakeHTTP([response()]), telemetry_sample_rate=1)
    assert client.get(publication.note.images[0].url).status_code == 200


@pytest.mark.parametrize(
    "field,value",
    [("slow_parse_seconds", 0), ("slow_stall_seconds", float("nan")), ("telemetry_sample_rate", 2)],
)
def test_invalid_observation_configuration(field, value):
    with pytest.raises(RuntimeError):
        replace(Settings(api_key="test"), **{field: value})


def test_metadata_budget_atomic_aliases_and_reuse():
    config = settings()
    tickets = MediaTickets(config)
    original = note()
    original = replace(original, cover=InternalCover(original.images[0].url, None, None))
    a = tickets.publish(original, "douyin", metadata={"parse_request_id": "caller-a"})
    b = tickets.publish(original, "douyin", metadata={"parse_request_id": "caller-b"})
    record = resolve(tickets, a.note.images[0].url)
    assert record.roles == ("image:1", "cover")
    assert dict(record.metadata)["parse_request_id"] == "caller-a"
    assert resolve(tickets, b.note.images[0].url).metadata != record.metadata
    assert resolve(tickets, a.note.images[0].url) is record
    cost = tickets.bytes
    limited = MediaTickets(replace(config, media_ticket_max_bytes=cost // 2))
    with pytest.raises(AppError, match="MEDIA_TICKET_CAPACITY"):
        limited.publish(original, "douyin", metadata={"title": "x" * 1000})
    assert limited.bytes == 0 and limited.records == {}


async def test_shared_leader_cancel_follower_and_cache_identity(caplog):
    config = settings(telemetry_sample_rate=1)
    service = ParseService(config)
    gate = asyncio.Event()
    entered = asyncio.Event()

    class Adapter(StaticDouyinAdapter):
        async def parse(self, *args):
            entered.set()
            await gate.wait()
            return await super().parse(*args)

    adapter = Adapter()
    service.adapters["douyin"] = adapter
    traces = []

    async def caller(identity):
        async with Trace(config, "parse", identity) as trace:
            traces.append(trace)
            return await service.parse("synthetic", False, "test", platform="douyin")

    leader = asyncio.create_task(caller("first"))
    await entered.wait()
    follower = asyncio.create_task(caller("second"))
    while service.admission.waiting == 0:
        await asyncio.sleep(0)
    leader.cancel()
    with pytest.raises(asyncio.CancelledError):
        await leader
    gate.set()
    await follower
    await caller("cached")
    assert adapter.calls == 1 and not service._inflight
    assert traces[0].work is traces[1].work and traces[2].work is None
    assert traces[2].data["cache"] == "hit"
    assert {v["request_id"] for v in events(caplog, "slow_summary")} == {
        "first",
        "second",
        "cached",
    }


async def test_provider_attempts_and_probe_are_aggregated_without_work_events(monkeypatch, caplog):
    from app.parser import providers

    async def dns(*args):
        return ("8.8.8.8",)

    monkeypatch.setattr(providers, "resolve_public_addresses", dns)
    body = json.dumps({"code": 200, "data": {"url": "https://media.example/ambiguous"}}).encode()
    from tests.test_media_proxy import MP4

    http = FakeHTTP(
        [response(status=503), response(body, b"application/json"), response(MP4, b"video/mp4")]
    )
    trace = Trace(settings(telemetry_sample_rate=1), "parse", "caller")
    async with trace:
        await ProviderAdapter(settings(bugpk_api_key="synthetic"), "douyin", http).parse(
            "https://v.douyin.com/synthetic/", Deadline(5)
        )
    assert len(trace.attempts) == 2
    assert [entry["provider"] for entry in trace.attempts] == ["bugpk_svparse", "bugpk_svparse"]
    assert trace.attempts[0]["outcome"] == "PROVIDER_UNAVAILABLE"
    assert "media_probe" in trace.timings and "provider_read" in trace.timings
    assert len(events(caplog, "slow_summary")) == 1 and len(http.calls) == 3


@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_media_metrics_and_content_association(method, caplog):
    client, app, publication = client_with(FakeHTTP([response()]), telemetry_sample_rate=1)
    publication = app.state.media_tickets.publish(
        note(), "douyin", metadata={"parse_request_id": "parse-caller", "title": "safe"}
    )
    result = client.request(method, publication.note.images[0].url)
    assert result.status_code == 200
    summary = events(caplog, "slow_summary")[0]
    assert summary["parse_request_id"] == "parse-caller"
    assert summary["bytes_read"] == summary["bytes_sent"] == (len(PNG) if method == "GET" else 0)
    assert summary["expected_bytes"] == len(PNG)
    assert summary["response_start_ms"] is not None
    assert len(events(caplog, "media_complete")) == 1
    assert "secret" not in "\n".join(r.getMessage() for r in caplog.records)


async def test_source_is_pull_based_and_wait_is_measured(caplog):
    http = FakeHTTP([response(PNG + b"x" * 32)])
    # Prefix reads only what is needed; later chunks must wait for consumer demand.
    http.responses[0] = (200, [(b"content-type", b"image/png")], [PNG + b"x" * 32, b"next"])
    trace = Trace(settings(telemetry_sample_rate=1), "media", "media-caller")
    async with (
        trace,
        open_media_source(
            http, settings(), "https://media.example/file", "douyin", "image"
        ) as source,
    ):
        assert http.reads == 1
        assert trace.bytes_read == len(source.prefix)
        assert await anext(source.chunks) == b"next"
        assert http.reads == 2
    assert "source_open" in trace.timings and "read_wait" in trace.timings
    assert http.closed == 1


def test_route_publication_has_current_caller_on_cache_hit_and_title_switch(caplog):
    config = settings(telemetry_sample_rate=1, telemetry_titles=False)
    service = ParseService(config)
    service.adapters["douyin"] = StaticDouyinAdapter()
    app = create_app(config, service)
    with TestClient(app) as client:
        first = client.post(
            "/api/v1/parse",
            headers={"X-API-Key": "test"},
            json={"url": "https://v.douyin.com/synthetic/"},
        )
        second = client.post(
            "/api/v1/parse",
            headers={"X-API-Key": "test"},
            json={"url": "https://v.douyin.com/synthetic/"},
        )
    for result in (first, second):
        data = result.json()
        record = resolve(app.state.media_tickets, data["data"]["images"][0]["url"])
        assert dict(record.metadata)["parse_request_id"] == data["meta"]["request_id"]
        assert dict(record.metadata)["title"] == ""
    assert first.json()["meta"]["request_id"] != second.json()["meta"]["request_id"]
    assert second.json()["meta"]["cache"]["hit"]
    assert all("synthetic/" not in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize(
    "failure",
    [None, RuntimeError("untrusted url secret"), AppError("MEDIA_UPSTREAM_BAD_RESPONSE", 502)],
)
async def test_slow_send_keeps_backpressure_and_correct_terminal(failure, caplog):
    from starlette.requests import Request

    from app.api.media_routes import MediaResponse, MediaService

    config = settings(telemetry_sample_rate=1, slow_stall_seconds=0.001)
    app = create_app(config)
    initial = PNG + b"x" * 32
    http = FakeHTTP([(200, [(b"content-type", b"image/png")], [initial, b"next"])])
    app.state.media_service = MediaService(config, http)
    record = resolve(
        app.state.media_tickets,
        app.state.media_tickets.publish(note(), "douyin").note.images[0].url,
    )
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/v1/media/redacted",
        "headers": [],
        "app": app,
        "asgi": {"spec_version": "2.4"},
    }
    request = Request(scope)
    request.state.request_id = "caller"
    blocked = asyncio.Event()
    gate = asyncio.Event()

    async def send(message):
        if message.get("body") == initial:
            blocked.set()
            await gate.wait()
            if failure:
                raise failure

    async def receive():
        await asyncio.Event().wait()

    task = asyncio.create_task(MediaResponse(request, record)(scope, receive, send))
    await blocked.wait()
    await asyncio.sleep(0.005)
    assert http.reads == 1  # No background prefetch while downstream send is blocked.
    snapshot = events(caplog, "slow_snapshot")[0]
    assert snapshot["phase"] == "send_wait" and snapshot["bytes_sent"] == 0
    gate.set()
    if failure:
        with pytest.raises(type(failure)):
            await task
    else:
        await task
    expected = getattr(failure, "code", "INTERNAL_ERROR") if failure else "OK"
    assert events(caplog, "slow_summary")[0]["outcome"] == expected
    assert events(caplog, "media_complete")[0]["outcome_code"] == expected
    assert http.closed == 1 and app.state.media_service.admission.active == 0
    assert "untrusted" not in caplog.text


async def test_xhs_mobile_fallback_observations(monkeypatch, caplog):
    from app.parser.client import XiaohongshuClient
    from tests.test_xhs_mobile_pipeline import DETAIL_URL, PipelineSession, mobile_pipeline

    mobile_pipeline(monkeypatch, "")
    PipelineSession.responses = [(200, {}, b""), (200, {}, b"synthetic html")]
    trace = Trace(settings(telemetry_sample_rate=1), "parse", "caller")
    async with trace:
        await XiaohongshuClient(settings()).fetch(DETAIL_URL, Deadline(5))
    assert [a["provider"] for a in trace.attempts] == ["xhs_desktop", "xhs_mobile"]
    assert trace.attempts[0]["outcome"] != "OK" and trace.attempts[1]["outcome"] == "OK"
    assert len(events(caplog, "slow_summary")) == 1


async def test_zero_clock_response_completion_is_not_absent(caplog):
    now = [0.0]
    trace = Trace(settings(telemetry_sample_rate=0), "media", "caller", clock=lambda: now[0])
    async with trace:
        trace.start_sent = 0
        now[0] = 6
    assert "first_response" not in trace.reasons


def test_fallback_stays_bounded_with_large_required_fields(caplog):
    emit({"event": "x" * 5000, "request_id": "x" * 5000, "outcome": "x" * 5000})
    line = caplog.records[-1].getMessage()
    assert len(line.encode()) <= 4096 and json.loads(line)["truncated"]


def test_pre_ticket_rejection_has_safe_failure_summary(caplog):
    client, _, _ = client_with(FakeHTTP([]), telemetry_sample_rate=0)
    assert client.get("/api/v1/media/private-capability?sig=private-signature").status_code == 403
    summary = events(caplog, "slow_summary")[0]
    assert summary["kind"] == "media_rejected" and summary["outcome"] == "MEDIA_TICKET_INVALID"
    assert "private-" not in caplog.text


async def test_terminal_snapshot_marks_late_delivery(caplog):
    now = [0.0]
    async with Trace(settings(), "parse", "caller", clock=lambda: now[0]):
        now[0] = 6
    assert events(caplog, "slow_snapshot")[0]["snapshot_at_terminal"] is True


@pytest.mark.parametrize(
    "kind,reason,config,observed,threshold",
    [
        ("parse", "parse_total", {"slow_parse_seconds": 2.25}, 3.5, 2250),
        ("media", "first_response", {"slow_first_response_seconds": 1.75}, 3.5, 1750),
        (
            "media",
            "media_total",
            {"slow_media_seconds": 2.5, "slow_first_response_seconds": 20},
            3.5,
            2500,
        ),
    ],
)
async def test_nondefault_threshold_and_over_amount_in_both_events(
    caplog, kind, reason, config, observed, threshold
):
    now = [0.0]
    trace = Trace(settings(telemetry_sample_rate=0, **config), kind, "caller", clock=lambda: now[0])
    async with trace:
        now[0] = observed
        trace.observe()
        if reason == "first_response":
            trace.start_sent = observed
        now[0] += 1
    for event in ("slow_snapshot", "slow_summary"):
        expected_ms = round(
            (observed + (1 if event == "slow_summary" and reason != "first_response" else 0)) * 1000
        )
        assert events(caplog, event)[0]["reason_details"][reason] == {
            "threshold_ms": threshold,
            "observed_ms": expected_ms,
            "over_ms": expected_ms - threshold,
        }


async def test_idle_peak_evidence_survives_recovery_and_json_trimming(caplog):
    now = [0.0]
    trace = Trace(
        settings(telemetry_sample_rate=0, slow_stall_seconds=1.5, slow_first_response_seconds=20),
        "media",
        "caller",
        clock=lambda: now[0],
    )
    async with trace:
        trace.start_sent = 0
        trace.read(b"first")
        trace.phase = "read_wait"
        now[0] = 2
        trace.observe()
        trace.read(b"more")
        trace.phase = "send_wait"
        now[0] = 4
        trace.sent(9)
        trace.read(b"recovered")
        trace.sent(9)
        now[0] = 4.25
    value = events(caplog, "slow_summary")[0]
    detail = value["reason_details"]["no_progress"]
    assert (detail["threshold_ms"], detail["observed_ms"], detail["over_ms"]) == (1500, 4000, 2500)
    assert detail["idle_peaks"]["read"] == {
        "observed_ms": 2000,
        "phase": "read_wait",
        "at_ms": 2000,
    }
    assert detail["idle_peaks"]["send"] == {
        "observed_ms": 4000,
        "phase": "send_wait",
        "at_ms": 4000,
    }
    assert value["read_idle_ms"] == value["send_idle_ms"] == 250
    assert len(events(caplog, "slow_snapshot")) == 1
    # Both ordinary optional-field trimming and defensive fallback retain evidence.
    for extra in ({"work": {"oversize": "😀" * 3000}}, {"unknown_large_field": "😀" * 3000}):
        emit({**value, **extra})
        line = caplog.records[-1].getMessage()
        assert len(line.encode()) <= 4096
        assert json.loads(line)["reason_details"]["no_progress"] == detail
        assert json.loads(line)["event"] == "slow_summary"
        assert json.loads(line)["reasons"] == value["reasons"]
        assert json.loads(line)["truncated"] is True


async def test_late_stall_detection_uses_completed_historical_interval(caplog):
    now = [0.0]
    trace = Trace(
        settings(telemetry_sample_rate=0, slow_stall_seconds=3),
        "media",
        "caller",
        clock=lambda: now[0],
    )
    async with trace:
        trace.start_sent = 0
        trace.read(b"first")
        now[0] = 7
        trace.phase = "send_wait"
        trace.sent(5)
        trace.read(b"recovered")
        now[0] = 7.1
    snapshot = events(caplog, "slow_snapshot")[0]
    assert snapshot["snapshot_at_terminal"] is True
    assert snapshot["reason_details"]["no_progress"]["over_ms"] == 4000
    assert snapshot["reason_details"]["no_progress"]["idle_peaks"]["send"]["phase"] == "send_wait"
    assert events(caplog, "slow_summary")[0]["reason_details"] == snapshot["reason_details"]


async def test_threshold_comparison_precedes_millisecond_rounding():
    now = [0.0]
    trace = Trace(settings(slow_parse_seconds=2.25), "parse", "caller", clock=lambda: now[0])
    now[0] = 2.2496
    trace.check()
    assert not trace.reasons
    now[0] = 2.25
    trace.check()
    assert trace.reason_details["parse_total"]["over_ms"] == 0


@pytest.mark.parametrize(
    "link",
    [
        "https%3A%2F%2Fa.co%2Fsecret",
        r"https:\/\/a.co/private",
        "wxfile://tmp/private",
        "file:///tmp/private",
        "https://a.co/private?token=secret",
        "https%253a%252f%252fa.co%252fsecret",
        r"https\u003a\u002f\u002fa.co/private",
        "ht\u200btps://a.co/private",
        "xsec_token%3Dprivate",
        "wxfile%3a%2f%2ftmp%2fprivate",
        "https%3a%2f%2fa.co%2fsecret%20private",
        "https:\x00//a.co/private",
    ],
)
def test_title_representation_redaction_and_serialized_bound(caplog, link):
    title = title_fragment("说明 " + link + "\n\x00\u202e " + "😀中文" * 100)
    assert "private" not in title and "secret" not in title and "a.co" not in title
    assert "[redacted]" in title and len(title.encode()) <= 160
    assert not any(c in title for c in ("\n", "\x00", "\u202e", "\u200b"))
    emit(
        {
            "event": "slow_summary",
            "request_id": "caller",
            "title": title,
            "work": {"oversize": "😀" * 3000},
        }
    )
    line = caplog.records[-1].getMessage()
    assert len(line.encode()) <= 4096 and json.loads(line)["truncated"] is True
    assert "private" not in line and "secret" not in line
