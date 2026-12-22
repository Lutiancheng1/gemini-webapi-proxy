"""Process-wide Gemini client pool (single-account & multi-account cookie pool).

Supports both:
- Legacy single-account mode (``runtime.env`` / browser / env / file cookies), and
- Multi-account cookie pool persisted in ``<GOP_DATA_DIR>/accounts.json`` (mode
  ``0600``) with automatic round-robin/priority selection, circuit-breaker
  cooldown on 403/500/rate-limit/auth errors, and transparent failover.
"""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from gemini_webapi_proxy.client.account_pool import (
    AccountPool,
    AccountSlot,
    classify_failure,
    clean_cookie_header,
    extract_remaining_credits,
    normalize_account_id,
)
from gemini_webapi_proxy.client.registry import ModelRegistry
from gemini_webapi_proxy.client.webapi import WebAPIClient
from gemini_webapi_proxy.config import Settings, get_settings
from gemini_webapi_proxy.cookies import CookieBundle, build_source
from gemini_webapi_proxy.cookies.session_bootstrap import bootstrap_browser_cookie_session

logger = logging.getLogger(__name__)

_client: WebAPIClient | None = None
_runtime_cookie_override: tuple[CookieBundle, int | None] | None = None
_lock = asyncio.Lock()
registry = ModelRegistry()
account_pool = AccountPool()


def _configure_botguard_env(settings: Settings) -> None:
    """Propagate BotGuard sidecar settings into process env before client init."""
    node_path = settings.resolved_botguard_node_path()
    if node_path and (
        settings.botguard_node_path or not os.environ.get("GEMINI_BOTGUARD_NODE_PATH")
    ):
        os.environ["GEMINI_BOTGUARD_NODE_PATH"] = node_path
    if settings.botguard_chrome:
        os.environ["GEMINI_BOTGUARD_CHROME"] = settings.botguard_chrome
    if settings.botguard_headless and not os.environ.get("GEMINI_BOTGUARD_HEADLESS"):
        os.environ["GEMINI_BOTGUARD_HEADLESS"] = settings.botguard_headless


async def _load_cookie_bundle(settings: Settings) -> tuple[CookieBundle, int]:
    """Resolve the active cookie bundle and ``auth_user`` slot."""
    if _runtime_cookie_override is not None:
        bundle, override_auth_user = _runtime_cookie_override
        auth_user = settings.auth_user if override_auth_user is None else override_auth_user
        return bundle, auth_user

    if settings.cookie_source == "browser":
        bootstrap_browser_cookie_session()
        bundle = await build_source("browser", browser=settings.browser).load()
        bootstrap_browser_cookie_session(psid=bundle.psid)
        return bundle, settings.auth_user

    bundle = await build_source(settings.cookie_source).load()
    return bundle, settings.auth_user


async def _create_and_init_client(
    settings: Settings,
    bundle: CookieBundle,
    *,
    auth_user: int,
    proxy: str | None = None,
) -> WebAPIClient:
    _configure_botguard_env(settings)
    client = WebAPIClient(
        cookies=bundle.to_cookie_dict(),
        proxy=proxy if proxy is not None else settings.http_proxy,
        authuser=auth_user,
        verify=settings.verify_ssl,
    )
    auto_refresh = settings.refresh_interval > 0
    refresh_seconds = float(settings.refresh_interval * 60) if auto_refresh else 86400.0
    try:
        await client.init(
            timeout=settings.init_timeout,
            auto_refresh=auto_refresh,
            refresh_interval=refresh_seconds,
        )
    except Exception:
        try:
            await client.close()
        except Exception:
            pass
        raise
    return client


def ensure_pool_loaded(settings: Settings | None = None, *, force: bool = False) -> AccountPool:
    settings = settings or get_settings()
    account_pool.load_from_disk(settings.accounts_path, force=force)
    return account_pool


def has_multi_accounts(settings: Settings | None = None) -> bool:
    ensure_pool_loaded(settings)
    return account_pool.has_multi_accounts()


def _sync_slot_metadata_from_client(slot: AccountSlot, client: WebAPIClient) -> None:
    st = getattr(client, "account_status", None)
    if st is not None:
        slot.account_status = getattr(st, "name", str(st))
        if slot.account_status.upper() == "UNAUTHENTICATED":
            slot.status = "unauthenticated"
        elif slot.enabled:
            slot.status = "ready"
    elif slot.enabled:
        slot.status = "ready"
    rem = extract_remaining_credits(getattr(client, "usage_info", None))
    if rem is not None:
        slot.remaining_credits = rem


