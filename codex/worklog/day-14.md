# Day 14：國防部需求，後量子演算法參數與效能量測報告

| 項目 | 內容 |
|---|---|
| 日期 | 2026-12-14 |
| 分支 | `day-14`（從 `origin/main` 6d81a06 開出） |
| 狀態 | 完工：T1–T9 全部通過，獨立審查已處理，待開 PR |

---

## 開工

### 開工前補記

- Day 12（含 Day 13）的 PR #14 已於 12/6 合併，補記用的 PR #15 也已合併，目前沒有未合併的 PR。
- FN-DSA 計畫（Day 1–13）已經完成。12/14 老師轉達國防部的新需求：提供 Falcon-512/1024、Dilithium 44/65/87 的參數大小與實作數據（加密時間、密文大小、金鑰大小、解密時間），並註明程式語言與執行平台，最後整理成一份文件。使用者確認 Kyber 也要做。
- 12/14 已與使用者逐題確認範圍（下表「決策」），使用者要求**今天完成**，並放在**專用資料夾** `benchmark/`。

### 今日目標

1. 8 個演算法（ML-DSA-44/65/87、Falcon-512/1024、ML-KEM-512/768/1024）的參數表：規格值附出處，另列實測值。
2. 三個平台的時間量測：Python（liboqs-python）、WASM（Chrome）、原生 C（liboqs 官方 `speed_sig`／`speed_kem`），量 KeyGen、Sign／Encaps、Verify／Decaps 三項操作。
3. 產生一份繁體中文 Word 文件交給老師，內容涵蓋數據、程式語言與執行平台。
4. 量測程式放進 repo，任何人都能照 `benchmark/README.md` 重現。

### 架構背景

#### 1. 為什麼「加密／解密／密文」要換成別的用語

Falcon 與 ML-DSA（Dilithium）是**數位簽章**演算法，沒有加密、解密，也沒有密文；ML-KEM（Kyber）是**金鑰封裝機制（KEM）**，用公鑰「封裝」出一把共享秘密與一段密文，持有私鑰的一方再「解封裝」取回同一把秘密。國防部的用語應是沿用傳統加密的說法，文件採以下對應，並在第 1 章寫明理由：

| 國防部用語 | 簽章（ML-DSA、Falcon） | KEM（ML-KEM） |
|---|---|---|
| 金鑰大小 | 公鑰、私鑰大小 | 封裝金鑰 ek、解封裝金鑰 dk 大小 |
| 加密時間 | 簽章時間（Sign） | 封裝時間（Encaps） |
| 密文大小 | 簽章大小 | 密文大小（ciphertext） |
| 解密時間 | 驗章時間（Verify） | 解封裝時間（Decaps） |
| （另外補上） | 金鑰產生時間（KeyGen） | 金鑰產生時間、共享秘密大小（32 bytes） |

#### 2. 三個量測平台與它們跟專案的關係

| 平台 | 程式語言 | 執行環境 | 跟專案的關係 |
|---|---|---|---|
| ① Python | Python 3.10 呼叫 liboqs-python 0.16.0.2 → 原生 liboqs 0.16.0（`~/_oqs`，MinGW gcc 編譯，`OQS_DIST_BUILD`，執行時依 CPU 選用 AVX2 實作） | Windows 11 主機 | 就是 RP 與 Python Authenticator 用的同一份 liboqs |
| ② WASM | C（liboqs）→ Emscripten 5.0.7 編成 WebAssembly，由 JavaScript 呼叫 | 使用者的 Chrome | 與 Extension 相同的編譯方式；但 Extension 的 `pq_bridge.wasm` 只有 5 個簽章演算法、沒有驗章函式，所以**另外編一份只給量測用的 WASM**，不碰 `pq_bridge.wasm` |
| ③ 原生 C | C，liboqs 0.16.0 官方 `speed_sig`／`speed_kem` | Windows 11 主機（MinGW gcc 15.2.0） | 基準值：看出 Python 包裝與 WASM 各多花多少時間 |

三個平台都在同一台電腦上量：Intel Core i7-13620H、約 32 GB 記憶體、Windows 11 Home 10.0.26300。

#### 3. 為什麼不用專案現有的 liboqs 編出量測工具

- `~/_oqs` 用 `OQS_BUILD_ONLY_LIB=ON` 編譯，沒有 `speed_sig`／`speed_kem`。
- 做法：下載 liboqs **0.16.0** 原始碼（與專案相同版本，不算新增或升級依賴），在 `benchmark/.build/`（不進 git）用與 `scripts/setup-windows.ps1` 相同的參數編譯，只拿掉 `OQS_BUILD_ONLY_LIB`。**不安裝**到 `~/_oqs`。
- 量測用 WASM 也用這份 0.16.0 原始碼，用 Emscripten 5.0.7（`C:\emsdk`，Day 7 已安裝）另外編譯，WASM 不支援 AVX2，所以只會用到 C 的 reference／portable 實作。

