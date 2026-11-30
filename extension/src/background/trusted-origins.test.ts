import { describe, expect, test } from "bun:test";
import manifest from "../../public/manifest.json";
import { TRUSTED_ORIGINS, trustedOriginOf } from "./trusted-origins";

// Day 8 測試：Extension 信任哪些網頁（決策 D5），以及 manifest 的注入範圍是否和信任清單一致。
// 預期值依據：決策 D5（只開放 http://localhost:3000）、RFC 6454（origin＝協定＋網域＋埠，照字面比對）、
// Chrome Match patterns 文件（pattern 沒寫埠時符合所有埠）。

describe("Day 8 T1: localhost:3000 的頁面被信任（決策 D5）", () => {
  // sender.url 是 Chrome 填入的呼叫者網址；origin 只取協定＋網域＋埠，路徑與查詢字串都要去掉。
  test.each(["http://localhost:3000/", "http://localhost:3000/register?step=2"])(
    "trusts_localhost_3000_sender_url %s",
    (url) => {
      expect(trustedOriginOf({ url })).toBe("http://localhost:3000");
    }
  );

  // Chrome 80 之後 MessageSender 另外提供 origin 欄位；有提供時也要能直接用。
  test("trusts_localhost_3000_sender_origin_field", () => {
    expect(trustedOriginOf({ origin: "http://localhost:3000", url: "http://localhost:3000/login" })).toBe(
      "http://localhost:3000"
    );
  });
});

describe("Day 8 T2: demo.yubico.com 仍被信任（既有行為不變）", () => {
  test("trusts_yubico_demo_sender", () => {
    expect(trustedOriginOf({ url: "https://demo.yubico.com/webauthn-technical/registration" })).toBe(
      "https://demo.yubico.com"
    );
  });
});

describe("Day 8 T3: 其他來源一律不信任（origin 三個部分都要相同，RFC 6454）", () => {
  test.each([
    // 埠不同：D5 只開放 3000 埠
    ["http://localhost:3001/", "埠不同"],
    // 協定不同
    ["https://localhost:3000/", "協定不同"],
    // 和 localhost 是同一台機器，但主機名稱字面不同，是另一個 origin
    ["http://127.0.0.1:3000/", "主機名稱字面不同"],
    // 「localhost:3000」只是更長網域的一部分（3000.evil.example 不是合法的埠，網址無效）
    ["http://localhost:3000.evil.example/", "偽裝成 localhost 的網域"],
    // @ 之前是帳號密碼，真正的主機是 evil.example
    ["http://localhost:3000@evil.example/", "以帳號欄位偽裝"],
    // 只是查詢字串裡出現 localhost
    ["https://evil.example/?next=http://localhost:3000", "查詢字串含 localhost"],
    // 使用者決定（11/30）：只信任 https 的 Yubico
    ["http://demo.yubico.com/", "Yubico 用 http"],
    // 不是合法網址
    ["not a url", "不合法網址"]
  ])("rejects_untrusted_sender %s（%s）", (url) => {
    expect(trustedOriginOf({ url })).toBeNull();
  });

  // origin 欄位優先：就算 url 看起來可信，Chrome 給的 origin 不在清單內也不信任（例如 sandbox iframe 的 "null"）。
  test("rejects_sender_whose_origin_field_is_not_trusted", () => {
    expect(trustedOriginOf({ origin: "null", url: "http://localhost:3000/" })).toBeNull();
  });

  test("rejects_sender_without_url_or_origin", () => {
    expect(trustedOriginOf({})).toBeNull();
  });
});

describe("Day 8 T5: manifest 的注入範圍恰好是兩個網站，且和信任清單一致", () => {
  // 外部依據的預期值：D5 + Chrome Match patterns（必須寫出埠，不能用不限埠的 http://localhost/*）。
  const EXPECTED_PATTERNS = ["http://localhost:3000/*", "https://demo.yubico.com/*"];

  test("trusted_origins_are_exactly_yubico_and_localhost_3000", () => {
    expect([...TRUSTED_ORIGINS].sort()).toEqual(["http://localhost:3000", "https://demo.yubico.com"]);
  });

  // manifest 有三處決定 Extension 能在哪些網址運作，任一處漏掉都會讓攔截失效，多寫則擴大攻擊面。
  const sections: Array<[string, string[]]> = [
    ["host_permissions", manifest.host_permissions],
    ["content_scripts[0].matches", manifest.content_scripts[0].matches],
    ["web_accessible_resources[0].matches", manifest.web_accessible_resources[0].matches]
  ];

  test.each(sections)("manifest_%s_matches_exactly_trusted_origins", (_name, patterns) => {
    expect([...patterns].sort()).toEqual(EXPECTED_PATTERNS);
    // 和程式裡的信任清單一一對應，避免兩邊各改各的
    expect([...patterns].sort()).toEqual(TRUSTED_ORIGINS.map((origin) => `${origin}/*`).sort());
  });
});
