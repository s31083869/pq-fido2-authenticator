# PQ WebAuthn Extension (WASM-only)

This package implements a Chrome MV3 WebAuthn hook that intercepts:

1. `navigator.credentials.create`
2. `navigator.credentials.get`

and routes both flows to a software authenticator backed by `liboqs` wasm.

## Scope

1. Target RP: `https://demo.yubico.com/*`, plus the local RP `http://localhost:3000/*` (development and demo only, Day 8 / D5; remove it from `public/manifest.json` and `src/background/trusted-origins.ts` before any release)
2. Algorithms: `ML-DSA-44/65/87` (`COSE -48/-49/-50`) and `FN-DSA-512/1024` (`COSE -54/-55`, provisional IDs; Falcon Round 3 spec v1.2 via liboqs `Falcon-512/1024`, not FIPS 206). The list comes from the shared registry `../shared/pq-algorithms.json` (`src/lib/algorithms.ts` imports it), so **building the extension needs the whole repository**, not just this folder.
3. Attestation format: `none`
4. Runtime mode: wasm-only (no mock signer path)

## Prerequisites

> 中文：只想建置與載入 Extension 的話，用專案根目錄的 `docker compose run --rm extension-build` 即可（見根目錄 README），不需要下面的工具。`public/wasm/pq_bridge.wasm` 已經編好放在 git 裡。

1. Bun `>= 1.2`
2. Only to rebuild the wasm: Emscripten toolchain (`emcc`, `emcmake`; 5.0.7 reproduces the committed `pq_bridge.wasm` byte for byte), CMake, Git, and `mingw32-make` on Windows (run the scripts in Git Bash)
3. Only to rebuild the wasm: liboqs is pinned to commit `33815beb` (decision D4, `scripts/setup-liboqs-emscripten.sh`)
4. (Optional for Touch ID UV) macOS + Xcode Command Line Tools
5. (Optional for Windows Hello UV) Windows Hello configured on Windows

## Install

```bash
cd extension
bun install
```

## Setup and Build

The committed `public/wasm/pq_bridge.wasm` is enough for normal use; skip to "Build extension bundle". Only when you change `wasm/pq_bridge.c` or the liboqs version, rebuild the wasm:

```bash
bun run setup
```

`setup` does:

1. clone/update local `liboqs` source into `.deps/`
2. compile minimal `liboqs.a` with Emscripten (ML-DSA-44/65/87 and Falcon-512/1024 only)
3. build `public/wasm/pq_bridge.wasm`

Build extension bundle:

```bash
bun run build
```

Or run wasm + extension build together:

```bash
bun run build:all
```

## Touch ID UV Setup (optional)

Only required when settings `uvMode` is `native-touch-id`.

1. Build native host:

```bash
bun run build:native-host:macos
```

2. Find extension id from `chrome://extensions` (after loading unpacked `dist/`).
3. Install native host manifest:

```bash
bun run install:native-host:macos -- <CHROME_EXTENSION_ID>
```

Or one-shot:

```bash
bun run setup:touch-id:macos -- <CHROME_EXTENSION_ID>
```

4. Open extension options page and switch `UV mode` to `native-touch-id`.

## Windows Hello UV Setup (optional)

Only required on Windows when settings `uvMode` is `native-windows-hello`.

1. Build the extension and load `dist/` once from `chrome://extensions`.
2. Copy the extension id from `chrome://extensions`.
3. Build and install the Windows native host:

```powershell
bun run setup:windows-hello -- <CHROME_EXTENSION_ID>
```

4. Reload the extension from `chrome://extensions`.
5. Open the extension options page and switch `UV mode` to `native-windows-hello`.

## Test

```bash
bun run typecheck
bun run test
```

Tests use deterministic fake fixtures (seeded values) to reduce flaky behavior.

## Runtime Architecture

Flow summary:

1. `src/injected/` patches WebAuthn APIs in page main-world.
2. `src/content/` relays requests/responses across isolated world boundary.
3. `src/background/` validates request shape/origin and runs authenticator logic.
4. `src/background/liboqs-wasm-bridge.ts` loads `wasm/pq_bridge.wasm` and calls C exports.
5. credential/settings state is persisted in `chrome.storage.local`.

## Key Artifacts

1. `public/manifest.json`: MV3 manifest template
2. `wasm/pq_bridge.c`: C bridge layer for liboqs
3. `public/wasm/pq_bridge.wasm`: generated wasm runtime artifact
4. `dist/`: load-unpacked target directory

## Load in Chrome

1. Open `chrome://extensions`
2. Enable `Developer mode`
3. Click `Load unpacked`
4. Select `extension/dist`

## Security Notes (current milestone)

1. Hook is allowlisted to `https://demo.yubico.com` and `http://localhost:3000` (exact origins, `TRUSTED_ORIGINS`). The background uses the origin Chrome reports for the sender, never the origin the page puts in the payload (WebAuthn §5.8.1).
2. CSP includes `'wasm-unsafe-eval'` for wasm instantiation in extension pages.
3. UV supports:
   1. `soft-auto` (no-op trial gate)
   2. `native-touch-id` (macOS Native Messaging + Touch ID prompt)
   3. `native-windows-hello` (Windows Native Messaging + Windows Hello prompt)
4. Private keys are persisted in extension local storage and are not yet wrapped/encrypted.

## Distribution Note (Native Host)

1. Chrome extension alone cannot silently install Native Messaging host.
2. End users still need a host installer step (or your packaged app installer) to place:
   1. native host binary
   2. native host manifest under Chrome's NativeMessagingHosts directory
3. For production UX, ship both:
   1. extension package
   2. macOS installer (`.pkg`/signed app) that installs and registers native host
