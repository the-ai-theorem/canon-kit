"""Single source of truth for the on-disk launcher + loader files.

The installer (``install.sh`` / ``install.ps1`` and their release templates) and
``tait self-update`` both call ``tait bootstrap-files`` instead of hand-writing these
files, so the launcher/loader text lives in exactly ONE place — here. That is what makes
updates reinstall-free: a new release ships new loader logic in ``src/``, and
``self-update`` regenerates the on-disk files from this module (the NEW code), with no
need to re-run the shell installer.

Files written under ``$THEOREM_DIR``::

    bin/_tait.py    # tiny runner: puts src/ on sys.path and calls packages.cli (shared)
    bin/tait        # POSIX launcher  — prefers $THEOREM_DIR/venv, else runtime python3/python
    tait.sh         # POSIX loader    — sourced by the shell profile (+ once-a-day notice)
    bin/tait.cmd    # Windows launcher — prefers $THEOREM_DIR/venv, else baked interpreter
    tait.ps1        # Windows loader  — dot-sourced by the PowerShell profile (+ notice)

Design notes honouring the updater review:
* **No CWD shadowing on any Python.** The launchers run the *script file* ``_tait.py``
  (not ``python -m packages``). Running a script puts the script's dir (``bin/``) on
  ``sys.path`` — never the caller's CWD — so ``tait`` always imports its own bundled
  source even from a directory that has a ``packages/`` package. (``-m`` would prepend
  CWD on Python < 3.11, which ignores ``PYTHONSAFEPATH``.)
* **venv-first, with a system-python fallback.** The installer creates a per-install
  virtualenv at ``$THEOREM_DIR/venv`` so every install has a stable, isolated interpreter.
  The launchers derive that path from the launcher's own location — POSIX from the baked
  ``_tait.py`` path, Windows from ``%~dp0`` — never a baked ``sys.executable`` (transient
  across pyenv/Homebrew). If the venv is missing or broken (e.g. a system without the
  ``python3-venv`` package, or a venv deleted after a self-update), they fall back to a
  runtime ``python3 -> python`` lookup (POSIX) or the baked system interpreter (Windows).
  ``tait`` is pure-stdlib, so any Python 3.9+ runs it either way.
* Files are written atomically (temp + ``os.replace``) so a crash mid-write can never
  leave a half-written launcher/loader.
"""

from __future__ import annotations

import os
import stat
import tempfile
from pathlib import Path
from typing import Optional, Tuple

from . import common


class NotInstalledError(common.TheoremError):
    """Raised when code is not running from an installed ``$THEOREM_DIR/src`` tree."""


# --------------------------------------------------------------------------- #
# locate the active install
# --------------------------------------------------------------------------- #
def _module_path() -> Path:
    """Absolute path to this module WITHOUT resolving symlinks.

    ``Path.resolve()`` would collapse a symlinked ``$THEOREM_DIR`` and make self-update
    mutate the symlink target instead of the install — so we only make the path absolute.
    """
    p = Path(__file__)
    if not p.is_absolute():
        p = Path(os.path.abspath(__file__))
    return Path(os.path.normpath(str(p)))


def installed_paths() -> Tuple[Path, Path]:
    """Return ``(theorem_dir, src_dir)`` for the install this code runs from.

    The launcher imports the package from ``$THEOREM_DIR/src``, so this module lives at
    ``$THEOREM_DIR/src/packages/bootstrap.py``. We derive the install from the running
    module path — NOT from the ambient ``$THEOREM_DIR`` env, which may be unset or stale in
    the shell that invokes ``self-update``. To avoid false positives we require the exact
    ``…/src/packages/bootstrap.py`` shape AND an install marker (``bin/`` next to ``src/``).
    Raises :class:`NotInstalledError` for a dev checkout.
    """
    here = _module_path()
    if here.parent.name == "packages" and here.parent.parent.name == "src":
        src_dir = here.parent.parent
        theorem_dir = src_dir.parent
        if (theorem_dir / "bin").is_dir() or (theorem_dir / "tait.sh").exists():
            return theorem_dir, src_dir
    raise NotInstalledError(
        "not running from an installed tait (no $THEOREM_DIR/src tree) — "
        "use install.sh / install.ps1 to install, then 'tait self-update'"
    )


def theorem_dir_for(explicit: Optional[str] = None) -> Path:
    """Resolve the install home: explicit arg wins, else the running install, else env."""
    if explicit:
        return Path(explicit).expanduser()
    try:
        return installed_paths()[0]
    except NotInstalledError:
        env = os.environ.get("THEOREM_DIR")
        if env:
            return Path(env).expanduser()
        raise


