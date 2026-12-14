"""規格值表與 liboqs 實際輸出一致的防護測試（Day 14 T1、T2）。

依據：FIPS 203 Table 3（ML-KEM 的 ek、dk、密文、共享秘密大小）、FIPS 204 Table 2（ML-DSA 的公鑰、私鑰、簽章大小）、
Falcon Round 3 規格 v1.2 第 3.11 節與 Table 3.3、參考實作 falcon.h（Falcon 的大小與簽章上限）。
預期值寫在 benchmark/algorithms.json，是從規格書抄來的；這裡用真的 liboqs 產生金鑰、簽章、密文，
量它們的實際長度，確認報告第 3、4 章引用的規格值沒有抄錯，liboqs 也真的照規格實作。
"""

from __future__ import annotations

import os

import oqs
import pytest

from benchmark.spec import algorithms, load_spec

# 32 bytes 的訊息：與量測程式相同（day-14.md 架構背景 5）
MESSAGE = os.urandom(32)


@pytest.mark.parametrize("alg", algorithms("sig"), ids=lambda a: a["label"])
def test_signature_algorithm_sizes_match_spec(alg):
    """T1（簽章）：公鑰、私鑰長度等於規格值；ML-DSA 簽章長度固定等於規格值，Falcon 不超過上限。"""
    sizes = alg["sizes"]
    with oqs.Signature(alg["oqsName"]) as signer:
        public_key = signer.generate_keypair()
        secret_key = signer.export_secret_key()
        signature = signer.sign(MESSAGE)
    assert len(public_key) == sizes["publicKey"]
    assert len(secret_key) == sizes["privateKey"]
    if alg["signatureLengthFixed"]:
        assert len(signature) == sizes["signature"]
    else:
        # Falcon 不補滿格式：簽章長度每次不同，但不得超過規格上限
        assert 0 < len(signature) <= sizes["signature"]


@pytest.mark.parametrize("alg", algorithms("kem"), ids=lambda a: a["label"])
def test_kem_algorithm_sizes_match_spec(alg):
    """T1（KEM）：ek、dk、密文、共享秘密長度都等於 FIPS 203 Table 3 的值。"""
    sizes = alg["sizes"]
    with oqs.KeyEncapsulation(alg["oqsName"]) as kem:
        encapsulation_key = kem.generate_keypair()
        decapsulation_key = kem.export_secret_key()
        ciphertext, shared_secret = kem.encap_secret(encapsulation_key)
    assert len(encapsulation_key) == sizes["publicKey"]
    assert len(decapsulation_key) == sizes["privateKey"]
    assert len(ciphertext) == sizes["ciphertext"]
    assert len(shared_secret) == sizes["sharedSecret"]


@pytest.mark.parametrize(
    "padded", load_spec()["falconPadded"], ids=lambda p: p["label"]
)
def test_falcon_padded_signatures_have_fixed_length(padded):
    """T2：Falcon padded 版簽 20 次，每次長度都正好等於規格的固定長度（666／1280）。"""
    with oqs.Signature(padded["oqsName"]) as signer:
        signer.generate_keypair()
        lengths = {len(signer.sign(os.urandom(32))) for _ in range(20)}
    assert lengths == {padded["signatureBytes"]}
