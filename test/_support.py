"""Shared helpers for the canon-kit test suite (stdlib ``unittest`` only).

Every test module starts with the same path-fix header so it runs both ways — directly
(``python3 test/test_x.py``) and via discovery (``python3 -m unittest discover -s test``)::

    import os as _os, sys as _sys
    _sys.path[:0] = [p for p in (
        _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),  # repo root
        _os.path.dirname(_os.path.abspath(__file__)),                    # this test dir
    ) if p not in _sys.path]
    from _support import ...

The header (not a separate import) is what guarantees both ``import packages`` and
``from _support import ...`` resolve, regardless of how the suite is launched.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

# Belt-and-suspenders: ensure the repo root + this dir are importable even if _support
# happens to be imported before a test header runs.
_HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = Path(_HERE).parent
for _p in (str(REPO_ROOT), _HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def make_canon_source(root: Path) -> Path:
    """Write a minimal canon-shaped source tree under ``root`` and return it.

    Mirrors the layout ``source.build_core`` expects (templates/, knowledge/, glossary/,
    theorem-config.md), with enough content that the core build counts a few docs.
    """
    root = Path(root)
    (root / "templates").mkdir(parents=True, exist_ok=True)
    (root / "knowledge").mkdir(parents=True, exist_ok=True)
    (root / "glossary").mkdir(parents=True, exist_ok=True)
    (root / "templates" / "AGENTS.md").write_text(
        "---\ntitle: Agents\ndescription: the rules file\n---\n\n# Agents\n\nbody\n",
        encoding="utf-8",
    )
    (root / "knowledge" / "K01-intro.md").write_text("# K01\n\n```yaml\nkey: value\n```\n", encoding="utf-8")
    (root / "glossary" / "_INDEX.md").write_text("# Glossary\n\n- term\n", encoding="utf-8")
    (root / "theorem-config.md").write_text("# Config\n\n```yaml\nlang: en\n```\n", encoding="utf-8")
    return root


class TempCase(unittest.TestCase):
    """A TestCase with a per-test temp dir and an isolated ``$THEOREM_GLOBAL_HOME``."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="canon-kit-test-")
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        # Never touch the developer's real ~/.theorem during tests.
        self._prev_home = os.environ.get("THEOREM_GLOBAL_HOME")
        os.environ["THEOREM_GLOBAL_HOME"] = str(self.tmp / "global")
        self.addCleanup(self._restore_home)

    def _restore_home(self) -> None:
        if self._prev_home is None:
            os.environ.pop("THEOREM_GLOBAL_HOME", None)
        else:
            os.environ["THEOREM_GLOBAL_HOME"] = self._prev_home
