import { describe, expect, test } from "bun:test";
import { PQAuthenticator } from "./authenticator";
import { handleBridgeRequest, type BridgeAuthenticator } from "./bridge-handler";
import type { GeneratedKeyPair, PQSigner } from "./pq-signer";
import { deterministicBase64Url } from "./test-utils";
import type {
  AuthenticationResponsePayload,
  BridgeRequestMessage,
  CreationRequestPayload,
  RegistrationResponsePayload,
  RequestRequestPayload,
  Settings,
  SupportedAlg
} from "@/types/messages";

// Day 8 T4：background 必須用 Chrome 給的 sender origin，覆蓋頁面在 payload 裡自稱的 origin。
// 依據：WebAuthn §5.8.1，clientDataJSON 的 origin 由瀏覽器依呼叫者真實來源填入，網頁無法指定；
// 和 Day 1 T10（Python bridge 改用 source["frame"].url）同一原則。

const SETTINGS: Settings = { enabled: true, defaultAlgorithm: -48, uvMode: "soft-auto" };
const loadSettings = async () => SETTINGS;

/** 攻擊情境的 sender：Chrome 填入的真實來源是本機 3000 埠的頁面。 */
const LOCALHOST_SENDER = { origin: "http://localhost:3000", url: "http://localhost:3000/" };

/** 頁面謊報的 origin 與 rpId：假裝自己是 Yubico，想拿使用者在 Yubico 的憑證簽章。 */
const SPOOFED_ORIGIN = "https://demo.yubico.com";
const SPOOFED_RP_ID = "demo.yubico.com";

/** 註冊請求：payload.origin 謊報為 Yubico，rp.id 也是 Yubico。 */
function spoofedCreate(): BridgeRequestMessage {
  return {
    channel: "PQ_WEBAUTHN_BRIDGE",
    requestId: "t4-create",
    action: "create",
    payload: {
      origin: SPOOFED_ORIGIN,
      publicKey: {
        rp: { id: SPOOFED_RP_ID, name: "Yubico" },
        user: { id: deterministicBase64Url("user", 16), name: "alice", displayName: "Alice" },
        challenge: deterministicBase64Url("challenge-create", 32),
        pubKeyCredParams: [{ type: "public-key", alg: -48 }]
      }
    }
  };
}

/** 登入請求：payload.origin 謊報為 Yubico，rpId 也是 Yubico。 */
function spoofedGet(): BridgeRequestMessage {
  return {
    channel: "PQ_WEBAUTHN_BRIDGE",
    requestId: "t4-get",
    action: "get",
    payload: {
      origin: SPOOFED_ORIGIN,
      publicKey: {
        rpId: SPOOFED_RP_ID,
        challenge: deterministicBase64Url("challenge-get", 32)
      }
    }
  };
}

/** 只記錄收到的 payload 的假 authenticator，用來確認 handleBridgeRequest 交出去的 origin。 */
class RecordingAuthenticator implements BridgeAuthenticator {
  readonly origins: string[] = [];

  async makeCredential(payload: CreationRequestPayload): Promise<RegistrationResponsePayload> {
    this.origins.push(payload.origin);
    return {} as RegistrationResponsePayload;
  }

  async getAssertion(payload: RequestRequestPayload): Promise<AuthenticationResponsePayload> {
    this.origins.push(payload.origin);
    return {} as AuthenticationResponsePayload;
  }
}

/** 任何密碼學呼叫都直接失敗的簽章器：T4 預期在 rpId 檢查就被擋下，根本不該走到產生金鑰或簽章。 */
class ForbiddenSigner implements PQSigner {
  async generateKeyPair(_algorithm: SupportedAlg): Promise<GeneratedKeyPair> {
    throw new Error("generateKeyPair must not be called");
  }

  async sign(_algorithm: SupportedAlg, _privateKey: Uint8Array, _message: Uint8Array): Promise<Uint8Array> {
    throw new Error("sign must not be called");
  }
}

describe("Day 8 T4: 用 sender 的 origin 覆蓋 payload 自稱的 origin", () => {
  test.each([
    ["create", spoofedCreate],
    ["get", spoofedGet]
  ])("passes_sender_origin_not_payload_origin_on_%s", async (_action, build) => {
    const authenticator = new RecordingAuthenticator();
    const response = await handleBridgeRequest(build(), LOCALHOST_SENDER, authenticator, loadSettings);

    expect(response.ok).toBe(true);
    expect(authenticator.origins).toEqual(["http://localhost:3000"]);
  });

  // 接上真的 PQAuthenticator：origin 變成 localhost 後，rpId demo.yubico.com 和網域 localhost 不符，必須回 SecurityError。
  test.each([
    ["create", spoofedCreate],
    ["get", spoofedGet]
  ])("rejects_spoofed_yubico_request_from_localhost_on_%s", async (_action, build) => {
    const response = await handleBridgeRequest(
      build(),
      LOCALHOST_SENDER,
      new PQAuthenticator(new ForbiddenSigner()),
      loadSettings
    );

    expect(response).toEqual({
      ok: false,
      error: { name: "SecurityError", message: "rpId mismatch: demo.yubico.com vs localhost" }
    });
  });

  // 不受信任的 sender 連 authenticator 都不能碰到。
  test("rejects_untrusted_sender_before_calling_authenticator", async () => {
    const authenticator = new RecordingAuthenticator();
    const response = await handleBridgeRequest(
      spoofedCreate(),
      { origin: "https://evil.example", url: "https://evil.example/" },
      authenticator,
      loadSettings
    );

    expect(response).toEqual({
      ok: false,
      error: { name: "SecurityError", message: "Sender origin is not allowed" }
    });
    expect(authenticator.origins).toEqual([]);
  });
});
