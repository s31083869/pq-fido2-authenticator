"""平台 ①：用 liboqs-python 量測 8 個後量子演算法（Day 14）。

做什麼：對 benchmark/algorithms.json 的每個演算法，分別計時三項操作
（簽章：KeyGen、Sign、Verify；KEM：KeyGen、Encaps、Decaps），並記錄實測大小與執行環境，輸出成 JSON。
為什麼：國防部要求各演算法的金鑰大小、簽章／密文大小與時間，並註明程式語言與執行平台（day-14.md）。
量測方法（day-14.md 架構背景 5）：
- 訊息為 32 bytes 隨機值；每項操作先暖機 warmup 次（不計入統計），再量 runs 次，每次單獨計時；
- 每次計時後都檢查結果：簽章要能驗章成功、解封裝要取回同一把共享秘密，證明計時的是真的運算（T3）；
- 統計值由 benchmark/python/stats.py 計算，單位 µs。

執行：uv run python -m benchmark.python.bench --out benchmark/results/python.json
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import platform
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import oqs

from benchmark.python.stats import summarize
from benchmark.spec import algorithms

# 每種演算法要量的三項操作，順序即報告中的欄位順序
OPERATIONS: dict[str, tuple[str, str, str]] = {
    "sig": ("keygen", "sign", "verify"),
    "kem": ("keygen", "encaps", "decaps"),
}

# 訊息長度：FIDO2 實際簽的是 authData ‖ clientDataHash，長度與 32 bytes 相近
MESSAGE_BYTES = 32


def _elapsed_us(start_ns: int) -> float:
    """把 perf_counter_ns 的起點換算成經過的微秒數（µs）。"""
    return (time.perf_counter_ns() - start_ns) / 1000.0


def measure_signature(alg: dict[str, Any], warmup: int, runs: int) -> dict[str, Any]:
    """量測一個簽章演算法（ML-DSA 或 Falcon）的 KeyGen、Sign、Verify。

    輸入：algorithms.json 的一筆 sig 演算法、暖機次數、量測次數。
    輸出：dict，含 operations（三項操作的統計值）、sizes（實測大小）、signatureLength（簽章長度分布）、
    checks（驗章成功的次數，含暖機）。
    任何一次驗章失敗就丟 RuntimeError：那表示計時的不是正確的簽章運算，數據不能用。
    """
    total = warmup + runs
    name = alg["oqsName"]

    # KeyGen：每次用新的 Signature 物件產生一組金鑰，計時只包住 generate_keypair()
    keygen_us: list[float] = []
    for i in range(total):
        with oqs.Signature(name) as signer:
            start = time.perf_counter_ns()
            signer.generate_keypair()
            elapsed = _elapsed_us(start)
        if i >= warmup:
            keygen_us.append(elapsed)

    # Sign 與 Verify：用同一組金鑰，每次簽一則新的 32 bytes 隨機訊息
    with oqs.Signature(name) as signer, oqs.Signature(name) as verifier:
        public_key = signer.generate_keypair()
        secret_key = signer.export_secret_key()
        signed: list[tuple[bytes, bytes]] = []
        sign_us: list[float] = []
        for i in range(total):
            message = os.urandom(MESSAGE_BYTES)
            start = time.perf_counter_ns()
            signature = signer.sign(message)
            elapsed = _elapsed_us(start)
            signed.append((message, signature))
            if i >= warmup:
                sign_us.append(elapsed)

        verify_us: list[float] = []
        verified = 0
        for i, (message, signature) in enumerate(signed):
            start = time.perf_counter_ns()
            ok = verifier.verify(message, signature, public_key)
            elapsed = _elapsed_us(start)
            if not ok:
                raise RuntimeError(
                    f"{alg['label']} 第 {i} 個簽章驗章失敗，量測結果不可信"
                )
            verified += 1
            if i >= warmup:
                verify_us.append(elapsed)

    # 簽章長度分布只看正式量測的那 runs 個（Falcon 每次長度不同）
    lengths = [len(sig) for _, sig in signed[warmup:]]
    return {
        "operations": {
            "keygen": summarize(keygen_us),
            "sign": summarize(sign_us),
            "verify": summarize(verify_us),
        },
        "sizes": {
            "publicKey": len(public_key),
            "privateKey": len(secret_key),
            "signature": max(lengths),
        },
        "signatureLength": {
            "min": min(lengths),
            "mean": sum(lengths) / len(lengths),
            "max": max(lengths),
        },
        "checks": {"signaturesVerified": verified},
    }


def measure_kem(alg: dict[str, Any], warmup: int, runs: int) -> dict[str, Any]:
    """量測一個 KEM 演算法（ML-KEM）的 KeyGen、Encaps、Decaps。

    輸入：algorithms.json 的一筆 kem 演算法、暖機次數、量測次數。
    輸出：dict，含 operations、sizes（ek、dk、密文、共享秘密的實測大小）、
    checks（解封裝取回相同共享秘密的次數，含暖機）。
    任何一次解封裝取回的共享秘密與封裝時不同就丟 RuntimeError（FIPS 203 第 6 節）。
    """
    total = warmup + runs
    name = alg["oqsName"]

    keygen_us: list[float] = []
    for i in range(total):
        with oqs.KeyEncapsulation(name) as kem:
            start = time.perf_counter_ns()
            kem.generate_keypair()
            elapsed = _elapsed_us(start)
        if i >= warmup:
            keygen_us.append(elapsed)

    # Encaps 用接收方的 ek 產生（密文, 共享秘密）；Decaps 由持有 dk 的接收方取回共享秘密
    with oqs.KeyEncapsulation(name) as receiver, oqs.KeyEncapsulation(name) as sender:
        encapsulation_key = receiver.generate_keypair()
        decapsulation_key = receiver.export_secret_key()
        encapsulated: list[tuple[bytes, bytes]] = []
        encaps_us: list[float] = []
        for i in range(total):
            start = time.perf_counter_ns()
            ciphertext, shared_secret = sender.encap_secret(encapsulation_key)
            elapsed = _elapsed_us(start)
            encapsulated.append((ciphertext, shared_secret))
            if i >= warmup:
                encaps_us.append(elapsed)

        decaps_us: list[float] = []
        matched = 0
        for i, (ciphertext, expected_secret) in enumerate(encapsulated):
            start = time.perf_counter_ns()
            recovered = receiver.decap_secret(ciphertext)
            elapsed = _elapsed_us(start)
            if recovered != expected_secret:
                raise RuntimeError(
                    f"{alg['label']} 第 {i} 次解封裝取回的共享秘密不同，量測結果不可信"
                )
            matched += 1
            if i >= warmup:
                decaps_us.append(elapsed)

    ciphertext, shared_secret = encapsulated[-1]
    return {
        "operations": {
            "keygen": summarize(keygen_us),
            "encaps": summarize(encaps_us),
            "decaps": summarize(decaps_us),
        },
        "sizes": {
            "publicKey": len(encapsulation_key),
            "privateKey": len(decapsulation_key),
            "ciphertext": len(ciphertext),
            "sharedSecret": len(shared_secret),
        },
        "checks": {"sharedSecretsMatched": matched},
    }


def measure_system_random(warmup: int, runs: int, nbytes: int = 32) -> dict[str, Any]:
    """量測 liboqs 單次取系統亂數（OQS_randombytes）的時間（決策 A5）。

    為什麼：liboqs 只有用 MSVC 編譯時才走 BCryptGenRandom（src/common/CMakeLists.txt 的 OQS_HAVE_BCRYPT）；
    本專案的 liboqs 用 MinGW 編譯，會走 CryptAcquireContext + CryptGenRandom，每次呼叫都重新取得 context，
    成本明顯。需要亂數的運算（金鑰產生、ML-DSA 簽章、ML-KEM 封裝）都包含這段時間，報告第 7 章引用這裡的實測值。
    輸入：暖機次數、量測次數、每次取的 bytes 數（預設 32，與 ML-DSA 簽章的 rnd 長度相同）。
    輸出：{"bytes": 每次 bytes 數, "stats": 統計值}。
    """
    lib = oqs.oqs.native()
    lib.OQS_randombytes.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    lib.OQS_randombytes.restype = None
    buffer = ctypes.create_string_buffer(nbytes)
    samples: list[float] = []
    for i in range(warmup + runs):
        start = time.perf_counter_ns()
        lib.OQS_randombytes(buffer, nbytes)
        elapsed = _elapsed_us(start)
        if i >= warmup:
            samples.append(elapsed)
    return {"bytes": nbytes, "stats": summarize(samples)}


def _cpu_name() -> str:
    """取得 CPU 型號名稱。Windows 讀登錄檔、Linux 讀 /proc/cpuinfo；都失敗時退回 platform.processor()。"""
    if sys.platform == "win32":
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        ) as key:
            return str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        match = re.search(r"^model name\s*:\s*(.+)$", cpuinfo.read_text(), re.MULTILINE)
        if match:
            return match.group(1).strip()
    return platform.processor()


def windows_os_name(product_name: str, version: str) -> str:
    """把 Windows 登錄檔的產品名稱與版本號組成報告用的作業系統名稱，例如「Windows 11 Home（10.0.26300）」。

    為什麼需要：Windows 11 的登錄檔 ProductName 仍寫「Windows 10 …」，platform.platform() 也回報 Windows-10；
    依 Microsoft 公布的版本號，組建號（版本號第三段）22000 以上是 Windows 11。寫法與 WASM、原生 C 平台一致。
    輸入：ProductName（例如 "Windows 10 Home"）、版本號（例如 "10.0.26300"）。輸出：報告用名稱。
    """
    build = int(version.split(".")[2])
    if build >= 22000:
        product_name = product_name.replace("Windows 10", "Windows 11", 1)
    return f"{product_name}（{version}）"


def _os_name() -> str:
    """目前作業系統的名稱。Windows 讀登錄檔的產品名稱（含版本別，例如 Home）；其他系統用 platform.platform()。"""
    if sys.platform == "win32":
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
        ) as key:
            product = str(winreg.QueryValueEx(key, "ProductName")[0])
        return windows_os_name(product, platform.version())
    return platform.platform()


def avx2_note(system: str) -> str:
    """說明 liboqs 在這個作業系統上哪些演算法編入 AVX2 實作（報告第 2 章的編譯器欄）。

    依據 liboqs 0.16.0 的 .CMake/alg_support.cmake：ML-DSA、ML-KEM 的 x86_64（AVX2）實作只在 Linux、Darwin 編入，
    Falcon 的 AVX2 實作不限作業系統。輸入：platform.system() 的值。輸出：說明文字。
    """
    if system == "Windows":
        return "Windows 上只有 Falcon 編入 AVX2 實作，ML-DSA、ML-KEM 為可攜式 C"
    return "AVX2 實作依 liboqs 在此作業系統的編譯設定，於執行時依 CPU 選用"


def _gcc_version() -> str:
    """主機上 gcc 的版本（原生 liboqs 用 MinGW gcc 編譯，見 scripts/setup-windows.ps1）；找不到時回傳說明文字。"""
    try:
        output = subprocess.run(
            ["gcc", "--version"], capture_output=True, text=True, check=True
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return "（主機上找不到 gcc）"
    return output.splitlines()[0].strip()


def environment() -> dict[str, Any]:
    """記錄執行環境，供報告第 2 章「測試環境」使用。

    輸出：CPU、作業系統、程式語言與版本、liboqs 與 liboqs-python 版本、liboqs 編譯器。
    """
    return {
        "cpu": _cpu_name(),
        "os": _os_name(),
        "language": f"Python {platform.python_version()}（{platform.python_implementation()}）",
        "runtime": "liboqs-python 透過 ctypes 呼叫原生 liboqs 共享函式庫",
        "library": f"liboqs {oqs.oqs_version()}、liboqs-python {oqs.oqs_python_version()}",
        "compiler": f"liboqs 由 {_gcc_version()} 編譯（Release、OQS_DIST_BUILD；{avx2_note(platform.system())}）",
    }


def run_benchmark(warmup: int, runs: int) -> dict[str, Any]:
    """依 algorithms.json 的順序量測全部 8 個演算法。

    輸入：暖機次數與量測次數。
    輸出：可直接寫成 results/python.json 的 dict；另含 systemRandom（單次取系統亂數的時間，決策 A5）。
    """
    results: dict[str, Any] = {}
    for alg in algorithms():
        measure = measure_signature if alg["kind"] == "sig" else measure_kem
        results[alg["label"]] = {"kind": alg["kind"], **measure(alg, warmup, runs)}
    return {
        "platform": "python",
        "measuredAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "config": {"warmup": warmup, "runs": runs, "messageBytes": MESSAGE_BYTES},
        "environment": environment(),
        "algorithms": results,
        "systemRandom": measure_system_random(warmup, runs),
    }


def main() -> None:
    """命令列進入點：量測後寫出 JSON。預設暖機 100、量測 1000 次（day-14.md 決策 Q6）。"""
    parser = argparse.ArgumentParser(
        description="用 liboqs-python 量測 8 個後量子演算法"
    )
    parser.add_argument("--warmup", type=int, default=100)
    parser.add_argument("--runs", type=int, default=1000)
    parser.add_argument(
        "--out", type=Path, default=Path("benchmark/results/python.json")
    )
    args = parser.parse_args()
    result = run_benchmark(args.warmup, args.runs)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"已寫出 {args.out}")


if __name__ == "__main__":
    main()
