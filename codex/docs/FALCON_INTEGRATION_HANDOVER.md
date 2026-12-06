# PQ FIDO2 Authenticator 交接文件

| 項目 | 內容 |
|---|---|
| 更新日期 | 2026-12-06（Day 12，FN-DSA 整合完成時） |
| 前一版 | 2026-03-04 的「FN-DSA 整合交接報告」：當時只支援 ML-DSA，內容是「如何新增 FN-DSA」的規劃。該規劃已在 2026-11 的 Day 1–11 全部完成，本版改寫為現況交接 |
| 讀者 | 接手本專案的學弟妹 |

## 1. 先讀什麼

1. [README.md](../../README.md)：把專案跑起來（Docker 3 步）。
2. [協議導覽](../PROTOCOL-GUIDE.html)（用瀏覽器開）：WebAuthn 流程、後量子演算法、程式碼位置，第 11 章是名詞表。
3. 本文件：現況、架構、測試方式、已知問題，以及**下一步要做的 FIPS 206 遷移**。
4. [CLAUDE.md](../../CLAUDE.md)：協作守則。本專案用「開工文件 → 核准測試案例 → TDD 實作 → 獨立審查 → PR」的流程，每天的紀錄在 [`codex/worklog/`](../worklog/)，重大決策在 [`codex/REPORTS.md`](../REPORTS.md) 的 Decision Log。

## 2. 現況

### 2.1 支援的演算法

| 名稱 | COSE 編號 | liboqs 名稱 | 公鑰／私鑰 bytes | 簽章 bytes | 狀態 |
|---|---:|---|---|---|---|
| ML-DSA-44 | -48 | `ML-DSA-44` | 1312／2560 | 2420（固定） | 正式（FIPS 204、RFC 9964） |
| ML-DSA-65 | -49 | `ML-DSA-65` | 1952／4032 | 3309（固定） | 正式（FIPS 204、RFC 9964） |
| ML-DSA-87 | -50 | `ML-DSA-87` | 2592／4896 | 4627（固定） | 正式（FIPS 204、RFC 9964） |
| FN-DSA-512 | -54 | `Falcon-512` | 897／1281 | 最多 752（每次不同） | **暫定** |
| FN-DSA-1024 | -55 | `Falcon-1024` | 1793／2305 | 最多 1462（每次不同） | **暫定** |

- **FN-DSA 的實作依據是 Falcon 原作者提交給 NIST 的第三輪規格 Specification v1.2（2020-10-01），不是 FIPS 206。** FIPS 206 尚未發布，NIST 已公告正式版會修改原規格（見第 7 節），所以正式版發布後要遷移。
- **-54／-55 是暫定編號**：它們是 IETF 草案 draft-ietf-cose-falcon 申請中的值，IANA 尚未分配（決策 D1）。
- 簽章採用不補滿的壓縮格式（`Falcon-512`，非 `Falcon-padded-512`，決策 D2），和官方 KAT 相同；簽章長度每次不同，程式一律以上限處理。
- 唯一的資料來源是 [`shared/pq-algorithms.json`](../../shared/pq-algorithms.json)（決策 D3）。

### 2.2 已完成的工作（2026-11-13 ～ 12-06）

| 範圍 | 結果 | 紀錄 |
|---|---|---|
| 共用演算法表、RP 宣告與驗章、Python Authenticator | 五種演算法都能註冊與登入 | Day 2–4 |
| Python 路線端到端 | 使用者以真的 Windows Hello 跑通 -54、-55 | Day 5 |
| Extension TypeScript 層、WASM（liboqs 編成 WebAssembly） | 五種演算法都能註冊與登入 | Day 6–7 |
| Extension 開放本機 RP `http://localhost:3000` | 只開這一個 origin，background 改用 Chrome 提供的 sender origin | Day 8 |
| Extension 路線端到端 | 使用者以真的 Windows Hello 跑通 -54、-55 | Day 9 |
| 官方 KAT | WASM 版與原生版 Falcon-512／1024 各 100 筆，和官方檔案逐 byte 一致 | Day 7、Day 10 |
| 憑證清單與同步 | RP 刪除帳號後，Authenticator 以 WebAuthn Signal API 的 `signalUnknownCredential` 同步刪除 | Day 11 |
| Docker 建置、liboqs 升級 0.16.0、文件同步、安全 backlog | 本次交接 | Day 12 |

### 2.3 liboqs 版本