#### 4. 規格值的出處（測試的預期值都從這裡來，不抄程式輸出）

| 演算法 | 參數 | 大小 | 出處 |
|---|---|---|---|
| ML-DSA-44 | 等級 2；q = 8380417、d = 13、(k,l) = (4,4)、η = 2、τ = 39、γ1 = 2^17、γ2 = (q−1)/88、β = 78、ω = 80 | pk 1312、sk 2560、簽章 2420 | FIPS 204 Table 1、Table 2 |
| ML-DSA-65 | 等級 3；(k,l) = (6,5)、η = 4、τ = 49、γ1 = 2^19、γ2 = (q−1)/32、β = 196、ω = 55 | pk 1952、sk 4032、簽章 3309 | 同上 |
| ML-DSA-87 | 等級 5；(k,l) = (8,7)、η = 2、τ = 60、γ1 = 2^19、γ2 = (q−1)/32、β = 120、ω = 75 | pk 2592、sk 4896、簽章 4627 | 同上 |
| Falcon-512 | 等級 1；n = 512、q = 12289 | pk 897、sk 1281、簽章上限 752（padded 版固定 666） | Falcon Round 3 規格 v1.2 第 3.11 節、Table 3.3；參考實作 `falcon.h` 的 `FALCON_SIG_COMPRESSED_MAXSIZE`；liboqs `docs/algorithms/sig/falcon.yml` |
| Falcon-1024 | 等級 5；n = 1024、q = 12289 | pk 1793、sk 2305、簽章上限 1462（padded 版固定 1280） | 同上 |
| ML-KEM-512 | 等級 1；n = 256、q = 3329、k = 2、η1 = 3、η2 = 2、du = 10、dv = 4 | ek 800、dk 1632、密文 768、共享秘密 32 | FIPS 203 Table 2、Table 3 |
| ML-KEM-768 | 等級 3；k = 3、η1 = 2、η2 = 2、du = 10、dv = 4 | ek 1184、dk 2400、密文 1088、共享秘密 32 | 同上 |
| ML-KEM-1024 | 等級 5；k = 4、η1 = 2、η2 = 2、du = 11、dv = 5 | ek 1568、dk 3168、密文 1568、共享秘密 32 | 同上 |

ML-DSA 與 Falcon 的大小也與共用演算法表 `shared/pq-algorithms.json` 一致。

#### 5. 量測方法

- 簽章與 KEM 的訊息：32 bytes 隨機值（FIDO2 實際簽的是 authData ‖ clientDataHash，長度相近）。
- Python 與 WASM：每項操作先暖機 100 次，再量 1000 次，每次單獨計時。統計值：中位數、平均、樣本標準差（除以 n−1）、p95（nearest-rank：排序後第 ⌈0.95·n⌉ 個），單位 µs。
- Falcon 簽章長度：記錄 1000 次簽章的最小、平均、最大值。
- 原生 C：用官方工具自己的方法（在固定時間內反覆執行，輸出次數、平均 µs、母體標準差、平均 CPU cycles），不另外改寫。
- 量測時接電源、Windows 電源模式設為「最佳效能」、關閉其他程式；這些條件寫進文件。

### 決策（12/14 使用者回答）

| 編號 | 問題 | 決定 |
|---|---|---|
| Q1 | 用語怎麼對應 | 照架構背景 1 的對應表，並在文件寫明理由 |
| Q2 | 是否包含 Kyber | 包含，用 ML-KEM-512/768/1024 |
| Q3 | 演算法版本 | ML-DSA 依 FIPS 204；Falcon 用 liboqs 的 Round 3 實作，主要數據用一般版，padded 版只列大小；註明 FIPS 206 尚未公布 |
| Q4 | 參數表欄位 | 規格值表（附出處）＋實測值表（Falcon 列簽章長度分布） |
| Q5 | 平台 | ① Python ② WASM ③ 原生 C；不量 Docker |
| Q6 | 方法 | 架構背景 5 |
| Q7 | WebAuthn 端到端時間 | 不量 |
| Q8 | 流程 | 當成 Day 14，照每日流程 |
| Q9 | 期限 | 今天完成 |
| Q10 | Kyber 版本與用語 | ML-KEM（FIPS 203），封裝／解封裝 |
| Q11 | 原生 C 基準值 | 同意下載 liboqs 0.16.0 原始碼，另外編譯一份只給量測用 |
| Q12 | WASM | 另外編一份只給量測用的 WASM，含 8 個演算法與驗章、封裝、解封裝 |
| Q13 | WASM 的瀏覽器 | 使用者在自己的 Chrome 執行量測頁面，結果下載成 JSON |
| Q14 | 資料夾 | `benchmark/`，結構見「預計修改」 |
| Q15 | 進 git 的範圍 | 程式與 JSON 數據 commit；Word 文件不 commit（列入 `.gitignore`），由使用者交給老師 |
| Q16 | 第二輪「不用」的意思 | 指 Q15：Word 文件不進 git |
| Q17 | 文件章節 | 1 摘要與用語對應／2 測試環境／3 參數表／4 實測大小／5 時間數據表／6 長條圖（對數刻度）／7 觀察與限制／8 附錄：方法與重現 |
| Q18 | 機器 | 這台 Windows 11 電腦，三個平台都在這裡量 |

