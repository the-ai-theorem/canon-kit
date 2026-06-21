#!/usr/bin/env python3
"""Develop canon-kit in an isolated ``./sandbox`` without touching your real
``~/.theorem`` global store or polluting the system Python.

This repo *develops and ships* the tool from the same tree, so the dev loop needs
an isolated place to install + run it. ``sandbox.py`` builds a self-contained venv
under ``./sandbox/venv``, installs this package into it (editable), and points the
CLI at a throwaway global store (``./sandbox/global``) and a throwaway test project
(``./sandbox/project``). Then you ``enter`` it and run ``theorem ...`` for real.

Cross-platform (Linux/macOS/Windows), stdlib only.

    python scripts/sandbox.py setup     # create ./sandbox venv + isolated store + project
    python scripts/sandbox.py enter      # open a subshell wired to the sandbox
    python scripts/sandbox.py run -- status        # run a one-off theorem command
    python scripts/sandbox.py run -- install the-ai-theorem/canon
    python scripts/sandbox.py clean                 # delete ./sandbox
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SANDBOX = REPO / "sandbox"
VENV = SANDBOX / "venv"
GLOBAL_HOME = SANDBOX / "global"
PROJECT = SANDBOX / "project"

IS_WIN = os.name == "nt"


def _venv_bin() -> Path:
    return VENV / ("Scripts" if IS_WIN else "bin")


def _venv_python() -> Path:
    return _venv_bin() / ("python.exe" if IS_WIN else "python")


def _theorem_exe() -> Path:
    return _venv_bin() / ("theorem.exe" if IS_WIN else "theorem")


def _sandbox_env() -> dict:
    """Environment that isolates the CLI to the sandbox store + venv tools."""
    env = dict(os.environ)
    env["THEOREM_GLOBAL_HOME"] = str(GLOBAL_HOME)
    env["VIRTUAL_ENV"] = str(VENV)
    env["PATH"] = str(_venv_bin()) + os.pathsep + env.get("PATH", "")
    env.pop("PYTHONPATH", None)  # use the installed package, not the source tree
    return env


# --------------------------------------------------------------------------- #
# commands
# --------------------------------------------------------------------------- #
def cmd_setup(args: argparse.Namespace) -> int:
    if VENV.exists() and args.force:
        shutil.rmtree(VENV)
    GLOBAL_HOME.mkdir(parents=True, exist_ok=True)
    PROJECT.mkdir(parents=True, exist_ok=True)

    if not _venv_python().exists():
        print(f"[sandbox] creating venv at {VENV}")
        subprocess.run([sys.executable, "-m", "venv", str(VENV)], check=True)

    py = str(_venv_python())
    print("[sandbox] upgrading pip")
    subprocess.run([py, "-m", "pip", "install", "--quiet", "--upgrade", "pip"], check=True)
    print("[sandbox] installing canon-kit (editable) into the sandbox venv")
    subprocess.run([py, "-m", "pip", "install", "--quiet", "-e", str(REPO)], check=True)

    print("\n[sandbox] ready.")
    print(f"  venv          : {VENV}")
    print(f"  global store  : {GLOBAL_HOME}   (THEOREM_GLOBAL_HOME)")
    print(f"  test project  : {PROJECT}")
    print(f"  theorem CLI   : {_theorem_exe()}")
    print("\nNext:")
    print("  python scripts/sandbox.py enter")
    print("  python scripts/sandbox.py run -- install the-ai-theorem/canon")
    return 0


def _ensure_ready() -> None:
    if not _theorem_exe().exists():
        print("[sandbox] not set up yet — run: python scripts/sandbox.py setup", file=sys.stderr)
        raise SystemExit(1)


def cmd_run(args: argparse.Namespace) -> int:
    _ensure_ready()
    cmd = [str(_theorem_exe()), *args.args]
    return subprocess.run(cmd, cwd=str(PROJECT), env=_sandbox_env()).returncode


def cmd_enter(args: argparse.Namespace) -> int:
    _ensure_ready()
    env = _sandbox_env()
    print(f"[sandbox] entering subshell in {PROJECT}")
    print(f"[sandbox] THEOREM_GLOBAL_HOME={GLOBAL_HOME}")
    print("[sandbox] the 'theorem' / 'canon' commands are on PATH. Type 'exit' to leave.")
    if IS_WIN:
        shell = os.environ.get("COMSPEC", "cmd.exe")
        cmd = [shell]
    else:
        shell = os.environ.get("SHELL", "/bin/bash")
        cmd = [shell]
    return subprocess.run(cmd, cwd=str(PROJECT), env=env).returncode


def cmd_clean(args: argparse.Namespace) -> int:
    if SANDBOX.exists():
        for child in SANDBOX.iterdir():
            if child.name == ".gitkeep":
                continue
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()
        print(f"[sandbox] cleaned {SANDBOX} (kept .gitkeep)")
    else:
        print("[sandbox] nothing to clean")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="sandbox.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd")

    p_setup = sub.add_parser("setup", help="create ./sandbox venv + isolated store + project")
    p_setup.add_argument("--force", action="store_true", help="recreate the venv from scratch")
    sub.add_parser("enter", help="open a subshell wired to the sandbox")
    p_run = sub.add_parser("run", help="run a one-off 'theorem' command in the sandbox")
    p_run.add_argument("args", nargs=argparse.REMAINDER, help="args after '--' passed to theorem")
    sub.add_parser("clean", help="delete ./sandbox")

    args = parser.parse_args(argv)
    handlers = {
        "setup": cmd_setup, "enter": cmd_enter, "run": cmd_run, "clean": cmd_clean,
        None: lambda a: (parser.print_help() or 0),
    }
    handler = handlers.get(args.cmd)
    # strip a leading "--" left in REMAINDER
    if getattr(args, "args", None) and args.args and args.args[0] == "--":
        args.args = args.args[1:]
    return handler(args)


if __name__ == "__main__":
    sys.exit(main())
