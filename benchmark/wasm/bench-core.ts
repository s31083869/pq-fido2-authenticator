// 平台 ② 的量測核心：載入 bench.wasm、呼叫 liboqs、計時並統計（Day 14）。
//
// 同一份程式給兩個地方用：
// - 瀏覽器量測頁面（page.ts）：在使用者的 Chrome 執行，量出 results/wasm.json（決策 Q13）；
// - bun 測試（bench.test.ts，T5）與 wasm-vectors.ts（T6）：用真的 bench.wasm 檢查大小與正確性。
// 量測方法與 Python 平台相同（day-14.md 架構背景 5）：32 bytes 訊息、先暖機再量測、每次單獨計時、
// 每次計時後檢查結果（簽章要驗章成功、解封裝要取回同一把共享秘密），統計定義與 benchmark/python/stats.py 相同。

import spec from "../algorithms.json";

/** algorithms.json 中的一個演算法（只列出這裡會用到的欄位）。 */
export interface AlgorithmSpec {
  label: string;
  kind: "sig" | "kem";
  oqsName: string;
  sizes: Record<string, number>;
  signatureLengthFixed?: boolean;
}

/** 8 個演算法，順序與 algorithms.json 相同（也就是報告中的順序）。 */
export const ALGORITHMS: AlgorithmSpec[] = spec.algorithms as AlgorithmSpec[];

/** 每種演算法要量的三項操作，與 Python 平台的 OPERATIONS 相同。 */
export const OPERATIONS = {
  sig: ["keygen", "sign", "verify"],
  kem: ["keygen", "encaps", "decaps"]
} as const;

/** 訊息長度：與 Python 平台相同的 32 bytes。 */
export const MESSAGE_BYTES = 32;

/** 一組耗時樣本的統計值，鍵名與 Python 的 summarize() 相同。 */
export interface Stats {
  n: number;
  median: number;
  mean: number;
  stdev: number;
  p95: number;
  min: number;
  max: number;
}

/**
 * 計算統計值，定義與 benchmark/python/stats.py 完全相同：
 * 樣本標準差除以 n−1；p95 採 nearest-rank（排序後第 ⌈0.95·n⌉ 個，從 1 起算）。
 *
 * @param samples 耗時樣本（µs），至少一個
 * @returns n、中位數、平均、樣本標準差、p95、最小、最大
 * @throws Error 沒有樣本
 */
export function summarize(samples: number[]): Stats {
  if (samples.length === 0) {
    throw new Error("沒有樣本，無法計算統計值");
  }
  const ordered = [...samples].sort((a, b) => a - b);
  const n = ordered.length;
  const mean = ordered.reduce((sum, x) => sum + x, 0) / n;
  const middle = Math.floor(n / 2);
  const median = n % 2 === 1 ? ordered[middle] : (ordered[middle - 1] + ordered[middle]) / 2;
  const variance = n > 1 ? ordered.reduce((sum, x) => sum + (x - mean) ** 2, 0) / (n - 1) : 0;
  return {
    n,
    median,
    mean,
    stdev: Math.sqrt(variance),
    p95: ordered[Math.ceil(0.95 * n) - 1],
    min: ordered[0],
    max: ordered[n - 1]
  };
}

/** bench.wasm 匯出的函式（見 bench_bridge.c）。指標與長度都是 32 位元整數。 */
interface BenchExports {
  memory: WebAssembly.Memory;
  malloc(size: number): number;
  free(ptr: number): void;
  bench_sig_new(namePtr: number): number;
  bench_sig_size(sig: number, which: number): number;
  bench_sig_keypair(sig: number, pk: number, sk: number): number;
  bench_sig_sign(sig: number, out: number, lenOut: number, msg: number, msgLen: number, sk: number): number;
  bench_sig_verify(sig: number, msg: number, msgLen: number, signature: number, sigLen: number, pk: number): number;
  bench_sig_free(sig: number): void;
  bench_kem_new(namePtr: number): number;
  bench_kem_size(kem: number, which: number): number;
  bench_kem_keypair(kem: number, pk: number, sk: number): number;
  bench_kem_encaps(kem: number, ct: number, ss: number, pk: number): number;
  bench_kem_decaps(kem: number, ss: number, ct: number, sk: number): number;
  bench_kem_free(kem: number): void;
}

/**
 * 系統 CSPRNG：liboqs 在 WASM 裡需要亂數時，經由 WASI 的 random_get 呼叫這裡。
 * crypto.getRandomValues 一次最多 65536 bytes，所以分段填。
 */
function fillRandom(target: Uint8Array): void {
  for (let offset = 0; offset < target.length; offset += 65536) {
    crypto.getRandomValues(target.subarray(offset, Math.min(offset + 65536, target.length)));
  }
}

