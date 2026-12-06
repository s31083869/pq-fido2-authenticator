# 012 - Falcon 簽章使用浮點運算，常數時間沒有保證

## Severity

`Low`（PoC）／ 正式使用前必須重新評估

## Summary

Falcon 第三輪規格的簽章（快速傅立葉取樣）使用浮點運算。liboqs 的 Falcon AVX2 實作沒有宣稱「不依秘密值分支」，執行時間可能和私鑰相關。WASM 版在瀏覽器中執行，常數時間更難保證。

## Affected Code

1. 原生：liboqs `src/sig/falcon`（Python 端，0.16.0）
2. WASM：`extension/public/wasm/pq_bridge.wasm`（liboqs 33815beb 的 Falcon 參考實作）

## Why It Matters

1. 時間或功耗側通道可能洩漏私鑰資訊。
2. NIST 已公告 FIPS 206 會改成只准定點數運算，部分原因就是浮點實作難以做到常數時間。

## Attack / Failure Scenario

1. 能精確量測簽章時間的攻擊者，大量收集簽章與時間，推測私鑰。在本專案（本機 demo）中實際可行性很低。

## Recommended Fix

1. 遷移到 FIPS 206 版本（見交接文件第 7 節）。
2. 在那之前，不把 FN-DSA 用於真實帳號。

## Verification Checklist

1. FIPS 206 遷移完成後，確認 liboqs 使用的是定點數實作。

## Learning Note

演算法正確（KAT 一致）不代表實作安全；側通道是實作層面的問題。（`day-02.md` 獨立審查提醒）
