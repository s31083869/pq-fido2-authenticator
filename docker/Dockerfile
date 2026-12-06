# syntax=docker/dockerfile:1
#
# 專案的開發映像檔（Day 12，Docker 混合做法）。
#
# 做什麼：把「RP Server、前端、Drizzle Studio、Extension 建置、全部必跑檢查」需要的工具裝在同一個
#         Linux 映像檔裡：Python 3.10 + uv + 原生 liboqs + Bun + Node.js。
# 為什麼：最難在每台電腦上重現的是「編譯原生 liboqs」（liboqs-python 透過 ctypes 呼叫它）；
#         在映像檔建置時編好，學弟妹的主機就不必安裝編譯器、CMake、Python、Bun。
# 不放進來的：Chrome Extension 本身（跑在主機的 Chrome，簽章用 WASM）與 Python Authenticator
#         （需要主機的 Windows Hello），見 codex/worklog/day-12.md「架構背景 2」。
#
# 程式碼不複製進映像檔：docker-compose.yml 把整個 repo 掛到 /app，改了程式不必重建映像檔；
# 映像檔只放「依鎖檔安裝好的相依套件」。

# ---------------------------------------------------------------------------
# 第一階段：編譯原生 liboqs
# ---------------------------------------------------------------------------
FROM python:3.10-slim-bookworm AS liboqs

# 必須和 pyproject.toml 的 liboqs-python 主次版本相同（liboqs-python 在版本不符時會警告），
# 也和 CI（.github/workflows/ci.yml 的 LIBOQS_VERSION）相同
ARG LIBOQS_VERSION=0.16.0

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates git cmake ninja-build gcc libc6-dev libssl-dev \
    && rm -rf /var/lib/apt/lists/*

# 編譯參數和 liboqs-python 自動安裝、CI 相同：只建函式庫（不建測試程式），產生共享函式庫 liboqs.so；
# 安裝到 /root/_oqs，這是 liboqs-python 預設尋找 liboqs 的位置（~/_oqs），不必另外設定路徑
RUN git clone --depth 1 --branch "${LIBOQS_VERSION}" https://github.com/open-quantum-safe/liboqs /tmp/liboqs \
    && cmake -S /tmp/liboqs -B /tmp/liboqs/build -G Ninja \
        -DBUILD_SHARED_LIBS=ON \
        -DOQS_BUILD_ONLY_LIB=ON \
        -DOQS_ENABLE_SIG_STFL_LMS=ON \
        -DOQS_ENABLE_SIG_STFL_XMSS=ON \
        -DOQS_HAZARDOUS_EXPERIMENTAL_ENABLE_SIG_STFL_KEY_SIG_GEN=ON \
        -DCMAKE_INSTALL_PREFIX=/root/_oqs \
    && cmake --build /tmp/liboqs/build \
    && cmake --build /tmp/liboqs/build --target install

# ---------------------------------------------------------------------------
# 第二階段：執行環境
# ---------------------------------------------------------------------------
FROM python:3.10-slim-bookworm

# Node.js 需要 libstdc++；liboqs 預設使用 OpenSSL 的 SHA-3／AES 實作，執行時需要 libssl3
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates libstdc++6 libssl3 \
    && rm -rf /var/lib/apt/lists/*

# 工具版本和本機、CI 一致：uv 0.8.15、Bun 1.3.10（CI 的 bun-version）、Node.js 24（本機 v24）。
# Node.js 給 Next.js 與 drizzle-kit 使用（better-sqlite3 是 Node 原生模組）
COPY --from=ghcr.io/astral-sh/uv:0.8.15 /uv /uvx /usr/local/bin/
COPY --from=oven/bun:1.3.10 /usr/local/bin/bun /usr/local/bin/bun
COPY --from=node:24-bookworm-slim /usr/local/bin/node /usr/local/bin/node
COPY --from=liboqs /root/_oqs /root/_oqs

# Python 虛擬環境放在 /opt/venv，不放在 /app：/app 是掛進來的 repo，主機（Windows）的 .venv 不能在 Linux 使用。
# UV_PYTHON_DOWNLOADS=never：只用映像檔內建的 Python 3.10，不另外下載
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1

WORKDIR /app

# 依鎖檔安裝 Python 相依套件（含 dev 群組的 pytest、ruff）。--locked：鎖檔和 pyproject.toml 不一致就失敗；
# --no-install-project：本專案本身不是要安裝的套件，程式碼由掛載提供
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project

# 依鎖檔安裝三個前端專案的相依套件。node_modules 留在映像檔裡，
# docker-compose.yml 用匿名 volume 蓋在掛載的 repo 上，避免和主機（Windows）的 node_modules 混用
COPY frontend/package.json frontend/bun.lock frontend/
COPY extension/package.json extension/bun.lock extension/
COPY drizzle/package.json drizzle/bun.lock drizzle/
RUN cd frontend && bun install --frozen-lockfile \
    && cd ../extension && bun install --frozen-lockfile \
    && cd ../drizzle && bun install --frozen-lockfile

# bunx 是 bun 的別名（官方安裝時建立的連結）；上面只複製了 bun 本體，這裡補上。
# 必跑清單的 `bunx tsc --noEmit` 與 Drizzle Studio 的 `bunx drizzle-kit` 都要用到
RUN ln -s /usr/local/bin/bun /usr/local/bin/bunx