/**
 * 包裝 bench.wasm：負責配置 WASM 記憶體、複製 bytes 進出，並提供簽章與 KEM 操作。
 *
 * 計時只包住 WASM 函式本身（*Raw 方法）；配置與複製在計時之外完成，
 * 對應 Python 平台只計時 liboqs-python 的呼叫、原生 C 只計時 liboqs 函式。
 */
export class WasmBench {
  private constructor(private readonly e: BenchExports) {}

  /**
   * 從 WASM bytes 建立實例。bench.wasm 以 STANDALONE_WASM 編譯，需要少數 WASI 匯入（與 Extension 的 pq_bridge.wasm 相同）。
   *
   * @param wasmBytes bench.wasm 的內容
   * @returns 可以呼叫 liboqs 的 WasmBench
   */
  static async fromBytes(wasmBytes: BufferSource): Promise<WasmBench> {
    let exports: BenchExports | undefined;
    const memory = (): ArrayBuffer => {
      if (!exports) throw new Error("WASM 記憶體尚未就緒");
      return exports.memory.buffer;
    };
    const imports = {
      env: { emscripten_notify_memory_growth: (_index: number): void => {} },
      wasi_snapshot_preview1: {
        proc_exit: (code: number): never => {
          throw new Error(`bench.wasm 呼叫 proc_exit(${code})`);
        },
        random_get: (buf: number, len: number): number => {
          fillRandom(new Uint8Array(memory(), buf, len));
          return 0;
        },
        fd_close: (_fd: number): number => 0,
        fd_seek: (_fd: number, _offset: bigint, _whence: number, _newOffset: number): number => 0,
        fd_write: (_fd: number, _iovs: number, _iovsLen: number, nwritten: number): number => {
          new DataView(memory()).setUint32(nwritten, 0, true);
          return 0;
        }
      }
    };
    const module = await WebAssembly.compile(wasmBytes);
    const instance = await WebAssembly.instantiate(module, imports);
    exports = instance.exports as unknown as BenchExports;
    return new WasmBench(exports);
  }

  /** 在 WASM 記憶體配置 size bytes，回傳指標。 */
  alloc(size: number): number {
    const ptr = this.e.malloc(Math.max(size, 1));
    if (ptr === 0) throw new Error(`WASM malloc(${size}) 失敗`);
    return ptr;
  }

  /** 釋放 alloc() 配置的記憶體。 */
  release(ptr: number): void {
    this.e.free(ptr);
  }

  /** 把 bytes 複製到 WASM 記憶體的 ptr。 */
  write(ptr: number, bytes: Uint8Array): void {
    new Uint8Array(this.e.memory.buffer, ptr, bytes.length).set(bytes);
  }

  /** 從 WASM 記憶體的 ptr 複製出 length bytes（回傳新陣列，不受之後記憶體擴充影響）。 */
  read(ptr: number, length: number): Uint8Array {
    return new Uint8Array(this.e.memory.buffer, ptr, length).slice();
  }

  /** 讀 ptr 處的 32 位元無號整數（小端序，WASM 的位元組順序）。 */
  readU32(ptr: number): number {
    return new DataView(this.e.memory.buffer).getUint32(ptr, true);
  }

  /**
   * 建立演算法物件（OQS_SIG 或 OQS_KEM）。
   *
   * @throws Error bench.wasm 沒有編進這個演算法
   */
  open(alg: AlgorithmSpec): number {
    const name = new TextEncoder().encode(`${alg.oqsName}\0`);
    const namePtr = this.alloc(name.length);
    this.write(namePtr, name);
    const handle = alg.kind === "sig" ? this.e.bench_sig_new(namePtr) : this.e.bench_kem_new(namePtr);
    this.release(namePtr);
    if (handle === 0) throw new Error(`bench.wasm 沒有編進 ${alg.oqsName}`);
    return handle;
  }

  /** 釋放 open() 建立的物件。 */
  close(alg: AlgorithmSpec, handle: number): void {
    if (alg.kind === "sig") this.e.bench_sig_free(handle);
    else this.e.bench_kem_free(handle);
  }

  /**
   * 查詢 liboqs 回報的大小。簽章：publicKey、privateKey、signature（上限）；
   * KEM：publicKey（ek）、privateKey（dk）、ciphertext、sharedSecret。
   */
  sizes(alg: AlgorithmSpec, handle: number): Record<string, number> {
    if (alg.kind === "sig") {
      return {
        publicKey: this.e.bench_sig_size(handle, 0),
        privateKey: this.e.bench_sig_size(handle, 1),
        signature: this.e.bench_sig_size(handle, 2)
      };
    }
    return {
      publicKey: this.e.bench_kem_size(handle, 0),
      privateKey: this.e.bench_kem_size(handle, 1),
      ciphertext: this.e.bench_kem_size(handle, 2),
      sharedSecret: this.e.bench_kem_size(handle, 3)
    };
  }

