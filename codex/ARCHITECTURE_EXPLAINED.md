# PQ-FIDO2-Authenticator 架構詳解

## 概述
這是一個後量子密碼學 (Post-Quantum Cryptography) FIDO2 認證器實現，包含 Python 後端服務、Playwright 測試橋接和 TypeScript 瀏覽器擴展。

> **2026-12-06（Day 12）更新說明**：本文件最初寫於 2026-05，當時只支援 ML-DSA。Day 12 更新了演算法、儲存、測試與啟動方式等已過時的段落；其餘段落（Playwright Bridge 的運作細節、日誌解析）仍是當時的描述。現況與交接重點以 [交接文件](docs/FALCON_INTEGRATION_HANDOVER.md) 為準，如何執行見根目錄 [README](../README.md)。

---

## 1️⃣ 核心架構流程圖

```
用戶在瀏覽器中操作 (localhost:3000)
         ↓
JavaScript 攔截 navigator.credentials.create/get
         ↓
Playwright Bridge (JavaScript 注入腳本)
         ↓
暴露 Python 綁定:
  ✓ __pqMakeCredential
  ✓ __pqGetAssertion  
  ✓ __pqListCredentials
         ↓
Python Authenticator Service
  ✓ 生成 ML-DSA／FN-DSA 密鑰對（原生 liboqs）
  ✓ 簽署斷言
  ✓ 存儲憑證
         ↓
返回簽名響應給瀏覽器
         ↓
RP Server 驗證 (Flask)
```

---

## 2️⃣ Playwright Bridge 運作方式

### 目的
Playwright Bridge 是一個 Python 層，攔截並模擬瀏覽器中的 WebAuthn 調用。

### 核心文件
- **[authenticator/bridge.py](authenticator/bridge.py)** — Playwright 集成的主要邏輯
- **[authenticator/__main__.py](authenticator/__main__.py)** — CLI 入口點

### 執行流程

**1. 啟動** 
```bash
python -m authenticator --url http://localhost:3000
```

**2. 初始化**
```python
async def run(self):
    async with async_playwright() as playwright:
        # 啟動 Chromium (headless=False，允許視覺交互)
        browser = await playwright.chromium.launch(headless=False)
        context = await browser.new_context()
        
        # 注入 JavaScript 攔截腳本
        await context.add_init_script(INJECT_SCRIPT)
        
        # 暴露 Python 綁定給 JavaScript
        await context.expose_binding("__pqMakeCredential", self._handle_make)
        await context.expose_binding("__pqGetAssertion", self._handle_get)
```

