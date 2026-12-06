<#
.SYNOPSIS
  在 Windows 主機上建置 Python 路線（RP Server 與 Python Authenticator）的執行環境（Day 12，選用）。

.DESCRIPTION
  做什麼：
    1. 檢查需要的工具：Git、uv、CMake、MinGW（gcc 與 mingw32-make）。
    2. 編譯固定版本的原生 liboqs，安裝到 -OqsPath（預設 ~/_oqs）；已經是同一版本就跳過。
    3. uv sync --locked 安裝 Python 相依套件；playwright install chromium 安裝 Python 路線用的瀏覽器。
    4. 煙霧測試：用 liboqs 跑一次 Falcon-512 的「產生金鑰 → 簽章 → 驗章」。

  為什麼：liboqs-python 只是包裝，實際的密碼學運算要透過 ctypes 呼叫主機上的原生 liboqs（oqs.dll）。
    找不到時 liboqs-python 會在第一次 import 時自己下載編譯，但缺工具時的錯誤訊息很難懂，
    所以由這個腳本先檢查、再用固定的參數編譯。
    只走 Extension 路線（Docker 混合做法）的人不需要執行這個腳本，見 README。

  可以重複執行：中途失敗時修正問題後直接重跑，已完成的步驟會跳過或很快結束。

.PARAMETER OqsPath
  liboqs 的安裝位置。預設是 ~/_oqs，也就是 liboqs-python 預設尋找的位置；
  改用其他位置時，之後執行專案前都要設定環境變數 OQS_INSTALL_PATH 指向它。

.PARAMETER InstallTools
  缺少工具時，直接用 winget 安裝；沒有這個參數時只列出要執行的 winget 指令，然後停止。

.PARAMETER LiboqsVersion
  要編譯的 liboqs 版本（git tag）。必須和 pyproject.toml 的 liboqs-python 主次版本相同。

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\setup-windows.ps1
#>
param(
    [string] $OqsPath = (Join-Path $HOME "_oqs"),
    [switch] $InstallTools,
    [string] $LiboqsVersion = "0.16.0"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")

function Write-Step([string] $Message) {
    # 每個步驟的標題，讓學弟妹知道腳本跑到哪裡
    Write-Host ""
    Write-Host "== $Message" -ForegroundColor Cyan
}

function Test-Command([string] $Name) {
    # 回傳指令是否在 PATH 上找得到
    return [bool] (Get-Command $Name -ErrorAction SilentlyContinue)
}

function Invoke-Native([string] $Description, [scriptblock] $Command) {
    # 執行外部程式，結束碼不是 0 就停止整個腳本（PowerShell 5.1 不會因為外部程式失敗而自動停止）
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "$Description 失敗（結束碼 $LASTEXITCODE），請看上面的錯誤訊息"
    }
}

# ---------------------------------------------------------------------------
# 1. 檢查工具
# ---------------------------------------------------------------------------
Write-Step "檢查需要的工具"

# 常見的 MinGW 安裝位置不在 PATH 上時，先幫忙加進這次執行的 PATH（不修改系統設定）
if (-not (Test-Command "gcc") -and (Test-Path "C:\mingw64\bin\gcc.exe")) {
    $env:Path = "C:\mingw64\bin;$env:Path"
}

# 每個工具：用來檢查的指令、給人看的名稱、winget 套件 ID
$Tools = @(
    @{ Command = "git"; Name = "Git"; WingetId = "Git.Git" },
    @{ Command = "uv"; Name = "uv（Python 套件管理）"; WingetId = "astral-sh.uv" },
    @{ Command = "cmake"; Name = "CMake"; WingetId = "Kitware.CMake" },
    @{ Command = "gcc"; Name = "MinGW gcc（C 編譯器）"; WingetId = "BrechtSanders.WinLibs.POSIX.UCRT" },
    @{ Command = "mingw32-make"; Name = "MinGW mingw32-make"; WingetId = "BrechtSanders.WinLibs.POSIX.UCRT" }
)
$Missing = @($Tools | Where-Object { -not (Test-Command $_.Command) })

if ($Missing.Count -gt 0) {
    $Ids = $Missing | ForEach-Object { $_.WingetId } | Select-Object -Unique
    Write-Host "缺少以下工具：" -ForegroundColor Yellow
    $Missing | ForEach-Object { Write-Host "  - $($_.Name)（找不到指令 $($_.Command)）" }
    if (-not $InstallTools) {
        Write-Host ""
        Write-Host "請執行下面的指令安裝，裝完後「重新開一個 PowerShell 視窗」再執行本腳本："
        $Ids | ForEach-Object { Write-Host "  winget install --id $_ -e" }
        Write-Host "（或在本腳本後面加上 -InstallTools，由腳本直接安裝）"
        exit 1
    }
    foreach ($Id in $Ids) {
        Invoke-Native "winget 安裝 $Id" { winget install --id $Id -e }
    }
    Write-Host "安裝完成。請重新開一個 PowerShell 視窗（讓新的 PATH 生效），再執行一次本腳本。" -ForegroundColor Yellow
    exit 1
}
Write-Host "工具都齊全"

