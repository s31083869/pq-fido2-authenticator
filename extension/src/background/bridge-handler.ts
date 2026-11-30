import { WebAuthnError } from "./authenticator";
import { trustedOriginOf, type SenderLike } from "./trusted-origins";
import type {
  AuthenticationResponsePayload,
  BridgeRequestMessage,
  BridgeResponseMessage,
  CreationRequestPayload,
  RegistrationResponsePayload,
  RequestRequestPayload,
  Settings
} from "@/types/messages";

/**
 * handleBridgeRequest 需要的 authenticator 介面。
 *
 * 為什麼抽成介面：PQAuthenticator 符合它；測試可以換成只記錄收到哪個 origin 的假物件（Day 8 T4）。
 */
export interface BridgeAuthenticator {
  makeCredential(payload: CreationRequestPayload, settings: Settings): Promise<RegistrationResponsePayload>;
  getAssertion(payload: RequestRequestPayload, settings: Settings): Promise<AuthenticationResponsePayload>;
}

/**
 * 把 authenticator 丟出的錯誤轉成回給頁面的錯誤訊息（自 index.ts 移入，行為不變）。
 *
 * WebAuthnError 的 name（例如 SecurityError、NotAllowedError）會原樣交給 injected.js，
 * 讓頁面收到和真的 WebAuthn 相同的 DOMException 名稱。
 *
 * @param error 任意被丟出的值
 * @returns `ok: false` 的回應，含錯誤名稱與訊息
 */
export function normalizeError(error: unknown): BridgeResponseMessage {
  if (error instanceof WebAuthnError) {
    return { ok: false, error: { name: error.name, message: error.message } };
  }
  if (error instanceof Error) {
    return { ok: false, error: { name: error.name || "Error", message: error.message } };
  }
  return { ok: false, error: { name: "Error", message: "Unknown extension error" } };
}

/**
 * 處理 content script 轉來的 WebAuthn 請求：檢查來源 → 改用真實 origin → 交給 authenticator。
 *
 * 在 WebAuthn 的分工裡，background 扮演「瀏覽器」：§5.8.1 規定 clientDataJSON 的 origin 由瀏覽器
 * 依呼叫者真實來源填入，網頁無法指定。因此這裡**丟掉頁面在 payload 自稱的 origin**，換成 Chrome 給的
 * sender origin。否則信任兩個網站之後，localhost:3000 的頁面可以自稱 `https://demo.yubico.com`，
 * 通過 authenticator 的 rpId 檢查，拿到使用者 Yubico 憑證的簽章（Day 8 架構背景第 3 點）。
 *
 * 不依賴 `chrome.*`，所以可以直接測試；index.ts 只負責把 Chrome 的訊息接進來。
 *
 * @param message content script 轉來的請求（action 為 create 或 get）
 * @param sender Chrome 提供的訊息來源
 * @param authenticator 負責產生憑證與簽章的 authenticator
 * @param loadSettings 讀取使用者設定（實際執行時讀 chrome.storage）
 * @returns 成功時含註冊或登入結果；來源不可信或 authenticator 失敗時為錯誤回應
 */
export async function handleBridgeRequest(
  message: BridgeRequestMessage,
  sender: SenderLike,
  authenticator: BridgeAuthenticator,
  loadSettings: () => Promise<Settings>
): Promise<BridgeResponseMessage> {
  const origin = trustedOriginOf(sender);
  if (origin === null) {
    return { ok: false, error: { name: "SecurityError", message: "Sender origin is not allowed" } };
  }
  try {
    const settings = await loadSettings();
    if (message.action === "create") {
      const result = await authenticator.makeCredential({ ...message.payload, origin }, settings);
      return { ok: true, result };
    }
    const result = await authenticator.getAssertion({ ...message.payload, origin }, settings);
    return { ok: true, result };
  } catch (error) {
    return normalizeError(error);
  }
}