**3. 注入的 JavaScript 腳本**（在 [bridge.py#L17-L160](authenticator/bridge.py#L17-L160)）

腳本會：
- 攔截全局 `navigator.credentials` 對象
- 監聽 `.create()` 和 `.get()` 調用
- 將 ArrayBuffer 轉換為 Base64URL（JSON 可序列化）
- 調用暴露的 Python 綁定

**關鍵代碼片段：**
```javascript
// 在 JavaScript 中
const response = await window.__pqMakeCredential({
  publicKey: {
    challenge: bufferToBase64url(options.publicKey.challenge),
    rp: options.publicKey.rp,
    user: {
      id: bufferToBase64url(options.publicKey.user.id),
      name: options.publicKey.user.name,
      // ...
    }
  }
});
// 返回 Python 簽署的響應
```

**4. Python 側處理**
```python
async def _handle_make(self, source, payload):
    # payload 包含 Base64URL 編碼的數據
    response = self.authenticator.make_credential(
        options_data=payload,
        origin=source.url
    )
    # 返回 Base64URL 編碼的簽署響應
    return response
```

### 關鍵特性
| 特性 | 說明 |
|------|------|
| **異步** | 使用 `asyncio` 和 `async/await` |
| **無頭控制** | Playwright 完全控制瀏覽器自動化 |
| **Buffer 序列化** | ArrayBuffer ↔ Base64URL 自動轉換 |
| **沙箱隔離** | Python 邏輯完全與 JavaScript 分離 |

---

## 3️⃣ Extension 運作方式

### 目的
Browser Extension 是一個獨立的元件，模擬瀏覽器中的認證器行為。它不直接與 Playwright Bridge 集成。

### 文件結構
```
extension/
├── src/background/
│   ├── authenticator.ts      ← 核心認證器邏輯
│   ├── pq-signer.ts          ← 簽署實現
│   ├── liboqs-wasm-bridge.ts ← 載入 pq_bridge.wasm、呼叫 C 匯出函式
│   ├── liboqs-wasm-signer.ts ← WASM 密碼原語
│   ├── trusted-origins.ts    ← 信任的網站（demo.yubico.com、localhost:3000），使用 Chrome 提供的 sender origin
│   ├── bridge-handler.ts     ← 前端清單與 Signal API（Day 11）
│   ├── store.ts              ← Chrome Storage 封裝
│   └── *.test.ts             ← 單元測試
├── src/lib/algorithms.ts     ← 直接 import 共用演算法表 shared/pq-algorithms.json
├── wasm/pq_bridge.c          ← C bridge：COSE 編號 → liboqs 名稱
├── public/
│   ├── manifest.json         ← Extension 宣言
│   └── wasm/pq_bridge.wasm   ← 編好的 WASM 版 liboqs（進 git）
└── src/options/              ← 設置頁面 UI
```

### 核心類：PQAuthenticator

**初始化**
```typescript
const authenticator = new PQAuthenticator(settings, store);
```

**主要方法**
```typescript
// 創建憑證
create(options: PublicKeyCredentialCreationOptions): Promise<AuthenticatorAttestationResponse>

// 獲取斷言（簽署）
get(options: PublicKeyCredentialRequestOptions): Promise<AuthenticatorAssertionResponse>

// 列出存儲的憑證
listCredentials(): Promise<PublicKeyCredentialDescriptor[]>
```

**工作流程**
```
1. RP Server 發送挑戰 (Challenge)
2. Extension 接收 credential creation options
3. 生成 ML-DSA-44/65/87 或 FN-DSA-512/1024 密鑰對（WASM 版 liboqs）
4. 簽署認證數據
5. 返回認證器證明對象給 RP
6. RP 驗證簽署
```

### 測試方法

所有測試使用 **Bun** 運行時和 `bun:test` 框架（NOT Playwright E2E）：

```bash
cd extension
bun test
```

**測試內容**（[authenticator.test.ts](extension/src/background/authenticator.test.ts)）：
- ✅ 算法選擇（支持 ML-DSA-44／65／87、FN-DSA-512／1024）
- ✅ 簽名計數單調遞增
- ✅ 認證標記驗證 (UP + UV + AT)
- ✅ RP ID 驗證
- ✅ 算法不支持拋異常
- ✅ Touch ID 隱隐約約 UV 模式回退

---

## 4️⃣ 那個日誌輸出解析

### 日誌內容
```
Skipping user verification: NoopVerifier in use
```

### 原因詳解

**代碼流程：**

1. **[authenticator/__main__.py](authenticator/__main__.py) 啟動**
```python
authenticator = Authenticator(AuthenticatorSettings())
```

2. **[authenticator/service.py#L85-L91](authenticator/service.py#L85-L91) 初始化驗證器**
```python
def __init__(self, ...):
    if sys.platform == "darwin":  # macOS
        self.user_verifier = TouchIDVerifier()
    else:  # 其他平台（Windows/Linux）
        self.user_verifier = NoopVerifier()  # ← 您運行的是 Windows！
```

3. **make_credential 調用時**
```python
def make_credential(self, ...):
    self._verify_user(f"Touch ID to register {options.user.displayName}")
    # 調用 _verify_user → self.user_verifier.verify_user()
```

4. **[authenticator/touch.py#L69-L75](authenticator/touch.py#L69-L75) 執行 NoopVerifier**
```python
class NoopVerifier:
    """User verifier that unconditionally succeeds (useful on non-macOS)."""
    
    def verify_user(self, prompt: str | None = None) -> bool:
        LOGGER.info("Skipping user verification: NoopVerifier in use")
        return True  # ← 無條件返回 True
```

### 為什麼這樣設計？

| 平台 | 驗證器 | 行為 |
|------|-------|------|
| **macOS** | `TouchIDVerifier` | 調用 LocalAuthentication framework（真實指紋驗證） |
| **Windows/Linux** | `NoopVerifier` | 跳過驗證（無硬件支持） |

### ⚠️ 安全含義

- **開發環境**：`NoopVerifier` 允許測試流程而無需指紋認證
- **生產環境**：應該使用平台原生的驗證器（Windows Hello、Linux PAM 等）
- **注意**：`user_verified` 標志仍然設置為 `True` 在認證數據中

```python
auth_data = build_authenticator_data(
    user_verified=True,  # ← 即使 NoopVerifier 也報告為已驗證
    # ...
)
```

---

## 5️⃣ 完整工作流示例

### 場景：用戶在 localhost:3000 註冊

```
┌─────────────────────────────────────────────────────────────────┐
│ 用戶點擊 "Register" 按鈕在 localhost:3000                        │
└──────────────────────┬──────────────────────────────────────────┘
                       ↓
┌─────────────────────────────────────────────────────────────────┐
│ RP Server (Flask) 生成挑戰                                      │
│ POST /register { challenge, user_id, ... }                      │
└──────────────────────┬──────────────────────────────────────────┘
                       ↓
┌─────────────────────────────────────────────────────────────────┐
│ 前端 JavaScript 調用：                                           │
│ navigator.credentials.create({                                  │
│   publicKey: { challenge, rp, user, ... }                       │
│ })                                                              │
└──────────────────────┬──────────────────────────────────────────┘
                       ↓
┌─────────────────────────────────────────────────────────────────┐
│ Playwright 注入的 JavaScript 攔截此調用                          │
│ 轉換 ArrayBuffer → Base64URL                                    │
└──────────────────────┬──────────────────────────────────────────┘
                       ↓
┌─────────────────────────────────────────────────────────────────┐
│ 調用暴露的 Python 綁定：                                         │
│ await window.__pqMakeCredential({                               │
│   publicKey: { challenge: "...", ... }  // Base64URL            │
│ })                                                              │
└──────────────────────┬──────────────────────────────────────────┘
                       ↓
┌─────────────────────────────────────────────────────────────────┐
│ Python authenticator.make_credential() 處理：                    │
│ 1. 驗證 origin/rpId 匹配                                         │
│ 2. 調用 _verify_user()                                          │
│    → NoopVerifier.verify_user()                                 │
│    → 日誌："Skipping user verification: NoopVerifier in use"   │
│ 3. 排除清單檢查                                                  │
│ 4. 生成 ML-DSA-44 密鑰對                                        │
│ 5. 簽署認證數據                                                  │
│ 6. 返回認證器證明對象                                            │
└──────────────────────┬──────────────────────────────────────────┘
                       ↓
┌─────────────────────────────────────────────────────────────────┐
│ JavaScript 轉換返回值：                                          │
│ Base64URL → ArrayBuffer                                         │
└──────────────────────┬──────────────────────────────────────────┘
                       ↓
┌─────────────────────────────────────────────────────────────────┐
│ 前端提交給 RP Server：                                           │
│ POST /register/response { id, type, response: {...} }           │
└──────────────────────┬──────────────────────────────────────────┘
                       ↓
┌─────────────────────────────────────────────────────────────────┐
│ RP Server 驗證認證器證明                                         │
│ ✓ 檢查簽署                                                       │
│ ✓ 檢查算法 (ML-DSA-44)                                          │
│ ✓ 存儲公鑰                                                       │
└─────────────────────────────────────────────────────────────────┘

[日誌輸出]:
Authenticator: Register]: Processing credential creation
{
  "origin": "http://localhost:3000",
  "request_id": "551490bf",
  "user": "alice",
  "user_handle": "cWdWZVh6b25NZzJwbURsM0RmUTNp"
}
Skipping user verification: NoopVerifier in use
[Authenticator: Register]: Credential creation completed
```

---

## 6️⃣ 關鍵算法支持

### 後量子算法

唯一的資料來源是 [shared/pq-algorithms.json](../shared/pq-algorithms.json)（決策 D3），RP、Python Authenticator、Extension 都從這份表讀。

| COSE 算法 ID | 算法名稱 | liboqs 名稱 | 狀態 |
|-------------|---------|------------|------|
| `-48` | ML-DSA-44 | `ML-DSA-44` | 正式（FIPS 204、RFC 9964） |
| `-49` | ML-DSA-65 | `ML-DSA-65` | 正式 |
| `-50` | ML-DSA-87 | `ML-DSA-87` | 正式 |
| `-54` | FN-DSA-512 | `Falcon-512` | 暫定（Falcon 第三輪規格 v1.2，不是 FIPS 206） |
| `-55` | FN-DSA-1024 | `Falcon-1024` | 暫定 |

RP 預設宣告的順序是 `[-49, -48, -50, -54, -55]`（`rp_server/config.py` 的 `hosted_algorithms`，決策 D6）。

**選擇邏輯**（[authenticator/service.py](../authenticator/service.py) 的 `_select_algorithm`）：依 RP 清單的順序，選第一個在共用表裡的演算法；都不支援時拋出 `ValueError`，而且這一步在使用者驗證之前（WebAuthn §6.3.2 第 2 步；選第一個依 Level 2 第 7 步）。
```python
def _select_algorithm(params: List) -> int:
    for param in params:
        if param.alg in COSE_ALG_TO_OQS:
            return param.alg
    raise ValueError("No supported algorithm from pubKeyCredParams")
```

---

## 7️⃣ 存儲層

### 憑證存儲位置
- **Python**：[authenticator/data/credential_index.json](authenticator/data/credential_index.json)
- **Extension**：Chrome `chrome.storage.local`（**未加密**，見安全報告 001）

### 存儲的數據
```json
{
  "credential_id": "base64url_encoded_id",
  "user_handle": "base64url_user_id",
  "rp_id": "localhost",
  "algorithm": -48,
  "public_key": "base64url_public_key",
  "private_key": "base64url_private_key",
  "sign_count": 0,
  "created_at": "2026-05-20T12:00:00Z"
}
```

---

## 8️⃣ 測試體系結構

### 現狀（2026-12）
- `authenticator/tests/`、`rp_server/tests/`、`shared/tests/` — Python 單元測試（pytest）
- `extension/src/**/*.test.ts`、`frontend/src/**/*.test.ts` — TypeScript 單元測試（Bun）
- `tests/integration/` — 跨元件整合測試：Authenticator ↔ RP 完整註冊與登入、Extension 路線、WASM ↔ Python 交叉驗章、刪帳號後同步
- `tests/kat/` — Falcon 第三輪官方 KAT（WASM 版與原生版）
- 一行跑完全部：`docker compose run --rm check`
- 端到端（真的 Windows Hello）由人手動執行，清單見 `codex/worklog/` 各 Day 的紀錄

---

## 9️⃣ 調試技巧

### 查看詳細日誌
```bash
# Python 級別
LOGLEVEL=DEBUG python -m authenticator --url http://localhost:3000

# RP Server 級別（--debug 會印出詳細錯誤並在改程式後自動重新載入）
uv run flask --app rp_server.app run --port 5005 --debug
```

### 常見問題

**Q：為什麼看到 "NoopVerifier"？**
A：目前的平台沒有可用的 Touch ID／Windows Hello，或是自動化測試刻意使用它（自動化測試一律用 `NoopVerifier`）。

**Q：憑證存儲在哪裡？**
A：Python 服務: `authenticator/data/credential_index.json`；Extension: `chrome://extensions/` → Storage

**Q：如何修改支持的算法？**
A：編輯共用演算法表 [shared/pq-algorithms.json](../shared/pq-algorithms.json)；RP 要不要對外宣告由 `rp_server/config.py` 的 `hosted_algorithms` 決定。完整步驟見交接文件第 5 節

**Q：extension 和 Playwright Bridge 有什麼區別？**
A：
- **Extension**：成品與 demo，簽章用 WASM 版 liboqs，主機不需要安裝 liboqs（目前以「載入未封裝項目」安裝）
- **Playwright Bridge**：開發與測試工具，簽章用主機的原生 liboqs

---

## 🔟 相關文件參考

| 文件 | 用途 |
|------|------|
| [authenticator/bridge.py](authenticator/bridge.py) | Playwright 集成 |
| [authenticator/service.py](authenticator/service.py) | 核心認證邏輯 |
| [authenticator/touch.py](authenticator/touch.py) | 用戶驗證（Touch ID/Noop） |
| [extension/src/background/authenticator.ts](extension/src/background/authenticator.ts) | Extension 認證器 |
| [rp_server/app.py](rp_server/app.py) | RP Server |
| [codex/SECURITY_REPORTS/](codex/SECURITY_REPORTS/) | 安全分析 |

---

**最後更新**：2026-12-06（Day 12：演算法、儲存、測試、啟動方式）  
**初版**：2026-05-20
