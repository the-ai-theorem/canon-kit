"""Domain + plugin management for an installed project.

A *domain* is an optional sub-tree of the canon (``domain/<name>/``) that a project
opts into. The core build deliberately excludes ``domain/`` so domains stay opt-in;
this module copies a selected domain out of the globally-cached source ``tree/`` into
the project's ``.theorem/domains/<name>/`` (a small, real copy — no symlinks, so it
works on Windows) and records it in the manifest's ``domains`` list.

A *plugin* (currently only ``type == "domain"``) is the same content promoted to the
global plugin cache (``~/.theorem/plugins/<type>/<name>/raw``) so it can be shared
across projects, then copied into the project the same way.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from . import common
from .project import Project, find_project
from .store import GlobalStore

DOMAIN_DIRS = ("domain", "domains")


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _require_project(dest: Optional[Path]) -> Project:
    project = find_project(dest) or (Project(Path(dest)) if dest else None)
    if project is None or not project.manifest_path.exists():
        common.die("no installed project here — run 'tait install <git-url>' first")
    return project


def cached_tree(store: GlobalStore, project: Project) -> Path:
    """Locate the global ``tree/`` for the canon this project installed."""
    manifest = project.manifest() or {}
    repo_id = manifest.get("canon_repo_id")
    # The cache directory is keyed by the commit (canon_cache_key); fall back to
    # canon_commit, then the legacy canon_version, for manifests written before v3.
    key = (
        manifest.get("canon_cache_key")
        or manifest.get("canon_commit")
        or manifest.get("canon_version")
    )
    if not repo_id or not key:
        common.die("project manifest is missing canon_repo_id/canon_cache_key")
    tree = store.source_dir(repo_id, key) / "tree"
    if not tree.is_dir():
        common.die(
            f"cached source tree not found for {repo_id}@{key} "
            f"(run 'tait update' to re-fetch)"
        )
    return tree


def domain_subdir(tree: Path) -> Optional[str]:
    for name in DOMAIN_DIRS:
        if (tree / name).is_dir():
            return name
    return None


def available_domains(tree: Path) -> List[str]:
    sub = domain_subdir(tree)
    if not sub:
        return []
    return sorted(p.name for p in (tree / sub).iterdir() if p.is_dir())


def installed_domains(project: Project) -> List[str]:
    manifest = project.manifest() or {}
    recorded = manifest.get("domains") or []
    if recorded:
        return sorted(recorded)
    dom_dir = project.theorem_dir / "domains"
    if dom_dir.is_dir():
        return sorted(p.name for p in dom_dir.iterdir() if p.is_dir())
    return []


def _set_manifest_domains(project: Project, names: List[str]) -> None:
    manifest = project.manifest() or {}
    manifest["domains"] = sorted(set(names))
    manifest["installed_at"] = common.now_iso()
    common.write_json(project.manifest_path, manifest)


def _copy_into_project(src: Path, project: Project, name: str) -> Path:
    import shutil

    dst = project.theorem_dir / "domains" / name
    if dst.exists():
        shutil.rmtree(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dst)
    return dst


# --------------------------------------------------------------------------- #
# domain commands
# --------------------------------------------------------------------------- #
def domain_list(store: GlobalStore, dest: Optional[Path] = None) -> dict:
    project = _require_project(dest)
    tree = cached_tree(store, project)
    installed = installed_domains(project)
    available = available_domains(tree)
    print("installed:")
    for name in installed:
        print(f"  - {name}")
    if not installed:
        print("  (none)")
    print("available (from canon):")
    for name in available:
        print(f"  - {name}")
    if not available:
        print("  (canon has no domain directory)")
    return {"installed": installed, "available": available}


def domain_add(store: GlobalStore, name: str, dest: Optional[Path] = None) -> dict:
    if not name:
        common.die("usage: tait domain add <name>")
    project = _require_project(dest)
    tree = cached_tree(store, project)
    sub = domain_subdir(tree)
    if not sub:
        common.die("canon has no domain directory")
    src = tree / sub / name
    if not src.is_dir():
        common.die(f"domain '{name}' not found in canon ({sub}/)")
    _copy_into_project(src, project, name)
    _set_manifest_domains(project, installed_domains(project) + [name])
    common.log(f"domain '{name}' installed into .theorem/domains/")
    return {"name": name}


def domain_remove(name: str, dest: Optional[Path] = None) -> dict:
    if not name:
        common.die("usage: tait domain remove <name>")
    project = _require_project(dest)
    dst = project.theorem_dir / "domains" / name
    if not dst.is_dir():
        common.die(f"domain '{name}' is not installed")
    import shutil

    shutil.rmtree(dst)
    _set_manifest_domains(
        project, [d for d in installed_domains(project) if d != name]
    )
    common.log(f"domain '{name}' removed")
    return {"name": name}


# --------------------------------------------------------------------------- #
# plugin commands (type:name; currently only type == "domain")
# --------------------------------------------------------------------------- #
def _split_spec(spec: str) -> tuple:
    if ":" not in spec:
        common.die(f"invalid spec '{spec}' — use type:name")
    ptype, _, pname = spec.partition(":")
    if not ptype or not pname:
        common.die(f"invalid spec '{spec}' — use type:name")
    return ptype, pname


def plugin_list(store: GlobalStore, ptype: Optional[str] = None) -> dict:
    base = store.plugins_root
    found: dict = {}
    if not base.is_dir():
        print("  (no plugins installed)")
        return found
    types = [ptype] if ptype else sorted(p.name for p in base.iterdir() if p.is_dir())
    for t in types:
        tdir = base / t
        if not tdir.is_dir():
            continue
        names = sorted(p.name for p in tdir.iterdir() if (p / "raw").is_dir())
        found[t] = names
        for n in names:
            print(f"  {t}:{n}")
    if not found:
        print("  (no plugins installed)")
    return found


def plugin_add(store: GlobalStore, spec: str, dest: Optional[Path] = None) -> dict:
    import shutil

    ptype, pname = _split_spec(spec)
    if ptype != "domain":
        common.die(f"unknown plugin type '{ptype}' (only 'domain' is supported)")
    project = _require_project(dest)
    tree = cached_tree(store, project)
    sub = domain_subdir(tree)
    if not sub:
        common.die("canon has no domain directory")
    src = tree / sub / pname
    if not src.is_dir():
        common.die(f"domain '{pname}' not found in canon ({sub}/)")

    cache = store.plugins_root / ptype / pname / "raw"
    if not cache.is_dir():
        cache.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, cache)
        common.log(f"plugin {spec} cached at {cache.parent}")
    else:
        common.log(f"plugin {spec} already in global cache")

    _copy_into_project(cache, project, pname)
    _set_manifest_domains(project, installed_domains(project) + [pname])
    common.log(f"plugin {spec} linked into .theorem/domains/")
    return {"type": ptype, "name": pname}


def plugin_remove(spec: str, dest: Optional[Path] = None) -> dict:
    ptype, pname = _split_spec(spec)
    return domain_remove(pname, dest=dest)