### 預計修改

| 編號 | 檔案 | 修改 | 目的 |
|---|---|---|---|
| B1 | `benchmark/README.md`（新增） | 量測方法、重現步驟、資料夾說明 | 可重現 |
| B2 | `benchmark/algorithms.json`（新增） | 8 個演算法的規格值（參數、大小、安全等級、出處），以及 Falcon padded 的大小 | 參數表與測試預期值的唯一來源 |
| B3 | `benchmark/python/bench.py`（新增） | 用 liboqs-python 量 8 個演算法 × 3 項操作與實測大小，輸出 `results/python.json`（含環境資訊） | 平台 ① |
| B4 | `benchmark/python/stats.py`（新增） | 中位數、平均、樣本標準差、p95（nearest-rank） | 三個平台共用的統計定義 |
| B5 | `benchmark/wasm/bench_bridge.c`、`build-bench-wasm.sh`（新增） | 匯出 8 個演算法的 keygen、sign、verify、encaps、decaps 與大小查詢；用 liboqs 0.16.0 + Emscripten 5.0.7 編出 `benchmark/wasm/bench.wasm`（進 git，跟 `pq_bridge.wasm` 一樣不必每次重編） | 平台 ② |
| B6 | `benchmark/wasm/index.html`、`bench.ts`（新增） | 量測頁面：在 Chrome 執行、顯示進度、下載 `wasm.json`（含 Chrome 版本） | 平台 ② |
| B7 | `benchmark/native/build-and-run.ps1`（新增） | 下載 liboqs 0.16.0 到 `benchmark/.build/`、編譯 `speed_sig`／`speed_kem`、執行並把輸出轉成 `results/native.json` | 平台 ③ |
| B8 | `benchmark/report/make_report.py`（新增） | 讀三個 JSON 與 `algorithms.json`，產生 Word 文件（Q17 的 8 章）與長條圖 | 交付文件 |
| B9 | `benchmark/tests/`（新增） | 下方測試案例 T1–T9 | TDD |
| B10 | `benchmark/results/*.json`（新增） | 三個平台的原始數據 | 文件數據的來源 |
| B11 | `.gitignore` | 加入 `benchmark/.build/`、`benchmark/report/output/` | 編譯產物與 Word 文件不進 git |
| B12 | `pyproject.toml` | `testpaths` 加 `benchmark/tests`；新增依賴群組（見對齊問題 A1） | 守則：新增測試資料夾要同步加入 |
| B13 | `CLAUDE.md`、`.github/workflows/ci.yml`、`docker/check.sh` | ruff 路徑加 `benchmark`；必跑清單加 `bun test benchmark`（見對齊問題 A3） | 守則：新增測試資料夾要同步加入 |
| B14 | `codex/FN-DSA-PLAN.md` | 新增 Day 14 項目 | 分支對應計畫中的 Day |
| B15 | `codex/PROTOCOL-GUIDE.html` 第 11 章 | 名詞表加 ML-KEM、KEM、封裝／解封裝、benchmark 相關名詞 | 守則：新術語進名詞表 |

### 測試案例（已核准）

