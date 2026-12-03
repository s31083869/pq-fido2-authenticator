# Day 9：Extension 路線端到端（F17 後半）

| 項目 | 內容 |
|---|---|
| 日期 | 2026-12-02（計畫原訂 11/24，已順延） |
| 分支 | `day-09`（從 `origin/main` 4827d83 開出） |
| 狀態 | 完工：M1–M8 全部符合預期，獨立審查已完成；PR #11 三項 CI 都已通過，已於 12/2 合併 |

---

## 開工

### 開工前補記

- Day 8 的 PR #10 三項 CI 都已通過，已於 11/30 合併。`day-08.md` 的狀態欄今天一併改為已合併。

### 今日目標

`FN-DSA-PLAN.md` Day 9：

| 任務 | 目前狀態 | 今天怎麼做 |
|---|---|---|
| 載入 Extension，對本機 RP 跑 -54、-55 的註冊 + 登入 | 各層的自動化測試都已通過（Day 6 TypeScript、Day 7 真的 WASM、Day 8 開放 localhost），但還沒在真的 Chrome 裡一起跑過 | 使用者照清單 M1–M5 親手執行（真的 Windows Hello） |
| 檢查 `chrome.storage` 與 DB 的 `algorithm` | 還沒看過 | M6、M7 |

另外處理 Day 8 留下的兩項待辦：載入前先重建 `dist/`（M1），以及確認 `localhost:3001` 不會被攔截（M8）。

**完成標準**（`FN-DSA-PLAN.md` Day 9）：Extension 路線的 FN-DSA 端到端成功（F17 後半）。

### 架構背景

Day 5 跑過的是 **Python 路線**：Python 程式開一個瀏覽器，把自己當成 authenticator。今天跑的是 **Extension 路線**：使用者自己的 Chrome，裝上我們的 Extension。兩條路線共用同一個前端（`localhost:3000`）和同一個 RP（`localhost:5005`），差別只在「誰扮演 authenticator」。

Extension 路線一次註冊經過的元件（`extension/README.md` 的 Runtime Architecture）：

1. **前端頁面**依選單排好 `pubKeyCredParams`，呼叫 `navigator.credentials.create()`。
2. **injected 腳本**（`src/injected/index.ts`）已經把這個函式換掉，把請求轉給 content script。
3. **content script**（`src/content/`）把訊息送給 background。Chrome 只在 manifest 列出的網址注入它（Day 8 的門 ①）。
4. **background**（`src/background/`）檢查 sender 是否可信，並用 Chrome 給的 `sender.origin` 覆蓋頁面自稱的 origin（Day 8 的門 ②）。
5. background 依 WebAuthn §6.3.2 從清單中選出第一個自己支援的演算法（Day 6），透過 native host 跳出 **Windows Hello**（使用者驗證，UV），再用 **WASM 版 liboqs** 產生 Falcon 金鑰並簽章（Day 7）。
6. 憑證（含私鑰）存進 `chrome.storage.local` 的 `pq_store_v1`；回應原路回到頁面，前端送給 RP 驗章並寫入 `rp_server/data/rp.db`。

自動化測試分別驗過上面每一段，但下面這些只有在真的 Chrome 裡才看得到，所以需要手動端到端：

- manifest 的 match pattern 是否真的讓 Chrome 在 `localhost:3000` 注入、在 `localhost:3001` 不注入。
- `pq_bridge.wasm` 在 Extension 的 service worker 裡能否載入（CSP 的 `wasm-unsafe-eval`、1 MB 堆疊）。
- native host 能否跳出 Windows Hello。
- Python RP 能否驗過 Extension 產生的 Falcon 簽章（Day 7 有一個「WASM 簽 → Python 驗」的測試，但不經過瀏覽器與前端）。

### 預計修改

今天預期**不改程式**，只會修改：

| 檔案 | 修改 |
|---|---|
| `codex/worklog/day-09.md`（新增） | 本文件 |
| `codex/worklog/day-08.md:7` | 狀態改為已合併 |
| `codex/FN-DSA-PLAN.md` Day 9 | 完工時勾選 |
| `codex/PROTOCOL-GUIDE.html` 第 10 章 | 進度：Extension 路線端到端完成 |

`extension/dist/` 是建置產物（`CLAUDE.md` 禁止修改的資料夾之一），由使用者在 M1 自己執行 `bun run build` 重建，不進 git。

