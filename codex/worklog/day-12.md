# Day 12（＋ Day 13）：文件同步、安全 backlog、Docker 建置，交接給學弟妹

| 項目 | 內容 |
|---|---|
| 日期 | 2026-12-06 |
| 分支 | `day-12`（從 `origin/main` 86dca28 開出） |
| 狀態 | 開工：決策已定（Q1–Q7、Docker 混合做法），測試案例 T1–T11 已核准，實作中 |

---

## 開工

### 開工前補記

- Day 11 的 PR #13 已於 12/4 合併。
- 12/6 使用者決定把 Day 12（文件同步 + 安全 backlog）和 Day 13（回歸與收尾）**一起處理**，並新增一項需求：**讓學弟妹在自己電腦上把專案跑起來，步驟越簡單越好**。這是交接前的最後一個 Day。
- 12/6 使用者選擇 **Docker 混合做法**：伺服器與測試放進 Docker，Chrome Extension 留在主機上（保留 Windows Hello），見「架構背景 2」。

### 今日目標

1. 學弟妹在乾淨的電腦上，只要裝 **Docker Desktop 與 Chrome**，就能用 Extension 路線跑完整的 demo（含 Windows Hello）：`docker compose up` → 建置並載入 Extension → 開 `http://localhost:3000`。
2. 一行指令在容器裡跑完 CLAUDE.md 的全部必跑檢查，學弟妹不必在主機上裝 Python、uv、liboqs、Bun。
3. 升級 liboqs-python 0.16.0.2 + 原生 liboqs 0.16.0（Q2）。
4. 文件和程式的支援狀態一致（F18）：README、交接文件、架構說明、協議導覽都寫明五種演算法、依 Falcon 第三輪規格實作、-54/-55 是暫定編號、FIPS 206 發布後需遷移。
5. 安全 backlog 檢視並記錄（F19），不修。
6. 清掉一路累積、標註「Day 11／12 處理」的待辦。
7. 最後回歸（原 Day 13）：兩條路線 × 五種演算法的手動端到端，並勾選計畫書的完成標準。

### 架構背景

#### 1. 現在要把專案跑起來，難在哪裡

| 元件 | 需要什麼 | 難度 |
|---|---|---|
| RP Server、Python Authenticator | `uv sync`；liboqs-python 需要**原生 liboqs**（`~/_oqs/bin`） | **最難**：找不到 liboqs 時會在第一次 `import oqs` 時自己 `git clone` + `cmake` 編譯，需要 Git、CMake、C 編譯器；失敗訊息難懂 |
| Python Authenticator 的瀏覽器 | Playwright 的 Chromium | 中：要另外跑 `playwright install chromium`，README 沒寫 |
| 前端、Drizzle Studio | `bun install` | 易 |
| Chrome Extension | `bun install` + `bun run build`，再到 `chrome://extensions` 載入 `extension/dist` | 中：README 沒寫 |
| WASM（`pq_bridge.wasm`） | Emscripten 5.0.7 等 | **學弟妹不需要**：編好的 wasm 已在 git 裡（Day 7） |
| Extension 的 Windows Hello | native messaging host：只是 PowerShell 腳本（`extension/native-host/pq_uv_host_windows.ps1`），安裝時登錄到 Chrome，不需要編譯 | 易，但必須在主機上 |

#### 2. Docker 混合做法：哪些放進容器、哪些留在主機

