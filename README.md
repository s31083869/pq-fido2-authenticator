# PQ FIDO2 Authenticator

> 第一次接觸本專案？請先用瀏覽器開啟 [協議導覽](codex/PROTOCOL-GUIDE.html)，從零了解 WebAuthn 的流程、後量子演算法與程式碼位置。接手開發前請讀 [交接文件](codex/docs/FALCON_INTEGRATION_HANDOVER.md) 與協作守則 [CLAUDE.md](CLAUDE.md)。

把後量子（Post-Quantum, PQ）簽章演算法接進 WebAuthn／FIDO2 註冊與登入流程的概念驗證（PoC）。包含一個 RP Server（網站後端）、一個前端 demo 網頁，以及兩種 Authenticator：Chrome Extension 與 Python Authenticator。

## 支援的演算法

| 名稱 | COSE 編號 | liboqs 名稱 | 狀態 |
|---|---:|---|---|
| ML-DSA-44 | -48 | `ML-DSA-44` | 正式標準（FIPS 204；COSE 編號依 RFC 9964） |
| ML-DSA-65 | -49 | `ML-DSA-65` | 正式標準（FIPS 204；COSE 編號依 RFC 9964） |
| ML-DSA-87 | -50 | `ML-DSA-87` | 正式標準（FIPS 204；COSE 編號依 RFC 9964） |
| FN-DSA-512 | -54 | `Falcon-512` | **暫定** |
| FN-DSA-1024 | -55 | `Falcon-1024` | **暫定** |