  /** 直接呼叫 WASM 的函式（不配置記憶體），給計時用。回傳 0 表示成功。 */
  get raw(): BenchExports {
    return this.e;
  }
}

/** 一個演算法的量測結果，結構與 Python 平台的輸出相同。 */
export interface AlgorithmResult {
  kind: "sig" | "kem";
  operations: Record<string, Stats>;
  sizes: Record<string, number>;
  signatureLength?: { min: number; mean: number; max: number };
  checks: Record<string, number>;
}

/** 量測選項：暖機次數、量測次數、計時函式（瀏覽器與 bun 都用 performance.now，單位毫秒）。 */
export interface BenchOptions {
  warmup: number;
  runs: number;
  now?: () => number;
  onProgress?: (message: string) => void;
}

/**
 * 量測一個簽章演算法的 KeyGen、Sign、Verify。
 *
 * 每個計時過的簽章（含暖機）都會驗章；任何一次失敗就丟錯誤，因為那表示計時的不是正確的簽章運算。
 */
function measureSignature(bench: WasmBench, alg: AlgorithmSpec, opts: BenchOptions): AlgorithmResult {
  const now = opts.now ?? (() => performance.now());
  const total = opts.warmup + opts.runs;
  const handle = bench.open(alg);
  const size = bench.sizes(alg, handle);
  const pk = bench.alloc(size.publicKey);
  const sk = bench.alloc(size.privateKey);
  const sig = bench.alloc(size.signature);
  const sigLen = bench.alloc(4);
  const msg = bench.alloc(MESSAGE_BYTES);
  const e = bench.raw;
  try {
    // KeyGen：每次產生一組新金鑰（同一塊記憶體重複寫入）
    const keygen: number[] = [];
    for (let i = 0; i < total; i++) {
      const start = now();
      const rc = e.bench_sig_keypair(handle, pk, sk);
      const elapsed = (now() - start) * 1000;
      if (rc !== 0) throw new Error(`${alg.label} 產生金鑰失敗（${rc}）`);
      if (i >= opts.warmup) keygen.push(elapsed);
    }

    // Sign：用最後一組金鑰，每次簽一則新的 32 bytes 隨機訊息；簽章複製出來留給 Verify
    const signed: Array<{ message: Uint8Array; signature: Uint8Array }> = [];
    const sign: number[] = [];
    for (let i = 0; i < total; i++) {
      const message = new Uint8Array(MESSAGE_BYTES);
      fillRandom(message);
      bench.write(msg, message);
      const start = now();
      const rc = e.bench_sig_sign(handle, sig, sigLen, msg, MESSAGE_BYTES, sk);
      const elapsed = (now() - start) * 1000;
      if (rc !== 0) throw new Error(`${alg.label} 簽章失敗（${rc}）`);
      signed.push({ message, signature: bench.read(sig, bench.readU32(sigLen)) });
      if (i >= opts.warmup) sign.push(elapsed);
    }

    // Verify：逐一驗章，計時只包住 bench_sig_verify
    const verify: number[] = [];
    let verified = 0;
    for (let i = 0; i < signed.length; i++) {
      const { message, signature } = signed[i];
      bench.write(msg, message);
      bench.write(sig, signature);
      const start = now();
      const rc = e.bench_sig_verify(handle, msg, MESSAGE_BYTES, sig, signature.length, pk);
      const elapsed = (now() - start) * 1000;
      if (rc !== 0) throw new Error(`${alg.label} 第 ${i} 個簽章驗章失敗，量測結果不可信`);
      verified++;
      if (i >= opts.warmup) verify.push(elapsed);
    }

    const lengths = signed.slice(opts.warmup).map((s) => s.signature.length);
    return {
      kind: "sig",
      operations: { keygen: summarize(keygen), sign: summarize(sign), verify: summarize(verify) },
      sizes: { publicKey: size.publicKey, privateKey: size.privateKey, signature: Math.max(...lengths) },
      signatureLength: {
        min: Math.min(...lengths),
        mean: lengths.reduce((a, b) => a + b, 0) / lengths.length,
        max: Math.max(...lengths)
      },
      checks: { signaturesVerified: verified }
    };
  } finally {
    [pk, sk, sig, sigLen, msg].forEach((p) => bench.release(p));
    bench.close(alg, handle);
  }
}

/** 比較兩段 bytes 是否完全相同。 */
function sameBytes(a: Uint8Array, b: Uint8Array): boolean {
  return a.length === b.length && a.every((x, i) => x === b[i]);
}

