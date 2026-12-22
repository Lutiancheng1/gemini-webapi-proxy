"""Multi-account Gemini cookie pool with circuit-breaker cooldown and failover.

Stores sanitized account definitions in ``<GOP_DATA_DIR>/accounts.json`` (mode
``0600``). When multiple accounts are configured, requests automatically rotate
across healthy slots and fail over to the next account when an account hits a
transient 500, turn tool-call limit, rate limit, refusal, or auth expiry.

Single-account setups without ``accounts.json`` continue to work identically via
the legacy ``runtime.env`` / browser / env cookie source.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from gemini_webapi.exceptions import (
    AuthError,
    TemporarilyBlockedError,
    UsageLimitExceededError,
)
from gemini_webapi.exceptions import TimeoutError as GeminiTimeoutError

from gemini_webapi_proxy.client.webapi import WebAPIClient
from gemini_webapi_proxy.config import Settings
from gemini_webapi_proxy.cookies import CookieBundle
from gemini_webapi_proxy.errors import CookieExpiredError, UpstreamRefusalError
from gemini_webapi_proxy.utils.cookies import parse_cookie_string
from gemini_webapi_proxy.utils.upstream_refusal import (
    looks_like_image_refusal,
    looks_like_upstream_refusal,
)

logger = logging.getLogger(__name__)

_ACCOUNT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

_AUTH_FAIL_MARKERS = (
    "unauthenticated",
    "permission denied",
    "cookies have expired",
    "cookie expired",
    "not authenticated",
    "session is not authenticated",
)

_TRANSIENT_FAIL_MARKERS = (
    "tool call limit",
    "tool-call limit",
    "i encountered an error",
    "i seem to be encountering an error",
    "processsession completed without producing any output",
    "limit resets",
    "usage in settings",
    "额度",
    "rate limit",
    "temporarily blocked",
    "try again",
    "video generation quota",
    "image generation quota",
    "out of quota",
    "1053",
    "1056",
)


def normalize_account_id(raw: str) -> str:
    cleaned = (raw or "").strip()
    if not _ACCOUNT_ID_RE.match(cleaned):
        raise ValueError(
            "account_id must be 1-64 chars matching [A-Za-z0-9._-] starting with alphanumeric"
        )
    return cleaned


def clean_cookie_header(raw_cookies: str) -> tuple[str, dict[str, str], CookieBundle]:
    cleaned = (raw_cookies or "").strip()
    if cleaned.lower().startswith("cookie:"):
        cleaned = cleaned.split(":", 1)[1].strip()
    cookie_map = parse_cookie_string(cleaned)
    psid = cookie_map.get("__Secure-1PSID", "").strip()
    if not psid:
        raise ValueError("Cookie header must contain __Secure-1PSID")
    psidts = cookie_map.get("__Secure-1PSIDTS", "").strip()
    normalized_raw = "; ".join(f"{k}={v}" for k, v in cookie_map.items() if k and v)
    return normalized_raw, cookie_map, CookieBundle(psid=psid, psidts=psidts, extras=cookie_map)


def extract_remaining_credits(usage_info: Any) -> str | None:
    if not isinstance(usage_info, dict):
        return None
    pools = usage_info.get("pools")
    if not isinstance(pools, list):
        return None
    for preferred in ("GXU_FIVE_HOURLY", "BOUNDED_CAP_DAILY", "GXU_WEEKLY"):
        for item in pools:
            if isinstance(item, dict) and item.get("pool_type") == preferred:
                rem = item.get("remaining_credits")
                if rem is not None:
                    return f"{preferred}:{rem}"
    for item in pools:
        if isinstance(item, dict) and item.get("remaining_credits") is not None:
            return str(item.get("remaining_credits"))
    return None


def classify_failure(exc: Exception) -> tuple[bool, bool]:
    """Return ``(should_failover, is_auth_failure)`` for an account execution error."""
    if isinstance(exc, (AuthError, CookieExpiredError)):
        return True, True
    if isinstance(
        exc,
        (
            UsageLimitExceededError,
            TemporarilyBlockedError,
            UpstreamRefusalError,
            asyncio.TimeoutError,
            TimeoutError,
            GeminiTimeoutError,
        ),
    ):
        text = str(exc).lower()
        return True, any(m in text for m in _AUTH_FAIL_MARKERS)

    text = str(exc or "")
    lower = text.lower()
    if any(m in lower for m in _AUTH_FAIL_MARKERS):
        return True, True
    if any(m in lower for m in _TRANSIENT_FAIL_MARKERS):
        return True, False
    if looks_like_image_refusal(text) or looks_like_upstream_refusal(text):
        return True, False
    return False, False


@dataclass
class AccountSlot:
    account_id: str
    cookies_raw: str
    label: str = ""
    auth_user: int = 0
    enabled: bool = True
    priority: int = 100
    proxy: str | None = None
    # Runtime-only fields
    client: WebAPIClient | None = field(default=None, repr=False)
    status: str = "idle"  # idle | ready | cooldown | unauthenticated | disabled | error
    cooldown_until: float = 0.0
    last_error: str | None = None
    last_used_at: float | None = None
    updated_at: float = field(default_factory=time.time)
    success_count: int = 0
    failure_count: int = 0
    remaining_credits: str | None = None
    account_status: str | None = None

    def cookie_count(self) -> int:
        return len(parse_cookie_string(self.cookies_raw)) if self.cookies_raw else 0

    def is_cooling_down(self, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        return self.cooldown_until > now

    def cooldown_remaining_seconds(self, now: float | None = None) -> int:
        now = time.time() if now is None else now
        rem = self.cooldown_until - now
        return max(0, int(rem + 0.999)) if rem > 0 else 0

    def to_public_dict(self, now: float | None = None) -> dict[str, Any]:
        now = time.time() if now is None else now
        cooling = self.is_cooling_down(now)
        effective_status = self.status
        if not self.enabled:
            effective_status = "disabled"
        elif cooling and effective_status not in {"unauthenticated"}:
            effective_status = "cooldown"
        elif not cooling and effective_status == "cooldown":
            effective_status = "ready" if self.client is not None else "idle"
        return {
            "account_id": self.account_id,
            "label": self.label or self.account_id,
            "auth_user": self.auth_user,
            "enabled": self.enabled,
            "priority": self.priority,
            "has_custom_proxy": bool(self.proxy),
            "cookie_count": self.cookie_count(),
            "status": effective_status,
            "account_status": self.account_status,
            "cooldown_remaining_seconds": self.cooldown_remaining_seconds(now),
            "cooldown_until": int(self.cooldown_until) if cooling else None,
            "remaining_credits": self.remaining_credits,
            "success_count": self.success_count,
            "failure_count": self.failure_count,
            "last_error": self.last_error,
            "last_used_at": int(self.last_used_at) if self.last_used_at else None,
            "updated_at": int(self.updated_at),
            "initialized": self.client is not None,
        }

    def to_storage_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "account_id": self.account_id,
            "label": self.label or self.account_id,
            "cookies": self.cookies_raw,
            "auth_user": self.auth_user,
            "enabled": self.enabled,
            "priority": self.priority,
        }
        if self.proxy:
            data["proxy"] = self.proxy
        return data


class AccountPool:
    """In-memory + JSON-persisted multi-account pool."""

    def __init__(self) -> None:
        self._slots: dict[str, AccountSlot] = {}
        self._rr_cursor: int = 0
        self._loaded_path: Path | None = None
        self._lock = asyncio.Lock()

    def clear_memory(self) -> None:
        self._slots.clear()
        self._rr_cursor = 0
        self._loaded_path = None

    def load_from_disk(self, path: Path, *, force: bool = False) -> int:
        if not force and self._loaded_path == path:
            return len(self._slots)
        self._loaded_path = path
        if not path.is_file():
            return len(self._slots)
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("Failed to read accounts file %s: %s", path, exc)
            return len(self._slots)

        entries = raw.get("accounts") if isinstance(raw, dict) else raw
        if not isinstance(entries, list):
            return len(self._slots)

        loaded = 0
        for item in entries:
            if not isinstance(item, dict):
                continue
            raw_id = str(item.get("account_id") or "").strip()
            raw_cookies = str(item.get("cookies") or "").strip()
            if not raw_id or not raw_cookies:
                continue
            try:
                account_id = normalize_account_id(raw_id)
                normalized_raw, _, _ = clean_cookie_header(raw_cookies)
            except ValueError as exc:
                logger.warning("Skipping invalid account entry '%s': %s", raw_id, exc)
                continue
            existing = self._slots.get(account_id)
            if existing is not None and existing.cookies_raw == normalized_raw:
                # Preserve live runtime client/counters if cookies unchanged
                existing.label = str(item.get("label") or existing.label or account_id)
                existing.enabled = bool(item.get("enabled", True))
                existing.priority = int(item.get("priority", 100))
                existing.auth_user = max(0, int(item.get("auth_user", 0)))
                existing.proxy = str(item.get("proxy")).strip() if item.get("proxy") else None
                loaded += 1
                continue
            self._slots[account_id] = AccountSlot(
                account_id=account_id,
                cookies_raw=normalized_raw,
                label=str(item.get("label") or account_id),
                auth_user=max(0, int(item.get("auth_user", 0))),
                enabled=bool(item.get("enabled", True)),
                priority=int(item.get("priority", 100)),
                proxy=str(item.get("proxy")).strip() if item.get("proxy") else None,
                status="disabled" if not bool(item.get("enabled", True)) else "idle",
            )
            loaded += 1
        return loaded

    def persist_to_disk(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "updated_at": int(time.time()),
            "accounts": [
                slot.to_storage_dict()
                for slot in sorted(
                    self._slots.values(),
                    key=lambda s: (-s.priority, s.account_id),
                )
            ],
        }
        serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        fd, tmp_name = tempfile.mkstemp(prefix=".accounts-", suffix=".tmp", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(serialized)
            os.chmod(tmp_name, 0o600)
            os.replace(tmp_name, path)
            os.chmod(path, 0o600)
        finally:
            if os.path.exists(tmp_name):
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
        self._loaded_path = path
        return path

    def list_slots(self) -> list[AccountSlot]:
        return sorted(self._slots.values(), key=lambda s: (-s.priority, s.account_id))

    def get_slot(self, account_id: str) -> AccountSlot | None:
        return self._slots.get(account_id)

    def enabled_count(self) -> int:
        return sum(1 for s in self._slots.values() if s.enabled)

    def has_multi_accounts(self) -> bool:
        return self.enabled_count() >= 2

    def upsert_slot(
        self,
        *,
        account_id: str,
        cookies_raw: str,
        label: str | None = None,
        auth_user: int = 0,
        enabled: bool = True,
        priority: int = 100,
        proxy: str | None = None,
    ) -> tuple[AccountSlot, WebAPIClient | None]:
        aid = normalize_account_id(account_id)
        normalized_raw, _, _ = clean_cookie_header(cookies_raw)
        old = self._slots.get(aid)
        old_client = old.client if old is not None else None
        slot = AccountSlot(
            account_id=aid,
            cookies_raw=normalized_raw,
            label=(label or (old.label if old else "") or aid).strip(),
            auth_user=max(0, int(auth_user)),
            enabled=bool(enabled),
            priority=int(priority),
            proxy=proxy.strip() if isinstance(proxy, str) and proxy.strip() else None,
            status="disabled" if not enabled else "idle",
            cooldown_until=0.0,
            last_error=None,
            updated_at=time.time(),
        )
        self._slots[aid] = slot
        return slot, old_client

    def remove_slot(self, account_id: str) -> AccountSlot | None:
        return self._slots.pop(account_id, None)

    def select_candidates(
        self,
        *,
        strategy: str = "round_robin",
        now: float | None = None,
    ) -> list[AccountSlot]:
        """Return ordered candidate slots: healthy first, then soonest-recovering cooldown slots."""
        now = time.time() if now is None else now
        enabled = [s for s in self._slots.values() if s.enabled]
        if not enabled:
            return []

        healthy = [s for s in enabled if not s.is_cooling_down(now)]
        cooled = [s for s in enabled if s.is_cooling_down(now)]

        if strategy == "priority":
            healthy.sort(key=lambda s: (-s.priority, s.last_used_at or 0.0, s.account_id))
        else:
            # Round-robin across enabled healthy slots (sorted deterministically by priority/id)
            healthy.sort(key=lambda s: (-s.priority, s.account_id))
            if len(healthy) > 1:
                offset = self._rr_cursor % len(healthy)
                healthy = healthy[offset:] + healthy[:offset]
                self._rr_cursor = (self._rr_cursor + 1) % max(len(healthy), 1)

        # Cooled accounts sorted by non-unauthenticated first, then soonest cooldown expiry
        cooled.sort(key=lambda s: (s.status == "unauthenticated", s.cooldown_until, s.account_id))
        # Prefer healthy slots; if none healthy, still return soonest non-unauthenticated cooled slot
        # (or soonest slot overall) so callers get a clear error or recovery attempt.
        if healthy:
            return healthy
        return cooled

    def mark_success(self, slot: AccountSlot, client: WebAPIClient | None = None) -> None:
        now = time.time()
        slot.last_used_at = now
        slot.success_count += 1
        slot.cooldown_until = 0.0
        slot.last_error = None
        slot.status = "ready"
        active = client or slot.client
        if active is not None:
            st = getattr(active, "account_status", None)
            if st is not None:
                slot.account_status = getattr(st, "name", str(st))
            rem = extract_remaining_credits(getattr(active, "usage_info", None))
            if rem is not None:
                slot.remaining_credits = rem

    def mark_failure(
        self,
        slot: AccountSlot,
        exc: Exception,
        settings: Settings,
        *,
        is_auth_failure: bool = False,
        now: float | None = None,
    ) -> float:
        now = time.time() if now is None else now
        slot.last_used_at = now
        slot.failure_count += 1
        slot.last_error = str(exc)[:300]
        cooldown_secs = (
            settings.account_auth_cooldown_seconds
            if is_auth_failure
            else settings.account_cooldown_seconds
        )
        slot.cooldown_until = now + max(1.0, float(cooldown_secs))
        slot.status = "unauthenticated" if is_auth_failure else "cooldown"
        if is_auth_failure:
            slot.account_status = "UNAUTHENTICATED"
        logger.warning(
            "account_circuit_open id=%s auth_failure=%s cooldown=%.0fs error=%s",
            slot.account_id,
            is_auth_failure,
            cooldown_secs,
            slot.last_error[:160],
        )
        return slot.cooldown_until

    def summary(self, now: float | None = None) -> dict[str, Any]:
        now = time.time() if now is None else now
        slots = self.list_slots()
        enabled = [s for s in slots if s.enabled]
        available = [
            s for s in enabled if not s.is_cooling_down(now) and s.status != "unauthenticated"
        ]
        cooling = [s for s in enabled if s.is_cooling_down(now)]
        return {
            "total_accounts": len(slots),
            "enabled_accounts": len(enabled),
            "available_accounts": len(available),
            "cooling_down_accounts": len(cooling),
            "accounts": [s.to_public_dict(now) for s in slots],
        }
