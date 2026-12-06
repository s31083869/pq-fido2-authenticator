# 011 - RP 不檢查 signCount 是否遞增

## Severity

`Medium`（若用於真實 RP）

## Summary

RP 登入驗章成功後，直接把 authenticatorData 裡的 signCount 寫回 DB，沒有檢查它是否大於上次保存的值。

## Affected Code

1. `rp_server/services.py:266`（`credential.sign_count = parsed.get("sign_count", ...)`）

## Why It Matters

1. WebAuthn §6.1.1、§7.2 第 21 步：signCount 用來偵測被複製的 Authenticator。新值不大於舊值時，RP 應視為可能被複製。
2. 004 號報告處理的是 Authenticator 端的並發問題；本報告是 RP 端完全沒有檢查。

## Attack / Failure Scenario

1. 攻擊者複製了使用者的私鑰（例如 001 號報告的明文私鑰）。
2. 用複製的私鑰登入時 signCount 不會和原本的 Authenticator 衝突被發現。

## Recommended Fix

1. 新值與舊值不都是 0、且新值不大於舊值時，拒絕登入（或標記風險），依 WebAuthn §7.2 第 21 步。

## Verification Checklist

1. 送出 signCount 小於或等於 DB 值的合法簽章，RP 拒絕。
2. Day 10 T5 (b) 的設計已避開這點（2 > 0），補上檢查後仍應通過。

## Learning Note

`day-10.md` 待辦 2 首先記錄了這一點。
