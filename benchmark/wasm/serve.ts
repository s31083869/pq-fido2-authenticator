// 平台 ② 的本機量測伺服器（Day 14）：讓使用者在自己的 Chrome 開量測頁面，結果直接寫回 results/wasm.json。
//
// 為什麼要伺服器：
// 1. 跨來源隔離：回應帶 COOP／COEP 標頭，頁面才會 crossOriginIsolated，Chrome 的 performance.now() 精度
//    才會從約 100 µs 提高到約 5 µs（day-14.md 架構背景 5；量測頁面會記錄實際解析度）。
// 2. 瀏覽器拿不到 CPU 型號與作業系統版本，由伺服器補上，與另兩個平台的環境欄位一致。
// 3. 結果用 POST /results 直接寫進 benchmark/results/wasm.json，使用者不必手動搬檔案。
//
// 用法（專案根目錄）：bun benchmark/wasm/serve.ts，再用 Chrome 開 http://localhost:8787
import { cpus, release, version } from "node:os";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const RESULTS_PATH = join(HERE, "..", "results", "wasm.json");
const PORT = 8787;

// 跨來源隔離需要的兩個標頭（HTML 規格的 cross-origin isolation）
const ISOLATION_HEADERS = {
  "Cross-Origin-Opener-Policy": "same-origin",
  "Cross-Origin-Embedder-Policy": "require-corp"
};

// 啟動時把 page.ts 打包成瀏覽器可執行的 JavaScript（含 bench-core.ts 與 algorithms.json）
const build = await Bun.build({ entrypoints: [join(HERE, "page.ts")], target: "browser" });
if (!build.success) {
  console.error(build.logs);
  throw new Error("page.ts 打包失敗");
}
const pageJs = await build.outputs[0].text();

/**
 * 伺服器端補上的環境資訊：CPU 型號與作業系統（瀏覽器基於隱私無法取得）。
 *
 * @returns cpu、os 兩個欄位
 */
function hostEnvironment(): { cpu: string; os: string } {
  return { cpu: cpus()[0]?.model.trim() ?? "未知", os: `${version()}（${release()}）` };
}

Bun.serve({
  port: PORT,
  hostname: "localhost",
  async fetch(request) {
    const url = new URL(request.url);
    if (request.method === "GET" && url.pathname === "/") {
      return new Response(readFileSync(join(HERE, "index.html")), {
        headers: { "Content-Type": "text/html; charset=utf-8", ...ISOLATION_HEADERS }
      });
    }
    if (request.method === "GET" && url.pathname === "/page.js") {
      return new Response(pageJs, { headers: { "Content-Type": "text/javascript; charset=utf-8", ...ISOLATION_HEADERS } });
    }
    if (request.method === "GET" && url.pathname === "/bench.wasm") {
      return new Response(readFileSync(join(HERE, "bench.wasm")), {
        headers: { "Content-Type": "application/wasm", ...ISOLATION_HEADERS }
      });
    }
    if (request.method === "POST" && url.pathname === "/results") {
      // 頁面送來的量測結果，補上主機環境後寫檔
      const result = (await request.json()) as { environment: Record<string, unknown> };
      result.environment = { ...hostEnvironment(), ...result.environment };
      mkdirSync(dirname(RESULTS_PATH), { recursive: true });
      writeFileSync(RESULTS_PATH, `${JSON.stringify(result, null, 2)}\n`, "utf-8");
      console.log(`已寫出 ${RESULTS_PATH}`);
      return new Response(JSON.stringify({ saved: RESULTS_PATH }), { headers: ISOLATION_HEADERS });
    }
    return new Response("Not found", { status: 404 });
  }
});

console.log(`量測頁面：請用 Chrome 開 http://localhost:${PORT}`);
