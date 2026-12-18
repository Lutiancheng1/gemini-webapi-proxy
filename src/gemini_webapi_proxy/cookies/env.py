"""Read cookies from ``GOP_GEMINI_COOKIES_RAW`` (or ``GOP_GEMINI_1PSID`` / ``GOP_GEMINI_1PSIDTS``)."""

from __future__ import annotations

import logging

from gemini_webapi_proxy.config import get_settings
from gemini_webapi_proxy.cookies.base import BaseCookieSource, CookieBundle, register_source

logger = logging.getLogger(__name__)


@register_source
class EnvCookieSource(BaseCookieSource):
    """Use cookies passed via environment variables (no browser involved).

    Accepts either:
      * ``GOP_GEMINI_COOKIES_RAW`` (or legacy ``GEMINI_COOKIES``) containing
        the full browser ``Cookie`` request header — recommended since
        Google's Nov 2026 RPC hardening;
      * ``GOP_GEMINI_1PSID`` / ``GOP_GEMINI_1PSIDTS`` (legacy pair, optionally
        combined with ``GOP_GEMINI_COOKIES_RAW``).
    """

    name = "env"

    async def load(self) -> CookieBundle:
        s = get_settings()
        raw_map = dict(s.gemini_cookies)
        psid = (s.gemini_1psid or "").strip() or raw_map.get("__Secure-1PSID", "").strip()
        psidts = (s.gemini_1psidts or "").strip() or raw_map.get("__Secure-1PSIDTS", "").strip()

        if not psid:
            raise RuntimeError(
                "No Gemini cookies configured: set GOP_GEMINI_COOKIES_RAW (full Cookie header) "
                "or GOP_GEMINI_1PSID / GOP_GEMINI_1PSIDTS, or switch GOP_COOKIE_SOURCE=browser."
            )

        if psid:
            raw_map["__Secure-1PSID"] = psid
        if psidts:
            raw_map["__Secure-1PSIDTS"] = psidts

        if set(raw_map.keys()) <= {"__Secure-1PSID", "__Secure-1PSIDTS"}:
            logger.warning(
                "Only __Secure-1PSID/__Secure-1PSIDTS were configured. Google Gemini Web "
                "now requires the full Cookie header (SID, HSID, SSID, SAPISID, OSID, ...); "
                "prefer setting GOP_GEMINI_COOKIES_RAW."
            )

        return CookieBundle(
            psid=psid,
            psidts=psidts,
            extras=raw_map,
        )

    async def health_check(self, bundle: CookieBundle, proxy: str | None) -> bool:
        # Env-sourced cookies skip the extra probe and let client init surface any issue.
        return True
