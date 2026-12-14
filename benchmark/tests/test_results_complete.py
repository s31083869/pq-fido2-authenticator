"""量測結果檔完整性的測試（Day 14 T8）。

依據：day-14.md 今日目標 2（三個平台 × 8 個演算法 × 3 項操作）、決策 Q6（Python 與 WASM 量測 1000 次）、
決策 Q13（WASM 記錄 Chrome 版本），以及國防部要求「註明程式語言與執行平台」。
報告的數字全部來自這三個檔案，所以缺任何欄位都不能產生報告。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from benchmark.spec import algorithms

RESULTS = Path(__file__).resolve().parents[1] / "results"
PLATFORMS = ["python", "wasm", "native"]
# 報告第 2 章「測試環境」需要的欄位
ENVIRONMENT_FIELDS = ["cpu", "os", "language", "runtime", "library", "compiler"]
OPERATIONS = {
    "sig": ["keygen", "sign", "verify"],
    "kem": ["keygen", "encaps", "decaps"],
}


def _load(platform: str) -> dict:
    return json.loads((RESULTS / f"{platform}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("platform", PLATFORMS)
def test_results_have_environment_and_all_operations(platform):
    """T8：每個平台都有環境欄位，且 8 個演算法 × 3 項操作都有數據。"""
    data = _load(platform)
    assert data["platform"] == platform
    for field in ENVIRONMENT_FIELDS:
        assert data["environment"].get(field), f"{platform} 缺少環境欄位 {field}"
    for alg in algorithms():
        operations = data["algorithms"][alg["label"]]["operations"]
        assert list(operations) == OPERATIONS[alg["kind"]]


@pytest.mark.parametrize("platform", ["python", "wasm"])
def test_python_and_wasm_used_1000_runs(platform):
    """T8：Python 與 WASM 每項操作量測 1000 次、暖機 100 次（決策 Q6）。"""
    data = _load(platform)
    assert data["config"]["runs"] == 1000
    assert data["config"]["warmup"] == 100
    for entry in data["algorithms"].values():
        for stats in entry["operations"].values():
            assert stats["n"] == 1000


def test_wasm_records_chrome_version():
    """T8：WASM 結果記錄瀏覽器版本（決策 Q13）與計時器解析度。"""
    env = _load("wasm")["environment"]
    assert "Chrome" in env["runtime"]
    assert env["timerResolutionUs"] > 0