# --------------------------------------------------------------------------- #
# file templates  (sentinels are replaced, never .format() — bodies contain braces)
# --------------------------------------------------------------------------- #
# Shared runner: invoked as a SCRIPT file by both launchers, so sys.path[0] is bin/ (this
# file's dir), never the caller's CWD. We compute src/ from our own location and put it
# first, so `import packages` resolves to the bundled source on every Python version.
RUNNER_PY = """\
#!/usr/bin/env python3
# tait runner — generated by `tait bootstrap-files`; edit packages/bootstrap.py, not this.
import os, sys
_here = os.path.dirname(os.path.abspath(__file__))           # $THEOREM_DIR/bin
_src = os.path.join(os.path.dirname(_here), "src")           # $THEOREM_DIR/src
sys.path.insert(0, _src)
from packages.cli import main
raise SystemExit(main())
"""

LAUNCHER_SH = """\
#!/bin/sh
# tait — canon-kit launcher (self-contained). Generated by `tait bootstrap-files`.
# Runs the runner SCRIPT (not `python -m`), so the caller's CWD never shadows the import.
TAIT_RUN="__RUN__"
# Prefer this install's venv interpreter. TAIT_RUN is $THEOREM_DIR/bin/_tait.py, so the
# venv sits two levels up at $THEOREM_DIR/venv. Fall back to a runtime python3/python lookup
# when the venv is absent or broken — tait is pure-stdlib, so any Python 3.9+ runs it.
_tait_venv="$(dirname "$(dirname "$TAIT_RUN")")/venv/bin/python"
[ -x "$_tait_venv" ] && exec "$_tait_venv" "$TAIT_RUN" "$@"
for _py in python3 python; do
  command -v "$_py" >/dev/null 2>&1 && exec "$_py" "$TAIT_RUN" "$@"
done
echo "tait: Python 3.9+ is required but was not found on PATH" >&2
exit 1
"""

# No sentinels: the POSIX loader is fully static.
LOADER_SH = """\
#!/bin/sh
# tait loader — *source* this from your shell profile to put `tait` on PATH.
# Generated by `tait bootstrap-files` — edit packages/bootstrap.py, not this file.
# Sourcing adds the launcher to PATH for the current shell; running it directly
# (./tait.sh) only prints usage, since a child process can't change your PATH.

# Detect sourced-vs-executed across sh / bash / zsh.
_tait_sourced=0
if [ -n "${BASH_SOURCE:-}" ]; then
  [ "${BASH_SOURCE}" != "${0}" ] && _tait_sourced=1
elif [ -n "${ZSH_VERSION:-}" ]; then
  case "${ZSH_EVAL_CONTEXT:-}" in *file*) _tait_sourced=1 ;; esac
else
  case "${0##*/}" in tait.sh) _tait_sourced=0 ;; *) _tait_sourced=1 ;; esac
fi

if [ "${_tait_sourced}" = "1" ]; then
  THEOREM_DIR="${THEOREM_DIR:-$HOME/.theorem}"
  case ":${PATH}:" in
    *":${THEOREM_DIR}/bin:"*) ;;
    *) PATH="${THEOREM_DIR}/bin:${PATH}" ;;
  esac
  export THEOREM_DIR PATH

  # Once-a-day, non-blocking "a newer canon is available" notice (interactive shells
  # only). Opt out with THEOREM_NO_UPDATE_NOTIFIER=1. A one-line date stamp gates this so
  # `tait` is spawned at most once per calendar day — shell startup otherwise pays nothing.
  case "$-" in
    *i*)
      if [ -z "${THEOREM_NO_UPDATE_NOTIFIER:-}" ]; then
        _tait_today="$(date +%Y-%m-%d 2>/dev/null || true)"
        _tait_stamp="${THEOREM_DIR}/.update-check"
        _tait_last=""
        [ -r "${_tait_stamp}" ] && IFS= read -r _tait_last < "${_tait_stamp}" 2>/dev/null || true
        if [ -n "${_tait_today}" ] && [ "${_tait_last}" != "${_tait_today}" ]; then
          tait check-updates --quiet || true   # notices go to stderr; throttle + stamp live in tait
        fi
        unset _tait_today _tait_stamp _tait_last
      fi
      ;;
  esac

  unset _tait_sourced
else
  # Executed directly: a child process can't change the parent shell's PATH, but we can
  # still locate tait and show its help. Resolve THEOREM_DIR from env, else this file's dir.
  if [ -z "${THEOREM_DIR:-}" ]; then
    case "$0" in
      */*) THEOREM_DIR=$(CDPATH= cd -- "${0%/*}" 2>/dev/null && pwd) ;;
    esac
    [ -n "${THEOREM_DIR:-}" ] || THEOREM_DIR="$HOME/.theorem"
  fi
  cat <<'USAGE'
tait.sh is a shell loader — *source* it to put `tait` on your PATH for this shell:
  . "$THEOREM_DIR/tait.sh"     # new terminals do this automatically (shell profile)

Showing `tait --help`:

USAGE
  _tait="${THEOREM_DIR}/bin/tait"
  if [ -x "$_tait" ]; then
    "$_tait" --help
  else
    echo "tait launcher not found at ${_tait}" >&2
    exit 1
  fi
fi
"""

