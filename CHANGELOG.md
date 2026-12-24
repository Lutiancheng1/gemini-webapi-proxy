# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## [0.3.0] - 2026-12-24

### Added
- **Multi-account cookie pool with circuit-breaker failover**: Added `AccountPool` (`GOP_ACCOUNTS_FILE`, `GOP_POOL_STRATEGY`, `GOP_ACCOUNT_COOLDOWN_*`) and `/admin/accounts` CRUD/probe/reset endpoints with automatic cooldown and failover across Google account slots.
- **Veo video generation (`/openai/v1/videos`)**: Added async text-to-video and image-to-video generation (`POST /openai/v1/videos`, status polling, binary content download), MP4/GIF output, slow-turn server-side recovery, and quota (`1053`) failover across accounts.
- **Lyria music generation (`/openai/v1/audio/music`, `/openai/v1/music/generations`)**: Added async music generation with MP3/MP4 download support.
- **Deep Research & virtual tool models**: Added Deep Research lifecycle endpoints (`POST /openai/v1/research`, `POST /openai/v1/research/{id}/confirm`, status polling) and virtual models (`gemini-deep-research`, `gemini-search`, `gemini-canvas`, `gemini-veo`, `gemini-lyria`).
- **Image edits, multimodal chat inputs, and Chats/Skills CRUD**: Extended `POST /openai/v1/images/generations` (`aspect_ratio`, GIF), added `POST /openai/v1/images/edits` (multipart & JSON), added multimodal file inputs and server-side `chat_id` continuation in chat completions, and exposed `/openai/v1/chats` and `/openai/v1/skills` management endpoints.
- **Built-in zero-CDN Admin Console & Multimodal Playground (`/admin/ui`)**: Added a self-contained web UI for account pool management, cookie updates, and interactive testing across chat, image, video, music, and research endpoints.
- **Automatic local proxy discovery (`GOP_HTTP_PROXY=auto`)**: Added `gemini_webapi_proxy.utils.proxy.detect_local_proxy()`, which checks the active OS system proxy first and then probes standard local proxy ports (`7890` Clash / Clash for Windows / ClashX, `7897` Clash Verge Rev, `7891`, `10809`, `10808`, `6152`), falling back cleanly to direct connection (`None`) when none are active. Manual URLs (e.g. `http://127.0.0.1:7890`) and explicit `none` / `direct` remain supported.
- **Fast `curl_cffi` preview image downloader**: Upgraded `HttpxPreviewDownloader` (now first in the default `GOP_DOWNLOADER_CHAIN`) to fetch `lh3.googleusercontent.com/gg-dl` images with Chrome TLS fingerprinting and domain-scoped `.google.com` sanitized cookies, automatically falling back from direct CDN to `GOP_HTTP_PROXY` when direct CDN access is unreachable.

