"""High-level install / update / remove orchestration.

These tie together the global store (``store.py``), the fetch+build pipeline
(``source.py``), and the lightweight per-project manifest (``project.py``):

* ``install``  — cache a source in ``~/.theorem/canon/<repo-id>/<version>`` and record it
                 as the active canon for a project (writes ``.theorem/manifest.json``).
* ``update``   — re-fetch + rebuild the project's canon (optionally at a new ref).
* ``remove``   — drop the project association, and/or purge a cached version globally.

The project never copies the heavy ``core`` — its manifest stores ``core_path`` pointing
into the global cache, so agents resolve the content at runtime (no symlinks; works on
Windows).
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Optional

from . import __version__, common, release as release_mod, source as source_mod
from .project import Project, find_project
from .store import GlobalStore, repo_id_from_url

MANIFEST_SCHEMA = "theorem-manifest/v3"


# --------------------------------------------------------------------------- #
# manifest
# --------------------------------------------------------------------------- #
def write_project_manifest(
    project: Project,
    *,
    repo: str,
    repo_id: str,
    version: str,
    ref: str,
    source: str,
    global_home: Path,
    core_path: Path,
    commit: Optional[str] = None,
    cache_key: Optional[str] = None,
    domains: Optional[list] = None,
) -> None:
    project.theorem_dir.mkdir(parents=True, exist_ok=True)
    common.write_json(
        project.manifest_path,
        {
            "schema": MANIFEST_SCHEMA,
            "kit_version": __version__,
            "canon_repo": repo,
            "canon_repo_id": repo_id,
            "canon_version": version,
            "canon_ref": ref,
            "canon_commit": commit,
            # The directory key under ~/.theorem/canon/<repo-id>/<cache_key>/ — the commit
            # when known, else a sanitized ref. Consumers (domains) locate the cache by this.
            "canon_cache_key": cache_key or commit or version,
            "canon_source": source,
            "global_home": str(global_home),
            "core_path": str(core_path),
            "installed_at": common.now_iso(),
            "domains": domains or [],
        },
    )


# --------------------------------------------------------------------------- #
# install
# --------------------------------------------------------------------------- #
def install(
    store: GlobalStore,
    url: str,
    ref: Optional[str] = None,
    dest: Optional[Path] = None,
    local: Optional[str] = None,
    force: bool = False,
) -> dict:
    store.ensure()
    dest_root = Path(dest) if dest else Path.cwd()
    url = source_mod.normalize_repo_url(url)
    repo_id = repo_id_from_url(url)

    explicit_ref = ref is not None
    if explicit_ref:
        resolved_ref = ref
    elif local:
        # installing from a local tree: there is no remote release to resolve
        resolved_ref = "main"
    else:
        # default: pin to the source's latest release tag (never a moving branch)
        latest = release_mod.resolve_latest_release(url)
        if latest is None:
            common.die(
                f"could not resolve a latest release tag for {url} — "
                "pass --ref <tag|branch> to choose a version explicitly "
                "(set GITHUB_TOKEN if you are being rate-limited)"
            )
        common.log(f"latest release tag: {latest.tag} (via {latest.source})")
        resolved_ref = latest.tag
        explicit_ref = True  # check out this exact tag; no branch fallback

    # ``version`` is the human display label (and the fallback cache key). The cache is
    # keyed by the immutable commit when we can resolve it, so a moved tag/branch never
    # silently reuses stale content (idempotency).
    version = source_mod.sanitize_version(resolved_ref)

    # Cheap up-front commit resolution (GitHub API) so an already-cached commit can be
    # reused WITHOUT a full re-fetch. Degrades to None (offline / non-github / local).
    prelim_commit: Optional[str] = None
    if not local:
        try:
            prelim_commit = release_mod.resolve_commit(url, resolved_ref)
        except Exception:  # noqa: BLE001 - resolution is best-effort
            prelim_commit = None

    cache_key = prelim_commit or version
    resolved_commit = prelim_commit
    target = store.source_dir(repo_id, cache_key)
    source_desc = f"cached:{target}"

    cached = (target / "core" / "index.json").exists()
    if cached and not force and not local:
        common.log(f"{repo_id}@{cache_key} already cached — relinking project")
        meta = store.read_source_meta(repo_id, cache_key) or {}
        resolved_ref = meta.get("resolved_ref") or _manifest_ref(target, resolved_ref)
        resolved_commit = meta.get("resolved_commit") or resolved_commit
        version = meta.get("version") or version
    else:
        with tempfile.TemporaryDirectory() as tmp:
            tree, source_desc, resolved_ref = source_mod.fetch_source(
                url, resolved_ref, Path(tmp), local=local, explicit_ref=explicit_ref
            )
            version = source_mod.sanitize_version(resolved_ref)
            # Prefer the exact commit the tree is checked out at; fall back to the API
            # pre-resolution, then to the sanitized ref when no commit is knowable.
            resolved_commit = source_mod.commit_from_tree(tree) or prelim_commit
            cache_key = resolved_commit or version
            target = store.source_dir(repo_id, cache_key)

            source_mod.build_core(tree, target / "core", resolved_ref, source_desc)

            tree_dst = target / "tree"
            if tree_dst.exists():
                shutil.rmtree(tree_dst)
            shutil.copytree(tree, tree_dst, ignore=shutil.ignore_patterns(".git"))

            store.write_source_meta(
                repo_id,
                cache_key,
                {
                    "repo": url,
                    "repo_id": repo_id,
                    "requested_ref": ref,
                    "resolved_ref": resolved_ref,
                    "resolved_commit": resolved_commit,
                    "version": version,
                    "cache_key": cache_key,
                    "source": source_desc,
                    "built_at": common.now_iso(),
                },
            )

        store.write_last_installed(f"{repo_id}@{cache_key}")
        common.log(f"cached {repo_id}@{version} ({cache_key}) at {target}")

    core_path = target / "core"
    project = Project(dest_root)
    write_project_manifest(
        project,
        repo=url,
        repo_id=repo_id,
        version=version,
        ref=resolved_ref,
        source=source_desc,
        global_home=store.home,
        core_path=core_path,
        commit=resolved_commit,
        cache_key=cache_key,
    )
    common.log(f"project linked: {project.manifest_path}")

    # Record the original repo URL so a project-less global update check can resolve it.
    store.write_repo_url(repo_id, url)

    return {
        "repo_id": repo_id,
        "version": version,
        "commit": resolved_commit,
        "cache_key": cache_key,
        "ref": resolved_ref,
        "core_path": core_path,
        "project": project.theorem_dir,
    }


def _manifest_ref(target: Path, default: str) -> str:
    """Best-effort recovery of the original ref from a cached source's compact bundle."""
    compact = target / "core" / "core.compact.md"
    if compact.exists():
        for line in compact.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("<!-- canon-ref:"):
                return line.removeprefix("<!-- canon-ref:").removesuffix("-->").strip()
    return default