| 編號 | 情境 | 預期結果 | 依據 |
|---|---|---|---|
| T1 | 用 liboqs-python 對 8 個演算法各產生金鑰、簽章或封裝 | 公鑰／私鑰（ek／dk）、ML-DSA 簽章、ML-KEM 密文與共享秘密的長度，都等於架構背景 4 的規格值；Falcon 簽章長度 ≤ 上限 752／1462 | FIPS 203 Table 3、FIPS 204 Table 2、Falcon 規格 v1.2 第 3.11 節與 `falcon.h` |
| T2 | 用 liboqs-python 的 `Falcon-padded-512`／`Falcon-padded-1024` 簽 20 次 | 每次簽章長度都正好是 666／1280 | Falcon 規格 v1.2 Table 3.3（固定長度格式）；liboqs `falcon.yml` |
| T3 | `bench.py` 用少量次數（暖機 2、量 5）跑完 8 個演算法 | 每個被計時的簽章都能用對應公鑰驗章成功；每次解封裝得到的共享秘密都等於封裝時的共享秘密；輸出 JSON 有 8 個演算法 × 3 項操作 | FIPS 204 Verify 的正確性、FIPS 203 第 6 節（Decaps 取回相同共享秘密）；目的是證明計時的是真的運算 |
| T4 | `stats.py` 輸入 1, 2, …, 100 | 中位數 50.5、平均 50.5、樣本標準差 √(100·101/12) ≈ 29.0115、p95 = 95 | 統計定義（架構背景 5：樣本標準差除以 n−1、p95 用 nearest-rank） |
| T5 | `bun test` 載入 `bench.wasm`，對 8 個演算法各執行一次 | 大小都等於規格值（同 T1）；簽章 → 驗章成功；簽章改掉 1 byte 後驗章失敗；解封裝取回的共享秘密等於封裝時的共享秘密 | 同 T1、T3；改 1 byte 的檢查證明驗章函式真的有在驗 |
| T6 | `bench.wasm` 產生的 5 種簽章交給 liboqs-python 驗章；WASM 封裝的 3 種密文交給 liboqs-python 解封裝 | 全部驗章成功；解封裝取回的共享秘密與 WASM 封裝時相同 | 跨實作互通：證明量測用 WASM 跑的是同一套演算法（與 Day 7 的 WASM → Python 測試相同做法） |
| T7 | 把 liboqs `speed_sig`／`speed_kem` 的輸出交給 `build-and-run.ps1` 的轉換程式 | 8 個演算法 × 3 項操作都有平均 µs 與 CPU cycles；`liboqs version` 欄位是 0.16.0 | liboqs `tests/speed_sig.c`、`tests/ds_benchmark.h` 的輸出格式；Q11 |
| T8 | 檢查 `results/` 裡三個 JSON | 每個都有環境欄位（CPU、作業系統、程式語言、編譯器、函式庫版本；WASM 多 Chrome 版本）；8 個演算法 × 3 項操作都有數據；Python 與 WASM 的 n = 1000 | 今日目標 2、Q6、Q13 |
| T9 | 執行 `make_report.py`，用 python-docx 讀回產生的 Word 文件 | 有 Q17 的 8 個章節標題；用語對應表存在；8 個演算法名稱都出現；時間表格中隨機抽 10 個數字，都等於 JSON 裡的值 | Q17；文件的數字必須來自量測結果，不可手打 |

#### 關於紅燈

- T1、T2 不依賴新程式，實作前就會通過（liboqs 本身已經正確）。它們是**防護測試**，確認規格值表 `algorithms.json` 與 liboqs 一致；以破壞檢查證明有效。
- T3–T9 測的是新程式，實作前檔案不存在，必然失敗；紅燈結果記入完工段落。

#### 預計做的破壞檢查

- T1：把 `algorithms.json` 的 ML-KEM-768 密文大小改成 1087 → 要失敗。
- T3：讓 `bench.py` 驗章時改用另一把公鑰 → 要失敗。
- T4：把樣本標準差改成除以 n → 要失敗。
- T5：讓 `bench_bridge.c` 的驗章永遠回傳成功 → 改 1 byte 的檢查要失敗。
- T9：讓報告的某個數字四捨五入錯一位 → 要失敗。

### 待辦清單（中途發現、今天不處理）

1. **以 MSVC 重新編譯 Windows 的 liboqs 再量一次**：MinGW 編譯不走 `BCryptGenRandom`（`OQS_HAVE_BCRYPT` 只對 MSVC 定義），每次取亂數約 81 µs；報告第 7 章寫明「已列為後續待辦」。這會改到 `scripts/setup-windows.ps1`，影響專案本身的 Windows 環境，要先問使用者。
2. **在 Linux 上量一次原生 C 與 Python**：liboqs 的 ML-DSA、ML-KEM AVX2 實作只在 Linux、macOS 編入，Windows 數據沒有反映（報告第 7 章限制）。
3. **`benchmark/wasm/*.ts` 沒有型別檢查**：Extension 的 `bun run typecheck` 不涵蓋 `benchmark/`，CI 只跑 `bun test benchmark`，`page.ts`、`serve.ts` 的型別錯誤不會被發現（審查發現 9）。
4. **FIPS 206 公布後重量 Falcon（FN-DSA）**：格式可能改變，報告數據需要更新。

### 對齊紀錄

12/14 Claude 介紹今日內容（三個平台共用同一份 liboqs 0.16.0、差在呼叫方式與執行環境；測試分成「大小等於規格值」「計時的是真的運算」「文件數字來自量測」三類）後：

| 問題 | 使用者回答 | 判斷 |
|---|---|---|
| 為什麼 ML-KEM 有密文，簽章沒有？ | KEM 封裝會產生密文，簽章沒有 | 正確 |
| 「加密時間」在 Falcon、ML-KEM 各量什麼？ | Falcon 量簽章，ML-KEM 量封裝 | 正確 |
| 為什麼預期 WASM 比原生 C 慢？ | WASM 沒有 AVX2 | 正確 |
| T6 防的是什麼？ | 避免量到錯的演算法 | 正確 |

追加決定（12/14 使用者同意）：

