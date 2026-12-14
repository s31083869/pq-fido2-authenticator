#!/usr/bin/env bash
# 在容器裡跑 CLAUDE.md「每次 commit 前必須全部通過」的必跑清單（Day 12 T7）。
#
# 用法：docker compose run --rm check
# 為什麼：學弟妹的主機不必安裝 Python、uv、liboqs、Bun，也能確認改動沒有弄壞任何東西；
#         CI 的 docker 工作也執行同一個腳本。
# 輸出：任何一項失敗就立刻停止並回傳非 0 的結束碼；全部通過時最後印出「全部通過」。
set -euo pipefail

cd /app

echo "== Python：pytest（含 native Falcon KAT 與跨元件整合測試）"
uv run --locked pytest

echo "== Python：ruff check／ruff format --check"
uv run --locked ruff check authenticator rp_server shared tests benchmark
uv run --locked ruff format --check authenticator rp_server shared tests benchmark

echo "== Extension：bun test、typecheck"
(cd extension && bun test src && bun run typecheck)

echo "== Frontend：bun test、eslint、tsc"
(cd frontend && bun test src && bun run lint && bunx tsc --noEmit)

echo "== KAT：WASM 版 Falcon（在專案根目錄執行）"
bun test tests/kat

echo "== benchmark：量測用 WASM（Day 14 T5，在專案根目錄執行）"
bun test benchmark

echo "全部通過"
