import { beforeEach, describe, expect, test } from "bun:test";
import { handleBridgeRequest, type BridgeAuthenticator } from "./bridge-handler";
import { listCredentials, upsertCredential } from "./store";
import { createChromeStorageMock, deterministicBase64Url } from "./test-utils";
import type { BridgeRequestMessage, PersistedCredential, Settings } from "@/types/messages";

// Day 11 T7–T9：Extension background 的 `list`（列出憑證）與 `signalUnknown`（刪除 RP 不認得的憑證）。
// 依據：
// - WebAuthn Level 3 §5.1.10.2 signalUnknownCredential：credentialId 不是 base64url → TypeError；
//   rpId 必須屬於呼叫者 origin（§5.1.10.1）→ 否則 SecurityError；只刪 rpId 與 ID 都相符的憑證。
// - Day 8 的 sender 檢查（trusted-origins.ts）：只服務可信網站，origin 用 Chrome 給的 sender，不信 payload。
// - day-11.md 架構背景第 4 點：list 只回傳「rpId 等於呼叫者網域」的憑證，不把 Yubico 的憑證交給 localhost。

const SETTINGS: Settings = { enabled: true, defaultAlgorithm: -48, uvMode: "soft-auto" };
const loadSettings = async () => SETTINGS;

const LOCALHOST_SENDER = { origin: "http://localhost:3000", url: "http://localhost:3000/" };
const UNTRUSTED_SENDER = { origin: "https://evil.example", url: "https://evil.example/" };

/** 這組測試不會走到註冊或登入；被呼叫就代表 action 分派錯了。 */
const unusedAuthenticator: BridgeAuthenticator = {
  async makeCredential() {
    throw new Error("makeCredential must not be called");
  },
  async getAssertion() {
    throw new Error("getAssertion must not be called");
  }
};

/**
 * 產生一筆存在 chrome.storage 裡的憑證紀錄。
 *
 * @param seed 決定 credential ID 等欄位的固定種子，讓每次執行結果相同
 * @param rpId 憑證所屬的網站
 * @param userName 使用者名稱；userHandle 存的是 base64url(UTF-8(userName))，和 RP 的 user.id 轉換方式相同
 * @returns 一筆合法的 PersistedCredential
 */
function makeRecord(seed: string, rpId: string, userName: string): PersistedCredential {
  return {
    credentialId: deterministicBase64Url(`cred-${seed}`, 32),
    rpId,
    userHandle: Buffer.from(userName, "utf8").toString("base64url"),
    publicKey: deterministicBase64Url(`pub-${seed}`, 64),
    privateKey: deterministicBase64Url(`priv-${seed}`, 64),
    algorithm: -49,
    signCount: 0,
    createdAt: "2026-12-04T00:00:00.000Z"
  };
}

const CRED_A = makeRecord("A", "localhost", "alice");
const CRED_Y = makeRecord("Y", "demo.yubico.com", "yuki");

/**
 * 組出 content script 轉給 background 的請求。
 *
 * @param action "list" 或 "signalUnknown"
 * @param payload signalUnknown 時帶 rpId 與 credentialId；list 不需要
 * @returns BridgeRequestMessage
 */
function request(
  action: "list" | "signalUnknown",
  payload: Record<string, unknown> = {}
): BridgeRequestMessage {
  return { channel: "PQ_WEBAUTHN_BRIDGE", requestId: `t-${action}`, action, payload } as BridgeRequestMessage;
}

/** 目前 chrome.storage 裡所有憑證的 ID，用來確認刪了哪些。 */
async function storedIds(): Promise<string[]> {
  return (await listCredentials()).map((record) => record.credentialId).sort();
}

describe("Day 11 T7: list 只回傳呼叫者網站的憑證", () => {
  beforeEach(async () => {
    (globalThis as unknown as { chrome: unknown }).chrome = createChromeStorageMock();
    await upsertCredential(CRED_A);
    await upsertCredential(CRED_Y);
  });

  test("lists_only_credentials_whose_rp_id_is_the_sender_host", async () => {
    const response = await handleBridgeRequest(request("list"), LOCALHOST_SENDER, unusedAuthenticator, loadSettings);

    // 格式和 Python bridge 的 __pqListCredentials 相同，前端兩條路線用同一段程式顯示
    expect(response).toEqual({
      ok: true,
      result: {
        credentials: [
          {
            id: CRED_A.credentialId,
            rp_id: "localhost",
            user_handle: CRED_A.userHandle,
            decoded_user_handle: "alice",
            last_used: null
          }
        ]
      }
    });
  });
});

