# Day 11：憑證清單在兩條路線都能顯示，RP 刪除的憑證同步清掉

| 項目 | 內容 |
|---|---|
| 日期 | 2026-12-04 |
| 分支 | `day-11`（從 `origin/main` b545b3f 開出） |
| 狀態 | 完工：T1–T12 實作、破壞檢查、獨立審查與審查後修正、手動端到端都已完成 |

---

## 開工

### 開工前補記

- Day 10 的 PR #12 已於 12/3 合併。
- 今天的內容是 12/4 使用者在手動測試時提出的緊急需求，**插入成新的 Day 11**。原本的 Day 11（文件同步 + 安全 backlog）改成 Day 12，原本的 Day 12（回歸與收尾）改成 Day 13，`codex/FN-DSA-PLAN.md` 一併更新（使用者 12/4 選擇「插成 Day 11」）。

### 今日目標

12/4 使用者測試 Extension 路線時遇到兩個問題，demo 時會讓觀眾看不懂：

1. **Extension 路線的憑證清單永遠是空的**：註冊、登入都成功，但頁面右側顯示「0 stored」與「Authenticator bridge not connected」。
2. **RP 與 Authenticator 不同步**：在 Drizzle Studio（`drizzle/`，直接開 `rp_server/data/rp.db`）刪掉帳號或憑證之後，Authenticator 裡的私鑰還在，前端清單也照舊顯示。

今天要做到：

- 兩條路線的前端清單都讀得到 Authenticator 的憑證；
- 按 Refresh 或重新整理頁面時，RP 已經不認得的憑證，會從 Authenticator（Python 的 `authenticator/data/`、Extension 的 `chrome.storage.local`）刪除，清單顯示的是同步後的狀態。

### 架構背景

#### 1. 為什麼現在 Extension 路線看不到清單

前端的清單只有一個資料來源：`window.__pqListCredentials()`（`frontend/src/pages/index.tsx:149–152`）。

- Python 路線：`authenticator/bridge.py:245` 用 Playwright 的 `expose_binding` 掛上這個函式，讀 `authenticator/data/credential_index.json`。
- Extension 路線：`extension/src/injected/index.ts` 只改寫了 `navigator.credentials.create/get`，**沒有**提供 `__pqListCredentials`，所以前端一定走到「Authenticator bridge not connected」。

還有一個時間差：Extension 的 `content.js` 要先讀 `chrome.storage` 的設定，才把 `injected.js` 插進頁面（`content/index.ts:76–83`）。React 掛載時馬上讀清單，可能早於 `injected.js` 執行。所以 Extension 提供函式之後，還要發出「已就緒」事件，前端收到後再讀一次。

#### 2. RP 怎麼「通知」Authenticator 憑證已經不存在：WebAuthn Signal API

WebAuthn Level 3（W3C Recommendation）§5.1.10 新增了 **Signal API**，就是為了這種情況：RP 把「這張憑證我已經不認得了」告訴 Authenticator。

- §5.1.10.2 `PublicKeyCredential.signalUnknownCredential({ rpId, credentialId })`：
  1. `credentialId` 不是合法的 base64url → `TypeError`；
  2. 檢查 `rpId` 是否屬於呼叫者的 origin，不符合 → `SecurityError`（§5.1.10.1）；
  3. Authenticator 執行 unknownCredentialId 動作：找出 **rpId 相同、而且 credential ID 相同** 的憑證，把它刪除，或用 Authenticator 自己的方式隱藏。
- §5.1.10：signal 方法**不會**告訴網頁操作是否成功，Promise 一律 resolve `undefined`，避免網頁藉此探測使用者有哪些憑證。
- §5.1.10.2 的範例：使用者在 RP 的網站刪掉憑證，之後用這張憑證登入被 RP 拒絕，RP 呼叫 `signalUnknownCredential` 請 Authenticator 刪除。

我們的 Python bridge 與 Extension 都扮演「瀏覽器 + Authenticator」，所以今天的做法是：**兩條路線都攔截 `PublicKeyCredential.signalUnknownCredential`**，照 §5.1.10.2 的檢查與動作處理。Spec 允許「刪除或隱藏」，使用者 12/4 選擇「刪除」。

