# benchmark：後量子演算法參數與效能量測（Day 14）

國防部經由老師提出的需求：提供 Falcon-512/1024、Dilithium（ML-DSA）44/65/87、Kyber（ML-KEM）512/768/1024 的參數大小與實作數據，並註明程式語言與執行平台。這個資料夾放量測程式、原始數據與報告產生器。決策與過程見 `codex/worklog/day-14.md`。

> 用語：Falcon 與 ML-DSA 是數位簽章，沒有加密、解密或密文。報告把「加密時間」對應到簽章（Sign）或封裝（Encaps），「解密時間」對應到驗章（Verify）或解封裝（Decaps），「密文大小」對應到簽章大小或 ML-KEM 的密文大小。

## 資料夾

| 路徑 | 內容 |
|---|---|
| `algorithms.json` | 8 個演算法的規格值（參數、安全等級、大小、出處），是報告與測試預期值的唯一來源 |
| `spec.py` | 讀取 `algorithms.json` |
| `python/bench.py` | 平台 ①：liboqs-python 量測，另量 liboqs 單次取系統亂數的時間 |
| `python/stats.py` | 統計定義：中位數、平均、樣本標準差（n−1）、p95（nearest-rank） |
| `wasm/bench_bridge.c`、`wasm/build-bench-wasm.sh` | 平台 ②：量測用 WASM 的 C 橋接程式與建置腳本（不影響 Extension 的 `pq_bridge.wasm`） |
| `wasm/bench.wasm` | 編好的量測用 WASM（進 git，平常不必重編） |
| `wasm/bench-core.ts`、`wasm/page.ts`、`wasm/index.html`、`wasm/serve.ts` | WASM 量測核心、瀏覽器頁面與本機伺服器 |
| `native/build-and-run.ps1`、`native/parse_speed.py` | 平台 ③：編譯並執行 liboqs 官方 `speed_sig`／`speed_kem`，把輸出轉成 JSON |
| `results/` | 三個平台的量測結果（`python.json`、`wasm.json`、`native.json`）與原生工具的原始輸出 |
| `report/make_report.py` | 產生 Word 報告與長條圖到 `report/output/`（不進 git） |
| `tests/`、`wasm/*.test.ts` | 測試 T1–T9 |
| `.build/` | 下載的 liboqs 0.16.0 原始碼與編譯產物（不進 git） |

## 重現步驟（Windows，於專案根目錄）

量測前：接上電源、Windows 電源模式設為「最佳效能」、關閉其他程式。量測期間不要操作電腦。

1. **WASM（Chrome）**：`bun benchmark/wasm/serve.ts`，用 Chrome 開 `http://localhost:8787`，確認頁面顯示「跨來源隔離：已啟用」，把視窗最大化並保持在前景，按「開始量測」，約 3–5 分鐘。結果自動寫入 `results/wasm.json`。完成後關閉伺服器。
2. **Python**：`uv run python -m benchmark.python.bench`（約 1 分鐘）。
3. **原生 C**：`powershell -File benchmark\native\build-and-run.ps1`（第一次會下載 liboqs 0.16.0 原始碼並編譯，需要 Git、CMake、MinGW）。
4. **報告**：`uv run python -m benchmark.report.make_report`，輸出到 `benchmark/report/output/`。
5. 檢查：`uv run pytest benchmark/tests` 與 `bun test benchmark`（T8 會檢查三個結果檔齊全、T9 會檢查報告內容）。

各步驟三個平台不要同時執行，以免互相干擾。

### 重編量測用 WASM（平常不需要）

在 Git Bash 執行 `bash benchmark/wasm/build-bench-wasm.sh`。需要 Emscripten 5.0.7（預設 `C:\emsdk`，可用 `EMSDK_DIR` 指定）、CMake、MinGW 的 `mingw32-make`。重編後要通過 `bun test benchmark` 與 `uv run pytest benchmark/tests`。

## 解讀數據前要知道的事

- **Windows 上的亂數成本**：liboqs 只有以 MSVC 編譯時才使用 `BCryptGenRandom`；本專案以 MinGW 編譯，走 `CryptAcquireContext` + `CryptGenRandom`，每次取亂數約 80 µs。需要亂數的運算（金鑰產生、簽章、封裝）在 Python 與原生 C 都包含這段時間，WASM 不受影響。
- **AVX2 範圍**：liboqs 在 Windows 上只對 Falcon 編入 AVX2 實作；ML-DSA、ML-KEM 的 AVX2 版本只在 Linux、macOS 編入，所以在 Windows 上這兩個演算法的原生 C 與 WASM 速度接近。
- **WASM 的 Falcon**：可攜式 Falcon 實作以整數模擬浮點數，WASM 的 Falcon 簽章比原生 C（AVX2 硬體浮點）慢約 9–13 倍。
- **原生 C 的時間欄位**：官方工具在 Windows 上的「Time (us)」以 `GetSystemTime` 計時（精度 1 ms），「CPU cycles」欄其實是 `QueryPerformanceCounter` 計數；`parse_speed.py` 以計數 ÷ 頻率換算 µs（`qpcMeanUs`）。
- **混合架構 CPU**：i7-13620H 有效能核心與節能核心。若同一運算的中位數遠大於最小值、分成快慢兩群，重新量測一次再比較。
- **Falcon 標準**：FIPS 206 尚未公布，這裡的 Falcon 是 Round 3 規格 v1.2（liboqs 0.16.0）。
