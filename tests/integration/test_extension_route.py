"""Extension 路線的整合測試：真的 Extension authenticator（WASM）↔ 真的 RP，完整註冊、登入（Day 10 T2–T4）。

Extension 路線實際執行時，資料經過「RP → 前端 → injected.js → content.js → background → … → RP」。
這裡把「前端 + injected／content + bridge-handler」換成 pytest 與一支 bun 驅動腳本，其餘都是真的：
- RP：create_app() 的 Flask test client，走真的 /register/*、/authenticate/* 路由與 DB；
- Extension authenticator：真的 PQAuthenticator，簽章器是載入進 git 的 pq_bridge.wasm 的 LiboqsWasmBridge
  （extension/scripts/extension-flow.ts；CLAUDE.md「真實密碼學」）。chrome.storage 用 test-utils 的 mock，
  在同一個 bun 程序內保留狀態，所以登入時找得到註冊時存下的私鑰。

替身做的事（和真的路線一樣的轉換，依據 Day 9 手動端到端走過的路線）：
1. 前端：只在 RP 的清單裡把目標演算法移到第一個（沿用 Python 路線整合測試的 _move_to_front）；
   user.id（RP 的 user handle，21 個英數字）由前端的 binaryStringToBuffer() 以 UTF-8 轉成 bytes
   （21 個字元不是合法的 hex 或 base64url），injected.js 再轉成 base64url，所以 Extension 收到 base64url(UTF-8(handle))；
2. injected.js：payload 的 origin 是頁面網址 http://localhost:3000；challenge 等欄位保持 base64url；
3. 前端把 Extension 回傳的 credential 原樣（base64url 欄位）送給 RP。

不在範圍：injected／content 的 postMessage、bridge-handler 的 sender 檢查（Day 8 單元測試、Day 9 手動端到端）；
使用者驗證用 uvMode = soft-auto，不跳出 Windows Hello（CLAUDE.md「環境注意事項」）。
所以這裡通過，不代表 Chrome 裡的完整流程一定通過（Day 10 對齊紀錄 Q1）。
"""

from __future__ import annotations

import base64
import json
import queue
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import IO, Iterator, Optional

import pytest

from test_python_route import (
    ALL_ALGORITHMS,
    CASE_IDS,
    ORIGIN,
    _b64url_decode,
    _credentials_of,
    _move_to_front,
)

ROOT = Path(__file__).resolve().parents[2]
DRIVER_SCRIPT = ROOT / "extension" / "scripts" / "extension-flow.ts"

# 單一指令最多等多久（秒）：WASM 產生 ML-DSA-87／Falcon-1024 金鑰在本機不到 1 秒，
# 120 秒只是防止 bun 卡住時整個 CI job 一直等到逾時，卡住就讓這個測試失敗
REPLY_TIMEOUT_SECONDS = 120


class ExtensionDriver:
    """透過 stdin／stdout（一行一個 JSON）驅動 bun 子程序裡真的 Extension authenticator。

    做什麼：send() 寫入一個指令、讀回一行結果；指令格式見 extension/scripts/extension-flow.ts。
    為什麼用常駐子程序：chrome.storage mock 只存在記憶體，註冊與登入必須在同一個程序裡。
    為什麼用背景執行緒讀 stdout：Windows 的管線不支援 select，readline() 本身沒有逾時；
    改由執行緒把每一行放進 queue，send() 用 queue.get(timeout=…)，bun 卡住時測試會失敗而不是一直等。
    """

    def __init__(self, process: subprocess.Popen, stderr_log: IO[str]) -> None:
        """輸入：已啟動的 bun 子程序（stdin／stdout 為文字管線）、收集它 stderr 的暫存檔（失敗時附在訊息裡）。"""
        self._process = process
        self._stderr_log = stderr_log
        self._lines: "queue.Queue[Optional[str]]" = queue.Queue()
        threading.Thread(target=self._pump_stdout, daemon=True).start()

    def _pump_stdout(self) -> None:
        """背景執行緒：逐行讀 bun 的 stdout 放進 queue；子程序結束（讀到 EOF）時放入 None 當結束記號。"""
        assert self._process.stdout is not None
        for line in self._process.stdout:
            self._lines.put(line)
        self._lines.put(None)

    def _stderr_text(self) -> str:
        """回傳 bun 到目前為止寫到 stderr 的內容，讓失敗訊息看得出 bun 端的錯誤原因。"""
        self._stderr_log.flush()
        self._stderr_log.seek(0)
        return self._stderr_log.read()

    def send(self, command: dict) -> dict:
        """送出一個指令並回傳腳本回應的 result。

        輸入：指令 dict（op 與 payload）。輸出：腳本回應的 result 欄位。
        以下情況直接讓測試失敗並附上 bun 的 stderr：逾時沒有回應、子程序提前結束、腳本回報 ok = false。
        """
        assert self._process.stdin is not None
        self._process.stdin.write(json.dumps(command) + "\n")
        self._process.stdin.flush()
        try:
            line = self._lines.get(timeout=REPLY_TIMEOUT_SECONDS)
        except queue.Empty:
            pytest.fail(f"extension driver timed out; stderr:\n{self._stderr_text()}")
        assert line is not None, (
            f"extension driver exited unexpectedly; stderr:\n{self._stderr_text()}"
        )
        reply = json.loads(line)
        assert reply["ok"] is True, f"extension driver error: {reply}"
        return reply["result"]