#### 3. 前端怎麼知道哪些憑證 RP 已經不認得

規格的流程是「登入失敗時才發 signal」。但 demo 需要「在 Drizzle 刪掉、按 Refresh 就同步」，所以新增一個 RP 端點，讓前端主動問：

```
按 Refresh / 頁面載入
  │ ① window.__pqListCredentials()          → Authenticator 的憑證清單（只取這個網站的 rpId）
  │ ② POST /credentials/status {credentialIds}   → RP 回答哪些 ID 已經不認得
  │ ③ 對每個不認得的 ID：
  │      PublicKeyCredential.signalUnknownCredential({ rpId, credentialId })
  │      → Python bridge / Extension 攔截 → 檢查 rpId → 刪掉私鑰
  │ ④ 再呼叫一次 __pqListCredentials()       → 顯示同步後的清單
  ▼
右側面板
```

**RP 怎麼判斷「認得」**：`credential` 表有這個 ID，**而且**它所屬的 `user` 也還在。SQLite 預設不檢查外鍵（`rp_server/` 沒有開啟 `PRAGMA foreign_keys`），在 Drizzle Studio 只刪 `user` 時，`credential` 那一列會變成孤兒；這種憑證已經無法登入（`/authenticate/options` 找不到使用者），應該算「不認得」。

**為什麼回答「哪些不認得」，而不是列出全部**：使用者 12/4 選擇「送 ID 清單，回傳存在與否」。RP 不會把其他人的憑證 ID 交給任何網頁；這和 §5.1.10.2 說明 signalUnknownCredential 一次只處理一張、避免把整份清單交給未登入呼叫者的考量相同。

#### 4. 和真實瀏覽器不同的地方（demo 限定）

- 真的瀏覽器**不會**讓網頁列出 Authenticator 裡的憑證；`__pqListCredentials` 是本專案為了 demo 提供的除錯函式。Extension 版只回傳「呼叫者 origin 的網域」作為 rpId 的憑證，不會把 Yubico 的憑證交給 localhost。
- `/credentials/status` 沒有登入檢查，任何人都能問某個 ID 是否存在。credential ID 是 32 bytes 亂數，猜中的機率可以忽略，但仍記錄為已知風險（待辦清單）。

### 預計修改

| 層 | 檔案 | 改什麼 |
|---|---|---|
| RP | `rp_server/app.py`、`rp_server/services.py` | 新增 `POST /credentials/status` |
| Python | `authenticator/service.py` | 新增 `signal_unknown_credential(rp_id, credential_id, origin)` |
| Python | `authenticator/bridge.py` | 注入腳本改寫 `PublicKeyCredential.signalUnknownCredential`；新增 binding `__pqSignalUnknownCredential`，origin 取自 frame 的真實網址 |
| Extension | `extension/src/types/messages.ts` | 訊息新增 `list`、`signalUnknown` 兩種 action |
| Extension | `extension/src/background/store.ts` | 新增刪除憑證的函式 |
| Extension | `extension/src/background/bridge-handler.ts` | 處理 `list`、`signalUnknown`，rpId 由 sender 的真實 origin 決定 |
| Extension | `extension/src/injected/index.ts` | 提供 `window.__pqListCredentials`、改寫 `signalUnknownCredential`、發出就緒事件 |
| 前端 | `frontend/src/lib/`（新增同步函式）、`frontend/src/pages/index.tsx` | Refresh 時執行同步流程；聽 Extension 的就緒事件；面板說明改成兩條路線都適用 |
| 文件 | `codex/FN-DSA-PLAN.md`、`codex/PROTOCOL-GUIDE.html` 第 11 章 | Day 重新編號；名詞表加「Signal API」 |

`content/index.ts` 只是轉送訊息，不需要修改（它把 `action` 原樣轉給 background）。

### 測試案例（已核准）

