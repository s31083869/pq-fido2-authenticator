#!/usr/bin/env bash
# 編譯量測用 WASM：benchmark/wasm/bench.wasm（Day 14 平台 ②）。
#
# 為什麼另外編：Extension 的 pq_bridge.wasm 沒有驗章與 ML-KEM（day-14.md 決策 Q12）；這份不碰 pq_bridge.wasm。
# 來源：與平台 ③ 相同的 liboqs 0.16.0 原始碼（benchmark/.build/liboqs-src，tag commit 5a1a854b），
#       Emscripten 5.0.7（C:\emsdk；Day 7 起使用的同一套工具）。
# 不使用 extension/scripts/emscripten-env.sh：它會寫入 extension/.deps，而那是守則禁止修改的資料夾。
# 編譯參數沿用 extension/scripts/setup-liboqs-emscripten.sh 與 build-liboqs-wasm.sh（-O3、STANDALONE_WASM、
# STACK_SIZE 1 MB），只把編譯清單換成 8 個演算法、匯出量測用的函式。
# 在 Git Bash 執行：bash benchmark/wasm/build-bench-wasm.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SRC="$ROOT/benchmark/.build/liboqs-src"
BUILD="$ROOT/benchmark/.build/wasm-build"
OUT="$ROOT/benchmark/wasm/bench.wasm"
EXPECTED_COMMIT="5a1a854b0dc9f2141bdc771c555ee60c37950183"
EMSDK_DIR="${EMSDK_DIR:-/c/emsdk}"

# Emscripten 5.0.7 的環境：emcc 需要 emsdk 附帶的 Python 與 Node
export EMSDK="$EMSDK_DIR" EM_CONFIG="$EMSDK_DIR/.emscripten"
NODE_DIR="$(find "$EMSDK_DIR/node" -mindepth 1 -maxdepth 1 -type d | sort -Vr | head -n 1)"
PY_DIR="$(find "$EMSDK_DIR/python" -mindepth 1 -maxdepth 1 -type d | sort -Vr | head -n 1)"
export PATH="$EMSDK_DIR/upstream/emscripten:$NODE_DIR/bin:$PY_DIR:$PATH"
emcc.bat --version | head -n 1 | grep -q " 5.0.7 " || { echo "需要 Emscripten 5.0.7" >&2; exit 1; }

# 原始碼：沒有就下載 0.16.0，並確認 commit
if [[ ! -d "$SRC/.git" ]]; then
  git clone --depth 1 --branch 0.16.0 https://github.com/open-quantum-safe/liboqs.git "$SRC"
fi
[[ "$(git -C "$SRC" rev-parse HEAD)" == "$EXPECTED_COMMIT" ]] || { echo "liboqs 原始碼不是 0.16.0" >&2; exit 1; }

# 1. 用 Emscripten 的 CMake toolchain 編 liboqs.a：只編 8 個演算法，不用 OpenSSL、不做 DIST_BUILD（WASM 沒有 AVX2）
rm -rf "$BUILD"
cmake -S "$SRC" -B "$BUILD" -G "MinGW Makefiles" \
  -DCMAKE_TOOLCHAIN_FILE="$EMSDK_DIR/upstream/emscripten/cmake/Modules/Platform/Emscripten.cmake" \
  -DCMAKE_BUILD_TYPE=Release \
  -DBUILD_SHARED_LIBS=OFF \
  -DOQS_BUILD_ONLY_LIB=ON \
  -DOQS_USE_OPENSSL=OFF \
  -DOQS_DIST_BUILD=OFF \
  -DOQS_MINIMAL_BUILD="SIG_ml_dsa_44;SIG_ml_dsa_65;SIG_ml_dsa_87;SIG_falcon_512;SIG_falcon_1024;KEM_ml_kem_512;KEM_ml_kem_768;KEM_ml_kem_1024"
cmake --build "$BUILD" -j 8

# 2. 連結 bench_bridge.c。STACK_SIZE 1 MB：預設 64 KB 不夠 ML-DSA-65/87 與 Falcon-1024（Day 7 發現）
EXPORTED='["_malloc","_free","_bench_sig_new","_bench_sig_size","_bench_sig_keypair","_bench_sig_sign","_bench_sig_verify","_bench_sig_free","_bench_kem_new","_bench_kem_size","_bench_kem_keypair","_bench_kem_encaps","_bench_kem_decaps","_bench_kem_free"]'
emcc.bat "$ROOT/benchmark/wasm/bench_bridge.c" \
  -I"$BUILD/include" \
  "$BUILD/lib/liboqs.a" \
  -O3 \
  -s STANDALONE_WASM=1 \
  -s ALLOW_MEMORY_GROWTH=1 \
  -s STACK_SIZE=1048576 \
  -s EXPORTED_FUNCTIONS="$EXPORTED" \
  -Wl,--no-entry \
  -o "$OUT"
echo "已產生 $OUT"