@pytest.fixture
def extension() -> Iterator[ExtensionDriver]:
    """啟動一個全新的 bun 驅動腳本（每個測試各自一份 chrome.storage），測試結束後關閉。

    找不到 bun 時直接失敗而不是跳過，和 test_wasm_cross_verify.py 相同（CI 的 Python 工作已安裝 bun）。
    stderr 寫進暫存檔而不是管線：沒人讀的管線緩衝區塞滿時，bun 會卡在寫入。
    關閉時先關 stdin（腳本讀到 EOF 會自行結束），60 秒內沒結束就強制終止，不留背景程序。
    """
    bun = shutil.which("bun")
    assert bun is not None, "bun is required to run the extension driver"
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as stderr_log:
        process = subprocess.Popen(
            [bun, str(DRIVER_SCRIPT)],
            cwd=ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=stderr_log,
            text=True,
            encoding="utf-8",
        )
        try:
            yield ExtensionDriver(process, stderr_log)
        finally:
            assert process.stdin is not None and process.stdout is not None
            try:
                process.stdin.close()
            except OSError:
                # bun 已經結束時關閉管線可能失敗；接下來的 wait 仍會回收子程序
                pass
            try:
                process.wait(timeout=60)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            process.stdout.close()


def _b64url(data: bytes) -> str:
    """把 bytes 轉成不補「=」的 base64url 字串（injected.js 的 toBase64Url 格式）。"""
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _register(client, extension: ExtensionDriver, username: str, alg: int) -> tuple:
    """走一次 Extension 路線的完整註冊：/register/options → makeCredential → /register/verify。

    輸入：RP 的 test client、Extension 驅動器、使用者名稱、要讓 Extension 選到的演算法。
    輸出：(/register/verify 的 HTTP 回應, Extension 回傳的 credential)。
    """
    options_response = client.post(
        "/register/options", json={"username": username, "display_name": username}
    )
    assert options_response.status_code == 200
    options = options_response.get_json()["data"]
    # 前端：只在 RP 的清單裡調整順序；user.id 以 UTF-8 轉 bytes，injected.js 再轉 base64url
    options["pubKeyCredParams"] = _move_to_front(options["pubKeyCredParams"], alg)
    options["user"] = {
        **options["user"],
        "id": _b64url(options["user"]["id"].encode("utf-8")),
    }
    credential = extension.send(
        {"op": "create", "payload": {"origin": ORIGIN, "publicKey": options}}
    )
    verify_response = client.post(
        "/register/verify", json={"username": username, "credential": credential}
    )
    return verify_response, credential


def _assertion(client, extension: ExtensionDriver, username: str) -> dict:
    """向 RP 取登入參數，交給 Extension 的 getAssertion，回傳 Extension 產生的 assertion。"""
    options_response = client.post("/authenticate/options", json={"username": username})
    assert options_response.status_code == 200
    request_options = options_response.get_json()["data"]
    return extension.send(
        {"op": "get", "payload": {"origin": ORIGIN, "publicKey": request_options}}
    )


