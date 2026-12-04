# Day 10：F13–F16 測試補強

| 項目 | 內容 |
|---|---|
| 日期 | 2026-12-03（計畫原訂 11/25，已順延） |
| 分支 | `day-10`（從 `origin/main` a1283dd 開出） |
| 狀態 | 已合併：PR #12 於 2026-12-03 通過 CI 並合併 |

---

## 開工

### 開工前補記

- Day 9 的 PR #11 已於 12/2 合併。
- 計畫書 Day 10 第一項「官方 KAT 測試納入專案（只存雜湊值）」的 WASM 那一半已在 Day 7 完成（`tests/kat/falcon-round3-kat.json`、`tests/kat/wasm-falcon-kat.test.ts`），今天只剩 Python 路線使用的 native liboqs。

### 今日目標

讓 `workflow.md` F13–F16 的每一條驗收標準，在 Python 與 Extension 兩條路線上都有對應的自動化測試（`FN-DSA-PLAN.md:147` 的完成標準），並讓兩份 liboqs（native 與 WASM）都對過官方 KAT。

### 架構背景

#### 1. 現有測試的對照表（12/3 盤點）

| 驗收標準 | Python 路線（native liboqs 0.14.0） | Extension 路線（WASM，liboqs 33815beb） |
|---|---|---|
| F13 選擇：`[-54]`、`[-55]`、`[-7,-54]`、不支援時拒絕 | ✅ `authenticator/tests/test_algorithm_selection.py` 案例 a–e 與拒絕 | ✅ `extension/src/background/authenticator.test.ts:267` 案例 a–d、`:195` |
| F14 註冊：`credentialPublicKey[3]`、保存 `algorithm=-54/-55` | ✅ `test_fn_dsa_flow.py`、`tests/integration/test_python_route.py` T1 查 DB | ⚠️ COSE_Key bytes 有測（假簽章器）；**真的 WASM 金鑰經 RP `/register/verify` 寫進 DB，只有 Day 9 手動端到端** |
| F15 登入：FN-DSA assertion 可被公鑰驗章 | ✅ `test_python_route.py` T2（signCount 0→1） | ⚠️ `tests/integration/test_wasm_cross_verify.py` 只驗**裸簽章**（固定 69 bytes 訊息）；**Extension 組出的完整 assertion 沒有交給 RP 驗過** |
| F16 負向：RP 沒宣告就不可選 FN-DSA | ✅ 案例 (d) `[-49,-48,-50]` | ✅ `authenticator.test.ts:325`（預設設成 -54 時，Day 6 T5） |
| 負向補強：FN-DSA 簽章或 authData 被竄改 | ⚠️ RP 只有「竄改 clientDataJSON」（`test_authentication_verify.py:120`），沒有針對 FN-DSA 簽章、authData | ⚠️ 只在 oqs 層翻轉裸簽章（cross-verify T5） |
| 官方 KAT | ❌ native liboqs 沒有對 KAT | ✅ Day 7 T6，各 100 筆逐 byte 一致 |

> 12/3 介紹時我原本把「Extension F16」也列成缺口，回頭查才發現 Day 6 T5 已經測過，已從清單移除。

#### 2. 為什麼 native liboqs 也要對 KAT

Python authenticator 與 RP 用的是 liboqs-python 載入的 native liboqs 0.14.0（`C:\Users\user\_oqs`，CI 上是 `~/_oqs`），和 Extension 的 WASM 是兩份分別編譯的程式。Day 7 的 cross-verify 只證明兩份「互相驗得過」，若兩份一起錯（例如同一個上游 bug），互驗抓不到；KAT 的答案來自 Falcon 原作者的參考實作，才是外部依據（CLAUDE.md「KAT」）。

做法和 WASM 版完全相同，只是亂數來源換成 native：
- liboqs 0.14.0 的 `oqs.dll` 有匯出 `OQS_randombytes_custom_algorithm`（12/3 用 `objdump -p` 確認），可以用 ctypes 把 liboqs 的亂數換成我們的 NIST CTR-DRBG。
- NIST CTR-DRBG 要用 AES-256。Python 標準庫沒有 AES，打算用 `cryptography`（見「待你決定」第 1 點）。
- 測完一定要切回 `OQS_randombytes_switch_algorithm("system")`，不然後面的測試會拿到可預測的金鑰。

