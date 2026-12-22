"""Unified async job store and multi-account failover executor for long-running tasks.

Used by Video Generation (Veo), Music Generation (Lyria), and Deep Research.
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypeVar

from gemini_webapi_proxy.client.pool import (
    acquire_failover_candidates,
    get_client,
    get_client_for_slot,
    has_multi_accounts,
    record_slot_failure,
    record_slot_success,
)
from gemini_webapi_proxy.config import Settings

logger = logging.getLogger(__name__)
T = TypeVar("T")


def snapshot_chat_ids(client: Any) -> set[str]:
    """Best-effort snapshot of existing Gemini chat IDs before launching an async tool."""
    clear_cid = getattr(client, "clear_last_polled_cid", None)
    if callable(clear_cid):
        clear_cid()
    list_chats = getattr(client, "list_chats", None)
    if list_chats is None:
        return set()
    try:
        chats = list_chats() or []
        return {str(getattr(c, "cid", "")) for c in chats if getattr(c, "cid", None)}
    except Exception:
        return set()


def _is_incomplete_process_session_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return (
        "processsession completed without producing any output" in msg
        or "processsession stream ended before the turn completed" in msg
    )


async def recover_async_generation(
    client: Any,
    known_cids: set[str],
    *,
    chat: Any = None,
    timeout: float = 300.0,
    poll_interval: float = 6.0,
    on_poll: Callable[[str, int], None] | None = None,
) -> Any | None:
    """Recover a slow server-side Gemini turn (Veo video / Lyria music / Deep Research).

    Upstream ``gemini-webapi`` checks ``read_chat(cid)`` only once when
    ``processSession`` closes before a long-running generation finishes.
    We locate the newly created ``cid`` and poll ``fetch_latest_chat_response``
    until Gemini marks the turn complete (``completion_status == 2``) or
    ``timeout`` expires.
    """
    fetch_latest = getattr(client, "fetch_latest_chat_response", None)
    if fetch_latest is None:
        return None

    cid = str(getattr(chat, "cid", "") or "") or str(getattr(client, "last_polled_cid", "") or "")
    if not cid:
        refresh_chats = getattr(client, "refresh_chats", None)
        try:
            fresh = (
                await refresh_chats()
                if callable(refresh_chats)
                else (getattr(client, "list_chats", list)() or [])
            )
            for item in fresh or []:
                item_cid = str(getattr(item, "cid", "") or "")
                if item_cid and item_cid not in known_cids:
                    cid = item_cid
                    break
        except Exception as exc:
            logger.debug("recover_async_generation refresh_chats failed: %s", exc)
    if not cid:
        return None

    logger.info("Polling slow Gemini server-side turn cid=%s (timeout=%.0fs)", cid, timeout)
    start = time.monotonic()
    deadline = start + max(timeout, 10.0)
    while time.monotonic() < deadline:
        try:
            recovered = await fetch_latest(cid, limit=10)
            if recovered is not None:
                return recovered
        except Exception as exc:
            logger.debug("recover_async_generation poll cid=%s error: %s", cid, exc)
        elapsed = time.monotonic() - start
        if on_poll is not None:
            pct = min(65, 20 + int((elapsed / max(timeout, 1.0)) * 45))
            on_poll(cid, pct)
        await asyncio.sleep(min(poll_interval, max(1.0, deadline - time.monotonic())))
    return None


async def execute_with_failover(
    settings: Settings,
    fn: Callable[[Any], Awaitable[T]],
    *,
    operation: str = "request",
) -> T:
    """Run ``fn(client)`` with automatic multi-account failover when pool has >1 account."""
    if has_multi_accounts(settings):
        candidates = await acquire_failover_candidates(settings)
        last_exc: Exception | None = None
        for idx, slot in enumerate(candidates):
            try:
                client = await get_client_for_slot(slot, settings)
                result = await fn(client)
                await record_slot_success(slot, client=client)
                return result
            except Exception as exc:
                last_exc = exc
                should_failover, _ = await record_slot_failure(slot, exc, settings)
                if not should_failover or idx + 1 >= len(candidates):
                    raise
                logger.warning(
                    "%s_account_failover from=%s next=%s reason=%s",
                    operation,
                    slot.account_id,
                    candidates[idx + 1].account_id,
                    str(exc)[:140],
                )
        if last_exc is not None:
            raise last_exc

    client = await get_client(settings)
    return await fn(client)


@dataclass
class MediaJob:
    """Tracks one asynchronous generation / research job and its local artifacts."""

    id: str
    kind: str  # video | music | research
    model: str
    prompt: str
    status: str = "queued"
    created_at: int = field(default_factory=lambda: int(time.time()))
    completed_at: int | None = None
    progress: int = 0
    params: dict[str, Any] = field(default_factory=dict)
    text: str | None = None
    files: dict[str, Path] = field(default_factory=dict)  # e.g. {"video": Path, "thumbnail": Path}
    data: dict[str, Any] = field(default_factory=dict)  # extra structured data (plan, report, cid)
    error: dict[str, Any] | None = None
    artifact_dir: Path | None = None
    task: asyncio.Task[Any] | None = field(default=None, repr=False)
    internal: dict[str, Any] = field(default_factory=dict, repr=False)  # non-serializable refs


class JobStore:
    """Process-local async job registry with disk artifact management."""

    def __init__(self) -> None:
        self._jobs: dict[str, MediaJob] = {}

    def create(
        self,
        *,
        kind: str,
        prefix: str,
        model: str,
        prompt: str,
        params: dict[str, Any] | None = None,
        artifacts_root: Path | None = None,
    ) -> MediaJob:
        job_id = f"{prefix}_{uuid.uuid4().hex[:16]}"
        artifact_dir = (artifacts_root / job_id) if artifacts_root is not None else None
        job = MediaJob(
            id=job_id,
            kind=kind,
            model=model,
            prompt=prompt,
            status="queued",
            params=dict(params or {}),
            artifact_dir=artifact_dir,
        )
        self._jobs[job_id] = job
        return job

    def get(self, job_id: str, *, kind: str | None = None) -> MediaJob | None:
        job = self._jobs.get(job_id)
        if job is None:
            return None
        if kind is not None and job.kind != kind:
            return None
        return job

    def list(self, *, kind: str | None = None) -> list[MediaJob]:
        jobs = list(self._jobs.values())
        if kind is not None:
            jobs = [j for j in jobs if j.kind == kind]
        return sorted(jobs, key=lambda j: j.created_at, reverse=True)

    def delete(self, job_id: str, *, kind: str | None = None) -> bool:
        job = self.get(job_id, kind=kind)
        if job is None:
            return False
        if job.task is not None and not job.task.done():
            job.task.cancel()
        if job.artifact_dir is not None and job.artifact_dir.exists():
            shutil.rmtree(job.artifact_dir, ignore_errors=True)
        self._jobs.pop(job_id, None)
        return True

    def prune_expired(self, ttl_seconds: int) -> int:
        if ttl_seconds <= 0:
            return 0
        now = int(time.time())
        removed = 0
        for job_id, job in list(self._jobs.items()):
            if job.status in {"completed", "failed"}:
                ref_ts = job.completed_at or job.created_at
                if now - ref_ts > ttl_seconds and self.delete(job_id):
                    removed += 1
        return removed

    def clear(self) -> None:
        for job_id in list(self._jobs.keys()):
            self.delete(job_id)


job_store = JobStore()
