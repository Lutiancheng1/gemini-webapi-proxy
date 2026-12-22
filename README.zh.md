<div align="center">

# 🌐 Gemini WebAPI Proxy

**Google Gemini Web 的全功能 OpenAI 兼容网关（对话、生图/改图/GIF、Veo 视频、Lyria 音乐、Deep Research、联网搜索与 Canvas、服务端会话/Skills 及内置可视化管理台）。**
任意 OpenAI 客户端直接换 `base_url` 就能用 —— **无需 API Key,复用浏览器登录态**。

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
  <img src="docs/assets/hero-lemon.png" alt="通过代理生成的水彩柠檬" width="512">
  <br><em>由 <code>POST /openai/v1/images/generations</code> 调用 <code>gemini-2.5-pro-image</code> 生成</em>
</p>

---

## 🤔 为什么需要这个项目?

Google 官方 Gemini API 需要付费 API Key + 独立配额。**本项目给已经登录
Gemini Web 的人用** —— 浏览器里登录就有免费每日额度,想把这个会话
从任何 OpenAI 风格客户端(脚本、LobeChat、NextChat、Outsider Studio …)用上,
不用反复复制粘贴 prompt 到网页。

- **无需 API Key，无需付费。** 复用你现有的 Gemini Web 登录态（完整 Cookie Header / 桌面浏览器 Cookie / 多账号 Cookie 池）。
- **一个服务，所有 OpenAI 客户端通用。** OpenAI Python SDK、Cherry Studio、OpenWebUI、LobeChat、NextChat、ChatBox 或自写脚本，直接指向 `http://localhost:4982/openai` 即可接入。
- **全套 Gemini Web 多模态能力。** 不止对话和 base64 生图/改图，还完整解锁 **Veo 视频生成**、**Lyria 音乐生成**、**Deep Research 深度研究**、**联网搜索（附引用）**、**Canvas**、**多模态文件输入**、**服务端 Chats/Skills 管理**，并自带 **Web 可视化管理台（`/admin/ui`）**。
- **多账号池容灾 + Docker 一键常驻。** 支持轮询/优先级切号、配额（`1053`/`429`）与认证失效自动熔断冷却、无重启热更新 Cookie。

