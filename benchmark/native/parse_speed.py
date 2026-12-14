"""把 liboqs 官方 speed_sig／speed_kem 的文字輸出轉成 results/native.json（Day 14 平台 ③）。

為什麼不自己寫 C 量測程式：使用者決定採用 liboqs 官方工具（day-14.md 決策 Q11、A2），
數據較有公信力；代價是官方工具只提供平均、母體標準差與 CPU cycles，沒有中位數與 p95。
輸出格式依 liboqs 0.16.0 的 tests/system_info.c、tests/ds_benchmark.h（見 benchmark/tests/test_native_parse.py）。

執行：uv run python -m benchmark.native.parse_speed --sig <speed_sig 輸出> --kem <speed_kem 輸出> --out benchmark/results/native.json
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from benchmark.spec import algorithms

# speed_sig 把產生金鑰叫 keypair；統一改叫 keygen，與另兩個平台一致
OPERATION_ALIASES = {"keypair": "keygen"}

# ds_benchmark.h PRINT_TIMER_AVG 的一列：名稱 | 次數 | 總秒數 | 平均 µs | 母體標準差 | 平均 cycles | cycles 母體標準差
_ROW = re.compile(
    r"^(?P<name>\S+)\s*\|\s*(?P<iterations>\d+)\s*\|\s*(?P<total>[\d.]+)\s*\|\s*(?P<mean>[\d.]+)\s*\|"
    r"\s*(?P<stdev>[\d.]+)\s*\|\s*(?P<cycles>[\d.]+)\s*\|\s*(?P<cycles_stdev>[\d.]+)\s*$"
)
# 演算法標題列：名稱後面全是空欄位，例如「Falcon-512 |  |  | ... |」
_ALGORITHM_HEADER = re.compile(r"^(?P<name>\S+)\s*(\|\s*)+$")
# system_info.c 印出的「鍵:  值」系統資訊，例如「OQS version:      0.16.0 (...)」
_SYSTEM_LINE = re.compile(r"^(?P<key>[A-Za-z][A-Za-z -]{1,30}):\s+(?P<value>.+)$")


def parse_speed_output(text: str) -> dict[str, Any]:
    """解析 speed_sig 或 speed_kem 的完整輸出。

    輸入：工具印出的文字。
    輸出：{"system": {系統資訊鍵: 值}, "algorithms": {演算法名稱: {操作: 統計值}}}，
    統計值為 iterations、totalSeconds、meanUs、popStdevUs、meanCycles、cyclesPopStdev。
    沒有任何資料列時丟 ValueError（工具執行失敗，不能寫出空結果）。
    """
    system: dict[str, str] = {}
    parsed: dict[str, dict[str, dict[str, float]]] = {}
    current: str | None = None
    in_speed_section = False
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("Speed test"):
            in_speed_section = True
            continue
        if not in_speed_section:
            match = _SYSTEM_LINE.match(line)
            if match:
                system[match.group("key")] = match.group("value").strip()
            continue
        row = _ROW.match(line)
        if row and current is not None:
            operation = OPERATION_ALIASES.get(row.group("name"), row.group("name"))
            parsed[current][operation] = {
                "iterations": int(row.group("iterations")),
                "totalSeconds": float(row.group("total")),
                "meanUs": float(row.group("mean")),
                "popStdevUs": float(row.group("stdev")),
                "meanCycles": float(row.group("cycles")),
                "cyclesPopStdev": float(row.group("cycles_stdev")),
            }
            continue
        header = _ALGORITHM_HEADER.match(line)
        if header and header.group("name") != "Operation":
            current = header.group("name")
            parsed[current] = {}
    if not any(parsed.values()):
        raise ValueError("輸出中沒有任何量測資料列，speed 工具可能執行失敗")
    return {"system": system, "algorithms": parsed}


def build_native_result(
    sig_text: str,
    kem_text: str,
    cpu: str,
    os_name: str,
    duration: int,
    qpc_frequency_hz: int | None = None,
    liboqs_commit: str | None = None,
) -> dict[str, Any]:
    """合併兩個工具的輸出，產生 results/native.json 的內容。

    輸入：speed_sig 與 speed_kem 的輸出文字、CPU 型號、作業系統、每項操作的量測秒數，
    以及 Windows 的 QueryPerformanceCounter 頻率（Hz；非 Windows 時為 None）、
    build-and-run.ps1 已核對過的 liboqs commit（工具輸出沒有 commit 行，未提供時退回輸出中的值或「未知」）。
    輸出：dict，結構與 python.json 相近（platform、environment、algorithms），供報告使用。
    為什麼要 QPC 頻率（決策 A4）：在 Windows 上，工具的「Time (us)」欄以 GetSystemTime 計時，單次精度只有 1 ms，
    標準差沒有意義；「CPU cycles」欄則是 QueryPerformanceCounter 的計數（ds_benchmark.h 的 _bench_rdtsc），
    除以頻率就是 0.1 µs 精度的時間。換算結果另存為 qpcMeanUs、qpcStdevUs，原始欄位保留以便核對。
    檢查：liboqs 版本必須是 0.16.0（決策 Q11），8 個演算法 × 3 項操作都要有資料，否則丟 ValueError。
    """
    sig = parse_speed_output(sig_text)
    kem = parse_speed_output(kem_text)
    version = sig["system"].get("OQS version", "")
    if not version.startswith("0.16.0"):
        raise ValueError(f"liboqs 版本不是 0.16.0：{version!r}")
    merged = {**sig["algorithms"], **kem["algorithms"]}
    results: dict[str, Any] = {}
    for alg in algorithms():
        expected_ops = (
            ["keygen", "sign", "verify"]
            if alg["kind"] == "sig"
            else ["keygen", "encaps", "decaps"]
        )
        ops = merged.get(alg["oqsName"], {})
        missing = [op for op in expected_ops if op not in ops]
        if missing:
            raise ValueError(f"{alg['label']} 缺少操作 {missing}")
        operations = {op: dict(ops[op]) for op in expected_ops}
        if qpc_frequency_hz:
            # QPC 計數 ÷ 每秒計數 × 10^6 = µs
            for stats in operations.values():
                stats["qpcMeanUs"] = stats["meanCycles"] / qpc_frequency_hz * 1e6
                stats["qpcStdevUs"] = stats["cyclesPopStdev"] / qpc_frequency_hz * 1e6
        results[alg["label"]] = {"kind": alg["kind"], "operations": operations}
    system = sig["system"]
    # commit 只取前 8 碼，與 WASM 平台的寫法一致
    commit = (liboqs_commit or system.get("Git commit", "未知"))[:8]
    return {
        "platform": "native",
        "measuredAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "config": {
            "durationSecondsPerOperation": duration,
            "messageBytes": 50,
            "tool": "liboqs tests/speed_sig、speed_kem",
            "qpcFrequencyHz": qpc_frequency_hz,
        },
        "environment": {
            "cpu": cpu,
            "os": os_name,
            "language": "C（liboqs 官方量測工具，直接呼叫 liboqs）",
            "runtime": "原生執行檔（Windows x86-64）",
            "library": f"liboqs {version.split(' ')[0]}（commit {commit}）",
            "compiler": f"{system.get('Compiler', '未知')}；{system.get('Compile options', '')}",
            "cpuExtensionsActive": system.get("CPU exts active", ""),
            "targetPlatform": system.get("Target platform", ""),
        },
        "algorithms": results,
    }


def main() -> None:
    """命令列進入點：讀兩份原始輸出，寫出 native.json。"""
    parser = argparse.ArgumentParser(
        description="把 liboqs speed_sig／speed_kem 輸出轉成 JSON"
    )
    parser.add_argument("--sig", type=Path, required=True)
    parser.add_argument("--kem", type=Path, required=True)
    parser.add_argument("--cpu", required=True)
    parser.add_argument("--os", dest="os_name", required=True)
    parser.add_argument("--duration", type=int, required=True)
    # Windows 的 QueryPerformanceCounter 頻率（[System.Diagnostics.Stopwatch]::Frequency）
    parser.add_argument("--qpc-frequency", type=int, default=None)
    # build-and-run.ps1 核對過的 liboqs 原始碼 commit
    parser.add_argument("--liboqs-commit", default=None)
    parser.add_argument(
        "--out", type=Path, default=Path("benchmark/results/native.json")
    )
    args = parser.parse_args()
    result = build_native_result(
        args.sig.read_text(encoding="utf-8-sig"),
        args.kem.read_text(encoding="utf-8-sig"),
        args.cpu,
        args.os_name,
        args.duration,
        args.qpc_frequency,
        args.liboqs_commit,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"已寫出 {args.out}")


if __name__ == "__main__":
    main()
