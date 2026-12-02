# Day 8：Extension 開放 localhost（決策 D5）

| 項目 | 內容 |
|---|---|
| 日期 | 2026-11-30（計畫原訂 11/23，已順延） |
| 分支 | `day-08`（從 `origin/main` 07b32a4 開出） |
| 狀態 | 完工：T1–T5、破壞檢查、獨立審查都已完成；PR #10 三項 CI 都已通過，已於 11/30 合併 |

---

## 開工

### 開工前補記

- Day 7 的 PR #9 三項 CI 都已通過，已於 11/25 合併。`day-07.md` 的狀態欄寫「尚未 push」，今天一併改為已合併。
- 計畫書 Day 8 原本有兩項，其中「WASM 版 Falcon 跑官方 KAT」已在 Day 7 提前完成（`tests/kat/`），今天只剩「開放 localhost」。
- 基準：Extension 測試 48 個全部通過（Day 7 完工時）。

### 今日目標

讓 Extension 除了 `https://demo.yubico.com`，也能攔截本機 RP `http://localhost:3000` 的 WebAuthn 呼叫（決策 D5，`FN-DSA-PLAN.md:60`）。理由：Yubico demo 不宣告 -54/-55，要測 Extension 路線的 FN-DSA 端到端（Day 9），只能用本機 RP。

### 架構背景

#### 1. 一個請求在 Extension 裡怎麼走

```
網頁（main world）
  injected.js 換掉 navigator.credentials.create/get
      │ window.postMessage（payload 內含 origin: window.location.origin）
      ▼
content.js（只在 manifest 的 content_scripts.matches 網址注入）
      │ chrome.runtime.sendMessage
      ▼
background（service worker）
  isTrustedSender(sender)：只看 sender.url 的「網域」是不是 demo.yubico.com
  PQAuthenticator：用 payload.origin 檢查 rpId、寫進 clientDataJSON
```

要開放一個網站，有**兩道門**都要改：

| 門 | 位置 | 現況 |
|---|---|---|
| ① 注入範圍（manifest） | `extension/public/manifest.json` 的 `host_permissions`（`:7`）、`content_scripts[0].matches`（`:16`）、`web_accessible_resources[0].matches`（`:24`） | 三處都只有 `https://demo.yubico.com/*` |
| ② 信任檢查（background） | `extension/src/background/index.ts:19–30` `isTrustedSender()` | 只比對 `hostname === "demo.yubico.com"`，不看協定與埠 |

`web_accessible_resources` 也要加：content script 要從頁面載入 `injected.js` 與 `wasm/*.wasm`，只有列在 matches 裡的網站才拿得到。

#### 2. Chrome match pattern 的埠（依據：Chrome 官方文件 Match patterns）

- 格式是 `<scheme>://<host>:<port>/<path>`，埠可省略。
- 官方文件：沒寫埠時「視同 `:*`」，`http://localhost/*` 會符合 localhost 的**任何**埠。
- 所以 manifest 要寫 `http://localhost:3000/*`，不寫 `http://localhost/*`，避免本機其他開發伺服器也被注入。
- 文件沒有直接舉「寫了埠就只符合該埠」的例子；這點 Day 9 端到端時順便實際確認（在 `localhost:3001` 開頁面，Extension 不應攔截）。

#### 3. 為什麼開放 localhost 之後，「background 相信 payload.origin」會變成真的漏洞

這是 Day 1 待辦（`day-01.md:354`）預告過的問題，和 Day 1 修 Python bridge 的 T10 是同一件事。

- WebAuthn §5.8.1：clientDataJSON 的 origin 由**瀏覽器**依呼叫者真實來源填入，網頁無法指定。在 Extension 裡，扮演瀏覽器的是 background，而 Chrome 給 background 的 `sender.origin`／`sender.url` 才是真實來源；`payload.origin` 是頁面自己寫的。
- 目前只信任一個網站，所以頁面就算謊報，也只能謊報成別的網站，拿不到 demo.yubico.com 以外的憑證——風險低。
- 今天之後信任**兩個**網站。攻擊情境：
  1. 使用者本機 3000 埠跑著任何一個網頁（不一定是我們的 RP，可能是別的專案或被植入的套件）。
  2. 該頁面呼叫 `navigator.credentials.get()`，並在 payload 裡寫 `origin: "https://demo.yubico.com"`、`rpId: "demo.yubico.com"`。
  3. `isTrustedSender()` 看到 sender 是 localhost:3000，放行。
  4. `ensureRpIdMatchesOrigin("demo.yubico.com", "https://demo.yubico.com")` 通過；Extension 用使用者在 Yubico 註冊的私鑰簽章，clientDataJSON 也寫 demo.yubico.com。
  5. 頁面拿到一份 Yubico 會接受的登入簽章。
