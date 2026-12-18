"""Adapter around the (reverse-engineered) gemini-webapi ``GeminiClient``."""

from __future__ import annotations

import importlib
import os
from collections.abc import AsyncIterator
from typing import Any

from gemini_webapi import GeminiClient as _RealClient
from gemini_webapi import constants as _webapi_constants
from gemini_webapi.utils.decorators import running

from gemini_webapi_proxy.client.base import (
    BaseGeminiClient,
    GenerationResult,
    ModelDescriptor,
    StreamChunk,
)
from gemini_webapi_proxy.errors import UpstreamRefusalError
from gemini_webapi_proxy.utils.cookies import parse_cookie_string
from gemini_webapi_proxy.utils.upstream_refusal import looks_like_upstream_refusal


def _unwrap_decorated(func: Any) -> Any:
    while hasattr(func, "__wrapped__"):
        func = func.__wrapped__
    return func


_RAW_GENERATE = _unwrap_decorated(_RealClient._generate)
_MAX_WEBAPI_RETRY = max(0, int(os.getenv("GOP_WEBAPI_MAX_RETRY", "1")))


class _LowRetryGeminiClient(_RealClient):
    """Gemini Web client with configurable automatic retries (default 1)."""

    @running(retry=_MAX_WEBAPI_RETRY)
    async def _generate(self, *args: Any, **kwargs: Any):
        async for item in _RAW_GENERATE(self, *args, **kwargs):
            yield item


def _build_cookie_payload(
    psid: str | None,
    psidts: str,
    cookies: dict[str, str] | str | None,
) -> dict[str, str] | None:
    merged: dict[str, str] = {}
    if isinstance(cookies, str):
        merged.update(parse_cookie_string(cookies))
    elif isinstance(cookies, dict):
        merged.update({k: v for k, v in cookies.items() if k and v})
    if psid:
        merged["__Secure-1PSID"] = psid
    if psidts:
        merged["__Secure-1PSIDTS"] = psidts
    return merged or None


_ORIG_ENDPOINT = _webapi_constants.Endpoint


def _make_authuser_endpoint(authuser: int) -> Any:
    """Build an Endpoint facade whose gemini.google.com paths carry ``/u/<authuser>/``.

    Upstream ``gemini_webapi`` hardcodes ``Endpoint.INIT`` / ``BATCH_EXEC`` /
    ``USAGE_PAGE`` / ``GRAPHQL_USAGE`` without ``/u/<authuser>/``. When a user
    authenticates with a non-zero multi-account slot (e.g. ``authuser=1``),
    fetching ``/app`` returns slot 0's ``W3Yyqf`` and ``server_token``, causing
    ``processSession`` (which sends ``X-Goog-AuthUser: 1``) to fail signature
    verification and silently downgrade to the guest model ``cf41b0e0dd7d53e5``.
    """
    if authuser <= 0:
        return _ORIG_ENDPOINT

    prefix = f"https://gemini.google.com/u/{authuser}"

    class _ScopedEndpoint:
        GOOGLE = _ORIG_ENDPOINT.GOOGLE
        INIT = f"{prefix}/app"
        ROTATE_COOKIES = _ORIG_ENDPOINT.ROTATE_COOKIES
        UPLOAD = _ORIG_ENDPOINT.UPLOAD
        SKILL_UPLOAD = _ORIG_ENDPOINT.SKILL_UPLOAD
        BATCH_EXEC = f"{prefix}/_/BardChatUi/data/batchexecute"
        USAGE_PAGE = f"{prefix}/usage"
        GRAPHQL_USAGE = f"{prefix}/_/BardChatUi/graphql/schemas/GEMINI_WEB_GRAPHQL/executeQuery"

    return _ScopedEndpoint


def apply_authuser_endpoints(authuser: int) -> None:
    """Apply ``/u/<authuser>/`` endpoint routing across upstream gemini_webapi modules."""
    scoped = _make_authuser_endpoint(max(0, int(authuser)))
    for mod_name in (
        "gemini_webapi.client",
        "gemini_webapi.utils.get_access_token",
        "gemini_webapi.utils.botguard",
    ):
        try:
            mod = importlib.import_module(mod_name)
            if hasattr(mod, "Endpoint"):
                mod.Endpoint = scoped  # type: ignore[attr-defined]
        except Exception:
            continue