| 編號 | 問題 | 決定 |
|---|---|---|
| A1 | 新增依賴 `python-docx`、`matplotlib` | 同意，放在新的 `bench` 依賴群組 |
| A2 | 原生 C 沒有中位數與 p95 | 照用官方工具輸出，文件中原生 C 的中位數、p95 標「—」並說明 |
| A3 | 修改 `CLAUDE.md` 必跑清單 | 同意：ruff 路徑加 `benchmark`，新增 `bun test benchmark`；CI 與 `docker/check.sh` 一併更新 |

**測試案例 T1–T9：使用者 12/14 核准。**

---

## 完工

### 實作中追加的決定（12/14 使用者同意）

| 編號 | 問題 | 決定 |
|---|---|---|
| A4 | 原生 C 工具在 Windows 上的「Time (us)」以 `GetSystemTime` 計時（精度 1 ms），標準差沒有意義 | 改用「CPU cycles」欄：它在 `_WIN32` 下其實是 QueryPerformanceCounter 計數（`tests/ds_benchmark.h`），除以頻率（10 MHz）換算 µs，存成 `qpcMeanUs`、`qpcStdevUs`；原始欄位保留供核對 |
| A5 | Python 與原生 C 的 KeyGen、Sign、Encaps 比 WASM 慢，原因是 liboqs 每次取系統亂數約 81 µs | 照實呈現並說明：另外量 `OQS_randombytes` 單次時間（Python 平台 1000 次），報告第 7 章解釋原因 |
| A6 | 第一次 WASM 量測數據分成快慢兩群（見「偏離與說明」3） | 重量 WASM 再比較；第二次數據一致，採用第二次 |
| A7（審查後） | WASM 計時器解析度 5 µs，中位數被量化 | 比較表、長條圖與倍數三個平台都改用平均；完整統計表仍列中位數與 p95 |
| A8（審查後） | `bench` 依賴群組列為 uv 預設群組（CI、Docker 與每個人都會安裝） | 同意列為預設，讓 CI 與 check 容器能跑 T9 |
| A9（審查後） | 報告第 2 章「接上電源、最佳效能、關閉其他程式」是否屬實 | 使用者確認三個平台量測時都成立 |

### 修改清單