#### 3. Extension 路線怎麼自動化跑完整流程

和 Python 路線的整合測試同樣的思路：把「瀏覽器 + 前端」換成幾行程式，其餘都是真的。

```
pytest（扮演前端）
  │ ① POST /register/options（真的 RP，Flask test client）
  │ ② 把 options 寫給 bun 子程序（一行 JSON）
  ▼
bun 驅動腳本（新增 extension/scripts/extension-flow.ts）
  真的 PQAuthenticator + 真的 LiboqsWasmSigner（進 git 的 pq_bridge.wasm）
  chrome.storage 用 test-utils 的 mock（同一個程序內保留狀態，所以登入找得到註冊時的私鑰）
  │ ③ 回傳 Extension 產生的 credential（一行 JSON）
  ▼
pytest：④ 轉成 RP 要的格式 → POST /register/verify → 查 DB → 再走一次登入
```

和真實路線不同的地方：`injected.js`／`content.js`／`bridge-handler.ts` 的 sender 檢查不在範圍（已由 Day 8 單元測試與 Day 9 手動端到端覆蓋）；`uvMode` 用 `soft-auto`，不呼叫 Windows Hello（CLAUDE.md「自動化測試一律不跳 Windows Hello」）。

### 預計修改

| 檔案 | 改什麼 | 目的 |
|---|---|---|
| `tests/kat/nist_drbg.py`（新增） | NIST CTR-DRBG（AES-256，無 derivation function），照 `tests/kat/nist-drbg.ts` 的 Python 版 | 給 native KAT 用的亂數 |
| `tests/kat/test_native_falcon_kat.py`（新增） | T1 | native liboqs 對官方 KAT |
| `extension/scripts/extension-flow.ts`（新增） | 一行一個 JSON 指令的驅動腳本：`create`／`get` | 讓 pytest 驅動真的 Extension authenticator |
| `tests/integration/test_extension_route.py`（新增） | T2–T4 | Extension 路線 F14、F15 與竄改簽章 |
| `rp_server/tests/test_authentication_verify.py` | T5 | RP 拒絕被竄改的 FN-DSA assertion |
| `codex/FN-DSA-PLAN.md`、`codex/PROTOCOL-GUIDE.html` | 勾選、補名詞（CTR-DRBG 若尚未收錄） | 文件同步 |

不改任何產品程式（`authenticator/`、`rp_server/` 的非測試檔、`extension/src/` 的非測試檔）。若測試抓到產品 bug，先停下來回報。

### 測試案例（已核准）

| # | 情境 | 預期結果 | 依據 |
|---|---|---|---|
| T1 | native liboqs（liboqs-python）的 Falcon-512、Falcon-1024，用 NIST DRBG 取代亂數，照 `PQCgenKAT_sign.c` 流程各產生 100 筆 | (a) 100 筆的 seed／mlen／msg 雜湊都等於官方（證明 Python DRBG 正確）；(b) 每筆完整 8 行（含 pk、sk、sm）雜湊都等於官方；(c) 組出的整份 .rsp 的 SHA-256 等於官方檔案 | Falcon-Round3.zip 官方 KAT（雜湊表 `tests/kat/falcon-round3-kat.json`，Day 7 由官方 zip 算出）；CLAUDE.md「KAT」 |
| T1d | T1 跑完後，用同一個演算法連續產生兩把金鑰 | 兩把公鑰不同（亂數已切回系統來源） | liboqs `rand.h`：預設為 `OQS_randombytes_system`；避免測試汙染 |
| T2 | Extension 路線註冊：RP options → 真的 WASM 的 `makeCredential` → `/register/verify`，五種演算法各一次（-48、-49、-50、-54、-55） | `/register/verify` 回 200；DB 該憑證的 `algorithm` 等於該編號；公鑰長度為 1312／1952／2592／897／1793；Extension 的 chrome.storage 也保存同一個 algorithm | workflow.md F14、F17；FIPS 204 Table 2；Falcon v1.2 §3.11 |
| T3 | 接著 T2，同一個使用者登入：`/authenticate/options` → `getAssertion` → `/authenticate/verify` | 回 200；DB 的 signCount 從 0 變成 1 | workflow.md F15；WebAuthn §7.2（RP 對 authData ‖ SHA-256(clientDataJSON) 驗章）、§6.1.1（signCount 遞增） |
| T4 | 接著 T2，FN-DSA（-54、-55）登入時，把 Extension 回傳的簽章最後一個 byte 翻轉再送給 RP | 回 400，訊息 `Invalid signature`；DB 的 signCount 仍為 0 | WebAuthn §7.2（簽章驗證失敗必須拒絕）；RP 現有的錯誤訊息（`test_authentication_verify.py:141`） |
| T5 | RP 單元測試，-54、-55 用真的 liboqs 簽好合法 assertion 後：(a) 翻轉簽章一個 bit；(b) 簽章不動，改掉 authData 的 signCount | 兩者都回 400，訊息 `Invalid signature` | WebAuthn §7.2（簽章涵蓋整份 authData，改任何一個 byte 都要驗不過） |

