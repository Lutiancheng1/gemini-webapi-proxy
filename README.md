<div align="center">

# 🌐 Gemini WebAPI Proxy

**OpenAI-compatible all-in-one reverse-engineered gateway to Google Gemini Web (Chat, Image/Edit/GIF, Veo Video, Lyria Music, Deep Research, Search & Canvas, Chats/Skills, and built-in Admin Console).**
Drop-in `base_url` replacement for any OpenAI client — **no API key, reuses your browser login**.

[![Release](https://img.shields.io/github/v/release/Lutiancheng1/gemini-webapi-proxy)](https://github.com/Lutiancheng1/gemini-webapi-proxy/releases)
[![Last Commit](https://img.shields.io/github/last-commit/Lutiancheng1/gemini-webapi-proxy)](https://github.com/Lutiancheng1/gemini-webapi-proxy/commits/main)
[![CI](https://img.shields.io/github/actions/workflow/status/Lutiancheng1/gemini-webapi-proxy/ci.yml?branch=main&label=lint%2Ftest)](https://github.com/Lutiancheng1/gemini-webapi-proxy/actions)
[![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org)
[![Docker](https://img.shields.io/badge/docker-ghcr.io%2Flutiancheng1%2Fgemini--webapi--proxy-blue)](https://ghcr.io/Lutiancheng1/gemini-webapi-proxy)
[![Stars](https://img.shields.io/github/stars/Lutiancheng1/gemini-webapi-proxy)](https://github.com/Lutiancheng1/gemini-webapi-proxy/stargazers)
[![Forks](https://img.shields.io/github/forks/Lutiancheng1/gemini-webapi-proxy)](https://github.com/Lutiancheng1/gemini-webapi-proxy/network/members)
[![Issues](https://img.shields.io/github/issues/Lutiancheng1/gemini-webapi-proxy)](https://github.com/Lutiancheng1/gemini-webapi-proxy/issues)
[![macOS](https://img.shields.io/badge/platform-macOS%20%7C%20Linux-lightgrey)](https://github.com/Lutiancheng1/gemini-webapi-proxy)
[![FastAPI](https://img.shields.io/badge/FastAPI-009485?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)](https://www.docker.com)

`pip install git+https://github.com/Lutiancheng1/gemini-webapi-proxy.git`

[English](README.md) · [中文](README.zh.md)

</div>

<p align="center">
  <img src="docs/assets/hero-lemon.png" alt="Lemon watercolor generated through the proxy" width="512">
  <br><em>Generated via <code>POST /openai/v1/images/generations</code> · <code>gemini-2.5-pro-image</code></em>
</p>

---

## 🤔 Why this project?

Google's official Gemini API requires a paid API key with separate quota. **This
proxy is for people who already have a Gemini Web session** (you log in via
browser, free daily quota) and want to use that session from any OpenAI-style
client — without copy-pasting prompts into the web UI.

- **No API key, no payment.** Uses your existing Gemini Web login (full
  Cookie header, desktop browser cookies, or multi-account cookie pool).
- **One server, every OpenAI client.** Point OpenAI Python SDK, Cherry Studio,
  OpenWebUI, LobeChat, NextChat, ChatBox, or your own scripts at
  `http://localhost:4982/openai`.
- **Full Gemini Web multimodal suite.** Beyond chat and base64 image gen/edit,
  unlock **Veo video generation**, **Lyria music generation**, **Deep Research**,
  **Google Search with citations**, **Canvas**, **multimodal file inputs**,
  **server-side Chats/Skills**, and a built-in **Web Admin Console (`/admin/ui`)**.
- **Multi-account pool + Docker one-liner.** Automatic round-robin/priority
  failover with circuit-breaker cooldown (`1053` / `429` / auth errors) and
  zero-downtime cookie hot-reload.

> **Disclaimer:** This project is not affiliated with Google. It uses
> [`gemini-webapi`](https://github.com/HanaokaYuzu/Gemini-API), a
> reverse-engineered client of the Gemini Web frontend. Usage is subject
> to Google's Terms of Service. You are responsible for your own usage.

---

## 📑 Table of contents

- [✨ Features](#-features)
- [🚀 Quick Start](#-quick-start)
- [🔌 Wiring a client](#-wiring-a-client)
- [🖼 Image generation](#-image-generation)
- [⚙️ Configuration](#-configuration)
- [🏗 Architecture](#-architecture)
- [🐳 Deployment & operations](#-deployment--operations)
- [🛣 Roadmap](#-roadmap)
- [🧪 Development](#-development)
- [❓ Troubleshooting](#-troubleshooting)
- [🤝 Contributing](#-contributing)
- [⚖️ License](#-license)
- [🙏 Acknowledgements](#-acknowledgements)

---

## ✨ Features

- **Drop-in OpenAI API** — point any OpenAI client (Python SDK, OpenAI CLI, ChatBox, NextChat, LobeChat, Outsider Studio, …) at `http://localhost:4982/openai`
- **Gemini 4 & streaming chat completions** — supports SSE streaming (`stream=true`) and non-streaming JSON, `reasoning_effort` (`low`/`medium`/`high`) with `reasoning_content`, multimodal file inputs (images/PDF/audio/video), server-side `chat_id` continuation, and temporary mode
- **Video generation (Veo)** — async OpenAI-style `POST /openai/v1/videos`, `GET /openai/v1/videos/{id}`, `GET /openai/v1/videos/{id}/content` (text-to-video, image-to-video, `16:9`/`9:16`, MP4/GIF + thumbnail, automatic slow-turn recovery & quota failover)
- **Music generation (Lyria)** — `POST /openai/v1/audio/music`, `GET /openai/v1/audio/music/{id}`, `GET /openai/v1/audio/music/{id}/content` (configurable `duration`, `vocals`, `genre`, MP3/MP4 download)
- **Deep Research, Search & Canvas** — async `POST /openai/v1/research` (+ plan confirmation) and virtual chat models (`gemini-deep-research`, `gemini-search`, `gemini-canvas`) with structured citations & Canvas artifacts
- **Full Image suite** — `POST /openai/v1/images/generations` (`aspect_ratio`, `output_format="gif"`, reference images) and `POST /openai/v1/images/edits` (multipart/JSON image-to-image editing), returning base64 only
- **Server-side Chats & Skills (Gems)** — `GET/DELETE /openai/v1/chats` and CRUD `/openai/v1/skills`
- **Built-in Web Admin Console (`/admin/ui`)** — zero-CDN single-page dashboard for multi-account pool management, cookie hot-reload, and an interactive multimodal playground
- **Multi-account Cookie Pool & Circuit Breaker** — round-robin / priority failover across multiple accounts with automatic cooldown on quota (`1053` / `429`) or auth errors
- **One-command Docker** — Node 22 + Python 3.12 + shared Chromium (`processSession` BotGuard sidecar ready), `docker compose up -d`

## 🚀 Quick Start

You need:

- **Node.js 18+** (for `playwright-core` BotGuard sidecar used by Gemini Web's `processSession` transport) and **Python 3.11+**, plus one of:
- **A full `Cookie` request header** copied from a signed-in `gemini.google.com` session (`GOP_GEMINI_COOKIES_RAW`), **or**
- **A logged-in desktop browser session** (Firefox / Safari / Chrome), **or**
- A Netscape `cookies.txt` / raw Cookie header file.

Pick one install path:

### Option A: From source

```bash
git clone https://github.com/Lutiancheng1/gemini-webapi-proxy
cd gemini-webapi-proxy
python3 -m venv .venv
.venv/bin/pip install -e ".[browser-cookie,dev]"
.venv/bin/playwright install chromium
npm install --omit=dev
./start.sh
```

### Option C: Docker (long-running)

```bash
git clone https://github.com/Lutiancheng1/gemini-webapi-proxy
cd gemini-webapi-proxy
bash scripts/docker-up.sh
```

`scripts/docker-up.sh` syncs your browser cookies into `data/runtime.env`
(only needed on macOS — Linux hosts can use env vars directly), then
launches the container.

In all three cases, verify the service:

```bash
curl -sS http://localhost:4982/health
# {"status":"ok","service":"gemini-webapi-proxy"}
```

See [docs/docker.md](docs/docker.md) for the full deployment guide.

## 🔌 Wiring a client

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://localhost:4982/openai/v1",
    api_key="not-verified",   # any non-empty string; or set GOP_API_KEY
)

resp = client.chat.completions.create(
    model="gemini-hydrogen",  # or legacy alias "gemini-3-flash"
    messages=[{"role": "user", "content": "Reply with exactly: pong"}],
    stream=False,             # stream=True is also supported (SSE)
)
print(resp.choices[0].message.content)
```

Live Gemini 4 models (such as `gemini-auto`, `gemini-hydrogen`, `gemini-neon`,
`gemini-carbon`) are discovered automatically, while legacy aliases (`gemini-3-flash`,
`gemini-3-pro`, `gemini-2.5-flash-image`, `gemini-2.5-pro-image`) stay mapped.
Inspect what your deployment advertises with:

```bash
curl -sS http://localhost:4982/openai/v1/models | python3 -m json.tool
```

See [docs/studio.md](docs/studio.md) for connecting OpenAI-compatible
desktop apps, and [docs/api.md](docs/api.md) for the full API reference.

## 🖼 Image generation

```python
import base64, pathlib

img = client.images.generate(
    model="gemini-2.5-pro-image",       # stable alias — see /openai/v1/models
    prompt="a still life watercolor of lemons in a bowl, soft pastel colors",
    n=1,
    response_format="b64_json",
)
pathlib.Path("out.png").write_bytes(base64.b64decode(img.data[0].b64_json))
```

With a reference image:

```python
import base64, pathlib

data_url = (
    "data:image/png;base64,"
    + base64.b64encode(pathlib.Path("ref.png").read_bytes()).decode()
)
img = client.images.generate(
    model="gemini-2.5-pro-image",
    prompt="a portrait in the same style as the reference",
    n=1, size="1024x1024",
    extra_body={"image": [data_url]},
)
pathlib.Path("out.png").write_bytes(base64.b64decode(img.data[0].b64_json))
```

The proxy always returns `b64_json` (never Google CDN URLs) because most
downstream clients can't fetch `lh3.googleusercontent.com/...` directly.
See [docs/api.md](docs/api.md#reference-images) and
[docs/downloaders.md](docs/downloaders.md) for the download chain.

### Full-suite endpoints overview

| Capability | Endpoint / Virtual Model | Notes |
|------------|--------------------------|-------|
| **Admin Console & Playground** | `GET /admin/ui` (`/` redirects here) | Multi-account pool, Cookie hot-reload, interactive Chat / Image / Video / Music / Deep Research playground |
| **Video (Veo)** | `POST /openai/v1/videos` · `GET /openai/v1/videos/{id}` · `GET /openai/v1/videos/{id}/content` | Text-to-video, image-to-video, `aspect_ratio` (`16:9`/`9:16`), `format` (`video`/`gif`) |
| **Music (Lyria)** | `POST /openai/v1/audio/music` · `GET /openai/v1/audio/music/{id}` · `GET /openai/v1/audio/music/{id}/content` | `duration`, `vocals`, `genre`; outputs MP3/MP4 |
| **Deep Research** | `POST /openai/v1/research` · `POST /openai/v1/research/{id}/confirm` · `model="gemini-deep-research"` | Auto-plan, confirm, poll, and return full cited report |
| **Image Edit / GIF** | `POST /openai/v1/images/edits` · `POST /openai/v1/images/generations` | Multipart/JSON editing, `aspect_ratio`, `output_format="gif"` |
| **Search & Canvas** | `model="gemini-search"` · `model="gemini-canvas"` | Native Google Search with citations & Canvas artifacts in `/chat/completions` |
| **Chats & Skills (Gems)** | `GET/DELETE /openai/v1/chats` · `GET/POST/PATCH/DELETE /openai/v1/skills` | Server-side conversation history & Gems management |

## ⚙️ Configuration

All configuration is via environment variables. The `GOP_` prefix is
recommended; a few unprefixed names (`PORT`, `USE_BROWSER_COOKIES`, …)
are kept as legacy aliases for compatibility.

| Variable | Default | Description |
|----------|---------|-------------|
| `GOP_PORT` | `4982` | listen port |
| `GOP_HOST` | `0.0.0.0` | listen address |
| `GOP_API_KEY` | _(empty)_ | when set, require `Authorization: Bearer <key>` |
| `GOP_COOKIE_SOURCE` | `browser` | `browser` / `env` / `file` |
| `GOP_BROWSER` | `auto` | preferred browser: `auto` / `safari` / `chrome` / `edge` / `brave` / `chromium` |
| `GOP_COOKIE_FILE` | _(empty)_ | path to a Netscape `cookies.txt` or raw Cookie header file |
| `GOP_GEMINI_COOKIES_RAW` | _(empty)_ | full `Cookie` request header (recommended; auto-extracts `1PSID`/`1PSIDTS`) |
| `GOP_AUTH_USER` | `0` | Google multi-account slot (`/u/0/`, `/u/5/`, …) |
| `GOP_REFRESH_INTERVAL` | `1440` | background cookie rotation interval in minutes (`0` disables) |
| `GOP_HTTP_PROXY` | _(empty)_ | `auto` (detects OS proxy or standard Clash `7890` / Clash Verge `7897` / etc.), manual URL (e.g. `http://127.0.0.1:7890`), or `none` for direct |
| `GOP_VERIFY_SSL` | `true` | set `false` for local MITM proxies with custom CA certs |
| `GOP_ENABLE_STREAM` | `true` | enable SSE streaming (`stream=true`) on chat completions |
| `GOP_CHAT_TIMEOUT` | `180` | seconds |
| `GOP_IMAGE_TIMEOUT` | `300` | seconds |
| `GOP_VIDEO_TIMEOUT` | `600` | seconds (Veo generation + server-side polling recovery) |
| `GOP_MUSIC_TIMEOUT` | `300` | seconds (Lyria generation + media download) |
| `GOP_RESEARCH_TIMEOUT` | `600` | seconds (Deep Research plan + execution) |
| `GOP_INIT_TIMEOUT` | `120` | seconds |
| `GOP_JOB_TTL_SECONDS` | `86400` | async job & artifact retention in seconds |
| `GOP_ACCOUNT_STRATEGY` | `round_robin` | multi-account selection: `round_robin` or `priority` |
| `GOP_ACCOUNT_COOLDOWN_SECONDS` | `300` | cooldown after quota (`1053` / `429`) or transient errors |
| `GOP_ACCOUNT_AUTH_COOLDOWN_SECONDS` | `1800` | cooldown after `UNAUTHENTICATED` / expired cookies |
| `GOP_PROBE_ON_START` | `false` | probe models at startup |
| `GOP_LOG_FORMAT` | `console` | `console` (dev) or `json` (container) |
| `GOP_LOG_LEVEL` | `INFO` | `DEBUG` / `INFO` / `WARNING` / `ERROR` / `CRITICAL` |
| `GOP_DATA_DIR` | `./data` | where `accounts.json`, `model_registry.json`, and `artifacts/` live |

See [docs/configuration.md](docs/configuration.md) for the full list and
detailed semantics.

## 🏗 Architecture

```
┌─────────────────────────── FastAPI (uvicorn) ───────────────────────────┐
│  /health  /ready  /admin/ui (Web Console & Playground)                  │
│  /openai/v1/models   /openai/v1/chat/completions (SSE / Search / Canvas)│
│  /openai/v1/images/{generations,edits}   /openai/v1/videos (Veo)        │
│  /openai/v1/audio/music (Lyria)          /openai/v1/research            │
│  /openai/v1/chats    /openai/v1/skills   /admin/{accounts,cookies,usage}│
│                                                                         │
│  ┌──────────────┐   ┌────────────────────────┐   ┌───────────────────┐  │
│  │ Cookie       │ → │ Multi-Account Pool &   │ → │ gemini-webapi     │  │
│  │ Sources      │   │ Circuit-Breaker Router │   │ (processSession + │  │
│  └──────────────┘   └────────────────────────┘   │  BotGuard sidecar)│  │
│                                                  └───────────────────┘  │
│  ┌─────────────────────── Async JobStore & Media Pipeline ────────────┐ │
│  │ Slow-turn server-side chat polling recovery + CDN download chain   │ │
│  │ (curl_cffi / httpx / Playwright Chromium / library-save fallback)  │ │
│  └────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────┘
```

- **Pluggable cookie sources** (`gemini_webapi_proxy.cookies`) — browser,
  env, file, or hot-reloaded multi-account pool (`data/accounts.json`).
- **Multi-account pool & failover** (`gemini_webapi_proxy.client.account_pool`) —
  round-robin / priority routing with automatic circuit-breaker cooldown on
  quota (`1053` / `429`), refusal, or auth failures.
- **Async JobStore & recovery** (`gemini_webapi_proxy.services.jobs`) —
  unified background task manager for Veo, Lyria, and Deep Research with
  automatic server-side `read_chat` polling when `processSession` closes early.
- **Dynamic model & virtual tool registry** (`gemini_webapi_proxy.client.registry`) —
  discovers live Gemini 4 models (`gemini-auto`, `gemini-hydrogen`,
  `gemini-neon`, `gemini-carbon`), keeps legacy aliases working, and exposes
  virtual tool models (`gemini-veo`, `gemini-lyria`, `gemini-deep-research`,
  `gemini-search`, `gemini-canvas`).

See [docs/architecture.md](docs/architecture.md) for the deeper data flow
(cookie bootstrap → registry sync → request → RPC → downloader chain →
b64 response).

## 🐳 Deployment & operations

- **[Docker on macOS](docs/docker.md)** — long-running container with
  `restart: unless-stopped`, syncs Safari cookies via `scripts/docker-up.sh`.
- **[Docker on Linux](docs/docker.md#linux-host)** — set `GOP_GEMINI_1PSID` /
  `GOP_GEMINI_1PSIDTS` in `.env`; no browser cookie source needed.
- **Bare-metal / venv** — `./start.sh` or `python -m gemini_webapi_proxy`.
- **Cookie refresh** — Safari re-login → `python scripts/sync_runtime_env.py`
  → `docker compose restart`. See
  [docs/troubleshooting.md](docs/troubleshooting.md#cookie-cache).

## 🛣 Roadmap

- [x] **Streaming chat completions (SSE) & `reasoning_content`** — shipped in `v0.2.0`
- [x] **Hot cookie reload (`POST /admin/cookies`) & auto local proxy detection** — shipped in `v0.2.0`–`v0.2.1`
- [x] **Multi-account cookie pool with circuit-breaker failover (`/admin/accounts`)** — shipped
- [x] **Veo video generation (`/openai/v1/videos`, text/image-to-video, MP4/GIF, slow-turn recovery)** — shipped
- [x] **Lyria music generation (`/openai/v1/audio/music`, MP3/MP4)** — shipped
- [x] **Deep Research (`/openai/v1/research` + `gemini-deep-research`), Search & Canvas (`gemini-search`, `gemini-canvas`)** — shipped
- [x] **Image edits (`/openai/v1/images/edits`), multimodal chat files, server-side Chats & Skills CRUD** — shipped
- [x] **Built-in zero-CDN Web Admin Console & Playground (`/admin/ui`)** — shipped
- [ ] **Persistent SQLite/Redis job store** — survive container restarts for in-flight long tasks
- [ ] **Per-model rate limits** — token-bucket per model id
- [ ] **Prometheus `/metrics` endpoint** — latency, error rate, and per-account quota gauges

## 🧪 Development

```bash
git clone https://github.com/Lutiancheng1/gemini-webapi-proxy
cd gemini-webapi-proxy
python3 -m venv .venv
.venv/bin/pip install -e ".[browser-cookie,dev]"
.venv/bin/playwright install chromium
.venv/bin/pytest tests/ -v
.venv/bin/ruff check
.venv/bin/ruff format
.venv/bin/mypy src/
bash scripts/e2e-image.sh   # requires a real Gemini session
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for the full contribution workflow,
[docs/architecture.md](docs/architecture.md) for the design, and
[examples/](examples/) for runnable code samples.

## ❓ Troubleshooting

The short version:

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| `Failed to connect to localhost:4982` | server not started | `bash scripts/docker-up.sh` or `./start.sh` |
| 401 / `AuthError` from upstream | cookie expired | re-login in Safari, re-run `scripts/sync_runtime_env.py`, `docker compose restart` |
| 403 `"I cannot fulfill..."` | upstream safety filter | try a different prompt, or check the model list |
| 502 with `Multiple cookies exist` | `.com` vs `.com.hk` duplicates | already auto-filtered; if not, `docker compose restart` |
| 502 (b64 download) | Playwright missing | `playwright install chromium` (host) or rebuild Docker image |
| Upstream `Unknown model name: gemini-2.5-pro-image` against a `gemini-3-pro` request | fixed in 0.1.0 — re-pull the image and restart | `docker compose pull && docker compose up -d` |

Full troubleshooting matrix: [docs/troubleshooting.md](docs/troubleshooting.md).

## 🤝 Contributing

PRs welcome! Read [CONTRIBUTING.md](CONTRIBUTING.md) for the dev setup,
conventional-commit format, and the release process. Bug reports go to
[GitHub Issues](https://github.com/Lutiancheng1/gemini-webapi-proxy/issues);
security issues go to the address in [SECURITY.md](SECURITY.md), not to
public issues.

## ⚖️ License

This project is licensed under **GPL-3.0-or-later**. See [LICENSE](LICENSE).

It depends on [`gemini-webapi`](https://github.com/HanaokaYuzu/Gemini-API),
which is also GPL-3.0. By installing the runtime dependency, you agree to
its license.

The project is **not affiliated with Google** and provides no warranty.
Use it only in compliance with Google's Terms of Service.

## 🙏 Acknowledgements

- [HanaokaYuzu/Gemini-API](https://github.com/HanaokaYuzu/Gemini-API) —
  the upstream reverse-engineered client without which this project
  would not exist
- [luuquangvu/Gemini-API](https://github.com/luuquangvu/Gemini-API) (upstream
  [PR #387](https://github.com/HanaokaYuzu/Gemini-API/pull/387)) —
  for the `processSession` / BotGuard / Gemini 4 / multimodal tool protocol
  contributions that this gateway builds on
- The OpenAI Python SDK team — for a clean, widely-implemented API
  contract that makes this kind of gateway easy to build
- All [contributors](https://github.com/Lutiancheng1/gemini-webapi-proxy/graphs/contributors)
  and early testers