- 修法（同 Python bridge）：background 改用 Chrome 提供的 `sender.origin` 當作 origin，**覆蓋** payload 裡的值。修正後步驟 4 會拿到 `http://localhost:3000`，和 rpId 不符，直接 `SecurityError`。

#### 4. 「僅開發用」怎麼落實

`public/manifest.json` 是 Vite 原封不動複製到 `dist/` 的靜態檔，目前沒有「開發版／正式版」兩種建置。見「待你決定」第 2 點。

### 預計修改

| 檔案 | 修改 | 對應 |
|---|---|---|
| `extension/src/background/trusted-origins.ts`（新增） | `TRUSTED_ORIGINS = ["https://demo.yubico.com", "http://localhost:3000"]`；`trustedOriginOf(sender)`：從 `sender.origin`（沒有時用 `sender.url`）取出 origin，在清單內就回傳，否則回傳 `null`。不碰 `chrome.*`，可以單獨測試 | 門 ② |
| `extension/src/background/bridge-handler.ts`（新增） | `handleBridgeRequest()`：檢查 sender → 把 `payload.origin` 換成 sender 的 origin → 呼叫 authenticator；錯誤轉成回應（`normalizeError()` 從 `index.ts` 移過來）。不碰 `chrome.*`，T4 可以直接呼叫 | 門 ②、架構背景第 3 點 |
| `extension/src/background/index.ts` | 刪掉 `isTrustedSender()`、`handleMessage()`、`normalizeError()`，訊息監聽改呼叫 `handleBridgeRequest()` | 同上 |
| `extension/public/manifest.json` | 三處 matches 加 `http://localhost:3000/*`；`description` 一併提到本機 RP | 門 ① |
| `extension/src/background/trusted-origins.test.ts`（新增） | T1–T3、T5 | — |
| `extension/src/background/bridge-handler.test.ts`（新增） | T4 | — |
| `extension/README.md`、`codex/PROTOCOL-GUIDE.html` | 說明 Extension 可攔截的網站與 localhost 的用途、限制 | 文件 |

### 測試案例（已核准）

| 編號 | 情境 | 預期結果 | 依據 | 實作前預期 |
|---|---|---|---|---|
| T1 | sender 是 `http://localhost:3000/`、`http://localhost:3000/register?step=2` | 信任，origin 為 `http://localhost:3000` | 決策 D5；origin＝協定＋網域＋埠（RFC 6454） | 紅燈（目前只認 demo.yubico.com） |
| T2 | sender 是 `https://demo.yubico.com/webauthn-technical/registration` | 信任，origin 為 `https://demo.yubico.com` | 既有行為不變 | 紅燈（新函式還不存在；邏輯上既有行為已是如此） |
| T3 | sender 是以下任一：`http://localhost:3001/`、`https://localhost:3000/`、`http://127.0.0.1:3000/`、`http://localhost:3000.evil.example/`、`http://localhost:3000@evil.example/`、`https://evil.example/?next=http://localhost:3000`、`http://demo.yubico.com/`（http）、沒有 url 也沒有 origin、url 不是合法網址 | 全部不信任 | D5 只開放 `localhost:3000` 這一個 origin；origin 三個部分都要相同（RFC 6454） | 紅燈（同上） |
| T4 | 註冊、登入兩個入口：sender 是 `http://localhost:3000/`，payload 自稱 `origin: "https://demo.yubico.com"` | 交給 authenticator 的 origin 是 `http://localhost:3000`；接真的 `PQAuthenticator` 時，因 rpId 為 demo.yubico.com 而回 `SecurityError` | WebAuthn §5.8.1：origin 由瀏覽器依呼叫者真實來源填入；Day 1 T10 同一原則 | 紅燈（目前直接採用 payload.origin） |
| T5 | 讀 `extension/public/manifest.json` | `host_permissions`、`content_scripts[0].matches`、`web_accessible_resources[0].matches` 三處都**恰好**是 `https://demo.yubico.com/*` 與 `http://localhost:3000/*`（不含 `http://localhost/*` 這種不限埠的寫法），而且和 `TRUSTED_ORIGINS` 一一對應 | D5；Chrome Match patterns 文件（沒寫埠就符合所有埠） | 紅燈（目前只有 demo.yubico.com） |

