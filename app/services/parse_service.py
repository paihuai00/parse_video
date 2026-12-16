"""Compose deadline, rate, cache, coalescing, parsing, and admission."""

from __future__ import annotations

import asyncio
import hashlib
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

from app.config import Settings
from app.errors import AppError
from app.models import InternalNote
from app.parser.adapters import Adapter, PageFetcher, Platform, XiaohongshuAdapter
from app.parser.client import Deadline
from app.parser.providers import ProviderAdapter
from app.services.admission import AdmissionController
from app.services.cache import CacheEntry, ResultCache
from app.services.rate_limit import RateLimiter
from app.services.telemetry import Trace, current, stage


@dataclass(frozen=True)
class ServiceResult:
    note: InternalNote
    parsed_at: datetime
    expires_at: datetime
    cache_hit: bool


@dataclass
class InFlight:
    task: asyncio.Task[CacheEntry]
    waiters: int = 0
    trace: Trace | None = None


class ParseService:
    def __init__(self, settings: Settings, client: PageFetcher | None = None) -> None:
        self.settings = settings
        self.adapters: dict[Platform, Adapter] = {
            "xiaohongshu": XiaohongshuAdapter(settings, client),
            "douyin": ProviderAdapter(settings, "douyin"),
            "bilibili": ProviderAdapter(settings, "bilibili"),
            "unknown": ProviderAdapter(settings, "unknown"),
        }
        self.cache = ResultCache(settings.cache_ttl_seconds, settings.cache_max_entries)
        self.rate_limiter = RateLimiter(settings.rate_limit_per_minute)
        self.admission = AdmissionController(
            settings.upstream_concurrency, settings.queue_capacity, settings.queue_wait_seconds
        )
        self._inflight: dict[str, InFlight] = {}
        self._inflight_lock = asyncio.Lock()

    async def parse(
        self,
        raw_url: str,
        refresh: bool,
        api_key: str,
        platform: Platform = "xiaohongshu",
    ) -> ServiceResult:
        caller = current.get()
        key_id = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
        self.rate_limiter.check(key_id)
        adapter = self.adapters[platform]
        key = adapter.cache_identity(raw_url)
        if not refresh:
            with stage("cache_lookup"):
                cached = self.cache.get(key)
            if cached:
                if caller:
                    caller.data["cache"] = "hit"
                return ServiceResult(cached.value, cached.parsed_at, cached.expires_at, True)

        deadline = Deadline(self.settings.request_timeout_seconds)
        flight_key = f"refresh:{key}" if refresh else key
        is_follower = False
        async with self._inflight_lock:
            flight = self._inflight.get(flight_key)
            if flight is None:
                if (
                    len(self._inflight)
                    >= self.settings.upstream_concurrency + self.settings.queue_capacity
                ):
                    raise AppError("BUSY", 503, True, "in-flight table is full", 2)
                work = Trace(self.settings, "work", str(uuid4()))
                task = asyncio.create_task(self._run_leader(adapter, raw_url, key, deadline, work))
                flight = InFlight(task=task, trace=work)
                self._inflight[flight_key] = flight
            else:
                is_follower = True
            flight.waiters += 1
            if caller:
                caller.work = flight.trace
                caller.data.update(
                    cache="miss",
                    coalesced=is_follower,
                    parse_work_id=flight.trace.data["request_id"] if flight.trace else None,
                )
                caller.phase = "shared_wait" if is_follower else "work_wait"

        try:
            with stage("shared_wait" if is_follower else "work_wait"):
                if is_follower:
                    async with self.admission.waiter():
                        entry = await asyncio.wait_for(
                            asyncio.shield(flight.task), deadline.remaining()
                        )
                else:
                    entry = await asyncio.wait_for(
                        asyncio.shield(flight.task), deadline.remaining()
                    )
                return ServiceResult(entry.value, entry.parsed_at, entry.expires_at, False)
        except TimeoutError as exc:
            raise AppError("UPSTREAM_TIMEOUT", 504, True, "caller deadline exceeded") from exc
        finally:
            orphaned_task: asyncio.Task[CacheEntry] | None = None
            async with self._inflight_lock:
                flight.waiters -= 1
                if flight.waiters == 0:
                    if not flight.task.done():
                        flight.task.cancel()
                        orphaned_task = flight.task
                    self._inflight.pop(flight_key, None)
            if orphaned_task is not None:
                with suppress(asyncio.CancelledError, Exception):
                    await orphaned_task

    async def _run_leader(
        self, adapter: Adapter, raw_url: str, cache_identity: str, deadline: Deadline, work: Trace
    ) -> CacheEntry:
        token = current.set(work)
        try:
            with stage("parse_queue"):
                slot = self.admission.slot(deadline)
                await slot.__aenter__()
            try:
                with stage("provider_parse"):
                    note = await adapter.parse(raw_url, deadline)
                deadline.remaining()
                with stage("cache_write"):
                    return self.cache.put(cache_identity, note)
            finally:
                await slot.__aexit__(None, None, None)
        finally:
            current.reset(token)
