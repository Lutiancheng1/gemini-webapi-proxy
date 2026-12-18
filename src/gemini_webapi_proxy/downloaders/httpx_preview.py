"""Preview-URL downloader: curl_cffi (Chrome TLS + .google.com cookies) with httpx fallback."""

from __future__ import annotations

from typing import Any

from gemini_webapi_proxy.downloaders.base import BaseDownloader, register_downloader
from gemini_webapi_proxy.downloaders.image_export import (
    _cdn_proxy,
    _sanitize_download_cookies,
    _size_fallback_url,
)


async def _fetch_via_curl_cffi(
    start: str,
    *,
    cookies: dict[str, str],
    settings: Any,
) -> bytes | None:
    try:
        from curl_cffi.requests import AsyncSession
    except Exception:
        return None

    sanitized = _sanitize_download_cookies(cookies)
    if not sanitized:
        return None

    primary_proxy = _cdn_proxy(settings, start)
    fallback_proxy = getattr(settings, "http_proxy", None)
    proxy_attempts: list[str | None] = [primary_proxy]
    if fallback_proxy and fallback_proxy != primary_proxy:
        proxy_attempts.append(fallback_proxy)

    verify_ssl = getattr(settings, "verify_ssl", True)
    timeout = getattr(settings, "downloader_timeout", 60.0)
    candidates = [_size_fallback_url(start, full_size=True), start]

    for proxy in proxy_attempts:
        try:
            async with AsyncSession(
                impersonate="chrome",
                proxy=proxy if proxy else None,
                verify=verify_ssl,
                allow_redirects=True,
                timeout=timeout,
            ) as sess:
                for name, value in sanitized.items():
                    sess.cookies.set(name, value, domain=".google.com", secure=True)
                for candidate in candidates:
                    try:
                        resp = await sess.get(
                            candidate,
                            headers={"Referer": "https://gemini.google.com/"},
                        )
                    except Exception:
                        continue
                    ct = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
                    if resp.status_code == 200 and ct.startswith("image/") and resp.content:
                        return resp.content
        except Exception:
            continue
    return None


@register_downloader
class HttpxPreviewDownloader(BaseDownloader):
    """Fetch the generated image starting from the pre-resolved image.url."""

    name = "httpx-preview"
    priority = 40

    async def try_download(
        self,
        image: Any,
        *,
        cookies: dict[str, str],
        settings: Any,
        client: Any,
    ) -> bytes | None:
        start = getattr(image, "url", None)
        if not start:
            return None
        data = await _fetch_via_curl_cffi(start, cookies=cookies, settings=settings)
        if data:
            return data
        from gemini_webapi_proxy.downloaders.httpx_downloader import (
            fetch_gg_dl_chain_httpx,
        )

        return await fetch_gg_dl_chain_httpx(start, settings=settings, cookies=cookies)