@pytest.mark.parametrize(("alg", "pk_len"), ALL_ALGORITHMS, ids=CASE_IDS)
def test_extension_registration_is_stored_by_rp(
    make_rp, extension, alg, pk_len
) -> None:
    """T2：Extension（真的 WASM）對五個演算法各註冊一次，RP 接受並存下正確的演算法與公鑰；
    Extension 的 chrome.storage 也存下同一個演算法與公鑰。

    依據：workflow.md F14（註冊後保存 algorithm=-54/-55，storage 與 DB 都要）、F17；WebAuthn §7.1；
    FIPS 204 Table 2（ML-DSA 公鑰 1312／1952／2592 bytes）、Falcon v1.2 第 3.11 節（897／1793 bytes）。
    """
    client, settings = make_rp()
    username = f"ext{abs(alg)}"

    response, credential = _register(client, extension, username, alg)

    assert response.status_code == 200, response.get_json()
    assert response.get_json()["success"] is True
    stored = _credentials_of(settings, username)
    assert len(stored) == 1
    credential_id, algorithm, public_key, _ = stored[0]
    assert credential_id == credential["id"]
    # RP 的 DB：algorithm 欄位就是 Extension 選的演算法，公鑰長度符合規格
    assert algorithm == alg
    assert len(_b64url_decode(public_key)) == pk_len

    # Extension 的 chrome.storage：同一張憑證、同一個演算法、同一把公鑰
    records = extension.send({"op": "credentials"})
    assert [
        (record["credentialId"], record["algorithm"], record["publicKey"])
        for record in records
    ] == [(credential_id, alg, public_key)]


@pytest.mark.parametrize(("alg", "pk_len"), ALL_ALGORITHMS, ids=CASE_IDS)
def test_extension_login_after_registration_is_verified_by_rp(
    make_rp, extension, alg, pk_len
) -> None:
    """T3：接著 T2 的註冊，Extension 產生完整 assertion，RP 用 DB 的公鑰驗章成功，signCount 從 0 變成 1。

    依據：workflow.md F15、F17；WebAuthn §7.2（RP 對 authenticatorData ‖ SHA-256(clientDataJSON) 驗章）、
    §6.1.1（signCount 每次使用遞增；Extension 每次登入加 1，authenticator.ts 的 getAssertion）。
    """
    client, settings = make_rp()
    username = f"ext{abs(alg)}"
    register_response, _ = _register(client, extension, username, alg)
    assert register_response.status_code == 200, register_response.get_json()
    assert _credentials_of(settings, username)[0][3] == 0

    assertion = _assertion(client, extension, username)
    verify_response = client.post(
        "/authenticate/verify", json={"username": username, "credential": assertion}
    )

    assert verify_response.status_code == 200, verify_response.get_json()
    assert verify_response.get_json()["success"] is True
    assert _credentials_of(settings, username)[0][3] == 1


@pytest.mark.parametrize("alg", [-54, -55], ids=["d-FN-DSA-512", "e-FN-DSA-1024"])
def test_rp_rejects_tampered_extension_fn_dsa_signature(
    make_rp, extension, alg
) -> None:
    """T4：Extension 產生的 FN-DSA 簽章，最後一個 byte 翻轉後送給 RP，RP 回 400 Invalid signature，
    DB 的 signCount 不變（仍為 0）。

    依據：WebAuthn §7.2（簽章驗證失敗必須拒絕，且不更新任何狀態）；錯誤訊息沿用 RP 既有行為
    （rp_server/tests/test_authentication_verify.py 的 T2）。
    """
    client, settings = make_rp()
    username = f"ext{abs(alg)}"
    register_response, _ = _register(client, extension, username, alg)
    assert register_response.status_code == 200, register_response.get_json()

    assertion = _assertion(client, extension, username)
    signature = _b64url_decode(assertion["response"]["signature"])
    assertion["response"]["signature"] = _b64url(
        signature[:-1] + bytes([signature[-1] ^ 0x01])
    )
    verify_response = client.post(
        "/authenticate/verify", json={"username": username, "credential": assertion}
    )

    assert verify_response.status_code == 400
    assert verify_response.get_json()["message"] == "Invalid signature"
    assert _credentials_of(settings, username)[0][3] == 0
