#!/usr/bin/env pwsh
# release-install.ps1 — stamped as install.ps1 at release tags (Windows bootstrap).
#
# Self-contained, nvm-style bootstrap for the canon-kit `tait` CLI — NO uv / pipx / pip.
# The CLI is pure-stdlib Python, so the installer drops the kit source under a single
# directory ($THEOREM_DIR, default %USERPROFILE%\.theorem) and wires a launcher:
#
#   $THEOREM_DIR\                      one home for the tool AND its data (like NVM_DIR)
#     src\                             the kit source for this tag (packages\, ...)
#     bin\tait.cmd                     launcher -> python -m packages
#     tait.ps1                         loader for the PowerShell profile
#     canon\  plugins\  memory\  ...   the global store (created on first use; never wiped)
#
# It then adds $THEOREM_DIR\bin to your USER PATH (so new shells find `tait`) and a small
# block to your PowerShell profile setting $env:THEOREM_DIR.
#
# Requirements: PowerShell 5.1+, internet access, and Python 3.9+ on PATH.
#
# Stamp before tagging:
#   sed "s/__KIT_VERSION__/$(tr -d '[:space:]' < VERSION)/" \
#       scripts/release-install.ps1 > install.ps1
#
# One-liner usage:
#   powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/the-ai-theorem/canon-kit/<tag>/install.ps1 | iex"
#
# With args (download first):
#   iwr -useb ...install.ps1 -OutFile install.ps1
#   .\install.ps1 the-ai-theorem/canon

#Requires -Version 5.1
[CmdletBinding()]
param(
    [switch]   $Sandbox,
    [switch]   $Help,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]] $Passthrough
)

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }

# Sandbox redirects everything under .\sandbox (a fake home); the real profile/PATH untouched.
#   .\install.ps1 -Sandbox init    install + verify under .\sandbox (default action)
#   .\install.ps1 -Sandbox clear   remove the sandbox install (keeps .gitkeep)
$script:SandboxRoot   = $null
$script:SandboxAction = 'init'
if ($Sandbox) {
    $script:SandboxRoot = Join-Path (Get-Location).Path 'sandbox'
    if ($Passthrough -and @('init', 'clear') -contains $Passthrough[0]) {
        $script:SandboxAction = $Passthrough[0]
        if ($Passthrough.Count -gt 1) { $Passthrough = $Passthrough[1..($Passthrough.Count - 1)] }
        else { $Passthrough = @() }
    }
    if ($script:SandboxAction -eq 'init') {
        New-Item -ItemType Directory -Path $script:SandboxRoot -Force | Out-Null
        $env:USERPROFILE     = $script:SandboxRoot
        $env:HOME            = $script:SandboxRoot
        $env:THEOREM_GLOBAL_HOME = $null   # store default -> $THEOREM_DIR
    }
}

$KIT_REPO    = if ($env:CANON_KIT_REPO) { $env:CANON_KIT_REPO } else { 'the-ai-theorem/canon-kit' }
$KIT_VERSION = '__KIT_VERSION__'

# THEOREM_DIR: single home for the tool and its store (the nvm NVM_DIR analogue).
$script:TheoremDir = if ($env:THEOREM_DIR) { $env:THEOREM_DIR } else { Join-Path $env:USERPROFILE '.theorem' }
$script:SrcDir     = Join-Path $script:TheoremDir 'src'
$script:BinDir     = Join-Path $script:TheoremDir 'bin'
$script:Launcher   = Join-Path $script:BinDir 'tait.cmd'
$script:Loader     = Join-Path $script:TheoremDir 'tait.ps1'

function Write-TaitLog([string]$Message)  { Write-Host "[theorem] $Message" -ForegroundColor Cyan }
function Write-TaitWarn([string]$Message) { Write-Host "[theorem] warning: $Message" -ForegroundColor Yellow }
function Write-TaitErr([string]$Message)  { Write-Host "[theorem] error: $Message" -ForegroundColor Red }

# ---------------------------------------------------------------------------
# Brand banner (24-bit gradient; degrades to plain text)
# ---------------------------------------------------------------------------
$esc = [char]27
$useColor = $true
if ($env:NO_COLOR) { $useColor = $false }
try { if ([Console]::IsOutputRedirected) { $useColor = $false } } catch { }
try { if (-not $Host.UI.SupportsVirtualTerminal) { $useColor = $false } } catch { }
$grad = @('79;143;247','106;130;240','138;120;232','168;111;216','197;102;192','221;94;158','232;92;122')

