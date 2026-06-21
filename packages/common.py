"""Shared, dependency-free helpers for the canon-kit CLI.

Everything here uses only the Python standard library so the tool runs on any
Python 3.9+ interpreter (Linux/macOS/Windows) without ``pip`` resolving anything.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List, Optional, Sequence

PROG = "theorem"


# --------------------------------------------------------------------------- #
# logging
# --------------------------------------------------------------------------- #
def log(msg: str) -> None:
    print(f"[{PROG}] {msg}", file=sys.stderr)


def warn(msg: str) -> None:
    print(f"[{PROG}] warning: {msg}", file=sys.stderr)


def err(msg: str) -> None:
    print(f"[{PROG}] error: {msg}", file=sys.stderr)


class TheoremError(Exception):
    """An expected, user-facing failure. ``main`` maps it to a clean exit code."""


def die(msg: str) -> "Any":  # returns NoReturn at runtime
    raise TheoremError(msg)


# --------------------------------------------------------------------------- #
# misc
# --------------------------------------------------------------------------- #
def now_iso() -> str:
    """ISO-8601 UTC timestamp, e.g. ``2026-06-15T04:05:06Z``."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def have(cmd: str) -> bool:
    """True if ``cmd`` is found on PATH (cross-platform via shutil.which)."""
    return shutil.which(cmd) is not None


def run(
    cmd: Sequence[str],
    cwd: Optional[Path] = None,
    check: bool = True,
    capture: bool = False,
) -> subprocess.CompletedProcess:
    """Run a subprocess with ``shell=False`` (safe, cross-platform)."""
    return subprocess.run(
        list(cmd),
        cwd=str(cwd) if cwd else None,
        check=check,
        text=True,
        capture_output=capture,
    )


# --------------------------------------------------------------------------- #
# JSON
# --------------------------------------------------------------------------- #
def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except (json.JSONDecodeError, UnicodeDecodeError):
        return default


def write_json(path: Path, data: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


# --------------------------------------------------------------------------- #
# hashing
# --------------------------------------------------------------------------- #
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------- #
# download + extract (used by the source fetcher in later phases)
# --------------------------------------------------------------------------- #
def download(url: str, out: Path, timeout: int = 30) -> None:
    """Download ``url`` to ``out`` using urllib (no curl/wget dependency)."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "canon-kit"})
    with urllib.request.urlopen(req, timeout=timeout) as resp, open(out, "wb") as f:
        shutil.copyfileobj(resp, f)


def _extractall_safe(tf: tarfile.TarFile, dest: Path) -> None:
    """Extract guarding against path traversal; use the 'data' filter when available."""
    dest = dest.resolve()
    if hasattr(tarfile, "data_filter"):  # Python 3.12+
        tf.extractall(dest, filter="data")
        return
    for member in tf.getmembers():
        target = (dest / member.name).resolve()
        if not str(target).startswith(str(dest)):
            raise TheoremError(f"unsafe path in archive: {member.name}")
    tf.extractall(dest)


def extract_tar(tarball: Path, dest: Path, strip: int = 1) -> None:
    """Extract a ``.tar.gz`` into ``dest``.

    ``strip=1`` drops the single top-level directory that GitHub source tarballs add
    (e.g. ``canon-<sha>/``), leaving the tree directly under ``dest`` — mirroring the
    Bash installer's ``tar --strip-components=1`` behaviour.
    """
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        with tarfile.open(tarball, "r:gz") as tf:
            _extractall_safe(tf, tmp_path)
        roots: List[Path] = list(tmp_path.iterdir())
        if strip == 1 and len(roots) == 1 and roots[0].is_dir():
            source = roots[0]
        else:
            source = tmp_path
        for item in source.iterdir():
            target = dest / item.name
            if target.is_dir():
                shutil.rmtree(target)
            elif target.exists():
                target.unlink()
            shutil.move(str(item), str(target))


# --------------------------------------------------------------------------- #
# env
# --------------------------------------------------------------------------- #
def env_path(name: str) -> Optional[Path]:
    value = os.environ.get(name)
    return Path(value).expanduser() if value else None
