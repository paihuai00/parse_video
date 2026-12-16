"""Bounded, best-effort observations; never a business deadline or transport queue."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
import re
import time
import unicodedata
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from typing import Any
from urllib.parse import unquote

from app.config import Settings

current: ContextVar[Trace | None] = ContextVar("slow_trace", default=None)
logger = logging.getLogger("parser_video")
_LINK_TEXT = r"(?i)(?:[a-z][a-z0-9+.-]*(?::|%3a)(?:/|%2f){2}|www\.)\S+"


def title_fragment(value: str | None) -> str:
    if not value:
        return ""
    # Decode a bounded number of text representations only for filtering. Never
    # feed this representation back into business URL handling.
    for _ in range(3):
        decoded = value.replace(r"\/", "/")
        decoded = re.sub(r"\\u00(3a|2f)", lambda m: chr(int(m[1], 16)), decoded, flags=re.I)
        # Redact before percent decoding can turn an encoded URL space into a
        # word separator and leave its access value outside the URL match.
        decoded = unquote(re.sub(_LINK_TEXT, "[redacted]", decoded))
        if decoded == value:
            break
        value = decoded
    # Remove format controls before matching, so a zero-width insertion cannot
    # split a scheme. Other controls separate words and cannot inject log lines.
    value = "".join(
        ""
        if unicodedata.category(c) == "Cf"
        or (unicodedata.category(c).startswith("C") and not c.isspace())
        else " "
        if unicodedata.category(c).startswith("C")
        else c
        for c in value
    )
    value = re.sub(
        r"(?i)(?:[a-z][a-z0-9+.-]*://|www\.)\S+|"
        r"\S*(?:token|signature|xsec|sig=|key=)\S*|[A-Za-z0-9_/-]{24,}",
        "[redacted]",
        value,
    )
    return " ".join(value.split()).encode("utf-8")[:160].decode("utf-8", errors="ignore")


def fingerprint(value: str) -> str:
    return "v1:" + hashlib.sha256(value.encode()).hexdigest()


def emit(event: dict[str, Any]) -> None:
    """Drop optional sections, never slice JSON or leak a serialization exception."""
    try:
        event = dict(event)
        for key in ("work", "attempts", "timings_ms", "title", "roles"):
            line = json.dumps(event, ensure_ascii=True, separators=(",", ":"))
            if len(line.encode()) <= 4096:
                logger.info(line)
                return
            event.pop(key, None)
            event["truncated"] = True
        # Preserve trigger evidence even when other supplied fields need a fallback.
        identity = event.get("request_id")
        fallback: dict[str, Any] = {"event": "telemetry_truncated", "truncated": True}
        if isinstance(identity, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", identity):
            fallback["request_id"] = identity
        for key in ("event", "kind", "outcome"):
            scalar = event.get(key)
            if isinstance(scalar, str) and re.fullmatch(r"[A-Za-z0-9_]{1,64}", scalar):
                fallback[key] = scalar
        details = event.get("reason_details")
        if isinstance(details, dict) and len(json.dumps(details).encode()) <= 3072:
            fallback["reason_details"] = details
            fallback["reasons"] = sorted(
                key
                for key in details
                if key in {"parse_total", "first_response", "media_total", "no_progress"}
            )
        logger.info(json.dumps(fallback, separators=(",", ":")))
    except Exception:
        # Logging failure must not replace a successful response or original failure.
        pass


class Trace:
    def __init__(
        self,
        settings: Settings,
        kind: str,
        request_id: str,
        *,
        began: float | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.settings, self.kind, self.clock = settings, kind, clock
        self.began = clock() if began is None else began
        self.data: dict[str, Any] = {"request_id": request_id, "kind": kind}
        self.timings: dict[str, float] = {}
        self.attempts: list[dict[str, Any]] = []
        self.work: Trace | None = None
        self.phase = "initial"
        self.phase_began = self.began
        self.outcome = "OK"
        self.reasons: set[str] = set()
        self.reason_details: dict[str, dict[str, Any]] = {}
        self.snapshot = False
        self.closed = False
        self.first_chunk: float | None = None
        self.last_read: float | None = None
        self.last_send: float | None = None
        self.start_sent: float | None = None
        self.bytes_read = self.bytes_sent = 0
        self._idle_seconds = {"read": 0.0, "send": 0.0}
        self.idle_peaks: dict[str, dict[str, Any]] = {
            "read": {"observed_ms": 0, "phase": "initial", "at_ms": 0},
            "send": {"observed_ms": 0, "phase": "initial", "at_ms": 0},
        }

    def _idle(self, now: float) -> None:
        if self.first_chunk is None or self.data.get("method") == "HEAD":
            return
        for direction, last in (("read", self.last_read), ("send", self.last_send)):
            observed = now - (self.first_chunk if last is None else last)
            if observed > self._idle_seconds[direction]:
                self._idle_seconds[direction] = observed
                self.idle_peaks[direction] = {
                    "observed_ms": round(observed * 1000),
                    "phase": self.phase,
                    "at_ms": round((now - self.began) * 1000),
                }

    def _threshold(self, reason: str, observed_ms: float, seconds: float) -> None:
        if observed_ms < seconds * 1000:
            return
        self.reasons.add(reason)
        threshold_ms = round(seconds * 1000)
        observed_ms = round(observed_ms)
        self.reason_details[reason] = {
            "threshold_ms": threshold_ms,
            "observed_ms": observed_ms,
            "over_ms": max(0, observed_ms - threshold_ms),
        }

    def check(self) -> None:
        now = self.clock()
        elapsed_ms = (now - self.began) * 1000
        if self.kind == "parse":
            self._threshold("parse_total", elapsed_ms, self.settings.slow_parse_seconds)
        elif self.kind == "media":
            first_ms = ((now if self.start_sent is None else self.start_sent) - self.began) * 1000
            self._threshold("first_response", first_ms, self.settings.slow_first_response_seconds)
            self._threshold("media_total", elapsed_ms, self.settings.slow_media_seconds)
            self._idle(now)
            if self.first_chunk is not None and self.data.get("method") != "HEAD":
                peak_ms = max(self._idle_seconds.values()) * 1000
                self._threshold("no_progress", peak_ms, self.settings.slow_stall_seconds)
                if "no_progress" in self.reason_details:
                    self.reason_details["no_progress"]["idle_peaks"] = {
                        key: dict(value) for key, value in self.idle_peaks.items()
                    }

    def payload(self, event: str) -> dict[str, Any]:
        now = self.clock()
        value = {
            **self.data,
            "event": event,
            "phase": self.phase,
            "phase_elapsed_ms": round((now - self.phase_began) * 1000),
            "duration_ms": round((now - self.began) * 1000),
            "outcome": self.outcome,
            "reasons": sorted(self.reasons),
            "reason_details": {key: dict(value) for key, value in self.reason_details.items()},
            "timings_ms": {k: round(v * 1000) for k, v in self.timings.items()},
            "attempts": self.attempts,
        }
        if self.work is not None:
            value["work"] = {
                "parse_work_id": self.work.data["request_id"],
                "phase": self.work.phase,
                "phase_elapsed_ms": round((now - self.work.phase_began) * 1000),
                "attempts": self.work.attempts,
                "timings_ms": {k: round(v * 1000) for k, v in self.work.timings.items()},
            }
        if self.kind == "media":
            value.update(
                bytes_read=self.bytes_read,
                bytes_sent=self.bytes_sent,
                first_chunk_ms=None
                if self.first_chunk is None
                else round((self.first_chunk - self.began) * 1000),
                response_start_ms=None
                if self.start_sent is None
                else round((self.start_sent - self.began) * 1000),
                read_idle_ms=None
                if self.last_read is None
                else round((now - self.last_read) * 1000),
                send_idle_ms=None
                if self.first_chunk is None
                else round(
                    (now - (self.first_chunk if self.last_send is None else self.last_send)) * 1000
                ),
            )
        return value

    def observe(self, *, terminal: bool = False) -> None:
        self.check()
        if self.reasons and not self.snapshot:
            self.snapshot = True
            emit({**self.payload("slow_snapshot"), "snapshot_at_terminal": terminal})

    async def watch(self) -> None:
        interval = min(
            0.5,
            self.settings.slow_parse_seconds,
            self.settings.slow_first_response_seconds,
            self.settings.slow_stall_seconds,
            self.settings.slow_media_seconds,
        )
        while True:
            await asyncio.sleep(interval)
            self.observe()

    def read(self, chunk: bytes) -> None:
        if chunk:
            now = self.clock()
            self._idle(now)
            self.first_chunk = self.first_chunk if self.first_chunk is not None else now
            self.last_read = now
            self.bytes_read += len(chunk)

    def sent(self, size: int) -> None:
        if size:
            now = self.clock()
            self._idle(now)
            self.last_send = now
            self.bytes_sent += size

    async def __aenter__(self) -> Trace:
        self.token = current.set(self)
        self.watcher = asyncio.create_task(self.watch())
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.watcher.cancel()
        with suppress(asyncio.CancelledError):
            await self.watcher
        current.reset(self.token)
        if exc is not None and self.outcome == "OK":
            self.outcome = getattr(
                exc,
                "code",
                "CANCELLED" if isinstance(exc, asyncio.CancelledError) else "INTERNAL_ERROR",
            )
        self.observe(terminal=True)
        if not self.closed and (
            self.reasons
            or self.outcome != "OK"
            or random.random() < self.settings.telemetry_sample_rate
        ):
            emit(self.payload("slow_summary"))
        self.closed = True


@contextmanager
def stage(name: str) -> Iterator[None]:
    trace = current.get()
    if trace is None:
        yield
        return
    previous, previous_began, began = trace.phase, trace.phase_began, trace.clock()
    trace.phase, trace.phase_began = name, began
    try:
        yield
    finally:
        trace.timings[name] = trace.timings.get(name, 0) + trace.clock() - began
        trace.phase, trace.phase_began = previous, previous_began


@contextmanager
def attempt(provider: str, number: int) -> Iterator[None]:
    trace = current.get()
    record: dict[str, Any] = {"provider": provider, "attempt": number, "outcome": "RUNNING"}
    began = time.monotonic()
    before = dict(trace.timings) if trace else {}
    if trace is not None and len(trace.attempts) < 8:
        trace.attempts.append(record)
    try:
        yield
    except BaseException as exc:
        record["outcome"] = getattr(
            exc,
            "code",
            "CANCELLED" if isinstance(exc, asyncio.CancelledError) else "TRANSPORT_ERROR",
        )
        raise
    finally:
        if record["outcome"] == "RUNNING":
            record["outcome"] = "OK"
        record["duration_ms"] = round((time.monotonic() - began) * 1000)
        if trace:
            record["timings_ms"] = {
                key: round((value - before.get(key, 0)) * 1000)
                for key, value in trace.timings.items()
                if value != before.get(key, 0)
            }