# --------------------------------------------------------------------------- #
# update
# --------------------------------------------------------------------------- #
def update(
    store: GlobalStore,
    dest: Optional[Path] = None,
    ref: Optional[str] = None,
    local: Optional[str] = None,
) -> dict:
    project = find_project(dest) or (Project(Path(dest)) if dest else find_project())
    if project is None or not project.manifest_path.exists():
        common.die("no project found here — run 'tait install <git-url>' first")

    manifest = project.manifest() or {}
    repo = manifest.get("canon_repo")
    if not repo:
        common.die("project manifest has no canon_repo — re-run 'tait install'")

    new_ref = ref or manifest.get("canon_ref") or "main"
    common.log(f"updating {manifest.get('canon_repo_id')} -> ref '{new_ref}'")
    # force=True so a moving branch is always refreshed
    return install(store, url=repo, ref=new_ref, dest=project.root, local=local, force=True)


# --------------------------------------------------------------------------- #
# remove
# --------------------------------------------------------------------------- #
def remove(
    store: GlobalStore,
    target: Optional[str] = None,
    global_: bool = False,
    dest: Optional[Path] = None,
    all_: bool = False,
) -> dict:
    result = {"project_removed": False, "global_removed": []}

    if global_:
        if not target:
            common.die("'remove --global' needs a target: <repo-id>[@<version>]")
        repo_id, _, version = target.partition("@")
        if version:
            d = store.source_dir(repo_id, version)
            if not d.is_dir():
                common.die(f"not cached: {repo_id}@{version}")
            shutil.rmtree(d)
            result["global_removed"].append(f"{repo_id}@{version}")
            # prune empty repo dir
            parent = d.parent
            if parent.is_dir() and not any(parent.iterdir()):
                parent.rmdir()
        else:
            d = store.canon_root / repo_id
            if not d.is_dir():
                common.die(f"not cached: {repo_id}")
            shutil.rmtree(d)
            result["global_removed"].append(repo_id)
        common.log(f"removed from global cache: {', '.join(result['global_removed'])}")
        return result

    project = find_project(dest) or (Project(Path(dest)) if dest else find_project())
    if project is None or not project.theorem_dir.is_dir():
        common.die("no project found here to remove (use --global to purge the cache)")

    if all_:
        shutil.rmtree(project.theorem_dir)
        common.log(f"removed project {project.theorem_dir}")
    else:
        if project.manifest_path.exists():
            project.manifest_path.unlink()
        common.log(f"removed canon association from {project.theorem_dir} (kept config/memory)")
    result["project_removed"] = True
    return result
