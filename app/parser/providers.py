"""Fixed third-party parse providers, isolated from native Douyin acquisition."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpcore

from app.config import Settings
from app.errors import AppError
from app.models import InternalCover, InternalImage, InternalNote, InternalVideo
from app.parser.client import Deadline
from app.parser.douyin.url_rules import parse_douyin_url
from app.parser.url_rules import resolve_public_addresses
from app.services.media_policy import public_http_parts, validate_media_url
from app.services.media_source import open_media_source
from app.services.safe_http import SafeHTTP, response_headers
from app.services.telemetry import attempt as observe_attempt
from app.services.telemetry import stage

PROVIDERS = {
    "douyin": ("bugpk_svparse", "ifphp", "bugpk_dyjx"),
    "bilibili": ("bilibili", "short_videos"),
    "unknown": ("short_videos",),
}

ENDPOINTS = {
    "bugpk_dyjx": "https://api.bugpk.cn/api/dyjx",
    "bugpk_svparse": "https://api.bugpk.cn/api/svparse",
    "ifphp": "https://api-new.ifphp.com/api/svparse",
    "bilibili": "https://api.bugpk.com/api/bilibili",
    "short_videos": "https://api.bugpk.com/api/short_videos",
}


def validate_input(raw_url: str, platform: str) -> None:
    parts = public_http_parts(raw_url)
    if platform == "douyin":
        parse_douyin_url(raw_url)
    elif platform == "bilibili" and parts.hostname not in {
        "b23.tv",
        "bilibili.com",
        "www.bilibili.com",
        "m.bilibili.com",
    }:
        raise AppError("INVALID_URL", 400)


def _text(value: object) -> str:
    return value[:8192] if isinstance(value, str) else ""


def _url(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return _text(
            value.get("url") or value.get("src") or value.get("image") or value.get("origin")
        )
    return ""


def _douyin_identity(data: dict[str, Any]) -> str | None:
    extra = data.get("extra")
    if extra is not None and not isinstance(extra, dict):
        raise AppError("PARSE_FAILED", 502)
    identities: list[str] = []
    for value in (data.get("aweme_id"), (extra or {}).get("aweme_id")):
        if value is None:
            continue
        if (
            not isinstance(value, str | int)
            or isinstance(value, bool)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", str(value))
        ):
            raise AppError("PARSE_FAILED", 502)
        identities.append(str(value))
    if len(set(identities)) > 1:
        raise AppError("PARSE_FAILED", 502)
    return identities[0] if identities else None


def _align_compact_motion(images: list[str], motion: list[object]) -> list[object]:
    """Restore omitted slots using exact still-image URLs when supplied."""
    aligned: list[object] = [None] * len(images)
    for index, item in enumerate(motion):
        if item is None:
            continue
        cover = item.get("image") if isinstance(item, dict) else None
        if cover:
            matches = [slot for slot, image in enumerate(images) if image == cover]
            if len(matches) != 1:
                raise AppError("UNSUPPORTED_CONTENT", 422)
            index = matches[0]
        if aligned[index] is not None:
            raise AppError("UNSUPPORTED_CONTENT", 422)
        aligned[index] = item
    return aligned


class ProviderAdapter:
    def __init__(self, settings: Settings, platform: str, http: SafeHTTP | None = None) -> None:
        self.settings, self.platform = settings, platform
        self.http = http or SafeHTTP(
            settings.connect_timeout_seconds, settings.connect_timeout_seconds
        )
        # Gateway parsing can take longer than a TCP connect. The surrounding parse
        # deadline still bounds the complete fetch, normalization and media probes.
        self.provider_http = self.http
        if platform == "douyin" and http is None:
            self.provider_http = SafeHTTP(
                settings.connect_timeout_seconds, settings.request_timeout_seconds
            )

    def cache_identity(self, raw_url: str) -> str:
        validate_input(raw_url, self.platform)
        return f"providers-v1:{self.platform}:{hashlib.sha256(raw_url.encode()).hexdigest()}"

    async def parse(self, raw_url: str, deadline: Deadline) -> InternalNote:
        validate_input(raw_url, self.platform)
        parts = public_http_parts(raw_url)
        # Even generic share URLs must not designate private destinations. We never fetch them.
        await asyncio.wait_for(
            resolve_public_addresses(
                parts.hostname or "", parts.port or (443 if parts.scheme == "https" else 80)
            ),
            deadline.remaining(),
        )
        for provider in PROVIDERS[self.platform]:
            for attempt in range(2):
                try:
                    with observe_attempt(provider, attempt + 1), stage("provider_attempt"):
                        async with asyncio.timeout(deadline.remaining()):
                            with stage("provider_fetch"):
                                data = await self.fetch(provider, raw_url)
                            with stage("normalize"):
                                result = await self.normalize(data, raw_url, deadline)
                            deadline.remaining()
                            return result
                except AppError as exc:
                    if exc.code in {
                        "INVALID_URL",
                        "MEDIA_SOURCE_INVALID",
                        "MEDIA_SOURCE_FORBIDDEN",
                        "UNAUTHORIZED",
                        "PROVIDER_ACCESS_DENIED",
                    }:
                        raise
                    if not exc.retryable or attempt == 1:
                        break
                except (
                    httpcore.NetworkError,
                    httpcore.ProtocolError,
                    httpcore.TimeoutException,
                    TimeoutError,
                ):
                    deadline.remaining()
                    if attempt == 1:
                        break
        raise AppError("PROVIDER_EXHAUSTED", 502, True)

    async def fetch(self, provider: str, raw_url: str) -> dict[str, Any]:
        headers = [(b"Accept", b"application/json"), (b"Accept-Encoding", b"identity")]
        key = ""
        if provider == "ifphp":
            key = self.settings.ifphp_api_key
        elif provider in {"bugpk_dyjx", "bugpk_svparse"}:
            key = self.settings.bugpk_api_key
        if provider in {"bugpk_dyjx", "bugpk_svparse", "ifphp"}:
            if not key:
                raise AppError("PROVIDER_UNAVAILABLE", 503)
            headers.append((b"X-API-Key", key.encode("ascii")))
        endpoint = ENDPOINTS[provider]
        async with self.provider_http.stream(
            "GET", endpoint + "?" + urlencode({"url": raw_url}), headers
        ) as response:
            if response.status in {401, 403}:
                raise AppError("PROVIDER_ACCESS_DENIED", 502)
            if response.status != 200:
                raise AppError(
                    "PROVIDER_UNAVAILABLE", 502, response.status in {429, 500, 502, 503, 504}
                )
            values = response_headers(response)
            if values.get("content-encoding", "identity").lower() not in {"identity", ""}:
                raise AppError("PROVIDER_UNAVAILABLE", 502)
            body = bytearray()
            with stage("provider_read"):
                async for chunk in response.aiter_stream():
                    if len(body) + len(chunk) > self.settings.provider_max_json_bytes:
                        raise AppError("PROVIDER_UNAVAILABLE", 502)
                    body.extend(chunk)
            try:
                with stage("provider_decode"):
                    payload = json.loads(body)
            except (ValueError, RecursionError) as exc:
                raise AppError("PROVIDER_UNAVAILABLE", 502) from exc
            if (
                not isinstance(payload, dict)
                or payload.get("code") != 200
                or not isinstance(payload.get("data"), dict)
            ):
                raise AppError("PROVIDER_UNAVAILABLE", 502)
            return payload["data"]  # type: ignore[no-any-return]

    async def normalize(
        self, data: dict[str, Any], raw_url: str, deadline: Deadline | None = None
    ) -> InternalNote:
        # Only explicit provider identities; never hash a share token into a fake ID.
        identity = _douyin_identity(data) if self.platform == "douyin" else data.get("bvid")
        note_id = (
            str(identity)
            if isinstance(identity, str | int) and not isinstance(identity, bool)
            else None
        )
        if note_id is not None and not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", note_id):
            raise AppError("PARSE_FAILED", 502)
        if self.platform == "douyin":
            target_id = parse_douyin_url(raw_url).item_id
            if target_id and note_id and target_id != note_id:
                raise AppError("PARSE_FAILED", 502)
        image_values = data.get("images") or []
        if not isinstance(image_values, list) or len(image_values) > 128:
            raise AppError("MEDIA_NOT_FOUND", 502)
        images = [_url(value) for value in image_values]
        if any(not value for value in images):
            raise AppError("MEDIA_NOT_FOUND", 502)
        if any(
            isinstance(value, dict)
            and any(
                value.get(key)
                for key in ("live_video", "live_photo", "livePhotos", "video", "motion")
            )
            for value in image_values
        ):
            # Unknown per-slot schemas must not silently lose a motion rendition.
            raise AppError("UNSUPPORTED_CONTENT", 422)
        if (
            data.get("live_photo")
            and data.get("livePhotos")
            and data["live_photo"] != data["livePhotos"]
        ):
            raise AppError("UNSUPPORTED_CONTENT", 422)
        motion = data.get("live_photo", data.get("livePhotos", [])) or []
        if not isinstance(motion, list) or len(motion) > len(images):
            raise AppError("UNSUPPORTED_CONTENT", 422)
        if _text(data.get("type")).lower() == "live" and not any(motion):
            raise AppError("UNSUPPORTED_CONTENT", 422)
        if self.platform == "douyin" and 0 < len(motion) < len(images):
            motion = _align_compact_motion(images, motion)
        slots: list[InternalImage] = []
        for i, image in enumerate(images):
            validate_media_url(image, self.platform, "image")
            live_video = None
            if i < len(motion) and motion[i] is not None:
                item = motion[i]
                if not isinstance(item, dict) or not _url(item.get("video")):
                    raise AppError("UNSUPPORTED_CONTENT", 422)
                if item.get("image") and item["image"] != image:
                    raise AppError("UNSUPPORTED_CONTENT", 422)
                live_video = await self.video(_url(item["video"]))
            slots.append(InternalImage(image, None, None, i + 1, live_video))
        video_url = _url(data.get("url"))
        is_gallery = _text(data.get("type")).lower() in {"image", "images", "live"}
        videos: tuple[InternalVideo, ...] = ()
        if not is_gallery and video_url:
            if self.platform == "douyin" and not images and not motion:
                video = await self.select_douyin_video(
                    data,
                    video_url,
                    note_id,
                    deadline or Deadline(self.settings.request_timeout_seconds),
                )
            else:
                video = await self.video(video_url)
            videos = (video,)
        if not videos and not slots:
            raise AppError("MEDIA_NOT_FOUND", 502)
        # The public union cannot express unrelated mixed top-level media.
        if videos and slots:
            raise AppError("UNSUPPORTED_CONTENT", 422)
        cover_url = _url(data.get("cover"))
        cover = None
        if cover_url and videos:
            validate_media_url(cover_url, self.platform, "image")
            cover = InternalCover(cover_url, None, None)
        author_value = data.get("author")
        author = author_value if isinstance(author_value, dict) else {}
        user_value = data.get("user")
        user = user_value if isinstance(user_value, dict) else {}
        author_name = _text(author.get("name") or data.get("auther") or user.get("name"))
        avatar_url = _url(author.get("avatar") or data.get("avatar") or user.get("avatar"))
        avatar = None
        if avatar_url:
            try:
                validate_media_url(avatar_url, self.platform, "image")
            except AppError:
                # Optional unsupported avatars never fail the work or leak a raw URL.
                pass
            else:
                avatar = InternalCover(avatar_url, None, None)
        return InternalNote(
            note_id,
            _text(data.get("title")),
            "video" if videos else "image",
            tuple(slots),
            videos,
            cover,
            _text(data.get("desc") or data.get("description")),
            author_name,
            avatar,
        )

    async def select_douyin_video(
        self, data: dict[str, Any], main_url: str, note_id: str | None, deadline: Deadline
    ) -> InternalVideo:
        candidates = [main_url]
        backups = data.get("video_backup")
        if note_id and isinstance(backups, list):
            # Bound original positions, not the first two usable entries after filtering.
            candidates.extend(
                _url(item.get("url")) if isinstance(item, dict) else "" for item in backups[:2]
            )
        last_error: Exception | None = None
        for url in candidates:
            deadline.remaining()
            if not url:
                continue
            try:
                async with asyncio.timeout(deadline.remaining()):
                    video = await self.video(url, probe=True)
                deadline.remaining()
                return video
            except AppError as exc:
                if exc.code not in {
                    "MEDIA_UPSTREAM_BAD_RESPONSE",
                    "MEDIA_UPSTREAM_REJECTED",
                    "MEDIA_UPSTREAM_TIMEOUT",
                }:
                    raise
                last_error = exc
            except (
                httpcore.NetworkError,
                httpcore.ProtocolError,
                httpcore.TimeoutException,
                TimeoutError,
            ) as exc:
                last_error = exc
            deadline.remaining()
        if last_error is not None:
            raise last_error
        raise AppError("MEDIA_NOT_FOUND", 502)

    async def video(self, url: str, *, probe: bool = False) -> InternalVideo:
        validate_media_url(url, self.platform, "video")
        # Positive evidence for ambiguous provider URLs, not merely a declared type.
        if probe or not urlsplit(url).path.lower().endswith(".mp4"):
            with stage("media_probe"):
                async with open_media_source(self.http, self.settings, url, self.platform, "video"):
                    pass
        return InternalVideo(url, None, None, None, None, None, None)
