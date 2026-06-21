#!/usr/bin/env pwsh
# install.ps1 — canon-kit entrypoint on branch 'main' — intentionally NOT installable.
# Release tags ship a stamped install.ps1 (from scripts/release-install.ps1). See RELEASE.md.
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

# ---- dev sandbox install (from THIS checkout; no release/download needed) ------
#   .\install.ps1 --sandbox init     install this tree into .\sandbox + verify
#   .\install.ps1 --sandbox clear    remove the sandbox install (keeps .gitkeep)
if (($args -contains '--sandbox') -or ($args -contains '-Sandbox')) {
    function _Log([string]$m) { Write-Host "[theorem] $m" -ForegroundColor Cyan }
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

    if (-not $root -or -not (Test-Path "$root\pyproject.toml")) {
        _Log "error: pyproject.toml not found next to install.ps1"; exit 1
    }
    if ($canonArgs.Count -eq 0) { $canonArgs = @('the-ai-theorem/canon') }

    # init: make .\sandbox a fake home so the layout mirrors a REAL install.
    $realHome = if ($env:USERPROFILE) { $env:USERPROFILE } elseif ($env:HOME) { $env:HOME } else { $sandboxRoot }
    $localBin = Join-Path $sandboxRoot '.local\bin'
    New-Item -ItemType Directory -Path $localBin -Force | Out-Null
    $env:USERPROFILE     = $sandboxRoot                                  # .\sandbox is the fake home
    $env:HOME            = $sandboxRoot
    $env:UV_CACHE_DIR    = if ($env:UV_CACHE_DIR) { $env:UV_CACHE_DIR } else { Join-Path $realHome '.cache\uv' }
    $env:UV_TOOL_BIN_DIR = $localBin                                     # -> ~/.local/bin
    $env:UV_TOOL_DIR     = Join-Path $sandboxRoot '.local\share\uv\tools'
    $env:PYTHONUSERBASE  = Join-Path $sandboxRoot '.local'
    $env:THEOREM_GLOBAL_HOME = $null                                     # default -> ~/.theorem
    $env:PATH            = "$localBin;$env:PATH"

    _Log "sandbox init -> installing into $sandboxRoot as a fake HOME (~/.local + ~/.theorem under .\sandbox)"
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        & uv tool install --force $root
    } elseif (Get-Command pipx -ErrorAction SilentlyContinue) {
        & pipx install --force $root
    } else {
        $py = Get-Command python3 -ErrorAction SilentlyContinue
        if (-not $py) { $py = Get-Command python -ErrorAction SilentlyContinue }
        if (-not $py) { _Log "error: need uv, pipx, or python"; exit 1 }
        & $py.Source -m pip install --user --force-reinstall $root
    }

    $tait = $null
    foreach ($n in @('tait.exe', 'theorem.exe', 'canon.exe', 'tait', 'theorem', 'canon')) {
        $p = Join-Path $localBin $n
        if (Test-Path $p) { $tait = $p; break }
    }
    if (-not $tait) { _Log "error: no launcher found in $localBin"; exit 1 }

    # Populate ~/.theorem like a real install: cache the canon + link a sample project.
    _Log "populating ~/.theorem  (tait install $($canonArgs -join ' '))"
    & $tait install @canonArgs --dest (Join-Path $sandboxRoot 'project')
    if ($LASTEXITCODE -ne 0) { _Log "warning: canon install failed (offline?) — skeleton only"; & $tait doctor }

    _Log "sandbox verify: '$tait version' && 'status'"
    & $tait version
    & $tait status
    Write-Host ""
    Write-Host "OK install.ps1 works - installed under .\sandbox as a fake HOME (= a real ~/ install):"
    Write-Host "  $sandboxRoot\.local\bin\{tait,theorem,canon}"
    Write-Host "  $sandboxRoot\.theorem\                       (the global store)"
    Write-Host "  $sandboxRoot\project\.theorem\               (a sample linked project)"
    Write-Host "Use it:  `$env:USERPROFILE='$sandboxRoot'; $localBin\tait status"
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
Write-Host ("   " + (Paint '2' 'canon-kit · one-command installer & packager for the-ai-theorem/canon'))
Write-Host ("   " + (Paint '2' $hint))
Write-Host ''
Write-Host ("   " + (Paint '1;4' 'Get started'))
Write-Host ''
Write-Host ("   " + (Paint '1;36' '1') + "  " + (Paint '1' 'Install the theorem / canon CLI') + "  " + (Paint '2' '(Windows / PowerShell)'))
Write-Host ("       " + (Paint '2' "powershell -ExecutionPolicy ByPass -c `"irm $psurl | iex`""))
Write-Host ''
Write-Host ("   " + (Paint '1;36' '2') + "  " + (Paint '1' 'Install the CLI and link a canon in one step'))
Write-Host ("       " + (Paint '2' "iwr -useb $psurl -OutFile install.ps1"))
Write-Host ("       " + (Paint '2' '.\install.ps1 the-ai-theorem/canon'))
Write-Host ''
Write-Host ("   " + (Paint '1;36' '3') + "  " + (Paint '1' 'macOS / Linux') + "  " + (Paint '2' '(bash)'))
Write-Host ("       " + (Paint '2' "curl -fsSL $shurl | bash"))
Write-Host ''
Write-Host ("   " + (Paint '1;36' '4') + "  " + (Paint '1' 'Develop / verify from this checkout') + "  " + (Paint '2' '(no release needed)'))
Write-Host ("       " + (Paint '2' '.\install.ps1 --sandbox init     # install this tree into .\sandbox + verify'))
Write-Host ("       " + (Paint '2' '.\install.ps1 --sandbox clear    # remove the sandbox install'))
Write-Host ("       " + (Paint '2' 'uv tool install .               # or install globally'))
Write-Host ''
Write-Host ("   " + (Paint '33' '!') + "  " + (Paint '2' "Branch 'main' ships this stub and does not install — use a tagged URL above."))
Write-Host ''
exit 1
