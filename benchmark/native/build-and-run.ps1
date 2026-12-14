<#
.SYNOPSIS
  平台 ③：編譯 liboqs 0.16.0 官方量測工具 speed_sig／speed_kem，執行後產生 benchmark/results/native.json（Day 14）。

.DESCRIPTION
  為什麼另外編譯：專案的原生 liboqs（~/_oqs）以 OQS_BUILD_ONLY_LIB=ON 編譯，沒有量測工具。
  這裡下載同一版本（0.16.0，tag commit 5a1a854b）的原始碼到 benchmark/.build/（不進 git），
  編譯參數與 scripts/setup-windows.ps1 相同（MinGW gcc、共享函式庫、Release、預設 OQS_DIST_BUILD），
  只拿掉 OQS_BUILD_ONLY_LIB，並且只編 speed_sig 與 speed_kem 兩個目標。不會安裝到 ~/_oqs。

  量測前請：接上電源、Windows 電源模式設為「最佳效能」、關閉其他程式（day-14.md 架構背景 5）。

  需要：Git、CMake、MinGW（gcc、mingw32-make）、uv。

.PARAMETER Duration
  每項操作量測的秒數，預設 3（官方工具的預設值）。
#>
param(
    [int]$Duration = 3
)

$ErrorActionPreference = "Stop"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$BuildRoot = Join-Path $Root "benchmark\.build"
$Src = Join-Path $BuildRoot "liboqs-src"
$Build = Join-Path $BuildRoot "native-build"
$RawDir = Join-Path $Root "benchmark\results\native-raw"
# liboqs 0.16.0 的 tag 所指的 commit（Day 12 已查證）
$ExpectedCommit = "5a1a854b0dc9f2141bdc771c555ee60c37950183"

# 執行外部程式並在失敗時停止（PowerShell 5.1 不會因原生程式結束碼不為 0 而自動停止）
function Invoke-Checked([string]$Description, [scriptblock]$Command) {
    Write-Host "== $Description"
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$Description 失敗（結束碼 $LASTEXITCODE）" }
}

# 1. 取得原始碼，並確認是 0.16.0 的 tag commit
if (-not (Test-Path $Src)) {
    Invoke-Checked "下載 liboqs 0.16.0 原始碼" { git clone --depth 1 --branch 0.16.0 https://github.com/open-quantum-safe/liboqs.git $Src }
}
$Commit = (git -C $Src rev-parse HEAD).Trim()
if ($Commit -ne $ExpectedCommit) { throw "liboqs 原始碼的 commit 是 $Commit，不是 0.16.0（$ExpectedCommit）" }

# 2. 編譯（參數同 scripts/setup-windows.ps1，只少了 OQS_BUILD_ONLY_LIB）
Invoke-Checked "設定 CMake" {
    cmake -S $Src -B $Build -G "MinGW Makefiles" `
        -DCMAKE_C_COMPILER=gcc `
        -DCMAKE_BUILD_TYPE=Release `
        -DBUILD_SHARED_LIBS=ON `
        -DOQS_ENABLE_SIG_STFL_LMS=ON `
        -DOQS_ENABLE_SIG_STFL_XMSS=ON `
        -DOQS_HAZARDOUS_EXPERIMENTAL_ENABLE_SIG_STFL_KEY_SIG_GEN=ON `
        -DCMAKE_WINDOWS_EXPORT_ALL_SYMBOLS=TRUE
}
Invoke-Checked "編譯 speed_sig、speed_kem" { cmake --build $Build --target speed_sig speed_kem --parallel 8 }

# 3. 執行。共享函式庫 liboqs.dll 在 build\bin，要放進 PATH 才找得到
$env:PATH = "$(Join-Path $Build 'bin');$env:PATH"
New-Item -ItemType Directory -Force $RawDir | Out-Null
$SigOut = Join-Path $RawDir "speed_sig.txt"
$KemOut = Join-Path $RawDir "speed_kem.txt"
$SpeedSig = Join-Path $Build "tests\speed_sig.exe"
$SpeedKem = Join-Path $Build "tests\speed_kem.exe"
# 官方工具一次只接受一個演算法名稱，所以逐一執行再接起來
$SigAlgs = @("ML-DSA-44", "ML-DSA-65", "ML-DSA-87", "Falcon-512", "Falcon-1024")
$KemAlgs = @("ML-KEM-512", "ML-KEM-768", "ML-KEM-1024")
Remove-Item $SigOut, $KemOut -ErrorAction SilentlyContinue
foreach ($Alg in $SigAlgs) {
    Invoke-Checked "speed_sig $Alg" { & $SpeedSig --duration $Duration $Alg | Out-File -Append -Encoding utf8 $SigOut }
}
foreach ($Alg in $KemAlgs) {
    Invoke-Checked "speed_kem $Alg" { & $SpeedKem --duration $Duration $Alg | Out-File -Append -Encoding utf8 $KemOut }
}

# 4. 轉成 JSON（CPU 與作業系統資訊由 Windows 提供，與 Python 平台的紀錄方式一致）
$Cpu = (Get-CimInstance Win32_Processor).Name.Trim()
$OsInfo = Get-CimInstance Win32_OperatingSystem
# 與 Python、WASM 平台相同的寫法，例如「Windows 11 Home（10.0.26300）」（去掉 Caption 開頭的 Microsoft）
$OsName = "$($OsInfo.Caption -replace '^Microsoft ', '')（$($OsInfo.Version)）"
# QueryPerformanceCounter 的頻率：Windows 上工具的「CPU cycles」欄其實是 QPC 計數，要用它換算成 µs（決策 A4）
$QpcFrequency = [System.Diagnostics.Stopwatch]::Frequency
Push-Location $Root
try {
    Invoke-Checked "產生 native.json" {
        uv run python -m benchmark.native.parse_speed --sig $SigOut --kem $KemOut --cpu $Cpu --os $OsName --duration $Duration --qpc-frequency $QpcFrequency --liboqs-commit $Commit --out benchmark\results\native.json
    }
} finally {
    Pop-Location
}