| 檔案:行號 | 改了什麼 | 目的 | commit |
|---|---|---|---|
| `pyproject.toml:24-29, 43-53` | 新增 `bench` 依賴群組（python-docx、matplotlib）並列為預設群組；`testpaths` 加 `benchmark/tests`；ruff 排除 `benchmark/.build` | A1、A8；守則：新測試資料夾同步加入；ruff 不掃 liboqs 原始碼 | 4896374、105a9af、a133a0b |
| `uv.lock` | 鎖定 bench 群組的套件（只新增，沒有升級既有依賴） | A1 | 4896374 |
| `.gitignore:36-39` | 排除 `benchmark/.build/`、`benchmark/report/output/` | Q15：編譯產物與 Word 文件不進 git | 4896374 |
| `.dockerignore:18-19` | 排除 `benchmark/.build` | liboqs 原始碼不送進 Docker 建置 | efc4e50 |
| `benchmark/algorithms.json:1-94`、`benchmark/spec.py:16-31` | 8 個演算法的規格值（參數、安全等級、大小、出處）與 Falcon padded 大小；讀取函式 | 參數表與測試預期值的唯一來源 | 105a9af |
| `benchmark/python/stats.py:14-38` | `summarize`：中位數、平均、樣本標準差（n−1）、p95（nearest-rank）、最小、最大 | 架構背景 5 的統計定義 | 4896374 |
| `benchmark/python/bench.py:44-185` | `measure_signature`、`measure_kem`：只計時 liboqs 呼叫，每個簽章都驗章、每次解封裝都比對共享秘密，失敗即中止；記錄實測大小與 Falcon 簽章長度分布 | 平台 ①；T3 | d14c259 |
| `benchmark/python/bench.py:186-208` | `measure_system_random`：以 ctypes 呼叫 `OQS_randombytes` 量單次取亂數時間 | A5 | 4ab69b2 |
| `benchmark/python/bench.py:209-288` | 環境資訊；`windows_os_name`（組建號 ≥ 22000 寫 Windows 11）、`avx2_note`（AVX2 說明只在 Windows 寫「只有 Falcon」） | 報告第 2 章；審查發現 6、10 | d14c259、37b3d0f、03dc135 |
| `benchmark/python/bench.py:289-329` | `run_benchmark` 與命令列 | 輸出 `results/python.json` | d14c259 |
| `benchmark/native/build-and-run.ps1:1-90` | 下載 liboqs 0.16.0 並核對 tag commit、以與 `setup-windows.ps1` 相同參數編譯 `speed_sig`／`speed_kem`、每項操作跑 3 秒、傳入 QPC 頻率與已核對的 commit；作業系統名稱與另兩個平台同寫法 | 平台 ③；A4；審查發現 5 | a133a0b、355b6bc、03dc135 |
| `benchmark/native/parse_speed.py:35-77` | `parse_speed_output`：解析工具輸出（多段 Configuration、BOM、keypair→keygen） | T7 | a133a0b |
| `benchmark/native/parse_speed.py:78-147` | `build_native_result`：檢查版本 0.16.0 與 8×3 齊全、QPC 換算 µs、記錄已核對的 commit | T7、A4、審查發現 5 | a133a0b、355b6bc、03dc135 |
| `benchmark/wasm/bench_bridge.c:1-104`、`build-bench-wasm.sh:1-57` | 量測用 WASM 的 C 匯出函式與建置腳本（只編 8 個演算法，Emscripten 5.0.7 -O3，STANDALONE_WASM） | 平台 ②；不碰 Extension 的 `pq_bridge.wasm` | 4e5dd6a |
| `benchmark/wasm/bench.wasm` | 編好的量測用 WASM（288,152 bytes） | 平台 ② | 4e5dd6a |
| `benchmark/wasm/bench-core.ts:51-415` | `summarize`（與 Python 同定義）、`WasmBench`、`measureSignature`、`measureKem`（只計時 WASM 呼叫，含正確性檢查）、`runAll`、`timerResolutionMs` | 平台 ② | 4e5dd6a |
| `benchmark/wasm/serve.ts:1-73`、`page.ts:1-89`、`index.html:1-22` | 本機伺服器（COOP／COEP 讓 Chrome 啟用跨來源隔離，計時解析度 5 µs）、量測頁面、結果 POST 回伺服器寫檔 | 平台 ②（Q13 偏離見下） | 3c35844 |
| `benchmark/wasm/wasm-vectors.ts:1-68` | 輸出 WASM 產生的簽章與密文，供 T6 交給 Python 驗證 | T6 | 4e5dd6a |
| `benchmark/report/make_report.py:75-120` | 時間格式；代表值三平台都用平均；`RNG_CALLS`（每項運算取亂數次數，附 liboqs 原始碼行號） | A7；審查發現 2 | 0d39ded、03dc135 |
| `benchmark/report/make_report.py:170-307` | 倍數摘要、`_wasm_faster_text`（由數據列出 WASM 較快的運算）、第 1、2 章 | Q17；審查發現 2、8 | 0d39ded、37b3d0f、03dc135 |
| `benchmark/report/make_report.py:308-582` | 第 3–6 章：參數表、實測大小、時間表、長條圖（對數刻度、dataviz 色盤） | Q17；審查發現 7 | 0d39ded、03dc135 |
| `benchmark/report/make_report.py:583-714` | 第 7 章：觀察（含扣除亂數估算）、WASM 的 Falcon 為何特別慢（浮點模擬）、亂數成本說明與估算表、限制（AVX2 只在 Linux／macOS 編入 ML-DSA、ML-KEM 等） | A5；審查發現 2、3 | 0d39ded、37b3d0f、03dc135 |
| `benchmark/report/make_report.py:715-799` | 第 8 章附錄（暖機、次數、秒數改由設定讀取）與 `build_report` | Q17；審查發現 8 | 0d39ded、03dc135 |
| `benchmark/results/*.json`、`native-raw/*.txt` | 三個平台的正式量測結果與原生工具原始輸出 | 報告數據來源 | 70e99cd、03dc135（只改描述欄位，見偏離 5） |
| `benchmark/tests/*.py`、`benchmark/wasm/bench.test.ts` | T1–T9 與審查後補強的測試（見下方測試結果） | TDD | 各 commit |
| `benchmark/README.md:1-47` | 資料夾說明、重現步驟、解讀數據前要知道的事 | B1 | 5ada495 |
| `CLAUDE.md:3, 86-91` | 必跑清單的 ruff 路徑加 `benchmark`、新增 `bun test benchmark`；註記修改日期 | A3 | efc4e50 |
| `.github/workflows/ci.yml:46-47, 57, 60, 95-99` | ruff 路徑加 `benchmark`；Python 工作的 bun 註解補上 T6；Extension 工作新增 `bun test benchmark` | A3（Python 工作原本就安裝 bun，T6 可在 CI 執行） | efc4e50 |
| `docker/check.sh:16-17, 28-30` | 同 CLAUDE.md 的兩處修改 | A3 | efc4e50 |
| `codex/PROTOCOL-GUIDE.html:1486-1489, 1535-1540` | 名詞表新增 KEM、ML-KEM、CRYSTALS-Kyber、封裝／解封裝、效能量測、中位數／p95、AVX2、QPC、跨來源隔離、P-core／E-core | 守則：新術語進名詞表 | 5ada495 |
| `codex/FN-DSA-PLAN.md:171-178` | Day 14 項目 | B14 | 726d978、完工紀錄 |

### 紅燈紀錄（實作前）