#### 關於紅燈

今天是「替已存在的行為補測試」，產品程式本來就應該是對的，所以紅燈的來源是：
- T1：`nist_drbg.py` 還沒寫 → ImportError；
- T2–T4：`extension-flow.ts` 還沒寫 → 子程序找不到檔案；
- T5：先寫測試，跑一次。若直接綠燈就照實記錄「既有行為已正確」。

因此主要防線是**破壞檢查**，預計做：
- T1：把 sm 的 NIST 標頭 0x29 改成 0x30 → (b)(c) 要失敗；把 DRBG 的計數器改成不遞增 → (a) 要失敗。
- T1d：拿掉「切回 system」那一行 → 要失敗。
- T3：把 RP 寫回的 signCount 改成不更新（暫時改測試的預期之外的產品程式一行，確認後立刻還原）→ 要失敗。
- T4／T5：暫時讓 RP 的驗章永遠回傳成功 → 要失敗。

### 待你決定（已決定，見對齊紀錄）

1. **AES 的來源**：NIST DRBG 需要 AES-256。`cryptography` 46.0.3 已經因為 `fido2` 而在 `uv.lock` 裡，不會下載新套件。我建議在 `pyproject.toml` 的 dev 群組**明列** `cryptography`（版本範圍對應鎖檔，不升級），避免哪天 fido2 拿掉它時 KAT 突然壞掉。這算「新增依賴」，需要你同意。
2. **T2 要不要五種演算法都跑**：F14 只要求 FN-DSA，但多跑 ML-DSA 三種成本很低，也能和 Python 路線的 T1 對稱。我建議五種都跑。
3. **T1 跑多久**：WASM 版 KAT 在本機約數十秒；native 應該更快，CI 不需要另外調整逾時。若實際超過 2 分鐘再回報。

### 待辦清單（中途發現、今天不處理）

1. **liboqs-python 0.14.1 已從 PyPI 索引下架**（12/3 發現）：`https://pypi.org/simple/liboqs-python/` 只剩 0.16.0.x，`/pypi/liboqs-python/0.14.1/json` 回 404。鎖檔記錄的 wheel 網址（files.pythonhosted.org）仍可下載，所以 `uv sync --locked` 與 CI 目前不受影響；但任何會重新解析的指令（`uv lock`、`uv add`）都會把它升到 0.16.0.2。今天加 `cryptography` 時就遇到，改為手動編輯鎖檔。是否升級 liboqs-python／liboqs 需要使用者決定（CLAUDE.md「新增或升級任何依賴套件之前要先問」）。
2. **RP 不檢查 signCount 是否遞增**：`rp_server/services.py:233` 的註解已註明「尚未檢查是否遞增」。T5 (b) 的設計已避開它（2 > 0），但複製偵測（WebAuthn §6.1.1、§7.2 第 21 步）仍未實作，建議列入 Day 11 的安全 backlog。

3. **Day 5 審查留給 Day 10 的 4 項待辦沒有處理**（`day-05.md:164–167`）：開工時只對照計畫書，漏看 Day 5 待辦清單，PR #12 開出後才發現。12/3 告知使用者，使用者決定移到 Day 11（已加進 `FN-DSA-PLAN.md` Day 11）。

### 對齊紀錄

12/3 介紹後的確認問答：

