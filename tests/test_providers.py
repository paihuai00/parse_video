"""Migrated provider contracts use synthetic payloads and offline transports."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from urllib.parse import parse_qs, urlencode, urlsplit

import httpcore
import pytest

from app.config import Settings
from app.errors import AppError
from app.parser import providers
from app.parser.adapters import detect_platform
from app.parser.client import Deadline
from app.parser.providers import ProviderAdapter
from tests.test_media_proxy import IMAGE, MP4, VIDEO, FakeHTTP, response

DOUYIN = "https://v.douyin.com/synthetic/"
SECOND_IMAGE = IMAGE.replace("x=2", "x=3")


@pytest.fixture(autouse=True)
def public_dns(monkeypatch):
    async def resolve(host, port):
        return ("8.8.8.8",)

    monkeypatch.setattr(providers, "resolve_public_addresses", resolve)


def config(**kwargs):
    return replace(
        Settings(api_key="test", environment="test", bugpk_api_key="bugpk-only"), **kwargs
    )


def payload(data=None, code=200):
    return response(
        json.dumps({"code": code, "data": data or {"url": VIDEO, "title": "synthetic"}}).encode(),
        b"application/json",
    )


async def test_douyin_order_and_credentials_stay_on_their_fixed_origins():
    http = FakeHTTP([payload(code=500), payload(code=500), payload(), response(MP4, b"video/mp4")])
    adapter = ProviderAdapter(config(ifphp_api_key="ifphp-only"), "douyin", http)
    result = await adapter.parse(DOUYIN, Deadline(2))
    assert result.kind == "video" and result.note_id is None
    assert [call[1].split("?")[0] for call in http.calls[:-1]] == [
        "https://api.bugpk.cn/api/svparse",
        "https://api-new.ifphp.com/api/svparse",
        "https://api.bugpk.cn/api/dyjx",
    ]
    for call, key in zip(
        http.calls[:-1], [b"bugpk-only", b"ifphp-only", b"bugpk-only"], strict=True
    ):
        assert parse_qs(urlsplit(call[1]).query) == {"url": [DOUYIN]}
        assert (b"X-API-Key", key) in call[2]
        assert (b"X-API-Key", b"test") not in call[2]


@pytest.mark.parametrize(
    "platform,source,paths",
    [
        ("douyin", DOUYIN, ["/api/svparse", "/api/dyjx"]),
        ("bilibili", "https://b23.tv/synthetic", ["/api/bilibili", "/api/short_videos"]),
        ("unknown", "https://public.example/share", ["/api/short_videos"]),
    ],
)
async def test_exhaustion_and_missing_ifphp_do_not_use_native_adapter(platform, source, paths):
    http = FakeHTTP([payload(code=500) for _ in paths])
    with pytest.raises(AppError, match="PROVIDER_EXHAUSTED"):
        await ProviderAdapter(config(), platform, http).parse(source, Deadline(2))
    assert [urlsplit(call[1]).path for call in http.calls] == paths


async def test_transient_retry_is_bounded_within_one_deadline():
    http = FakeHTTP([response(status=503), payload(), response(MP4, b"video/mp4")])
    assert (
        await ProviderAdapter(config(), "douyin", http).parse(DOUYIN, Deadline(2))
    ).kind == "video"
    assert len(http.calls) == 3 and http.calls[0][1] == http.calls[1][1]


async def test_provider_authentication_failure_is_terminal():
    http = FakeHTTP([response(status=401)])
    with pytest.raises(AppError, match="PROVIDER_ACCESS_DENIED"):
        await ProviderAdapter(config(), "douyin", http).parse(DOUYIN, Deadline(2))
    assert len(http.calls) == 1


async def test_deadline_cancels_http_without_starting_another_provider():
    cancelled = []

    class Slow(ProviderAdapter):
        async def fetch(self, provider, raw_url):
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.append(provider)

    with pytest.raises(AppError, match="UPSTREAM_TIMEOUT"):
        await Slow(config(), "douyin").parse(DOUYIN, Deadline(0.01))
    assert cancelled == ["bugpk_svparse"]


async def test_provider_json_size_is_bounded_before_decode():
    http = FakeHTTP([payload()])
    adapter = ProviderAdapter(config(provider_max_json_bytes=2), "douyin", http)
    with pytest.raises(AppError, match="PROVIDER_UNAVAILABLE"):
        await adapter.fetch("bugpk_svparse", DOUYIN)
    assert http.closed == 1


@pytest.mark.parametrize("provider", ["bugpk_svparse", "ifphp", "bugpk_dyjx"])
async def test_all_douyin_sources_preserve_motion_metadata(provider):
    http = FakeHTTP(
        [
            payload(
                {
                    "type": "live",
                    "images": [IMAGE, IMAGE.replace("image", "other")],
                    "live_photo": [{"image": IMAGE, "video": VIDEO}, None],
                    "desc": "description",
                    "author": {"name": "author", "avatar": "https://avatars.example/avatar"},
                }
            )
        ]
    )
    adapter = ProviderAdapter(config(ifphp_api_key="test"), "douyin", http)
    data = await adapter.fetch(provider, DOUYIN)
    result = await adapter.normalize(data, DOUYIN)
    assert result.kind == "image" and len(result.images) == 2
    assert result.images[0].live_video.url == VIDEO and result.images[1].live_video is None
    assert result.desc == "description" and result.author_name == "author"
    assert result.author_avatar.url == "https://avatars.example/avatar"


@pytest.mark.parametrize("field", ["live_photo", "livePhotos"])
async def test_douyin_compact_motion_uses_exact_cover_url(field):
    result = await ProviderAdapter(config(), "douyin").normalize(
        {
            "type": "live",
            "images": [IMAGE, SECOND_IMAGE],
            field: [{"image": SECOND_IMAGE, "video": VIDEO}],
        },
        DOUYIN,
    )
    assert result.kind == "image" and not result.videos
    assert [image.url for image in result.images] == [IMAGE, SECOND_IMAGE]
    assert [image.index for image in result.images] == [1, 2]
    assert result.images[0].live_video is None
    assert result.images[1].live_video.url == VIDEO


async def test_douyin_compact_motion_without_cover_keeps_original_position():
    result = await ProviderAdapter(config(), "douyin").normalize(
        {"type": "live", "images": [IMAGE, SECOND_IMAGE], "live_photo": [{"video": VIDEO}]},
        DOUYIN,
    )
    assert result.images[0].live_video.url == VIDEO
    assert result.images[1].live_video is None


@pytest.mark.parametrize(
    "platform,images,motion",
    [
        pytest.param(
            "douyin", [IMAGE, IMAGE], [{"image": IMAGE, "video": VIDEO}], id="duplicate-cover"
        ),
        pytest.param(
            "douyin",
            [IMAGE, SECOND_IMAGE],
            [{"image": IMAGE.replace("x=2", "x=4"), "video": VIDEO}],
            id="unknown-cover",
        ),
        pytest.param(
            "douyin",
            [IMAGE, SECOND_IMAGE, IMAGE.replace("x=2", "x=4")],
            [{"image": SECOND_IMAGE, "video": VIDEO}, {"video": VIDEO}],
            id="same-slot",
        ),
        pytest.param(
            "douyin",
            [IMAGE, SECOND_IMAGE],
            [{"image": SECOND_IMAGE, "video": VIDEO}, None],
            id="full-list-keeps-positions",
        ),
        pytest.param(
            "unknown",
            [IMAGE, SECOND_IMAGE],
            [{"image": SECOND_IMAGE, "video": VIDEO}],
            id="other-platform-keeps-positions",
        ),
    ],
)
async def test_motion_cover_does_not_override_an_ambiguous_or_positional_slot(
    platform, images, motion
):
    with pytest.raises(AppError, match="UNSUPPORTED_CONTENT"):
        await ProviderAdapter(config(), platform).normalize(
            {"type": "live", "images": images, "live_photo": motion}, DOUYIN
        )


async def test_ambiguous_video_url_requires_bounded_positive_mp4_probe():
    url = VIDEO.replace("v11-weba.douyinvod.com/motion.mp4", "videos.example/play")
    http = FakeHTTP([response(MP4, b"application/octet-stream")])
    result = await ProviderAdapter(config(), "douyin", http).normalize({"url": url}, DOUYIN)
    assert result.videos[0].url == url and http.closed == 1


@pytest.mark.parametrize("kind", ["image", "video"])
async def test_douyin_arbitrary_domains_normalize_publish_and_relay_all_media(kind):
    from fastapi.testclient import TestClient

    from app.api.media_routes import MediaService
    from app.main import create_app
    from tests.test_media_proxy import PNG, resolve, settings

    avatar = "https://avatars.example/avatar.png"
    image = "https://images.example/still.png?sig=one%2Btwo+z&sig=2"
    video = "https://videos.example/video.mp4"
    cover = "https://covers.example/cover.png"
    data = {"type": kind, "author": {"avatar": avatar}}
    if kind == "video":
        data.update(url=video, cover=cover)
    else:
        data.update(images=[image], live_photo=[{"image": image, "video": video}])
    provider_http = FakeHTTP(
        [payload(data), *([response(MP4, b"video/mp4")] if kind == "video" else [])]
    )
    result = await ProviderAdapter(config(), "douyin", provider_http).parse(DOUYIN, Deadline(2))
    assert len(provider_http.calls) == (2 if kind == "video" else 1)
    relay_config = settings()
    app = create_app(relay_config)
    publication = app.state.media_tickets.publish(result, "douyin")
    if kind == "video":
        media = [(publication.note.videos[0].url, video, MP4, b"video/mp4")]
        media.append((publication.note.cover.url, cover, PNG, b"image/png"))
    else:
        slot = publication.note.images[0]
        media = [(slot.url, image, PNG, b"image/png")]
        media.append((slot.live_video.url, video, MP4, b"video/mp4"))
    media.append((publication.note.author_avatar.url, avatar, PNG, b"image/png"))
    client = TestClient(app)
    for published, original, body, mime in media:
        record = resolve(app.state.media_tickets, published)
        assert record.url == original and record.platform == "douyin"
        redirected = original.replace(urlsplit(original).netloc, "redirected.example")
        http = FakeHTTP(
            [
                (302, [(b"location", redirected.encode())], []),
                response(body, mime),
                response(body, mime),
            ]
        )
        app.state.media_service = MediaService(relay_config, http)
        downloaded = client.get(published)
        assert downloaded.status_code == 200 and downloaded.content == body
        head = client.head(published)
        assert head.status_code == 200 and not head.content
        assert head.headers["content-length"] == str(len(body))
        assert [call[1] for call in http.calls] == [original, redirected, original]


async def test_douyin_still_omits_syntactically_invalid_optional_avatar():
    result = await ProviderAdapter(
        config(), "douyin", FakeHTTP([response(MP4, b"video/mp4")])
    ).normalize({"url": VIDEO, "author": {"avatar": "https://127.0.0.1/avatar.png"}}, DOUYIN)
    assert result.author_avatar is None


@pytest.mark.parametrize(
    "data",
    [
        {"type": "live", "images": [IMAGE]},
        {"type": "image", "images": [IMAGE, ""]},
        {"type": "live", "images": [IMAGE], "livePhotos": [{"image": "other", "video": VIDEO}]},
        {"type": "live", "images": [IMAGE], "live_photo": [{"video": ""}]},
        {"url": VIDEO, "images": [IMAGE]},
    ],
)
async def test_invalid_or_ambiguous_slots_do_not_become_partial_success(data):
    with pytest.raises(AppError):
        await ProviderAdapter(config(), "douyin").normalize(data, DOUYIN)


async def test_returned_unsafe_media_is_terminal_not_a_provider_fallback():
    http = FakeHTTP([payload({"url": "https://127.0.0.1/private.mp4"})])
    with pytest.raises(AppError, match="MEDIA_SOURCE_INVALID"):
        await ProviderAdapter(config(), "douyin", http).parse(DOUYIN, Deadline(2))
    assert len(http.calls) == 1


async def test_private_generic_input_is_not_forwarded(monkeypatch):
    async def unsafe(host, port):
        raise AppError("INVALID_URL", 400)

    monkeypatch.setattr(providers, "resolve_public_addresses", unsafe)
    http = FakeHTTP([])
    with pytest.raises(AppError):
        await ProviderAdapter(config(), "unknown", http).parse(
            "https://public.example/x", Deadline(2)
        )
    assert not http.calls


async def test_bilibili_metadata_cover_and_identity():
    data = {
        "url": "https://upos-sz-mirrorcos.bilivideo.com/a.mp4",
        "cover": "https://i0.hdslb.com/a.jpg",
        "description": "description",
        "auther": "author",
        "bvid": "BVsynthetic",
    }
    result = await ProviderAdapter(config(), "bilibili").normalize(data, "https://b23.tv/example")
    assert result.cover.url == data["cover"] and result.author_name == "author"
    assert result.note_id == "BVsynthetic" and result.desc == "description"


async def test_bilibili_user_name_fallback_is_preserved():
    result = await ProviderAdapter(config(), "bilibili").normalize(
        {"url": "https://upos-sz-mirrorcos.bilivideo.com/a.mp4", "user": {"name": "user-name"}},
        "https://b23.tv/example",
    )
    assert result.author_name == "user-name"


async def test_known_bilibili_avatar_is_published_and_unknown_avatar_is_omitted():
    from app.models import to_unified_public_note
    from app.services.media_tickets import MediaTickets

    for avatar, retained in (
        ("https://i0.hdslb.com/bfs/face/avatar.jpg", True),
        ("https://untrusted.example/private-avatar", False),
    ):
        data = {
            "url": "https://upos-sz-mirrorcos.bilivideo.com/a.mp4",
            "user": {"name": "author", "avatar": avatar},
        }
        result = await ProviderAdapter(config(), "bilibili").normalize(
            data, "https://b23.tv/example"
        )
        assert (result.author_avatar is not None) == retained
        relay_config = config(
            media_publication_enabled=True,
            media_signing_key="s" * 32,
            media_public_origin="https://media.example",
        )
        tickets = MediaTickets(relay_config)
        publication = tickets.publish(result, "bilibili")
        public = to_unified_public_note(publication.note, "bilibili", publication.expires_at)
        if retained:
            assert str(public.author.avatar).startswith("https://media.example/api/v1/media/")
            assert any(record.url == avatar for record in tickets.records.values())
        else:
            assert public.author.avatar is None
        assert avatar not in public.model_dump_json()


async def test_explicit_douyin_identity_mismatch_is_rejected():
    with pytest.raises(AppError, match="PARSE_FAILED"):
        await ProviderAdapter(config(), "douyin").normalize(
            {"url": VIDEO, "aweme_id": "7000000000000000002"},
            "https://www.douyin.com/video/7000000000000000001",
        )


@pytest.mark.parametrize(
    "url,platform",
    [
        (DOUYIN, "douyin"),
        ("https://b23.tv/synthetic", "bilibili"),
        ("https://www.xiaohongshu.com/explore/6ad2355f000000001a027848", "xiaohongshu"),
        ("https://public.example/share", "unknown"),
    ],
)
def test_platform_dispatch(url, platform):
    assert detect_platform(url) == platform


@pytest.mark.parametrize(
    "platform,source",
    [("bilibili", "https://b23.tv/synthetic"), ("unknown", "https://public.example/share")],
)
async def test_other_platforms_keep_legacy_origin_without_provider_credentials(platform, source):
    http = FakeHTTP([payload(code=500), payload(code=500)])
    with pytest.raises(AppError, match="PROVIDER_EXHAUSTED"):
        await ProviderAdapter(config(ifphp_api_key="ifphp-only"), platform, http).parse(
            source, Deadline(2)
        )
    assert all(urlsplit(call[1]).hostname == "api.bugpk.com" for call in http.calls)
    assert all(not any(key == b"X-API-Key" for key, _ in call[2]) for call in http.calls)
    assert all(parse_qs(urlsplit(call[1]).query) == {"url": [source]} for call in http.calls)


@pytest.mark.parametrize("ifphp_key", ["", "ifphp-only"])
async def test_missing_bugpk_key_skips_both_new_sources_without_native_fallback(
    monkeypatch, ifphp_key
):
    from app.parser.adapters import DouyinAdapter

    async def forbidden_native(*args):
        pytest.fail("native fallback must stay isolated")

    monkeypatch.setattr(DouyinAdapter, "parse", forbidden_native)
    http = FakeHTTP([payload(), response(MP4, b"video/mp4")] if ifphp_key else [])
    adapter = ProviderAdapter(config(bugpk_api_key="", ifphp_api_key=ifphp_key), "douyin", http)
    if ifphp_key:
        assert (await adapter.parse(DOUYIN, Deadline(2))).kind == "video"
        assert [call[1].split("?")[0] for call in http.calls[:-1]] == [
            "https://api-new.ifphp.com/api/svparse"
        ]
        assert (b"X-API-Key", b"ifphp-only") in http.calls[0][2]
    else:
        with pytest.raises(AppError, match="PROVIDER_EXHAUSTED"):
            await adapter.parse(DOUYIN, Deadline(2))
        assert not http.calls


@pytest.mark.parametrize("status", [401, 403])
async def test_new_gateway_auth_envelope_is_terminal_before_json_decode(status):
    http = FakeHTTP(
        [
            response(
                json.dumps({"code": -1, "data": None, "error": "missing key"}).encode(),
                b"application/json",
                status=status,
            )
        ]
    )
    with pytest.raises(AppError, match="PROVIDER_ACCESS_DENIED"):
        await ProviderAdapter(config(ifphp_api_key="ifphp-only"), "douyin", http).parse(
            DOUYIN, Deadline(2)
        )
    assert len(http.calls) == 1 and http.closed == 1


async def test_new_gateway_transient_retry_is_bounded_before_optional_ifphp():
    http = FakeHTTP(
        [response(status=429), response(status=503), payload(), response(MP4, b"video/mp4")]
    )
    result = await ProviderAdapter(config(ifphp_api_key="ifphp-only"), "douyin", http).parse(
        DOUYIN, Deadline(2)
    )
    assert result.kind == "video"
    assert [urlsplit(call[1]).hostname for call in http.calls[:-1]] == [
        "api.bugpk.cn",
        "api.bugpk.cn",
        "api-new.ifphp.com",
    ]


@pytest.mark.parametrize(
    "identities",
    [
        {},
        {"extra": {}},
        {"extra": None},
        {"aweme_id": None},
        {"aweme_id": "7000000000000000001"},
        {"extra": {"aweme_id": "7000000000000000001"}},
        {"aweme_id": 7000000000000000001, "extra": {"aweme_id": "7000000000000000001"}},
    ],
)
async def test_douyin_nested_identity_and_compatible_top_level(identities):
    result = await ProviderAdapter(
        config(), "douyin", FakeHTTP([response(MP4, b"video/mp4")])
    ).normalize({"url": VIDEO, **identities}, DOUYIN)
    expected = (
        "7000000000000000001"
        if identities.get("aweme_id") or (identities.get("extra") or {}).get("aweme_id")
        else None
    )
    assert result.note_id == expected


@pytest.mark.parametrize(
    "identities",
    [
        {"extra": []},
        {"extra": "invalid"},
        {"extra": {"aweme_id": True}},
        {"aweme_id": False},
        {"extra": {"aweme_id": 1.5}},
        {"extra": {"aweme_id": {}}},
        {"extra": {"aweme_id": []}},
        {"extra": {"aweme_id": ""}},
        {"extra": {"aweme_id": "bad/id"}},
        {"extra": {"aweme_id": "x" * 129}},
        {"aweme_id": "7000000000000000001", "extra": {"aweme_id": "7000000000000000002"}},
        {"aweme_id": True, "extra": {"aweme_id": "7000000000000000001"}},
    ],
)
async def test_invalid_or_conflicting_douyin_identity_is_rejected(identities):
    with pytest.raises(AppError, match="PARSE_FAILED"):
        await ProviderAdapter(config(), "douyin").normalize({"url": VIDEO, **identities}, DOUYIN)


async def test_new_gateway_nested_identity_cannot_substitute_requested_long_link():
    with pytest.raises(AppError, match="PARSE_FAILED"):
        await ProviderAdapter(config(), "douyin").normalize(
            {"url": VIDEO, "extra": {"aweme_id": "7000000000000000002"}},
            "https://www.douyin.com/video/7000000000000000001",
        )


def test_real_request_schema_whitespace_cache_and_nested_identity():
    from fastapi.testclient import TestClient

    from app.main import create_app

    http = FakeHTTP(
        [
            payload({"type": "video", "url": VIDEO, "extra": {"aweme_id": "7000000000000000001"}}),
            response(MP4, b"video/mp4"),
        ]
    )
    app = create_app(config())
    app.state.parse_service.adapters["douyin"] = ProviderAdapter(config(), "douyin", http)
    with TestClient(app) as client:
        responses = [
            client.post("/api/v1/parse", headers={"X-API-Key": "test"}, json={"url": url})
            for url in [DOUYIN, DOUYIN + " "]
        ]
    for result in responses:
        assert result.status_code == 200
        data = result.json()["data"]
        assert data["platform"] == "douyin" and data["note_id"] == "7000000000000000001"
        assert len(data["videos"]) == 1 and data["images"] == []
        assert "bugpk-only" not in result.text
    assert not responses[0].json()["meta"]["cache"]["hit"]
    assert responses[1].json()["meta"]["cache"]["hit"]
    assert len(http.calls) == 2
    assert http.calls[0][1].split("?")[0] == "https://api.bugpk.cn/api/svparse"
    assert parse_qs(urlsplit(http.calls[0][1]).query) == {"url": [DOUYIN]}


PRIMARY = "https://media.example/main.mp4"
BACKUPS = [f"https://media.example/backup-{i}.mp4" for i in range(4)]
QT = b"\x00\x00\x00\x14ftypqt  \x00\x00\x02\x00qt  "


def video_data(**changes):
    return {
        "type": "video",
        "url": PRIMARY,
        "extra": {"aweme_id": "7000000000000000001"},
        "video_backup": [{"url": url, "width": 1, "size": 2} for url in BACKUPS],
        **changes,
    }


def oversized_video():
    return (200, [(b"content-type", b"video/mp4"), (b"content-length", b"209715201")], [MP4])


def source_fault(exc):
    return (200, [(b"content-type", b"video/mp4")], [exc])


@pytest.mark.parametrize(
    "main",
    [
        response(QT, b"video/mp4"),
        oversized_video(),
        response(b"<html>denied</html>", b"text/html"),
        response(status=403),
        response(status=206),
    ],
)
async def test_douyin_main_rejected_by_real_preflight_selects_same_work_backup(main):
    http = FakeHTTP([main, response(MP4, b"video/mp4")])
    result = await ProviderAdapter(config(), "douyin", http).normalize(
        video_data(width=999, size=999), DOUYIN
    )
    assert [call[1] for call in http.calls] == [PRIMARY, BACKUPS[0]]
    assert result.note_id == "7000000000000000001"
    selected = result.videos[0]
    assert selected.url == BACKUPS[0]
    assert (
        selected.source_width
        is selected.source_height
        is selected.size_bytes
        is selected.codec
        is selected.quality
        is None
    )
    assert http.closed == 2
    assert all(not any(key == b"X-API-Key" for key, _ in call[2]) for call in http.calls)


async def test_readable_main_wins_before_backups_even_with_mp4_suffix():
    http = FakeHTTP([response(MP4, b"video/mp4")])
    result = await ProviderAdapter(config(), "douyin", http).normalize(video_data(), DOUYIN)
    assert result.videos[0].url == PRIMARY
    assert [call[1] for call in http.calls] == [PRIMARY]


async def test_first_two_original_backup_positions_bound_candidates():
    http = FakeHTTP(
        [response(QT, b"video/mp4"), response(QT, b"video/mp4"), response(MP4, b"video/mp4")]
    )
    result = await ProviderAdapter(config(), "douyin", http).normalize(video_data(), DOUYIN)
    assert result.videos[0].url == BACKUPS[1]
    assert [call[1] for call in http.calls] == [PRIMARY, *BACKUPS[:2]]


@pytest.mark.parametrize(
    "backups,expected_calls",
    [
        ([{}, {"url": BACKUPS[1]}, {"url": BACKUPS[2]}], [PRIMARY, BACKUPS[1]]),
        ([{"url": u} for u in BACKUPS], [PRIMARY, *BACKUPS[:2]]),
    ],
)
async def test_candidate_failure_never_scans_past_first_two_original_entries(
    backups, expected_calls
):
    http = FakeHTTP([response(QT, b"video/mp4") for _ in expected_calls])
    with pytest.raises(AppError, match="MEDIA_UPSTREAM_BAD_RESPONSE"):
        await ProviderAdapter(config(), "douyin", http).normalize(
            video_data(video_backup=backups), DOUYIN
        )
    assert [call[1] for call in http.calls] == expected_calls
    assert http.closed == len(expected_calls)


async def test_absent_identity_forbids_backup_after_unreadable_main():
    http = FakeHTTP([response(QT, b"video/mp4")])
    with pytest.raises(AppError, match="MEDIA_UPSTREAM_BAD_RESPONSE"):
        await ProviderAdapter(config(), "douyin", http).normalize(video_data(extra={}), DOUYIN)
    assert [call[1] for call in http.calls] == [PRIMARY]


@pytest.mark.parametrize(
    "changes,raw_url",
    [
        ({"aweme_id": "7000000000000000002"}, DOUYIN),
        ({"extra": {"aweme_id": True}}, DOUYIN),
        ({}, "https://www.douyin.com/video/7000000000000000002"),
    ],
)
async def test_identity_failure_precedes_all_media_io(changes, raw_url):
    http = FakeHTTP([])
    with pytest.raises(AppError, match="PARSE_FAILED"):
        await ProviderAdapter(config(), "douyin", http).normalize(video_data(**changes), raw_url)
    assert not http.calls


@pytest.mark.parametrize(
    "error", [AppError("MEDIA_SOURCE_INVALID", 400), AppError("MEDIA_SOURCE_FORBIDDEN", 403)]
)
async def test_unsafe_media_never_switches_candidate_or_provider(error):
    http = FakeHTTP([payload(video_data()), source_fault(error)])
    with pytest.raises(AppError, match=error.code):
        await ProviderAdapter(config(), "douyin", http).parse(DOUYIN, Deadline(2))
    assert [call[1].split("?")[0] for call in http.calls] == [
        "https://api.bugpk.cn/api/svparse",
        PRIMARY,
    ]


async def test_unsafe_backup_does_not_skip_to_later_backup():
    http = FakeHTTP([response(QT, b"video/mp4")])
    with pytest.raises(AppError, match="MEDIA_SOURCE_INVALID"):
        await ProviderAdapter(config(), "douyin", http).normalize(
            video_data(
                video_backup=[{"url": "https://127.0.0.1/private.mp4"}, {"url": BACKUPS[1]}]
            ),
            DOUYIN,
        )
    assert [call[1] for call in http.calls] == [PRIMARY]


async def test_media_429_does_not_switch_candidates():
    http = FakeHTTP([response(status=429)])
    with pytest.raises(AppError, match="MEDIA_RATE_LIMITED"):
        await ProviderAdapter(config(), "douyin", http).normalize(video_data(), DOUYIN)
    assert len(http.calls) == 1


@pytest.mark.parametrize(
    "fault",
    [
        AppError("MEDIA_UPSTREAM_TIMEOUT", 504),
        httpcore.ReadTimeout(),
        httpcore.ReadError(),
        httpcore.RemoteProtocolError(),
    ],
)
async def test_recoverable_source_fault_uses_backup_without_candidate_retry(fault):
    http = FakeHTTP([source_fault(fault), response(MP4, b"video/mp4")])
    result = await ProviderAdapter(config(), "douyin", http).normalize(
        video_data(), DOUYIN, Deadline(2)
    )
    assert result.videos[0].url == BACKUPS[0] and http.closed == 2
    assert [call[1] for call in http.calls] == [PRIMARY, BACKUPS[0]]


async def test_all_candidate_failures_use_only_bounded_existing_provider_chain():
    http = FakeHTTP(
        [
            payload(video_data()),
            *[response(QT, b"video/mp4") for _ in range(3)],
            payload(video_data()),
            *[response(QT, b"video/mp4") for _ in range(3)],
        ]
    )
    with pytest.raises(AppError, match="PROVIDER_EXHAUSTED"):
        await ProviderAdapter(config(), "douyin", http).parse(DOUYIN, Deadline(2))
    assert [call[1] for call in http.calls] == [
        "https://api.bugpk.cn/api/svparse?" + urlencode({"url": DOUYIN}),
        PRIMARY,
        *BACKUPS[:2],
        "https://api.bugpk.cn/api/dyjx?" + urlencode({"url": DOUYIN}),
        PRIMARY,
        *BACKUPS[:2],
    ]
    assert http.closed == 8


@pytest.mark.parametrize("cancel", [True, False])
async def test_media_candidate_cancellation_or_total_deadline_cleans_up_without_backup(cancel):
    from contextlib import asynccontextmanager

    started = asyncio.Event()
    closed = []

    class BlockingSource(FakeHTTP):
        @asynccontextmanager
        async def stream(self, method, url, headers=None):
            self.calls.append((method, url, headers))

            async def chunks():
                started.set()
                await asyncio.Event().wait()
                yield MP4

            try:
                yield httpcore.Response(
                    200, headers=[(b"content-type", b"video/mp4")], content=chunks()
                )
            finally:
                closed.append(url)

    http = BlockingSource([])
    adapter = ProviderAdapter(config(), "douyin", http)
    task = asyncio.create_task(
        adapter.normalize(video_data(), DOUYIN, Deadline(2 if cancel else 0.01))
    )
    await started.wait()
    if cancel:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    else:
        with pytest.raises(AppError, match="UPSTREAM_TIMEOUT"):
            await task
    assert closed == [PRIMARY] and [call[1] for call in http.calls] == [PRIMARY]


async def test_gallery_never_borrows_top_level_backup_video():
    http = FakeHTTP([])
    result = await ProviderAdapter(config(), "douyin", http).normalize(
        video_data(type="image", images=[IMAGE], url=None), DOUYIN
    )
    assert not result.videos and len(result.images) == 1 and not http.calls


class ProviderBudgetWire(httpcore.AsyncMockStream):
    """Observe actual httpcore read budgets without real time or network delay."""

    def __init__(self, chunks, *, logical_read_seconds=0, blocked_read=None):
        super().__init__(chunks)
        self.logical_read_seconds = logical_read_seconds
        self.blocked_read = blocked_read
        self.read_timeouts = []
        self.tls_timeouts = []
        self.writes = []
        self.blocked = asyncio.Event()

    async def read(self, max_bytes, timeout=None):
        index = len(self.read_timeouts)
        self.read_timeouts.append(timeout)
        if index == self.blocked_read:
            self.blocked.set()
            await asyncio.Event().wait()
        if timeout is not None and timeout < self.logical_read_seconds:
            raise httpcore.ReadTimeout()
        return await super().read(max_bytes, timeout)

    async def write(self, buffer, timeout=None):
        self.writes.append(buffer)

    async def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        self.tls_timeouts.append(timeout)
        return self


@pytest.fixture
def install_provider_wire(monkeypatch):
    from app.services import safe_http

    def install(wire):
        connections = []

        class Backend:
            async def connect_tcp(self, host, port, timeout, local_address, socket_options):
                connections.append((host, port, timeout))
                return wire

        async def resolve(host, port):
            return ("8.8.8.8",)

        monkeypatch.setattr(safe_http, "AnyIOBackend", Backend)
        monkeypatch.setattr(safe_http, "resolve_public_addresses", resolve)
        return connections

    return install


def provider_wire_chunks():
    body = json.dumps({"code": 200, "data": {"url": PRIMARY}}).encode()
    return [b"HTTP/1.1 200 OK\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n", body]


@pytest.mark.parametrize("connect_seconds,total_seconds", [(5, 20), (2, 9)])
@pytest.mark.parametrize(
    "platform,provider",
    [("douyin", "bugpk_svparse"), ("bilibili", "bilibili"), ("unknown", "short_videos")],
)
async def test_provider_wire_slow_read_budget_is_separate_only_for_douyin(
    install_provider_wire, platform, provider, connect_seconds, total_seconds
):
    wire = ProviderBudgetWire(provider_wire_chunks(), logical_read_seconds=6)
    connections = install_provider_wire(wire)
    adapter = ProviderAdapter(
        config(connect_timeout_seconds=connect_seconds, request_timeout_seconds=total_seconds),
        platform,
    )
    if platform == "douyin":
        result = await adapter.fetch(provider, DOUYIN)
        assert result == {"url": PRIMARY}
        assert adapter.provider_http is not adapter.http
        assert set(wire.read_timeouts) == {total_seconds}
    else:
        with pytest.raises(httpcore.ReadTimeout):
            await adapter.fetch(provider, DOUYIN)
        assert adapter.provider_http is adapter.http
        assert wire.read_timeouts == [connect_seconds]
    assert wire._closed
    assert len(connections) == 1 and connections[0][:2] == ("8.8.8.8", 443)
    assert 0 < connections[0][2] <= connect_seconds
    assert wire.tls_timeouts == [connect_seconds]
    assert adapter.http.idle_timeout == connect_seconds
    assert adapter.provider_http.connect_timeout == connect_seconds


async def test_douyin_media_wire_keeps_original_idle_budget(install_provider_wire):
    wire = ProviderBudgetWire(provider_wire_chunks(), logical_read_seconds=6)
    install_provider_wire(wire)
    adapter = ProviderAdapter(config(), "douyin")
    with pytest.raises(httpcore.ReadTimeout):
        async with adapter.http.stream("GET", PRIMARY):
            pytest.fail("media must not inherit the provider idle budget")
    assert wire.read_timeouts == [5] and wire._closed


def test_injected_http_is_shared_by_provider_and_media_clients():
    http = FakeHTTP([])
    for platform in ["douyin", "bilibili", "unknown"]:
        adapter = ProviderAdapter(config(), platform, http)
        assert adapter.provider_http is adapter.http is http


@pytest.mark.parametrize("blocked_read", [0, 1], ids=["headers", "body"])
@pytest.mark.parametrize("cancel", [False, True], ids=["total-deadline", "caller-cancel"])
async def test_provider_wire_headers_and_body_obey_original_deadline_and_close(
    install_provider_wire, blocked_read, cancel
):
    wire = ProviderBudgetWire(provider_wire_chunks(), blocked_read=blocked_read)
    connections = install_provider_wire(wire)
    adapter = ProviderAdapter(config(), "douyin")
    deadline = Deadline(2 if cancel else 0.15)
    task = asyncio.create_task(adapter.parse(DOUYIN, deadline))
    await asyncio.wait_for(wire.blocked.wait(), 1)
    if cancel:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    else:
        with pytest.raises(AppError, match="UPSTREAM_TIMEOUT"):
            await task
        with pytest.raises(AppError, match="UPSTREAM_TIMEOUT"):
            deadline.remaining()
    assert wire._closed and len(connections) == 1
    assert wire.read_timeouts == [20] * (blocked_read + 1)
    writes = b"".join(wire.writes)
    assert writes.count(b"GET ") == 1 and b"/api/svparse?" in writes
    assert b"/api/dyjx" not in writes and b"media.example" not in writes
