#!/usr/bin/env pwsh
# install.ps1 — canon-kit entrypoint on branch 'main' — intentionally NOT installable.
# Release tags ship a stamped install.ps1 (from scripts/release-install.ps1) that
# self-installs the pure-Python `tait` CLI under $THEOREM_DIR (~/.theorem). See RELEASE.md.
#
# Running this stub prints a banner + the available install options, then exits 1
# (only tagged releases install — see the note at the bottom of the screen).
#Requires -Version 5.1

try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }

$root = Split-Path $PSCommandPath -ErrorAction SilentlyContinue
$ver  = if ($root -and (Test-Path "$root\VERSION")) {
    (Get-Content "$root\VERSION").Trim()
} else { $null }

if ($ver) {
    $tag  = "v$ver"
    $hint = "Current release tag (from VERSION): $tag"
} else {
    $tag  = '<tag>'
    $hint = 'See https://github.com/the-ai-theorem/canon-kit/releases for the latest tag.'
}

$psurl = "https://raw.githubusercontent.com/the-ai-theorem/canon-kit/$tag/install.ps1"
$shurl = "https://raw.githubusercontent.com/the-ai-theorem/canon-kit/$tag/install.sh"

# ---- dev sandbox install (from THIS checkout; self-contained, no download) ------
#   .\install.ps1 --sandbox init     install this tree into .\sandbox + verify
#   .\install.ps1 --sandbox clear    remove the sandbox install (keeps .gitkeep)
if (($args -contains '--sandbox') -or ($args -contains '-Sandbox')) {
    function _Log([string]$m) { Write-Host "[theorem] $m" -ForegroundColor Cyan }
    function _Err([string]$m) { Write-Host "[theorem] error: $m" -ForegroundColor Red }
    $action = 'init'; $sawAction = $false; $canonArgs = @()
    foreach ($a in $args) {
        if ($a -eq '--sandbox' -or $a -eq '-Sandbox') { continue }
        if ((-not $sawAction) -and (@('init', 'clear') -contains $a)) { $action = $a; $sawAction = $true }
        else { $canonArgs += $a }
    }
    $sandboxRoot = Join-Path (Get-Location).Path 'sandbox'

    if ($action -eq 'clear') {
        if ((Test-Path $sandboxRoot) -and (Get-ChildItem $sandboxRoot -Force -Exclude .gitkeep)) {
            Get-ChildItem $sandboxRoot -Force -Exclude .gitkeep | Remove-Item -Recurse -Force
            _Log "cleared $sandboxRoot (kept .gitkeep)"
        } else { _Log "nothing to clear ($sandboxRoot)" }
        exit 0
    }

    if (-not $root -or -not (Test-Path "$root\packages")) {
        _Err "packages\ not found next to install.ps1"; exit 1
    }
    if ($canonArgs.Count -eq 0) { $canonArgs = @('the-ai-theorem/canon') }

    # Find Python 3.9+
    $py = $null
    foreach ($name in @('python3', 'python', 'py')) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if (-not $cmd) { continue }
        try {
            & $cmd.Source -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>$null
            if ($LASTEXITCODE -eq 0) { $py = $cmd.Source; break }
        } catch { }
    }
    if (-not $py) { _Err 'Python 3.9+ is required but was not found'; exit 1 }

    # init: make .\sandbox a fake home so the layout mirrors a REAL install (self-contained).
    $env:USERPROFILE = $sandboxRoot
    $env:HOME        = $sandboxRoot
    $env:THEOREM_GLOBAL_HOME = $null
    $theoremDir = Join-Path $sandboxRoot '.theorem'
    $srcDir     = Join-Path $theoremDir 'src'
    $binDir     = Join-Path $theoremDir 'bin'
    $launcher   = Join-Path $binDir 'tait.cmd'
    $loader     = Join-Path $theoremDir 'tait.ps1'

    _Log "sandbox init -> installing this checkout into $theoremDir (self-contained; no uv/pip)"
    if (Test-Path $srcDir) { Remove-Item -Recurse -Force $srcDir }
    New-Item -ItemType Directory -Path $srcDir -Force | Out-Null
    New-Item -ItemType Directory -Path $binDir -Force | Out-Null
    Copy-Item -Path "$root\packages" -Destination (Join-Path $srcDir 'packages') -Recurse -Force
    if (Test-Path "$root\pyproject.toml") { Copy-Item -Path "$root\pyproject.toml" -Destination (Join-Path $srcDir 'pyproject.toml') -Force }

    # Create the per-install venv (mirrors a real install). Pure-stdlib CLI that runs from
    # src\, so the venv needs no pip (--without-pip) — it just gives the launcher a stable
    # interpreter. Best-effort; falls back to system python.
    $venvPy = Join-Path $theoremDir 'venv\Scripts\python.exe'
    & $py -m venv --without-pip (Join-Path $theoremDir 'venv') 2>$null
    if (($LASTEXITCODE -eq 0) -and (Test-Path $venvPy)) {
        _Log "created virtualenv: $theoremDir\venv"
    } else {
        Write-Host "[theorem] warning: could not create a venv - tait will use system python" -ForegroundColor Yellow
        Remove-Item -Recurse -Force (Join-Path $theoremDir 'venv') -ErrorAction SilentlyContinue
    }

    # Launcher + loader come from packages/bootstrap.py (single source of truth), rendered
    # by `tait bootstrap-files` — the same path the release installer and `tait self-update`
    # use, so the three can never drift. Run from $theoremDir (no top-level packages\) so
    # the caller's CWD can't shadow the import. Writes bin\tait.cmd and tait.ps1.
    $prevPyPath = $env:PYTHONPATH
    $prevSafe   = $env:PYTHONSAFEPATH
    $prevCwd    = (Get-Location).Path
    $env:PYTHONPATH = $srcDir
    $env:PYTHONSAFEPATH = '1'
    Set-Location -LiteralPath $theoremDir
    try {
        & $py -m packages bootstrap-files --theorem-dir $theoremDir --python $py --platform windows
        if ($LASTEXITCODE -ne 0) { _Err "bootstrap-files failed"; exit 1 }
    } finally {
        Set-Location -LiteralPath $prevCwd
        $env:PYTHONPATH = $prevPyPath
        $env:PYTHONSAFEPATH = $prevSafe
    }

    if ($env:PATH -notlike "*$binDir*") { $env:PATH = "$binDir;$env:PATH" }

    # Populate the store like a real install: cache the canon + link a sample project.
    _Log "populating store  (tait install $($canonArgs -join ' '))"
    & $launcher install @canonArgs --dest (Join-Path $sandboxRoot 'project')
    if ($LASTEXITCODE -ne 0) { Write-Host "[theorem] warning: canon install failed (offline?) — skeleton only" -ForegroundColor Yellow; & $launcher doctor }

    _Log "sandbox verify: 'tait version' && 'status'"
    & $launcher version
    & $launcher status
    Write-Host ""
    Write-Host "OK install.ps1 works - installed under .\sandbox as a fake HOME (= a real ~/ install):"
    Write-Host "  $binDir\tait.cmd       (the launcher)"
    Write-Host "  $srcDir\               (the bundled kit source)"
    Write-Host "  $theoremDir\canon\     (the global store)"
    Write-Host "  $sandboxRoot\project\.theorem\  (a sample linked project)"
    Write-Host "Use it:  `$env:USERPROFILE='$sandboxRoot'; $launcher status"
    Write-Host "Remove:  .\install.ps1 --sandbox clear"
    exit 0
}

