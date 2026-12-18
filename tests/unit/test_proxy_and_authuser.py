"""Unit tests for proxy auto-detection, authuser endpoint scoping, and curl_cffi downloader."""

from __future__ import annotations

import importlib

from gemini_webapi_proxy.client.webapi import apply_authuser_endpoints
from gemini_webapi_proxy.config import Settings, reset_settings_cache
from gemini_webapi_proxy.utils import proxy as proxy_utils


def test_detect_local_proxy_prefers_system_proxy(monkeypatch):
    monkeypatch.setattr(proxy_utils, "detect_system_proxy", lambda **kw: "http://127.0.0.1:7890")
    monkeypatch.setattr(proxy_utils, "_is_local_port_open", lambda port, **kw: False)
    assert proxy_utils.detect_local_proxy() == "http://127.0.0.1:7890"


def test_detect_system_proxy_skips_unreachable_loopback_port(monkeypatch):
    monkeypatch.setattr(
        proxy_utils,
        "_iter_system_proxies",
        lambda: ["http://127.0.0.1:7897", "http://127.0.0.1:7890"],
    )
    monkeypatch.setattr(proxy_utils, "_is_local_port_open", lambda port, **kw: port == 7890)
    assert proxy_utils.detect_system_proxy() == "http://127.0.0.1:7890"


def test_detect_local_proxy_falls_back_to_common_clash_ports(monkeypatch):
    monkeypatch.setattr(proxy_utils, "detect_system_proxy", lambda **kw: None)
    monkeypatch.setattr(proxy_utils, "_is_local_port_open", lambda port, **kw: port == 7890)
    assert proxy_utils.detect_local_proxy() == "http://127.0.0.1:7890"


def test_detect_local_proxy_returns_none_when_no_proxy_open(monkeypatch):
    monkeypatch.setattr(proxy_utils, "detect_system_proxy", lambda **kw: None)
    monkeypatch.setattr(proxy_utils, "_is_local_port_open", lambda port, **kw: False)
    assert proxy_utils.detect_local_proxy() is None


def test_config_http_proxy_auto_and_none(monkeypatch):
    reset_settings_cache()
    monkeypatch.setattr(
        "gemini_webapi_proxy.config.detect_local_proxy", lambda: "http://127.0.0.1:7890"
    )
    monkeypatch.setenv("GOP_HTTP_PROXY", "auto")
    s_auto = Settings(_env_file=None)
    assert s_auto.http_proxy == "http://127.0.0.1:7890"

    monkeypatch.setenv("GOP_HTTP_PROXY", "none")
    s_none = Settings(_env_file=None)
    assert s_none.http_proxy is None

    monkeypatch.setenv("GOP_HTTP_PROXY", "http://127.0.0.1:8888")
    s_manual = Settings(_env_file=None)
    assert s_manual.http_proxy == "http://127.0.0.1:8888"


def test_apply_authuser_endpoints_scopes_and_resets():
    client_mod = importlib.import_module("gemini_webapi.client")
    gat_mod = importlib.import_module("gemini_webapi.utils.get_access_token")
    bg_mod = importlib.import_module("gemini_webapi.utils.botguard")

    try:
        apply_authuser_endpoints(1)
        assert str(client_mod.Endpoint.INIT) == "https://gemini.google.com/u/1/app"
        assert (
            str(client_mod.Endpoint.BATCH_EXEC)
            == "https://gemini.google.com/u/1/_/BardChatUi/data/batchexecute"
        )
        assert str(gat_mod.Endpoint.INIT) == "https://gemini.google.com/u/1/app"
        assert str(bg_mod.Endpoint.INIT) == "https://gemini.google.com/u/1/app"

        apply_authuser_endpoints(0)
        assert str(client_mod.Endpoint.INIT) == "https://gemini.google.com/app"
        assert str(gat_mod.Endpoint.INIT) == "https://gemini.google.com/app"
    finally:
        apply_authuser_endpoints(0)
