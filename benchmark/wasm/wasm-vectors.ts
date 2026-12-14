// 用 bench.wasm 對 8 個演算法各做一次運算，輸出成 JSON 給 Python 端交叉檢查（Day 14 T6）。
//
// 為什麼：bench.wasm（Emscripten 編譯的 liboqs）與原生 liboqs 是兩份分別編譯的實作；
// benchmark/tests/test_wasm_cross_check.py 會執行這個腳本，再用 liboqs-python 驗章與解封裝，
// 證明量測用 WASM 跑的是同一套演算法（做法同 Day 7 的 extension/scripts/wasm-sign-vectors.ts）。
//
// 用法：bun benchmark/wasm/wasm-vectors.ts
// 輸出（stdout）：JSON 陣列，每個演算法一筆，bytes 以標準 base64 表示：
//   簽章 {"label", "publicKey", "message", "signature"}
//   KEM  {"label", "secretKey", "ciphertext", "sharedSecret"}（Python 用 dk 解密文，比對共享秘密）
import { readFileSync } from "node:fs";

import { ALGORITHMS, MESSAGE_BYTES, WasmBench } from "./bench-core";

const WASM_BYTES = readFileSync(new URL("./bench.wasm", import.meta.url));

/** 把 bytes 轉成標準 base64（Python 端用 base64.b64decode 解回來）。 */
function toBase64(bytes: Uint8Array): string {
  return Buffer.from(bytes).toString("base64");
}

/**
 * 對每個演算法用全新的 WASM 實例做一次運算。
 * 簽章：產生金鑰 → 簽一則 32 bytes 隨機訊息；KEM：產生金鑰 → 封裝。
 *
 * @throws Error 任何一步 WASM 回傳錯誤碼
 */
async function main(): Promise<void> {
  const results: Array<Record<string, string>> = [];
  for (const alg of ALGORITHMS) {
    const bench = await WasmBench.fromBytes(WASM_BYTES);
    const handle = bench.open(alg);
    const size = bench.sizes(alg, handle);
    const e = bench.raw;
    const pk = bench.alloc(size.publicKey);
    const sk = bench.alloc(size.privateKey);
    if (alg.kind === "sig") {
      if (e.bench_sig_keypair(handle, pk, sk) !== 0) throw new Error(`${alg.label} 產生金鑰失敗`);
      const message = crypto.getRandomValues(new Uint8Array(MESSAGE_BYTES));
      const msg = bench.alloc(MESSAGE_BYTES);
      bench.write(msg, message);
      const sig = bench.alloc(size.signature);
      const sigLen = bench.alloc(4);
      if (e.bench_sig_sign(handle, sig, sigLen, msg, MESSAGE_BYTES, sk) !== 0) throw new Error(`${alg.label} 簽章失敗`);
      results.push({
        label: alg.label,
        publicKey: toBase64(bench.read(pk, size.publicKey)),
        message: toBase64(message),
        signature: toBase64(bench.read(sig, bench.readU32(sigLen)))
      });
    } else {
      if (e.bench_kem_keypair(handle, pk, sk) !== 0) throw new Error(`${alg.label} 產生金鑰失敗`);
      const ct = bench.alloc(size.ciphertext);
      const ss = bench.alloc(size.sharedSecret);
      if (e.bench_kem_encaps(handle, ct, ss, pk) !== 0) throw new Error(`${alg.label} 封裝失敗`);
      results.push({
        label: alg.label,
        secretKey: toBase64(bench.read(sk, size.privateKey)),
        ciphertext: toBase64(bench.read(ct, size.ciphertext)),
        sharedSecret: toBase64(bench.read(ss, size.sharedSecret))
      });
    }
    bench.close(alg, handle);
  }
  process.stdout.write(JSON.stringify(results));
}

await main();