class WebAPIClient(BaseGeminiClient):
    """Adapter over :class:`gemini_webapi.GeminiClient` (processSession / Gemini 4).

    The underlying client is exposed as :attr:`native` so that downstream
    helpers which need low-level internals (e.g. ``_get_full_size_image``
    for image downloads) can still reach it cleanly.
    """

    def __init__(
        self,
        psid: str | None = None,
        psidts: str = "",
        *,
        cookies: dict[str, str] | str | None = None,
        proxy: str | None = None,
        authuser: int = 0,
        verify: bool = True,
    ) -> None:
        self._authuser = max(0, int(authuser))
        apply_authuser_endpoints(self._authuser)
        cookie_payload = _build_cookie_payload(psid, psidts, cookies)
        self._client = _LowRetryGeminiClient(
            cookies=cookie_payload,
            proxy=proxy,
            authuser=self._authuser,
            verify=verify,
        )

    @property
    def native(self) -> _LowRetryGeminiClient:
        """The underlying ``gemini_webapi.GeminiClient`` instance."""
        return self._client

    @property
    def client(self) -> Any:
        """Expose underlying HTTP session for downloaders expecting ``client.client``."""
        return getattr(self._client, "client", None)

    @property
    def access_token(self) -> str | None:
        return getattr(self._client, "access_token", None)

    @property
    def account_status(self) -> Any:
        return getattr(self._client, "account_status", None)

    @property
    def usage_info(self) -> dict[str, Any] | None:
        return getattr(self._client, "usage_info", None)

    @property
    def extra_quota(self) -> dict[str, Any] | None:
        return getattr(self._client, "extra_quota", None)

    @property
    def abuse_status(self) -> dict[str, Any] | None:
        return getattr(self._client, "abuse_status", None)

    @property
    def cookies(self) -> Any:
        return self._client.cookies

    @cookies.setter
    def cookies(self, value: Any) -> None:
        self._client.cookies = value

    async def _get_full_size_image(self, **kwargs: Any) -> str | None:
        return await self._client._get_full_size_image(**kwargs)

    async def fetch_usage_info(self) -> dict[str, Any]:
        return await self._client.fetch_usage_info()

    async def init(
        self,
        *,
        timeout: float,
        auto_refresh: bool,
        refresh_interval: float = 86400.0,
    ) -> None:
        await self._client.init(
            timeout=timeout,
            auto_refresh=auto_refresh,
            refresh_interval=refresh_interval,
        )

    async def close(self) -> None:
        await self._client.close()

    def raw_models(self) -> list[Any]:
        """Return raw ``AvailableModel`` instances from the upstream client."""
        return list(self._client.list_models() or [])

    def list_models(self) -> list[ModelDescriptor]:
        models = self._client.list_models() or []
        out: list[ModelDescriptor] = []
        for m in models:
            if not getattr(m, "is_available", False):
                continue
            name = (getattr(m, "model_name", "") or "").strip()
            if not name:
                continue
            out.append(
                ModelDescriptor(
                    name=name,
                    display_name=getattr(m, "display_name", "") or name,
                    description=getattr(m, "description", "") or "",
                    slug=getattr(m, "slug", "") or "",
                    aliases=list(getattr(m, "aliases", None) or []),
                    thinking=bool(getattr(m, "thinking", False)),
                    model_number=int(getattr(m, "model_number", 0) or 0),
                    mode_category=int(getattr(m, "mode_category", 0) or 0),
                )
            )
        return out

    def _build_gen_kwargs(
        self,
        *,
        files: list[Any] | None,
        model: Any,
        temporary: bool,
        thinking_level: str | None,
        tool: str | None,
        image_options: dict[str, Any] | None,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "files": files or None,
            "model": model,
        }
        if temporary:
            kwargs["temporary"] = True
        if thinking_level:
            kwargs["thinking_level"] = thinking_level
        if tool:
            kwargs["tool"] = tool
        if image_options:
            kwargs["image_options"] = image_options
        return kwargs

    async def generate_content(
        self,
        prompt: str,
        *,
        files: list[Any] | None = None,
        model: Any = None,
        temporary: bool = False,
        thinking_level: str | None = None,
        tool: str | None = None,
        image_options: dict[str, Any] | None = None,
    ) -> GenerationResult:
        kwargs = self._build_gen_kwargs(
            files=files,
            model=model,
            temporary=temporary,
            thinking_level=thinking_level,
            tool=tool,
            image_options=image_options,
        )
        output = await self._client.generate_content(prompt, **kwargs)
        text = (getattr(output, "text", "") or "").strip()
        thoughts = getattr(output, "thoughts", None)
        images = list(getattr(output, "images", None) or [])
        metadata = list(getattr(output, "metadata", None) or [])
        if text and not images and looks_like_upstream_refusal(text):
            raise UpstreamRefusalError(text)
        return GenerationResult(
            text=text,
            thoughts=thoughts,
            images=images,
            metadata=metadata,
        )

    async def generate_content_stream(
        self,
        prompt: str,
        *,
        files: list[Any] | None = None,
        model: Any = None,
        temporary: bool = False,
        thinking_level: str | None = None,
        tool: str | None = None,
        image_options: dict[str, Any] | None = None,
    ) -> AsyncIterator[StreamChunk]:
        kwargs = self._build_gen_kwargs(
            files=files,
            model=model,
            temporary=temporary,
            thinking_level=thinking_level,
            tool=tool,
            image_options=image_options,
        )
        async for chunk in self._client.generate_content_stream(prompt, **kwargs):
            yield StreamChunk(
                text_delta=getattr(chunk, "text_delta", "") or "",
                thoughts_delta=getattr(chunk, "thoughts_delta", "") or "",
                text=getattr(chunk, "text", "") or "",
                thoughts=getattr(chunk, "thoughts", None),
                images=list(getattr(chunk, "images", None) or []),
                metadata=list(getattr(chunk, "metadata", None) or []),
            )
