"""Abstract Gemini client.

The proxy wraps :class:`gemini_webapi.GeminiClient` (reverse-engineered client
of the Gemini Web frontend). This module defines a narrow interface that other
backends or test doubles can implement without touching the rest of the codebase.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ModelDescriptor:
    """One model entry returned by ``list_models()``."""

    name: str
    display_name: str = ""
    description: str = ""
    is_available: bool = True
    slug: str = ""
    aliases: list[str] = field(default_factory=list)
    thinking: bool = False
    model_number: int = 0
    mode_category: int = 0

    # ``model_name`` is the legacy name used by the gemini-webapi client and
    # the on-disk registry format.  Keep both spellings in sync.
    @property
    def model_name(self) -> str:
        return self.name


@dataclass
class GenerationResult:
    """Output of a single ``generate_content`` call."""

    text: str = ""
    thoughts: str | None = None
    images: list[Any] = field(default_factory=list)
    metadata: list[str] = field(default_factory=list)


@dataclass
class StreamChunk:
    """One incremental chunk yielded by ``generate_content_stream``."""

    text_delta: str = ""
    thoughts_delta: str = ""
    text: str = ""
    thoughts: str | None = None
    images: list[Any] = field(default_factory=list)
    metadata: list[str] = field(default_factory=list)


class BaseGeminiClient(ABC):
    """The narrow interface used by the rest of the proxy.

    Implementations must be safe to call concurrently with a single
    instance — the proxy does no additional locking.
    """

    @abstractmethod
    async def init(
        self,
        *,
        timeout: float,
        auto_refresh: bool,
        refresh_interval: float = 86400.0,
    ) -> None: ...

    @abstractmethod
    async def close(self) -> None: ...

    @abstractmethod
    def list_models(self) -> list[ModelDescriptor]: ...

    @abstractmethod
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
    ) -> GenerationResult: ...

    @abstractmethod
    def generate_content_stream(
        self,
        prompt: str,
        *,
        files: list[Any] | None = None,
        model: Any = None,
        temporary: bool = False,
        thinking_level: str | None = None,
        tool: str | None = None,
        image_options: dict[str, Any] | None = None,
    ) -> AsyncIterator[StreamChunk]: ...