| 測試 | 紅燈結果 |
|---|---|
| T4 `test_stats.py` | `ModuleNotFoundError: benchmark.python.stats` |
| T1、T2 `test_spec_sizes.py` | 實作前即通過（防護測試，見「關於紅燈」），以破壞檢查證明有效 |
| T3 `test_python_bench.py` | `ModuleNotFoundError: benchmark.python.bench` |
| T7 `test_native_parse.py` | `ModuleNotFoundError: benchmark.native.parse_speed` |
| T7 追加（A4，QPC 換算） | 1 failed（`qpcMeanUs` 不存在） |
| A5（取亂數時間） | 1 failed（`measure_system_random` 不存在） |
| T6 `test_wasm_cross_check.py` | 8 errors（`wasm-vectors.ts` 不存在） |
| T8 `test_results_complete.py` | 6 failed（結果檔不存在） |
| T9 `test_report.py` | `ModuleNotFoundError: benchmark.report.make_report` |
| 審查補強：比較表逐格比對、亂數估算表 | 2 failed（找不到「Python 平均」表頭與估算表） |
| 審查補強：作業系統名稱、AVX2 說明 | 2 failed（`windows_os_name`、`avx2_note` 不存在） |
| 審查補強：原生 C 記錄已核對的 commit | 1 failed（`build_native_result` 沒有 `liboqs_commit` 參數） |

T5 沒有紅燈紀錄，見「偏離與說明」1。

### 破壞檢查

| 測試 | 故意改壞 | 結果 |
|---|---|---|
| T4 | 標準差改用 `pstdev`（除以 n） | 失敗 → 改回通過 |
| T1 | `algorithms.json` 的 ML-KEM-768 密文改成 1087 | 失敗 → 改回通過 |
| T2 | Falcon-padded-512 大小改成 667 | 失敗 → 改回通過 |
| T3 | 驗章改用反轉後的公鑰 | `RuntimeError` → 改回通過 |
| T5 | `bench_bridge.c` 的驗章永遠回傳 0，重新連結 WASM | 5 個簽章測試失敗 → 還原 `bench.wasm` 後通過 |
| T9 | 時間格式改成整數（`{:,.0f}`） | 失敗 → 改回通過 |
| T9 補強 | 比較表的 Python、WASM 兩欄對調 | 逐格比對測試失敗；**原本的抽樣測試仍通過**，證實審查發現 1 → 改回通過 |
| T9 補強 | Falcon 簽章取亂數次數改成 1 | 估算表測試失敗 → 改回通過 |

### 測試結果（最後一次必跑清單，commit 03dc135 前）

- `uv run pytest`：197 passed（其中 `benchmark/tests` 43 個）
- `uv run ruff check`／`ruff format --check`（含 `benchmark`）：通過
- `extension`：bun test 80 pass、typecheck 通過
- `frontend`：bun test 16 pass、eslint、tsc 通過
- `bun test tests/kat`：2 pass
- `bun test benchmark`：10 pass

### 正式量測

| 平台 | 量測時間（UTC） | 備註 |
|---|---|---|
| ① Python | 2026-12-14T11:22:07Z | Python 3.10.0、liboqs 0.16.0、liboqs-python 0.16.0.2；單次取亂數中位數 81.4 µs |
| ② WASM | 2026-12-14T11:16:33Z | Chrome 158.0.8127.108，跨來源隔離啟用，計時解析度 5 µs（第二次量測） |
| ③ 原生 C | 2026-12-14T11:25:55Z | 每項操作 3 秒；QPC 換算平均與工具平均每列一致（交叉核對通過） |

量測條件：接上電源、最佳效能、關閉其他程式（使用者確認，A9）。

主要結果（平均，µs）：

| 項目 | Python | WASM | 原生 C |
|---|---|---|---|
| ML-DSA-44 KeyGen | 135.7 | 51.9 | 132.3 |
| Falcon-512 Sign | 297.6 | 2,653.6 | 304.8 |
| Falcon-512 Verify | 27.5 | 34.4 | 23.8 |
| ML-KEM-768 Encaps | 115.9 | 30.9 | 112.9 |
| ML-KEM-768 Decaps | 33.7 | 36.4 | 33.9 |

- Python ÷ 原生 C：0.95–1.15 倍（中位數 1.03）。
- WASM ÷ 原生 C（驗章、解封裝）：1.01–1.63 倍（中位數 1.07）。
- WASM 的 Falcon 簽章為原生 C 的 8.7／13.4 倍；扣除原生 C 兩次取亂數後估算約 18.7／21.6 倍。

Word 文件：`benchmark/report/output/後量子演算法參數與效能量測報告.docx`（不進 git，Q15），由使用者交給老師。

### 偏離與說明

