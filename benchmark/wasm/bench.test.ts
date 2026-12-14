// 量測用 WASM 的測試（Day 14 T5）。
//
// 依據：FIPS 203 Table 3、FIPS 204 Table 2、Falcon 規格 v1.2 第 3.11 節（大小，預期值來自 benchmark/algorithms.json，
// 是從規格書抄來的）；FIPS 204／Falcon 的 Verify 正確性與 FIPS 203 第 6 節（Decaps 取回同一把共享秘密）。
// 另外把簽章改掉 1 byte，確認 bench_sig_verify 真的有在驗（不會無條件回傳成功）。
// 統計函式 summarize() 用與 T4 相同的手算預期值，確認 WASM 平台與 Python 平台的統計定義一致。
import { describe, expect, test } from "bun:test";
import { readFileSync } from "node:fs";

import { ALGORITHMS, MESSAGE_BYTES, OPERATIONS, runAll, summarize, WasmBench } from "./bench-core";

// 進 git 的量測用 WASM（由 build-bench-wasm.sh 產生）
const WASM_BYTES = readFileSync(new URL("./bench.wasm", import.meta.url));

describe("T5：bench.wasm 的大小與正確性", () => {
  for (const alg of ALGORITHMS) {
    test(`${alg.label}：大小等於規格值，運算結果正確`, async () => {
      const bench = await WasmBench.fromBytes(WASM_BYTES);
      const handle = bench.open(alg);
      const size = bench.sizes(alg, handle);
      const e = bench.raw;
      // liboqs 回報的大小必須等於規格值（Falcon 的 signature 是上限）
      expect(size).toEqual(alg.sizes);

      const pk = bench.alloc(size.publicKey);
      const sk = bench.alloc(size.privateKey);
      if (alg.kind === "sig") {
        expect(e.bench_sig_keypair(handle, pk, sk)).toBe(0);
        const msg = bench.alloc(MESSAGE_BYTES);
        bench.write(msg, crypto.getRandomValues(new Uint8Array(MESSAGE_BYTES)));
        const sig = bench.alloc(size.signature);
        const sigLen = bench.alloc(4);
        expect(e.bench_sig_sign(handle, sig, sigLen, msg, MESSAGE_BYTES, sk)).toBe(0);
        const length = bench.readU32(sigLen);
        if (alg.signatureLengthFixed) {
          expect(length).toBe(alg.sizes.signature);
        } else {
          expect(length).toBeGreaterThan(0);
          expect(length).toBeLessThanOrEqual(alg.sizes.signature);
        }
        // 正確的簽章 → 驗章成功
        expect(e.bench_sig_verify(handle, msg, MESSAGE_BYTES, sig, length, pk)).toBe(0);
        // 簽章最後 1 byte 翻轉 → 驗章必須失敗
        const tampered = bench.read(sig, length);
        tampered[length - 1] ^= 0x01;
        bench.write(sig, tampered);
        expect(e.bench_sig_verify(handle, msg, MESSAGE_BYTES, sig, length, pk)).not.toBe(0);
      } else {
        expect(e.bench_kem_keypair(handle, pk, sk)).toBe(0);
        const ct = bench.alloc(size.ciphertext);
        const ssEnc = bench.alloc(size.sharedSecret);
        const ssDec = bench.alloc(size.sharedSecret);
        expect(e.bench_kem_encaps(handle, ct, ssEnc, pk)).toBe(0);
        expect(e.bench_kem_decaps(handle, ssDec, ct, sk)).toBe(0);
        // 解封裝取回的共享秘密等於封裝時的共享秘密
        expect(bench.read(ssDec, size.sharedSecret)).toEqual(bench.read(ssEnc, size.sharedSecret));
      }
      bench.close(alg, handle);
    });
  }

  test("runAll：少量次數跑完 8 個演算法，計時的都是正確的運算", async () => {
    const results = await runAll(WASM_BYTES, { warmup: 2, runs: 5 });
    expect(Object.keys(results)).toEqual(ALGORITHMS.map((a) => a.label));
    for (const alg of ALGORITHMS) {
      const entry = results[alg.label];
      expect(Object.keys(entry.operations)).toEqual([...OPERATIONS[alg.kind]]);
      for (const stats of Object.values(entry.operations)) {
        expect(stats.n).toBe(5);
      }
      // 每個計時過的運算（含暖機 2 次）都通過檢查
      expect(entry.checks).toEqual(alg.kind === "sig" ? { signaturesVerified: 7 } : { sharedSecretsMatched: 7 });
    }
  });
});

describe("T5：統計定義與 Python 平台相同（同 T4 的手算值）", () => {
  test("1..100：中位數 50.5、平均 50.5、樣本標準差 √(100·101/12)、p95 = 95", () => {
    const samples = Array.from({ length: 100 }, (_, i) => 100 - i);
    const stats = summarize(samples);
    expect(stats.n).toBe(100);
    expect(stats.median).toBeCloseTo(50.5, 10);
    expect(stats.mean).toBeCloseTo(50.5, 10);
    expect(stats.stdev).toBeCloseTo(Math.sqrt((100 * 101) / 12), 10);
    expect(stats.p95).toBe(95);
  });
});