| 元件 | 位置 | 理由 |
|---|---|---|
| RP Server | 容器 `rp`，連接埠 5005 對應到主機 | 只是網頁伺服器；liboqs 在映像檔建置時編好，學弟妹不必編譯 |
| 前端 | 容器 `frontend`，連接埠 3000 對應到主機 | 只是網頁伺服器；瀏覽器在主機上開 `http://localhost:3000`，所以 RP 的 `origin`、`rp_id` 預設值（`http://localhost:3000`、`localhost`）不必改 |
| Drizzle Studio | 容器 `studio`（選用，compose profile） | 和 RP 共用 `rp_server/data/` 資料夾（bind mount） |
| 全部必跑檢查 | 容器 `check`（`docker compose run --rm check`） | 測試本來就用 `NoopVerifier`，CI 也在 Linux 上跑 |
| Extension 建置 | 容器 `extension-build`，輸出到主機的 `extension/dist` | 主機連 Bun 都不用裝 |
| **Chrome Extension 本身** | **主機的 Chrome** | 簽章用 WASM，主機不需要 liboqs；Windows Hello 透過主機上的 native host |
| **Python Authenticator（Playwright 路線）** | **主機**（選用） | 需要 Windows Hello（主機 API，Linux 容器呼叫不到）且會開 Chromium 視窗讓人操作，容器裡沒有螢幕。定位改成「開發與測試工具」，需要的人用 `scripts/setup-windows.ps1` 在主機建置 |

學弟妹的 3 步（Extension 路線）：

```
步驟 1（一次性）：安裝 Docker Desktop（Windows 需 WSL2）與 Chrome
步驟 2：git clone 後執行
          docker compose up --build              → RP、前端起來
          docker compose run --rm extension-build → 產生 extension/dist
步驟 3：chrome://extensions 載入 extension/dist，開 http://localhost:3000
（選用）Windows Hello：powershell -File extension\scripts\setup-windows-hello.ps1 <Extension ID>
```

Windows Hello 的 native host 安裝腳本目前透過 `bun run setup:windows-hello` 呼叫，實際上只執行 PowerShell；README 改成直接用 `powershell -File` 呼叫，主機不必裝 Bun。

注意：`rp_server/data/` 以 bind mount 掛進容器，所以在本機（使用者的電腦）執行 `docker compose up` 時，RP 用的就是現有的 `rp.db`，和現在直接執行 RP 相同；不會另外寫入其他資料。

#### 3. liboqs-python 0.14.1 已被上游撤下（Q2：決定升級）

12/6 查證：

| 來源 | 結果 |
|---|---|
| `https://pypi.org/pypi/liboqs-python/0.14.1/json` | 404（Day 10 已發現） |
| GitHub `open-quantum-safe/liboqs-python` 的 tag | 只剩 `0.16.0`、`0.16.0.1`、`0.16.0.2`，0.14.1 的 tag 也不見了 |
| 鎖檔記錄的 wheel（files.pythonhosted.org） | 仍回 200，所以 `uv sync --locked` 與 CI 目前正常 |
| 原生 liboqs 的 tag | `0.14.0`、`0.15.0`、`0.16.0` 都在 |

風險：任何人執行 `uv lock`、`uv add`，就會被升到 0.16.0.2，原生 liboqs 版本對不上；若 wheel 檔案也被清掉，連 `uv sync --locked` 都會失敗。

**升級影響的原始碼比對**：

- liboqs 0.14.0 → 0.16.0：`src/sig/falcon` 只有 commit 80ceff02（`OQS_MEM_malloc` → `OQS_MEM_calloc`），演算法程式碼不變；`src/sig/ml_dsa` 改用 mldsa-native（2959f1a4、c343814f、ca732f39）。WASM 固定的 33815beb 已在 c343814f 之後，比 0.16.0 只少 16 個 commit，其中只有 ca732f39（mldsa-native beta → beta2）動到 ML-DSA。
- liboqs-python 0.14.1 → 0.16.0.2：`Signature` 的 API 不變；`verify()` 遇到長度不對的公鑰改丟 `ValueError`（RP 註冊時已檢查公鑰長度，Day 3）；自動安裝不再退回其他 tag；import 時多印一行 faulthandler 的 log。

**隔離環境試跑（12/6，使用者同意）**：在暫存資料夾用 MinGW 編譯 liboqs 0.16.0（tag commit 5a1a854b，參數同 CI，加 `-DCMAKE_WINDOWS_EXPORT_ALL_SYMBOLS=TRUE`），另建 venv 安裝 liboqs-python 0.16.0.2，以 `OQS_INSTALL_PATH` 指向它；專案的 `.venv`、`uv.lock`、`~/_oqs` 都沒有變動。

