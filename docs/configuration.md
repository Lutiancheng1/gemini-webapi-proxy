# Configuration

All runtime configuration is read from environment variables. The
recommended form is **`GOP_`-prefixed**; unprefixed names (`PORT`,
`USE_BROWSER_COOKIES`, `BROWSER_COOKIE`, `GEMINI_COOKIES`,
`GEMINI_AUTH_USER`, `GEMINI_REFRESH_INTERVAL`, `GEMINI_BOTGUARD_*`,
`PROBE_ON_START`) are accepted as legacy aliases.

Variables are evaluated once on first call to `get_settings()` and
cached for the process lifetime. Set them before launching the server.

## Server

| Variable | Default | Description |
|----------|---------|-------------|
| `GOP_HOST` | `0.0.0.0` | Bind address. Use `127.0.0.1` to refuse external connections. |
| `GOP_PORT` | `4982` | Bind port. |
| `GOP_LOG_LEVEL` | `INFO` | `DEBUG` / `INFO` / `WARNING` / `ERROR` / `CRITICAL`. |
| `GOP_LOG_FORMAT` | `console` | `console` (human-readable) or `json` (one line per record, for container log scrapers). |
| `GOP_API_KEY` | _(empty)_ | When non-empty, every request must include `Authorization: Bearer <key>`. When empty, auth is bypassed. |
| `GOP_CORS_ORIGINS` | `*` | Comma-separated list, or `*` for any. Applied via FastAPI `CORSMiddleware`. |

## Cookie source & session

| Variable | Default | Description |
|----------|---------|-------------|
| `GOP_COOKIE_SOURCE` | `browser` | One of `browser` / `env` / `file`. |
| `GOP_BROWSER` | `auto` | Browser to read from in `browser` mode (`firefox`, `safari`, `chrome`, `edge`, `brave`, `chromium`). Firefox is preferred for renewable sessions. |
| `GOP_COOKIE_FILE` | _(empty)_ | Path to a Netscape-format `cookies.txt` or a plain single-line `Cookie` header file. |
| `GOP_GEMINI_COOKIES_RAW` | _(empty)_ | **Recommended.** Full browser `Cookie` request header from a signed-in `gemini.google.com` session. `__Secure-1PSID` and `__Secure-1PSIDTS` are extracted automatically. |
| `GOP_GEMINI_1PSID` | _(empty)_ | Legacy override for `__Secure-1PSID`. |
| `GOP_GEMINI_1PSIDTS` | _(empty)_ | Legacy override for `__Secure-1PSIDTS`. |
| `GOP_AUTH_USER` | `0` | Google multi-account slot index (`/u/0/`, `/u/2/`, `/u/5/`, ...). |
| `GOP_REFRESH_INTERVAL` | `1440` | Background cookie rotation interval in minutes (`1440` = 24 hours). Set `0` to disable background rotation. |

See [cookie-sources.md](cookie-sources.md) for exporting cookies from a browser.

## Network & TLS

| Variable | Default | Description |
|----------|---------|-------------|
| `GOP_HTTP_PROXY` | _(empty)_ | Local HTTP proxy: `auto` (auto-detects OS system proxy and standard ports such as Clash `7890`, Clash Verge `7897`, `7891`, `10809`, `10808`, `6152`), explicit URL (e.g. `http://127.0.0.1:7890`), or `none` / empty for direct connection. |
| `GOP_VERIFY_SSL` | `true` | Set `false` when routing through a local MITM/debugging proxy with a custom CA certificate. |
| `GOP_CDN_DIRECT` | `true` | When `true`, Google CDN downloads try direct first and automatically fall back to `GOP_HTTP_PROXY` if direct access fails. Set `false` to always route CDN downloads through `GOP_HTTP_PROXY`. |

## BotGuard sidecar (Gemini 4 `processSession`)

| Variable | Default | Description |
|----------|---------|-------------|
| `GOP_BOTGUARD_NODE_PATH` | _(auto)_ | Directory containing `playwright-core` (auto-detected from `./node_modules` or `/app/node_modules`). |
| `GOP_BOTGUARD_CHROME` | _(auto)_ | Explicit Chrome/Chromium executable path for the Node.js BotGuard sidecar. |
| `GOP_BOTGUARD_HEADLESS` | `auto` | Headless mode for BotGuard sidecar (`auto` / `true` / `false`). |

## Timeouts