async def get_client_for_slot(
    slot: AccountSlot,
    settings: Settings | None = None,
    *,
    force_reinit: bool = False,
) -> WebAPIClient:
    """Return an initialized WebAPIClient for a specific AccountSlot."""
    settings = settings or get_settings()
    if slot.client is not None and not force_reinit:
        return slot.client

    async with _lock:
        if slot.client is not None and not force_reinit:
            return slot.client
        old_client = slot.client
        _, _, bundle = clean_cookie_header(slot.cookies_raw)
        new_client = await _create_and_init_client(
            settings,
            bundle,
            auth_user=slot.auth_user,
            proxy=slot.proxy,
        )
        slot.client = new_client
        _sync_slot_metadata_from_client(slot, new_client)
        registry.load_file(settings.registry_path)
        registry.sync_from_client(new_client.raw_models())
        if old_client is not None:
            try:
                await old_client.close()
            except Exception:
                logger.warning("Failed to close previous client for slot '%s'", slot.account_id)
        return new_client


async def acquire_failover_candidates(settings: Settings | None = None) -> list[AccountSlot]:
    """Return ordered account slots for multi-account failover execution."""
    settings = settings or get_settings()
    ensure_pool_loaded(settings)
    return account_pool.select_candidates(strategy=settings.account_strategy)


async def record_slot_success(slot: AccountSlot, client: WebAPIClient | None = None) -> None:
    account_pool.mark_success(slot, client=client)


async def record_slot_failure(
    slot: AccountSlot,
    exc: Exception,
    settings: Settings | None = None,
) -> tuple[bool, bool]:
    """Classify failure, apply cooldown circuit breaker, and close auth-broken clients."""
    settings = settings or get_settings()
    should_failover, is_auth_failure = classify_failure(exc)
    if should_failover:
        account_pool.mark_failure(slot, exc, settings, is_auth_failure=is_auth_failure)
        if is_auth_failure and slot.client is not None:
            old_client = slot.client
            slot.client = None
            try:
                await old_client.close()
            except Exception:
                pass
    return should_failover, is_auth_failure


async def get_client(settings: Settings | None = None) -> WebAPIClient:
    global _client
    settings = settings or get_settings()
    ensure_pool_loaded(settings)

    # Multi-account / accounts.json path: pick best healthy slot
    candidates = account_pool.select_candidates(strategy=settings.account_strategy)
    if candidates:
        last_exc: Exception | None = None
        for slot in candidates:
            try:
                client = await get_client_for_slot(slot, settings)
                _client = client
                return client
            except Exception as exc:
                last_exc = exc
                await record_slot_failure(slot, exc, settings)
        if last_exc is not None:
            raise last_exc

    if _client is not None:
        return _client
    async with _lock:
        if _client is not None:
            return _client

        bundle, auth_user = await _load_cookie_bundle(settings)
        if not bundle.is_valid():
            raise RuntimeError("Cookie source returned an invalid bundle (no __Secure-1PSID)")

        client = await _create_and_init_client(settings, bundle, auth_user=auth_user)
        _client = client
        registry.load_file(settings.registry_path)
        registry.sync_from_client(client.raw_models())
        return _client


def _escape_env(value: str) -> str:
    if not value:
        return '""'
    if any(ch in value for ch in " \t#\"'"):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return value


def _persist_runtime_cookies(
    settings: Settings,
    cookie_map: dict[str, str],
    *,
    auth_user: int,
) -> Path:
    out_path = settings.data_dir / "runtime.env"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    raw_header = "; ".join(f"{k}={v}" for k, v in cookie_map.items() if k and v)
    psid = cookie_map.get("__Secure-1PSID", "")
    psidts = cookie_map.get("__Secure-1PSIDTS", "")
    lines = [
        "# Updated via POST /admin/cookies — do NOT commit",
        "GOP_COOKIE_SOURCE=env",
        f"GOP_GEMINI_1PSID={_escape_env(psid)}",
        f"GOP_GEMINI_1PSIDTS={_escape_env(psidts)}",
        f"GOP_GEMINI_COOKIES_RAW={_escape_env(raw_header)}",
        f"GOP_AUTH_USER={auth_user}",
    ]
    if settings.http_proxy:
        lines.append(f"GOP_HTTP_PROXY={_escape_env(settings.http_proxy)}")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        out_path.chmod(0o600)
    except OSError:
        pass
    return out_path


