# 009 - Python bridge 的憑證清單沒有依網站過濾

## Severity

`Low`（本機 demo）

## Summary

Python Authenticator 的 `__pqListCredentials` 把所有 rpId 的憑證交給呼叫它的頁面，只靠前端自己過濾。Extension 路線已限制為呼叫者網域（Day 11 T7）。

## Affected Code

1. `authenticator/bridge.py:290`（註冊 `__pqListCredentials`）與 `_handle_list_credentials`

## Why It Matters

1. 任何在 Playwright 視窗中開啟的頁面都能列出其他網站的憑證（使用者名稱、rpId、credential ID），洩漏使用者在哪些網站有帳號。

## Attack / Failure Scenario

1. 使用者在 Python 路線的 Chromium 視窗中開啟惡意頁面。
2. 頁面呼叫 `window.__pqListCredentials()`，取得所有網站的憑證清單。

## Recommended Fix

1. 和 Extension 相同：用 Playwright 提供的呼叫者 frame 網址算出 origin 與 rpId（Day 1 的 origin 修正已有這段邏輯），只回傳 rpId 相符的憑證。

## Verification Checklist

1. 以兩個 rpId 各存一張憑證，從其中一個網站呼叫，只拿到該網站的那一張。

## Learning Note

兩條路線要有相同的安全邊界；只修一邊時，另一邊要記錄下來。
