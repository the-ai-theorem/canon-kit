"""``tait sandbox`` — a throwaway ``./sandbox`` for trying canon-kit safely.

Everything lives under ``./sandbox`` (relative to the current directory) and uses an
isolated global store at ``./sandbox/store``, so nothing touches your real
``~/.theorem`` or any surrounding project:

    ./sandbox/
      .theorem/        # the sandbox project (manifest, config, domains)
      store/           # isolated global store (cached canon tree + built core)

Commands:
  init      install a canon's content into ``./sandbox/.theorem``
  selftest  fresh, offline end-to-end check: install a generated canon + verify the build
  clear     remove ``./sandbox``
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path
from typing import List, Optional, Tuple

from . import common, installer
from .project import Project, find_project
from .store import GlobalStore

SANDBOX_NAME = "sandbox"


def _sandbox_dir(root: Optional[Path]) -> Path:
    return (Path(root) if root else Path.cwd()) / SANDBOX_NAME


def _store_for(sandbox: Path) -> GlobalStore:
    return GlobalStore(home=sandbox / "store")


def _wipe(sandbox: Path) -> None:
    """Remove everything under ``sandbox`` except a tracked ``.gitkeep``."""
    if not sandbox.exists():
        return
    for child in sandbox.iterdir():
        if child.name == ".gitkeep":
            continue
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()


# --------------------------------------------------------------------------- #
# init
# --------------------------------------------------------------------------- #
def init(
    url: str = "the-ai-theorem/canon",
    ref: Optional[str] = None,
    local: Optional[str] = None,
    root: Optional[Path] = None,
) -> dict:
    """Install ``url`` (or a ``--local`` tree) into ``./sandbox/.theorem``."""
    sandbox = _sandbox_dir(root)
    store = _store_for(sandbox)
    res = installer.install(store, url=url, ref=ref, dest=sandbox, local=local)
    common.log(f"sandbox ready: {sandbox / '.theorem'}  ({res['repo_id']}@{res['version']})")
    common.log(f"  store : {store.home}")
    common.log(f"  try   : (cd {sandbox} && tait status)")
    return res


# --------------------------------------------------------------------------- #
# selftest
# --------------------------------------------------------------------------- #
_MIN_CANON = {
    "theorem-config.md": (
        "---\ntitle: Theorem Config\ndescription: selftest canon config\n---\n\n"
        "# Theorem Config\n\n```yaml\nprimary: en-US\n```\n"
    ),
    "templates/AGENTS.template.md": (
        "---\ntitle: AGENTS template\ndescription: selftest template\n---\n\n# AGENTS\n"
    ),
    "knowledge/K00-architecture.md": (
        "---\ntitle: Architecture\ndescription: selftest knowledge\n---\n\n# Architecture\n"
    ),
    "glossary/_INDEX.md": (
        "---\ntitle: Glossary\ndescription: selftest glossary\n---\n\n# Glossary\n"
    ),
}


def _write_min_canon(dst: Path) -> None:
    for rel, body in _MIN_CANON.items():
        path = dst / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")


def selftest(root: Optional[Path] = None) -> int:
    """Fresh install of a generated canon into ``./sandbox`` + verify the build.

    Fully offline and deterministic: no network, no test fixtures. Returns 0 on PASS.
    """
    sandbox = _sandbox_dir(root)
    _wipe(sandbox)  # fresh, but keep a tracked .gitkeep
    store = _store_for(sandbox)

    checks: List[Tuple[str, bool]] = []

    def check(label: str, ok: bool) -> None:
        checks.append((label, ok))
        print(f"  {'ok  ' if ok else 'FAIL'} {label}", file=sys.stderr)

    common.log("sandbox selftest: fresh install of a generated canon")
    with tempfile.TemporaryDirectory() as tmp:
        canon = Path(tmp) / "canon"
        _write_min_canon(canon)
        installer.install(store, url="local/selftest-canon", local=str(canon), dest=sandbox)

    project = Project(sandbox)
    manifest = project.manifest() or {}
    core = Path(manifest.get("core_path", ""))

    check("project manifest written", project.manifest_path.exists())
    check("manifest records canon_version", bool(manifest.get("canon_version")))
    check("core.compact.md built", (core / "core.compact.md").is_file())

    index = core / "index.json"
    docs = common.read_json(index, []) if index.is_file() else []
    check("index.json lists 4 docs", isinstance(docs, list) and len(docs) == 4)

    compact_ok = False
    if (core / "core.compact.md").is_file():
        text = (core / "core.compact.md").read_text(encoding="utf-8", errors="replace")
        compact_ok = "primary: en-US" in text  # yaml hoisted from theorem-config.md
    check("compact hoists yaml settings", compact_ok)

    check("project re-discoverable", find_project(sandbox) is not None)

    passed = all(ok for _, ok in checks)
    if passed:
        common.log(f"sandbox selftest: PASS ({len(checks)} checks) — {sandbox}")
        return 0
    common.err(f"sandbox selftest: FAIL ({sum(1 for _, ok in checks if not ok)} failing)")
    return 1


# --------------------------------------------------------------------------- #
# clear
# --------------------------------------------------------------------------- #
def clear(root: Optional[Path] = None) -> int:
    sandbox = _sandbox_dir(root)
    if sandbox.exists() and any(c.name != ".gitkeep" for c in sandbox.iterdir()):
        _wipe(sandbox)
        common.log(f"cleared {sandbox} (kept .gitkeep)")
    else:
        common.log(f"nothing to clear ({sandbox})")
    return 0
