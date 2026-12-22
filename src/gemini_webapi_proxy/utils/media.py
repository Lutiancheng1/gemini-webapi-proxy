from __future__ import annotations

import asyncio
import base64
import logging
import mimetypes
import re
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)
DATA_URL_RE = re.compile(r"^data:([^;,]*)(?:;base64)?,(.*)$", re.I | re.S)


def normalize_image_field(value: Any) -> list[str]:
    """Normalize an ``image`` request-body field to a list of URL strings.

    Accepts: ``None`` / single string / list of strings.  Returns a flat list
    of non-empty stripped strings; unknown shapes yield ``[]``.
    """
    if value is None:
        return []
    if isinstance(value, str):
        v = value.strip()
        return [v] if v else []
    if isinstance(value, list):
        out: list[str] = []
        for item in value:
            if isinstance(item, str) and item.strip():
                out.append(item.strip())
        return out
    return []


def decode_data_url(data_url: str) -> tuple[str, bytes]:
    """Decode ``data:<mime>;base64,<...>`` to ``(mime, bytes)``."""
    m = DATA_URL_RE.match(data_url.strip())
    if not m:
        raise ValueError("Invalid data URL reference image format")
    mime = (m.group(1) or "application/octet-stream").lower()
    raw = m.group(2).strip()
    try:
        data = base64.b64decode(raw, validate=False)
    except Exception as exc:
        raise ValueError("Reference image base64 decode failed") from exc
    if not data:
        raise ValueError("Reference image is empty")
    return mime, data


def _ext_from_mime(mime: str) -> str:
    lowered = (mime or "").split(";")[0].strip().lower()
    explicit = {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/webp": ".webp",
        "image/gif": ".gif",
        "application/pdf": ".pdf",
        "text/plain": ".txt",
        "text/markdown": ".md",
        "text/csv": ".csv",
        "application/json": ".json",
        "audio/mpeg": ".mp3",
        "audio/mp3": ".mp3",
        "audio/wav": ".wav",
        "audio/x-wav": ".wav",
        "audio/ogg": ".ogg",
        "audio/mp4": ".m4a",
        "audio/flac": ".flac",
        "video/mp4": ".mp4",
        "video/webm": ".webm",
        "video/quicktime": ".mov",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    }
    if lowered in explicit:
        return explicit[lowered]
    if "png" in lowered:
        return ".png"
    if "jpeg" in lowered or "jpg" in lowered:
        return ".jpg"
    if "webp" in lowered:
        return ".webp"
    if "gif" in lowered:
        return ".gif"
    guessed = mimetypes.guess_extension(lowered) if lowered else None
    return guessed or ".bin"


async def _download_url(url: str, proxy: str | None) -> tuple[str, bytes]:
    async with httpx.AsyncClient(proxy=proxy, timeout=60.0, follow_redirects=True) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        mime = (resp.headers.get("content-type") or "image/png").split(";")[0].strip().lower()
        return mime, resp.content


async def materialize_reference_images(
    refs: list[str],
    *,
    proxy: str | None = None,
) -> list[Path]:
    """Turn data URLs / http(s) URLs / local file paths into temp files for upload.

    The returned paths live in a single ``tempfile.mkdtemp(prefix='gemini-ref-')``
    directory; the caller is responsible for cleanup (see
    :func:`cleanup_reference_images`).
    """
    if not refs:
        return []

    tmpdir = Path(tempfile.mkdtemp(prefix="gemini-ref-"))
    paths: list[Path] = []
    for i, ref in enumerate(refs):
        if ref.startswith("data:"):
            mime, data = decode_data_url(ref)
            ext = _ext_from_mime(mime)
            path = tmpdir / f"ref_{i}{ext}"
            path.write_bytes(data)
            paths.append(path)
            continue

        parsed = urlparse(ref)
        if parsed.scheme in {"http", "https"}:
            mime, data = await _download_url(ref, proxy)
            ext = _ext_from_mime(mime)
            path = tmpdir / f"ref_{i}{ext}"
            path.write_bytes(data)
            paths.append(path)
            continue

        local = Path(ref)
        if local.is_file():
            paths.append(local)
            continue

        raise ValueError(f"Unsupported reference image input: {ref[:80]}")

    return paths