describe("Day 11 T8: signalUnknown 照 §5.1.10.2 檢查後刪除", () => {
  beforeEach(async () => {
    (globalThis as unknown as { chrome: unknown }).chrome = createChromeStorageMock();
    await upsertCredential(CRED_A);
    await upsertCredential(CRED_Y);
  });

  test("deletes_matching_credential", async () => {
    // 對應 Python T2：rpId 與 ID 都相符 → 刪除；成功時不回報是否刪到（§5.1.10）
    const response = await handleBridgeRequest(
      request("signalUnknown", { rpId: "localhost", credentialId: CRED_A.credentialId }),
      LOCALHOST_SENDER,
      unusedAuthenticator,
      loadSettings
    );

    expect(response).toEqual({ ok: true, result: null });
    expect(await storedIds()).toEqual([CRED_Y.credentialId]);
  });

  test("rejects_rp_id_not_matching_sender_origin", async () => {
    // 對應 Python T3：從 localhost 傳 rpId=demo.yubico.com → SecurityError，不刪（§5.1.10.1）
    const response = await handleBridgeRequest(
      request("signalUnknown", { rpId: "demo.yubico.com", credentialId: CRED_Y.credentialId }),
      LOCALHOST_SENDER,
      unusedAuthenticator,
      loadSettings
    );

    expect(response.ok).toBe(false);
    expect(response.ok === false && response.error.name).toBe("SecurityError");
    expect(await storedIds()).toEqual([CRED_A.credentialId, CRED_Y.credentialId].sort());
  });

  test("ignores_credential_that_belongs_to_another_rp", async () => {
    // 對應 Python T4：rpId 正確（localhost），但 ID 是 Yubico 的憑證 → 兩個條件沒有同時符合，不刪
    const response = await handleBridgeRequest(
      request("signalUnknown", { rpId: "localhost", credentialId: CRED_Y.credentialId }),
      LOCALHOST_SENDER,
      unusedAuthenticator,
      loadSettings
    );

    expect(response).toEqual({ ok: true, result: null });
    expect(await storedIds()).toEqual([CRED_A.credentialId, CRED_Y.credentialId].sort());
  });

  // 對應 Python T5："+"、"/" 不屬於 base64url 字母表（RFC 4648 §5）；長度除以 4 餘 1 無法解碼（RFC 4648 §4）
  for (const badId of ["ab+c", "ab/c", "abcde"]) {
    test(`rejects_invalid_base64url_${badId}`, async () => {
      const response = await handleBridgeRequest(
        request("signalUnknown", { rpId: "localhost", credentialId: badId }),
        LOCALHOST_SENDER,
        unusedAuthenticator,
        loadSettings
      );

      expect(response.ok === false && response.error.name).toBe("TypeError");
      expect(await storedIds()).toEqual([CRED_A.credentialId, CRED_Y.credentialId].sort());
    });
  }
});

describe("Day 11 T9: 不可信的 sender 不能列出或刪除", () => {
  beforeEach(async () => {
    (globalThis as unknown as { chrome: unknown }).chrome = createChromeStorageMock();
    await upsertCredential(CRED_A);
  });

  for (const action of ["list", "signalUnknown"] as const) {
    test(`rejects_untrusted_sender_for_${action}`, async () => {
      // payload 自稱 rpId 是 localhost 也沒用：sender 不在可信清單就直接拒絕（Day 8）
      const response = await handleBridgeRequest(
        request(action, { rpId: "localhost", credentialId: CRED_A.credentialId }),
        UNTRUSTED_SENDER,
        unusedAuthenticator,
        loadSettings
      );

      expect(response).toEqual({
        ok: false,
        error: { name: "SecurityError", message: "Sender origin is not allowed" }
      });
      expect(await storedIds()).toEqual([CRED_A.credentialId]);
    });
  }
});