如果端到端失敗、需要改程式：依 `CLAUDE.md` 的 TDD 規則，先寫一個能重現問題的測試，並把新的測試案例補進本文件、經使用者核准後再修。

### 手動端到端清單（使用者親手執行，真的 Windows Hello）

依 `CLAUDE.md`「端到端測試：Extension 路線完成時」。

**準備**：開兩個終端機，都在專案根目錄：

1. RP：`uv run flask --app rp_server.app run --port 5005 --debug`
2. 前端：`cd frontend; bun run dev`

這次**不開** Python bridge（那是 Day 5 的路線）。Windows 上的 native host `com.scalebear.pqwebauthn_uv` 已經登錄過（`HKCU\Software\Google\Chrome\NativeMessagingHosts`）。

使用者名稱用 `ext512`、`ext1024`，和 Day 5 的 `ccc`、`fn1024` 分開，查 DB 時才分得出是哪條路線產生的。

| 編號 | 步驟 | 預期結果 | 依據 |
|---|---|---|---|
| M1 | 在 `extension` 資料夾執行 `bun run build`；到 `chrome://extensions` 對本 Extension 按「重新載入」（第一次就用「載入未封裝項目」選 `extension/dist`） | 建置成功；Extension 卡片沒有紅色「錯誤」按鈕；`extension/dist/manifest.json` 的 `content_scripts.matches` 含 `http://localhost:3000/*` | Day 8 待辦；Decision Log #64 |
| M2 | 開 Extension 的選項頁，確認 `UV mode` 是 `native-windows-hello`、Extension 是啟用狀態 | 設定已是（或改成）`native-windows-hello` | `extension/README.md` Windows Hello UV Setup |
| M3 | 開 `http://localhost:3000`，按 F12 在 Console 輸入 `navigator.credentials.__pqWebAuthnHookInstalled` | 顯示 `true`（Extension 已攔截這個頁面） | 門 ①：manifest 列了 localhost:3000 |
| M4 | 選單選 FN-DSA-512，使用者名稱 `ext512`，按註冊並完成 Windows Hello；接著切到登入分頁，用 `ext512` 登入（同樣會跳 Windows Hello） | 兩次都出現成功訊息；RP 的 log（`verify.success` 的 `algorithm=`）顯示 -54 | F17；COSE -54 = Falcon-512（`shared/pq-algorithms.json`） |
| M5 | 同 M4，改選 FN-DSA-1024，使用者名稱 `ext1024` | 同上，alg 為 -55 | 同上，-55 = Falcon-1024 |
| M6 | 開 Extension 的 Service Worker Console，執行只印非機密欄位的指令（見下方「M6–M8 的詳細步驟」） | 有兩筆 `rpId` 為 `localhost` 的新憑證，`algorithm` 分別是 -54、-55，`signCount` 都是 1（註冊 0、登入一次加 1） | `src/types/messages.ts:111–120` 的 `PersistedCredential`；`src/background/store.ts:4` |
| M7 | 以只讀模式查 `rp_server/data/rp.db`（指令見下方詳細步驟） | `ext512` 的 algorithm 為 -54、`ext1024` 為 -55，sign_count 都是 1；credential ID 前 12 字元和 M6 一致 | `rp_server/models.py:22–31`；和 M6 對照 |
| M8 | 停掉 3000 的前端，改在 3001 埠啟動，在網頁 Console 檢查攔截旗標（見下方詳細步驟） | 顯示 `undefined`（Extension 沒有注入）。**不要**在這個頁面按註冊 | Day 8 待辦；Chrome match pattern：寫了埠就只符合該埠 |

#### M6–M8 的詳細步驟與判讀

三項各自回答一個問題：

| 編號 | 回答的問題 | 看的是誰的資料 |
|---|---|---|
| M6 | authenticator（Extension）這一側，真的用 Falcon 產生並保存了憑證嗎？ | `chrome.storage.local`（Extension 的私有儲存區） |
| M7 | RP 這一側，驗章通過後記下的演算法和 Extension 一致嗎？ | `rp_server/data/rp.db` |
| M8 | Day 8 的 manifest 限制（只開放 3000 埠）在真的 Chrome 裡有效嗎？ | 頁面上 injected 腳本留下的旗標 |

