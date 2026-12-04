import { base64UrlToBytes } from "@/lib/base64url";
import { WebAuthnError } from "./authenticator";
import { deleteCredential, listCredentials } from "./store";
import { trustedOriginOf, type SenderLike } from "./trusted-origins";
import type {
  AuthenticationResponsePayload,
  BridgeRequestMessage,
  BridgeResponseMessage,
  CreationRequestPayload,
  ListCredentialsResult,
  PersistedCredential,
  RegistrationResponsePayload,
  RequestRequestPayload,
  Settings,
  SignalUnknownRequestPayload
} from "@/types/messages";

// base64url 字母表（RFC 4648 §5）：A–Z、a–z、0–9、「-」、「_」，不使用「=」填充（Day 11）
const BASE64URL_PATTERN = /^[A-Za-z0-9_-]*$/;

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
 * 把 userHandle（base64url）解成 UTF-8 文字，讓清單顯示使用者名稱；解不出來時回傳 null（Day 11）。
 *
 * RP 的 user.id 是 21 個英數字，前端以 UTF-8 轉成 bytes，所以通常解得回原本的字串
 * （和 Python 的 list_credentials_metadata 相同的盡力解碼）。
 *
 * @param userHandle 憑證紀錄中的 userHandle（base64url）
 * @returns 解碼後的文字，或 null
 */
function decodeUserHandle(userHandle: string): string | null {
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(base64UrlToBytes(userHandle));
  } catch {
    return null;
  }
}

/**
 * 列出呼叫者網站的憑證（Day 11 的 `list` action，demo 專用）。
 *
 * 真的瀏覽器不會讓網頁列出 Authenticator 裡的憑證；這裡為了 demo 的憑證清單提供，
 * 但只回傳 rpId 等於呼叫者網域的憑證，不把使用者在其他網站（例如 Yubico）的憑證交給這個頁面。
 *
 * @param origin Chrome 給的 sender origin（已通過可信清單檢查）
 * @param records chrome.storage 裡的全部憑證
 * @returns 和 Python bridge `__pqListCredentials` 相同格式的清單
 */
function listForOrigin(origin: string, records: PersistedCredential[]): ListCredentialsResult {
  const host = new URL(origin).hostname;
  return {
    credentials: records
      .filter((record) => record.rpId === host)
      .map((record) => ({
        id: record.credentialId,
        rp_id: record.rpId,
        user_handle: record.userHandle,
        decoded_user_handle: decodeUserHandle(record.userHandle),
        // Extension 沒有記錄最後使用時間，前端會把 null 排在最後
        last_used: null
      }))
  };
}

/**
 * 處理 PublicKeyCredential.signalUnknownCredential()（Day 11 的 `signalUnknown` action）。
 *
 * 依 WebAuthn Level 3 §5.1.10.2 的順序：
 * 1. credentialId 不是合法的 base64url → TypeError；
 * 2. rpId 必須屬於呼叫者的 origin（§5.1.10.1）→ 否則 SecurityError。沿用 authenticator.ts 的規則：
 *    rpId 必須等於 origin 的網域；
 * 3. 只刪除 rpId 與 credential ID 都相符的憑證（store.ts 的 deleteCredential）。
 * 規格允許刪除或隱藏，使用者 12/4 選擇刪除。
 *
 * @param payload 頁面傳來的 rpId 與 credentialId（未經檢查）
 * @param origin Chrome 給的 sender origin，不是頁面自稱的值
 * @param remove 刪除函式；實際執行時是 store.ts 的 deleteCredential
 * @throws WebAuthnError name 為 TypeError 或 SecurityError
 */
async function signalUnknown(
  payload: SignalUnknownRequestPayload,
  origin: string,
  remove: (rpId: string, credentialId: string) => Promise<void>
): Promise<void> {
  const { rpId, credentialId } = payload ?? {};
  // 第 1 步：長度除以 4 餘 1 的字串無法解碼成整數個 bytes（RFC 4648 §4）
  if (typeof credentialId !== "string" || !BASE64URL_PATTERN.test(credentialId) || credentialId.length % 4 === 1) {
    throw new WebAuthnError("TypeError", "credentialId is not a valid base64url string");
  }
  // 第 2 步：rpId 必須等於呼叫者網域，否則任何可信網站都能刪另一個網站的憑證
  const host = new URL(origin).hostname;
  if (rpId !== host) {
    throw new WebAuthnError("SecurityError", `rpId mismatch: ${String(rpId)} vs ${host}`);
  }
  // 第 3 步：rpId 與 ID 都相符才刪；找不到就安靜結束（§5.1.10：不透露是否刪除）
  await remove(rpId, credentialId);
}

/**
 * handleBridgeRequest 需要的憑證儲存介面（Day 11）。
 *
 * 為什麼抽成介面：實際執行時用 store.ts（chrome.storage）；測試可以換成 chrome.storage 的 mock。
 */
export interface BridgeCredentialStore {
  listCredentials(): Promise<PersistedCredential[]>;
  deleteCredential(rpId: string, credentialId: string): Promise<void>;
}

const chromeCredentialStore: BridgeCredentialStore = { listCredentials, deleteCredential };

/**
 * 處理 content script 轉來的請求：檢查來源 → 改用真實 origin → 依 action 分派。
 *
 * 在 WebAuthn 的分工裡，background 扮演「瀏覽器」：§5.8.1 規定 clientDataJSON 的 origin 由瀏覽器
 * 依呼叫者真實來源填入，網頁無法指定。因此這裡**丟掉頁面在 payload 自稱的 origin**，換成 Chrome 給的
 * sender origin。否則信任兩個網站之後，localhost:3000 的頁面可以自稱 `https://demo.yubico.com`，
 * 通過 authenticator 的 rpId 檢查，拿到使用者 Yubico 憑證的簽章（Day 8 架構背景第 3 點）。
 *
 * action 共四種：
 * - `create`／`get`：navigator.credentials.create/get，交給 authenticator；
 * - `list`（Day 11）：列出呼叫者網站的憑證，給前端的憑證清單；
 * - `signalUnknown`（Day 11）：PublicKeyCredential.signalUnknownCredential，刪除 RP 不認得的憑證。
 * 四種都先做同一個 sender 檢查；不可信的網站連清單都拿不到。
 *
 * 不依賴 `chrome.*`，所以可以直接測試；index.ts 只負責把 Chrome 的訊息接進來。
 *
 * @param message content script 轉來的請求
 * @param sender Chrome 提供的訊息來源
 * @param authenticator 負責產生憑證與簽章的 authenticator
 * @param loadSettings 讀取使用者設定（實際執行時讀 chrome.storage）
 * @param credentialStore 憑證儲存，預設為 chrome.storage（store.ts）
 * @returns 成功時含結果（list 為清單、signalUnknown 為 null）；來源不可信或處理失敗時為錯誤回應
 */
export async function handleBridgeRequest(
  message: BridgeRequestMessage,
  sender: SenderLike,
  authenticator: BridgeAuthenticator,
  loadSettings: () => Promise<Settings>,
  credentialStore: BridgeCredentialStore = chromeCredentialStore
): Promise<BridgeResponseMessage> {
  const origin = trustedOriginOf(sender);
  if (origin === null) {
    return { ok: false, error: { name: "SecurityError", message: "Sender origin is not allowed" } };
  }
  try {
    if (message.action === "list") {
      return { ok: true, result: listForOrigin(origin, await credentialStore.listCredentials()) };
    }
    if (message.action === "signalUnknown") {
      await signalUnknown(message.payload, origin, credentialStore.deleteCredential);
      return { ok: true, result: null };
    }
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
