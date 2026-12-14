"""liboqs 官方 speed_sig／speed_kem 輸出轉換的測試（Day 14 T7）。

依據：liboqs 0.16.0 原始碼的輸出格式。
- tests/system_info.c：開頭印出「OQS version:      0.16.0 (major: 0, minor: 16, patch: 0)」「Compiler: ...」等系統資訊；
- tests/speed_sig.c／speed_kem.c：每個演算法先印一行「演算法名稱 |  |  | ...」，再印每項操作一行；
  簽章的操作叫 keypair／sign／verify，KEM 叫 keygen／encaps／decaps；
- tests/ds_benchmark.h 的 PRINT_TIMER_AVG：
  "%-36s | %10" PRIu64 " | %14.3f | %15.3f | %10.3f | %25.0f | %10.0f"
  依序為操作名稱、執行次數、總時間（秒）、平均 µs、母體標準差 µs、平均 CPU cycles、cycles 母體標準差。
下面的樣本是依上述 printf 格式手寫的（數字是虛構的），不是程式輸出。
"""

from __future__ import annotations

import pytest

from benchmark.native.parse_speed import build_native_result, parse_speed_output

# 依 system_info.c 與 ds_benchmark.h 的 printf 格式手寫的 speed_sig 輸出樣本（數字虛構）
SPEED_SIG_SAMPLE = """\
Configuration info
==================
Target platform:  x86_64-Windows-10.0.26300
Compiler:         gcc (15.2.0)
Compile options:  [-O3;-fomit-frame-pointer]
OQS version:      0.16.0 (major: 0, minor: 16, patch: 0)
Git commit:       5a1a854b0dc9f2141bdc771c555ee60c37950183
OpenSSL enabled:  No
CPU exts active:  AVX AVX2 SSE SSE2
Speed test
==========
Started at 2026-12-14 15:00:00
Operation                            | Iterations | Total time (s) | Time (us): mean | pop. stdev | CPU cycles: mean          | pop. stdev
------------------------------------ | ----------:| --------------:| ---------------:| ----------:| -------------------------:| ----------:
Falcon-512                           |            |                |                 |            |                           |
keypair                              |        500 |          3.001 |        6002.000 |    800.500 |                  15005000 |    2000000
sign                                 |      12000 |          3.000 |         250.125 |     10.250 |                    625312 |      25625
verify                               |      90000 |          3.000 |          33.333 |      1.111 |                     83332 |       2777
Ended at 2026-12-14 15:00:09
"""

SPEED_KEM_SAMPLE = """\
Configuration info
==================
OQS version:      0.16.0 (major: 0, minor: 16, patch: 0)
Speed test
==========
Started at 2026-12-14 15:01:00
Operation                            | Iterations | Total time (s) | Time (us): mean | pop. stdev | CPU cycles: mean          | pop. stdev
------------------------------------ | ----------:| --------------:| ---------------:| ----------:| -------------------------:| ----------:
ML-KEM-768                           |            |                |                 |            |                           |
keygen                               |     200000 |          3.000 |          15.000 |      0.500 |                     37500 |       1250
encaps                               |     150000 |          3.000 |          20.000 |      0.600 |                     50000 |       1500
decaps                               |     120000 |          3.000 |          25.000 |      0.700 |                     62500 |       1750
Ended at 2026-12-14 15:01:09
"""


def test_parses_signature_rows_and_renames_keypair_to_keygen():
    """T7（簽章）：每項操作取出次數、平均 µs、母體標準差與 CPU cycles；speed_sig 的 keypair 統一叫 keygen。"""
    parsed = parse_speed_output(SPEED_SIG_SAMPLE)
    assert parsed["system"]["OQS version"].startswith("0.16.0")
    assert parsed["system"]["Compiler"] == "gcc (15.2.0)"
    falcon = parsed["algorithms"]["Falcon-512"]
    assert list(falcon) == ["keygen", "sign", "verify"]
    assert falcon["sign"] == {
        "iterations": 12000,
        "totalSeconds": pytest.approx(3.0),
        "meanUs": pytest.approx(250.125),
        "popStdevUs": pytest.approx(10.25),
        "meanCycles": pytest.approx(625312),
        "cyclesPopStdev": pytest.approx(25625),
    }


