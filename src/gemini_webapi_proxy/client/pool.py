"""Process-wide Gemini client pool.

A single :class:`WebAPIClient` is lazily initialised on startup or on the first
request and re-used thereafter. The pool integrates the pluggable
:mod:`gemini_webapi_proxy.cookies` sources, BotGuard sidecar environment setup,
and hot cookie reloading via ``POST /admin/cookies``.
"""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from gemini_webapi_proxy.client.registry import ModelRegistry
from gemini_webapi_proxy.client.webapi import WebAPIClient
from gemini_webapi_proxy.config import Settings, get_settings
from gemini_webapi_proxy.cookies import CookieBundle, build_source
from gemini_webapi_proxy.cookies.session_bootstrap import bootstrap_browser_cookie_session
from gemini_webapi_proxy.utils.cookies import parse_cookie_string

logger = logging.getLogger(__name__)

_client: WebAPIClient | None = None
_runtime_cookie_override: tuple[CookieBundle, int | None] | None = None
_lock = asyncio.Lock()
registry = ModelRegistry()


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
) -> WebAPIClient:
    _configure_botguard_env(settings)
    client = WebAPIClient(
        cookies=bundle.to_cookie_dict(),
        proxy=settings.http_proxy,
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


async def get_client(settings: Settings | None = None) -> WebAPIClient:
    global _client
    settings = settings or get_settings()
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
    """
    global _client, _runtime_cookie_override
    settings = settings or get_settings()
    cleaned = raw_cookies.strip()
    if cleaned.lower().startswith("cookie:"):
        cleaned = cleaned.split(":", 1)[1].strip()
    cookie_map = parse_cookie_string(cleaned)
    psid = cookie_map.get("__Secure-1PSID", "").strip()
    if not psid:
        raise ValueError("Cookie header must contain __Secure-1PSID")
    psidts = cookie_map.get("__Secure-1PSIDTS", "").strip()
    bundle = CookieBundle(psid=psid, psidts=psidts, extras=cookie_map)
    effective_auth_user = settings.auth_user if auth_user is None else max(0, auth_user)

    async with _lock:
        new_client = await _create_and_init_client(settings, bundle, auth_user=effective_auth_user)
        old_client = _client
        _client = new_client
        _runtime_cookie_override = (bundle, effective_auth_user)
        registry.load_file(settings.registry_path)
        registry.sync_from_client(new_client.raw_models())

        persisted_path: str | None = None
        if persist:
            persisted_path = str(
                _persist_runtime_cookies(settings, cookie_map, auth_user=effective_auth_user)
            )

        if old_client is not None:
            try:
                await old_client.close()
            except Exception:
                logger.warning("Failed to cleanly close previous Gemini client after cookie reload")

    return {
        "cookie_count": len(cookie_map),
        "auth_user": effective_auth_user,
        "persisted_to": persisted_path,
        "models": [m.name for m in new_client.list_models()],
    }


async def close_client() -> None:
    global _client
    if _client is not None:
        await _client.close()
        _client = None
    from gemini_webapi_proxy.downloaders.playwright_downloader import close_browser_fetch

    await close_browser_fetch()


async def invalidate_client() -> None:
    """Drop cached Gemini client so the next request re-inits (re-reads cookies)."""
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