function Show-Banner {
    $rows = @(
        @('████████╗','██╗  ██╗','███████╗',' ██████╗ ','██████╗ ','███████╗','███╗   ███╗'),
        @('╚══██╔══╝','██║  ██║','██╔════╝','██╔═══██╗','██╔══██╗','██╔════╝','████╗ ████║'),
        @('   ██║   ','███████║','█████╗  ','██║   ██║','██████╔╝','█████╗  ','██╔████╔██║'),
        @('   ██║   ','██╔══██║','██╔══╝  ','██║   ██║','██╔══██╗','██╔══╝  ','██║╚██╔╝██║'),
        @('   ██║   ','██║  ██║','███████╗','╚██████╔╝','██║  ██║','███████╗','██║ ╚═╝ ██║'),
        @('   ╚═╝   ','╚═╝  ╚═╝','╚══════╝',' ╚═════╝ ','╚═╝  ╚═╝','╚══════╝','╚═╝     ╚═╝')
    )
    Write-Host ''
    foreach ($row in $rows) {
        $line = '   '
        if ($useColor) {
            for ($i = 0; $i -lt 7; $i++) { $line += "$esc[1;38;2;$($grad[$i])m$($row[$i])" }
            $line += "$esc[0m"
        } else {
            $line += (-join $row)
        }
        Write-Host $line
    }
    Write-Host ''
    $sub = "installing canon-kit v$KIT_VERSION · tait CLI · the-ai-theorem/canon"
    if ($useColor) { Write-Host "   $esc[2m$sub$esc[0m" } else { Write-Host "   $sub" }
    Write-Host ''
}

# Refuse to run unless the template was version-stamped. The sentinel is assembled
# from two literals so the stamping step only rewrites the $KIT_VERSION assignment
# above — never this guard line.
if ($KIT_VERSION -eq ('__KIT' + '_VERSION__')) {
    Write-TaitErr 'install.ps1 was not stamped with a version (see scripts/release-install.ps1)'
    exit 1
}

# -Sandbox clear: wipe the sandbox install and stop (no download/install).
if ($Sandbox -and $script:SandboxAction -eq 'clear') {
    if ((Test-Path $script:SandboxRoot) -and (Get-ChildItem $script:SandboxRoot -Force -Exclude .gitkeep)) {
        Get-ChildItem $script:SandboxRoot -Force -Exclude .gitkeep | Remove-Item -Recurse -Force
        Write-TaitLog "cleared $script:SandboxRoot (kept .gitkeep)"
    } else {
        Write-TaitLog "nothing to clear ($script:SandboxRoot)"
    }
    exit 0
}

if ($Help) {
    Write-Host @"
canon-kit installer (v$KIT_VERSION) — Windows bootstrap (self-contained; no uv/pip)

Installs the pure-Python tait CLI under %USERPROFILE%\.theorem and wires it onto PATH.

Usage:
  .\install.ps1                          # install CLI only
  .\install.ps1 the-ai-theorem/canon     # install CLI + link canon to this project
  .\install.ps1 -Sandbox init            # install into .\sandbox and verify (system untouched)
  .\install.ps1 -Sandbox clear           # remove the sandbox install (keeps .gitkeep)
  .\install.ps1 -Help

Requires: PowerShell 5.1+, internet access, and Python 3.9+ on PATH.
"@
    exit 0
}

# ---------------------------------------------------------------------------
# Find Python 3.9+
# ---------------------------------------------------------------------------
function Find-PythonExe {
    foreach ($name in @('python3', 'python', 'py')) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if (-not $cmd) { continue }
        try {
            & $cmd.Source -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>$null
            if ($LASTEXITCODE -eq 0) { return $cmd.Source }
        } catch { }
    }
    return $null
}

# ---------------------------------------------------------------------------
# Create the per-install virtualenv. tait is pure-stdlib and runs from src\, so the venv
# needs no pip (--without-pip: leaner, faster, no ensurepip side effects) — it just gives
# the launcher a stable, isolated interpreter. Best-effort: if `python -m venv` fails the
# launcher falls back to the baked system interpreter.
# ---------------------------------------------------------------------------
function New-TaitVenv([string]$PyExe) {
    $venvPy = Join-Path $script:TheoremDir 'venv\Scripts\python.exe'
    if (Test-Path $venvPy) { Write-TaitLog "reusing virtualenv: $script:TheoremDir\venv"; return }
    & $PyExe -m venv --without-pip (Join-Path $script:TheoremDir 'venv') 2>$null
    if (($LASTEXITCODE -eq 0) -and (Test-Path $venvPy)) {
        Write-TaitLog "created virtualenv: $script:TheoremDir\venv"
    } else {
        Write-TaitWarn 'could not create a venv — tait will use system python'
        Remove-Item -Recurse -Force (Join-Path $script:TheoremDir 'venv') -ErrorAction SilentlyContinue
    }
}