### Changed
- **Documentation & Acknowledgements**: Updated `README.md`, `README.zh.md`, `docs/api.md`, `docs/architecture.md`, `docs/configuration.md`, and `pyproject.toml` metadata for the full multimodal suite, and credited upstream [`HanaokaYuzu/Gemini-API`](https://github.com/HanaokaYuzu/Gemini-API) and PR #387 contributor [`luuquangvu/Gemini-API`](https://github.com/luuquangvu/Gemini-API).
- **Standardized proxy defaults**: Replaced hardcoded `7897` defaults in `.env.example`, `docker-compose.yml`, `scripts/sync_runtime_env.py`, and docs with `auto` discovery and standard `7890` examples.

### Fixed
- **Multi-account `auth_user` endpoint mismatch**: Added `apply_authuser_endpoints(authuser)` in `WebAPIClient` so non-zero Google account slots (`/u/1/`, `/u/5/`, etc.) route `Endpoint.INIT`, `BATCH_EXEC`, `USAGE_PAGE`, `GRAPHQL_USAGE`, and BotGuard through `/u/<authuser>/` instead of upstream `gemini_webapi`'s hardcoded `/app` (slot 0), preventing `W3Yyqf` signature mismatch and silent guest-model (`cf41b0e0dd7d53e5`) downgrades on `processSession`.
- **Upstream error mapping**: Improved `UNAUTHENTICATED` and invalid-model error mapping in route error handlers.

## [0.2.1] - 2026-12-18

### Fixed
- **CI (ruff 0.17+)**: Scoped `ruff check` and `ruff format --check` to `src`, `tests`, and `scripts` (and added `extend-exclude = ["*.md"]` in `pyproject.toml`) so Markdown docs no longer break formatting checks.
- **Multi-arch Docker manifest merge**: Replaced the broken registry `curl` script in `.github/workflows/docker.yml` with standard `docker buildx imagetools inspect` + `docker buildx imagetools create` (`provenance: false`, `sbom: false`) so `linux/amd64` + `linux/arm64` manifests merge cleanly for versioned tags (`:0.2.1`, `:0.2`, `:latest`).
- **GitHub Release artifacts**: Updated `.github/workflows/release.yml` to build `.whl` and `.tar.gz` artifacts and attach them directly to GitHub Releases without failing on the retired PyPI upload job.

## [0.2.0] - 2026-12-18

### Added
- **Gemini 4 & `processSession` transport**: Upgraded upstream `gemini-webapi` dependency to `HanaokaYuzu/Gemini-API` PR #387 (pinned commit `a45e0357`), bringing full Gemini 4 model support (`gemini-auto`, `gemini-hydrogen`, `gemini-neon`, `gemini-carbon`), WebChannel `processSession` transport with Node.js BotGuard sidecar, and full `Cookie` header domain isolation.
- **OpenAI SSE Streaming (`stream=true`)**: Implemented real Server-Sent Events streaming on `POST /openai/v1/chat/completions`, emitting incremental `delta.content`, `delta.reasoning_content` (when the model emits thoughts), and terminal `data: [DONE]`. Controlled via `GOP_ENABLE_STREAM` (default `true`).
- **Reasoning & temporary chat options**: Added `reasoning_effort` (`low` / `medium` / `high` -> upstream `thinking_level`) and `extra_body.temporary` (plus global default `GOP_DEFAULT_TEMPORARY`) on chat completions; non-stream responses include `message.reasoning_content` when available.
- **Native image tool & aspect ratio mapping**: `POST /openai/v1/images/generations` now invokes Gemini's native `tool="image"` with `image_options={"aspect_ratio": ...}`, mapping OpenAI `size` values (`1024x1024`, `1792x1024`, `1024x1792`, `1024x768`, `768x1024`, etc.) and explicit `aspect_ratio` into `1:1` / `16:9` / `9:16` / `4:3` / `3:4`.
- **Hot cookie reload & account introspection**: Added `POST /admin/cookies` (validates new cookies before swapping the live client, optional `persist=true` to `data/runtime.env` with `0600`) and `GET /admin/usage` (account status, abuse status, usage/quota info, active models).
- **Multi-account slot & TLS/BotGuard config**: Added `GOP_AUTH_USER` (`GEMINI_AUTH_USER`), `GOP_REFRESH_INTERVAL` (default `1440` minutes / 24h), `GOP_VERIFY_SSL` (for local MITM proxies), and `GOP_BOTGUARD_NODE_PATH` / `GOP_BOTGUARD_CHROME` / `GOP_BOTGUARD_HEADLESS` (auto-detecting `./node_modules/playwright-core`).
- **CORS middleware**: Wired FastAPI `CORSMiddleware` to `GOP_CORS_ORIGINS`.
- **Plain Cookie header file support**: `GOP_COOKIE_SOURCE=file` now accepts either Netscape `cookies.txt` or a single-line DevTools `Cookie:` header file.
- **Upstream rate-limit / invalid-model error mapping**: Mapped `UsageLimitExceededError` and `TemporarilyBlockedError` to HTTP `429` (`rate_limit_error`), `ModelInvalidError` to HTTP `400` (`invalid_request_error`), and upstream `TimeoutError` to HTTP `504`.

### Changed
- **Unified client pool through `WebAPIClient`**: `client/pool.py` now instantiates `WebAPIClient` instead of raw `GeminiClient`, ensuring retry capping (`GOP_WEBAPI_MAX_RETRY`) and refusal interception apply consistently across all routes.
- **Full Cookie header first**: `EnvCookieSource` now auto-extracts `__Secure-1PSID` and `__Secure-1PSIDTS` directly from `GOP_GEMINI_COOKIES_RAW` (`GEMINI_COOKIES`) without requiring separate `GOP_GEMINI_1PSID` env vars.
- **ModelRegistry Gemini 4 migration**: Absorbs upstream `AvailableModel.aliases`, dynamically exposes live Gemini 4 backends, prunes stale previous-generation cached entries on sync, and transparently routes legacy client IDs (`gemini-3-flash` -> `gemini-hydrogen`, `gemini-3-pro` -> `gemini-neon`, `gemini-2.5-*-image` -> live Gemini 4 runtime).
- **Downloader chain ordering**: Respected exact `GOP_DOWNLOADER_CHAIN` order and prioritized `library-save` first (using upstream domain-isolated cookies).
- **Dockerfile & Compose**: Multi-stage Node 22 + Python 3.12 Bookworm image with `playwright-core`, shared Chromium binary symlinked to `/usr/local/bin/chromium`, `xvfb` support, and `shm_size: "1gb"` in `docker-compose.yml`.

### Fixed
- **Non-destructive media cookie sanitization**: `sanitize_gemini_client_cookies()` no longer mutates the live client's RPC cookie jar (which needs `OSID` / `COMPASS` under Google's Nov 2026 RPC hardening); it now filters a read-only copy for media downloads and explicitly strips `OSID` / `__Secure-OSID` from CDN requests to avoid HTTP 403.
- **`PlaywrightDownloader` settings attribute bug**: Fixed broken references to `settings.use_browser_cookies` / `settings.browser_name` (corrected to `settings.cookie_source == "browser"` and `settings.browser`) and forwarded `http_proxy` / `verify_ssl`.
- **`PROJECT_ROOT` resolution**: Fixed `config.PROJECT_ROOT` pointing at `src/` instead of the repository root.

