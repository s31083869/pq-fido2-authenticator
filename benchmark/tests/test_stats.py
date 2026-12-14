"""統計函式的測試（Day 14 T4）。

依據：day-14.md 架構背景 5 的統計定義，三個平台都照這個定義計算：
- 樣本標準差除以 n−1（不是母體標準差的 n）；
- p95 採 nearest-rank：排序後取第 ⌈0.95·n⌉ 個（從 1 起算）。
預期值由定義手算，不是程式輸出：1..100 的中位數與平均都是 50.5；
樣本變異數 = n(n+1)/12 = 100·101/12，所以樣本標準差 = √(100·101/12) ≈ 29.0115；
p95 = 第 ⌈95⌉ = 95 個 = 95。
"""

from __future__ import annotations

import math

import pytest

from benchmark.python.stats import summarize


def test_summarize_matches_hand_computed_values_for_1_to_100():
    """輸入 1..100（故意打亂順序，確認函式自己會排序），檢查四個統計值。"""
    samples = list(range(100, 0, -1))
    result = summarize(samples)
    assert result["n"] == 100
    assert result["median"] == pytest.approx(50.5)
    assert result["mean"] == pytest.approx(50.5)
    assert result["stdev"] == pytest.approx(math.sqrt(100 * 101 / 12))
    assert result["p95"] == 95


def test_summarize_rejects_empty_input():
    """沒有樣本就沒有統計值可言，應直接報錯，避免報告裡出現 NaN。"""
    with pytest.raises(ValueError):
        summarize([])