async def update_cookies(
    raw_cookies: str,
    *,
    settings: Settings | None = None,
    auth_user: int | None = None,
    persist: bool = True,
) -> dict[str, Any]:
    """Hot-reload Gemini cookies without restarting the server.

    Validates the new cookies by initialising a fresh client before replacing
    the active one so an invalid update never tears down a healthy session.
    Also keeps the ``default`` slot in ``accounts.json`` in sync if multi-account
    storage is in use.
    """
    global _client, _runtime_cookie_override
    settings = settings or get_settings()
    ensure_pool_loaded(settings)
    normalized_raw, cookie_map, bundle = clean_cookie_header(raw_cookies)
    effective_auth_user = settings.auth_user if auth_user is None else max(0, auth_user)

    async with _lock:
        new_client = await _create_and_init_client(settings, bundle, auth_user=effective_auth_user)
        old_client = _client
        _client = new_client
        _runtime_cookie_override = (bundle, effective_auth_user)
        registry.load_file(settings.registry_path)
        registry.sync_from_client(new_client.raw_models())

        # If multi-account pool already has slots, keep "default" slot synced cleanly
        old_slot_client: WebAPIClient | None = None
        if account_pool.list_slots() or settings.accounts_path.is_file():
            slot, old_slot_client = account_pool.upsert_slot(
                account_id="default",
                cookies_raw=normalized_raw,
                label="default",
                auth_user=effective_auth_user,
                enabled=True,
                priority=100,
            )
            slot.client = new_client
            _sync_slot_metadata_from_client(slot, new_client)
            if persist:
                account_pool.persist_to_disk(settings.accounts_path)

        persisted_path: str | None = None
        if persist:
            persisted_path = str(
                _persist_runtime_cookies(settings, cookie_map, auth_user=effective_auth_user)
            )

        for prev in {
            c for c in (old_client, old_slot_client) if c is not None and c is not new_client
        }:
            try:
                await prev.close()
            except Exception:
                logger.warning("Failed to cleanly close previous Gemini client after cookie reload")

    return {
        "cookie_count": len(cookie_map),
        "auth_user": effective_auth_user,
        "persisted_to": persisted_path,
        "models": [m.name for m in new_client.list_models()],
    }


async def list_accounts(settings: Settings | None = None) -> dict[str, Any]:
    settings = settings or get_settings()
    ensure_pool_loaded(settings)
    return account_pool.summary()