def test_parses_kem_rows():
    """T7（KEM）：keygen／encaps／decaps 三項都取得平均 µs。"""
    parsed = parse_speed_output(SPEED_KEM_SAMPLE)
    kem = parsed["algorithms"]["ML-KEM-768"]
    assert list(kem) == ["keygen", "encaps", "decaps"]
    assert kem["decaps"]["meanUs"] == pytest.approx(25.0)
    assert kem["keygen"]["iterations"] == 200000


def test_rejects_output_without_any_algorithm():
    """工具執行失敗（例如找不到演算法）時沒有任何資料列，應直接報錯，避免寫出空的 native.json。"""
    with pytest.raises(ValueError):
        parse_speed_output("Configuration info\nOQS version:      0.16.0\n")


def test_build_rejects_other_liboqs_versions():
    """T7：決策 Q11 規定原生基準值必須來自 liboqs 0.16.0；版本不同時拒絕產生 native.json。"""
    other_version = SPEED_SIG_SAMPLE.replace(
        "0.16.0 (major: 0, minor: 16", "0.15.0 (major: 0, minor: 15"
    )
    with pytest.raises(ValueError, match="0.16.0"):
        build_native_result(other_version, SPEED_KEM_SAMPLE, "cpu", "os", 3)


def test_build_requires_all_eight_algorithms():
    """T7：8 個演算法 × 3 項操作缺任何一個都不能產生 native.json（樣本只有 Falcon-512 與 ML-KEM-768）。"""
    with pytest.raises(ValueError, match="ML-DSA-44"):
        build_native_result(SPEED_SIG_SAMPLE, SPEED_KEM_SAMPLE, "cpu", "os", 3)


def _block(name: str, ops: list[str]) -> str:
    """依 speed_sig.c 的格式產生一個演算法的區塊：一行演算法標題，接著每項操作一行（數字虛構）。"""
    header = f"{name:<36} |            |                |                 |            |                           |\n"
    rows = "".join(
        f"{op:<36} |       1000 |          1.000 |          10.000 |      1.000 |                       100 |         10\n"
        for op in ops
    )
    return header + rows


def test_build_converts_windows_qpc_ticks_to_microseconds():
    """T7 追加（決策 A4）：Windows 上「CPU cycles」欄其實是 QueryPerformanceCounter 的計數
    （liboqs tests/ds_benchmark.h 的 _bench_rdtsc 在 _WIN32 下呼叫 QueryPerformanceCounter），
    除以計數頻率才是時間：2501 格 ÷ 10 MHz = 250.1 µs；標準差 102 格 = 10.2 µs。"""
    sig = SPEED_SIG_SAMPLE.replace("625312 |      25625", "2501 |        102")
    full_sig = sig + "".join(
        _block(name, ["keypair", "sign", "verify"])
        for name in ["ML-DSA-44", "ML-DSA-65", "ML-DSA-87", "Falcon-1024"]
    )
    full_kem = SPEED_KEM_SAMPLE + "".join(
        _block(name, ["keygen", "encaps", "decaps"])
        for name in ["ML-KEM-512", "ML-KEM-1024"]
    )
    result = build_native_result(
        full_sig, full_kem, "cpu", "os", 3, qpc_frequency_hz=10_000_000
    )
    sign = result["algorithms"]["Falcon-512"]["operations"]["sign"]
    assert sign["qpcMeanUs"] == pytest.approx(250.1)
    assert sign["qpcStdevUs"] == pytest.approx(10.2)
    assert result["config"]["qpcFrequencyHz"] == 10_000_000


def test_build_records_the_verified_liboqs_commit():
    """審查發現 5：speed 工具輸出沒有 Git commit 行，報告原本顯示「commit 未知」；
    build-and-run.ps1 已核對原始碼是 0.16.0 的 tag commit（5a1a854b…，Day 12 查證），要把它記進 library 欄。"""
    full_sig = SPEED_SIG_SAMPLE + "".join(
        _block(name, ["keypair", "sign", "verify"])
        for name in ["ML-DSA-44", "ML-DSA-65", "ML-DSA-87", "Falcon-1024"]
    )
    full_kem = SPEED_KEM_SAMPLE + "".join(
        _block(name, ["keygen", "encaps", "decaps"])
        for name in ["ML-KEM-512", "ML-KEM-1024"]
    )
    result = build_native_result(
        full_sig,
        full_kem,
        "cpu",
        "os",
        3,
        liboqs_commit="5a1a854b0dc9f2141bdc771c555ee60c37950183",
    )
    assert "commit 5a1a854b" in result["environment"]["library"]
    assert "未知" not in result["environment"]["library"]
