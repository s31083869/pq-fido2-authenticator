# 010 - Extension `soft-auto` 模式回報已做使用者驗證

## Severity

`Medium`（若用於真實 RP）

## Summary

Extension 產生 assertion 時，authenticatorData 的 flags 固定為 `0x05`（UP + UV）。`soft-auto` 模式並沒有做使用者驗證，卻回報 UV = 1。

## Affected Code

1. `extension/src/background/authenticator.ts:346`（`createAuthData(rpHash, 0x05, nextSignCount)`）

## Why It Matters

1. UV 旗標告訴 RP「使用者已用生物辨識或 PIN 驗證」。RP 若要求 `userVerification: "required"`，會誤以為驗證過。
2. 本專案的 RP 用 `preferred`，所以不會擋下，demo 不受影響。

## Attack / Failure Scenario

1. 使用者把 UV mode 留在預設的 `soft-auto`。
2. 能操作瀏覽器的人不需通過 Windows Hello，就能產生 UV = 1 的 assertion。

## Recommended Fix

1. `soft-auto` 時 flags 改為 `0x01`（只有 UP）；只有 native UV 成功時才設 UV。
2. 註冊的 flags 同樣處理。

## Verification Checklist

1. `soft-auto` 產生的 authenticatorData 第 32 byte（flags）UV 位元（0x04）為 0。
2. `native-windows-hello` 驗證成功時 UV 位元為 1。

## Learning Note

旗標是 Authenticator 對 RP 的「聲明」，聲明的內容必須和實際做的事一致。（`day-11.md` 待辦 1）
