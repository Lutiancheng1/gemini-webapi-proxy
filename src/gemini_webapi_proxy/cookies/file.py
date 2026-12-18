"""Read cookies from a Netscape-format ``cookies.txt`` or raw Cookie header file.

Supported formats:
  1. Netscape HTTP Cookie File (tab-separated 7 columns)::

       domain  flag  path  secure  expires  name  value

  2. Plain single-line ``Cookie`` request header::

       __Secure-1PSID=...; __Secure-1PSIDTS=...; SID=...; ...
"""

from __future__ import annotations

from pathlib import Path

from gemini_webapi_proxy.config import get_settings
from gemini_webapi_proxy.cookies.base import BaseCookieSource, CookieBundle, register_source
from gemini_webapi_proxy.utils.cookies import parse_cookie_string


@register_source
class FileCookieSource(BaseCookieSource):
    """Read cookies from a Netscape ``cookies.txt`` or raw Cookie header file."""

    name = "file"

    def __init__(self, path: Path | None = None) -> None:
        s = get_settings()
        self._path = path or s.cookie_file
        if not self._path:
            raise RuntimeError(
                "GOP_COOKIE_FILE is empty. Set it to a Netscape-format cookies.txt "
                "or raw Cookie header file path."
            )

    async def load(self) -> CookieBundle:
        path = Path(self._path).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"Cookie file not found: {path}")

        content = path.read_text(encoding="utf-8", errors="replace")
        cookie_map: dict[str, str] = {}
        non_comment_lines: list[str] = []

        for raw in content.splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            non_comment_lines.append(line)
            if line.startswith("HttpOnly_"):
                line = line[len("HttpOnly_") :]
            parts = line.split("\t")
            if len(parts) >= 7:
                name, value = parts[5], parts[6]
                if name:
                    cookie_map[name] = value

        # Fallback: plain Cookie header text (e.g. copied straight from DevTools)
        if not cookie_map and non_comment_lines:
            joined = "; ".join(non_comment_lines)
            if joined.lower().startswith("cookie:"):
                joined = joined.split(":", 1)[1].strip()
            cookie_map = parse_cookie_string(joined)

        psid = cookie_map.get("__Secure-1PSID", "")
        if not psid:
            raise RuntimeError(
                f"Cookie file {path} has no __Secure-1PSID. "
                "Export from a browser session that is logged in to gemini.google.com."
            )
        psidts = cookie_map.get("__Secure-1PSIDTS", "")
        return CookieBundle(psid=psid, psidts=psidts, extras=cookie_map)