| 檢查 | 0.14（現況） | 0.16（試跑） |
|---|---|---|
| `uv run pytest` | 145 passed | 145 passed，沒有版本不符警告 |
| native Falcon KAT（512／1024 各 100 筆） | 通過 | 通過 |
| WASM 簽章 → Python 驗章（五種演算法） | 通過 | 通過 |
| 0.14 產生的金鑰：0.16 驗 0.14 的簽章、用舊私鑰簽新簽章 | — | 五種演算法都成功 |
| 0.16 用舊私鑰做出的簽章，交給 0.14 驗章 | 五種演算法都成功 | — |

結論：升級後既有測試、官方 KAT、舊憑證都不受影響。附帶發現：`~/_oqs` 現有的 liboqs 是用 MinGW（`C:\mingw64` 的 gcc）編譯的，不是 Visual Studio，所以主機版 setup 腳本的工具清單用 MinGW 即可。

#### 4. `rp_server/app.py` 為什麼 import 就會開資料庫

模組最後一行 `app = create_app()` 在 import 時就以預設設定執行 `Database(settings).create_all()`，開啟 `rp_server/data/rp.db`（`day-05.md` 待辦）。Flask CLI 在模組裡找不到 `app` 變數時，會自動呼叫名為 `create_app` 的工廠函式，所以拿掉這一行後，`flask --app rp_server.app run` 仍然可以用；`python -m rp_server.app` 改在 `if __name__ == "__main__":` 裡建立 app。（`rp_server/config.py` import 時會建立 `rp_server/data/` 空資料夾，這是既有行為，T3 只檢查 `rp.db`。）

### 決策（12/6 使用者回答）

| 編號 | 問題 | 決定 |
|---|---|---|
| Q1 | Day 12 與 Day 13 合併成一個分支、一個 PR？ | 是，分支 `day-12` |
| Q2 | liboqs-python 怎麼處理？ | **升級**到 0.16.0.2 + 原生 liboqs 0.16.0（依據：架構背景 3 的比對與試跑） |
| Q3 | 同意修改 `CLAUDE.md`？ | 同意：環境段落改成通用寫法（Docker 優先、主機建置為選用），加上交接說明 |
| Q4 | CI 加建置驗證？ | 同意。改用 Docker 後，改為新增一個 CI 工作：建置映像檔並執行 `check` 容器（取代原本規劃的 `windows-latest` 工作） |
| Q5 | 整合測試不模擬 user handle 轉換？ | 同意，只記錄理由（RP 目前不檢查 userHandle，模擬它不會多驗證任何東西） |
| Q6 | 主機版 setup 腳本缺工具時？ | 預設列出 winget 指令後停止；`-InstallTools` 參數才直接安裝 |
| Q7 | 學弟妹的平台？ | 以 Windows 為主。Docker 部分在 mac 上相同；mac 的 Touch ID native host 已有現成腳本，README 列出但註明「未在 mac 上驗證」 |
| — | 建置方式 | **Docker 混合做法**（架構背景 2）。Docker 屬新增工具，使用者 12/6 同意 |

### 預計修改