> **免责声明**:本项目与 Google 无关。底层依赖
> [`gemini-webapi`](https://github.com/HanaokaYuzu/Gemini-API),该库是
> 对 Gemini Web 前端的逆向工程实现。使用须遵守 Google 服务条款,
> 后果自负。

---

## 📑 目录

- [✨ 特性](#-特性)
- [🚀 快速开始](#-快速开始)
- [🔌 接入客户端](#-接入客户端)
- [🖼 图像生成](#-图像生成)
- [⚙️ 配置](#-配置)
- [🏗 架构](#-架构)
- [🐳 部署与运维](#-部署与运维)
- [🛣 路线图](#-路线图)
- [🧪 开发](#-开发)
- [❓ 故障排查](#-故障排查)
- [🤝 贡献](#-贡献)
- [⚖️ 协议](#-协议)
- [🙏 致谢](#-致谢)

---

## ✨ 特性

- **即插即用 OpenAI 接口** — 把 `base_url` 指向 `http://localhost:4982/openai` 就能用，兼容 OpenAI Python SDK、`openai` CLI、ChatBox、NextChat、LobeChat、Cherry Studio 等
- **Gemini 4 与流式对话补全** — 支持 SSE 流式（`stream=true`）与非流式 JSON、`reasoning_effort`（`low`/`medium`/`high`）思考链、多模态文件输入（图片/PDF/音视频）、服务端 `chat_id` 上下文续接与无痕会话
- **视频生成（Veo）** — 异步任务接口 `POST /openai/v1/videos`、`GET /openai/v1/videos/{id}`、`GET /openai/v1/videos/{id}/content`（文生视频、图生视频、`16:9`/`9:16`、MP4/GIF 及封面，支持慢任务服务端轮询恢复与 1053 配额切号）
- **音乐生成（Lyria）** — `POST /openai/v1/audio/music`、`GET /openai/v1/audio/music/{id}`、`GET /openai/v1/audio/music/{id}/content`（支持 `duration`/`vocals`/`genre`，输出 MP3/MP4）
- **Deep Research、联网搜索与 Canvas** — 提供异步接口 `POST /openai/v1/research`（含计划确认）与虚拟模型名（`gemini-deep-research`、`gemini-search`、`gemini-canvas`），自动附带引用来源与 Canvas 工件
- **图像全套能力** — `POST /openai/v1/images/generations`（全比例、`output_format="gif"`、参考图）与 `POST /openai/v1/images/edits`（图生图/改图），统一返回 base64
- **服务端会话与 Skills（Gems）** — `GET/DELETE /openai/v1/chats` 与 `/openai/v1/skills` 全套增删改查
- **内置 Web 管理控制台（`/admin/ui`）** — 零外部 CDN 依赖的单页控制台，支持多账号池管理、Cookie 热更新与交互式多模态 Playground
- **多账号 Cookie 池与熔断冷却** — 支持轮询/优先级策略，配额耗尽（`1053`/`429`）或认证失效自动冷却切号
- **Docker 一键常驻** — 内置 Node 22 + Python 3.12 + 共享 Chromium（开箱支持 `processSession` BotGuard sidecar），`docker compose up -d`

## 🚀 快速开始

需要准备 **Python 3.11+** 和 **Node.js 18+**（用于 Gemini Web `processSession` 传输所需的 `playwright-core` BotGuard sidecar），以及以下**任一**登录凭据：

- 从已登录 `gemini.google.com` 的浏览器请求中复制的**完整 `Cookie` Header**（`GOP_GEMINI_COOKIES_RAW`，推荐），**或**
- 在桌面浏览器（Firefox/Safari/Chrome）上已登录 Gemini Web，**或**
- Netscape 格式 `cookies.txt` 或单行 Cookie 文本文件。

挑一种装法：

### 方式 A：从源码安装

```bash
git clone https://github.com/Lutiancheng1/gemini-webapi-proxy
cd gemini-webapi-proxy
python3 -m venv .venv
.venv/bin/pip install -e ".[browser-cookie,dev]"
.venv/bin/playwright install chromium
npm install --omit=dev
./start.sh
```

### 方式 C:Docker(长驻)

```bash
git clone https://github.com/Lutiancheng1/gemini-webapi-proxy
cd gemini-webapi-proxy
bash scripts/docker-up.sh
```

`scripts/docker-up.sh` 会把浏览器 Cookie 同步到 `data/runtime.env`
(仅 macOS 需要;Linux 直接用环境变量),然后启动容器。

三种方式起好后,验证一下:

```bash
curl -sS http://localhost:4982/health
# {"status":"ok","service":"gemini-webapi-proxy"}
```

完整部署指南见 [docs/docker.md](docs/docker.md)。

## 🔌 接入客户端

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://localhost:4982/openai/v1",
    api_key="not-verified",   # 任意非空字符串;或设 GOP_API_KEY
)

resp = client.chat.completions.create(
    model="gemini-hydrogen",  # 也兼容旧别名 "gemini-3-flash"
    messages=[{"role": "user", "content": "Reply with exactly: pong"}],
    stream=False,             # 也支持 stream=True (SSE)
)
print(resp.choices[0].message.content)
```

服务会自动发现账号可用的 Gemini 4 模型（如 `gemini-auto`、`gemini-hydrogen`、
`gemini-neon`、`gemini-carbon`），同时保留旧别名平滑路由。查看当前暴露的模型：

```bash
curl -sS http://localhost:4982/openai/v1/models | python3 -m json.tool
```

接入 OpenAI 兼容桌面客户端的细节见 [docs/studio.md](docs/studio.md),
完整 API 见 [docs/api.md](docs/api.md)。

## 🖼 图像生成

```python
import base64, pathlib

img = client.images.generate(
    model="gemini-2.5-pro-image",       # 稳定别名 —— 见 /openai/v1/models
    prompt="a still life watercolor of lemons in a bowl, soft pastel colors",
    n=1,
    response_format="b64_json",
)
pathlib.Path("out.png").write_bytes(base64.b64decode(img.data[0].b64_json))
```

带参考图:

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

代理**始终**返回 `b64_json`(永不下发 Google CDN URL),因为大多数下游
客户端无法直连 `lh3.googleusercontent.com/...`。出图流水线与下载链
见 [docs/api.md](docs/api.md#reference-images) 和
[docs/downloaders.md](docs/downloaders.md)。

### 全套多模态端点速览

| 能力 | 接口 / 虚拟模型 | 说明 |
|------|-----------------|------|
| **Web 管理台 & Playground** | `GET /admin/ui`（`/` 自动跳转） | 多账号池管理、Cookie 热更新、一站式测试对话/生图/生视频/生音乐/Deep Research |
| **视频生成（Veo）** | `POST /openai/v1/videos` · `GET /openai/v1/videos/{id}` · `GET /openai/v1/videos/{id}/content` | 文生视频、图生视频、`aspect_ratio`（`16:9`/`9:16`）、`format`（`video`/`gif`） |
| **音乐生成（Lyria）** | `POST /openai/v1/audio/music` · `GET /openai/v1/audio/music/{id}` · `GET /openai/v1/audio/music/{id}/content` | 支持 `duration`、`vocals`、`genre`；输出 MP3/MP4 |
| **深度研究（Deep Research）** | `POST /openai/v1/research` · `POST /openai/v1/research/{id}/confirm` · `model="gemini-deep-research"` | 自动生成研究计划、确认执行、轮询导出带引用完整报告 |
| **改图与动图 GIF** | `POST /openai/v1/images/edits` · `POST /openai/v1/images/generations` | 支持 Multipart/JSON 图生图编辑、`aspect_ratio`、`output_format="gif"` |
| **联网搜索与 Canvas** | `model="gemini-search"` · `model="gemini-canvas"` | 在 `/chat/completions` 直接触发原生联网搜索（附来源引用）与 Canvas |
| **服务端会话与 Skills** | `GET/DELETE /openai/v1/chats` · `GET/POST/PATCH/DELETE /openai/v1/skills` | 读取/删除 Gemini 服务端会话，管理自定义 Gems/Skills |

## ⚙️ 配置

所有配置通过环境变量。建议用 `GOP_` 前缀;同时保留少量无前缀变量
(`PORT`、`USE_BROWSER_COOKIES` 等)作为向后兼容。

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `GOP_PORT` | `4982` | 监听端口 |
| `GOP_HOST` | `0.0.0.0` | 监听地址 |
| `GOP_API_KEY` | _(空)_ | 非空时校验 `Authorization: Bearer <key>` |
| `GOP_COOKIE_SOURCE` | `browser` | `browser` / `env` / `file` |
| `GOP_BROWSER` | `auto` | `auto` / `safari` / `chrome` / `edge` / `brave` / `chromium` |
| `GOP_COOKIE_FILE` | _(空)_ | Netscape `cookies.txt` 或单行 Cookie Header 文件路径 |
| `GOP_GEMINI_COOKIES_RAW` | _(空)_ | 完整 `Cookie` Header（推荐，自动提取 `1PSID`/`1PSIDTS`） |
| `GOP_AUTH_USER` | `0` | Google 多账号槽位（`/u/0/`、`/u/5/` 等） |
| `GOP_REFRESH_INTERVAL` | `1440` | 后台 Cookie 刷新间隔（分钟，默认 24 小时，`0` 关闭） |
| `GOP_HTTP_PROXY` | _(空)_ | 填 `auto` 自动识别本机系统代理及标准 Clash (`7890`) / Clash Verge (`7897`) 等端口，也可手动填写如 `http://127.0.0.1:7890`，留空或填 `none` 为直连 |
| `GOP_VERIFY_SSL` | `true` | 本机走 MITM 抓包/自定义证书代理时设为 `false` |
| `GOP_ENABLE_STREAM` | `true` | 是否开启 SSE 流式输出（`stream=true`） |
| `GOP_CHAT_TIMEOUT` | `180` | 单次对话超时（秒） |
| `GOP_IMAGE_TIMEOUT` | `300` | 单次生图/改图超时（秒） |
| `GOP_VIDEO_TIMEOUT` | `600` | Veo 视频生成与慢任务轮询恢复超时（秒） |
| `GOP_MUSIC_TIMEOUT` | `300` | Lyria 音乐生成与下载超时（秒） |
| `GOP_RESEARCH_TIMEOUT` | `600` | Deep Research 计划与深度研究超时（秒） |
| `GOP_INIT_TIMEOUT` | `120` | 客户端初始化超时（秒） |
| `GOP_JOB_TTL_SECONDS` | `86400` | 异步任务记录与本地媒体文件保留时间（秒） |
| `GOP_ACCOUNT_STRATEGY` | `round_robin` | 多账号池策略：`round_robin`（轮询）或 `priority`（优先级） |
| `GOP_ACCOUNT_COOLDOWN_SECONDS` | `300` | 触发配额（`1053`/`429`）或瞬时错误后的熔断冷却时间（秒） |
| `GOP_ACCOUNT_AUTH_COOLDOWN_SECONDS` | `1800` | 触发 `UNAUTHENTICATED`/Cookie 过期后的熔断冷却时间（秒） |
| `GOP_PROBE_ON_START` | `false` | 启动时探测模型 |
| `GOP_LOG_FORMAT` | `console` | `console`(开发)/ `json`(容器) |
| `GOP_LOG_LEVEL` | `INFO` | `DEBUG`/`INFO`/`WARNING`/`ERROR`/`CRITICAL` |
| `GOP_DATA_DIR` | `./data` | `accounts.json`、`model_registry.json` 与 `artifacts/` 所在目录 |

完整列表见 [docs/configuration.md](docs/configuration.md)。

## 🏗 架构

```
┌─────────────────────────── FastAPI (uvicorn) ───────────────────────────┐
│  /health  /ready  /admin/ui（内置 Web 管理台 & 多模态 Playground）      │
│  /openai/v1/models   /openai/v1/chat/completions（SSE / Search / Canvas）│
│  /openai/v1/images/{generations,edits}   /openai/v1/videos（Veo）       │
│  /openai/v1/audio/music（Lyria）         /openai/v1/research            │
│  /openai/v1/chats    /openai/v1/skills   /admin/{accounts,cookies,usage}│
│                                                                         │
│  ┌──────────────┐   ┌────────────────────────┐   ┌───────────────────┐  │
│  │ Cookie 来源   │ → │ 多账号 Cookie 池 &      │ → │ gemini-webapi     │  │
│  │ 浏览器/Env/文件│   │ 熔断冷却故障切换路由器   │   │ (processSession + │  │
│  └──────────────┘   └────────────────────────┘   │  BotGuard sidecar)│  │
│                                                  └───────────────────┘  │
│  ┌───────────────────── 异步 JobStore & 媒体容灾流水线 ───────────────┐ │
│  │ 慢任务服务端 read_chat 轮询恢复 + 多通道 CDN 下载链                 │ │
│  │ (curl_cffi / httpx / Playwright Chromium / library-save 兜底)      │ │
│  └────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────┘
```

- **可插拔 Cookie 来源**（`gemini_webapi_proxy.cookies`）—— 支持浏览器、环境变量、文件及热更新多账号池（`data/accounts.json`）。
- **多账号池与熔断切换**（`gemini_webapi_proxy.client.account_pool`）—— 轮询/优先级路由，遇到配额耗尽（`1053`/`429`）、拒答或认证失效自动冷却并无缝切号。
- **统一异步任务引擎**（`gemini_webapi_proxy.services.jobs`）—— 管理 Veo / Lyria / Deep Research 长耗时任务与本地产物，当 `processSession` 提前断开时自动切入服务端 `read_chat` 轮询恢复。
- **动态模型与虚拟工具注册表**（`gemini_webapi_proxy.client.registry`）—— 自动发现 Gemini 4 真实模型（`gemini-auto`、`gemini-hydrogen`、`gemini-neon`、`gemini-carbon`），保持旧别名平滑兼容，并暴露虚拟工具模型（`gemini-veo`、`gemini-lyria`、`gemini-deep-research`、`gemini-search`、`gemini-canvas`）。

完整数据流(cookie 引导 → registry sync → 请求 → RPC → 下载链 → b64
响应)见 [docs/architecture.md](docs/architecture.md)。

## 🐳 部署与运维

- **[macOS Docker](docs/docker.md)** —— 长驻容器,`restart: unless-stopped`,
  通过 `scripts/docker-up.sh` 同步 Safari Cookie
- **[Linux Docker](docs/docker.md#linux-host)** —— 在 `.env` 里设
  `GOP_GEMINI_1PSID` / `GOP_GEMINI_1PSIDTS`;不需要 browser cookie source
- **裸机 / venv** —— `./start.sh` 或 `python -m gemini_webapi_proxy`
- **Cookie 刷新** —— Safari 重新登录 → `python scripts/sync_runtime_env.py`
  → `docker compose restart`。详见
  [docs/troubleshooting.md](docs/troubleshooting.md#cookie-cache)

## 🛣 路线图

- [x] **流式对话补全（SSE）与思考链 `reasoning_content`** —— 已在 `v0.2.0` 实现
- [x] **Cookie 无重启热更新（`POST /admin/cookies`）与本地代理自动探测** —— 已在 `v0.2.0`–`v0.2.1` 实现
- [x] **多账号 Cookie 池与熔断冷却自动切号（`/admin/accounts`）** —— 已实现
- [x] **Veo 视频生成（`/openai/v1/videos`，文/图生视频、MP4/GIF、慢任务轮询恢复）** —— 已实现
- [x] **Lyria 音乐生成（`/openai/v1/audio/music`，MP3/MP4）** —— 已实现
- [x] **Deep Research（`/openai/v1/research` + `gemini-deep-research`）、联网搜索与 Canvas（`gemini-search`、`gemini-canvas`）** —— 已实现
- [x] **图生图改图（`/openai/v1/images/edits`）、多模态文件输入、服务端 Chats & Skills 完整 CRUD** —— 已实现
- [x] **内置零外部 CDN 依赖的 Web 管理控制台与多模态 Playground（`/admin/ui`）** —— 已实现
- [ ] **持久化任务存储（SQLite/Redis）** —— 支持容器重启后保留进行中的长耗时任务状态
- [ ] **按模型限流** —— token-bucket per model id
- [ ] **Prometheus `/metrics` 端点** —— 暴露耗时、错误率与各账号剩余配额指标

## 🧪 开发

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
bash scripts/e2e-image.sh   # 需要真实 Gemini 账号
```

完整流程见 [CONTRIBUTING.md](CONTRIBUTING.md),设计见
[docs/architecture.md](docs/architecture.md),可运行示例见
[examples/](examples/)。

## ❓ 故障排查

速查表:

| 现象 | 可能原因 | 处理 |
|------|----------|------|
| `Failed to connect to localhost:4982` | 服务没起 | `bash scripts/docker-up.sh` 或 `./start.sh` |
| 401 / `AuthError` | Cookie 过期 | Safari 重登 gemini.google.com → `scripts/sync_runtime_env.py` → `docker compose restart` |
| 403 `"I cannot fulfill..."` | 上游安全策略 | 换 prompt,或换模型 |
| 502 `Multiple cookies exist` | `.com` vs `.com.hk` 重复 | 已内置过滤;若仍出现 `docker compose restart` |
| 502(b64 下载) | Playwright 缺失 | 本机 `playwright install chromium`;容器内 `docker compose build --no-cache` |
| 上游报 `Unknown model name: gemini-2.5-pro-image`(请求的是 `gemini-3-pro`) | 0.1.0 已修 | `docker compose pull && docker compose up -d` |

完整故障表见 [docs/troubleshooting.md](docs/troubleshooting.md)。

## 🤝 贡献

PR 欢迎!开发流程、conventional commit 格式、发版流程见
[CONTRIBUTING.md](CONTRIBUTING.md)。Bug 报告发
[GitHub Issues](https://github.com/Lutiancheng1/gemini-webapi-proxy/issues);
安全问题请按 [SECURITY.md](SECURITY.md) 里的地址发邮件,不要在公开 issue
里贴。

## ⚖️ 协议

本项目采用 **GPL-3.0-or-later** 协议,详见 [LICENSE](LICENSE)。

依赖 [`gemini-webapi`](https://github.com/HanaokaYuzu/Gemini-API) 同为
GPL-3.0。安装运行时依赖即表示同意其协议。

本项目**与 Google 无关**,不提供任何担保。使用须遵守 Google 服务条款。

## 🙏 致谢

- [HanaokaYuzu/Gemini-API](https://github.com/HanaokaYuzu/Gemini-API) ——
  上游逆向客户端，没有它就没有这个项目
- [luuquangvu/Gemini-API](https://github.com/luuquangvu/Gemini-API)（上游
  [PR #387](https://github.com/HanaokaYuzu/Gemini-API/pull/387)）——
  感谢其对 `processSession`、BotGuard、Gemini 4 与多模态工具协议的逆向与实现贡献
- OpenAI Python SDK 团队 —— 干净、广为实现的 API 协议，让这类网关
  容易构建
- 所有 [contributors](https://github.com/Lutiancheng1/gemini-webapi-proxy/graphs/contributors)
  和早期测试者