/**
 * 量測一個 KEM 的 KeyGen、Encaps、Decaps。
 *
 * 每次解封裝取回的共享秘密都要等於封裝時的共享秘密（FIPS 203 第 6 節），否則丟錯誤。
 */
function measureKem(bench: WasmBench, alg: AlgorithmSpec, opts: BenchOptions): AlgorithmResult {
  const now = opts.now ?? (() => performance.now());
  const total = opts.warmup + opts.runs;
  const handle = bench.open(alg);
  const size = bench.sizes(alg, handle);
  const pk = bench.alloc(size.publicKey);
  const sk = bench.alloc(size.privateKey);
  const ct = bench.alloc(size.ciphertext);
  const ss = bench.alloc(size.sharedSecret);
  const e = bench.raw;
  try {
    const keygen: number[] = [];
    for (let i = 0; i < total; i++) {
      const start = now();
      const rc = e.bench_kem_keypair(handle, pk, sk);
      const elapsed = (now() - start) * 1000;
      if (rc !== 0) throw new Error(`${alg.label} 產生金鑰失敗（${rc}）`);
      if (i >= opts.warmup) keygen.push(elapsed);
    }

    // Encaps：用最後一組 ek 封裝，密文與共享秘密複製出來留給 Decaps 檢查
    const encapsulated: Array<{ ciphertext: Uint8Array; secret: Uint8Array }> = [];
    const encaps: number[] = [];
    for (let i = 0; i < total; i++) {
      const start = now();
      const rc = e.bench_kem_encaps(handle, ct, ss, pk);
      const elapsed = (now() - start) * 1000;
      if (rc !== 0) throw new Error(`${alg.label} 封裝失敗（${rc}）`);
      encapsulated.push({ ciphertext: bench.read(ct, size.ciphertext), secret: bench.read(ss, size.sharedSecret) });
      if (i >= opts.warmup) encaps.push(elapsed);
    }

    const decaps: number[] = [];
    let matched = 0;
    for (let i = 0; i < encapsulated.length; i++) {
      bench.write(ct, encapsulated[i].ciphertext);
      const start = now();
      const rc = e.bench_kem_decaps(handle, ss, ct, sk);
      const elapsed = (now() - start) * 1000;
      if (rc !== 0 || !sameBytes(bench.read(ss, size.sharedSecret), encapsulated[i].secret)) {
        throw new Error(`${alg.label} 第 ${i} 次解封裝取回的共享秘密不同，量測結果不可信`);
      }
      matched++;
      if (i >= opts.warmup) decaps.push(elapsed);
    }

    return {
      kind: "kem",
      operations: { keygen: summarize(keygen), encaps: summarize(encaps), decaps: summarize(decaps) },
      sizes: size,
      checks: { sharedSecretsMatched: matched }
    };
  } finally {
    [pk, sk, ct, ss].forEach((p) => bench.release(p));
    bench.close(alg, handle);
  }
}

/**
 * 依 algorithms.json 的順序量測全部 8 個演算法。
 *
 * 每個演算法用全新的 WASM 實例：前一個演算法留下的記憶體狀態不影響下一個（與 Day 7 的做法相同）。
 *
 * @param wasmBytes bench.wasm 的內容
 * @param opts 暖機、量測次數與進度回報
 * @returns 每個演算法的結果，鍵為 label
 */
export async function runAll(wasmBytes: BufferSource, opts: BenchOptions): Promise<Record<string, AlgorithmResult>> {
  const results: Record<string, AlgorithmResult> = {};
  for (const alg of ALGORITHMS) {
    opts.onProgress?.(`量測 ${alg.label}…`);
    const bench = await WasmBench.fromBytes(wasmBytes);
    results[alg.label] = alg.kind === "sig" ? measureSignature(bench, alg, opts) : measureKem(bench, alg, opts);
  }
  return results;
}

/**
 * 量測計時器的解析度（毫秒）：連續呼叫 now() 直到數值改變，取觀察到的最小正間隔。
 *
 * 為什麼要記錄：瀏覽器為了防範旁道攻擊會降低 performance.now() 的精度；
 * 沒有跨來源隔離（cross-origin isolation）時 Chrome 約 100 µs，有隔離時約 5 µs。
 * 報告必須寫出實際解析度，讀者才知道短時間操作（數十 µs）的單次數據有多粗。
 */
export function timerResolutionMs(now: () => number = () => performance.now(), samples = 200): number {
  let smallest = Number.POSITIVE_INFINITY;
  for (let i = 0; i < samples; i++) {
    const t0 = now();
    let t1 = now();
    while (t1 === t0) t1 = now();
    smallest = Math.min(smallest, t1 - t0);
  }
  return smallest;
}