# ---------------------------------------------------------------------------
# Write launcher (bin\tait.cmd) + loader (tait.ps1)
# Both come from packages/bootstrap.py (single source of truth), rendered by
# `tait bootstrap-files` — the same path `tait self-update` uses, so the installer and the
# updater can never drift. Requires src\ to already be in place.
# ---------------------------------------------------------------------------
function Write-BootstrapFiles([string]$PyExe) {
    New-Item -ItemType Directory -Path $script:BinDir -Force | Out-Null
    $prevPyPath = $env:PYTHONPATH
    $prevSafe   = $env:PYTHONSAFEPATH
    $prevCwd    = (Get-Location).Path
    $env:PYTHONPATH = $script:SrcDir
    $env:PYTHONSAFEPATH = '1'
    # Run from $TheoremDir (no top-level packages\) so CWD can't shadow the import.
    Set-Location -LiteralPath $script:TheoremDir
    try {
        & $PyExe -m packages bootstrap-files --theorem-dir $script:TheoremDir --python $PyExe --platform windows
        if ($LASTEXITCODE -ne 0) { throw "bootstrap-files exited $LASTEXITCODE" }
    } finally {
        Set-Location -LiteralPath $prevCwd
        $env:PYTHONPATH = $prevPyPath
        $env:PYTHONSAFEPATH = $prevSafe
    }
}

# ---------------------------------------------------------------------------
# Persist PATH + PowerShell profile block (skipped in sandbox mode)
# ---------------------------------------------------------------------------
function Add-BinToUserPath {
    # current session
    if ($env:PATH -notlike "*$script:BinDir*") { $env:PATH = "$script:BinDir;$env:PATH" }
    # persistent USER PATH so new shells find tait
    try {
        $userPath = [Environment]::GetEnvironmentVariable('PATH', 'User')
        if (-not $userPath) { $userPath = '' }
        if (($userPath -split ';') -notcontains $script:BinDir) {
            $newPath = if ($userPath) { "$script:BinDir;$userPath" } else { $script:BinDir }
            [Environment]::SetEnvironmentVariable('PATH', $newPath, 'User')
            Write-TaitLog "added to USER PATH: $script:BinDir"
        } else {
            Write-TaitLog "USER PATH already contains: $script:BinDir"
        }
    } catch {
        Write-TaitWarn "could not update USER PATH automatically — add $script:BinDir to PATH manually"
    }
}

