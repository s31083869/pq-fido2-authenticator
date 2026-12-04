import { describe, expect, test } from "bun:test";

import {
  fetchUnknownCredentialIds,
  syncCredentials,
  type BridgeCredential,
  type SyncDeps,
} from "./credential-sync";

// Day 11 T10–T11：按 Refresh 時的同步流程（day-11.md 架構背景第 3 點）：
//   ① 讀 Authenticator 清單 → ② 問 RP 哪些 ID 不認得 → ③ 對不認得的發 signalUnknownCredential
//   → ④ 重讀清單並顯示。
// 這裡用假的 deps 取代 Authenticator 與 RP，只測流程本身；真的 Authenticator／RP 由 T1–T9、T12 測。

const RP_ID = "localhost";

/**
 * 產生一筆清單資料（格式同 Python bridge 與 Extension 的 __pqListCredentials）。
 *
 * @param id credential ID
 * @param rpId 憑證所屬網站
 * @returns BridgeCredential
 */
function credential(id: string, rpId = RP_ID): BridgeCredential {
  return { id, rp_id: rpId, user_handle: `handle-${id}`, decoded_user_handle: id, last_used: null };
}

/**
 * 建立會記錄呼叫內容的假 deps。
 *
 * @param lists listCredentials 依序回傳的清單（第 1 次、第 2 次…）
 * @param fetchUnknownIds 扮演 RP 的 /credentials/status
 * @returns deps 本身，以及記錄 signal 與送給 RP 的 ID、清單讀取次數的陣列
 */
function makeDeps(lists: BridgeCredential[][], fetchUnknownIds: SyncDeps["fetchUnknownIds"]) {
  const signals: { rpId: string; credentialId: string }[] = [];
  const askedIds: string[][] = [];
  let listCalls = 0;
  const deps: SyncDeps = {
    listCredentials: async () => {
      const result = lists[Math.min(listCalls, lists.length - 1)];
      listCalls += 1;
      return { credentials: result };
    },
    fetchUnknownIds: async (ids) => {
      askedIds.push(ids);
      return fetchUnknownIds(ids);
    },
    signalUnknown: async (options) => {
      signals.push(options);
    },
  };
  return { deps, signals, askedIds, listCalls: () => listCalls };
}

describe("Day 11 credential sync", () => {
  test("signals_only_ids_the_rp_does_not_know_and_shows_the_relisted_state", async () => {
    // T10：Authenticator 有 A、B、C（另有一張 Yubico 的 Y 不屬於本站），RP 回答 B 不認得
    const { deps, signals, askedIds, listCalls } = makeDeps(
      [
        [credential("A"), credential("B"), credential("C"), credential("Y", "demo.yubico.com")],
        [credential("A"), credential("C"), credential("Y", "demo.yubico.com")],
      ],
      async () => ["B"],
    );

    const result = await syncCredentials(RP_ID, deps);

    // 只問 RP 本站的 ID，不把其他網站的憑證 ID 送出去
    expect(askedIds).toEqual([["A", "B", "C"]]);
    // 只對 B 發 signal，rpId 是目前網域
    expect(signals).toEqual([{ rpId: RP_ID, credentialId: "B" }]);
    // 顯示的是 signal 之後重新讀到的清單（只取本站）
    expect(listCalls()).toBe(2);
    expect(result.credentials.map((item) => item.id)).toEqual(["A", "C"]);
    expect(result.syncError).toBeNull();
  });

  test("deletes_nothing_when_the_rp_cannot_be_reached", async () => {
    // T11：RP 沒開（fetch 失敗）→ 沒有答案不等於「不認得」，不能發任何 signal
    const { deps, signals, listCalls } = makeDeps(
      [[credential("A"), credential("B")]],
      async () => {
        throw new Error("Failed to fetch");
      },
    );

    const result = await syncCredentials(RP_ID, deps);

    expect(signals).toEqual([]);
    expect(listCalls()).toBe(1);
    // 清單照常顯示，並附上錯誤訊息讓使用者知道沒有同步
    expect(result.credentials.map((item) => item.id)).toEqual(["A", "B"]);
    expect(result.syncError).toContain("Failed to fetch");
  });
});

describe("Day 11 審查補強：RP 回傳格式錯誤", () => {
  // 獨立審查第 2 點：RP 回 200 但 unknownCredentialIds 缺少或不是字串陣列時，
  // fetchUnknownCredentialIds 必須丟錯，讓 syncCredentials 走「RP 沒有給出答案」的分支（同 T11：不刪、清單照常顯示）。
  const malformedPayloads: Array<[string, unknown]> = [
    ["missing", {}],
    ["not-array", { unknownCredentialIds: "B" }],
    ["non-string-item", { unknownCredentialIds: ["B", 1] }],
  ];

  for (const [name, data] of malformedPayloads) {
    test(`rejects_malformed_rp_response_${name}`, async () => {
      const originalFetch = globalThis.fetch;
      // 扮演 RP：HTTP 200、success: true，但 data 格式不對
      globalThis.fetch = (async () =>
        new Response(JSON.stringify({ success: true, data }), { status: 200 })) as unknown as typeof fetch;
      try {
        await expect(fetchUnknownCredentialIds(["A", "B"])).rejects.toThrow();
      } finally {
        globalThis.fetch = originalFetch;
      }
    });
  }
});
