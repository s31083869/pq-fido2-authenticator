import { PQAuthenticator } from "./authenticator";
import { handleBridgeRequest, normalizeError } from "./bridge-handler";
import { checkNativeUvHostStatus, type NativeUvMode } from "./native-uv";
import { getSettings, saveSettings } from "./store";
import type { BridgeRequestMessage } from "@/types/messages";

const authenticator = new PQAuthenticator();

interface UvStatusRequestMessage {
  channel: "PQ_UV_STATUS";
  action: "check";
  mode?: NativeUvMode;
}

async function ensureDefaultSettings(): Promise<void> {
  const settings = await getSettings();
  await saveSettings(settings);
}

function isExtensionSender(sender: chrome.runtime.MessageSender): boolean {
  return sender.id === chrome.runtime.id;
}

async function handleNativeUvStatus(mode?: NativeUvMode) {
  const status = await checkNativeUvHostStatus(mode);
  return {
    ok: true as const,
    result: status
  };
}

function isUvStatusRequest(message: unknown): message is UvStatusRequestMessage {
  if (!message || typeof message !== "object") {
    return false;
  }
  const record = message as Record<string, unknown>;
  return record.channel === "PQ_UV_STATUS" && record.action === "check";
}

function isBridgeRequest(message: unknown): message is BridgeRequestMessage {
  if (!message || typeof message !== "object") {
    return false;
  }
  const record = message as Record<string, unknown>;
  return record.channel === "PQ_WEBAUTHN_BRIDGE";
}

chrome.runtime.onInstalled.addListener(() => {
  void ensureDefaultSettings();
});

/**
 * background 的訊息入口：分派兩種訊息。
 *
 * - `PQ_UV_STATUS`：只有 Extension 自己的頁面（選項頁）能查詢 native host 狀態。
 * - `PQ_WEBAUTHN_BRIDGE`：content script 轉來的 navigator.credentials.create/get，交給 handleBridgeRequest。
 *
 * 回傳 true 代表會非同步呼叫 sendResponse（Chrome 的規定，否則訊息通道會先關閉）；
 * 其他訊息不處理，回傳 undefined。
 */
chrome.runtime.onMessage.addListener((message: unknown, sender, sendResponse) => {
  if (isUvStatusRequest(message)) {
    if (!isExtensionSender(sender)) {
      sendResponse({
        ok: false,
        error: {
          name: "SecurityError",
          message: "Only extension pages can request UV host status"
        }
      });
      return;
    }
    void handleNativeUvStatus(message.mode)
      .then(sendResponse)
      .catch((error) => sendResponse(normalizeError(error)));
    return true;
  }

  if (!isBridgeRequest(message)) {
    return;
  }

  // 來源檢查與 origin 覆蓋都在 handleBridgeRequest 裡（Day 8，決策 D5）：只服務 TRUSTED_ORIGINS 的頁面，
  // 並改用 Chrome 給的 sender origin，不採用頁面在 payload 自稱的 origin（WebAuthn §5.8.1）。
  void handleBridgeRequest(message, sender, authenticator, getSettings).then(sendResponse);

  return true;
});