async def upsert_account(
    *,
    account_id: str,
    cookies: str,
    label: str | None = None,
    auth_user: int = 0,
    enabled: bool = True,
    priority: int = 100,
    proxy: str | None = None,
    validate: bool = True,
    persist: bool = True,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Add or update a named account in the multi-account cookie pool."""
    global _client
    settings = settings or get_settings()
    ensure_pool_loaded(settings)
    aid = normalize_account_id(account_id)
    normalized_raw, _, bundle = clean_cookie_header(cookies)
    effective_auth_user = max(0, int(auth_user))
    effective_proxy = proxy.strip() if isinstance(proxy, str) and proxy.strip() else None

    new_client: WebAPIClient | None = None
    if validate and enabled:
        new_client = await _create_and_init_client(
            settings,
            bundle,
            auth_user=effective_auth_user,
            proxy=effective_proxy,
        )

    async with _lock:
        slot, old_client = account_pool.upsert_slot(
            account_id=aid,
            cookies_raw=normalized_raw,
            label=label,
            auth_user=effective_auth_user,
            enabled=enabled,
            priority=priority,
            proxy=effective_proxy,
        )
        if new_client is not None:
            slot.client = new_client
            _sync_slot_metadata_from_client(slot, new_client)
            if _client is None:
                _client = new_client
            registry.load_file(settings.registry_path)
            registry.sync_from_client(new_client.raw_models())

        persisted_path: str | None = None
        if persist:
            persisted_path = str(account_pool.persist_to_disk(settings.accounts_path))

        if old_client is not None and old_client is not new_client:
            try:
                await old_client.close()
            except Exception:
                logger.warning("Failed to close previous client for account '%s'", aid)

    return {
        "account": slot.to_public_dict(),
        "persisted_to": persisted_path,
        "pool": account_pool.summary(),
    }


async def patch_account(
    account_id: str,
    *,
    label: str | None = None,
    cookies: str | None = None,
    auth_user: int | None = None,
    enabled: bool | None = None,
    priority: int | None = None,
    proxy: str | None = None,
    reset_cooldown: bool = False,
    validate: bool = False,
    persist: bool = True,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Update metadata, toggle enabled, refresh cookies, or reset cooldown for an account."""
    settings = settings or get_settings()
    ensure_pool_loaded(settings)
    slot = account_pool.get_slot(account_id)
    if slot is None:
        raise KeyError(f"Account '{account_id}' not found")

    if cookies is not None:
        return await upsert_account(
            account_id=slot.account_id,
            cookies=cookies,
            label=label if label is not None else slot.label,
            auth_user=auth_user if auth_user is not None else slot.auth_user,
            enabled=enabled if enabled is not None else slot.enabled,
            priority=priority if priority is not None else slot.priority,
            proxy=proxy if proxy is not None else slot.proxy,
            validate=validate,
            persist=persist,
            settings=settings,
        )

    old_client_to_close: WebAPIClient | None = None
    async with _lock:
        if label is not None:
            slot.label = label.strip() or slot.account_id
        if auth_user is not None:
            new_au = max(0, int(auth_user))
            if new_au != slot.auth_user:
                slot.auth_user = new_au
                old_client_to_close = slot.client
                slot.client = None
        if priority is not None:
            slot.priority = int(priority)
        if proxy is not None:
            new_proxy = proxy.strip() or None
            if new_proxy != slot.proxy:
                slot.proxy = new_proxy
                old_client_to_close = old_client_to_close or slot.client
                slot.client = None
        if enabled is not None:
            slot.enabled = bool(enabled)
            if not slot.enabled:
                slot.status = "disabled"
                old_client_to_close = old_client_to_close or slot.client
                slot.client = None
            elif slot.status == "disabled":
                slot.status = "ready" if slot.client is not None else "idle"
        if reset_cooldown:
            slot.cooldown_until = 0.0
            slot.last_error = None
            if slot.enabled:
                slot.status = "ready" if slot.client is not None else "idle"

        persisted_path: str | None = None
        if persist:
            persisted_path = str(account_pool.persist_to_disk(settings.accounts_path))

    if old_client_to_close is not None:
        try:
            await old_client_to_close.close()
        except Exception:
            pass

    return {
        "account": slot.to_public_dict(),
        "persisted_to": persisted_path,
        "pool": account_pool.summary(),
    }


async def delete_account(
    account_id: str,
    *,
    persist: bool = True,
    settings: Settings | None = None,
) -> dict[str, Any]:
    global _client
    settings = settings or get_settings()
    ensure_pool_loaded(settings)
    async with _lock:
        removed = account_pool.remove_slot(account_id)
        if removed is None:
            raise KeyError(f"Account '{account_id}' not found")
        if removed.client is not None:
            if _client is removed.client:
                _client = None
            try:
                await removed.client.close()
            except Exception:
                pass
            removed.client = None
        if persist:
            account_pool.persist_to_disk(settings.accounts_path)
    return {
        "deleted": account_id,
        "pool": account_pool.summary(),
    }


async def probe_account(
    account_id: str,
    *,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Re-initialize/probe one specific account slot and return its fresh status."""
    settings = settings or get_settings()
    ensure_pool_loaded(settings)
    slot = account_pool.get_slot(account_id)
    if slot is None:
        raise KeyError(f"Account '{account_id}' not found")
    try:
        client = await get_client_for_slot(slot, settings, force_reinit=True)
        usage = client.usage_info
        if usage is None:
            try:
                usage = await client.fetch_usage_info()
            except Exception:
                usage = None
        _sync_slot_metadata_from_client(slot, client)
        status_name = getattr(client.account_status, "name", str(client.account_status))
        if status_name.upper() == "UNAUTHENTICATED":
            account_pool.mark_failure(
                slot,
                RuntimeError("Account status: UNAUTHENTICATED"),
                settings,
                is_auth_failure=True,
            )
        else:
            account_pool.mark_success(slot, client=client)
        return {
            "ok": status_name.upper() != "UNAUTHENTICATED",
            "account": slot.to_public_dict(),
            "account_status": status_name,
            "usage_info": usage,
            "models": [m.name for m in client.list_models()],
        }
    except Exception as exc:
        await record_slot_failure(slot, exc, settings)
        return {
            "ok": False,
            "account": slot.to_public_dict(),
            "error": str(exc)[:300],
        }


async def close_client() -> None:
    global _client
    closed: set[int] = set()
    if _client is not None:
        closed.add(id(_client))
        await _client.close()
        _client = None
    for slot in account_pool.list_slots():
        if slot.client is not None:
            if id(slot.client) not in closed:
                closed.add(id(slot.client))
                try:
                    await slot.client.close()
                except Exception:
                    pass
            slot.client = None
    from gemini_webapi_proxy.downloaders.playwright_downloader import close_browser_fetch

    await close_browser_fetch()


async def invalidate_client() -> None:
    """Drop cached Gemini client(s) so the next request re-inits (re-reads cookies)."""
    global _client
    async with _lock:
        if _client is not None:
            try:
                await _client.close()
            finally:
                _client = None


@asynccontextmanager
async def lifespan(app):  # type: ignore[no-untyped-def]
    settings = get_settings()
    registry.load_file(settings.registry_path)
    ensure_pool_loaded(settings, force=True)
    # Eagerly init the Gemini client during startup so the model
    # registry is populated before the first /openai/v1/models
    # request. Without this, the models endpoint returns an empty
    # list until a chat/image call forces lazy init.
    try:
        await get_client(settings)
    except Exception as exc:
        # Cookie not yet configured, or Gemini is down. The first
        # real request will retry; we don't want startup to fail.
        logger.warning("Deferred Gemini client startup init: %s", exc)
    yield
    await close_client()
