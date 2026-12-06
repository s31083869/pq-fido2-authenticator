# 013 - 本機開發用的開放範圍：localhost 信任與 Docker 連接埠

## Severity

`Low`（本機 demo）

## Summary

為了用本機 RP 展示 FN-DSA，Extension 信任 `http://localhost:3000`（決策 D5、Day 8）；Day 12 起 RP 與前端跑在 Docker 容器，連接埠對應到主機。

## Affected Code

1. `extension/public/manifest.json:7、17、25`、`extension/src/background/trusted-origins.ts:11`
2. `docker-compose.yml` 的 `ports`（只綁 `127.0.0.1`）

## Why It Matters

1. 任何在本機 3000 埠執行的程式，都能叫 Extension 簽章（以 localhost 的 rpId；無法取得 demo.yubico.com 的簽章，Day 8 已改用 sender origin）。
2. 若連接埠綁在 `0.0.0.0`，同網段的其他電腦也能連到 RP 與前端。

## Attack / Failure Scenario

1. 本機其他程式佔用 3000 埠並冒充前端，讓使用者對它註冊 localhost 憑證。

## Recommended Fix

1. 發佈 Extension 前，從 manifest 與 `TRUSTED_ORIGINS` 拿掉 `http://localhost:3000`。
2. Docker 連接埠維持只綁 `127.0.0.1`（Day 12 已採用）。

## Verification Checklist

1. 發佈版的 manifest 不含 localhost。
2. 從其他電腦連 `<主機 IP>:3000`、`:5005` 連不上。

## Learning Note

開發方便與安全邊界之間的取捨，要寫下來並在發佈前收回。