| 問題 | 使用者回答 | 落差與補充 |
|---|---|---|
| Q1：T2 的 bun 驅動腳本取代了哪些、保留了哪些？通過能否保證 Chrome 裡的完整流程也會過？ | （回覆的「可以」實際是對「待你決定」第 1 點的回答） | 補圖說明：前端、injected／content、sender 檢查由 pytest + bun 替身取代；authenticator、WASM、RP 是真的。所以 T2 不能保證 Chrome 完整流程，替身那幾段仍靠 Day 8 單元測試與最後回歸的手動端到端 |
| Q2：WASM 已對過 KAT，為什麼 native 還要對？cross-verify 為什麼不夠？ | 因為兩者是不同的 code | 方向對；補充：cross-verify 是兩份同源的 liboqs 互對，上游 bug 會兩邊錯得一樣；KAT 的答案來自 Falcon 參考實作，是外部依據 |
| Q3：T4 與 T5 的差別？ | 才不會受到中間人攻擊而不自知 | 這是「為什麼要拒絕」；補充差別：T4 是 Extension WASM 產生的簽章被改，T5 是 native 簽章，且 (b) 簽章不動只改 authData（例如攻擊者改 signCount） |

決定與核准（12/3，使用者看過補充說明後回覆）：
- 待你決定 1：同意在 `pyproject.toml` dev 群組明列 `cryptography`（不升級，對應鎖檔 46.0.3）。
- 待你決定 2：T2 五種演算法都跑。
- 測試案例 T1–T5（含 T1d）核准。

---

## 完工

### 修改紀錄

| 檔案:行號 | 改了什麼 | 目的 | commit |
|---|---|---|---|
| `codex/worklog/day-10.md` | 開工段落、測試案例、對齊紀錄 | 測試案例先於實作定案 | `ac9cece` |
| `pyproject.toml:24–25`、`uv.lock:641`、`uv.lock:665` | dev 群組明列 `cryptography>=46.0.3`；鎖檔手動加兩行（見待辦 1） | NIST DRBG 需要 AES-256，不依賴 fido2 間接帶入 | `b9d3932` |
| `tests/kat/nist_drbg.py:1–85`（新增） | NIST AES-256 CTR-DRBG 的 Python 版（對應 rng.c 與 `nist-drbg.ts`） | native KAT 的決定性亂數 | `1e4d8ff` |
| `tests/kat/test_native_falcon_kat.py:1–197`（新增） | `nist_kat_randomness()` 用 ctypes 把 `OQS_randombytes` 換成 DRBG 並在結束時切回 system；T1（Falcon-512／1024 各 100 筆）、T1d | native liboqs 對官方 KAT；確認不汙染其他測試 | `1e4d8ff` |
| `pyproject.toml:35` | tests/kat 的說明改為「bun 與 pytest 都有」 | 註解與現況一致 | `1e4d8ff` |
| `rp_server/tests/test_authentication_verify.py:218–288` | `_flip_last_signature_bit`、`_bump_sign_count`、T5（2 種竄改 × 2 種 FN-DSA，含合法對照組） | RP 拒絕被竄改的 FN-DSA assertion | `39f3f9b` |
| `extension/scripts/extension-flow.ts:1–112`（新增） | 常駐 bun 腳本：stdin／stdout 一行一個 JSON，`create`／`get`／`credentials`；真的 PQAuthenticator + 從檔案載入的 pq_bridge.wasm + chrome.storage mock | 讓 pytest 驅動真的 Extension authenticator | `71327a4` |
| `extension/tsconfig.json:17` | include 加入 `scripts/extension-flow.ts` | 型別檢查涵蓋新腳本（比照 `wasm-sign-vectors.ts`） | `71327a4` |
| `tests/integration/test_extension_route.py:1–265`（新增） | `ExtensionDriver`（背景執行緒讀 stdout、單一指令逾時 120 秒、stderr 寫入暫存檔、關閉時逾時就強制終止；後三項依獨立審查於 `16f91a5` 補上）、T2（五種演算法註冊，DB 與 chrome.storage）、T3（登入 signCount 0→1）、T4（FN-DSA 簽章翻轉被拒、signCount 不變） | Extension 路線 F14、F15 自動化 | `71327a4` |
| `codex/FN-DSA-PLAN.md:143–147`、`codex/PROTOCOL-GUIDE.html:1212`、`:1379`、`:1478` | 勾選 Day 10、結果；導覽的 KAT 現況、測試數量與 Day 10 摘要、DRBG 名詞補 Python 版 | 文件同步 | 完工 commit |
| `tests/integration/test_extension_route.py`、`extension/scripts/extension-flow.ts`、`tests/kat/test_native_falcon_kat.py` | 依獨立審查建議 1、3：驅動器的逾時與資源回收、補齊註解 | 避免 bun 卡住時 CI 一直等；符合註解守則 | `16f91a5` |