| # | 情境 | 預期結果 | 依據 |
|---|---|---|---|
| T1 | RP：DB 有使用者 alice 與憑證 A。`POST /credentials/status`，送 `[A, B]`（B 不存在） | 200，`unknownCredentialIds` 等於 `[B]` | 使用者 12/4 決定的端點語意 |
| T1b | 同 T1，但先刪掉 alice 的 `user` 那一列，`credential` A 留著（模擬 Drizzle Studio 只刪 user） | `unknownCredentialIds` 等於 `[A, B]` | 架構背景第 3 點：孤兒憑證已無法登入 |
| T1c | `credentialIds` 不是字串陣列、缺少欄位，或超過 100 個 | 400 | 避免一次查詢大量 ID；RP 現有的輸入檢查方式 |
| T2 | Python authenticator 存有 rpId `localhost` 的憑證 A，origin `http://localhost:3000` 送出 `signal_unknown_credential("localhost", A)` | A 被刪除：不在清單中，私鑰檔也不在 | WebAuthn §5.1.10.2 unknownCredentialId 動作 |
| T3 | 同 T2，但 rpId 傳 `demo.yubico.com` | 丟出 SecurityError，A 仍在 | §5.1.10.1（rpId 必須屬於呼叫者 origin）；專案現有規則 rpId 必須等於 origin 的網域 |
| T4 | Authenticator 同時存有 rpId `localhost` 的 A 與 rpId `demo.yubico.com` 的 Y；從 localhost 送出 `signal_unknown_credential("localhost", Y)` | 不刪任何東西，A、Y 都在 | §5.1.10.2：rpId 與 credential ID 兩個條件都要符合 |
| T5 | `credentialId` 不是合法的 base64url（例如含 `+` 或 `/`） | TypeError，不刪任何東西 | §5.1.10.2 第 1 步 |
| T6 | Python bridge：頁面在 `http://localhost:3000` 呼叫 `__pqSignalUnknownCredential`，payload 自稱 origin 是別的網站 | 交給 authenticator 的 origin 是 frame 的真實網址 | WebAuthn §5.8.1（沿用 Day 8 的原則：origin 由瀏覽器決定） |
| T7 | Extension background：`list` | 只回傳 rpId 等於 sender origin 網域的憑證（存有 localhost 的 A 與 Yubico 的 Y，從 localhost 呼叫只拿到 A） | 架構背景第 4 點 |
| T8 | Extension background：`signalUnknown`，條件同 T2–T5（合法刪除、rpId 不符、rpId 對但 ID 屬於別的 rpId、非法 base64url） | 結果同 T2–T5 | §5.1.10.1、§5.1.10.2 |
| T9 | Extension background：sender 不在可信清單時送 `list` 或 `signalUnknown` | SecurityError，不讀也不刪 | Day 8 的 sender 檢查（`trusted-origins.ts`） |
| T10 | 前端同步函式：Authenticator 有 A、B、C，RP 回答 B 不認得 | 只對 B 呼叫 `signalUnknownCredential`，rpId 是目前網域；最後顯示的是同步後重新讀到的清單 | 架構背景第 3 點的流程 |
| T11 | 前端同步函式：RP 端點失敗（例如 RP 沒開） | 不呼叫任何 signal、不刪任何東西，清單照常顯示並附上錯誤訊息 | RP 不可用時不能把所有憑證當成「不認得」而全部刪光 |
| T12 | 整合測試（真的 liboqs）：Python 路線註冊 → 在 DB 刪掉該使用者 → 執行同步流程 | Authenticator 的清單與私鑰檔都沒有這張憑證；另一位沒刪的使用者憑證仍在 | CLAUDE.md「真實密碼學」；使用者 12/4 的需求 |

**手動端到端**（由使用者執行，記錄在完工段落）：兩條路線各一次：註冊兩個帳號 → 清單顯示 2 筆 → 在 Drizzle Studio 刪掉其中一個帳號 → 按 Refresh → 清單剩 1 筆，Authenticator 的資料也只剩 1 筆。

#### 關於紅燈

T1–T11 對應的函式或端點都還不存在，預期全部紅燈（404、AttributeError、找不到匯出）。T12 依賴 T1–T5 的實作，最後才寫。

