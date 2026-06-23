"""The global ``~/.theorem`` store: installed canon sources, plugins, memory, config.

Layout (decided for the rewrite)::

    ~/.theorem/
      canon/<repo-id>/<version>/        # installed source content ("canon")
        tree/                           # raw repo content, verbatim
        core/                           # AI-optimized build (index.json, core.compact.md)
      canon/last-installed              # text: most recently installed "<repo-id>@<version>"
      plugins/<type>/<name>/            # cached plugins / domains
      memory/                           # long-term lessons (global store cache)
      config.json                       # global defaults
      bin/                              # (optional) launcher location

``discover_installed`` also tolerates the legacy Bash layout (``canon/<version>/``).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import List, NamedTuple, Optional

from . import common

GLOBAL_HOME_ENV = "THEOREM_GLOBAL_HOME"


class InstalledSource(NamedTuple):
    repo_id: str
    version: str  # cache key: the immutable commit SHA, or a sanitized-ref fallback
    path: Path
    ref: Optional[str] = None  # human ref (tag/branch) from source.json, when recorded


def global_home() -> Path:
    """Resolve the global home: ``$THEOREM_GLOBAL_HOME`` or ``~/.theorem``."""
    env = common.env_path(GLOBAL_HOME_ENV)
    return env if env else (Path.home() / ".theorem")


def repo_id_from_url(url: str) -> str:
    """Derive a stable, filesystem-safe id (``owner-name``) from a git URL or slug.

    Examples::

        https://github.com/the-ai-theorem/canon.git -> the-ai-theorem-canon
        git@github.com:acme/Repo.git                 -> acme-repo
        acme/widgets                                 -> acme-widgets
    """
    s = url.strip()
    s = re.sub(r"\.git/?$", "", s)          # drop trailing .git
    s = re.sub(r"^[A-Za-z][A-Za-z0-9+.-]*://", "", s)  # drop scheme
    s = re.sub(r"^[^@/]+@", "", s)          # drop user@ (scp-like)
    s = s.replace(":", "/")                 # host:owner/name -> host/owner/name
    parts = [p for p in s.split("/") if p]
    if len(parts) >= 2:
        owner, name = parts[-2], parts[-1]
    elif parts:
        owner, name = "local", parts[-1]
    else:
        owner, name = "local", "repo"
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", f"{owner}-{name}").strip("-").lower()
    return slug or "repo"


class GlobalStore:
    def __init__(self, home: Optional[Path] = None) -> None:
        self.home = Path(home) if home else global_home()

    @property
    def canon_root(self) -> Path:
        return self.home / "canon"

    @property
    def plugins_root(self) -> Path:
        return self.home / "plugins"

    @property
    def memory_dir(self) -> Path:
        return self.home / "memory"

    @property
    def bin_dir(self) -> Path:
        return self.home / "bin"

    @property
    def config_path(self) -> Path:
        return self.home / "config.json"

    @property
    def update_check_file(self) -> Path:
        """Stamp recording the date of the last loader update-check (one line: YYYY-MM-DD)."""
        return self.home / ".update-check"

    def ensure(self) -> None:
        for d in (self.canon_root, self.plugins_root, self.memory_dir, self.bin_dir):
            d.mkdir(parents=True, exist_ok=True)

    def source_dir(self, repo_id: str, version: str) -> Path:
        return self.canon_root / repo_id / version

    # -- per-cache-entry source metadata (source.json) -------------------------
    # Records how a cached entry was resolved: requested ref -> resolved ref -> commit.
    # This is the authoritative ref<->commit record (replacing the old "read the ref out
    # of the compact bundle comment" hack) and lets `list`/`status` show a human ref
    # even though the cache directory is keyed by an opaque commit SHA.
    def source_meta_path(self, repo_id: str, key: str) -> Path:
        return self.source_dir(repo_id, key) / "source.json"

    def read_source_meta(self, repo_id: str, key: str) -> Optional[dict]:
        return common.read_json(self.source_meta_path(repo_id, key), default=None)

    def write_source_meta(self, repo_id: str, key: str, meta: dict) -> None:
        common.write_json(self.source_meta_path(repo_id, key), meta)

    # -- last-installed pointer ------------------------------------------------
    def _last_installed_file(self) -> Path:
        return self.canon_root / "last-installed"

    def read_last_installed(self) -> Optional[str]:
        f = self._last_installed_file()
        if f.exists():
            return f.read_text(encoding="utf-8").strip() or None
        return None

    def write_last_installed(self, value: str) -> None:
        self.canon_root.mkdir(parents=True, exist_ok=True)
        self._last_installed_file().write_text(value + "\n", encoding="utf-8")

    # -- canon repo url marker -------------------------------------------------
    # The cached source dir is keyed by a filesystem slug (``owner-name``) that loses the
    # original URL. We record the URL alongside it so a project-less, global update check
    # (run from a shell with no .theorem/ in cwd) can still resolve each canon's latest tag.
    def _repo_url_file(self, repo_id: str) -> Path:
        return self.canon_root / repo_id / "repo.url"

    def read_repo_url(self, repo_id: str) -> Optional[str]:
        f = self._repo_url_file(repo_id)
        if f.exists():
            return f.read_text(encoding="utf-8").strip() or None
        return None

    def write_repo_url(self, repo_id: str, url: str) -> None:
        f = self._repo_url_file(repo_id)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(url.strip() + "\n", encoding="utf-8")

    # -- discovery -------------------------------------------------------------
    def discover_installed(self) -> List[InstalledSource]:
        """List cached sources by finding ``core/index.json`` markers.

        Works for the new ``<repo-id>/<version>/`` layout and the legacy flat
        ``<version>/`` layout produced by the original Bash installer.
        """
        results: List[InstalledSource] = []
        root = self.canon_root
        if not root.is_dir():
            return results
        for index in sorted(root.glob("**/core/index.json")):
            version_dir = index.parent.parent
            try:
                rel = version_dir.relative_to(root)
            except ValueError:
                continue
            parts = rel.parts
            if len(parts) >= 2:
                repo_id, version = "/".join(parts[:-1]), parts[-1]
            elif len(parts) == 1:
                repo_id, version = "(legacy)", parts[0]
            else:
                continue
            meta = common.read_json(version_dir / "source.json", default=None)
            ref = meta.get("resolved_ref") if isinstance(meta, dict) else None
            results.append(InstalledSource(repo_id, version, version_dir, ref))
        return results