今天沒有修改任何產品程式（`authenticator/`、`rp_server/`、`extension/src/` 的非測試檔）。

### 紅燈 → 綠燈

| 測試 | 紅燈（實作前） | 綠燈 |
|---|---|---|
| T1、T1d | `ModuleNotFoundError: No module named 'nist_drbg'`（收集階段失敗） | 3 passed（約 2 秒）：native liboqs 0.14.0 的 Falcon-512／1024 各 100 筆與官方 KAT 逐 byte 一致 |
| T5 | 寫完直接綠燈（4 passed）：如開工文件所預期，RP 既有行為已正確，防線靠破壞檢查 | 同左 |
| T2–T4 | 驅動腳本不存在，bun 立即結束，寫入 stdin 時 `OSError: [Errno 22] Invalid argument` | 12 passed |

### 破壞檢查（每項都在改壞後確認失敗，再還原並確認回到綠燈）

| 改壞的地方 | 結果 |
|---|---|
| T1：sm 的 NIST 標頭改成 `nist_header + 7` | 2 failed：(b) 100 筆全部不同；(a) 仍通過，符合「(a) 只驗 DRBG」的設計 |
| T1：DRBG `_increment_v` 改成不遞增 | 2 failed：(a) seed／msg 雜湊第一筆就不同 |
| T1d：拿掉切回 `system` | 1 failed，失敗方式是 `OSError`（liboqs 呼叫到已被回收的 ctypes callback，存取違規）。不是預期的「兩把金鑰相同」斷言，但證明沒切回去時後續產生金鑰會出錯，這一行是必要的 |
| T5、T4：RP `services.py:228` 驗章改成 `True or …` | T5 4 failed；T4 2 failed |
| T3：RP `services.py:235` 不寫回 signCount | 5 failed |
| T2：Extension `authenticator.ts` 存進 storage 的 `algorithm` 寫死 -48 | 8 failed、2 passed（-k 同時選到登入測試；通過的 2 個正是 -48 本身） |

### 必跑清單

每次 commit 前都跑完並全部通過。最後一次（`16f91a5` 前）：pytest 127 passed、ruff check／format 通過、Extension 71 個與 typecheck 通過、前端 10 個與 lint、tsc 通過、WASM KAT 2 個通過。

### 獨立審查

12/3，交給沒看過實作過程的子代理，範圍 `origin/main..71327a4` 加上未 commit 的完工段落與文件。審查者實際執行 T1–T5 相關測試（28 個通過），並以 `pytest --collect-only` 確認共 127 個。

- **必須修正**：無。
- **確認無誤**：T1 (a)(b)(c)、T1d、T2–T5 都對應核准的預期結果，預期值來自官方 KAT 雜湊表、FIPS 204、Falcon v1.2、WebAuthn；DRBG callback 出錯時不會造成假陽性；bun 子程序失敗時測試會失敗；沒有修改產品程式；依賴只新增 `cryptography`，liboqs-python 仍是 0.14.1；完工紀錄的行號與文件數字（108→127）正確；CI（ubuntu，`BUILD_SHARED_LIBS=ON`）上 ctypes 呼叫可以成立。
- **建議與處理**：
  1. 驅動器的 `readline()` 沒有逾時、stderr 管線沒人讀可能塞滿、`wait` 逾時沒有 `kill()` → **已修正**（`16f91a5`）。修正後另做檢查：腳本路徑指到不存在的檔案時，測試仍失敗（2 failed）；`-W error::ResourceWarning` 下 12 個通過。
  2. T1d 在破壞檢查中是以 `OSError` 失敗、Linux 上可能 segfault → 已在本紀錄的破壞檢查表如實記錄，審查者同意可接受，不修改。
  3. `ExtensionDriver.__init__`、`FileWasmSigner` 兩個方法、DRBG callback `fill` 缺註解 → **已補上**（`16f91a5`）。
  4. 狀態欄與「獨立審查（待填）」不一致 → 已隨本段一併更新。
