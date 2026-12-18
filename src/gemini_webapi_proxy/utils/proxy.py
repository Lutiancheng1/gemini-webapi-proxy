"""Automatic local proxy discovery for standard Clash / system proxy setups."""

from __future__ import annotations

import socket
import sys
import urllib.request
from urllib.parse import urlparse

# Standard local proxy ports checked when OS proxy settings are absent:
# 7890 (Clash / Clash for Windows / ClashX / Mihomo), 7897 (Clash Verge Rev),
# 7891 (Clash alt), 10809 / 10808 (v2rayN), 6152 (Surge).
COMMON_LOCAL_PROXY_PORTS: tuple[int, ...] = (7890, 7897, 7891, 10809, 10808, 6152)
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _normalize_proxy_url(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    if "://" not in cleaned:
        cleaned = f"http://{cleaned}"
    return cleaned


def _is_local_port_open(port: int, *, host: str = "127.0.0.1", timeout: float = 0.15) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _is_proxy_reachable(proxy_url: str, *, timeout: float = 0.15) -> bool:
    """Verify loopback proxy URLs are actually listening before accepting them."""
    parsed = urlparse(proxy_url)
    host = (parsed.hostname or "").lower()
    if host not in _LOOPBACK_HOSTS:
        return True
    port = parsed.port
    if not port:
        return False
    return _is_local_port_open(port, host=host, timeout=timeout)


def _iter_system_proxies() -> list[str]:
    """Collect OS-configured HTTP/HTTPS proxy URLs (OS native config before env)."""
    found: list[str] = []
    sources: list[dict[str, str]] = []

    if sys.platform == "darwin":
        mac_fn = getattr(urllib.request, "getproxies_macosx_sysconf", None)
        if callable(mac_fn):
            try:
                sources.append(mac_fn())
            except Exception:
                pass
    elif sys.platform == "win32":
        win_fn = getattr(urllib.request, "getproxies_registry", None)
        if callable(win_fn):
            try:
                sources.append(win_fn())
            except Exception:
                pass

    try:
        sources.append(urllib.request.getproxies())
    except Exception:
        pass

    for proxies in sources:
        for key in ("https", "http", "all"):
            candidate = _normalize_proxy_url(proxies.get(key))
            if candidate and candidate not in found:
                found.append(candidate)
    return found


def detect_system_proxy(*, timeout: float = 0.15) -> str | None:
    """Return the first reachable OS-configured HTTP/HTTPS proxy URL, if any."""
    for candidate in _iter_system_proxies():
        if _is_proxy_reachable(candidate, timeout=timeout):
            return candidate
    return None


def detect_local_proxy(
    ports: tuple[int, ...] = COMMON_LOCAL_PROXY_PORTS,
    *,
    timeout: float = 0.15,
) -> str | None:
    """Auto-detect the host's active proxy (OS settings first, then common Clash ports).

    Verifies loopback proxies are listening so stale ports (e.g. a closed 7897)
    never shadow an active proxy (e.g. Clash on 7890). Returns ``None`` when no
    local proxy is active, allowing direct connections.
    """
    system_proxy = detect_system_proxy(timeout=timeout)
    if system_proxy:
        return system_proxy

    for port in ports:
        if _is_local_port_open(port, timeout=timeout):
            return f"http://127.0.0.1:{port}"
    return None