M6 和 M7 用 **credential ID 前 12 個字元**對照，證明兩邊看到的是同一把憑證，不是剛好演算法相同的另一筆。兩邊都用 base64url 存 credential ID（Extension：`authenticator.ts` 的 `bytesToBase64Url`；RP：`services.py:169` 的 `_bytes_to_b64url`），所以字串可以直接比對。

**M6：查 Extension 的 `chrome.storage`**

1. 到 `chrome://extensions`，找到本 Extension 的卡片，點「檢查檢視畫面」旁的 **Service Worker** 連結，會開一個 DevTools 視窗。這是 background 的 Console，不是網頁的 Console；`chrome.storage` 只有在這裡才拿得到。
2. 如果連結顯示「Service Worker（無效）」，代表 background 閒置被 Chrome 暫停了。回到 `localhost:3000` 隨便按一次登入，或在卡片上按重新載入，再點一次連結。
3. 在 Console 貼上下面的指令並按 Enter。第一次貼上時 Chrome 可能要求你先輸入 `allow pasting`。

```js
// 只取出非機密欄位；privateKey 與 publicKey 不印出
chrome.storage.local.get("pq_store_v1").then(({ pq_store_v1 }) =>
  console.table(
    (pq_store_v1?.credentials ?? []).map(({ credentialId, rpId, algorithm, signCount, createdAt }) => ({
      id: credentialId.slice(0, 12), rpId, algorithm, signCount, createdAt
    }))
  )
);
```

4. 判讀：

| 欄位 | 預期 | 不符代表什麼 |
|---|---|---|
| 筆數 | 今天新增兩筆 `rpId` 為 `localhost` 的資料（`createdAt` 是今天的時間）；以前在 Yubico 註冊過的會是 `demo.yubico.com`，不影響 | 少於兩筆：註冊沒有走 Extension（可能走了 Chrome 自己的 WebAuthn） |
| `algorithm` | 一筆 -54、一筆 -55 | 出現 -49 之類的 ML-DSA：Extension 沒選到 Falcon，退回其他演算法（Day 6 的選擇邏輯或前端排序有問題） |
| `signCount` | 兩筆都是 1 | 0：登入沒有成功，或登入走了別的憑證。註冊時存 0（`authenticator.ts:296`），每次登入加 1（`:345`） |

5. 把表格截圖或複製貼給 Claude（表格不含私鑰）。

**M7：查 RP 的資料庫**

1. 在專案根目錄的任一個終端機執行（`mode=ro` 是只讀模式，不會改到資料庫）：

```powershell
uv run python -c "import sqlite3; print(sqlite3.connect('file:rp_server/data/rp.db?mode=ro', uri=True).execute('select u.username, c.algorithm, c.sign_count, substr(c.id, 1, 12) from credential c join user u on u.id = c.user_id').fetchall())"
```

2. 判讀：輸出是 `(使用者名稱, algorithm, sign_count, credential ID 前 12 字元)` 的清單，裡面也會有 Day 5 的 `ccc`、`fn1024`，只看 `ext512`、`ext1024` 兩筆。

| 檢查 | 預期 | 不符代表什麼 |
|---|---|---|
| `ext512` 的 algorithm | -54 | RP 記錄的演算法和 Extension 不同 |
| `ext1024` 的 algorithm | -55 | 同上 |
| sign_count | 兩筆都是 1 | RP 登入時會用 authenticator 回報的值更新它（`services.py:235`）；不是 1 代表登入沒成功，或兩邊計數不同步 |
| credential ID 前 12 字元 | 和 M6 表格中相同演算法那一筆的 `id` 一樣 | 兩邊不是同一把憑證 |

3. 把輸出貼給 Claude。

**M8：確認 3001 埠不被攔截**

1. 在跑前端的終端機按 Ctrl+C 停掉 3000 埠的前端（Next.js 16 同一個資料夾只允許一個 dev server）。
2. 在 `frontend` 資料夾執行 `bun run dev -- -p 3001`，等它顯示 `Local: http://localhost:3001`。
3. 在 Chrome 開 `http://localhost:3001`，按 F12 開**網頁的** Console，輸入 `navigator.credentials.__pqWebAuthnHookInstalled` 後按 Enter。
4. 判讀：

