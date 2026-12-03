"""NIST PQC 的決定性亂數產生器（AES-256 CTR-DRBG），用來重現官方 KAT（Day 10 T1）。

為什麼：官方 KAT 檔是 NIST 的 PQCgenKAT_sign.c 搭配 rng.c 的 randombytes() 產生的；同一顆種子，
永遠吐出同一串 bytes。用它取代 native liboqs 的亂數來源，Falcon 的金鑰與簽章就能和官方答案逐 byte 比對。
依據：NIST PQC 提交包附的 rng.c（AES256_CTR_DRBG_Update、randombytes_init、randombytes）；
liboqs tests/kat_sig.c 也以同樣的 DRBG 產生 KAT。邏輯與 tests/kat/nist-drbg.ts（Day 7，WASM 版用）相同。

這個 DRBG 只能用在測試：輸出完全可預測，用來產生真的金鑰等於公開私鑰。
它本身也是被測的程式，但它產生的每筆 seed 與 msg 就在官方檔案裡，寫錯時 T1 (a) 一定失敗。
"""

from __future__ import annotations

from typing import Optional

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


class NistCtrDrbg:
    """NIST AES-256 CTR-DRBG（rng.c）的 Python 版本。

    做什麼：以 48 bytes 種子初始化後，每次 random_bytes() 都依 rng.c 的規則產生下一段 bytes。
    為什麼：T1 用它取代 native liboqs 的亂數，讓 Falcon 的輸出可以和官方 KAT 逐 byte 比對。
    輸入與輸出：建構時給種子；之後每次呼叫回傳指定長度的 bytes。
    """

    def __init__(self, entropy: bytes, personalization: Optional[bytes] = None) -> None:
        """對應 rng.c 的 randombytes_init(entropy_input, personalization_string, 256)。

        輸入：48 bytes 的種子（官方 KAT 一開始用 0, 1, …, 47；每筆再用該筆的 seed）；
        選用的 48 bytes 個人化字串，會和種子做 XOR（官方 KAT 不使用）。
        例外：種子或個人化字串不是 48 bytes 時丟出 ValueError。
        """
        if len(entropy) != 48 or (
            personalization is not None and len(personalization) != 48
        ):
            raise ValueError("NIST CTR DRBG needs a 48-byte seed")
        seed_material = bytearray(entropy)
        if personalization is not None:
            for index in range(48):
                seed_material[index] ^= personalization[index]
        # rng.c 一開始把 Key、V 都設為全 0，再用種子做一次 Update
        self._key = bytes(32)
        self._v = bytearray(16)
        self._update(bytes(seed_material))

    def _aes(self, block: bytes) -> bytes:
        """用目前的金鑰對一個 16 bytes 區塊做 AES-256-ECB 加密（rng.c 的 AES256_ECB）。"""
        encryptor = Cipher(algorithms.AES(self._key), modes.ECB()).encryptor()
        return encryptor.update(block) + encryptor.finalize()

    def _increment_v(self) -> None:
        """V 視為 128 位元大端序整數加 1，溢位時從最低位元組往前進位（rng.c 的計數器）。"""
        for index in range(15, -1, -1):
            if self._v[index] == 0xFF:
                self._v[index] = 0x00
            else:
                self._v[index] += 1
                break

    def _update(self, provided: Optional[bytes] = None) -> None:
        """rng.c 的 AES256_CTR_DRBG_Update：產生 3 個區塊（48 bytes），與 provided 做 XOR 後，
        前 32 bytes 成為新的金鑰、後 16 bytes 成為新的 V。"""
        temp = bytearray()
        for _ in range(3):
            self._increment_v()
            temp += self._aes(bytes(self._v))
        if provided is not None:
            for index in range(48):
                temp[index] ^= provided[index]
        self._key = bytes(temp[:32])
        self._v = bytearray(temp[32:48])

    def random_bytes(self, length: int) -> bytes:
        """rng.c 的 randombytes(x, xlen)：產生 length 個 bytes，結束後更新一次內部狀態。

        注意：一次要 n + m bytes 與分兩次各要 n、m bytes 的結果不同（每次呼叫結束都會更新狀態），
        所以呼叫的切法必須和官方流程一致；native liboqs 每次呼叫 OQS_randombytes 就對應這裡一次。
        """
        out = bytearray()
        while len(out) < length:
            self._increment_v()
            out += self._aes(bytes(self._v))
        self._update()
        return bytes(out[:length])