| 編號 | 檔案 | 修改 | 目的 |
|---|---|---|---|
| A1 | `docker/rp.Dockerfile`（新增） | 第一階段用 Debian 編譯 liboqs 0.16.0 到 `/root/_oqs`；第二階段 `uv sync --locked`，啟動 `flask --app rp_server.app run --host 0.0.0.0 --port 5005` | RP 與 Python 測試的執行環境 |
| A2 | `docker/node.Dockerfile`（新增） | Bun 1.3.10（和 CI 相同版本），安裝 frontend、extension、drizzle 的相依套件 | 前端、Extension 建置、Drizzle Studio |
| A3 | `docker-compose.yml`（新增） | 服務 `rp`、`frontend`、`studio`（profile）、`extension-build`（profile）、`check`（profile） | 一行啟動 |
| A4 | `.dockerignore`（新增） | 排除 `.venv`、`node_modules`、`extension/emsdk`、`extension/.deps`、`dist`、`rp_server/data`、`authenticator/data` | 映像檔不帶入第三方資料夾與使用者資料 |
| A5 | `scripts/setup-windows.ps1`（新增） | 主機版建置（Python 路線用）：檢查 Git、uv、CMake、MinGW；編譯 liboqs 0.16.0 到 `~/_oqs`（已存在就跳過）；`uv sync --locked`、`playwright install chromium`；煙霧測試 | 選用 |
| A6 | `README.md` | 重寫「快速開始」為 Docker 3 步；兩條路線的定位；Windows Hello 選用設定；主機版建置；常見問題 | F18、交接 |
| A7 | `.github/workflows/ci.yml` | 新增 `docker` 工作：`docker compose build` 並執行 `check`；Python 工作的 `LIBOQS_VERSION` 改為 0.16.0 | Q4 |
| B1 | `pyproject.toml`、`uv.lock` | liboqs-python 改為 `>=0.16.0.2`，`uv lock --upgrade-package liboqs-python`（只升這一個套件） | Q2 |
| B2 | 本機 `~/_oqs` | 重新編譯 liboqs 0.16.0（MinGW，參數同 CI）覆蓋 0.14.0；先備份成 `~/_oqs-0.14.0` | Q2；本機測試用 |
| C1 | `rp_server/tests/` | origin 檢查的回歸測試（註冊、登入各一） | `day-05.md` 待辦 |
| C2 | `rp_server/app.py` | 拿掉模組層的 `app = create_app()` | `day-05.md` 待辦 |
| C3 | `frontend/src/**/*.test.ts` | `orderPubKeyCredParams()` 不修改輸入的測試 | `day-05.md` 待辦 |
| C4 | （不改程式） | 整合測試不模擬 user handle 轉換，理由記入完工段落 | `day-05.md` 待辦，Q5 |
| D1 | `codex/docs/FALCON_INTEGRATION_HANDOVER.md` | 改寫成「現況交接」：已完成什麼、怎麼建置（Docker）、怎麼測、已知風險、**下一步：FIPS 206 遷移 SOP** | F18；學弟妹最先讀的文件 |
| D2 | `extension/README.md` | 改為支援五種演算法；註明建置需要整個 repo（import `shared/pq-algorithms.json`） | `day-06.md` 待辦 |
| D3 | `codex/ARCHITECTURE_EXPLAINED.md`、`codex/PROTOCOL-GUIDE.html` | 對照現在的程式更新（FN-DSA、共用表、Signal API、Docker 啟動）；名詞表補 Padded 說明、Docker 相關名詞 | F18；`day-02.md` 待辦 |
| D4 | `shared/pq-algorithms.json` 的 `description` | 752／1462 的依據改為參考實作 `falcon.h` 的 `FALCON_SIG_COMPRESSED_MAXSIZE` | `day-07.md` 待辦（只改說明文字，不改數值） |
| D5 | Day 4–6 工作紀錄與程式註解 | §6.3.2 第 2 步 → WebAuthn Level 2 §6.3.2 第 7 步 | `day-06.md` 待辦 |
| D6 | `codex/REPORTS.md` | Decision Log 補 Day 11、Day 12 的決策（Q1–Q7、Docker、D4 修訂為「Python 端升到 0.16.0」） | 文件維護 |
| D7 | `CLAUDE.md` | 環境注意事項改成通用寫法；必跑清單補「也可用 `docker compose run --rm check`」；交接說明 | Q3 |
| D8 | `codex/FN-DSA-PLAN.md` | 版本資訊、D4 修訂；勾選 Day 12、Day 13 與第 7 節完成標準 | 原 Day 13 |
| E1 | `codex/SECURITY_REPORTS/` | 新增 008 起的報告並更新 README 索引：`/credentials/status` 無登入檢查、Python 清單未依網站過濾、`soft-auto` 的 UV 旗標、RP 不檢查 signCount 遞增、Falcon AVX2 的常數時間說明、開放 localhost 的範圍、Docker 對外連接埠（只綁 127.0.0.1） | F19，只記錄不修 |
| F1 | `codex/worklog/day-12.md` | 回歸端到端清單（R0–R6）與結果 | 原 Day 13 |

