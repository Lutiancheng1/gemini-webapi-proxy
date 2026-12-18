"""Unit tests for chat & image service helpers (aspect ratio, tool routing, reasoning)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from gemini_webapi_proxy.client.base import GenerationResult
from gemini_webapi_proxy.config import Settings
from gemini_webapi_proxy.schemas import ChatMessage
from gemini_webapi_proxy.services.chat import (
    create_chat_completion,
    create_image_generation,
    size_to_aspect_ratio,
)


@pytest.mark.parametrize(
    ("size", "aspect", "expected"),
    [
        ("1024x1024", None, "1:1"),
        ("1792x1024", None, "16:9"),
        ("1920x1080", None, "16:9"),
        ("1024x1792", None, "9:16"),
        ("1024x768", None, "4:3"),
        ("768x1024", None, "3:4"),
        ("1024x1024", "16:9", "16:9"),
        ("4:3", None, "4:3"),
        (None, None, None),
        ("invalid", None, None),
    ],
)
def test_size_to_aspect_ratio(size: str | None, aspect: str | None, expected: str | None) -> None:
    assert size_to_aspect_ratio(size, aspect) == expected


@pytest.mark.asyncio
async def test_create_chat_completion_forwards_thinking_and_returns_reasoning() -> None:
    mock_generate = AsyncMock(
        return_value=GenerationResult(text="42", thoughts="step by step", images=[])
    )
    fake_client = SimpleNamespace(generate_content=mock_generate)
    settings = Settings()

    with patch(
        "gemini_webapi_proxy.services.chat.get_client",
        new=AsyncMock(return_value=fake_client),
    ):
        resp = await create_chat_completion(
            settings,
            model="gemini-neon",
            messages=[ChatMessage(role="user", content="answer?")],
            reasoning_effort="high",
            extra_body={"temporary": True},
        )

    assert resp.choices[0].message["content"] == "42"
    assert resp.choices[0].message["reasoning_content"] == "step by step"
    _, kwargs = mock_generate.call_args
    assert kwargs["thinking_level"] == "high"
    assert kwargs["temporary"] is True


@pytest.mark.asyncio
async def test_create_image_generation_uses_native_image_tool_and_aspect_ratio() -> None:
    fake_img = SimpleNamespace(url="https://lh3.googleusercontent.com/gg-dl/fake")
    mock_generate = AsyncMock(return_value=GenerationResult(text="", images=[fake_img]))
    fake_client = SimpleNamespace(generate_content=mock_generate)
    settings = Settings()

    with (
        patch(
            "gemini_webapi_proxy.services.chat.get_client",
            new=AsyncMock(return_value=fake_client),
        ),
        patch(
            "gemini_webapi_proxy.services.chat._image_to_b64",
            new=AsyncMock(return_value="iVBORw0KGgo="),
        ),
    ):
        resp = await create_image_generation(
            settings,
            model="gemini-hydrogen",
            prompt="a red apple",
            n=1,
            size="1792x1024",
            response_format="b64_json",
        )

    assert len(resp.data) == 1
    assert resp.data[0].b64_json == "iVBORw0KGgo="
    _, kwargs = mock_generate.call_args
    assert kwargs["tool"] == "image"
    assert kwargs["image_options"] == {"aspect_ratio": "16:9"}