**破壞檢查**（實作後做）：
- T3：把比對改回只看 `hostname`，T3 的 3001、https、http 三種必須變紅。
- T4：改回採用 `payload.origin`，T4 兩個入口都必須變紅。
- T5：manifest 任一處拿掉 localhost，或改成 `http://localhost/*`，T5 必須變紅。

**不在自動化測試範圍**：Chrome 是否真的只在 3000 埠注入（需要真的 Chrome，Day 9 端到端確認）。

### 待你決定（三點都已決定，見對齊紀錄）

1. **要不要今天一起修「background 相信 payload.origin」**（架構背景第 3 點）：
   - (A，建議) 今天修，T4 就是它的測試。理由：這個問題是開放 localhost **造成**的，Day 1 待辦也寫明「D5 開放時處理」；不修的話，今天合併後的 `main` 就有可以偷簽 Yubico 登入的路徑。
   - (B) 今天只開門，origin 修正另開一天。T4 拿掉。
2. **「僅開發用」怎麼做**：
   - (A，建議) manifest 直接加 `http://localhost:3000/*`，在 README 與 Decision Log 記錄「這是開發／展示用的 Extension，發佈前要拿掉」。理由：本專案的 Extension 本來就是展示用、以未封裝方式載入；加上第 1 點的 origin 修正後，localhost 頁面只能拿到 localhost 的憑證，額外風險有限。
   - (B) 做兩種建置：`bun run build` 產生不含 localhost 的正式版，`bun run build:dev` 才加。要改 Vite 設定、多一個產生 manifest 的腳本，T5 也要改成檢查兩種輸出。工作量約多 1 小時。
3. **http://demo.yubico.com 會變成不信任**：目前只看網域，所以 `http://demo.yubico.com` 其實也被信任；改成比對完整 origin 後會被拒絕。content script 本來就只注入 https 的頁面，實際行為不變。若同意，T3 保留這一筆。

### 待辦清單（中途發現、今天不處理）

（目前沒有）

### 對齊紀錄

- Claude 介紹兩道門（manifest、`isTrustedSender()`）與開放 localhost 後的 origin 偽造問題，附流程圖。
- 使用者表示流程圖看不懂，請改用文字說明，並問「`127.0.0.1` 不就是 localhost 嗎，為什麼 T3 不信任」。Claude 補充：
  - 用文字逐步說明攻擊：`isTrustedSender()` 只決定誰能進門；採用 `payload.origin` 時，進了門的 localhost 頁面可以冒充 demo.yubico.com。
  - `127.0.0.1` 和 `localhost` 連到同一台機器，但 origin 照字面比對主機名稱（RFC 6454），瀏覽器視為兩個 origin（cookie、localStorage 分開）；RP 設定 `rp_id = "localhost"`、`origin = "http://localhost:3000"`（`rp_server/config.py:30–33`），`127.0.0.1` 本來就過不了 RP。
- 使用者說明理解：開放 localhost:3000，並改用 Chrome 給的 origin 和 rpId 比對，目的是讓 FN-DSA 能在本機測。有落差，Claude 補充：
  - 用詞放反：`sender` 是 Chrome 填的（要用的），`payload` 是頁面填的（要丟掉的）。
  - 改完後兩個網站都能通過信任檢查；rpId 檢查比的是「頁面要求的 rpId」和「真實網域」，不是一張支援清單。
  - 漏了 manifest 這道門。
  - 目的不是模擬：Yubico 不宣告 -54/-55，本機 RP 才能真的跑 FN-DSA 端到端。