### 測試案例（已核准）

| 編號 | 情境 | 預期結果 | 依據 |
|---|---|---|---|
| T1 | 註冊：`clientDataJSON.origin` 改成 `http://evil.example`，其他都正確 | RP 回 400，DB 沒有新增憑證 | WebAuthn Level 2 §7.1 第 9 步（origin 必須是 RP 預期的 origin）；`day-05.md` 待辦 |
| T2 | 登入：assertion 的 `clientDataJSON.origin` 改成 `http://evil.example`，簽章用真的私鑰重新簽過 | RP 回 400，signCount 不更新 | WebAuthn Level 2 §7.2 第 13 步；`day-05.md` 待辦 |
| T3 | 在暫存資料夾當工作目錄的子行程裡 `import rp_server.app` | 沒有產生或開啟任何 `rp.db` | `day-05.md` 待辦；CLAUDE.md「不動使用者的資料檔」 |
| T4 | 呼叫 `orderPubKeyCredParams()`，傳入的 RP 清單先 `Object.freeze`，並在呼叫後和原本的複本比較 | 不丟錯誤，傳入的陣列內容和順序都沒變 | `day-05.md` 待辦（函式的契約：只回傳新陣列） |
| T5 | 升級後：`liboqs-python` 與原生 liboqs 版本 | pytest 裡檢查 `oqs.oqs_version()` 的主次版本等於 `liboqs-python` 套件的主次版本（0.16）；全部測試通過，含 native Falcon KAT 100/100 | Q2；liboqs-python 自己在版本不符時會警告（`oqs.py` 的版本檢查）；Falcon Round 3 官方 KAT |
| T6 | 乾淨 clone 後 `docker compose up --build` | `http://localhost:5005/health` 回 `{"status": "ok"}`；`http://localhost:3000` 回 200 | 今日目標 1 |
| T7 | `docker compose run --rm check` | 容器內跑完 CLAUDE.md 必跑清單（pytest、ruff、extension／frontend 的 bun test、typecheck、lint、`bun test tests/kat`），全部通過，結束碼 0 | 今日目標 2；CLAUDE.md「每次 commit 前必須全部通過」 |
| T8 | `docker compose run --rm extension-build` | 主機上產生 `extension/dist/manifest.json` 與 `extension/dist/wasm/pq_bridge.wasm`，且 wasm 和 git 裡的 `extension/public/wasm/pq_bridge.wasm` 逐 byte 相同 | 今日目標 1；Day 7 的 wasm 是唯一來源 |
| T9 | CI 的 `docker` 工作 | 在 GitHub 的乾淨機器上建置映像檔並通過 T7 | Q4 |
| T10 | 主機版 `setup-windows.ps1 -OqsPath <暫存資料夾>`，執行兩次；以及把 `cmake` 從 PATH 拿掉再執行 | 第一次結束碼 0 且煙霧測試成功；第二次跳過 liboqs 編譯；缺 CMake 時結束碼不為 0，訊息寫出缺少的工具與 winget 指令 | Q6；腳本要能重複執行 |
| T11 | 檢查 `README.md` 與交接文件 | 共用表裡五種演算法的名稱和 COSE 編號都有出現；都寫明「暫定」與「FIPS 206」 | F18 驗收標準「文件與程式支援狀態一致」 |

#### 關於紅燈

- T3：現在應該是紅燈（import 時會建立 `rp.db`）。
- T5：在升級前執行，主次版本是 0.14，預期值 0.16 → 紅燈（預期值取自 Q2 的決定，不是程式輸出）。
- T11：做成 pytest（讀檔比對共用表），README 目前沒有 FN-DSA → 紅燈。
- T1、T2、T4 是**既有行為的回歸測試**，實作前就會通過，沒有程式要改；依 `day-05.md` 的審查結果，以破壞檢查證明有效。
- T6–T10 測的是新的 Docker 設定與腳本，實作前檔案不存在，必然失敗；以實際執行（T6–T8、T10）與 CI（T9）驗證，結果記入完工段落。