def cleanup_reference_images(paths: list[Path]) -> None:
    """Remove a temp directory created by :func:`materialize_reference_images`."""
    if not paths:
        return
    tmp_root = paths[0].parent
    if tmp_root.name.startswith("gemini-ref-"):
        for p in paths:
            p.unlink(missing_ok=True)
        try:
            tmp_root.rmdir()
        except OSError:
            pass


def materialize_uploaded_bytes(items: list[tuple[str | None, str | None, bytes]]) -> list[Path]:
    """Persist ``(filename, content_type, raw_bytes)`` uploads into a temp directory."""
    if not items:
        return []
    tmpdir = Path(tempfile.mkdtemp(prefix="gemini-ref-"))
    paths: list[Path] = []
    for idx, (filename, content_type, raw) in enumerate(items):
        if not raw:
            continue
        suffix = Path(filename).suffix if filename else ""
        if not suffix:
            suffix = _ext_from_mime(content_type or "application/octet-stream")
        path = tmpdir / f"upload_{idx}{suffix}"
        path.write_bytes(raw)
        paths.append(path)
    return paths


async def download_gemini_media_with_polling(
    url: str,
    dest_dir: Path,
    base_name: str,
    *,
    client: Any = None,
    proxy: str | None = None,
    default_ext: str = ".mp4",
    timeout: float = 300.0,
    poll_interval: float = 6.0,
) -> Path:
    """Download a Gemini-generated media artifact (video/audio/thumbnail).

    Google's ``contribution.usercontent.google.com`` endpoint returns HTTP 206
    while a newly requested Veo video or Lyria track is still rendering.
    This helper polls until HTTP 200 (or ``timeout`` expires) using the
    authenticated ``curl_cffi`` session when available, falling back to httpx.
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + max(timeout, 5.0)
    referer_headers = {"Referer": "https://gemini.google.com/"}

    req_session: Any = None
    close_session = False

    native = getattr(client, "native", client)
    cookies = getattr(native, "cookies", None) if native is not None else None
    client_proxy = proxy or (getattr(native, "proxy", None) if native is not None else None)

    try:
        from curl_cffi import CurlFollow, CurlHttpVersion
        from curl_cffi.requests import AsyncSession
        from gemini_webapi.constants import BROWSER_TYPE

        impersonate: Any = getattr(native, "impersonate", BROWSER_TYPE) if native else BROWSER_TYPE
        req_session = AsyncSession(
            impersonate=impersonate,
            allow_redirects=CurlFollow.SAFE,
            http_version=CurlHttpVersion.NONE,
            cookies=cookies,
            proxy=client_proxy,
        )
        close_session = True
    except Exception:
        req_session = None

    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"Timed out waiting for generated media: {url[:80]}")

            if req_session is not None:
                resp = await req_session.get(
                    url,
                    headers=referer_headers,
                    timeout=min(remaining, 90.0),
                )
                status = resp.status_code
                content_type = (
                    (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
                )
                body = resp.content
            else:
                async with httpx.AsyncClient(
                    cookies=cookies if isinstance(cookies, dict) else None,
                    proxy=client_proxy,
                    follow_redirects=True,
                    timeout=min(remaining, 90.0),
                ) as hc:
                    resp_h = await hc.get(url, headers=referer_headers)
                    status = resp_h.status_code
                    content_type = (
                        (resp_h.headers.get("content-type") or "").split(";")[0].strip().lower()
                    )
                    body = resp_h.content

            if status == 200 and body:
                ext = _ext_from_mime(content_type) if content_type else default_ext
                if ext == ".bin":
                    ext = default_ext
                out_path = dest_dir / f"{base_name}{ext}"
                out_path.write_bytes(body)
                return out_path

            if status == 206:
                logger.info(
                    "Generated media still rendering (HTTP 206); retrying in %.1fs", poll_interval
                )
                await asyncio.sleep(min(poll_interval, max(0.5, deadline - time.monotonic())))
                continue

            raise RuntimeError(f"Media download failed with HTTP {status}")
    finally:
        if close_session and req_session is not None:
            try:
                await req_session.close()
            except Exception:
                pass
