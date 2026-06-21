"""The lightweight per-project ``.theorem/`` template.

A project does NOT copy the canon content; it stores a small manifest that points at a
source cached in the global store, plus project-local config/memory and the generated
vendor agent-rules. The heavy content is resolved from ``~/.theorem`` at runtime, which
avoids per-project copies and symlinks (the latter are unreliable on Windows).
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from . import common
from .store import global_home


class Project:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    @property
    def theorem_dir(self) -> Path:
        return self.root / ".theorem"

    @property
    def manifest_path(self) -> Path:
        return self.theorem_dir / "manifest.json"

    @property
    def config_path(self) -> Path:
        return self.theorem_dir / "config.json"

    @property
    def memory_dir(self) -> Path:
        return self.theorem_dir / "memory"

    def exists(self) -> bool:
        return self.theorem_dir.is_dir()

    def manifest(self) -> Optional[dict]:
        return common.read_json(self.manifest_path, None)


def find_project(start: Optional[Path] = None) -> Optional[Project]:
    """Walk up from ``start`` (default: cwd) to the first directory holding ``.theorem/``.

    The global store (``~/.theorem``) is skipped so that running from anywhere inside the
    home directory is not mistaken for a project.
    """
    current = (Path(start) if start else Path.cwd()).resolve()
    # Never treat a global store as a project: the configured global home, and the
    # conventional ~/.theorem location, are both excluded from the upward search.
    skip = {global_home().resolve(), (Path.home() / ".theorem").resolve()}
    for directory in (current, *current.parents):
        candidate = directory / ".theorem"
        if candidate.is_dir() and candidate.resolve() not in skip:
            return Project(directory)
    return None