1. **T5 的 TDD 順序**：`bench-core.ts` 與 `bench.wasm` 在 T5 測試之前寫好，所以沒有紅燈紀錄。補救：以破壞檢查（驗章永遠成功的 WASM）證明 T5 會抓到錯誤。
2. **修正過一個未 push 的 commit**：105a9af 是在 ruff format 檢查失敗時建立的（檢查與 commit 用 `;` 串接，檢查失敗沒有擋下 commit）。當時已執行 ruff format 並 amend（尚未 push，不違反「不改寫已 push 的歷史」）。之後改用 `gate.sh` 包裝：必跑清單全部通過才印出 GATE-OK，再 commit。
3. **第一次 WASM 量測作廢**：數據分成快慢兩群（例如 Falcon-512 簽章最小 3,460 µs、中位數 9,055 µs；驗章 30／120 µs），推測與混合架構 CPU 的節能核心排程有關（未證實）。使用者決定重量（A6），第二次數據一致（Falcon-512 簽章最小 2,560 µs、中位數 2,635 µs）。第一次數據沒有進 git。
4. **Q13 的實作方式**：原定「結果下載成 JSON」，改成頁面把結果 POST 給本機的 `serve.ts`，由它寫入 `results/wasm.json` 並補上 CPU 與作業系統。理由：省去手動搬檔，也能記錄瀏覽器拿不到的 CPU 型號。
5. **結果檔的描述欄位修改過**：下列描述欄位在正式量測後改正，量測數據沒有動，也沒有重量：
   - `python.json` 的 `compiler`：原本的 AVX2 說明有誤，見第 6 點。
   - `python.json` 的 `os`：`Windows-10-…` 改成 `Windows 11 Home（10.0.26300）`。
   - `native.json` 的 `library`：「commit 未知」改成 5a1a854b。
   - `native.json` 的 `os`：統一寫法。

   程式也一併修正，重新量測時會直接寫出正確的值。
6. **架構背景 2 的 AVX2 說明有誤**：開工時寫「`OQS_DIST_BUILD`，執行時依 CPU 選用 AVX2 實作」，實際上 liboqs 0.16.0 的 `.CMake/alg_support.cmake` 只在 Linux、Darwin 編入 ML-DSA、ML-KEM 的 x86_64 實作。這台 MinGW 編譯的 `oqsconfig.h` 也只定義了 Falcon 的 AVX2 實作。因此在 Windows 上，ML-DSA 與 ML-KEM 的原生 C 跟 WASM 一樣跑可攜式 C。對齊紀錄中「WASM 沒有 AVX2，所以較慢」只對 Falcon 成立；報告已照實寫明。開工段落保留原文，不改寫。
7. **原生 C 的簽章訊息為 50 bytes**：官方工具寫死 50 bytes，另兩個平台是 32 bytes。報告第 7 章已說明。

### 獨立審查（子代理，未參與實作）

審查範圍：對照核准的 T1–T9 與決策，檢查 `origin/main...day-14` 的 diff。審查者用 FIPS 203、FIPS 204、Falcon v1.2 的公式自行重算 `algorithms.json` 的全部大小，結果全部正確。也在 liboqs 原始碼確認了 AVX2 範圍、MinGW 的亂數路徑與 QPC 計時三項事實。統計定義、計時範圍、正確性檢查、`parse_speed`、CI 在 Linux 上可否通過，都沒有問題。

| 發現 | 嚴重度 | 處理 |
|---|---|---|
| 1. T9 只檢查數字「出現在某格」，抓不到錯欄錯列 | 中 | 新增逐格比對測試（5.1–5.4 全部儲存格）。原核准的抽樣測試保留不動 |
| 2. 比較數字含亂數成本，卻沒有就地說明；手寫的「WASM 較快」清單漏列 ML-DSA | 中 | 新增亂數估算表（次數依 liboqs 原始碼）；觀察與 Falcon 倍數加上扣除亂數後的估算；清單改由數據產生 |
| 3. WASM 中位數被 5 µs 量化，「中位數仍具代表性」是過度宣稱 | 中 | 使用者決定三平台都改用平均（A7），並修正限制的寫法 |
| 4. 報告說「已列為後續待辦」，但待辦清單是空的 | 低 | 已補進待辦清單 |
| 5. 原生 C 顯示「commit 未知」 | 低 | 由 `build-and-run.ps1` 傳入已核對的 commit（有測試） |
| 6. 作業系統寫法不一致 | 低 | `windows_os_name`（有測試），原生 C 也統一寫法 |
| 7. 第 4 章「實測值為實際產生的長度」不完全適用於 WASM | 低 | 改寫措辭 |
| 8. 量測條件與次數寫死 | 低 | 次數、秒數、計時解析度改由設定產生；量測條件由使用者確認（A9） |
| 9. `benchmark/wasm/*.ts` 沒有型別檢查 | 低 | 列入待辦 3 |
| 10. AVX2 說明寫死成 Windows 版本 | 低 | `avx2_note` 依作業系統產生（有測試） |
| 11. 流程提醒（完工段落、Q13 偏離、預設群組） | — | 本段落、偏離 4、A8 |

審查結論：T1–T8 都忠實實作。T9 的數字比對原本偏弱，補強後已改為逐格比對。