- 確認問題 1（`localhost:3001` 在哪裡被擋）：使用者回答 `isTrustedSender()`。有落差，Claude 補充：manifest 沒列 3001，Chrome 不注入 content script，請求到不了 background；`isTrustedSender()` 是縱深防禦的第二道門，T3 測它、T5 測 manifest。並說明 manifest 是什麼（Chrome 照它決定注入哪些網址、開放哪些檔案）。
- 確認問題 2（正常頁面時覆蓋 origin 會不會改變結果）、問題 3（不修 origin 時惡意頁面能拿到什麼）：使用者表示不太懂、請解釋。Claude 說明：正常頁面兩份 origin 相同，覆蓋不影響結果，只擋說謊的頁面；不修時，本機 3000 埠的頁面能拿到使用者 Yubico 憑證簽出的真實登入簽章。
- 使用者表示了解，指示開工（11/30）。問題 1 沒有重答，補充說明後使用者表示了解。
- 待你決定：① 今天一起修 origin 來源（是）；② 採 (A)，manifest 直接加，文件註明發佈前拿掉；③ 同意 `http://demo.yubico.com` 改為不信任。
- 測試案例 T1–T5 核准（使用者指示開工）。

---

## 完工

### 修改紀錄

| 檔案:行號範圍 | 改了什麼 | 目的 | commit |
|---|---|---|---|
| 本檔開工段落、`codex/worklog/day-07.md:7` | 開工文件與對齊紀錄；Day 7 狀態改為已合併 | 測試案例先於實作定案 | `0ad87a1` |
| `extension/src/background/trusted-origins.ts:1–49`（新增） | `TRUSTED_ORIGINS`（Yubico、localhost:3000）；`trustedOriginOf()` 先用 `sender.origin`，沒有才從 `sender.url` 推出，比對完整 origin | 門 ②：開放 localhost:3000，並擋下埠、協定、主機名稱不同的來源 | `af0f9d0` |
| `extension/src/background/bridge-handler.ts:1–79`（新增） | `handleBridgeRequest()`：不可信回 `SecurityError`；可信時以 `{ ...payload, origin }` 覆蓋頁面自稱的 origin 再交給 authenticator（註冊、登入都是）；`normalizeError()` 自 `index.ts` 移入 | WebAuthn §5.8.1：origin 由瀏覽器（這裡是 background）填入；避免 localhost 頁面冒充 Yubico | `af0f9d0` |
| `extension/src/background/index.ts:1–5`、`52–88` | 刪掉 `isTrustedSender()`、`handleMessage()`、`normalizeError()`，訊息監聽改呼叫 `handleBridgeRequest()`，並補齊監聽函式的註解 | 讓來源檢查可以不依賴 `chrome.*` 測試 | `af0f9d0` |
| `extension/public/manifest.json:4`、`:7`、`:17`、`:25` | 三處 matches 加 `http://localhost:3000/*`；description 提到本機 RP（112 字元，Chrome 上限 132） | 門 ①：Chrome 才會在本機 RP 注入 content script | `af0f9d0` |
| `extension/src/background/trusted-origins.test.ts:1–86`（新增） | T1、T2、T3、T5 | — | `af0f9d0` |
| `extension/src/background/bridge-handler.test.ts:1–136`（新增） | T4（註冊、登入兩個入口；假 authenticator 確認收到的 origin，真的 `PQAuthenticator` 確認回 `SecurityError`；不可信 sender 不碰 authenticator） | — | `af0f9d0` |
| `codex/PROTOCOL-GUIDE.html` 第 2、9、10 章與名詞表 | 攔截層取得 origin 的方式、適用網站、進度、測試數（Extension 71 個）、已知限制；名詞表新增 manifest、Match pattern、sender | 導覽跟上程式；新術語進名詞表 | `3693755` |
| `extension/README.md:12`、`:133`；`extension/src/background/README.md` | 目標網站、安全說明、檔案對照 | 文件同步 | `3693755` |
| `codex/REPORTS.md:411` | Decision Log 第 64 條 | 記錄「直接寫進 manifest」與 sender origin 的決策 | `3693755` |
| `codex/FN-DSA-PLAN.md:132` | Day 8 勾選 | — | `3693755` |

### 紅燈 → 綠燈

實作前先把 `index.ts` 的既有行為原封不動搬進兩個新模組（只看網域、直接採用 `payload.origin`），讓測試跑出有意義的紅燈，而不是「找不到模組」。

