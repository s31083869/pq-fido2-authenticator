// Extension 支援的 COSE 演算法編號（ML-DSA -48/-49/-50、FN-DSA -54/-55）。
// 定義在 @/lib/algorithms，由支援清單推出，並由測試比對共用演算法表（決策 D3）；這裡轉出，讓既有的 import 不用改。
import type { SupportedAlg } from "@/lib/algorithms";

export type { SupportedAlg };

export type BinaryLikeString = string;

export interface CredentialDescriptorPayload {
  type: "public-key";
  id: BinaryLikeString;
  transports?: AuthenticatorTransport[];
}

export interface CreationRequestPayload {
  origin: string;
  publicKey: {
    rp: {
      id: string;
      name?: string;
    };
    user: {
      id: BinaryLikeString;
      name: string;
      displayName: string;
    };
    challenge: BinaryLikeString;
    pubKeyCredParams: Array<{ type: "public-key"; alg: number }>;
    timeout?: number;
    excludeCredentials?: CredentialDescriptorPayload[];
    authenticatorSelection?: Record<string, unknown>;
    attestation?: string;
    extensions?: Record<string, unknown>;
  };
}

export interface RequestRequestPayload {
  origin: string;
  publicKey: {
    challenge: BinaryLikeString;
    timeout?: number;
    rpId?: string;
    allowCredentials?: CredentialDescriptorPayload[];
    userVerification?: string;
    extensions?: Record<string, unknown>;
  };
}

export interface RegistrationResponsePayload {
  id: string;
  rawId: string;
  type: "public-key";
  authenticatorAttachment: "platform";
  clientExtensionResults: Record<string, unknown>;
  response: {
    clientDataJSON: string;
    attestationObject: string;
    authenticatorData: string;
    publicKeyAlgorithm: SupportedAlg;
    publicKey: string;
    transports: string[];
  };
}

export interface AuthenticationResponsePayload {
  id: string;
  rawId: string;
  type: "public-key";
  authenticatorAttachment: "platform";
  clientExtensionResults: Record<string, unknown>;
  response: {
    clientDataJSON: string;
    authenticatorData: string;
    signature: string;
    userHandle: string | null;
  };
}

interface BridgeRequestBase {
  channel: "PQ_WEBAUTHN_BRIDGE";
  requestId: string;
}

export interface BridgeCreateRequestMessage extends BridgeRequestBase {
  action: "create";
  payload: CreationRequestPayload;
}

export interface BridgeGetRequestMessage extends BridgeRequestBase {
  action: "get";
  payload: RequestRequestPayload;
}

/** Day 11：列出呼叫者網站的憑證，供前端的憑證清單顯示（demo 用，真的瀏覽器沒有這個功能）。 */
export interface BridgeListRequestMessage extends BridgeRequestBase {
  action: "list";
  payload?: Record<string, never>;
}

/**
 * Day 11：PublicKeyCredential.signalUnknownCredential() 的參數（WebAuthn L3 §5.1.10 UnknownCredentialOptions）。
 * 欄位來自頁面，型別未經檢查，所以宣告成 unknown，由 bridge-handler 驗證。
 */
export interface SignalUnknownRequestPayload {
  rpId?: unknown;
  credentialId?: unknown;
}

/** Day 11：RP 已不認得某張憑證，請 Authenticator 刪除（§5.1.10.2）。 */
export interface BridgeSignalUnknownRequestMessage extends BridgeRequestBase {
  action: "signalUnknown";
  payload: SignalUnknownRequestPayload;
}

export type BridgeRequestMessage =
  | BridgeCreateRequestMessage
  | BridgeGetRequestMessage
  | BridgeListRequestMessage
  | BridgeSignalUnknownRequestMessage;

/**
 * Day 11：前端憑證清單的一筆資料。欄位名稱與 Python bridge 的 `__pqListCredentials` 相同（snake_case），
 * 讓前端用同一段程式顯示兩條路線的清單。
 */
export interface ListedCredential {
  id: string;
  rp_id: string;
  user_handle: string;
  decoded_user_handle: string | null;
  last_used: number | null;
}

export interface ListCredentialsResult {
  credentials: ListedCredential[];
}

export interface BridgeSuccessMessage {
  ok: true;
  // list 回傳 ListCredentialsResult；signalUnknown 依 §5.1.10 不回報是否刪除，回傳 null
  result: RegistrationResponsePayload | AuthenticationResponsePayload | ListCredentialsResult | null;
}

export interface BridgeErrorMessage {
  ok: false;
  error: {
    name: string;
    message: string;
  };
}

export type BridgeResponseMessage = BridgeSuccessMessage | BridgeErrorMessage;

export interface PersistedCredential {
  credentialId: string;
  rpId: string;
  userHandle: string;
  publicKey: string;
  privateKey: string;
  algorithm: SupportedAlg;
  signCount: number;
  createdAt: string;
}

export interface Settings {
  enabled: boolean;
  defaultAlgorithm: SupportedAlg;
  uvMode: "soft-auto" | "native-touch-id" | "native-windows-hello";
}
