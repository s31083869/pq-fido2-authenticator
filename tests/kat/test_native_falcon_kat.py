"""native liboqs 版 Falcon 的官方 KAT 測試（Day 10 T1、T1d）。

做什麼：照 NIST PQCgenKAT_sign.c 的流程（liboqs tests/kat_sig.c:740–807 也相同），用 NIST CTR-DRBG
取代 liboqs 的亂數來源，讓 liboqs-python 載入的 native liboqs（本機 C:\\Users\\user\\_oqs 0.14.0、
CI 的 ~/_oqs）對 Falcon-512／Falcon-1024 各產生 100 筆，組成官方格式的 .rsp，再和官方
Falcon-Round3.zip 的雜湊（tests/kat/falcon-round3-kat.json，Day 7 由官方 zip 算出）逐筆、整份比對。

為什麼：Python authenticator 與 RP 用的是 native liboqs，Extension 用的是 WASM 版，兩份分別編譯。
Day 7 的 cross-verify 只證明兩份互相驗得過；兩份同源，上游若有 bug 會錯得一樣。KAT 的答案來自
Falcon 原作者的參考實作，是外部依據（CLAUDE.md「KAT」；workflow.md F13–F16 的前提：演算法本身正確）。

和 WASM 版（tests/kat/wasm-falcon-kat.test.ts）的差別只有亂數怎麼接進去：這裡用 ctypes 呼叫
liboqs 匯出的 OQS_randombytes_custom_algorithm，把 OQS_randombytes 換成 DRBG；測完一定切回
OQS_randombytes_switch_algorithm("system")，否則同一個 pytest 程序裡後面的測試會拿到可預測的金鑰（T1d）。
"""

from __future__ import annotations

import ctypes
import hashlib
import json
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, List, Optional, Tuple

import oqs
import pytest

from nist_drbg import NistCtrDrbg

# 官方雜湊表：預期值的來源（由 compute_falcon_kat_hashes.py 從官方 zip 算出），不是被測程式
OFFICIAL = json.loads(
    (Path(__file__).parent / "falcon-round3-kat.json").read_text(encoding="utf-8")
)["algorithms"]

# OQS_randombytes 的函式型別：void (*)(uint8_t *random_array, size_t bytes_to_read)（liboqs rand.h）
RANDOMBYTES_CALLBACK = ctypes.CFUNCTYPE(
    None, ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t
)


@contextmanager
def nist_kat_randomness() -> Iterator[List[Optional[NistCtrDrbg]]]:
    """在 with 區塊內，把 native liboqs 的亂數換成「目前這一筆」的 NIST DRBG。

    做什麼：註冊一個 ctypes callback 給 OQS_randombytes_custom_algorithm；callback 每次被 liboqs
    呼叫時，從 holder[0] 的 DRBG 取出指定長度的 bytes 寫進 liboqs 給的緩衝區。
    為什麼用 holder：每筆 KAT 要換一顆新的 DRBG（以該筆的 seed 初始化），呼叫端改 holder[0] 即可。
    輸出：長度 1 的 list，呼叫端把 DRBG 放進 holder[0]；holder[0] 為 None 時 liboqs 若要亂數就報錯，
    避免在 KAT 流程以外不小心用到可預測的亂數。
    離開 with（包含例外）時一定切回系統亂數（liboqs rand.h：預設為 OQS_randombytes_system）。
    """
    native = oqs.native()
    holder: List[Optional[NistCtrDrbg]] = [None]
    errors: List[str] = []

    def fill(buffer: ctypes.POINTER(ctypes.c_uint8), length: int) -> None:
        """liboqs 每次呼叫 OQS_randombytes(buffer, length) 時執行：把 DRBG 的下一段 length bytes 寫進 buffer。

        輸入：liboqs 配置的緩衝區指標與要填的長度。輸出：無（直接寫入 buffer）。
        每次呼叫對應 DRBG 的一次 random_bytes()，切法與官方流程一致才能重現 KAT。
        """
        drbg = holder[0]
        if drbg is None:
            # ctypes callback 裡丟例外不會傳回 Python 呼叫端，所以先記下，離開時再檢查
            errors.append(f"liboqs asked for {length} random bytes outside a KAT entry")
            ctypes.memset(buffer, 0, length)
            return
        ctypes.memmove(buffer, drbg.random_bytes(length), length)

    # callback 物件必須在整個 with 期間保持參照，否則被回收後 liboqs 會呼叫到失效的位址
    callback = RANDOMBYTES_CALLBACK(fill)
    native.OQS_randombytes_custom_algorithm(callback)
    try:
        yield holder
    finally:
        status = native.OQS_randombytes_switch_algorithm(b"system")
        assert status == 0, "failed to switch liboqs back to system randomness"
    assert errors == [], errors


