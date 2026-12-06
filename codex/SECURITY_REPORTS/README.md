# SECURITY REPORTS（Learning Track）

本目錄收錄本專案的安全審查議題，採「一議題一檔」方式，方便後續：

1. 逐項修補
2. PR 對照
3. 教學與知識傳承

## 目前報告清單（UV 暫緩）

1. `codex/SECURITY_REPORTS/001-PLAIN_PRIVATE_KEY_STORAGE.md`
2. `codex/SECURITY_REPORTS/002-UNTRUSTED_PAGE_TRIGGER_NO_USER_GESTURE.md`
3. `codex/SECURITY_REPORTS/003-MISSING_RUNTIME_SCHEMA_VALIDATION.md`
4. `codex/SECURITY_REPORTS/004-SIGNCOUNT_RACE_CONDITION.md`
5. `codex/SECURITY_REPORTS/005-LIBOQS_UNPINNED_SOURCE_SUPPLY_CHAIN.md`
6. `codex/SECURITY_REPORTS/006-PRODUCTION_SOURCEMAP_EXPOSURE.md`
7. `codex/SECURITY_REPORTS/007-CSP_AND_RESOURCE_SURFACE_MINIMIZATION.md`

## FN-DSA 整合階段新增（Day 12，2026-12-06 檢視，只記錄、未修補）

| 編號 | 議題 | 嚴重度 |
|---|---|---|
| 008 | `codex/SECURITY_REPORTS/008-CREDENTIAL_STATUS_UNAUTHENTICATED.md`：`/credentials/status` 沒有登入檢查 | Low |
| 009 | `codex/SECURITY_REPORTS/009-PYTHON_BRIDGE_LIST_NOT_SCOPED.md`：Python bridge 的清單沒有依網站過濾 | Low |
| 010 | `codex/SECURITY_REPORTS/010-SOFT_AUTO_REPORTS_UV.md`：`soft-auto` 模式回報 UV | Medium |
| 011 | `codex/SECURITY_REPORTS/011-RP_SIGNCOUNT_NOT_CHECKED.md`：RP 不檢查 signCount 遞增 | Medium |
| 012 | `codex/SECURITY_REPORTS/012-FALCON_FLOATING_POINT_SIDE_CHANNEL.md`：Falcon 浮點運算與常數時間 | Low |
| 013 | `codex/SECURITY_REPORTS/013-LOCAL_DEV_SURFACE.md`：localhost 信任與 Docker 連接埠 | Low |

既有報告的狀態更新：005（liboqs 來源未固定）已部分緩解：WASM 端固定 commit 33815beb（決策 D4），Python 端、Docker 與 CI 固定 tag 0.16.0；tag 理論上可被改動，尚未比對 commit hash。

## Deferred

1. `UV` 議題依決策暫緩，排到最後階段，不納入本輪獨立報告。
