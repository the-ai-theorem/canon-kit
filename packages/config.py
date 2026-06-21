"""Kit-owned settings, stored as a flat JSON map of dotted keys.

This mirrors the original Bash ``config.json`` shape (``"language.primary": "ko-KR"``)
so global and project configs stay interchangeable across the two implementations.
A global config lives at ``~/.theorem/config.json``; a project config at
``<project>/.theorem/config.json``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from . import common

SCHEMA = "theorem-kit-config/v1"

DEFAULTS: Dict[str, Any] = {
    "language.primary": "en-US",
    "language.docs": "en-US",
    "language.fallback": "en-US",
    "translate.enabled": False,
    "translate.target": "en",
    "translate.backend": "claude-haiku",
    "translate.cache": True,
    "agents.docs_fetch": True,
    "agents.docs_max_bytes": 8000,
    "memory.enabled": False,
    "memory.backend": "local",
    "memory.prefix": "memory",
    "memory.namespace": "default",
    "memory.branch": "main",
    "memory.autosync": True,
}


class Config:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def load(self) -> Dict[str, Any]:
        data = common.read_json(self.path, {}) or {}
        return data if isinstance(data, dict) else {}

    def get(self, key: str, default: Any = None) -> Any:
        return self.load().get(key, default)

    def set(self, key: str, value: Any) -> None:
        data = self.load()
        merged: Dict[str, Any] = {"schema": data.get("schema", SCHEMA)}
        for k, v in data.items():
            if k != "schema":
                merged[k] = v
        merged[key] = value
        common.write_json(self.path, merged)

    def dump(self) -> Dict[str, Any]:
        return {k: v for k, v in self.load().items() if k != "schema"}

    def init_defaults(self) -> None:
        if self.path.exists():
            return
        common.write_json(self.path, {"schema": SCHEMA, **DEFAULTS})


def find_project_config(start: Optional[Path] = None) -> Optional[Config]:
    """Return the nearest project ``.theorem/config.json`` walking up from ``start``."""
    from .project import find_project

    project = find_project(start)
    return Config(project.config_path) if project else None