預計做的破壞檢查：
- T1b：拿掉「user 必須存在」的條件 → 要失敗；
- T4／T8：拿掉 rpId 比對，只比 credential ID → 要失敗；
- T11：RP 失敗時改成把全部當成不認得 → 要失敗。

### 待辦清單（中途發現、今天不處理）

1. **Extension `soft-auto` 模式的 UV 旗標**：`extension/src/background/authenticator.ts:346` 的 authData flags 固定是 `0x05`（UP + UV），但 `soft-auto` 模式並沒有做使用者驗證。RP 的 `userVerification` 是 `preferred`，所以不會擋下。12/4 回答使用者問題時發現。
2. **`/credentials/status` 沒有登入檢查**（今天新增）：任何網頁都能問某個 credential ID 是否存在於 RP。目前只用於本機 demo，列入安全 backlog（新的 Day 12）。
3. **Python 路線的 `__pqListCredentials` 沒有依網站過濾**（既有行為，獨立審查第 6 點）：Python bridge 把所有 rpId 的憑證交給任何頁面，只靠前端自己過濾；Extension 已限制為呼叫者網域（T7）。列入安全 backlog（新的 Day 12）。
4. **同步與註冊之間的時間差**（審查第 5 點）：authenticator 已存下私鑰、RP 的 `/register/verify` 尚未寫入 DB 的瞬間若剛好在同步，新憑證會被判定為不認得而刪除。機率很低。
5. **`CredentialStatusRequest` 沒有限制每個 ID 的長度**（審查第 7 點）：目前只限制最多 100 個 ID。
6. **注入腳本的錯誤對應沒有自動化測試**（審查第 8 點）：`bridge.py` 的 INJECT_SCRIPT 與 `extension/src/injected/index.ts` 的 `installSignalHook` 把錯誤還原成 TypeError／DOMException，目前只由手動端到端覆蓋。
7. **`extension/src/background/index.ts:56` 的註解過時**（審查第 9 點）：仍寫「create/get」，實際上 bridge 訊息已有四種 action。
8. **`onRefresh={refreshCredentials}` 會把滑鼠事件當成 mode 參數傳入**（12/4 實作時發現，既有寫法）：`frontend/src/pages/index.tsx` 的 CredentialCard 呼叫處，徽章判斷只比對字串，目前沒有影響。

### 對齊紀錄

12/4 介紹（附同步流程圖）後，使用者先回答「按 Refresh 後私鑰由誰決定刪除、有哪些把關」：

> authenticator 確定後刪除：credential ID 是合法的 base64url；rpId 屬於呼叫者的 origin；只刪 rpId 和 ID 都相符的那一張。

理解正確。接著的確認問答：

| 問題 | 使用者回答 | 落差與補充 |
|---|---|---|
| Q1：RP 沒開時按 Refresh 會怎樣？為什麼不能把全部當成不認得？ | 請 Claude 解釋 | 補充：連不上 RP 是「沒有答案」，不是「不認得」；刪私鑰無法復原，所以沒把握就不刪（T11） |
| Q2：Drizzle 只刪 `user`、留下 `credential`，Refresh 後 A 會被刪嗎？ | 請 Claude 解釋 | 補充：SQLite 沒開外鍵檢查，A 成為孤兒且已無法登入，RP 判定為不認得，所以會刪（T1b） |
| Q3：`https://evil.example` 呼叫 signalUnknownCredential 想刪 localhost 的 A，兩條路線各會怎樣？ | 請 Claude 解釋 | 補充：Python 路線 bridge 取真實 origin，rpId 不符 → SecurityError（T3、T6）；Extension 路線不會注入到該網站，即使偽造訊息也被 sender 檢查擋下（T9）；rpId 不合法時回 SecurityError 不違反「不透露是否刪除」 |

使用者看過說明後回覆「可以，開始做吧」：理解已對齊，**測試案例 T1–T12 核准**。

---

## 完工

### 修改紀錄