LAUNCHER_CMD = """\
@echo off
rem tait — canon-kit launcher (self-contained). Generated by `tait bootstrap-files`.
rem Runs the runner script (not `python -m`), so CWD never shadows the import.
rem Prefer this install's venv interpreter (%~dp0 is the bin\\ dir); fall back to the baked
rem system python when the venv is absent or broken. tait is pure-stdlib either way.
set "TAIT_RUN=__RUN__"
set "TAIT_VENV=%~dp0..\\venv\\Scripts\\python.exe"
if exist "%TAIT_VENV%" (
  "%TAIT_VENV%" "%TAIT_RUN%" %*
) else (
  "__PYTHON__" "%TAIT_RUN%" %*
)
"""

LOADER_PS1 = """\
# tait loader — dot-sourced from your PowerShell profile.
# Generated by `tait bootstrap-files` — edit packages/bootstrap.py, not this file.
if (-not $env:THEOREM_DIR) { $env:THEOREM_DIR = '__THEOREM_DIR__' }
$taitBin = Join-Path $env:THEOREM_DIR 'bin'
if ($env:PATH -notlike "*$taitBin*") { $env:PATH = "$taitBin;$env:PATH" }

# Once-a-day, non-blocking "a newer canon is available" notice (interactive sessions
# only). Opt out with $env:THEOREM_NO_UPDATE_NOTIFIER=1. A one-line date stamp gates this
# so `tait` is spawned at most once per calendar day.
if ((-not $env:THEOREM_NO_UPDATE_NOTIFIER) -and [Environment]::UserInteractive) {
  try {
    $taitStamp = Join-Path $env:THEOREM_DIR '.update-check'
    $taitToday = (Get-Date -Format 'yyyy-MM-dd')
    $taitLast  = if (Test-Path $taitStamp) { (Get-Content -LiteralPath $taitStamp -TotalCount 1).Trim() } else { '' }
    if ($taitLast -ne $taitToday) { & tait check-updates --quiet 2>&1 | Out-Host }
  } catch { }
}
"""


# --------------------------------------------------------------------------- #
# rendering
# --------------------------------------------------------------------------- #
def runner_py() -> str:
    return RUNNER_PY


def launcher_sh(runner: Path) -> str:
    return LAUNCHER_SH.replace("__RUN__", str(runner))


def loader_sh() -> str:
    return LOADER_SH


def launcher_cmd(runner: Path, python: str) -> str:
    return LAUNCHER_CMD.replace("__RUN__", str(runner)).replace("__PYTHON__", python)


def loader_ps1(theorem_dir: Path) -> str:
    return LOADER_PS1.replace("__THEOREM_DIR__", str(theorem_dir))


# --------------------------------------------------------------------------- #
# atomic writing
# --------------------------------------------------------------------------- #
def _atomic_write(path: Path, text: str, executable: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=path.name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        if executable:
            mode = os.stat(tmp).st_mode
            os.chmod(tmp, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        os.replace(tmp, path)  # atomic
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def write_unix(theorem_dir: Path, src_dir: Path) -> list:
    runner = theorem_dir / "bin" / "_tait.py"
    launcher = theorem_dir / "bin" / "tait"
    loader = theorem_dir / "tait.sh"
    _atomic_write(runner, runner_py(), executable=True)
    _atomic_write(launcher, launcher_sh(runner), executable=True)
    _atomic_write(loader, loader_sh(), executable=True)
    return [runner, launcher, loader]


def write_windows(theorem_dir: Path, src_dir: Path, python: str) -> list:
    runner = theorem_dir / "bin" / "_tait.py"
    launcher = theorem_dir / "bin" / "tait.cmd"
    loader = theorem_dir / "tait.ps1"
    _atomic_write(runner, runner_py())
    _atomic_write(launcher, launcher_cmd(runner, python))
    _atomic_write(loader, loader_ps1(theorem_dir))
    return [runner, launcher, loader]


def write_for_platform(
    theorem_dir: Path,
    src_dir: Path,
    python: Optional[str] = None,
    platform: str = "auto",
) -> list:
    """Write the runner + launcher + loader for ``platform`` (``auto`` picks by os.name).

    ``python`` is only used to bake the Windows ``.cmd`` interpreter; the POSIX launcher
    resolves python at runtime and ignores it. Defaults to ``sys.executable``.
    """
    import sys

    theorem_dir = Path(theorem_dir)
    src_dir = Path(src_dir)
    py = python or sys.executable or "python"
    if platform == "auto":
        platform = "windows" if os.name == "nt" else "unix"
    if platform == "windows":
        return write_windows(theorem_dir, src_dir, py)
    return write_unix(theorem_dir, src_dir)
