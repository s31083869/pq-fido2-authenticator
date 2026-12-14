# Day 14：國防部需求，後量子演算法參數與效能量測報告

| 項目 | 內容 |
|---|---|
| 日期 | 2026-12-14 |
| 分支 | `day-14`（從 `origin/main` 6d81a06 開出） |
| 狀態 | 開工：測試案例已核准，實作中 |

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

（目前沒有）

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
