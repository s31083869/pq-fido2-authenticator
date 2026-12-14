"""量測用 WASM 與原生 liboqs 的互通測試（Day 14 T6）。

依據：FIPS 204／Falcon 規格的 Verify 正確性、FIPS 203 第 6 節（Decaps 取回同一把共享秘密）。
目的：證明 bench.wasm 跑的是與原生 liboqs 相同的演算法，沒有量到錯的演算法或錯的參數組。
WASM 端由 benchmark/wasm/wasm-vectors.ts 產生（金鑰、簽章、密文），Python 端用 liboqs-python 驗章與解封裝；
做法與 Day 7 的 tests/integration/test_wasm_cross_verify.py 相同。
"""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
from pathlib import Path

import oqs
import pytest

from benchmark.spec import algorithms

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "benchmark" / "wasm" / "wasm-vectors.ts"


@pytest.fixture(scope="module")
def wasm_vectors() -> dict[str, dict[str, str]]:
    """執行 wasm-vectors.ts，取得 8 個演算法各一筆 WASM 產生的資料（以 label 為鍵）。"""
    bun = shutil.which("bun")
    if bun is None:
        pytest.fail(
            "找不到 bun：T6 需要 bun 執行 bench.wasm（CLAUDE.md 必跑清單已要求安裝 bun）"
        )
    output = subprocess.run(
        [bun, str(SCRIPT)], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    return {item["label"]: item for item in json.loads(output)}


def _b64(value: str) -> bytes:
    return base64.b64decode(value)


@pytest.mark.parametrize("alg", algorithms("sig"), ids=lambda a: a["label"])
def test_native_liboqs_verifies_wasm_signature(wasm_vectors, alg):
    """T6（簽章）：WASM 產生的公鑰與簽章，原生 liboqs 驗章成功。"""
    item = wasm_vectors[alg["label"]]
    with oqs.Signature(alg["oqsName"]) as verifier:
        assert verifier.verify(
            _b64(item["message"]), _b64(item["signature"]), _b64(item["publicKey"])
        )


@pytest.mark.parametrize("alg", algorithms("kem"), ids=lambda a: a["label"])
def test_native_liboqs_decapsulates_wasm_ciphertext(wasm_vectors, alg):
    """T6（KEM）：用 WASM 產生的 dk 解 WASM 封裝的密文，原生 liboqs 取回的共享秘密與 WASM 封裝時相同。"""
    item = wasm_vectors[alg["label"]]
    with oqs.KeyEncapsulation(
        alg["oqsName"], secret_key=_b64(item["secretKey"])
    ) as receiver:
        assert receiver.decap_secret(_b64(item["ciphertext"])) == _b64(
            item["sharedSecret"]
        )
