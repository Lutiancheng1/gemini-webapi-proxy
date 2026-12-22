"""Unit tests for the full-suite multimodal gateway:
Videos (Veo), Music (Lyria), Deep Research, Image Edits/GIF,
Virtual Tool Models, Citations/Canvas/Sessions/Skills, and Admin UI.
"""

from __future__ import annotations

import base64
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from gemini_webapi_proxy.app import app
from gemini_webapi_proxy.client.base import GenerationResult
from gemini_webapi_proxy.client.registry import parse_virtual_tool_model
from gemini_webapi_proxy.services.jobs import job_store
from gemini_webapi_proxy.services.videos import resolve_video_aspect_ratio


class _FullSuiteMockClient:
    """Fake WebAPIClient supporting video, music, image, research, chats, and skills."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.chats_data = [
            SimpleNamespace(cid="c_abc123", title="Test Chat", pinned=False),
        ]
        self.skills_data: dict[str, Any] = {
            "sk_1": SimpleNamespace(
                id="sk_1",
                name="Code Reviewer",
                description="Reviews Python",
                instructions="Be thorough",
                enabled=True,
                version_id="v1",
                is_draft=False,
            )
        }

    def list_models(self) -> list[Any]:
        return []

    def raw_models(self) -> list[Any]:
        return []

    def start_chat(self, **kwargs: Any) -> Any:
        return SimpleNamespace(
            cid=kwargs.get("cid") or "c_res_1", metadata=["c_res_1", "r1", "rc1"]
        )

    def list_chats(self) -> list[Any]:
        return list(self.chats_data)

    async def read_chat(self, cid: str, limit: int = 10) -> Any:
        if cid != "c_abc123":
            return None
        turn = SimpleNamespace(
            rid="r_1",
            prompt="hello",
            response=SimpleNamespace(
                text="world",
                thoughts=None,
                citations=[],
                deep_research_document=None,
            ),
        )
        return SimpleNamespace(cid=cid, turns=[turn])

    async def delete_chat(self, cid: str) -> None:
        self.chats_data = [c for c in self.chats_data if c.cid != cid]

    async def fetch_skills(self) -> Any:
        return list(self.skills_data.values())

    async def create_skill(
        self,
        name: str,
        *,
        description: str = "",
        instructions: str = "",
        enabled: bool = True,
    ) -> Any:
        sk = SimpleNamespace(
            id="sk_new",
            name=name,
            description=description,
            instructions=instructions,
            enabled=enabled,
            version_id="v1",
            is_draft=False,
        )
        self.skills_data[sk.id] = sk
        return sk

    async def update_skill(self, skill_id: str, **kwargs: Any) -> Any:
        sk = self.skills_data[skill_id]
        for k, v in kwargs.items():
            if v is not None:
                setattr(sk, k, v)
        return sk

    async def delete_skill(self, skill_id: str) -> None:
        self.skills_data.pop(skill_id, None)

    async def create_deep_research_plan(
        self, prompt: str, *, chat: Any = None, model: Any = None
    ) -> Any:
        return SimpleNamespace(
            title=f"Plan: {prompt[:30]}",
            research_id="res_plan_1",
            cid="c_res_1",
            confirm_prompt="Start research",
            steps=[SimpleNamespace(title="Step 1", description="Gather facts")],
            response_text="Here is the plan",
            metadata=["c_res_1", "r1", "rc1"],
        )

    async def start_deep_research(
        self, plan: Any, *, chat: Any = None, confirm_prompt: str | None = None
    ) -> Any:
        return SimpleNamespace(text="Starting research...", citations=[])

    async def wait_for_deep_research(
        self, plan: Any, *, poll_interval: float = 10.0, timeout: float = 600.0
    ) -> Any:
        cite = SimpleNamespace(
            id=1, title="Python Docs", url="https://docs.python.org", favicon=None
        )
        final_out = SimpleNamespace(text="Report body", citations=[cite])
        return SimpleNamespace(
            plan=plan,
            final_output=final_out,
            done=True,
            text="# Deep Research Report\n\nVerified findings [cite: 1].",
        )

    async def generate_content(self, prompt: str, **kwargs: Any) -> GenerationResult:
        self.calls.append({"prompt": prompt, **kwargs})
        tool = kwargs.get("tool")
        if tool == "video":
            return GenerationResult(
                text="Your video is ready!",
                videos=[
                    SimpleNamespace(
                        url="https://cdn.example/v.mp4", thumbnail="https://cdn.example/t.jpg"
                    )
                ],
            )
        if tool == "music":
            return GenerationResult(
                text="Your track is ready!",
                media=[
                    SimpleNamespace(
                        url="https://cdn.example/m.mp4",
                        mp3_url="https://cdn.example/m.mp3",
                        thumbnail="https://cdn.example/cover.jpg",
                        mp3_thumbnail="https://cdn.example/cover.jpg",
                    )
                ],
            )
        if tool == "image":
            return GenerationResult(
                text="",
                images=[SimpleNamespace(url="https://cdn.example/img.png")],
            )
        if tool == "search":
            return GenerationResult(
                text="Python 3.13 is active [cite: 1].",
                citations=[
                    SimpleNamespace(id=1, title="Python", url="https://python.org", favicon=None)
                ],
                metadata=["c_s1", "r_s1", "rc_s1"],
            )
        if tool == "canvas":
            return GenerationResult(
                text="Created artifact.",
                canvas_artifacts=[
                    SimpleNamespace(title="App", filename="app.py", url="https://canvas.example/1")
                ],
                metadata=["c_c1", "r_c1", "rc_c1"],
            )
        return GenerationResult(text="ok", metadata=["c_1", "r_1", "rc_1"])


@pytest.fixture
def suite_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    job_store.clear()
    fake = _FullSuiteMockClient()

    async def _fake_get_client(*args: Any, **kwargs: Any) -> Any:
        return fake

    monkeypatch.setattr(
        "gemini_webapi_proxy.services.jobs.has_multi_accounts", lambda s=None: False
    )
    monkeypatch.setattr("gemini_webapi_proxy.services.jobs.get_client", _fake_get_client)
    monkeypatch.setattr(
        "gemini_webapi_proxy.services.chat.has_multi_accounts", lambda s=None: False
    )
    monkeypatch.setattr("gemini_webapi_proxy.services.chat.get_client", _fake_get_client)

    async def _fake_download(
        url: str,
        dest_dir: Path,
        base_name: str,
        *,
        default_ext: str = ".mp4",
        **kwargs: Any,
    ) -> Path:
        dest_dir.mkdir(parents=True, exist_ok=True)
        p = dest_dir / f"{base_name}{default_ext}"
        p.write_bytes(b"FAKE_MEDIA_BYTES_" + base_name.encode())
        return p

    monkeypatch.setattr(
        "gemini_webapi_proxy.services.videos.download_gemini_media_with_polling",
        _fake_download,
    )
    monkeypatch.setattr(
        "gemini_webapi_proxy.services.music.download_gemini_media_with_polling",
        _fake_download,
    )

    async def _fake_b64(img: Any, settings: Any, client: Any) -> str:
        return base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode()

    monkeypatch.setattr("gemini_webapi_proxy.services.chat._image_to_b64", _fake_b64)
    monkeypatch.setenv("GOP_DATA_DIR", str(tmp_path))
    from gemini_webapi_proxy.config import reset_settings_cache

    reset_settings_cache()
    yield fake, TestClient(app)
    job_store.clear()
    reset_settings_cache()


def test_virtual_model_and_video_aspect_helpers() -> None:
    assert parse_virtual_tool_model("gemini-deep-research") == ("gemini-auto", "deep_research")
    assert parse_virtual_tool_model("gemini-neon-search") == ("gemini-neon", "search")
    assert parse_virtual_tool_model("gemini-neon-canvas") == ("gemini-neon", "canvas")
    assert parse_virtual_tool_model("gemini-veo") == ("gemini-auto", "video")
    assert parse_virtual_tool_model("gemini-lyria") == ("gemini-auto", "music")
    assert parse_virtual_tool_model("gemini-hydrogen") == ("gemini-hydrogen", None)

    assert resolve_video_aspect_ratio("1280x720", None) == "16:9"
    assert resolve_video_aspect_ratio("720x1280", None) == "9:16"
    assert resolve_video_aspect_ratio(None, "9:16") == "9:16"


def test_videos_lifecycle_json_and_content(suite_env: tuple[Any, TestClient]) -> None:
    fake, client = suite_env
    res = client.post(
        "/openai/v1/videos",
        json={"prompt": "Ocean waves", "size": "720x1280", "format": "video", "wait": True},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "completed"
    assert body["aspect_ratio"] == "9:16"
    assert body["content_url"].endswith("/content")
    assert body["thumbnail_url"].endswith("?variant=thumbnail")
    assert fake.calls[-1]["tool"] == "video"
    assert fake.calls[-1]["video_options"] == {"aspect_ratio": "9:16", "format": "video"}

    vid_id = body["id"]
    dl = client.get(f"/openai/v1/videos/{vid_id}/content")
    assert dl.status_code == 200
    assert dl.content.startswith(b"FAKE_MEDIA_BYTES_video")

    thumb = client.get(f"/openai/v1/videos/{vid_id}/content?variant=thumbnail")
    assert thumb.status_code == 200
    assert thumb.content.startswith(b"FAKE_MEDIA_BYTES_thumbnail")

    listed = client.get("/openai/v1/videos")
    assert listed.status_code == 200
    assert any(item["id"] == vid_id for item in listed.json()["data"])

    deleted = client.delete(f"/openai/v1/videos/{vid_id}")
    assert deleted.status_code == 200
    assert client.get(f"/openai/v1/videos/{vid_id}").status_code == 404


def test_videos_multipart_image_to_video(suite_env: tuple[Any, TestClient]) -> None:
    fake, client = suite_env
    res = client.post(
        "/openai/v1/videos",
        data={"prompt": "Animate this", "aspect_ratio": "16:9", "wait": "true"},
        files={"input_reference": ("ref.png", b"\x89PNG\r\n\x1a\nabc", "image/png")},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "completed"
    assert fake.calls[-1]["files"] is not None


def test_music_lifecycle_and_invalid_genre(suite_env: tuple[Any, TestClient]) -> None:
    fake, client = suite_env
    bad = client.post("/openai/v1/audio/music", json={"prompt": "test", "genre": "invalid_xyz"})
    assert bad.status_code == 400

    res = client.post(
        "/openai/v1/audio/music",
        json={
            "prompt": "Midnight lofi",
            "duration": "short",
            "vocals": "instrumental",
            "genre": "lofi",
            "wait": True,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "completed"
    assert body["audio_url"]
    assert body["video_url"]
    assert fake.calls[-1]["tool"] == "music"
    assert fake.calls[-1]["music_options"] == {
        "duration": "short",
        "vocals": "instrumental",
        "genre": "lofi",
    }

    audio_resp = client.get(body["audio_url"])
    assert audio_resp.status_code == 200
    assert audio_resp.content.startswith(b"FAKE_MEDIA_BYTES_track")


def test_research_api_and_virtual_chat_model(suite_env: tuple[Any, TestClient]) -> None:
    _, client = suite_env
    res = client.post(
        "/openai/v1/research",
        json={"prompt": "Compare QUIC vs TCP", "auto_confirm": True, "wait": True},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "completed"
    assert "Deep Research Report" in body["report"]
    assert len(body["citations"]) == 1

    # Virtual model in standard /chat/completions
    chat_res = client.post(
        "/openai/v1/chat/completions",
        json={
            "model": "gemini-deep-research",
            "messages": [{"role": "user", "content": "Compare QUIC vs TCP"}],
        },
    )
    assert chat_res.status_code == 200
    msg = chat_res.json()["choices"][0]["message"]
    assert "Deep Research Report" in msg["content"]
    assert "https://docs.python.org" in msg["content"]
    assert msg["citations"][0]["url"] == "https://docs.python.org"


def test_image_edits_multipart_and_gif_format(suite_env: tuple[Any, TestClient]) -> None:
    fake, client = suite_env
    res = client.post(
        "/openai/v1/images/edits",
        data={"prompt": "Make it watercolor", "aspect_ratio": "16:9", "output_format": "gif"},
        files={"image": ("cat.png", b"\x89PNG\r\n\x1a\n123", "image/png")},
    )
    assert res.status_code == 200
    assert len(res.json()["data"]) == 1
    assert fake.calls[-1]["image_options"] == {"aspect_ratio": "16:9", "format": "gif"}
    assert fake.calls[-1]["files"] is not None


def test_chat_search_citations_canvas_and_sessions_skills(
    suite_env: tuple[Any, TestClient],
) -> None:
    fake, client = suite_env

    # Search virtual suffix -> citations in content + structured citations
    s_res = client.post(
        "/openai/v1/chat/completions",
        json={
            "model": "gemini-neon-search",
            "messages": [{"role": "user", "content": "Python status?"}],
        },
    )
    assert s_res.status_code == 200
    s_msg = s_res.json()["choices"][0]["message"]
    assert "https://python.org" in s_msg["content"]
    assert s_msg["citations"][0]["url"] == "https://python.org"
    assert fake.calls[-1]["tool"] == "search"

    # Canvas virtual suffix -> canvas_artifacts
    c_res = client.post(
        "/openai/v1/chat/completions",
        json={
            "model": "gemini-neon-canvas",
            "messages": [{"role": "user", "content": "Write app.py"}],
        },
    )
    assert c_res.status_code == 200
    assert c_res.json()["choices"][0]["message"]["canvas_artifacts"][0]["filename"] == "app.py"

    # Chats & Skills CRUD
    assert len(client.get("/openai/v1/chats").json()["data"]) == 1
    assert client.get("/openai/v1/chats/c_abc123").json()["turns"][0]["text"] == "world"
    assert client.delete("/openai/v1/chats/c_abc123").json()["deleted"] is True

    assert len(client.get("/openai/v1/skills").json()["data"]) == 1
    created = client.post(
        "/openai/v1/skills",
        json={"name": "Translator", "instructions": "Translate to EN"},
    )
    assert created.status_code == 200
    assert created.json()["name"] == "Translator"
    assert client.delete("/openai/v1/skills/sk_new").json()["deleted"] is True


def test_models_include_virtual_and_admin_ui(suite_env: tuple[Any, TestClient]) -> None:
    _, client = suite_env
    models = {m["id"] for m in client.get("/openai/v1/models").json()["data"]}
    for expected in (
        "gemini-veo",
        "gemini-lyria",
        "gemini-deep-research",
        "gemini-search",
        "gemini-canvas",
    ):
        assert expected in models

    ui = client.get("/admin/ui")
    assert ui.status_code == 200
    assert "Video Studio (Veo)" in ui.text
    assert "Music Studio (Lyria)" in ui.text

    root = client.get("/", follow_redirects=False)
    assert root.status_code == 307
    assert root.headers["location"] == "/admin/ui"


def test_slow_video_recovery_on_incomplete_process_session(
    suite_env: tuple[Any, TestClient],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake, client = suite_env
    poll_calls = 0

    async def _slow_generate(prompt: str, **kwargs: Any) -> GenerationResult:
        fake.last_polled_cid = "c_slow_vid"
        raise RuntimeError(
            "processSession completed without producing any output. The web protocol may have changed again."
        )

    async def _poll_latest(cid: str, limit: int = 10, match: Any = None) -> Any:
        nonlocal poll_calls
        poll_calls += 1
        assert cid == "c_slow_vid"
        if poll_calls == 1:
            return None
        return GenerationResult(
            text="Your video is ready!",
            videos=[SimpleNamespace(url="https://cdn.example/slow.mp4", thumbnail="")],
        )

    fake.start_chat = lambda **kwargs: SimpleNamespace(cid=None, metadata=[])  # type: ignore[method-assign]
    fake.generate_content = _slow_generate  # type: ignore[method-assign]
    fake.fetch_latest_chat_response = _poll_latest  # type: ignore[attr-defined]
    fake.clear_last_polled_cid = lambda: setattr(fake, "last_polled_cid", None)  # type: ignore[attr-defined]

    async def _fast_sleep(_sec: float) -> None:
        return None

    monkeypatch.setattr("gemini_webapi_proxy.services.jobs.asyncio.sleep", _fast_sleep)

    res = client.post(
        "/openai/v1/videos",
        json={"prompt": "Slow render test", "aspect_ratio": "16:9", "wait": True},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "completed"
    assert poll_calls == 2


def test_serialize_research_plan_handles_string_steps() -> None:
    from gemini_webapi_proxy.services.research import _serialize_plan

    plan = SimpleNamespace(
        title="SQLite vs DuckDB",
        research_id="res_1",
        cid="c_1",
        confirm_prompt="Start research",
        steps=["Compare WAL throughput", "Benchmark analytical queries"],
        response_text="Plan ready",
    )
    out = _serialize_plan(plan)
    assert out is not None
    assert out["steps"] == [
        {"title": "Compare WAL throughput", "description": ""},
        {"title": "Benchmark analytical queries", "description": ""},
    ]
