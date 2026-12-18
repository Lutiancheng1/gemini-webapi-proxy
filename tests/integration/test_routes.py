"""Integration tests for the FastAPI app (no real Gemini client required)."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from gemini_webapi_proxy.app import app
from gemini_webapi_proxy.client.base import ModelDescriptor, StreamChunk


def test_health_does_not_require_client() -> None:
    """``/health`` must answer 200 without touching the Gemini client."""
    with TestClient(app) as client:
        resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "service": "gemini-webapi-proxy"}


def test_unknown_route_404() -> None:
    with TestClient(app) as client:
        resp = client.get("/nope")
    assert resp.status_code == 404


def test_models_route_returns_valid_payload_when_no_client() -> None:
    """Without a configured client, /models should return a valid payload or 5xx."""
    with TestClient(app) as client:
        resp = client.get("/openai/v1/models")
    assert resp.status_code in (200, 500, 503)
    if resp.status_code == 200:
        assert "data" in resp.json()


def test_chat_rejects_stream_when_disabled(monkeypatch) -> None:
    """``stream=true`` returns 400 when GOP_ENABLE_STREAM=false."""
    from gemini_webapi_proxy.config import reset_settings_cache

    monkeypatch.setenv("GOP_COOKIE_SOURCE", "env")
    monkeypatch.setenv("GOP_ENABLE_STREAM", "false")
    reset_settings_cache()
    with TestClient(app) as client:
        resp = client.post(
            "/openai/v1/chat/completions",
            json={
                "model": "gemini-hydrogen",
                "stream": True,
                "messages": [{"role": "user", "content": "hi"}],
            },
        )
    assert resp.status_code == 400
    assert "stream" in resp.json()["detail"].lower()


def test_chat_stream_sse_emits_deltas_and_done(monkeypatch) -> None:
    """``stream=true`` emits OpenAI SSE chunks including reasoning_content and [DONE]."""
    from gemini_webapi_proxy.config import reset_settings_cache

    monkeypatch.setenv("GOP_COOKIE_SOURCE", "env")
    monkeypatch.setenv("GOP_ENABLE_STREAM", "true")
    reset_settings_cache()

    async def fake_stream(*args, **kwargs):
        yield StreamChunk(thoughts_delta="thinking...", thoughts="thinking...")
        yield StreamChunk(text_delta="Hello ", text="Hello ")
        yield StreamChunk(text_delta="world!", text="Hello world!")

    fake_client = SimpleNamespace(generate_content_stream=fake_stream)

    with (
        patch(
            "gemini_webapi_proxy.services.chat.get_client", new=AsyncMock(return_value=fake_client)
        ),
        TestClient(app) as client,
    ):
        resp = client.post(
            "/openai/v1/chat/completions",
            json={
                "model": "gemini-hydrogen",
                "stream": True,
                "reasoning_effort": "medium",
                "messages": [{"role": "user", "content": "say hello"}],
            },
        )

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    lines = [line for line in resp.text.splitlines() if line.startswith("data: ")]
    assert lines[-1] == "data: [DONE]"
    events = [json.loads(line[6:]) for line in lines[:-1]]
    reasoning = "".join(e["choices"][0]["delta"].get("reasoning_content", "") for e in events)
    content = "".join(e["choices"][0]["delta"].get("content", "") for e in events)
    assert reasoning == "thinking..."
    assert content == "Hello world!"
    assert events[-1]["choices"][0]["finish_reason"] == "stop"


def test_admin_cookies_rejects_missing_psid() -> None:
    with TestClient(app) as client:
        resp = client.post(
            "/admin/cookies",
            json={"cookies": "SID=abc; HSID=def", "persist": False},
        )
    assert resp.status_code == 400
    assert "__Secure-1PSID" in resp.json()["error"]["message"]


def test_admin_cookies_hot_reload_success() -> None:
    fake_result = {
        "cookie_count": 5,
        "auth_user": 2,
        "persisted_to": None,
        "models": ["gemini-auto", "gemini-hydrogen", "gemini-neon"],
    }
    with (
        patch(
            "gemini_webapi_proxy.routes.admin.update_cookies",
            new=AsyncMock(return_value=fake_result),
        ),
        TestClient(app) as client,
    ):
        resp = client.post(
            "/admin/cookies",
            json={"cookies": "__Secure-1PSID=abc; SID=123", "auth_user": 2, "persist": False},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["auth_user"] == 2
    assert "gemini-hydrogen" in body["models"]


def test_admin_usage_returns_account_metadata() -> None:
    fake_client = SimpleNamespace(
        account_status=SimpleNamespace(name="AVAILABLE"),
        abuse_status={"clean": True},
        usage_info={"remaining": 100},
        extra_quota=None,
        list_models=lambda: [ModelDescriptor(name="gemini-hydrogen")],
    )
    with (
        patch(
            "gemini_webapi_proxy.routes.admin.get_client", new=AsyncMock(return_value=fake_client)
        ),
        TestClient(app) as client,
    ):
        resp = client.get("/admin/usage")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["account_status"] == "AVAILABLE"
    assert body["models"] == ["gemini-hydrogen"]
