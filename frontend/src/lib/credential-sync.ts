import { rpFetch } from "./api";

/**
 * Authenticator 清單的一筆資料。Python bridge 與 Extension 的 `window.__pqListCredentials()`
 * 回傳相同格式（Day 11），所以前端用同一段程式顯示兩條路線的清單。
 */
export type BridgeCredential = {
  id: string;
  rp_id: string;
  user_handle: string;
  decoded_user_handle?: string | null;
  last_used?: number | null;
};

export type BridgeListResponse = {
  credentials: BridgeCredential[];
};

/** Extension 的 injected.js 掛好 `__pqListCredentials` 後發出的事件（extension/src/injected/index.ts）。 */
export const AUTHENTICATOR_READY_EVENT = "pq-authenticator-ready";

/**
 * syncCredentials 需要的三個外部動作。抽成參數，讓測試可以換成假的 Authenticator 與 RP。
 */
export type SyncDeps = {
  /** 讀 Authenticator 的憑證清單（window.__pqListCredentials）。 */
  listCredentials: () => Promise<BridgeListResponse>;
  /** 問 RP 哪些 ID 已經不認得（POST /credentials/status）。 */
  fetchUnknownIds: (credentialIds: string[]) => Promise<string[]>;
  /** 通知 Authenticator 刪除（PublicKeyCredential.signalUnknownCredential，WebAuthn L3 §5.1.10.2）。 */
  signalUnknown: (options: { rpId: string; credentialId: string }) => Promise<void>;
};

export type SyncResult = {
  /** 要顯示的清單：只含本站（rp_id 等於 rpId）的憑證，同步成功時是刪除後重新讀到的狀態。 */
  credentials: BridgeCredential[];
  /** 同步沒有完成時的原因（例如 RP 沒開）；完成時為 null。 */
  syncError: string | null;
};

/**
 * 讓前端清單與 RP 一致：刪掉 Authenticator 裡 RP 已經不認得的憑證，再回傳最新清單（Day 11）。
 *
 * 流程（day-11.md 架構背景第 3 點）：
 * 1. 讀 Authenticator 清單，只取 rp_id 等於本站的憑證，不把其他網站的 ID 送給 RP；
 * 2. 問 RP 哪些 ID 不認得；
 * 3. 對每個不認得的 ID 呼叫 signalUnknownCredential，由 Authenticator 自己檢查 rpId 後刪除；
 * 4. 重讀清單並回傳。
 *
 * RP 連不上時**不刪任何東西**：連線失敗是「沒有答案」，不是「不認得」；刪除私鑰無法復原，
 * 若把失敗當成不認得，RP 剛好沒開時按一次 Refresh 就會把所有私鑰刪光（T11）。
 *
 * @param rpId 本站的 RP ID，也就是 window.location.hostname（例如 "localhost"）
 * @param deps 讀清單、問 RP、發 signal 三個動作
 * @returns 要顯示的清單與同步錯誤
 */
export async function syncCredentials(rpId: string, deps: SyncDeps): Promise<SyncResult> {
  const onlyThisSite = (response: BridgeListResponse) =>
    response.credentials.filter((credential) => credential.rp_id === rpId);

  const before = onlyThisSite(await deps.listCredentials());
  if (before.length === 0) {
    return { credentials: before, syncError: null };
  }

  let unknownIds: string[];
  try {
    unknownIds = await deps.fetchUnknownIds(before.map((credential) => credential.id));
  } catch (error) {
    return { credentials: before, syncError: `RP 無法連線，未同步：${(error as Error).message}` };
  }
  if (unknownIds.length === 0) {
    return { credentials: before, syncError: null };
  }

  // 只對本站清單中、RP 回答不認得的 ID 發 signal（RP 的回答不會讓我們刪別的 ID）
  const beforeIds = new Set(before.map((credential) => credential.id));
  const failures: string[] = [];
  for (const credentialId of unknownIds.filter((id) => beforeIds.has(id))) {
    try {
      await deps.signalUnknown({ rpId, credentialId });
    } catch (error) {
      failures.push((error as Error).message);
    }
  }

  return {
    credentials: onlyThisSite(await deps.listCredentials()),
    syncError: failures.length > 0 ? `部分憑證未刪除：${failures.join("; ")}` : null,
  };
}

/**
 * 呼叫 RP 的 POST /credentials/status，回傳不認得的 ID（rp_server/app.py）。
 *
 * 回應格式不對（缺少 unknownCredentialIds、不是陣列、含非字串）時丟錯：在 syncCredentials 裡會
 * 走「RP 沒有給出答案」的分支，不刪任何東西、清單照常顯示（Day 11 獨立審查第 2 點）。
 *
 * @param credentialIds Authenticator 清單中本站憑證的 ID
 * @returns RP 回答不認得的 ID
 * @throws Error RP 連不上、回報失敗，或回應格式不對
 */
export async function fetchUnknownCredentialIds(credentialIds: string[]): Promise<string[]> {
  const data = await rpFetch<{ unknownCredentialIds?: unknown }>("/credentials/status", {
    credentialIds,
  });
  const unknownIds = data?.unknownCredentialIds;
  if (!Array.isArray(unknownIds) || !unknownIds.every((id) => typeof id === "string")) {
    throw new Error("RP returned a malformed /credentials/status response");
  }
  return unknownIds;
}
