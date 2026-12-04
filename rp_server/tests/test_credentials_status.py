"""RP 的 POST /credentials/status 測試（Day 11 T1、T1b、T1c）。

這個端點讓前端在按 Refresh 時問 RP：「Authenticator 裡的這些 credential ID，你還認得哪些？」
RP 只回答**不認得**的那些，前端再對它們呼叫 WebAuthn L3 §5.1.10.2 的
signalUnknownCredential，請 Authenticator 刪除私鑰。端點語意由使用者 12/4 決定
（day-11.md 對齊紀錄）：送 ID 清單、回傳哪些不存在，不把資料庫裡的其他 ID 交給網頁。
"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rp_server.app import create_app  # noqa: E402
from rp_server.config import RPSettings  # noqa: E402
from rp_server.database import Database  # noqa: E402
from rp_server.services import ensure_user, store_credential  # noqa: E402


def _make_app_with_alice(tmp_path: Path):
    """建立一個 RP，DB 裡有使用者 alice 與她的一張憑證 "cred-A"。

    參數：
        tmp_path：pytest 提供的暫存資料夾，DB 檔放在這裡，不碰 rp_server/data/。

    回傳：
        (Flask test client, RPSettings)：送請求用的 client，以及用來另外開 DB session 的設定。
    """
    settings = RPSettings(database_url=f"sqlite:///{tmp_path / 'rp.db'}")
    app = create_app(settings)
    with Database(settings).session() as session:
        user = ensure_user(session, "alice", "Alice", user_handle="alice-handle")
        store_credential(session, user, "cred-A", "public-key", -49)
    return app.test_client(), settings


def test_status_reports_only_ids_missing_from_db(tmp_path: Path) -> None:
    """T1：DB 有 cred-A，送 [cred-A, cred-B]，只回答 cred-B 不認得。"""
    client, _ = _make_app_with_alice(tmp_path)

    response = client.post(
        "/credentials/status", json={"credentialIds": ["cred-A", "cred-B"]}
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["success"] is True
    assert payload["data"]["unknownCredentialIds"] == ["cred-B"]


def test_status_treats_credential_of_deleted_user_as_unknown(tmp_path: Path) -> None:
    """T1b：只刪 user 那一列、credential 留著（模擬在 Drizzle Studio 只刪 user）。

    SQLite 預設不檢查外鍵，credential cred-A 會變成孤兒。這張憑證已無法登入
    （/authenticate/options 找不到使用者），所以 RP 必須把它算成不認得
    （day-11.md 架構背景第 3 點）。
    """
    client, settings = _make_app_with_alice(tmp_path)
    with Database(settings).session() as session:
        # 用原始 SQL 刪除，和 Drizzle Studio 一樣只執行 DELETE；ORM 的 session.delete()
        # 會先把 credential.user_id 設成 NULL，不是使用者實際遇到的情況
        session.execute(text("DELETE FROM user WHERE username = 'alice'"))

    response = client.post(
        "/credentials/status", json={"credentialIds": ["cred-A", "cred-B"]}
    )

    assert response.status_code == 200
    assert response.get_json()["data"]["unknownCredentialIds"] == ["cred-A", "cred-B"]


@pytest.mark.parametrize(
    "body",
    [
        {},  # 缺少 credentialIds
        {"credentialIds": "cred-A"},  # 不是陣列
        {"credentialIds": ["cred-A", 1]},  # 陣列裡有非字串
        {"credentialIds": [f"cred-{i}" for i in range(101)]},  # 超過 100 個
    ],
    ids=["missing", "not-a-list", "non-string-item", "over-100"],
)
def test_status_rejects_malformed_body(tmp_path: Path, body: dict) -> None:
    """T1c：credentialIds 缺少、不是字串陣列，或超過 100 個 → 400，避免一次查詢大量 ID。"""
    client, _ = _make_app_with_alice(tmp_path)

    response = client.post("/credentials/status", json=body)

    assert response.status_code == 400
    assert response.get_json()["success"] is False