| 檔案:行號 | 改了什麼 | 目的 | commit |
|---|---|---|---|
| `codex/worklog/day-11.md`、`codex/FN-DSA-PLAN.md` | 開工段落、測試案例、對齊紀錄；計畫插入新的 Day 11，原 Day 11、12 順延 | 測試案例先於實作定案 | `6156d17` |
| `rp_server/schemas.py:29–38` | `CredentialStatusRequest`：`List[StrictStr]`、最多 100 個 | T1c 輸入檢查 | `8b290af` |
| `rp_server/services.py:97–127` | `find_unknown_credential_ids()`：credential JOIN user，回傳不認得的 ID | T1、T1b（孤兒憑證算不認得） | `8b290af` |
| `rp_server/app.py:11、20、28、330–362` | `POST /credentials/status`；格式錯誤回 400 | 前端同步流程第 2 步 | `8b290af` |
| `rp_server/tests/test_credentials_status.py:1–96`（新增） | T1、T1b、T1c | — | `8b290af` |
| `authenticator/service.py:8、43–64、437–494` | `SecurityError`、`InvalidCredentialIdError`、`signal_unknown_credential()`：base64url → rpId → 只刪 rpId 與 ID 都相符 | §5.1.10.2（T2–T5） | `4382891`、`a0cb267` |
| `authenticator/bridge.py:17、171–212、214、292–294、351–389` | 注入腳本改寫 `signalUnknownCredential`；binding `__pqSignalUnknownCredential`，origin 取自 frame；只回報兩種規格錯誤 | T6；審查第 3 點 | `4382891`、`a0cb267` |
| `authenticator/tests/test_signal_unknown_credential.py:1–150`（新增） | T2–T5；沒有可用 origin 時為 SecurityError | — | `4382891`、`a0cb267` |
| `authenticator/tests/test_bridge.py:48–59、110–167` | T6；內部 TypeError／ValueError 不被改標成規格錯誤 | — | `4382891`、`a0cb267` |
| `extension/src/types/messages.ts:94–135、139–140` | `list`、`signalUnknown` 兩種 action 與清單格式 | Extension 路線的訊息契約 | `064518d` |
| `extension/src/background/store.ts:106–125` | `deleteCredential(rpId, credentialId)`：兩個條件都符合才刪 | §5.1.10.2（T8） | `064518d` |
| `extension/src/background/bridge-handler.ts:1–20、51–180` | `listForOrigin()`（只列呼叫者網域）、`signalUnknown()`、`handleBridgeRequest` 分派四種 action | T7–T9 | `064518d` |
| `extension/src/injected/index.ts:8–12、195–246` | `window.__pqListCredentials`、改寫 `signalUnknownCredential`、發出 `pq-authenticator-ready` | 頁面端入口；處理 injected 比 React 晚載入 | `064518d` |
| `extension/src/background/credential-signals.test.ts:1–187`（新增） | T7–T9 | — | `064518d` |
| `frontend/src/lib/credential-sync.ts:1–112`（新增） | `syncCredentials()`、`fetchUnknownCredentialIds()`（檢查回應格式） | T10、T11；審查第 2 點 | `365d6ed`、`29c34cc` |
| `frontend/src/lib/credential-sync.test.ts:1–120`（新增） | T10、T11；RP 回應格式錯誤三種 | — | `365d6ed`、`29c34cc` |
| `frontend/src/pages/index.tsx:16–21、64–68、119–217、516、550–603` | Refresh 改用同步流程、聽就緒事件、`syncError` 提醒、面板說明改為兩條路線、函式註解 | 使用者 12/4 的需求；審查第 1 點 | `365d6ed`、`29c34cc` |
| `tests/integration/test_credential_sync.py:1–97`（新增） | T12（真的 liboqs，-49 與 -54） | — | `7b537ff` |
| `codex/PROTOCOL-GUIDE.html` 第 9 章、第 11 章 | 啟動說明補上憑證清單與同步；名詞表新增「Signal API（signalUnknownCredential）」 | 文件同步 | 完工紀錄 commit |

### 紅燈紀錄（實作前）

