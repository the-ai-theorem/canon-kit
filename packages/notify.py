"""Lightweight, once-a-day "a newer canon is available" check for the shell loader.

The shell loader (``tait.sh``, sourced by your profile) calls ``tait check-updates
--quiet`` at most once per calendar day. This module does the actual work:

* throttle on a single-line date stamp (``$THEOREM_DIR/.update-check``) so repeated
  shells in the same day never re-hit the network;
* resolve the latest release tag of the relevant canon(s) and compare it to what is
  installed — for the project in the current directory if there is one, otherwise for
  every canon cached in the global store;
* return short, human one-liners — and on ANY failure (offline, rate-limited, no
  project) return nothing. The check must never slow down or break shell startup.

It deliberately reuses ``release.resolve_latest_release`` (the same engine behind
``tait outdated``); the only new behaviour here is throttling and quiet degradation.
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from typing import List, Optional, Tuple

from . import common, release as release_mod
from .project import find_project
from .store import GlobalStore

# Opt out entirely (the loader checks this too, but honour it here as a backstop).
OPT_OUT_ENV = "THEOREM_NO_UPDATE_NOTIFIER"

# Network budget for the loader path: a single GitHub call, kept short so an unreachable
# API cannot stall a new shell for long. resolve_latest_release may do two calls worst case.
LOADER_TIMEOUT = 4

# Cap how many lines we ever emit, so a store with many cached canons stays quiet.
MAX_NOTICES = 3


def _today() -> str:
    return date.today().isoformat()


def read_stamp(store: GlobalStore) -> Optional[str]:
    """Return the date (YYYY-MM-DD) of the last check, or None."""
    f = store.update_check_file
    try:
        first = f.read_text(encoding="utf-8").splitlines()
    except (FileNotFoundError, OSError):
        return None
    return first[0].strip() if first else None


def write_stamp(store: GlobalStore, day: Optional[str] = None) -> None:
    """Stamp today's date so we do not re-check until tomorrow (best-effort)."""
    try:
        store.update_check_file.parent.mkdir(parents=True, exist_ok=True)
        store.update_check_file.write_text((day or _today()) + "\n", encoding="utf-8")
    except OSError:
        pass


def checked_today(store: GlobalStore) -> bool:
    return read_stamp(store) == _today()


# --------------------------------------------------------------------------- #
# target discovery
# --------------------------------------------------------------------------- #
def _project_target(cwd: Path) -> Optional[Tuple[str, str, str]]:
    """(repo_url, current_ref, label) for the project at ``cwd``, or None."""
    project = find_project(cwd)
    if project is None:
        return None
    manifest = project.manifest() or {}
    repo = manifest.get("canon_repo")
    if not repo:
        return None
    cur = manifest.get("canon_ref") or manifest.get("canon_version") or ""
    return (repo, cur, "canon")


def _global_targets(store: GlobalStore) -> List[Tuple[str, str, str]]:
    """(repo_url, newest_cached_version, label) for every cached canon with a recorded URL."""
    newest: dict = {}
    for src in store.discover_installed():
        prev = newest.get(src.repo_id)
        if prev is None or release_mod.is_newer(src.version, prev):
            newest[src.repo_id] = src.version
    targets: List[Tuple[str, str, str]] = []
    for repo_id, version in sorted(newest.items()):
        url = store.read_repo_url(repo_id)
        if url:
            targets.append((url, version, repo_id))
    return targets


# --------------------------------------------------------------------------- #
# the check
# --------------------------------------------------------------------------- #
def collect_notices(
    store: GlobalStore,
    cwd: Optional[Path] = None,
    timeout: int = LOADER_TIMEOUT,
) -> List[str]:
    """Return one-line update notices (possibly empty). Never raises."""
    cwd = Path(cwd) if cwd else Path.cwd()
    try:
        project = _project_target(cwd)
        targets = [project] if project else _global_targets(store)
    except Exception:
        return []

    notices: List[str] = []
    for repo, current, label in targets:
        if len(notices) >= MAX_NOTICES:
            break
        try:
            latest = release_mod.resolve_latest_release(repo, timeout=timeout)
        except Exception:
            latest = None
        if latest is None or not current:
            continue
        if release_mod.is_newer(latest.tag, current):
            notices.append(
                f"{label}: update available {current} → {latest.tag}  "
                f"(run: tait update --latest)"
            )
    return notices


def run_loader_check(store: GlobalStore, force: bool = False) -> List[str]:
    """Throttled check intended for the shell loader. Returns notices (never raises).

    Stamps today's date whether or not anything was found / reachable, so an offline
    day does not retry the network on every new shell.
    """
    if os.environ.get(OPT_OUT_ENV):
        return []
    if not force and checked_today(store):
        return []
    notices = collect_notices(store)
    write_stamp(store)
    return notices