| 位置 | 版本 | 說明 |
|---|---|---|
| Python（RP、Python Authenticator） | 原生 liboqs **0.16.0** + liboqs-python **0.16.0.2** | 兩者主次版本必須一致。0.14.1 已被上游撤下，Day 12 升級，升級前後官方 KAT 與舊憑證都相容（`day-12.md` 架構背景 3） |
| Extension（WASM） | liboqs commit **33815beb**（0.15.0 之後、0.16.0 之前 16 個 commit） | 固定版本，不追 `main`（決策 D4）。Falcon 程式碼和 0.16.0 相同 |

## 3. 架構

### 3.1 三個角色

```
 RP Server（rp_server/，Flask）          前端（frontend/，Next.js）           Authenticator（兩種擇一）
 ─────────────────────────────          ──────────────────────────          ─────────────────────────
 /register/options                      呼叫 navigator.credentials           Chrome Extension（extension/）
   宣告 pubKeyCredParams（演算法清單）  .create() / .get()                  └ 簽章：WASM 版 liboqs
 /register/verify                       把結果轉送給 RP                      Python Authenticator（authenticator/）
   檢查 origin、rpIdHash、alg、公鑰                                          └ 簽章：原生 liboqs（ctypes）
 /authenticate/verify
   依 DB 存的 alg 選 liboqs 演算法驗章
 /credentials/status（Day 11）
   回報哪些憑證 ID 已經不存在
```

整合後量子演算法的關鍵**不是改畫面**，而是讓 RP、Authenticator、驗章端三方對同一個 COSE `alg` 有一致的解讀。COSE_Key 沿用 `{1: 7（kty = AKP）, 3: alg, -1: 公鑰 bytes}`（RFC 9964），新增演算法不必改 WebAuthn 的二進位結構。

### 3.2 每一層從哪裡讀演算法表

| 層 | 檔案 | 讀法 |
|---|---|---|
| 共用 | `shared/pq-algorithms.json`、`shared/pq_algorithms.py` | 唯一的資料來源；Python 讀取模組會檢查欄位與 COSE 編號不重複 |
| RP | `rp_server/services.py` 的 `COSE_TO_OQS`；`rp_server/config.py` 的 `hosted_algorithms` | 對照表由共用表產生；`hosted_algorithms` 決定對外宣告與接受哪些（預設 `[-49, -48, -50, -54, -55]`，決策 D6） |
| Python Authenticator | `authenticator/pqcrypto.py` 的 `COSE_ALG_TO_OQS`；`authenticator/service.py` 選演算法 | 對照表由共用表產生；依 RP 清單順序選第一個自己支援的（WebAuthn Level 2 §6.3.2 第 7 步） |
| Extension | `extension/src/lib/algorithms.ts` | 直接 import 共用表（所以建置 Extension 需要整個 repo） |
| WASM | `extension/wasm/pq_bridge.c` | C 程式寫死 COSE → liboqs 名稱，由測試比對共用表 |
| 前端 | `frontend/src/lib/algorithms.ts` | 選單保留一份清單，由 bun 測試比對共用表 |

### 3.3 執行環境（Docker 混合做法）

| 元件 | 在哪裡跑 | 原因 |
|---|---|---|
| RP、前端、Drizzle Studio、全部測試、Extension 建置 | Docker 容器（`docker-compose.yml`、`docker/Dockerfile`） | 原生 liboqs 在映像檔裡編好，主機不必裝編譯器 |
| Chrome Extension | 主機的 Chrome | 簽章用 WASM，不需要主機的 liboqs；Windows Hello 透過主機上的 native messaging host |
| Python Authenticator | 主機（`scripts/setup-windows.ps1` 建置） | 需要主機的 Windows Hello，也會開 Chromium 視窗 |

容器只把連接埠綁在 `127.0.0.1`。**不要改連接埠**：WebAuthn 的 origin 由瀏覽器網址決定，RP 只接受 `http://localhost:3000`，Extension 也只信任這個來源。

### 3.4 重建 WASM（只有改 C bridge 或 liboqs 時才需要）

`extension/public/wasm/pq_bridge.wasm` 已在 git 裡，平常不必重建。需要重建時：

- 工具：Emscripten **5.0.7**（用這個版本可以逐 byte 重現 git 裡的 wasm）、CMake、MinGW 的 `mingw32-make`，在 Git Bash 中執行。
- 指令：`cd extension && bun run setup`（下載固定版本的 liboqs 並編譯）或 `bun run build:wasm`。
- 編譯清單只包含五種演算法（`extension/scripts/setup-liboqs-emscripten.sh`），新增演算法要一起加。
- 重建後必須通過 `bun test tests/kat`（WASM 版官方 KAT）與 `tests/integration/test_wasm_cross_verify.py`（WASM 簽章 → Python 驗章）。

