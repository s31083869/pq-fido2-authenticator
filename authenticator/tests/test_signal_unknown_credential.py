"""Python authenticator 的 signalUnknownCredential 測試（Day 11 T2–T5）。

依據 WebAuthn Level 3 §5.1.10.2 signalUnknownCredential(options)：
1. credentialId 不是合法的 base64url → TypeError；
2. rpId 必須屬於呼叫者的 origin（§5.1.10.1），否則 SecurityError；本專案沿用既有規則，
   rpId 必須「等於」origin 的網域（authenticator/service.py 的 _ensure_rp_id_matches_origin）；
3. unknownCredentialId 動作：只刪除 rpId 相同**而且** credential ID 相同的那一張憑證。
使用者 12/4 選擇「刪除」（規格允許刪除或隱藏）。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from authenticator import Authenticator
from authenticator.models import CredentialRecord
from authenticator.service import NoopVerifier, SecurityError
from authenticator.storage import CredentialStoreError

LOCALHOST_ORIGIN = "http://localhost:3000"


class FakeSignatureSuite:
    """假的簽章器：產生固定的金鑰與簽章，讓測試專注在憑證的存取與刪除，不跑真的 liboqs。"""

    def __init__(self, algorithm: int) -> None:
        self.algorithm = algorithm

    def generate_keypair(self) -> SimpleNamespace:
        """回傳可辨識的假金鑰（公鑰、私鑰各一）。"""
        return SimpleNamespace(public_key=b"public", private_key=b"private")

    def sign(self, record: CredentialRecord, payload: bytes) -> bytes:
        """回傳假簽章；這組測試不檢查簽章內容。"""
        return payload + b"::sig"


@pytest.fixture
def authenticator(monkeypatch, temp_settings) -> Authenticator:
    """使用假簽章器與 NoopVerifier 的 authenticator（自動化測試不跳 Windows Hello）。"""
    from authenticator import service

    monkeypatch.setattr(service, "PQCSignatureSuite", FakeSignatureSuite)
    return Authenticator(settings=temp_settings, user_verifier=NoopVerifier())


def _register(authenticator: Authenticator, rp_id: str, origin: str) -> str:
    """在指定網站註冊一張憑證，回傳它的 credential ID（base64url）。

    參數：
        authenticator：受測的 authenticator。
        rp_id：註冊選項中的 rp.id，也就是憑證所屬的網站。
        origin：發出註冊的頁面 origin，網域必須等於 rp_id。

    回傳：
        新憑證的 credential ID。
    """
    options = {
        "challenge": "abc",
        "rp": {"id": rp_id, "name": rp_id},
        "user": {"id": "dXNlcg", "name": "user", "displayName": "User"},
        "pubKeyCredParams": [{"type": "public-key", "alg": -49}],
        "timeout": 60000,
        "attestation": "none",
        "authenticatorSelection": {"userVerification": "preferred"},
        "excludeCredentials": [],
    }
    return authenticator.make_credential(options, origin)["id"]


def _stored_ids(authenticator: Authenticator) -> set:
    """回傳 authenticator 目前存有的所有 credential ID（讀索引檔）。"""
    return {entry["id"] for entry in authenticator.list_credentials_metadata()}


def test_signal_deletes_matching_credential(authenticator) -> None:
    """T2：localhost 的憑證 A，從 http://localhost:3000 送出 signal → A 從索引與私鑰儲存中消失。"""
    credential_a = _register(authenticator, "localhost", LOCALHOST_ORIGIN)

    authenticator.signal_unknown_credential("localhost", credential_a, LOCALHOST_ORIGIN)

    assert credential_a not in _stored_ids(authenticator)
    # 私鑰本身也要刪掉，不能只拿掉索引（§5.1.10.2：從 credentials map 移除）
    with pytest.raises(CredentialStoreError):
        authenticator.store.load(credential_a)


def test_signal_rejects_rp_id_not_matching_origin(authenticator) -> None:
    """T3：rpId 傳 demo.yubico.com，但呼叫者在 localhost → SecurityError，A 仍在（§5.1.10.1）。"""
    credential_a = _register(authenticator, "localhost", LOCALHOST_ORIGIN)

    with pytest.raises(SecurityError):
        authenticator.signal_unknown_credential(
            "demo.yubico.com", credential_a, LOCALHOST_ORIGIN
        )

    assert credential_a in _stored_ids(authenticator)


def test_signal_ignores_credential_of_another_rp(authenticator) -> None:
    """T4：從 localhost 送出 rpId=localhost、ID=Yubico 的憑證 Y → 不刪任何東西。

    §5.1.10.2 的 unknownCredentialId 動作要求 rpId 與 credential ID 兩個條件都符合；
    只比 ID 的話，localhost 的頁面就能刪掉使用者在其他網站的憑證。
    """
    credential_a = _register(authenticator, "localhost", LOCALHOST_ORIGIN)
    credential_y = _register(
        authenticator, "demo.yubico.com", "https://demo.yubico.com"
    )

    authenticator.signal_unknown_credential("localhost", credential_y, LOCALHOST_ORIGIN)

    assert _stored_ids(authenticator) == {credential_a, credential_y}


@pytest.mark.parametrize(
    "bad_id",
    ["ab+c", "ab/c", "abcde"],
    ids=["plus", "slash", "length-mod-4-is-1"],
)
def test_signal_rejects_invalid_base64url(authenticator, bad_id: str) -> None:
    """T5：credentialId 不是合法的 base64url → TypeError，不刪任何東西（§5.1.10.2 第 1 步）。

    "+"、"/" 屬於標準 base64 而非 base64url（RFC 4648 §5 改用 "-"、"_"）；
    長度除以 4 餘 1 的字串（例如 5 個字元）無法解碼成整數個 bytes（RFC 4648 §4）。
    """
    credential_a = _register(authenticator, "localhost", LOCALHOST_ORIGIN)

    with pytest.raises(TypeError):
        authenticator.signal_unknown_credential("localhost", bad_id, LOCALHOST_ORIGIN)

    assert _stored_ids(authenticator) == {credential_a}


@pytest.mark.parametrize("origin", [None, "about:blank"], ids=["missing", "opaque"])
def test_signal_without_usable_origin_is_security_error(authenticator, origin) -> None:
    """Day 11 獨立審查第 3 點：呼叫者沒有可用的 origin（例如 about:blank 的 frame）時，
    rpId 無法驗證，屬於 §5.1.10.1 的 SecurityError，且不刪任何東西。

    原本這裡丟的是一般 ValueError，bridge 只好把所有 ValueError 都當成 SecurityError，
    連加密檔損毀等內部錯誤也被誤報；改由 authenticator 直接丟 SecurityError。
    """
    credential_a = _register(authenticator, "localhost", LOCALHOST_ORIGIN)

    with pytest.raises(SecurityError):
        authenticator.signal_unknown_credential("localhost", credential_a, origin)

    assert _stored_ids(authenticator) == {credential_a}