| 結果 | 代表 |
|---|---|
| `undefined` | 通過。Chrome 沒有在 3001 注入 Extension 的腳本，`navigator.credentials` 是 Chrome 原本的 |
| `true` | 失敗。Extension 攔截了不在清單上的埠，Day 8 的門 ① 沒有生效 |

5. **不要**在這個頁面按註冊或登入。Extension 沒攔截，請求會交給 Chrome 自己的 WebAuthn（可能跳出 Windows 的通行金鑰視窗），而且 RP 只接受 3000 的 origin，註冊一定失敗，只會讓結果更難判讀。
6. 對照組：M3 在 3000 埠做的是同一個檢查，結果應是 `true`。同一個頁面只換埠號、結果就不同，才能證明擋下 3001 的是 manifest，而不是 Extension 根本沒有運作。
7. 完成後按 Ctrl+C 關掉 3001 的前端。

M4–M5 會在 `rp_server/data/rp.db` 和 Extension 的 `chrome.storage` 各新增兩筆，這是你自己操作寫入的，Claude 不會動這些資料。M6、M7 的結果請直接貼給 Claude（M6 的表格不含私鑰）。

### 失敗時先看哪裡

| 現象 | 可能原因 | 先看 |
|---|---|---|
| M3 顯示 `undefined` | `dist/` 沒重建或沒重新載入 Extension | `extension/dist/manifest.json` |
| 註冊後沒有跳出 Windows Hello、出現 UV 錯誤 | native host 登錄的 Extension ID 和目前的不同（換過載入路徑就會變） | Service Worker Console；README 的 `bun run setup:windows-hello -- <ID>` |
| 註冊失敗、Service Worker Console 有 WASM 錯誤 | WASM 載入或堆疊問題 | Service Worker Console 的完整錯誤訊息 |
| 前端成功送出、RP 回錯誤 | RP 驗章或 origin 檢查 | RP 終端機的 log |

不論哪一種，先把錯誤訊息貼給 Claude，不要自己改程式或設定。

### 待你決定（已決定，見對齊紀錄）

1. **要不要順便跑一次 Yubico 的 ML-DSA**：計畫的 Day 9 只寫 -54、-55。Day 8 改了 background 取 origin 的方式，Yubico 路線理論上不受影響（T2、T4 都有測），完整回歸排在 Day 12。
   - (A，建議) 今天不跑，留給 Day 12 回歸。理由：守住今天的範圍；Day 8 已有自動化測試涵蓋。
   - (B) 今天加一步 M9：在 `https://demo.yubico.com` 用 ML-DSA 註冊 + 登入一次。

### 待辦清單（中途發現、今天不處理）

- （12/2 使用者回報）Extension 路線打開前端時，Next.js 開發模式的錯誤浮層顯示 `Error: Authenticator bridge not connected`（`frontend/src/pages/index.tsx:150`）。原因：頁面一載入就呼叫 `window.__pqListCredentials()` 來列出 authenticator 裡的憑證，但這個函式只有 Python bridge 會注入（`authenticator/bridge.py`），Extension 沒有提供；`catch` 裡的 `console.error` 讓 Next.js 的 dev overlay 跳出來。只影響憑證清單區塊，註冊與登入照常運作，不影響 M1–M8。可以改成：沒有這個函式時顯示「目前的 authenticator 不提供憑證清單」，而不是當成錯誤；或讓 Extension 也提供（要注意 Day 1 待辦「`__pqListCredentials` 沒有 origin 檢查」）。

### 對齊紀錄

- 流程偏差（12/2）：使用者在對齊與核准清單之前，就照本文件的 M1–M8 跑完了，回報「結果都跟預期一樣」。清單內容在執行前已寫好、預期值來自規格與程式定義，沒有依結果修改；本段如實記錄執行順序。Claude 以只讀模式查 `rp_server/data/rp.db`：`[('ext512', -54, 1, 'CZIsGHgicZg6'), ('ext1024', -55, 1, '0GXOdBTragfi')]`，符合 M7 預期；使用者確認 M6 表格的 credential ID 前 12 字元和上述 DB 結果一致（-54：`CZIsGHgicZg6`，-55：`0GXOdBTragfi`）。
- 使用者說明理解：先經過前端，前端叫 RP 註冊，RP 註冊後把結果丟回前端；Windows Hello 在 RP 註冊前先驗證是否本人。有落差，Claude 補充：
  - 漏了 Extension 這一段（injected → content script → background），也就是今天要驗證的主角。
  - RP 不是「註冊後丟回結果」：RP 先發註冊參數（challenge、pubKeyCredParams），authenticator 產生金鑰後，RP 才驗證並存入 DB。
  - Windows Hello 是 Extension 的 background 透過 native host 叫出來的，發生在 authenticator 產生金鑰之前；Falcon 金鑰與簽章由 Extension 裡的 WASM 版 liboqs 產生，RP 只負責驗。