- 演算法清單只有一份來源：[`shared/pq-algorithms.json`](shared/pq-algorithms.json)，RP、Python Authenticator、Extension 都讀這份表。
- **FN-DSA 是依 Falcon 原作者提交給 NIST 的第三輪規格（Specification v1.2）實作，不是 FIPS 206**：NIST 尚未發布 FIPS 206，而且已公告會修改原規格。-54／-55 是 IETF 草案 draft-ietf-cose-falcon 申請中的編號，IANA 尚未分配，所以標為暫定。FIPS 206 發布後需要遷移，步驟見[交接文件](codex/docs/FALCON_INTEGRATION_HANDOVER.md)。
- 密碼學運算都由 [liboqs](https://github.com/open-quantum-safe/liboqs) 負責：Python 端用原生 liboqs 0.16.0 + liboqs-python 0.16.0.2，Extension 端用編譯成 WebAssembly 的 liboqs。

## 兩種 Authenticator

| | Chrome Extension（建議） | Python Authenticator |
|---|---|---|
| 是什麼 | 掛在 Chrome 裡的軟體 Authenticator，接管網頁的 `navigator.credentials` | 用 Playwright 開一個 Chromium 視窗，把 WebAuthn 請求轉給 Python 處理 |
| 簽章 | WebAssembly 版 liboqs（已編好，放在 git 裡） | 主機上的原生 liboqs |
| 主機需要 | Chrome | Python、uv、原生 liboqs（要編譯） |
| 定位 | **成品與 demo** | 開發與測試工具：改協議邏輯時最快驗證 |

## 快速開始（Docker，建議）

RP Server 與前端跑在 Docker 容器裡，Extension 跑在主機的 Chrome。主機只需要 **Docker Desktop** 與 **Chrome**，不必安裝 Python、liboqs 或 Bun。

### 步驟 1：安裝工具（只要做一次）

```powershell
winget install --id Docker.DockerDesktop -e
winget install --id Git.Git -e
```

- 安裝 Docker Desktop 後要重新開機一次，並先開啟 Docker Desktop 讓它完成初始設定。Windows 版需要 WSL2，安裝程式會引導；若出現「虛擬化未啟用」，要到 BIOS 開啟 Intel VT-x／AMD-V。
- Chrome 請自行安裝。
- macOS：安裝 [Docker Desktop for Mac](https://docs.docker.com/desktop/setup/install/mac-install/) 與 Chrome 即可，下面的指令相同。

### 步驟 2：啟動 RP 與前端、建置 Extension

```powershell
git clone <本 repo 的網址>
cd pq-fido2-authenticator
docker compose up --build
```

第一次會花幾分鐘建置映像檔（包括編譯 liboqs）。看到前端印出 `Ready` 後，**另開一個 PowerShell 視窗**，在同一個資料夾執行：

```powershell
docker compose run --rm extension-build
```

完成後會產生 `extension/dist` 資料夾。

### 步驟 3：載入 Extension，開始使用

1. Chrome 開啟 `chrome://extensions`，打開右上角的「開發人員模式」。
2. 按「載入未封裝項目」，選 `extension/dist` 資料夾。
3. 開啟 <http://localhost:3000>，選演算法，輸入使用者名稱，按 Register、再按 Authenticate。

預設不需要 Windows Hello（Extension 的 UV mode 預設為 `soft-auto`，不做使用者驗證）。要用 Windows Hello 請看下一節。

停止：在步驟 2 的視窗按 `Ctrl+C`，或執行 `docker compose down`。

### 選用：Windows Hello

1. 在 `chrome://extensions` 找到本 Extension 的 ID（一串 32 個小寫字母）。
2. 在專案資料夾執行（把 `<ID>` 換成上一步的 ID）：

   ```powershell
   powershell -ExecutionPolicy Bypass -File extension\scripts\setup-windows-hello.ps1 <ID>
   ```

3. 回到 `chrome://extensions` 重新載入 Extension，打開 Extension 的選項頁，把 `UV mode` 改成 `native-windows-hello`。

macOS 的 Touch ID 有對應的腳本（`extension/scripts/setup-touch-id-uv-macos.sh`，UV mode 選 `native-touch-id`），但交接時尚未在 mac 上驗證。

### 選用：查看資料庫（Drizzle Studio）

```powershell
docker compose up studio
```

瀏覽器開 <https://local.drizzle.studio>（不要用容器紀錄裡印出的 `?host=0.0.0.0` 網址），可以看到 RP 資料庫（`rp_server/data/rp.db`）的內容，也可以直接刪除帳號來測試同步功能。

## 跑測試

```powershell
docker compose run --rm check
```

在容器裡跑完 [CLAUDE.md](CLAUDE.md) 規定的全部必跑檢查（pytest、ruff、Extension 與前端的測試、官方 KAT），最後印出「全部通過」。改了程式不必重建映像檔：容器直接使用你資料夾裡的程式碼。

## Python 路線（選用，在主機上執行）

Python Authenticator 需要主機的 Windows Hello，而且會開一個 Chromium 視窗讓人操作，所以要在主機上執行。

### 建置

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup-windows.ps1
```

腳本會檢查需要的工具（Git、uv、CMake、MinGW），缺少時列出要執行的 `winget` 指令（加上 `-InstallTools` 則直接安裝）；接著編譯 liboqs 0.16.0 到 `~/_oqs`、安裝 Python 相依套件與 Playwright 的 Chromium，最後跑一次 Falcon 簽章驗章確認環境可用。可以重複執行。

### 執行

RP 與前端可以用 Docker（`docker compose up`），也可以直接在主機上執行（另外需要 [Bun](https://bun.sh)：`winget install --id Oven-sh.Bun -e`）：

```powershell
uv run flask --app rp_server.app run --port 5005 --debug   # 終端機 1：RP Server，在專案根目錄執行
cd frontend; bun install; bun dev                           # 終端機 2：前端
```

最後啟動 Python Authenticator：

```powershell
uv run python -m authenticator --url http://localhost:3000   # 在專案根目錄執行
```

它會開一個 Chromium 視窗並載入前端，註冊與登入時會跳出 Windows Hello。

## 常見問題

| 狀況 | 原因與解法 |
|---|---|
| 註冊時 RP 回 `Origin mismatch` | 瀏覽器網址必須是 `http://localhost:3000`。WebAuthn 的 origin 由瀏覽器網址決定，RP 只接受這個值，Extension 也只信任這個來源。**不要修改 `docker-compose.yml` 的連接埠**，也不要用 `127.0.0.1` 開頁面 |
| `docker compose` 說連不到 Docker | Docker Desktop 沒有開。先開啟 Docker Desktop，等左下角顯示 Engine running |
| 改了 `package.json` 或 `pyproject.toml` 之後出現找不到套件 | 相依套件裝在映像檔裡，要重建：`docker compose build`，再用 `docker compose up -V` 啟動（`-V` 會換掉舊的 node_modules） |
| Extension 沒有反應 | 重新建置 Extension 後，要到 `chrome://extensions` 按重新載入；頁面也要重新整理 |
| 頁面右側顯示 `Authenticator bridge not connected` | Extension 沒有載入，或頁面不是 `http://localhost:3000` |
| 要升級 liboqs 或 liboqs-python | Python 套件、原生 liboqs（`docker/Dockerfile`、`scripts/setup-windows.ps1`、CI）的主次版本必須一致，並且要通過官方 KAT 測試。先讀交接文件 |

## 文件導覽

| 文件 | 內容 |
|---|---|
| [`codex/PROTOCOL-GUIDE.html`](codex/PROTOCOL-GUIDE.html) | 協議導覽：從零理解 WebAuthn 與本專案，第 11 章是名詞表 |
| [`codex/docs/FALCON_INTEGRATION_HANDOVER.md`](codex/docs/FALCON_INTEGRATION_HANDOVER.md) | 交接文件：現況、架構、已知問題、FIPS 206 遷移步驟 |
| [`codex/ARCHITECTURE_EXPLAINED.md`](codex/ARCHITECTURE_EXPLAINED.md) | 程式架構說明 |
| [`CLAUDE.md`](CLAUDE.md) | 協作守則：流程、測試要求、Git 規則 |
| [`codex/FN-DSA-PLAN.md`](codex/FN-DSA-PLAN.md)、[`codex/worklog/`](codex/worklog/) | FN-DSA 整合計畫與每天的工作紀錄 |
| [`codex/REPORTS.md`](codex/REPORTS.md) | 決策紀錄（Decision Log） |
| [`codex/SECURITY_REPORTS/`](codex/SECURITY_REPORTS/) | 已知的安全風險（PoC，尚未修補） |
| [`extension/README.md`](extension/README.md) | Extension 的細節：架構、重建 WASM、Touch ID |
