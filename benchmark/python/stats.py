"""量測數據的統計定義（Day 14，day-14.md 架構背景 5）。

Python 與 WASM 兩個平台都把每次操作的耗時（µs）交給這裡，計算同一組統計值，
讓報告裡兩個平台的數字可以直接比較。原生 C 用 liboqs 官方工具自己的統計（決策 A2），不經過這裡。
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence


def summarize(samples: Sequence[float]) -> dict[str, float]:
    """計算一組耗時樣本的統計值。

    做什麼：回傳 n、中位數、平均、樣本標準差、p95、最小、最大。
    為什麼：時間量測常有偶發的長尾（例如作業系統排程），所以除了平均也報告中位數與 p95；
    p95 採 nearest-rank（排序後第 ⌈0.95·n⌉ 個，從 1 起算），值一定是真的量到的某一次，不做內插。
    輸入：至少一個樣本（單位不限，本專案用 µs）。
    輸出：dict，鍵為 n、median、mean、stdev、p95、min、max；只有一個樣本時 stdev 為 0。
    """
    if not samples:
        raise ValueError("沒有樣本，無法計算統計值")
    ordered = sorted(samples)
    n = len(ordered)
    # nearest-rank：第 ⌈0.95·n⌉ 個（1 起算）→ 索引要減 1
    p95_rank = math.ceil(0.95 * n)
    return {
        "n": n,
        "median": statistics.median(ordered),
        "mean": statistics.fmean(ordered),
        # 樣本標準差（除以 n−1）；statistics.stdev 需要至少兩個樣本
        "stdev": statistics.stdev(ordered) if n > 1 else 0.0,
        "p95": ordered[p95_rank - 1],
        "min": ordered[0],
        "max": ordered[-1],
    }