- 確認問題 1（登入時 RP 拿什麼驗 `ext512` 的簽章、何時存入）：使用者回答「用 WASM 產生的公鑰驗，註冊時 RP 驗證通過後存進去」。正確。Claude 補充：簽的內容是 authenticatorData 加上 clientDataJSON 的雜湊，clientDataJSON 含 RP 這次發的 challenge，所以簽章無法重播。
- 確認問題 2（RP 拿掉 -54、-55 時選 FN-DSA-512 註冊）：使用者回答「不會跳 Windows Hello，發題目那邊就出問題」。結論正確、位置有落差，Claude 補充：RP 照常發題目，只是清單裡沒有 -54；是前端的 `orderPubKeyCredParams()` 發現選到的演算法不在 RP 清單內而拋出錯誤，不呼叫 `navigator.credentials.create()`（Day 5 T6），所以請求根本到不了 Extension。
- 確認問題 3（為什麼 M3 必須是 `true`，M8 才有意義）：使用者回答「實驗限定 3000 埠，沒攔截就不是用我們的 authenticator 簽章」。這說明的是 M3 對 M4–M5 的意義，不是對 M8。Claude 補充：M3 是 M8 的對照組；若 Extension 根本沒載入或壞掉，3001 也會是 `undefined`，單看 M8 分不出「manifest 擋下」和「Extension 沒運作」。同一個頁面、同一個 Extension，只換埠號、結果就從 `true` 變 `undefined`，才能把原因歸給 manifest 的埠限制。
- 決定（12/2）：「待你決定」第 1 點採 (A)，今天不跑 Yubico 的 ML-DSA，留給 Day 12 回歸。使用者核准 M1–M8 清單（回覆「今天不跑 YUBICO」，對應「核准，不跑 Yubico」）。
- 決定（12/2，獨立審查後）：使用者知悉開工 commit `cc823f0` 晚於 M1–M8 的執行，git 紀錄無法證明清單先定案；以「預期值可由程式與共用表獨立推導，並經獨立審查確認」補強，使用者回覆「知悉並接受」。

---

## 完工

### 手動端到端結果（使用者親手執行，真的 Windows Hello，12/2）

| 編號 | 結果 |
|---|---|
| M1 | 通過。`bun run build` 後重新載入 Extension，沒有錯誤；獨立審查以只讀確認 `extension/dist/manifest.json` 與 `public/manifest.json` 相同，`content_scripts.matches` 含 `http://localhost:3000/*`，dist 檔案時間 12/2 09:30，早於開工 commit |
| M2 | 通過。UV mode 為 `native-windows-hello` |
| M3 | 通過。`localhost:3000` 上 `navigator.credentials.__pqWebAuthnHookInstalled` 為 `true` |
| M4 | 通過。`ext512` 以 FN-DSA-512 註冊與登入成功，alg -54 |
| M5 | 通過。`ext1024` 以 FN-DSA-1024 註冊與登入成功，alg -55 |
| M6 | 通過。使用者貼上的 Service Worker Console 表格：`CZIsGHgicZg6`、`localhost`、-54、1、`2026-12-02T01:34:43.055Z`；`0GXOdBTragfi`、`localhost`、-55、1、`2026-12-02T01:35:19.698Z`。credential ID 前 12 字元、algorithm、signCount 都和 M7 一致 |
| M7 | 通過。Claude 以只讀模式查詢：`[('ext512', -54, 1, 'CZIsGHgicZg6'), ('ext1024', -55, 1, '0GXOdBTragfi')]` |
| M8 | 通過。`localhost:3001` 上為 `undefined`，Extension 沒有注入 |

M1–M5、M8 由使用者回報「結果都跟預期一樣」；M6 有使用者貼上的表格；M7 由 Claude 查詢。執行順序的偏差見對齊紀錄第 1 點。