# ---------------------------------------------------------------------------
# 2. 編譯並安裝原生 liboqs
# ---------------------------------------------------------------------------
Write-Step "原生 liboqs $LiboqsVersion（安裝位置：$OqsPath）"

# 已安裝的版本記在 include/oqs/oqsconfig.h 的 OQS_VERSION_TEXT
$ConfigHeader = Join-Path $OqsPath "include\oqs\oqsconfig.h"
$InstalledVersion = $null
if (Test-Path $ConfigHeader) {
    $Match = Select-String -Path $ConfigHeader -Pattern '#define OQS_VERSION_TEXT "([^"]+)"'
    if ($Match) { $InstalledVersion = $Match.Matches[0].Groups[1].Value }
}

if ($InstalledVersion -eq $LiboqsVersion -and (Test-Path (Join-Path $OqsPath "bin\liboqs.dll"))) {
    Write-Host "已經安裝 liboqs $InstalledVersion，跳過編譯"
} else {
    if ($InstalledVersion) {
        Write-Host "目前安裝的是 $InstalledVersion，改為編譯 $LiboqsVersion"
    }
    $BuildRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("liboqs-build-" + [guid]::NewGuid().ToString("N"))
    try {
        Invoke-Native "下載 liboqs 原始碼" {
            git clone --depth 1 --branch $LiboqsVersion https://github.com/open-quantum-safe/liboqs "$BuildRoot\src"
        }
        # 參數和 CI、Docker、liboqs-python 自動安裝相同；Windows 另外要匯出所有符號，DLL 才找得到函式
        Invoke-Native "設定 liboqs 編譯" {
            cmake -S "$BuildRoot\src" -B "$BuildRoot\build" -G "MinGW Makefiles" `
                -DCMAKE_C_COMPILER=gcc `
                -DBUILD_SHARED_LIBS=ON `
                -DOQS_BUILD_ONLY_LIB=ON `
                -DOQS_ENABLE_SIG_STFL_LMS=ON `
                -DOQS_ENABLE_SIG_STFL_XMSS=ON `
                -DOQS_HAZARDOUS_EXPERIMENTAL_ENABLE_SIG_STFL_KEY_SIG_GEN=ON `
                -DCMAKE_WINDOWS_EXPORT_ALL_SYMBOLS=TRUE `
                "-DCMAKE_INSTALL_PREFIX=$OqsPath"
        }
        Invoke-Native "編譯 liboqs（需要幾分鐘）" { cmake --build "$BuildRoot\build" --parallel 8 }
        Invoke-Native "安裝 liboqs" { cmake --build "$BuildRoot\build" --target install }
    } finally {
        if (Test-Path $BuildRoot) { Remove-Item -Recurse -Force $BuildRoot }
    }
    # MinGW 產生的檔名是 liboqs.dll；舊版 liboqs-python 只找 oqs.dll，多放一份讓兩種版本都找得到
    Copy-Item -Force (Join-Path $OqsPath "bin\liboqs.dll") (Join-Path $OqsPath "bin\oqs.dll")
    Write-Host "liboqs $LiboqsVersion 已安裝到 $OqsPath"
}

# 讓這次執行的 uv／Python 找到剛才的 liboqs；預設位置以外的路徑，之後也要自己設定這個環境變數
$env:OQS_INSTALL_PATH = $OqsPath

# ---------------------------------------------------------------------------
# 3. Python 相依套件與 Playwright 的瀏覽器
# ---------------------------------------------------------------------------
Write-Step "安裝 Python 相依套件（uv sync --locked）"
Push-Location $RepoRoot
try {
    Invoke-Native "uv sync" { uv sync --locked }

    Write-Step "安裝 Python 路線使用的 Chromium（playwright install chromium）"
    Invoke-Native "playwright install" { uv run --locked playwright install chromium }

    # -------------------------------------------------------------------------
    # 4. 煙霧測試
    # -------------------------------------------------------------------------
    Write-Step "煙霧測試：Falcon-512 產生金鑰 → 簽章 → 驗章"
    # Python 程式裡只用單引號：PowerShell 5.1 傳參數給外部程式時會吃掉雙引號
    $Smoke = @'
import oqs
with oqs.Signature('Falcon-512') as signer:
    public_key = signer.generate_keypair()
    signature = signer.sign(b'pq-fido2 setup smoke test')
    assert signer.verify(b'pq-fido2 setup smoke test', signature, public_key)
print('liboqs', oqs.oqs_version(), 'OK')
'@
    Invoke-Native "煙霧測試" { uv run --locked python -c $Smoke }
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "完成：Python 路線的環境已經可以使用。" -ForegroundColor Green
if ($OqsPath -ne (Join-Path $HOME "_oqs")) {
    Write-Host "注意：liboqs 不在預設位置，之後執行專案前請先設定：`$env:OQS_INSTALL_PATH = '$OqsPath'" -ForegroundColor Yellow
}
Write-Host "下一步：照 README 的「Python 路線」啟動 RP、前端與 Authenticator。"