### Verified end-to-end (2026-12-18)

Real traffic verified against the local server with a signed-in multi-account (`/u/5/`) Gemini Web session:
- `GET /health` -> 200 OK
- `GET /ready` -> 200 OK (`client: ready`)
- `GET /openai/v1/models` -> 200 OK (`gemini-auto`, `gemini-hydrogen`, `gemini-neon`, `gemini-2.5-flash-image`, `gemini-2.5-pro-image`)
- `GET /admin/usage` -> 200 OK (`account_status: AVAILABLE`, `abuse_status.is_clean: true`)
- `POST /openai/v1/chat/completions` (`model: gemini-3-flash`, `stream: false`) -> 200 OK (routed to `gemini-hydrogen`)
- `POST /openai/v1/chat/completions` (`model: gemini-hydrogen`, `stream: true`) -> 200 OK (`text/event-stream`, incremental SSE deltas + `data: [DONE]`)
- `POST /openai/v1/images/generations` -> upstream regional refusal cleanly mapped to HTTP 403 `permission_error`
- Automated checks: `ruff check`, `ruff format --check`, `mypy src`, `pytest` (109 passed, 61% coverage)

## [0.1.0] - 2026-06-23

### Added
- Pluggable cookie sources: `browser`, `env`, `file` (Netscape cookies.txt)
- Pluggable image downloader chain (5 strategies, configurable order)
- `BaseGeminiClient` interface with `WebAPIClient` reference adapter
- Optional `GOP_API_KEY` Bearer auth (off by default for local use)
- `/ready` health endpoint that probes the Gemini client
- Structured JSON logging (`GOP_LOG_FORMAT=json`)
- Image-generation refusals from upstream are now mapped to **HTTP 403**
  with the original Gemini message preserved, instead of a generic 500