F17 後半（Extension 路線的 FN-DSA 端到端）完成；Day 8 待辦的「重建 `dist/`」與「確認 3001 不被攔截」也一併結案。

### 修改紀錄

今天沒有修改程式，也沒有新增自動化測試（不改程式邏輯，TDD 不適用）。

| 檔案:行號範圍 | 改了什麼 | 目的 | commit |
|---|---|---|---|
| `codex/worklog/day-09.md`（新增） | 開工段落：手動清單 M1–M8 與詳細判讀、對齊紀錄、核准結果 | 記錄清單與對齊結果。清單在執行前寫好，但使用者執行完才核准，commit 也晚於執行，所以這個 commit **不能**證明清單先定案（見對齊紀錄第 1 點與獨立審查第 1 點） | `cc823f0` |
| `codex/worklog/day-08.md:7` | 狀態改為 PR #10 已合併 | 同步 Day 8 狀態 | `cc823f0` |
| `codex/FN-DSA-PLAN.md:138–139` | Day 9 兩項勾選 | 計畫進度 | `ed0f409` |
| `codex/PROTOCOL-GUIDE.html:1379`、`:1383`、`:1392` | 第 10 章「已完成」加入 Day 9 結果；「進行中」改為 Day 10；「已知限制」加入 Extension 路線沒有憑證清單 | 導覽跟上進度 | `ed0f409` |
| 本檔完工段落 | 結果、修改紀錄、審查 | 收尾 | 完工紀錄 commit |

### 必跑清單

`cc823f0`、`ed0f409` 前跑一次（兩個 commit 連續提交，只改文件，檢查跑完到提交之間沒有動到任何受檢查的檔案）：Python 108 passed；ruff check、format 通過；Extension 71 pass、typecheck 通過；前端 10 pass、lint、tsc 通過；KAT 2 pass。完工紀錄 commit 前再跑一次：Python 108 passed；ruff check、format 通過；Extension 71 pass、typecheck 通過；前端 10 pass、lint、tsc 通過；KAT 2 pass。

### 獨立審查（12/2，沒看過實作過程的子代理，範圍 `4827d83..ed0f409` 加上未 commit 的完工段落）

**結論：沒有阻擋合併的問題。** M1–M8 的預期值都能從程式與共用表推出來（signCount：`authenticator.ts:296` 註冊存 0、`:345` 登入加 1，`services.py:235` RP 同步；兩邊 credential ID 都是 base64url，`authenticator.ts:272–273`、`services.py:169`；-54／-55 來自 `shared/pq-algorithms.json`），不是照結果抄的。M6 指令只解構非機密欄位，不會印出私鑰；M7 是 `mode=ro` 的只讀 SELECT，欄位名稱正確；`__pqWebAuthnHookInstalled` 由 content script 以 `<script>` 插入、在頁面 main world 執行的 `installHook()` 設定（`injected/index.ts:188`），所以網頁 Console 看得到，M3／M8 的判斷成立。

| # | 發現 | 嚴重度 | 處理 |
|---|---|---|---|
| 1 | 開工 commit `cc823f0` 已含執行結果，且和 `ed0f409` 同一秒提交，無法以 git 證明清單先定案 | 建議（需使用者知悉並接受） | 修改紀錄改寫該列；使用者已知悉並接受（見對齊紀錄最後一點） |
| 2 | 修改紀錄寫「清單先於結果記錄並經核准」，與事實不符 | 建議 | 已改寫 |
| 3 | M6 只有口頭確認，沒有表格內容 | 建議 | 使用者已貼上表格，補進 M6 結果 |
| 4 | M1 結果沒有對應「dist manifest 含 localhost:3000」 | 建議 | 已補上審查者的只讀確認 |
| 5 | 必跑清單只記 `cc823f0` 前 | 建議 | 已改寫，完工 commit 前重跑 |
| 6 | `rp_server/models.py:21–29` 應為 `22–31` | 資訊 | 已修正 |
| 7 | RP log 的欄位名是 `algorithm=`（`rp_server/app.py:206–214`） | 資訊 | M4 預期結果已改寫 |
| 8 | 完工段落還沒有審查結果 | 資訊 | 即本段 |
| 9 | `FN-DSA-PLAN.md` 的 Day 標題日期沒有順延 | 資訊 | 不改；前幾天也沒改標題日期，工作紀錄已註明順延 |
