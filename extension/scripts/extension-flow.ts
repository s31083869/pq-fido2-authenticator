// 讓 pytest 驅動真的 Extension authenticator（PQAuthenticator + 真的 pq_bridge.wasm）的常駐腳本（Day 10 T2–T4）。
//
// 為什麼：Extension 路線的註冊與登入，原本只在 Day 9 由使用者在 Chrome 裡手動跑過。這支腳本把
// background 裡的 PQAuthenticator 拿出來，在 bun 裡用真的 WASM 簽章，讓 tests/integration/test_extension_route.py
// 能把它產生的 credential／assertion 交給真的 RP 驗證（workflow.md F14、F15；CLAUDE.md「真實密碼學」）。
// injected／content／bridge-handler 不在這裡，由 Day 8 單元測試與 Day 9 手動端到端覆蓋。
//
// 用法：bun extension/scripts/extension-flow.ts
// 協定：stdin 每行一個 JSON 指令，stdout 每行回一個 JSON 結果，直到 stdin 關閉為止：
//   {"op": "create", "payload": CreationRequestPayload}  → makeCredential 的結果
//   {"op": "get", "payload": RequestRequestPayload}      → getAssertion 的結果
//   {"op": "credentials"}                                → chrome.storage 裡的憑證（不含私鑰）
//   成功 {"ok": true, "result": …}；失敗 {"ok": false, "name": "<錯誤名稱>", "message": "<訊息>"}
// 只用於測試：chrome.storage 是記憶體裡的 mock，程序結束就消失。
import { readFileSync } from "node:fs";

import { PQAuthenticator } from "../src/background/authenticator";
import { LiboqsWasmBridge } from "../src/background/liboqs-wasm-bridge";
import type { GeneratedKeyPair, PQSigner } from "../src/background/pq-signer";
import { listCredentials } from "../src/background/store";
import { createChromeStorageMock } from "../src/background/test-utils";
import type { Settings, SupportedAlg } from "../src/types/messages";

// 進 git 的那一份 WASM，和 Extension 實際載入的檔案相同（extension/public/wasm/pq_bridge.wasm）
const WASM_PATH = new URL("../public/wasm/pq_bridge.wasm", import.meta.url);

// soft-auto：不呼叫 native host，自動化測試不跳出 Windows Hello（CLAUDE.md「環境注意事項」）。
// defaultAlgorithm 只在 RP 沒指定順序時才有作用；演算法選擇由 RP 的 pubKeyCredParams 決定（F13、F16）。
const SETTINGS: Settings = {
  enabled: true,
  defaultAlgorithm: -48,
  uvMode: "soft-auto"
};

/**
 * 用讀進來的 WASM bytes 建立的簽章器。
 *
 * 為什麼不用 LiboqsWasmSigner：它透過 chrome.runtime 的網址載入 WASM，只能在 Extension 裡執行；
 * 這裡改從檔案讀取同一份 WASM，金鑰產生與簽章走的是同一個 LiboqsWasmBridge。
 */
class FileWasmSigner implements PQSigner {
  /** @param bridge 已用 pq_bridge.wasm 的 bytes 初始化的 WASM 橋接，整個程序共用一個 */
  constructor(private readonly bridge: LiboqsWasmBridge) {}

  /**
   * 用 WASM 版 liboqs 產生金鑰對（註冊時 makeCredential 呼叫）。
   *
   * @param algorithm COSE 演算法編號（-48／-49／-50／-54／-55）
   * @returns 原始公鑰與私鑰 bytes；公鑰會被包成 COSE_Key 放進 authData 的 credentialPublicKey
   */
  async generateKeyPair(algorithm: SupportedAlg): Promise<GeneratedKeyPair> {
    return this.bridge.generateKeyPair(algorithm);
  }

  /**
   * 用 WASM 版 liboqs 簽章（登入時 getAssertion 呼叫）。
   *
   * @param algorithm 註冊時選定、存在 chrome.storage 的 COSE 演算法編號
   * @param privateKey 註冊時存下的私鑰
   * @param message 被簽的資料：authenticatorData ‖ SHA-256(clientDataJSON)（WebAuthn §6.3.3）
   * @returns 簽章；FN-DSA 長度不固定，原封不動回傳
   */
  async sign(algorithm: SupportedAlg, privateKey: Uint8Array, message: Uint8Array): Promise<Uint8Array> {
    return this.bridge.sign(algorithm, privateKey, message);
  }
}

/**
 * 執行一個指令。
 *
 * @param authenticator 這個程序唯一的 PQAuthenticator（憑證都存在同一個 chrome.storage mock）
 * @param command 解析後的指令
 * @returns 要放進回應 result 欄位的值
 * @throws Error 不認得的 op
 */
async function run(authenticator: PQAuthenticator, command: { op: string; payload?: unknown }): Promise<unknown> {
  switch (command.op) {
    case "create":
      return authenticator.makeCredential(command.payload as never, SETTINGS);
    case "get":
      return authenticator.getAssertion(command.payload as never, SETTINGS);
    case "credentials":
      // 私鑰不輸出：測試只需要比對 credentialId、algorithm、publicKey
      return (await listCredentials()).map(({ privateKey: _privateKey, ...rest }) => rest);
    default:
      throw new Error(`unknown op: ${command.op}`);
  }
}

/** 逐行讀取 stdin 的指令並回應，直到 stdin 關閉。單一指令失敗只回報錯誤，不中斷程序。 */
async function main(): Promise<void> {
  // PQAuthenticator 透過 store.ts 讀寫 chrome.storage.local；在 bun 裡換成記憶體版
  (globalThis as unknown as { chrome: unknown }).chrome = createChromeStorageMock();
  const bridge = await LiboqsWasmBridge.fromBytes(readFileSync(WASM_PATH));
  const authenticator = new PQAuthenticator(new FileWasmSigner(bridge));

  for await (const line of console) {
    if (!line.trim()) {
      continue;
    }
    let reply: Record<string, unknown>;
    try {
      reply = { ok: true, result: await run(authenticator, JSON.parse(line)) };
    } catch (error) {
      const { name, message } = error instanceof Error ? error : { name: "Error", message: String(error) };
      reply = { ok: false, name, message };
    }
    process.stdout.write(`${JSON.stringify(reply)}\n`);
  }
}

await main();
