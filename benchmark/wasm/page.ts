// 平台 ② 的瀏覽器量測頁面邏輯（Day 14）：在使用者的 Chrome 執行 runAll()，把結果送回 serve.ts 寫成 wasm.json。
//
// 量測參數與 Python 平台相同：暖機 100、量測 1000 次（day-14.md 決策 Q6）。
import { MESSAGE_BYTES, runAll, timerResolutionMs } from "./bench-core";

const WARMUP = 100;
const RUNS = 1000;

const log = document.getElementById("log") as HTMLDivElement;
const startButton = document.getElementById("start") as HTMLButtonElement;
const isolation = document.getElementById("isolation") as HTMLParagraphElement;

/** 在頁面上加一行進度訊息。 */
function say(message: string): void {
  log.textContent += `${message}\n`;
}

/** 讓瀏覽器有機會重繪畫面（量測迴圈是同步的，不讓出就看不到進度）。 */
function yieldToBrowser(): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, 0));
}

/**
 * 取得瀏覽器版本。Chrome 的 User-Agent Client Hints 可以拿到完整版本號；拿不到時退回 userAgent 字串。
 *
 * @returns 例如 "Google Chrome 143.0.7499.110"
 */
async function browserVersion(): Promise<string> {
  const uaData = (navigator as Navigator & {
    userAgentData?: { getHighEntropyValues(hints: string[]): Promise<{ fullVersionList?: Array<{ brand: string; version: string }> }> };
  }).userAgentData;
  if (uaData) {
    const values = await uaData.getHighEntropyValues(["fullVersionList"]);
    const chrome = values.fullVersionList?.find((b) => b.brand === "Google Chrome") ?? values.fullVersionList?.[0];
    if (chrome) return `${chrome.brand} ${chrome.version}`;
  }
  return navigator.userAgent;
}

isolation.textContent = crossOriginIsolated
  ? "跨來源隔離：已啟用（計時精度較高）"
  : "跨來源隔離：未啟用！計時精度會降到約 100 µs，請確認是用 bun benchmark/wasm/serve.ts 開啟的頁面。";
if (!crossOriginIsolated) isolation.className = "warn";

startButton.addEventListener("click", async () => {
  startButton.disabled = true;
  try {
    const resolutionMs = timerResolutionMs();
    say(`計時器解析度：約 ${(resolutionMs * 1000).toFixed(1)} µs`);
    const wasmBytes = await (await fetch("/bench.wasm")).arrayBuffer();
    const started = performance.now();
    const algorithms: Record<string, unknown> = {};
    // 逐一量測並在每個演算法之間讓出，讓進度顯示出來
    const results = await runAll(wasmBytes, {
      warmup: WARMUP,
      runs: RUNS,
      onProgress: (message) => say(message)
    });
    Object.assign(algorithms, results);
    await yieldToBrowser();
    say(`完成，共 ${((performance.now() - started) / 1000).toFixed(1)} 秒`);

    const result = {
      platform: "wasm",
      measuredAt: new Date().toISOString(),
      config: { warmup: WARMUP, runs: RUNS, messageBytes: MESSAGE_BYTES },
      environment: {
        language: "C（liboqs）以 Emscripten 編譯成 WebAssembly，由 JavaScript（TypeScript）呼叫",
        runtime: `${await browserVersion()} 的 WebAssembly 引擎（V8）`,
        library: "liboqs 0.16.0（commit 5a1a854b，只編入 8 個演算法）",
        compiler: "Emscripten 5.0.7，-O3，未啟用 WASM SIMD；沒有 AVX2 等 CPU 專用指令",
        userAgent: navigator.userAgent,
        crossOriginIsolated,
        timerResolutionUs: resolutionMs * 1000
      },
      algorithms
    };
    const response = await fetch("/results", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(result)
    });
    const saved = (await response.json()) as { saved: string };
    say(`結果已寫入 ${saved.saved}，可以關閉這個頁面了。`);
  } catch (error) {
    say(`量測失敗：${String(error)}`);
    startButton.disabled = false;
  }
});
