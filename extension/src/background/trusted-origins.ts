/**
 * Extension 願意服務的網頁 origin（協定＋網域＋埠，RFC 6454）。
 *
 * - `https://demo.yubico.com`：原本的展示網站。
 * - `http://localhost:3000`：本機 RP（決策 D5）。Yubico demo 不宣告 FN-DSA（-54/-55），只有本機 RP 能做
 *   Extension 路線的 FN-DSA 端到端測試。**僅供開發與展示，發佈前要拿掉**（11/30 使用者決定採 (A)）。
 *
 * 必須和 `public/manifest.json` 三處 matches 一一對應（Day 8 T5 檢查）：manifest 決定 Chrome 把 content script
 * 注入哪些網址（第一道門），這份清單是 background 自己的檢查（第二道門，縱深防禦）。
 */
export const TRUSTED_ORIGINS = ["https://demo.yubico.com", "http://localhost:3000"] as const;

/**
 * Chrome 的 `runtime.MessageSender` 中，判斷來源會用到的兩個欄位。
 *
 * 兩者都由 Chrome 依送出訊息的頁面（或 iframe）填入，網頁無法指定；`origin` 自 Chrome 80 起提供。
 * 相對地，訊息 payload 裡的 `origin` 是頁面自己寫的，不能拿來做安全判斷。
 */
export interface SenderLike {
  origin?: string;
  url?: string;
}

/**
 * 取出 sender 的 origin；在 TRUSTED_ORIGINS 內才回傳，否則回傳 null。
 *
 * 為什麼比對完整 origin：只比網域時，`http://demo.yubico.com` 或 localhost 的任何埠都會被當成可信。
 * origin 依 RFC 6454 由協定、主機、埠組成，主機名稱照字面比對，所以 `127.0.0.1` 和 `localhost` 是不同 origin。
 *
 * 來源優先順序：有 `sender.origin` 就用它（Chrome 給的真實 origin，sandbox iframe 會是 "null"），
 * 沒有才從 `sender.url` 推出（`new URL()` 會正確處理 `localhost:3000@evil.example` 這種帳號欄位偽裝）。
 *
 * @param sender Chrome 提供的訊息來源
 * @returns 可信時回傳 origin 字串（例如 `http://localhost:3000`），否則回傳 null
 */
export function trustedOriginOf(sender: SenderLike): string | null {
  let origin = sender.origin;
  if (origin === undefined) {
    if (!sender.url) {
      return null;
    }
    try {
      origin = new URL(sender.url).origin;
    } catch {
      return null;
    }
  }
  return (TRUSTED_ORIGINS as readonly string[]).includes(origin) ? origin : null;
}
