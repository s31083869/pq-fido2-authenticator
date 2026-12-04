"""Day 11 T12：在 RP 刪掉帳號後同步，Authenticator 只刪掉那個帳號的憑證（Python 路線，真的 liboqs）。

情境來自使用者 12/4 的需求：在 Drizzle Studio 刪掉 rp.db 的帳號，按 Refresh 後，Authenticator
（authenticator/data/）也要跟著清掉。這裡用真的元件跑一次：
- RP：create_app() 的 Flask test client，走真的 /register/* 與新的 /credentials/status；
- Authenticator：真的 Authenticator + liboqs（CLAUDE.md「真實密碼學」），私鑰存在暫存資料夾。

替身做的事：
- 前端的同步流程（frontend/src/lib/credential-sync.ts，由 T10–T11 單元測試）用幾行 Python 重寫：
  讀清單 → 問 RP → 對不認得的 ID 呼叫 signal_unknown_credential；
- bridge 只負責把 origin 定為頁面真實網址 http://localhost:3000（T6 已測）。
- Drizzle Studio 的刪除：直接對 SQLite 執行 DELETE（不經過 ORM，和 Drizzle 一樣）。
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from rp_server.database import Database
from authenticator.storage import CredentialStoreError

ORIGIN = "http://localhost:3000"
RP_ID = "localhost"


def _register(client, authenticator, username: str, alg: int) -> str:
    """走一次完整註冊（/register/options → make_credential → /register/verify），回傳 credential ID。

    參數：
        client：RP 的 Flask test client。
        authenticator：真的 Python authenticator。
        username：使用者名稱。
        alg：要讓 authenticator 選到的 COSE 演算法（RP 預設清單內的值）。

    回傳：
        RP 接受並存進 DB 的 credential ID。
    """
    options = client.post(
        "/register/options", json={"username": username, "display_name": username}
    ).get_json()["data"]
    # 前端的工作：只在 RP 的清單裡把 alg 移到第一個
    params = options["pubKeyCredParams"]
    options["pubKeyCredParams"] = [p for p in params if p["alg"] == alg] + [
        p for p in params if p["alg"] != alg
    ]
    credential = authenticator.make_credential(options, origin=ORIGIN)
    response = client.post(
        "/register/verify", json={"username": username, "credential": credential}
    )
    assert response.status_code == 200, response.get_json()
    return credential["id"]


def _sync(client, authenticator) -> None:
    """前端 Refresh 同步流程的 Python 替身（對應 credential-sync.ts 的 syncCredentials）。

    1. 讀 Authenticator 清單，只取本站（rpId = localhost）的憑證；
    2. POST /credentials/status 問 RP 哪些不認得；
    3. 對每個不認得的 ID 呼叫 signal_unknown_credential（WebAuthn L3 §5.1.10.2）。
    """
    ids = [
        entry["id"]
        for entry in authenticator.list_credentials_metadata()
        if entry["rp_id"] == RP_ID
    ]
    response = client.post("/credentials/status", json={"credentialIds": ids})
    assert response.status_code == 200
    for credential_id in response.get_json()["data"]["unknownCredentialIds"]:
        authenticator.signal_unknown_credential(RP_ID, credential_id, ORIGIN)


def test_deleting_account_in_rp_removes_only_its_credential_after_sync(
    make_rp, authenticator
) -> None:
    """T12：alice（ML-DSA-65）與 bob（FN-DSA-512）各註冊一次；在 DB 刪掉 alice 後同步。

    預期：alice 的憑證從 Authenticator 的清單與私鑰儲存中消失；bob 的憑證仍在。
    依據：使用者 12/4 的需求；WebAuthn L3 §5.1.10.2（RP 不認得的憑證由 Authenticator 刪除）。
    """
    client, settings = make_rp()
    alice_id = _register(client, authenticator, "alice", -49)
    bob_id = _register(client, authenticator, "bob", -54)

    # 模擬在 Drizzle Studio 刪掉 alice 的帳號：只刪 user 那一列，credential 留下成為孤兒
    with Database(settings).session() as session:
        session.execute(text("DELETE FROM user WHERE username = 'alice'"))

    _sync(client, authenticator)

    remaining = {entry["id"] for entry in authenticator.list_credentials_metadata()}
    assert remaining == {bob_id}
    # alice 的私鑰本身也要刪掉，不能只拿掉索引
    with pytest.raises(CredentialStoreError):
        authenticator.store.load(alice_id)
    # bob 的私鑰仍可讀出（之後還能登入）
    assert authenticator.store.load(bob_id).credential_id == bob_id
