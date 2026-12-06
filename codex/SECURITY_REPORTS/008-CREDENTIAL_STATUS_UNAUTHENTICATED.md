# 008 - `/credentials/status` 沒有登入檢查

## Severity

`Low`（本機 demo）

## Summary

Day 11 新增的 `POST /credentials/status` 讓任何網頁送一串 credential ID，RP 回答其中哪些已經不存在。端點沒有登入檢查，也接受任何來源的請求（`CORS(app)` 允許所有 origin）。

## Affected Code

1. `rp_server/app.py:330`（`/credentials/status`）
2. `rp_server/app.py:98`（`CORS(app)`，允許所有來源）
3. `rp_server/schemas.py:36`（只限制最多 100 個 ID，不限制每個 ID 的長度）

## Why It Matters

1. 知道某個 credential ID 的人可以確認它是否仍在 RP 註冊。
2. credential ID 是 32 bytes 亂數，靠猜測取得的機率可以忽略，實際風險很低；但真實 RP 不應提供未經驗證的查詢。

## Attack / Failure Scenario

1. 攻擊者從其他管道取得某使用者的 credential ID。
2. 從任何網頁呼叫 `/credentials/status`，得知該憑證是否還有效。

## Recommended Fix

1. 只回答「已登入使用者自己的」憑證，或改成 RP 在登入成功後主動告訴前端（WebAuthn Signal API 的 `signalAllAcceptedCredentials`）。
2. CORS 只允許本站 origin。
3. 限制每個 ID 的長度（`day-11.md` 待辦 5）。

## Verification Checklist

1. 未登入時呼叫端點，回 401。
2. 其他 origin 的請求被 CORS 拒絕。

## Learning Note

「只用於 demo」的端點也要記錄它暴露了什麼；Day 11 的工作紀錄當時就把這點列為已知風險。
