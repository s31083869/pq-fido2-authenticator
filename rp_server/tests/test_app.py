from __future__ import annotations

from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rp_server.app import create_app  # noqa: E402
from rp_server.config import RPSettings  # noqa: E402
from rp_server.database import Database  # noqa: E402
from rp_server.services import ensure_user, get_user, store_credential  # noqa: E402


def make_settings(tmp_path: Path) -> RPSettings:
    return RPSettings(database_url=f"sqlite:///{tmp_path / 'rp.db'}")


def test_register_options_does_not_create_user(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    app = create_app(settings)

    response = app.test_client().post(
        "/register/options",
        json={"username": "alice", "display_name": "Alice"},
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["success"] is True
    assert payload["data"]["user"]["name"] == "alice"
    assert payload["data"]["user"]["id"]

    with Database(settings).session() as session:
        assert get_user(session, "alice") is None


def test_register_options_offers_ml_dsa_then_fn_dsa_in_preference_order(
    tmp_path: Path,
) -> None:
    """Day 3 T1：預設設定下，/register/options 的 pubKeyCredParams 剛好依序宣告五個演算法。

    依據：workflow.md F03 驗收標準（pubKeyCredParams 包含 -54/-55）；D6（Decision Log 第 47 號）
    規定順序為 ML-DSA 在前、FN-DSA 在後；WebAuthn §5.4 規定 pubKeyCredParams 依 RP 偏好由高到低排列，
    authenticator 會挑第一個自己支援的，所以順序本身就是 RP 對外表達的偏好，必須完全相同。
    """
    settings = make_settings(tmp_path)
    app = create_app(settings)

    response = app.test_client().post(
        "/register/options",
        json={"username": "alice", "display_name": "Alice"},
    )

    assert response.status_code == 200
    params = response.get_json()["data"]["pubKeyCredParams"]
    # 每一筆都是 {"type": "public-key", "alg": COSE 編號}：ML-DSA-65、ML-DSA-44、ML-DSA-87、
    # FN-DSA-512（暫定 -54）、FN-DSA-1024（暫定 -55）
    assert params == [
        {"type": "public-key", "alg": -49},
        {"type": "public-key", "alg": -48},
        {"type": "public-key", "alg": -50},
        {"type": "public-key", "alg": -54},
        {"type": "public-key", "alg": -55},
    ]


def test_authenticate_options_rejects_unknown_user_without_creating_record(
    tmp_path: Path,
) -> None:
    settings = make_settings(tmp_path)
    app = create_app(settings)

    response = app.test_client().post(
        "/authenticate/options",
        json={"username": "missing"},
    )

    assert response.status_code == 400
    payload = response.get_json()
    assert payload["success"] is False
    assert payload["message"] == "Unknown user"

    with Database(settings).session() as session:
        assert get_user(session, "missing") is None


def test_authenticate_options_rejects_user_without_credentials(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    app = create_app(settings)
    db = Database(settings)
    with db.session() as session:
        ensure_user(session, "orphan", "Orphan", user_handle="orphan-handle")

    response = app.test_client().post(
        "/authenticate/options",
        json={"username": "orphan"},
    )

    assert response.status_code == 400
    payload = response.get_json()
    assert payload["success"] is False
    assert payload["message"] == "No credential registered"


def test_authenticate_options_returns_existing_user_credentials(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    app = create_app(settings)
    db = Database(settings)
    with db.session() as session:
        user = ensure_user(session, "alice", "Alice", user_handle="alice-handle")
        store_credential(session, user, "credential-id", "public-key", -48)

    response = app.test_client().post(
        "/authenticate/options",
        json={"username": "alice"},
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["success"] is True
    assert payload["data"]["allowCredentials"] == [
        {"id": "credential-id", "type": "public-key", "transports": ["internal"]}
    ]


# 在子行程執行的程式：在 import rp_server 之前，先把 sqlalchemy.create_engine 換成替身，
# 記下每次被要求連線的資料庫網址，實際只給一個記憶體資料庫（sqlite://），不碰任何檔案；
# 再 import rp_server.app，最後印出被要求連線的網址數量。
# 必須在 import rp_server 之前替換：rp_server/__init__.py 會 import .app，
# 所以 import 套件裡任何一個模組都會先執行 app.py；database.py 用
# from sqlalchemy import create_engine 取得函式，替換要早於這一行才有效。
# 用替身而不是真的連線：實作前（紅燈）真的連線會開啟 rp_server/data/rp.db，也就是使用者的資料檔。
_IMPORT_PROBE = """
import sqlalchemy

real_create_engine = sqlalchemy.create_engine
requested_urls = []


def recording_create_engine(url, *args, **kwargs):
    requested_urls.append(str(url))
    return real_create_engine("sqlite://", *args, **kwargs)


sqlalchemy.create_engine = recording_create_engine
import rp_server.app  # noqa: E402,F401

print(len(requested_urls))
"""


def test_importing_app_module_does_not_open_database() -> None:
    """Day 12 T3：只 import rp_server.app，不應該連線到任何資料庫（不開啟任何 rp.db）。

    為什麼：模組層的 app = create_app() 會在 import 時用預設設定開啟 rp_server/data/rp.db 並建表，
    所以任何 import 這個模組的測試或工具都會碰到使用者的資料檔（day-05.md 審查待辦；
    CLAUDE.md「不動使用者的資料檔」）。app 應該只在真的要啟動伺服器時才建立。
    在子行程執行：同一個 pytest 程序裡，其他測試早就 import 過 rp_server.app，無法重新觀察。
    輸出：子行程印出被要求連線的資料庫網址數量，預期為 0。
    """
    result = subprocess.run(
        [sys.executable, "-c", _IMPORT_PROBE],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )

    assert result.stdout.strip().splitlines()[-1] == "0"
