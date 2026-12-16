"""FastAPI application factory."""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from uuid import uuid4

from fastapi import FastAPI, Request
from starlette.responses import Response

from app.api.error_handlers import error_response, install_error_handlers
from app.api.media_routes import MediaService
from app.api.media_routes import router as media_router
from app.api.routes import router
from app.config import Settings
from app.errors import AppError
from app.services.media_tickets import MediaTickets
from app.services.parse_service import ParseService
from app.services.telemetry import Trace, emit

MAX_REQUEST_BYTES = 8 * 1024
logger = logging.getLogger("parser_video")


def configure_logging() -> None:
    if not logging.getLogger().handlers:
        logging.basicConfig(level=logging.INFO, format="%(message)s")


def create_app(
    settings: Settings | None = None, parse_service: ParseService | None = None
) -> FastAPI:
    configure_logging()
    resolved_settings = settings or Settings.from_env()
    app = FastAPI(
        title="统一 VPS 媒体解析与中转 API",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.settings = resolved_settings
    app.state.parse_service = parse_service or ParseService(resolved_settings)
    app.state.media_tickets = MediaTickets(resolved_settings)
    app.state.media_service = MediaService(resolved_settings)

    @app.middleware("http")
    async def request_boundary(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.request_id = str(uuid4())
        started = time.monotonic()
        request.state.request_started = started

        def finalize(response: Response) -> Response:
            response.headers["X-Request-ID"] = request.state.request_id
            event: dict[str, object] = {
                "event": "request_complete",
                "request_id": request.state.request_id,
                "method": request.method,
                "path": "/api/v1/media/:resource"
                if request.url.path.startswith("/api/v1/media/")
                else request.url.path,
                "status": response.status_code,
                "duration_ms": round((time.monotonic() - started) * 1000, 2),
                "outcome_code": getattr(request.state, "outcome_code", "OK"),
            }
            note_id = getattr(request.state, "note_id", None)
            if note_id is not None:
                event["note_id"] = note_id
            cache_result = getattr(request.state, "cache_result", None)
            if cache_result is not None:
                event["cache"] = cache_result
            admission = getattr(app.state.parse_service, "admission", None)
            if admission is not None:
                event["upstream_active"] = admission.active
                event["upstream_waiting"] = admission.waiting
            emit(event)
            return response

        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > MAX_REQUEST_BYTES:
                    return finalize(
                        error_response(
                            request,
                            AppError("INPUT_TOO_LARGE", 413, detail="request body exceeds 8 KiB"),
                        )
                    )
            except ValueError:
                return finalize(
                    error_response(
                        request,
                        AppError("INVALID_REQUEST", 400, detail="invalid Content-Length"),
                    )
                )
        if request.method not in {"GET", "HEAD"}:
            chunks: list[bytes] = []
            total = 0
            while True:
                message = await request.receive()
                chunk = message.get("body", b"")
                if not isinstance(chunk, bytes):
                    return finalize(
                        error_response(
                            request,
                            AppError("INVALID_REQUEST", 400, detail="invalid request body"),
                        )
                    )
                total += len(chunk)
                if total > MAX_REQUEST_BYTES:
                    return finalize(
                        error_response(
                            request,
                            AppError("INPUT_TOO_LARGE", 413, detail="request body exceeds 8 KiB"),
                        )
                    )
                chunks.append(chunk)
                if not message.get("more_body", False):
                    break
            body = b"".join(chunks)
            replayed = False

            async def replay_body() -> dict[str, object]:
                nonlocal replayed
                if replayed:
                    return {"type": "http.request", "body": b"", "more_body": False}
                replayed = True
                return {"type": "http.request", "body": body, "more_body": False}

            request._receive = replay_body
        if request.url.path in {"/api/v1/parse", "/api/v1/xiaohongshu/parse"}:
            async with Trace(
                resolved_settings, "parse", request.state.request_id, began=started
            ) as trace:
                response = await call_next(request)
                trace.outcome = getattr(
                    request.state,
                    "outcome_code",
                    "OK" if response.status_code < 400 else "HTTP_ERROR",
                )
                return finalize(response)
        response = await call_next(request)
        if (
            request.url.path.startswith("/api/v1/media/")
            and response.status_code >= 400
            and not getattr(request.state, "media_trace_started", False)
        ):
            # Credential/rate rejection has no source lifetime or downstream send measurement.
            async with Trace(
                resolved_settings, "media_rejected", request.state.request_id, began=started
            ) as trace:
                trace.data["method"] = request.method
                trace.outcome = getattr(request.state, "outcome_code", "HTTP_ERROR")
        return finalize(response)

    install_error_handlers(app)
    app.include_router(router)
    app.include_router(media_router)
    return app