- Plain-text upstream refusals ("I cannot fulfill this request.", "I'm
  unable to help with that request.", …) raised by chat-completion
  responses are detected and mapped to **HTTP 403** with an
  `UpstreamRefusalError`, so OpenAI clients no longer mistake them
  for successful answers
- `GOP_WEBAPI_MAX_RETRY` knob (default `1`) to cap the auto-retry
  behaviour of the underlying `gemini-webapi` RPC layer; surfaces real
  errors quickly instead of burning 5× the timeout
- English + Chinese README, full configuration & downloaders docs
- Project structure: `src/` layout, `pyproject.toml` (hatchling), `[project.scripts]`
- Test suite: 69 tests
- CI workflow: ruff + mypy + pytest matrix (Python 3.10/3.11/3.12, Ubuntu + macOS)
- Multi-platform Docker image published to `ghcr.io/Lutiancheng1/gemini-webapi-proxy`

### Changed
- All settings now use `GOP_` env prefix; old unprefixed names still work
  as legacy aliases
- HTTP errors now go through a single `map_api_error` mapper
- FastAPI app reorganised: routes split into `gemini_webapi_proxy.routes.*`
- `sync_runtime_env.py` now writes the **full** Safari cookie jar
  (35 cookies) to `GOP_GEMINI_COOKIES_RAW`, not just `__Secure-1PSID` /
  `__Secure-1PSIDTS`. Without the extras, the env-mode container
  was rejected by Gemini ("image creation isn't available").
- Dockerfile switched to `python:3.12-bookworm` (was `slim`); the slim
  image's OpenSSL 3.x is incompatible with the prebuilt `curl_cffi`
  aarch64 wheel, which throws `OPENSSL_internal: invalid library`.
- `docker compose` now uses `network_mode: host` (no more
  `host.docker.internal` magic, no port mapping needed)
- `scripts/docker-up.sh` now sets `GOP_BUILD_HTTP_PROXY` for the
  `docker build` step automatically

### Fixed
- `ModelRegistry.resolve_id()` no longer back-matches stable image
  aliases (e.g. `gemini-2.5-pro-image.aliases = ['gemini-3-pro']`).
  Without this guard, asking for `gemini-3-pro` could route to
  `gemini-2.5-pro-image` whenever the underlying model was missing
  from `_runtime` (e.g. transient `UNAUTHENTICATED` from Gemini),
  surfacing the misleading upstream error
  `Unknown model name: gemini-2.5-pro-image` against a request for
  the chat-only `gemini-3-pro` model.
- Dockerfile: stop building a pre-baked wheel in the builder stage and
  instead `pip install -e .` the live source tree in the runtime stage.
  The wheel path was copying `src` into a separate layer that could
  be served from cache even when the host source had changed, leading
  to stale code inside the image.
- Dockerfile: wrap the `apt-get` Chromium-deps layer in a 3-attempt
  retry loop. GitHub Actions runners occasionally hit
  `503 upstream connect error` from `deb.debian.org` mid-build,
  failing the job on a transient network blip that a single retry
  survives. Verified on the Docker workflow (CI run 28033739597).

### Removed
- Hard-coded path to `gemini-web-to-api/.env`
- Hard-coded Safari-first browser order on non-macOS platforms
- `ports:` and `extra_hosts:` from `docker-compose.yml` (replaced by
  `network_mode: host`)

### Security
- Cookie-file writes (`data/runtime.env`) are now `chmod 600`
- API key auth is opt-in; when unset, behaviour matches the previous
  local-only mode

### Verified end-to-end (2026-06-22)

Real traffic was driven through both the local venv and the Docker
container, using Safari cookies for the signed-in Gemini session:

| Path                                    | chat  | image      | notes |
|-----------------------------------------|-------|------------|-------|
| `venv` + `GOP_COOKIE_SOURCE=browser`    |  ✅   | ✅ 5.3 MB  | reference path |
| `docker compose` (bookworm) + `env`     |  ✅   | ✅ 4.8 MB  | what end users see |
| `docker compose` (slim, pre-fix)        |  ✅   | ❌ 500     | `curl_cffi` TLS error |

Sample prompts: "a simple red apple on white background" (venv), "a
tiny orange hexagon on white background" (Docker). Both returned real
PNG bytes (magic verified) within ~40s.

### Verified end-to-end (2026-06-23)

The curated 2-chat + 2-image model list (above) was re-verified through
both the Docker container and a local venv after the registry +
Dockerfile fixes:

| Path             | `gemini-3-flash` chat | `gemini-3-pro` chat | `gemini-2.5-flash-image` | `gemini-2.5-pro-image` |
|------------------|-----------------------|---------------------|--------------------------|-------------------------|
| Docker container | ✅                    | ✅                  | ✅ 5.5 MB apple          | ✅ 7.0 MB lemons         |
| venv (`-m`)      | ✅                    | ✅                  | ✅ 7.5 MB orange         | ✅ 8.2 MB succulent      |

All four images were real PNG bytes (magic verified, sample output
saved to `/tmp/gop-test/`). The image-prompts that previously
returned `Unknown model name: gemini-2.5-pro-image` now resolve
correctly to the underlying `gemini-3-pro` runtime entry.

### Project polish (0.1.0)

- README + README.zh: TOC, hero screenshot, "Why this project?" section,
  troubleshooting quick-reference inline.
- New `docs/architecture.md` with data-flow diagrams and registry
  internals.
- `examples/` rewritten with 4 runnable demos (chat, image, image-with-
  reference, Outsider Studio setup).
- GitHub metadata: 8 repository topics, expanded description, homepage
  URL pointing at `docs/`.
- Engineering: `CODEOWNERS`, `.editorconfig`, `.gitattributes`,
  `.pre-commit-config.yaml`, `.github/ISSUE_TEMPLATE/config.yml`,
  Dependabot for github-actions and pip.
- CONTRIBUTING.md now correctly references Python 3.11+ and
  pre-commit hook setup.
- `docs/zh/` empty directory removed.

## [Unreleased]

### Added
- (work in progress; this section is for unreleased changes)

## [0.0.1] - 2025-06-18

Internal preview, pre-release, not published to PyPI.