def to_signed_message(signature: bytes, message: bytes, nist_header: int) -> bytes:
    """把 liboqs 的 Falcon 簽章轉成官方 KAT 的 sm（signed message）格式。

    liboqs（Falcon v1.2 第 3.11.3 節）：標頭 0x30+logn ‖ nonce 40 bytes ‖ 壓縮簽章。
    官方 sm（參考實作的 NIST API）：簽章長度（2 bytes 大端序，不含 nonce）‖ nonce ‖ msg ‖ 0x20+logn ‖ 壓縮簽章。
    依據：liboqs tests/kat_sig.c:65–103 的 combine_message_signature()；和 WASM 版 toSignedMessage() 相同。

    輸入：liboqs 的簽章、被簽的訊息、NIST 標頭（Falcon-512 為 0x29，Falcon-1024 為 0x2A）。
    輸出：官方格式的 sm。
    """
    nonce = signature[1:41]
    body = signature[41:]
    length_without_nonce = len(signature) - 40
    return (
        length_without_nonce.to_bytes(2, "big")
        + nonce
        + message
        + bytes([nist_header])
        + body
    )


def generate_kat(
    oqs_name: str, nist_header: int, count: int = 100
) -> List[Tuple[str, str]]:
    """依官方流程，用 native liboqs 產生一個演算法的 KAT。

    流程（PQCgenKAT_sign.c）：主 DRBG 以 0..47 初始化；第 i 筆先從主 DRBG 取 48 bytes 當 seed、
    再取 33×(i+1) bytes 當 msg；接著用這顆 seed 建立新的 DRBG 供 liboqs 使用，產生金鑰、簽章；
    主 DRBG 只在這裡取 seed 與 msg，不受 liboqs 影響（等同 kat_sig.c 的 save_state／restore_state）。

    輸入：liboqs 演算法名稱、NIST 標頭、要產生幾筆。
    輸出：每筆一個 (「seed、mlen、msg」三行文字, 完整 8 行文字)；16 進位用大寫（官方 .rsp 的寫法）。
    """
    main = NistCtrDrbg(bytes(range(48)))
    results: List[Tuple[str, str]] = []
    with nist_kat_randomness() as holder:
        for index in range(count):
            seed = main.random_bytes(48)
            message = main.random_bytes(33 * (index + 1))
            seed_msg = (
                f"seed = {seed.hex().upper()}\n"
                f"mlen = {len(message)}\n"
                f"msg = {message.hex().upper()}\n"
            )

            holder[0] = NistCtrDrbg(seed)
            with oqs.Signature(oqs_name) as signer:
                public_key = signer.generate_keypair()
                secret_key = signer.export_secret_key()
                signed = to_signed_message(signer.sign(message), message, nist_header)
            holder[0] = None

            entry = (
                f"count = {index}\n{seed_msg}"
                f"pk = {public_key.hex().upper()}\n"
                f"sk = {secret_key.hex().upper()}\n"
                f"smlen = {len(signed)}\n"
                f"sm = {signed.hex().upper()}\n"
            )
            results.append((seed_msg, entry))
    return results


def _sha256(text: str) -> str:
    """ASCII 文字的 SHA-256，小寫 16 進位（雜湊表的寫法）。"""
    return hashlib.sha256(text.encode("ascii")).hexdigest()


@pytest.mark.parametrize(
    ("title", "oqs_name", "nist_header"),
    [
        ("Falcon-512", "Falcon-512", 0x29),
        ("Falcon-1024", "Falcon-1024", 0x2A),
    ],
)
def test_native_falcon_reproduces_official_kat(
    title: str, oqs_name: str, nist_header: int
) -> None:
    """T1：native liboqs 的 Falcon 各 100 筆 KAT，和 Falcon 第三輪官方檔案逐 byte 一致。

    依據：Falcon-Round3.zip 官方 KAT（雜湊表 tests/kat/falcon-round3-kat.json）；CLAUDE.md「KAT」。
    """
    official = OFFICIAL[title]
    generated = generate_kat(oqs_name, nist_header)
    assert len(official["entries"]) == 100

    # (a) seed、mlen、msg 只由 NIST DRBG 決定：100 筆都和官方相同，證明 Python 版 DRBG 正確
    assert [_sha256(seed_msg) for seed_msg, _ in generated] == [
        entry["seedMsgSha256"] for entry in official["entries"]
    ]

    # (b) 每一筆完整 8 行（含 pk、sk、sm）都和官方相同；列出第一筆不同的 count 方便除錯
    mismatched = [
        index
        for index, (_, entry) in enumerate(generated)
        if _sha256(entry) != official["entries"][index]["entrySha256"]
    ]
    assert mismatched == []

    # (c) 依官方格式組出整份 .rsp（標題、空行、每筆後接一個空行），SHA-256 等於官方檔案
    rsp = f"{official['header']}\n\n" + "".join(f"{entry}\n" for _, entry in generated)
    assert _sha256(rsp) == official["sha256"]


def test_randomness_is_restored_after_kat() -> None:
    """T1d：KAT 流程結束後，liboqs 已切回系統亂數，連續產生的兩把金鑰不同。

    為什麼：KAT 用的 DRBG 輸出完全可預測；若沒切回去，同一個 pytest 程序裡後面產生的金鑰都可預測，
    其他測試也會在不知情的情況下用到固定金鑰。依據：liboqs rand.h（預設為 OQS_randombytes_system）。
    """
    # 先跑一筆 KAT，讓 liboqs 的亂數確實被換成 DRBG 過一次
    generate_kat("Falcon-512", 0x29, count=1)

    with oqs.Signature("Falcon-512") as first, oqs.Signature("Falcon-512") as second:
        assert first.generate_keypair() != second.generate_keypair()
