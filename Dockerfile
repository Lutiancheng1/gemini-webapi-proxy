# Multi-stage image: Node 22 runtime (for BotGuard sidecar) + Python 3.12 + Chromium.

ARG GOP_BUILD_HTTP_PROXY=""

FROM node:22-bookworm-slim AS node-runtime

FROM python:3.12-bookworm

ARG GOP_BUILD_HTTP_PROXY

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=4982 \
    GOP_COOKIE_SOURCE=env \
    GOP_PROBE_ON_START=false \
    GOP_LOG_FORMAT=json \
    GOP_LOG_LEVEL=INFO \
    GOP_ENABLE_STREAM=true \
    GOP_REFRESH_INTERVAL=1440 \
    GEMINI_BOTGUARD_NODE_PATH=/app/node_modules \
    GEMINI_BOTGUARD_CHROME=/usr/local/bin/chromium \
    GEMINI_BOTGUARD_HEADLESS=auto \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    HTTP_PROXY=${GOP_BUILD_HTTP_PROXY} \
    HTTPS_PROXY=${GOP_BUILD_HTTP_PROXY} \
    http_proxy=${GOP_BUILD_HTTP_PROXY} \
    https_proxy=${GOP_BUILD_HTTP_PROXY} \
    ALL_PROXY=${GOP_BUILD_HTTP_PROXY} \
    all_proxy=${GOP_BUILD_HTTP_PROXY}

# Copy Node.js + npm from the official Node 22 bookworm stage (for gemini-webapi's
# BotGuard sidecar required by Gemini Web's processSession transport).
COPY --from=node-runtime /usr/local/bin/node /usr/local/bin/node
COPY --from=node-runtime /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -sf /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm && \
    ln -sf /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

# System deps for Chromium, git (for pinned git pip deps), and optional xvfb.
RUN for i in 1 2 3; do \
      apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates \
        git \
        tini \
        xvfb \
        libnss3 \
        libnspr4 \
        libatk1.0-0 \
        libatk-bridge2.0-0 \
        libcups2 \
        libdrm2 \
        libxkbcommon0 \
        libxcomposite1 \
        libxdamage1 \
        libxfixes3 \
        libxrandr2 \
        libgbm1 \
        libpango-1.0-0 \
        libcairo2 \
        libasound2 && \
      rm -rf /var/lib/apt/lists/* && break; \
      echo "apt-get failed (attempt $i), retrying in $((i*5))s..."; sleep $((i*5)); \
    done

WORKDIR /app

# Install Node BotGuard sidecar dependency (playwright-core).
COPY package.json package-lock.json* ./
RUN npm install --omit=dev --no-audit --no-fund

# Install Python runtime dependencies from pyproject.toml.
COPY pyproject.toml README.md README.zh.md LICENSE NOTICE CHANGELOG.md ./
RUN python -m pip install --no-cache-dir --upgrade pip hatchling && \
    python -m pip install --no-cache-dir \
        "fastapi>=0.115" \
        "uvicorn[standard]>=0.32" \
        "pydantic>=2.10" \
        "pydantic-settings>=2.1" \
        "httpx>=0.27" \
        "curl-cffi>=0.17.1" \
        "playwright>=1.49" \
        "gemini-webapi @ git+https://github.com/luuquangvu/Gemini-API.git@a45e0357bce64dd83822b0ca78d15fb818a33557" \
        "python-dotenv>=1.0"

# Install Playwright Chromium once and symlink it to /usr/local/bin/chromium so
# both the BotGuard sidecar and the fallback image downloader share one browser.
RUN playwright install chromium && \
    CHROME_BIN="$(find /ms-playwright -type f \( -name chrome -o -name headless_shell \) | grep -E '/chrome$' | head -n 1)" && \
    if [ -n "${CHROME_BIN}" ]; then ln -sf "${CHROME_BIN}" /usr/local/bin/chromium; fi

# Install project source LAST so edits to src/ always invalidate only this layer.
COPY src ./src
RUN python -m pip install --no-cache-dir --no-deps -e . && \
    rm -rf /build /tmp/*.whl

RUN mkdir -p /app/data
VOLUME ["/app/data"]

EXPOSE 4982

HEALTHCHECK --interval=30s --timeout=8s --start-period=120s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:4982/health', timeout=5)"

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-m", "gemini_webapi_proxy", "--host", "0.0.0.0", "--port", "4982"]