#### 預計做的破壞檢查

- T1／T2：分別拿掉 `rp_server/services.py` 註冊、登入的 origin 檢查 → 對應測試要失敗。
- T3：把 `app = create_app()` 放回去 → 要失敗。
- T4：把函式改成就地排序 → 要失敗。
- T5：把 `OQS_INSTALL_PATH` 指向備份的 0.14.0 → 要失敗。
- T11：從 README 刪掉 FN-DSA-1024 那一列 → 要失敗。

### 回歸端到端清單（原 Day 13，使用者以真的 Windows Hello 執行）

| 編號 | 步驟 | 預期結果 |
|---|---|---|
| R0 | （建議）請一位學弟妹在自己的電腦上，只看 README 從零建置 | 能跑到 R2；卡住的地方回饋到 README |
| R1 | Python 路線（主機，liboqs 0.16）：五種演算法各註冊 + 登入一次 | 都成功，DB 的 `algorithm` 正確 |
| R2 | Extension 路線（RP、前端在 Docker；`native-windows-hello`）：五種演算法各註冊 + 登入一次 | 都成功，`chrome.storage` 與 DB 的 `algorithm` 正確 |
| R3 | RP 的 `hosted_algorithms` 改成不含 FN-DSA，前端選 FN-DSA | 直接顯示錯誤，不跳出 Windows Hello（`day-05.md` 待辦） |
| R4 | 在 Drizzle Studio（`studio` 容器）刪掉帳號，兩條路線各按一次 Refresh | 清單與 Authenticator 都只剩 RP 認得的憑證（Day 11） |
| R5 | 升級前（0.14）在 Extension 與 Python 路線各註冊一張 ML-DSA-65 憑證（使用者名稱 `r5-ext`、`r5-py`，避免被 R4 的刪除與同步清掉），升級後登入 | 都成功（舊憑證相容） |

### 待辦清單（中途發現、今天不處理）

- （沿用 `day-06.md:157`）Extension 選項的「預設演算法」沒有作用，要刪掉或改文字；今天在交接文件列為已知問題，不改行為。
- （沿用 `day-05.md`）前端註冊後沒有顯示實際選到的演算法。
- （沿用 `day-11.md` 待辦 4–7）同步與註冊的時間差、ID 長度限制、注入腳本錯誤對應的自動化測試、過時註解：列入交接文件的已知問題。

### 對齊紀錄

12/6 介紹後的確認問題（使用者請 Claude 逐題說明，說明後核准測試案例 T1–T11）：

| 問題 | 說明重點 | 落差與補充 |
|---|---|---|
| 1. 主機沒裝 liboqs，Extension 為什麼能產生 Falcon 簽章？ | liboqs 已編成 `pq_bridge.wasm`（Day 7，進 git），由 Chrome 的 WASM 引擎執行，與作業系統無關；Python 路線則要透過 ctypes 呼叫主機的 `oqs.dll` | 無 |
| 2. RP 在容器裡，`origin` 為什麼不用改？改成 `8080:3000` 會怎樣？ | origin 由瀏覽器網址列決定（主機開 `http://localhost:3000`），容器內部位址不會寫進 clientDataJSON；`rp_id` 只看網域。改成 8080 時 RP 回 400 `Origin mismatch`（即 T1 的防護），Extension 也不信任該來源（Day 8） | README 註明不要改連接埠對應，列入常見問題 |
| 3. R5 為什麼要在升級前註冊？ | 要測「0.14 產生的憑證升級後能否登入」，舊憑證只能在升級前產生；ML-DSA 是這次換了實作的演算法 | 實作順序：B1、B2 之前 Claude 先停下，請使用者註冊；R4 會刪帳號並觸發 Day 11 同步，所以 **R5 改用另外的使用者名稱**（`r5-ext`、`r5-py`） |

使用者核准 T1–T11（12/6）。

---

## 完工

（實作後補上）