| 測試 | 實作前 | 實作後 |
|---|---|---|
| T1 | 3 個全紅（localhost 不被信任，回傳 null） | 綠燈 |
| T2 | 綠燈（既有行為） | 綠燈 |
| T3 | `http://demo.yubico.com/` 紅（只看網域，被當成可信）；其他 9 個綠（只信任 Yubico 時本來就擋得掉，由破壞檢查 B1 證明測試有效） | 綠燈 |
| T4 | 4 個紅（localhost 先被信任檢查擋下）；「不可信 sender 不碰 authenticator」綠。origin 覆蓋本身由破壞檢查 B2 證明 | 綠燈 |
| T5 | 4 個全紅（`TRUSTED_ORIGINS` 與 manifest 三處都沒有 localhost） | 綠燈 |

合計實作前 23 個中 12 紅 11 綠；實作後 Extension 測試 71 個全部通過（原本 48 個 + 新增 23 個）。

### 破壞檢查

| 編號 | 破壞方式 | 結果 |
|---|---|---|
| B1（T3） | `trustedOriginOf()` 改回只比對網域（localhost 或 demo.yubico.com） | T3 的 3001、https localhost、http Yubico 三個變紅 |
| B2（T4） | `handleBridgeRequest()` 改回直接傳 `message.payload` | T4 註冊、登入的 origin 檢查與 `SecurityError` 檢查共 4 個變紅 |
| B3（T5） | manifest 的 `web_accessible_resources` 拿掉 localhost | T5 對應的一個變紅 |
| B4（T5） | manifest 的 `content_scripts` 改成不限埠的 `http://localhost/*` | T5 對應的一個變紅 |

四項都已還原，全部測試重新通過。

### 必跑清單（`af0f9d0` 前）

Python 108 passed；ruff check、format 通過；Extension 71 pass、typecheck 通過；前端 10 pass、lint、tsc 通過；KAT 2 pass。

### 獨立審查（11/30，沒看過實作過程的子代理，範圍 `07b32a4..3693755`）

**結論：沒有阻擋合併的問題。** T1–T5 每個子情境都有測試，預期值和核准表一致，沒有改弱或跳過；審查者自己跑 `bun test src` 71 pass、typecheck 無錯誤。

| 發現 | 嚴重度 | 處理 |
|---|---|---|
| 工作紀錄缺紅燈與破壞檢查紀錄 | 中 | 審查時完工段落還沒 commit；本段的「紅燈 → 綠燈」「破壞檢查」就是這兩項紀錄，隨 `Day 8: 完工紀錄` 一起 commit |
| 舊的 `isTrustedSender()` 用 `sender.url ?? sender.tab?.url`，新程式不再看 `tab.url`（`trusted-origins.ts:37–48`） | 低 | 不改。`tab.url` 是分頁網址，不一定是送出訊息的 frame，拿掉比較嚴格；content script 的訊息一定帶 `url`，Chrome 80 起也帶 `origin`，實際行為不變。核准表沒提到，在此記錄 |
| `index.ts:85` 的 `.then(sendResponse)` 沒有 `.catch` | 低 | 記入待辦。`handleBridgeRequest()` 本身不會 reject，只有 `sendResponse` 自己丟錯（通道已關）時才會出現未處理的 rejection |
| T4 連錯誤訊息文字也比對，比核准表嚴格 | 資訊 | 不改。這是加強；以後改錯誤文字時要一併更新 |

審查確認沒問題的部分：authenticator 用到 origin 的地方（rpId 檢查 `authenticator.ts:246`、`:330`，get 的 rpId 預設值 `:329`，clientDataJSON `:282`、`:342`）現在全部是 sender origin，頁面控制的 origin 沒有其他路徑進入；`PQ_UV_STATUS` 仍只接受 Extension 自己的頁面；manifest 的 match pattern 合法；content script 沒有 `all_frames`，只在最上層 frame 注入。

### 待辦清單（中途發現、今天不處理）

- `extension/src/background/index.ts:85`：`handleBridgeRequest(...).then(sendResponse)` 可以補 `.catch`，和 UV 狀態查詢的寫法一致（獨立審查第 3 點）。
- Chrome 文件沒有直接舉例「寫了埠就只符合該埠」（只說沒寫埠時符合所有埠）。Day 9 端到端時在 `localhost:3001` 開頁面，確認 Extension 不攔截。
- `extension/dist/manifest.json` 是建置產物，今天沒有重建；Day 9 載入 Extension 前要先跑 `bun run build`。
