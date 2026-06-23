"""Resolve and compare the *latest release tag* of a source repo (GitHub).

This powers ``tait outdated`` and ``tait update --latest``: query the canon
repo for its newest release tag, compare it to what the project currently has
installed, and report / act on the difference.

Resolution order (all stdlib, no curl/wget):
  1. GitHub ``/releases/latest`` API  -> the maintainer-marked "latest" release.
  2. GitHub ``/tags`` API             -> newest tag by version sort (covers repos
     that publish tags but never cut a formal "Release").

``GITHUB_TOKEN`` (or ``GH_TOKEN``) is used for auth when present, to dodge the
unauthenticated rate limit.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import List, NamedTuple, Optional, Tuple

from . import common
from .source import _github_owner_name


# --------------------------------------------------------------------------- #
# version comparison
# --------------------------------------------------------------------------- #
def version_key(tag: str) -> Tuple:
    """A sortable key for a version tag.

    ``v1.2.0`` > ``v1.2.0-rc.1`` (a release outranks its own pre-releases), and a
    longer numeric series outranks a shorter prefix. Non-numeric junk degrades to a
    string compare so wildly different tag schemes still order deterministically.
    """
    s = tag.strip().lstrip("vV")
    base, sep, pre = s.partition("-")

    def nums(text: str) -> Tuple[int, ...]:
        parts = re.split(r"[.\s]+", text.strip())
        out: List[int] = []
        for p in parts:
            m = re.match(r"\d+", p)
            out.append(int(m.group()) if m else 0)
        return tuple(out)

    release = nums(base)
    # a final release (no '-suffix') sorts AFTER any pre-release of the same base
    is_release = 0 if sep else 1
    pre_key = nums(pre) if pre else ()
    return (release, is_release, pre_key, s)


def is_newer(candidate: str, current: str) -> bool:
    """True if ``candidate`` is a strictly newer version than ``current``."""
    return version_key(candidate) > version_key(current)


def normalize(tag: str) -> str:
    """Drop a single leading ``v`` for display/equality (``v1.2`` -> ``1.2``)."""
    return tag.strip().lstrip("vV")


def same_version(a: str, b: str) -> bool:
    return normalize(a) == normalize(b)


# --------------------------------------------------------------------------- #
# GitHub API
# --------------------------------------------------------------------------- #
class LatestRelease(NamedTuple):
    tag: str
    source: str  # "releases/latest" | "tags"


def _github_token() -> Optional[str]:
    return os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")


def _api_get(url: str, timeout: int = 10):
    headers = {
        "User-Agent": "canon-kit",
        "Accept": "application/vnd.github+json",
    }
    token = _github_token()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def resolve_latest_release(repo_url: str, timeout: int = 10) -> Optional[LatestRelease]:
    """Return the newest release tag for ``repo_url`` (GitHub only), or ``None``.

    ``None`` means: not a github.com repo, or the API was unreachable / returned
    nothing — callers degrade gracefully rather than failing the whole command.
    """
    owner_name = _github_owner_name(repo_url)
    if not owner_name:
        return None
    owner, name = owner_name
    api = f"https://api.github.com/repos/{owner}/{name}"

    # 1) maintainer-marked latest release
    try:
        data = _api_get(f"{api}/releases/latest", timeout=timeout)
        tag = data.get("tag_name")
        if tag:
            return LatestRelease(tag, "releases/latest")
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError):
        pass  # 404 (no releases) or transient — fall through to tags

    # 2) newest tag by version sort
    try:
        tags = _api_get(f"{api}/tags?per_page=100", timeout=timeout)
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError):
        return None
    if not isinstance(tags, list):
        return None
    names = [t.get("name") for t in tags if isinstance(t, dict) and t.get("name")]
    if not names:
        return None
    newest = max(names, key=version_key)
    return LatestRelease(newest, "tags")


_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")


def resolve_commit(repo_url: str, ref: str, timeout: int = 10) -> Optional[str]:
    """Resolve ``ref`` (tag / branch / sha) to its immutable 40-hex commit SHA.

    GitHub only. Returns ``None`` when the repo is not github.com, the ref does not
    exist, or the API is unreachable — callers degrade to a sanitized-ref cache key
    rather than failing. A ref that is already a full SHA is returned verbatim.
    """
    ref = (ref or "").strip()
    if _SHA_RE.match(ref):
        return ref.lower()
    owner_name = _github_owner_name(repo_url)
    if not owner_name:
        return None
    owner, name = owner_name
    try:
        data = _api_get(
            f"https://api.github.com/repos/{owner}/{name}/commits/{ref}", timeout=timeout
        )
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError):
        return None
    sha = data.get("sha") if isinstance(data, dict) else None
    return sha.lower() if isinstance(sha, str) and _SHA_RE.match(sha) else None