| 測試 | 紅燈結果 |
|---|---|
| T1–T1c | 6 failed，全部 404（端點不存在） |
| T2–T5 | collection error：`ImportError`（`SecurityError` 不存在） |
| T6 | 1 failed：bridge 沒有 `_handle_signal_unknown` |
| T7–T8 | 7 failed（`list`、`signalUnknown` 未實作） |
| T9 | **2 個直接通過**：Day 8 的 sender 檢查本來就在所有 action 之前，屬於既有行為已正確 |
| T10–T11 | error：找不到 `./credential-sync` 模組 |
| T12 | **寫好即綠燈**（開工文件已預期：依賴的 T1–T5 已完成），改以破壞檢查確認有效 |
| 審查補強（前端） | 3 failed：格式錯誤的 RP 回應沒有被拒絕 |
| 審查補強（Python） | 4 failed：內部 TypeError／ValueError 被改標；沒有 origin 時丟的是 ValueError |

T1b 第一次實作後仍失敗，原因在測試準備：用 ORM 的 `session.delete()` 刪 user 時，SQLAlchemy 會先把 `credential.user_id` 設成 NULL 而違反 NOT NULL。改用原始 SQL `DELETE`，和 Drizzle Studio 的行為一致；預期結果沒有改。

T5 的非法輸入採用 `ab+c`、`ab/c`、`abcde`（長度除以 4 餘 1）三種，都有 RFC 4648 依據。空字串依規格可以正常解碼、`=` 填充規格沒有明確規定，所以沒有放進來。

### 破壞檢查

| 測試 | 怎麼改壞 | 結果 |
|---|---|---|
| T1b | 拿掉 `find_unknown_credential_ids` 的 JOIN user | T1b 失敗，還原後通過 |
| T4 | 拿掉 `signal_unknown_credential` 的 `record.rp_id != rp_id` 判斷 | T4 失敗，還原後通過 |
| T8 | `deleteCredential` 只比對 credential ID | T8「ID 屬於別的 rpId」失敗，還原後通過 |
| T11 | RP 失敗時改成把全部當成不認得 | T11 失敗，還原後通過 |
| T12 | 拿掉 `self.store.delete(credential_id)` | T12 失敗，還原後通過 |

### 獨立審查

交給沒看過實作過程的子代理，對照核准的 T1–T12 審查 `6156d17..a0cb267` 之前的 diff：

- **T1–T12 全部「符合」**，沒有測試被改弱。T6 測的方向（頁面在 evil.example、payload 自稱 localhost）比開工文件的描述更危險，驗證的是同一個性質；T10 多驗證「只把本站 ID 送給 RP」。
- **嚴重問題：無**。兩條路線的 origin 都取自真實呼叫者，rpId 與 ID 都要符合才刪，不可信 sender 讀不到也刪不了，RP 連不上時不刪。
- **一般問題（已修正）**：第 1 點函式註解（`29c34cc`）；第 2 點 RP 回應格式錯誤時清單消失（`29c34cc`，先寫 3 個紅燈測試）；第 3 點 bridge 錯誤分類太寬（`a0cb267`，先寫 4 個紅燈測試）；第 4 點協議導覽未 commit（本次完工紀錄一起 commit）。
- **建議（記入待辦 3–7）**：第 5–9 點。

### 手動端到端（12/4，使用者執行，真的 Windows Hello）

| # | 項目 | 結果 |
|---|---|---|
| P1–P6 | Python 路線：Playwright 視窗顯示清單 → 註冊兩個帳號 → Drizzle Studio 只刪一個 user → Refresh 後只剩一筆、私鑰檔少一個 → 關掉 RP 時清單不變並出現提醒 → 剩下的帳號仍可登入 | 通過 |
| X1–X6 | Extension 路線：一般 Chrome 顯示清單 → 註冊兩個帳號 → Drizzle 刪一個 → Refresh 後只剩一筆 → `chrome.storage` 只剩該筆 → 關掉 RP 時清單不變、重啟後可登入 | 通過 |

### 測試數量

Python 由 127 個增為 145 個；Extension 由 71 個增為 80 個；前端由 10 個增為 15 個；WASM KAT 不變。

