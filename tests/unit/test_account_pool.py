"""Unit & route tests for the multi-account cookie pool and automatic failover."""

from __future__ import annotations

import asyncio
import json
import os
import stat
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from gemini_webapi_proxy.app import create_app
from gemini_webapi_proxy.client import pool
from gemini_webapi_proxy.client.account_pool import (
    AccountPool,
    classify_failure,
    extract_remaining_credits,
)
from gemini_webapi_proxy.config import Settings, reset_settings_cache
from gemini_webapi_proxy.errors import UpstreamRefusalError
from gemini_webapi_proxy.schemas import ChatMessage
from gemini_webapi_proxy.services.chat import create_chat_completion, create_image_generation


def _make_settings(tmp_path: Path, **overrides) -> Settings:
    defaults = {
        "data_dir": tmp_path,
        "account_cooldown_seconds": 300.0,
        "account_auth_cooldown_seconds": 1800.0,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _fake_webapi_client(
    *,
    text: str = "ok",
    images: list | None = None,
    fail_exc: Exception | None = None,
    account_status_name: str = "AVAILABLE",
    remaining: str = "2400",
):
    client = SimpleNamespace()
    client.account_status = SimpleNamespace(name=account_status_name)
    client.abuse_status = {"is_clean": True}
    client.usage_info = {
        "pools": [{"pool_type": "GXU_FIVE_HOURLY", "remaining_credits": remaining}]
    }
    client.extra_quota = None
    client.raw_models = list
    client.list_models = lambda: [SimpleNamespace(name="gemini-auto")]
    client.close = AsyncMock()
    client.fetch_usage_info = AsyncMock(return_value=client.usage_info)

    async def _gen(*args, **kwargs):
        if fail_exc is not None:
            raise fail_exc
        return SimpleNamespace(text=text, thoughts=None, images=images or [])

    client.generate_content = AsyncMock(side_effect=_gen)
    return client


def test_account_pool_persistence_permissions_and_redaction(tmp_path: Path) -> None:
    ap = AccountPool()
    ap.upsert_slot(
        account_id="acc-1",
        label="Primary Ultra",
        cookies_raw="__Secure-1PSID=secret_psid_1; __Secure-1PSIDTS=secret_ts_1",
        priority=100,
    )
    ap.upsert_slot(
        account_id="acc-2",
        label="Backup Ultra",
        cookies_raw="__Secure-1PSID=secret_psid_2; __Secure-1PSIDTS=secret_ts_2",
        priority=90,
    )

    path = ap.persist_to_disk(tmp_path / "accounts.json")
    assert path.is_file()
    mode = stat.S_IMODE(os.stat(path).st_mode)
    assert mode == 0o600

    # Public dict must never contain cookie secrets
    summary_text = json.dumps(ap.summary())
    assert "secret_psid_1" not in summary_text
    assert "secret_psid_2" not in summary_text
    assert ap.summary()["total_accounts"] == 2
    assert ap.summary()["available_accounts"] == 2

    # Reload into fresh AccountPool
    ap2 = AccountPool()
    count = ap2.load_from_disk(path, force=True)
    assert count == 2
    assert ap2.get_slot("acc-1") is not None
    assert ap2.get_slot("acc-2") is not None


def test_account_pool_round_robin_and_circuit_breaker_cooldown(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path, account_cooldown_seconds=300.0)
    ap = AccountPool()
    ap.upsert_slot(account_id="acc-a", cookies_raw="__Secure-1PSID=a1", priority=100)
    ap.upsert_slot(account_id="acc-b", cookies_raw="__Secure-1PSID=b1", priority=100)

    c1 = ap.select_candidates(strategy="round_robin", now=1000.0)
    c2 = ap.select_candidates(strategy="round_robin", now=1001.0)
    assert [s.account_id for s in c1] == ["acc-a", "acc-b"]
    assert [s.account_id for s in c2] == ["acc-b", "acc-a"]

    # Put acc-a into 300s cooldown
    ap.mark_failure(
        ap.get_slot("acc-a"),  # type: ignore[arg-type]
        RuntimeError("I encountered an error doing what you asked."),
        settings,
        is_auth_failure=False,
        now=1000.0,
    )
    during_cd = ap.select_candidates(strategy="round_robin", now=1100.0)
    assert [s.account_id for s in during_cd] == ["acc-b"]

    # After 300s cooldown expires, acc-a is healthy again
    after_cd = ap.select_candidates(strategy="round_robin", now=1305.0)
    assert {s.account_id for s in after_cd} == {"acc-a", "acc-b"}


def test_classify_failure_and_remaining_credits() -> None:
    assert classify_failure(RuntimeError("Permission denied. Account status: UNAUTHENTICATED")) == (
        True,
        True,
    )
    assert classify_failure(
        RuntimeError(
            "I couldn't generate the image because this turn has reached its tool-call limit."
        )
    ) == (True, False)
    assert classify_failure(UpstreamRefusalError("tool call limit reached")) == (True, False)
    assert classify_failure(ValueError("bad user input")) == (False, False)

    assert (
        extract_remaining_credits(
            {"pools": [{"pool_type": "GXU_FIVE_HOURLY", "remaining_credits": "2400"}]}
        )
        == "GXU_FIVE_HOURLY:2400"
    )


def test_image_and_chat_failover_switches_account_transparently(
    tmp_path: Path, monkeypatch
) -> None:
    settings = _make_settings(tmp_path, account_strategy="priority")
    pool.account_pool.clear_memory()

    pool.account_pool.upsert_slot(
        account_id="acc-primary",
        cookies_raw="__Secure-1PSID=p1",
        priority=100,
    )
    pool.account_pool.upsert_slot(
        account_id="acc-backup",
        cookies_raw="__Secure-1PSID=b1",
        priority=90,
    )
    pool.account_pool.persist_to_disk(settings.accounts_path)

    failing_client = _fake_webapi_client(
        fail_exc=RuntimeError(
            "Upstream refused request: tool-call limit for this turn has been reached"
        )
    )
    healthy_img = SimpleNamespace(url="https://lh3.googleusercontent.com/fake.png")
    healthy_client = _fake_webapi_client(text="done", images=[healthy_img], remaining="1999")

    async def _fake_create(cfg, bundle, *, auth_user, proxy=None):
        return failing_client if bundle.psid == "p1" else healthy_client

    monkeypatch.setattr(pool, "_create_and_init_client", _fake_create)
    monkeypatch.setattr(
        "gemini_webapi_proxy.services.chat._image_to_b64",
        AsyncMock(return_value="iVBORw0KGgo="),
    )

    try:
        # 1. Image generation fails over from acc-primary -> acc-backup transparently
        img_res = asyncio.run(
            create_image_generation(
                settings,
                model="gemini-2.5-flash-image",
                prompt="studio bottle",
                n=1,
                size="1024x1024",
                response_format="b64_json",
            )
        )
        assert len(img_res.data) == 1
        assert img_res.data[0].b64_json == "iVBORw0KGgo="
        assert pool.account_pool.get_slot("acc-primary").status == "cooldown"  # type: ignore[union-attr]
        assert pool.account_pool.get_slot("acc-backup").success_count == 1  # type: ignore[union-attr]

        # 2. Next chat completion skips cooled acc-primary and hits acc-backup directly
        chat_res = asyncio.run(
            create_chat_completion(
                settings,
                model="gemini-auto",
                messages=[ChatMessage(role="user", content="hello")],
            )
        )
        assert chat_res.choices[0].message["content"] == "done"
        assert pool.account_pool.get_slot("acc-backup").success_count == 2  # type: ignore[union-attr]
        assert failing_client.generate_content.call_count == 1
    finally:
        pool.account_pool.clear_memory()


def test_admin_accounts_crud_and_usage_pool_routes(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GOP_DATA_DIR", str(tmp_path))
    reset_settings_cache()
    pool.account_pool.clear_memory()

    fake_clients: dict[str, object] = {}

    async def _fake_create(cfg, bundle, *, auth_user, proxy=None):
        c = _fake_webapi_client(text="ok", remaining="3200")
        fake_clients[bundle.psid] = c
        return c

    monkeypatch.setattr(pool, "_create_and_init_client", _fake_create)
    app = create_app()
    client = TestClient(app)

    try:
        # Add account 1
        r1 = client.post(
            "/admin/accounts",
            json={
                "account_id": "ultra-1",
                "label": "Ultra Account 1",
                "cookies": "__Secure-1PSID=cookie_one; __Secure-1PSIDTS=ts1",
                "priority": 100,
            },
        )
        assert r1.status_code == 200
        body1 = r1.json()
        assert body1["status"] == "ok"
        assert body1["account"]["account_id"] == "ultra-1"
        assert "cookie_one" not in r1.text

        # Add account 2 without eager validation
        r2 = client.post(
            "/admin/accounts",
            json={
                "account_id": "ultra-2",
                "label": "Ultra Account 2",
                "cookies": "__Secure-1PSID=cookie_two; __Secure-1PSIDTS=ts2",
                "priority": 90,
                "validate": False,
            },
        )
        assert r2.status_code == 200
        assert r2.json()["pool"]["total_accounts"] == 2

        # List accounts
        rl = client.get("/admin/accounts")
        assert rl.status_code == 200
        assert rl.json()["total_accounts"] == 2
        assert "cookie_one" not in rl.text and "cookie_two" not in rl.text

        # Patch account (disable then re-enable + reset cooldown)
        rp = client.patch("/admin/accounts/ultra-2", json={"enabled": False})
        assert rp.status_code == 200
        assert rp.json()["account"]["status"] == "disabled"

        rp2 = client.patch(
            "/admin/accounts/ultra-2", json={"enabled": True, "reset_cooldown": True}
        )
        assert rp2.status_code == 200
        assert rp2.json()["account"]["enabled"] is True

        # Probe account 2
        rprobe = client.post("/admin/accounts/ultra-2/probe")
        assert rprobe.status_code == 200
        assert rprobe.json()["ok"] is True

        # Usage includes pool summary
        rusage = client.get("/admin/usage")
        assert rusage.status_code == 200
        assert rusage.json()["pool"]["total_accounts"] == 2

        # Delete account 2
        rd = client.delete("/admin/accounts/ultra-2")
        assert rd.status_code == 200
        assert rd.json()["pool"]["total_accounts"] == 1
    finally:
        pool.account_pool.clear_memory()
        reset_settings_cache()