## 4. 測試

| 種類 | 位置 | 說明 |
|---|---|---|
| 單元測試 | `authenticator/tests/`、`rp_server/tests/`、`shared/tests/`、`extension/src/**/*.test.ts`、`frontend/src/**/*.test.ts` | 自動化測試一律用 `NoopVerifier`，不跳 Windows Hello |
| 跨元件整合 | `tests/integration/` | Authenticator ↔ RP 完整註冊與登入；Extension 路線；WASM ↔ Python 交叉驗章；刪帳號後同步 |
| 官方 KAT | `tests/kat/` | Falcon 第三輪官方 KAT 的雜湊值（不放 3 MB 原始檔），WASM 版與原生版都比對 |
| 文件一致性 | `shared/tests/test_docs_match_registry.py` | README 與本文件必須寫到共用表的每個演算法，並註明暫定與 FIPS 206 |

- 一行跑完全部：`docker compose run --rm check`；CI（`.github/workflows/ci.yml`）在每個 PR 上跑同樣的檢查，另有一個 `docker` 工作驗證 README 的 Docker 步驟。
- **真實密碼學**：共用表裡每個演算法都至少有一個用真的 liboqs 跑「產生金鑰 → 簽章 → RP 驗章」的測試。
- **預期值必須來自外部依據**（規格書、RFC、官方 KAT、`workflow.md` 驗收標準），不能先跑程式再把輸出抄進測試（CLAUDE.md「避免球員兼裁判」）。
- 端到端測試由人用真的 Windows Hello 手動執行，清單見各 Day 的工作紀錄（最近一次：`day-12.md` 的回歸清單）。

## 5. 新增或替換演算法的步驟

以「新增一個 COSE 編號為 X 的簽章演算法」為例：

1. **確認依據**：COSE 編號（IANA 或 IETF 草案）、liboqs 名稱、金鑰與簽章大小（規格書）、官方 KAT。記入 Decision Log。
2. **共用表**：在 `shared/pq-algorithms.json` 新增一筆（`status` 用 `standard` 或 `provisional`）。`shared/tests/test_pq_algorithms.py` 會比對 liboqs 實際回報的大小。
3. **RP**：要對外宣告就加進 `rp_server/config.py` 的 `hosted_algorithms`；驗章對照自動由共用表產生。
4. **Python Authenticator**：對照自動由共用表產生，不必改程式。
5. **Extension 與 WASM**：`extension/wasm/pq_bridge.c` 加上 COSE → liboqs 名稱；`extension/scripts/setup-liboqs-emscripten.sh` 的編譯清單加上該演算法；重建 WASM（3.4 節）。
6. **前端**：`frontend/src/lib/algorithms.ts` 的選單加一筆（測試會比對共用表）。
7. **文件**：README、本文件的演算法表（`test_docs_match_registry.py` 會檢查）。
8. **測試**：選擇、註冊、登入、負向（RP 沒宣告時不得選用）、官方 KAT。

常見的漏洞：TypeScript 層加了但 C bridge 沒加；編譯清單沒加，WASM 裡根本沒有該演算法；簽章長度不固定卻當成固定長度。

## 6. 已知問題與限制

本專案是 PoC，下列問題已記錄、尚未修補。安全風險的詳細說明在 [`codex/SECURITY_REPORTS/`](../SECURITY_REPORTS/README.md)。