# ---- color support (24-bit gradient; degrades to plain text) ----------------
$esc = [char]27
$useColor = $true
if ($env:NO_COLOR) { $useColor = $false }
try { if ([Console]::IsOutputRedirected) { $useColor = $false } } catch { }
try { if (-not $Host.UI.SupportsVirtualTerminal) { $useColor = $false } } catch { }

# blue -> pink, one stop per glyph of "THEOREM"
$grad = @('79;143;247','106;130;240','138;120;232','168;111;216','197;102;192','221;94;158','232;92;122')

function Paint([string]$Sgr, [string]$Text) {
    if ($useColor) { "$esc[${Sgr}m$Text$esc[0m" } else { $Text }
}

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
Write-Host ("   " + (Paint '2' 'canon-kit · self-contained installer for the tait CLI · the-ai-theorem/canon'))
Write-Host ("   " + (Paint '2' $hint))
Write-Host ''
Write-Host ("   " + (Paint '1;4' 'Get started'))
Write-Host ''
Write-Host ("   " + (Paint '1;36' '1') + "  " + (Paint '1' 'Install the tait CLI') + "  " + (Paint '2' '(Windows / PowerShell · no uv/pip needed)'))
Write-Host ("       " + (Paint '2' "powershell -ExecutionPolicy ByPass -c `"irm $psurl | iex`""))
Write-Host ''
Write-Host ("   " + (Paint '1;36' '2') + "  " + (Paint '1' 'Install the CLI and link a canon in one step'))
Write-Host ("       " + (Paint '2' "iwr -useb $psurl -OutFile install.ps1"))
Write-Host ("       " + (Paint '2' '.\install.ps1 the-ai-theorem/canon'))
Write-Host ''
Write-Host ("   " + (Paint '1;36' '3') + "  " + (Paint '1' 'macOS / Linux') + "  " + (Paint '2' '(bash)'))
Write-Host ("       " + (Paint '2' "curl -o- $shurl | bash"))
Write-Host ''
Write-Host ("   " + (Paint '1;36' '4') + "  " + (Paint '1' 'Develop / verify from this checkout') + "  " + (Paint '2' '(no release needed)'))
Write-Host ("       " + (Paint '2' '.\install.ps1 --sandbox init     # install this tree into .\sandbox + verify'))
Write-Host ("       " + (Paint '2' '.\install.ps1 --sandbox clear    # remove the sandbox install'))
Write-Host ''
Write-Host ("   " + (Paint '33' '!') + "  " + (Paint '2' "Branch 'main' ships this stub and does not install — use a tagged URL above."))
Write-Host ''
exit 1