| Variable | Default | Description |
|----------|---------|-------------|
| `GOP_CHAT_TIMEOUT` | `180` | Seconds for a single chat completion (non-stream or total stream deadline). |
| `GOP_IMAGE_TIMEOUT` | `300` | Seconds for a single image generation/edit + download. |
| `GOP_VIDEO_TIMEOUT` | `600` | Seconds for Veo video generation + server-side slow-turn polling recovery. |
| `GOP_MUSIC_TIMEOUT` | `300` | Seconds for Lyria music generation + audio/video download. |
| `GOP_RESEARCH_TIMEOUT` | `600` | Seconds for Deep Research planning and report completion. |
| `GOP_INIT_TIMEOUT` | `120` | Seconds for the first-time Gemini client init (including BotGuard warmup). |

## Behaviour

| Variable | Default | Description |
|----------|---------|-------------|
| `GOP_ENABLE_STREAM` | `true` | Enable OpenAI SSE streaming (`stream=true`) on `/openai/v1/chat/completions`. |
| `GOP_DEFAULT_TEMPORARY` | `false` | Use Gemini temporary chat mode by default (can also be set per request via `extra_body.temporary`). |
| `GOP_PROBE_ON_START` | `false` | Probe every model at startup. Slow; turn on only when debugging. |
| `GOP_PROBE_MODELS` | `true` | Allow probing via `POST /admin/probe-models`. |
| `GOP_WEBAPI_MAX_RETRY` | `1` | Maximum automatic retries for `gemini-webapi`'s RPC layer. |

## Data, Jobs & Multi-Account Cookie Pool

| Variable | Default | Description |
|----------|---------|-------------|
| `GOP_DATA_DIR` | `./data` | Directory for `accounts.json`, `model_registry.json`, `runtime.env`, and `artifacts/`. |
| `GOP_REGISTRY_FILE` | `model_registry.json` | File name within `GOP_DATA_DIR`. |
| `GOP_ACCOUNTS_FILE` | `accounts.json` | Multi-account cookie pool file within `GOP_DATA_DIR` (stored with mode `0600`). |
| `GOP_JOB_TTL_SECONDS` | `86400` | Retention duration in seconds for async Veo / Lyria / Deep Research jobs and downloaded artifacts. |
| `GOP_ACCOUNT_STRATEGY` | `round_robin` | Account selection strategy when >=2 accounts exist (`round_robin` or `priority`). |
| `GOP_ACCOUNT_COOLDOWN_SECONDS` | `300` | Circuit-breaker cooldown in seconds after quota (`1053` / `429`), refusal, or transient errors. |
| `GOP_ACCOUNT_AUTH_COOLDOWN_SECONDS` | `1800` | Circuit-breaker cooldown in seconds after `UNAUTHENTICATED` / expired cookies. |

## Downloader chain

| Variable | Default | Description |
|----------|---------|-------------|
| `GOP_DOWNLOADER_CHAIN` | `library-save,httpx-rpc,httpx-preview,playwright-rpc,playwright-preview` | Ordered list of strategies for turning a `GeneratedImage` into raw bytes. Executed in the exact order listed. |
| `GOP_DOWNLOADER_TIMEOUT` | `120` | Per-strategy timeout in seconds. |

See [downloaders.md](downloaders.md) for details on each strategy.

## Legacy aliases

| Legacy | `GOP_` form | Translation |
|--------|-------------|-------------|
| `PORT` | `GOP_PORT` | passthrough |
| `HOST` | `GOP_HOST` | passthrough |
| `HTTP_PROXY` / `HTTPS_PROXY` | `GOP_HTTP_PROXY` | passthrough |
| `USE_BROWSER_COOKIES` | `GOP_COOKIE_SOURCE` | `true` -> `browser`, `false` -> `env` |
| `BROWSER_COOKIE` | `GOP_BROWSER` | passthrough |
| `GEMINI_1PSID` | `GOP_GEMINI_1PSID` | passthrough |
| `GEMINI_1PSIDTS` | `GOP_GEMINI_1PSIDTS` | passthrough |
| `GEMINI_COOKIES` | `GOP_GEMINI_COOKIES_RAW` | passthrough |
| `GEMINI_AUTH_USER` | `GOP_AUTH_USER` | passthrough |
| `GEMINI_REFRESH_INTERVAL` | `GOP_REFRESH_INTERVAL` | passthrough |
| `GEMINI_BOTGUARD_NODE_PATH` | `GOP_BOTGUARD_NODE_PATH` | passthrough |
| `GEMINI_BOTGUARD_CHROME` | `GOP_BOTGUARD_CHROME` | passthrough |
| `GEMINI_BOTGUARD_HEADLESS` | `GOP_BOTGUARD_HEADLESS` | passthrough |
| `PROBE_ON_START` | `GOP_PROBE_ON_START` | passthrough |
| `PROBE_MODELS` | `GOP_PROBE_MODELS` | passthrough |