| 問題 | 說明 | 出處 |
|---|---|---|
| 私鑰以明文保存 | Extension 存在 `chrome.storage.local`，Python 存在 `authenticator/data/`，都沒有加密 | 安全報告 001 |
| RP 不檢查 signCount 是否遞增 | 無法偵測被複製的憑證（WebAuthn §6.1.1） | 安全報告 004、011 |
| `/credentials/status` 沒有登入檢查 | 任何網頁都能問某個 credential ID 是否存在 | 安全報告 008 |
| Python bridge 的清單沒有依網站過濾 | 把所有網站的憑證交給頁面，只靠前端自己過濾 | 安全報告 009 |
| Extension `soft-auto` 模式回報 UV | authData 的 UV 旗標固定為 1，但沒有做使用者驗證 | 安全報告 010 |
| Extension 信任 `http://localhost:3000` | 只為本機 demo；發佈前要從 `public/manifest.json` 與 `trusted-origins.ts` 拿掉 | 安全報告 007、013 |
| Extension 選項的「預設演算法」沒有作用 | 實際選哪個由 RP 的清單順序決定 | `day-06.md` 待辦 |
| 前端註冊後沒有顯示實際選到的演算法 | Authenticator 不支援選單上的演算法時會改選下一個，畫面看不出來 | `day-05.md` 待辦 |
| 同步與註冊之間的時間差 | 註冊進行中剛好同步，新憑證可能被誤刪；機率很低 | `day-11.md` 待辦 4 |
| `CredentialStatusRequest` 沒有限制每個 ID 的長度 | 只限制最多 100 個 ID | `day-11.md` 待辦 5 |
| 注入腳本的錯誤對應沒有自動化測試 | 只由手動端到端覆蓋 | `day-11.md` 待辦 6 |
| RP 登入時不檢查 `userHandle` | 只用使用者名稱找使用者、確認 credential 屬於他（`rp_server/services.py:230`），不比對 assertion 回傳的 userHandle（WebAuthn Level 2 §7.2 第 6 步）；所以整合測試也不模擬 user handle 的轉換 | `day-05.md` 待辦；`day-12.md` Q5 |
| Touch ID 未在 mac 上驗證 | 腳本存在，交接時沒有 mac 可測 | Day 12 |

## 7. 下一步：FIPS 206 遷移

NIST 發布 FIPS 206（FN-DSA 正式標準）後，現在的 FN-DSA 需要遷移。依 NIST 已公開的方向，正式版和第三輪規格不相容（簽章加上 BUFF transform、公鑰改用 NTT 形式、只准定點數運算等，見 `codex/FN-DSA-PLAN.md` 參考資料），所以**用 -54／-55 註冊的現有憑證無法沿用，使用者要重新註冊**。

建議步驟（每一步都照 CLAUDE.md 的流程，先寫開工文件與測試案例）：

1. **查證**：FIPS 206 正式內容；IANA 是否正式分配 FN-DSA 的 COSE 編號（可能不是 -54／-55）；liboqs 是哪一版加入 FIPS 206 版本、演算法名稱是什麼；NIST 是否提供新的測試向量（ACVP）。結果記入 Decision Log。
2. **升級 liboqs**：Python 端（`pyproject.toml`、`uv.lock`、`docker/Dockerfile`、`scripts/setup-windows.ps1`、CI 的 `LIBOQS_VERSION`，主次版本要一致）與 WASM 端（`extension/scripts/setup-liboqs-emscripten.sh` 的 `LIBOQS_REF` 與編譯清單），修訂決策 D4。
3. **共用表**：新增 FIPS 206 版本的項目（正式編號、`status: standard`）。舊的 Falcon 第三輪項目先保留但從 `hosted_algorithms` 移除，讓 RP 不再接受新的第三輪憑證；確定沒有人使用後再刪除。
4. **KAT**：加入 FIPS 206 的官方測試向量；第三輪的 KAT 跟著舊項目保留或刪除。
5. **重新註冊**：RP 遇到舊編號的憑證時該如何處理（拒絕登入並提示重新註冊），寫成測試案例。
6. **文件**：README、本文件、協議導覽、`test_docs_match_registry.py` 的檢查條件（「暫定」的說明會改變）。

## 8. 參考資料

- [Falcon Specification v1.2](https://falcon-sign.info/falcon.pdf)
- [NIST Round 3 Submissions（Falcon-Round3.zip，官方 KAT）](https://csrc.nist.gov/Projects/post-quantum-cryptography/post-quantum-cryptography-standardization/round-3-submissions)
- [draft-ietf-cose-falcon](https://datatracker.ietf.org/doc/draft-ietf-cose-falcon/)
- [IANA COSE Algorithms registry](https://www.iana.org/assignments/cose/cose.xhtml)
- [FIPS 204（ML-DSA）](https://csrc.nist.gov/pubs/fips/204/final)、[RFC 9964：ML-DSA for JOSE and COSE](https://www.rfc-editor.org/rfc/rfc9964.html)
- [WebAuthn Level 2](https://www.w3.org/TR/webauthn-2/)、[WebAuthn Signal API](https://w3c.github.io/webauthn/#sctn-signal-methods)
- [liboqs](https://github.com/open-quantum-safe/liboqs)、[liboqs-python](https://github.com/open-quantum-safe/liboqs-python)
