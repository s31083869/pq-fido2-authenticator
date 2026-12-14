"""Python 量測程式的測試（Day 14 T3）。

依據：FIPS 204 的 Verify 正確性（正確的簽章必須驗章成功）、FIPS 203 第 6 節（Decaps 必須取回 Encaps 產生的同一把共享秘密）。
目的：證明 bench.py 計時的是真的密碼運算。量測程式在每次計時後都會檢查結果，任何一次不對就丟例外，
並把通過檢查的次數寫進輸出；這裡用少量次數（暖機 2、量測 5）跑完 8 個演算法，確認次數與輸出結構都正確。
"""

from __future__ import annotations

from benchmark.python.bench import OPERATIONS, run_benchmark
from benchmark.spec import algorithms

WARMUP = 2
RUNS = 5


def test_bench_times_real_operations_for_all_algorithms():
    """T3：8 個演算法 × 3 項操作都有統計值；每個計時的簽章都驗章成功、每次解封裝都取回同一把共享秘密。"""
    result = run_benchmark(warmup=WARMUP, runs=RUNS)

    assert result["platform"] == "python"
    assert result["config"] == {"warmup": WARMUP, "runs": RUNS, "messageBytes": 32}
    labels = [a["label"] for a in algorithms()]
    assert list(result["algorithms"]) == labels

    for alg in algorithms():
        entry = result["algorithms"][alg["label"]]
        # 三項操作：簽章為 keygen／sign／verify，KEM 為 keygen／encaps／decaps
        assert list(entry["operations"]) == list(OPERATIONS[alg["kind"]])
        for stats in entry["operations"].values():
            assert stats["n"] == RUNS
            assert 0 < stats["min"] <= stats["median"] <= stats["max"]
        if alg["kind"] == "sig":
            # 每個計時過的簽章（含暖機）都用對應公鑰驗章成功
            assert entry["checks"] == {"signaturesVerified": WARMUP + RUNS}
            # 簽章長度分布：ML-DSA 固定，Falcon 不超過上限
            lengths = entry["signatureLength"]
            assert lengths["max"] <= alg["sizes"]["signature"]
            if alg["signatureLengthFixed"]:
                assert lengths["min"] == lengths["max"] == alg["sizes"]["signature"]
        else:
            assert entry["checks"] == {"sharedSecretsMatched": WARMUP + RUNS}


def test_bench_records_system_random_cost():
    """T3 追加（決策 A5）：另外量測 liboqs 單次取系統亂數（OQS_randombytes，32 bytes）的時間。

    依據：liboqs src/common/rand/rand.c 與 src/common/CMakeLists.txt：只有 MSVC 編譯才定義 OQS_HAVE_BCRYPT，
    MinGW 編譯會走 CryptAcquireContext + CryptGenRandom 的舊路徑；報告第 7 章要用實測值說明它對時間的影響。
    """
    result = run_benchmark(warmup=WARMUP, runs=RUNS)
    rng = result["systemRandom"]
    assert rng["bytes"] == 32
    assert rng["stats"]["n"] == RUNS
    assert rng["stats"]["median"] > 0