function Add-ProfileBlock {
    $begin = '# >>> theorem (canon-kit) initialize >>>'
    $end   = '# <<< theorem (canon-kit) initialize <<<'
    $profilePath = $PROFILE
    try {
        if ((Test-Path $profilePath) -and (Select-String -Path $profilePath -SimpleMatch $begin -Quiet)) {
            Write-TaitLog "profile already configured: $profilePath"
            return
        }
        $dir = Split-Path $profilePath -Parent
        if ($dir -and -not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
        $block = @"

$begin
`$env:THEOREM_DIR = "$script:TheoremDir"
if (Test-Path "`$env:THEOREM_DIR\tait.ps1") { . "`$env:THEOREM_DIR\tait.ps1" }  # This loads tait
$end
"@
        Add-Content -Path $profilePath -Value $block
        Write-TaitLog "added tait to PowerShell profile: $profilePath"
    } catch {
        Write-TaitWarn "could not update the PowerShell profile — set `$env:THEOREM_DIR manually"
    }
}

# ---------------------------------------------------------------------------
# Download kit source zip
# ---------------------------------------------------------------------------
# Base host for the source zip; override for enterprise mirrors or offline tests.
$KIT_BASE_URL = if ($env:CANON_KIT_BASE_URL) { $env:CANON_KIT_BASE_URL } else { 'https://github.com' }
$kitUrl = "$KIT_BASE_URL/$KIT_REPO/archive/refs/tags/v$KIT_VERSION.zip"
$tmp    = Join-Path ([System.IO.Path]::GetTempPath()) "canon-kit-install-$KIT_VERSION"
$zip    = Join-Path $tmp 'kit.zip'
$stage  = Join-Path $tmp 'kit'

if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
New-Item -ItemType Directory -Path $tmp -Force | Out-Null
New-Item -ItemType Directory -Path $stage -Force | Out-Null

Show-Banner
if ($Sandbox) {
    Write-TaitLog "sandbox init -> installing into $script:TheoremDir (fake HOME=$script:SandboxRoot; real profile/PATH untouched)"
}

$py = Find-PythonExe
if (-not $py) {
    Write-TaitErr 'Python 3.9+ is required but was not found.'
    Write-TaitErr 'Install Python, then re-run this installer. Options:'
    Write-TaitErr '  - Download from https://www.python.org/downloads/ (tick "Add python.exe to PATH")'
    Write-TaitErr '  - winget install Python.Python.3.12'
    Write-TaitErr '  - uv (https://astral.sh/uv), then:  uv python install'
    exit 1
}

Write-TaitLog "downloading canon-kit v$KIT_VERSION..."
try {
    Invoke-WebRequest -Uri $kitUrl -OutFile $zip -UseBasicParsing
} catch {
    Write-TaitErr "could not download canon-kit v$KIT_VERSION (tag v$KIT_VERSION in $KIT_REPO not found?)"
    Write-TaitErr $_.Exception.Message
    exit 1
}

Expand-Archive -Path $zip -DestinationPath $tmp -Force
# GitHub zip has a single top-level folder: canon-kit-<tag>\
$extracted = Get-ChildItem -Path $tmp -Directory | Where-Object { $_.Name -ne 'kit' } | Select-Object -First 1
if (-not $extracted -or -not (Test-Path (Join-Path $extracted.FullName 'packages'))) {
    Write-TaitErr 'downloaded kit is missing packages\ — corrupt zip?'
    exit 1
}

# ---------------------------------------------------------------------------
# Install (self-contained): refresh src\, keep the data store
# ---------------------------------------------------------------------------
Write-TaitLog "installing tait into $script:TheoremDir (self-contained; no uv/pip)..."
New-Item -ItemType Directory -Path $script:TheoremDir -Force | Out-Null
if (Test-Path $script:SrcDir) { Remove-Item -Recurse -Force $script:SrcDir }
New-Item -ItemType Directory -Path $script:SrcDir -Force | Out-Null
Copy-Item -Path (Join-Path $extracted.FullName 'packages') -Destination (Join-Path $script:SrcDir 'packages') -Recurse -Force
$pyproj = Join-Path $extracted.FullName 'pyproject.toml'
if (Test-Path $pyproj) { Copy-Item -Path $pyproj -Destination (Join-Path $script:SrcDir 'pyproject.toml') -Force }

New-TaitVenv $py
Write-BootstrapFiles $py

# Make the launcher usable in THIS session for verify + passthrough.
if ($env:PATH -notlike "*$script:BinDir*") { $env:PATH = "$script:BinDir;$env:PATH" }

if (-not (Test-Path $script:Launcher)) {
    Write-TaitErr "install finished but $script:Launcher is missing"
    exit 1
}
$verOut = & $script:Launcher version 2>$null
Write-TaitLog "installed: $script:Launcher ($verOut)"

# ---------------------------------------------------------------------------
# Sandbox: populate the store like a real install, then verify (no PATH/profile writes)
# ---------------------------------------------------------------------------
if ($Sandbox) {
    $canon = if ($Passthrough -and $Passthrough.Count -gt 0) { $Passthrough } else { @('the-ai-theorem/canon') }
    Write-TaitLog "populating store  (tait install $($canon -join ' '))"
    & $script:Launcher install @canon --dest (Join-Path $script:SandboxRoot 'project')
    if ($LASTEXITCODE -ne 0) { Write-TaitWarn "canon install failed (offline?) — skeleton only"; & $script:Launcher doctor }

    Write-TaitLog "sandbox verify: 'tait version' && 'status'"
    & $script:Launcher version
    & $script:Launcher status
    Write-Host @"

OK install.ps1 works — installed under .\sandbox as a fake HOME (= a real ~/ install):
  $script:BinDir\tait.cmd        # the launcher (= ~/.theorem/bin/tait.cmd)
  $script:SrcDir\                 # the bundled kit source
  $script:Loader                  # the PowerShell loader
  $script:TheoremDir\canon\       # the global store (cached canons)

Use it:
  `$env:USERPROFILE='$script:SandboxRoot'; $script:Launcher status
Remove it (keeps .gitkeep):
  Get-ChildItem $script:SandboxRoot -Force -Exclude .gitkeep | Remove-Item -Recurse -Force
"@
    try { Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue } catch { }
    exit 0
}

# ---------------------------------------------------------------------------
# Real install: wire PATH + profile, then optionally link a canon
# ---------------------------------------------------------------------------
Add-BinToUserPath
Add-ProfileBlock

if ($Passthrough -and $Passthrough.Count -gt 0) {
    Write-TaitLog "running: tait install $($Passthrough -join ' ')"
    & $script:Launcher install @Passthrough
}

Write-Host @"

canon-kit installed — the tait CLI lives in $script:TheoremDir.

  tait    : $script:Launcher
  version : $verOut

Open a NEW terminal (PATH was updated), then:
  tait install the-ai-theorem/canon     # cache canon + link this project
  tait status
  tait doctor
"@

try { Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue } catch { }
