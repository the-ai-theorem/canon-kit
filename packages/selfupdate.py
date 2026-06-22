"""Self-contained, reinstall-free ``tait self-update`` (no uv / pipx / pip).

Refreshes the installed kit source under ``$THEOREM_DIR/src`` from the latest canon-kit
release tarball and regenerates the on-disk launcher + loader from the NEW code (via
``bootstrap-files``), so loader/launcher changes ship without re-running install.sh.

Robustness (per the updater design review):
* **Locate by code, not env** — the install is derived from the running module path
  (:func:`bootstrap.installed_paths`), never the ambient ``$THEOREM_DIR``.
* **Stage → validate → activate → rollback** — the new source is built in a staging dir
  and boot-checked (``python -m packages version``) BEFORE it goes live.
* **Windowless activation on POSIX** — ``src`` is flipped to a fresh versioned dir via an
  atomic symlink swap (``os.replace`` of a symlink), so ``src`` is never missing, even if
  the process is killed mid-update. Windows (no atomic dir symlink) uses a rename swap
  with backup; an interrupted run self-heals on the next invocation.
* **Complete rollback** — both the source AND the launcher/loader files are restored if
  the post-swap regeneration fails.
* **Signal-guarded critical section** — SIGINT/SIGTERM are deferred across the swap so a
  Ctrl-C cannot tear the install in half.
* **Lock with stale recovery** — a single-writer lock guards concurrent updates and is
  auto-reclaimed if its holder PID is gone.
* **Sanitised subprocess env** — validation and bootstrap run with ``PYTHONPATH`` pinned
  to the target tree (+ ``PYTHONSAFEPATH``) and ``cwd`` outside the install, so a stale
  ``PYTHONPATH`` or the current directory cannot shadow the package being checked.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import __version__, bootstrap, common, release as release_mod

DEFAULT_REPO = "the-ai-theorem/canon-kit"
_IGNORE = shutil.ignore_patterns(".git", "__pycache__", "*.pyc")
_BOOT_FILES = ("bin/_tait.py", "bin/tait", "bin/tait.cmd", "tait.sh", "tait.ps1")


def _kit_repo() -> str:
    return os.environ.get("CANON_KIT_REPO", DEFAULT_REPO)


def _base_url() -> str:
    return os.environ.get("CANON_KIT_BASE_URL", "https://github.com")


# --------------------------------------------------------------------------- #
# lock (with stale-holder recovery)
# --------------------------------------------------------------------------- #
def _pid_alive(pid: int) -> bool:
    """Best-effort liveness check. On uncertainty, assume alive (don't steal the lock)."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (PermissionError, OSError):
        return True
    return True


class _Lock:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._fd: Optional[int] = None

    def _holder_pid(self) -> int:
        try:
            text = self.path.read_text(encoding="utf-8")
        except OSError:
            return -1
        for line in text.splitlines():
            if line.startswith("pid="):
                try:
                    return int(line[4:].strip())
                except ValueError:
                    return -1
        return -1

    def __enter__(self) -> "_Lock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            holder = self._holder_pid()
            if holder != os.getpid() and not _pid_alive(holder):
                common.warn(f"removing stale update lock (pid {holder} not running)")
                try:
                    self.path.unlink()
                except OSError:
                    pass
                self._fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            else:
                common.die(
                    f"another update is in progress (lock: {self.path}) — "
                    "wait for it to finish, or remove the lock if it is stale"
                )
        os.write(self._fd, f"pid={os.getpid()}\n".encode("utf-8"))
        return self

    def __exit__(self, *exc) -> None:
        if self._fd is not None:
            os.close(self._fd)
        try:
            self.path.unlink()
        except OSError:
            pass


@contextmanager
def _deferred_signals():
    """Ignore SIGINT/SIGTERM for the duration — keeps the swap from being torn in half."""
    import signal

    saved: Dict[int, object] = {}
    sigs = [getattr(signal, "SIGINT", None), getattr(signal, "SIGTERM", None)]
    try:
        for s in sigs:
            if s is None:
                continue
            try:
                saved[s] = signal.signal(s, signal.SIG_IGN)
            except (ValueError, OSError):
                pass  # not the main thread / unsupported
        yield
    finally:
        for s, h in saved.items():
            try:
                signal.signal(s, h)
            except (ValueError, OSError):
                pass


# --------------------------------------------------------------------------- #
# subprocess helpers
# --------------------------------------------------------------------------- #
def _sanitised_env(src_dir: Path) -> dict:
    """Env that imports ONLY from ``src_dir`` — no stale PYTHONPATH / PYTHONHOME leak."""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(src_dir)
    env["PYTHONSAFEPATH"] = "1"  # extra guard against CWD shadowing on 3.11+
    env.pop("PYTHONHOME", None)
    return env


def _boot_check(python: str, src_dir: Path, workdir: Path) -> bool:
    """True if ``python -m packages version`` boots from ``src_dir`` (cwd outside install)."""
    try:
        res = subprocess.run(
            [python, "-m", "packages", "version"],
            env=_sanitised_env(src_dir),
            cwd=str(workdir),
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return res.returncode == 0 and "canon-kit" in (res.stdout or "")


def _regenerate_bootstrap(python: str, theorem_dir: Path, src_dir: Path, workdir: Path) -> None:
    """Run the NEWLY installed code to rewrite launcher + loader from bootstrap.py."""
    res = subprocess.run(
        [python, "-m", "packages", "bootstrap-files",
         "--theorem-dir", str(theorem_dir), "--python", python, "--platform", "auto"],
        env=_sanitised_env(src_dir),
        cwd=str(workdir),
        capture_output=True,
        text=True,
        timeout=60,
    )
    if res.returncode != 0:
        raise common.TheoremError(
            f"bootstrap-files failed after swap: {res.stderr.strip() or res.stdout.strip()}"
        )


# --------------------------------------------------------------------------- #
# source acquisition + staging
# --------------------------------------------------------------------------- #
def _download_source(tag: str, repo: str, base_url: str, dest: Path) -> Path:
    url = f"{base_url}/{repo}/archive/refs/tags/{tag}.tar.gz"
    tarball = dest / "kit.tgz"
    common.log(f"downloading {repo}@{tag}...")
    common.download(url, tarball)
    stage = dest / "stage"
    common.extract_tar(tarball, stage, strip=1)
    return stage


def _stage_tree(source_root: Path, staging: Path) -> Path:
    """Copy ``packages/`` (+ pyproject) from ``source_root`` into ``staging`` (new src)."""
    pkg = source_root / "packages"
    if not pkg.is_dir():
        common.die("update source is missing packages/ — corrupt download?")
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    shutil.copytree(pkg, staging / "packages", ignore=_IGNORE)
    pyproj = source_root / "pyproject.toml"
    if pyproj.is_file():
        shutil.copy2(pyproj, staging / "pyproject.toml")
    return staging


# --------------------------------------------------------------------------- #
# boot-file snapshot / restore (for complete rollback)
# --------------------------------------------------------------------------- #
def _snapshot_boot_files(theorem_dir: Path) -> Dict[str, Tuple[bytes, int]]:
    snap: Dict[str, Tuple[bytes, int]] = {}
    for rel in _BOOT_FILES:
        p = theorem_dir / rel
        if p.exists():
            snap[rel] = (p.read_bytes(), p.stat().st_mode)
    return snap


def _restore_boot_files(theorem_dir: Path, snap: Dict[str, Tuple[bytes, int]]) -> None:
    for rel, (data, mode) in snap.items():
        p = theorem_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        try:
            os.chmod(p, mode)
        except OSError:
            pass


# --------------------------------------------------------------------------- #
# activation (atomic swap of src/ with rollback)
# --------------------------------------------------------------------------- #
def _symlinks_ok(directory: Path) -> bool:
    if os.name == "nt":
        return False  # Windows dir symlinks need privilege — use the rename fallback
    probe = directory / (".symlink-probe-" + os.urandom(4).hex())
    try:
        os.symlink("target", probe)
        return True
    except (OSError, NotImplementedError, AttributeError):
        return False
    finally:
        try:
            if probe.is_symlink() or probe.exists():
                probe.unlink()
        except OSError:
            pass


def _swap_in(new_src: Path, src_dir: Path, backup: Path) -> None:
    """Rename-based swap (fallback): replace ``src_dir`` with ``new_src``, old -> ``backup``."""
    if backup.exists():
        shutil.rmtree(backup)
    if src_dir.exists():
        os.rename(src_dir, backup)
    try:
        os.rename(new_src, src_dir)
    except OSError:
        if backup.exists() and not src_dir.exists():
            os.rename(backup, src_dir)  # restore
        raise


class _Activation:
    """Make ``staged`` the live ``src/``; remember enough to roll back or commit."""

    def __init__(self, theorem_dir: Path, src_dir: Path) -> None:
        self.td = theorem_dir
        self.src = src_dir
        self.symlink = False
        self.verdir: Optional[Path] = None      # new versioned dir (symlink mode)
        self.prev_target: Optional[str] = None  # previous symlink target name
        self.dir_backup: Optional[Path] = None  # old real dir kept here

    def activate(self, staged: Path) -> None:
        if _symlinks_ok(self.td):
            self.symlink = True
            token = os.urandom(6).hex()
            self.verdir = self.td / (".src-" + token)
            os.rename(staged, self.verdir)                 # atomic, same fs
            tmplink = self.td / (".srclink-" + token)
            if tmplink.is_symlink() or tmplink.exists():
                tmplink.unlink()
            os.symlink(self.verdir.name, tmplink)          # relative target
            if self.src.is_symlink():
                self.prev_target = os.readlink(self.src)
                os.replace(tmplink, self.src)              # ATOMIC swap, no window
            elif self.src.exists():
                # one-time conversion from a real dir -> symlink (signal-guarded window)
                self.dir_backup = self.td / ".src.bak"
                if self.dir_backup.exists():
                    shutil.rmtree(self.dir_backup)
                os.rename(self.src, self.dir_backup)
                try:
                    os.replace(tmplink, self.src)
                except OSError:
                    os.rename(self.dir_backup, self.src)
                    raise
            else:
                os.replace(tmplink, self.src)
        else:
            self.dir_backup = self.td / ".src.bak"
            _swap_in(staged, self.src, self.dir_backup)

    def rollback(self) -> None:
        if self.symlink:
            if self.prev_target is not None:
                tmp = self.td / (".srclink-rb-" + os.urandom(4).hex())
                if tmp.is_symlink() or tmp.exists():
                    tmp.unlink()
                os.symlink(self.prev_target, tmp)
                os.replace(tmp, self.src)
            elif self.dir_backup is not None and self.dir_backup.exists():
                if self.src.is_symlink():
                    self.src.unlink()
                elif self.src.exists():
                    shutil.rmtree(self.src, ignore_errors=True)
                os.rename(self.dir_backup, self.src)
            elif self.src.is_symlink():
                self.src.unlink()
            if self.verdir and self.verdir.exists():
                shutil.rmtree(self.verdir, ignore_errors=True)
        else:
            if self.src.exists():
                shutil.rmtree(self.src, ignore_errors=True)
            if self.dir_backup and self.dir_backup.exists():
                os.rename(self.dir_backup, self.src)

    def commit(self) -> None:
        if self.symlink and self.prev_target is not None:
            old = self.td / self.prev_target
            if old.exists():
                shutil.rmtree(old, ignore_errors=True)
        if self.dir_backup and self.dir_backup.exists():
            shutil.rmtree(self.dir_backup, ignore_errors=True)


def _recover_interrupted(theorem_dir: Path, src_dir: Path) -> None:
    """Self-heal leftovers from a previously interrupted update."""
    leftover = theorem_dir / ".src.new"
    if leftover.exists():
        shutil.rmtree(leftover, ignore_errors=True)
    backup = theorem_dir / ".src.bak"
    src_present = src_dir.is_symlink() or src_dir.exists()
    if backup.exists():
        if not src_present:
            os.rename(backup, src_dir)
            common.warn("recovered src/ from a previously interrupted update")
        else:
            shutil.rmtree(backup, ignore_errors=True)
    # prune orphan version dirs / temp links left by a crashed symlink swap
    for link in theorem_dir.glob(".srclink-*"):
        try:
            link.unlink()
        except OSError:
            pass
    if src_dir.is_symlink():
        live = os.readlink(src_dir)
        for ver in theorem_dir.glob(".src-*"):
            if ver.name != live:
                shutil.rmtree(ver, ignore_errors=True)


# --------------------------------------------------------------------------- #
# entry point
# --------------------------------------------------------------------------- #
def self_update(force: bool = False, local: Optional[str] = None) -> dict:
    """Update the installed kit in place. Returns ``{'from','to','noop'}``.

    ``local`` installs from a local source tree (a checkout root containing ``packages/``)
    instead of downloading — used for offline installs and tests.
    """
    theorem_dir, src_dir = bootstrap.installed_paths()
    repo = _kit_repo()
    python = sys.executable or "python"

    with _Lock(theorem_dir / ".update.lock"):
        _recover_interrupted(theorem_dir, src_dir)

        # 1) resolve the target version
        if local:
            target_tag = "local"
        else:
            latest = release_mod.resolve_latest_release(f"https://github.com/{repo}.git")
            if latest is None:
                common.die(
                    f"could not resolve the latest {repo} release "
                    "(set GITHUB_TOKEN if you are being rate-limited)"
                )
            target_tag = latest.tag
            if not force and release_mod.same_version(target_tag, __version__):
                common.log(f"already at canon-kit v{__version__} — nothing to do")
                return {"from": __version__, "to": __version__, "noop": True}

        common.log(f"updating canon-kit {__version__} -> {target_tag}...")

        with tempfile.TemporaryDirectory(prefix="tait-update-") as tmp:
            tmp_path = Path(tmp)

            # 2) obtain the new source tree
            if local:
                source_root = Path(local).expanduser().resolve()
            else:
                source_root = _download_source(target_tag, repo, _base_url(), tmp_path)

            # 3) stage + boot-check BEFORE touching the live install
            new_src = _stage_tree(source_root, theorem_dir / ".src.new")
            if not _boot_check(python, new_src, tmp_path):
                shutil.rmtree(new_src, ignore_errors=True)
                common.die("staged update failed its boot check — keeping the current install")

            # 4) atomic activation + bootstrap regen, signal-guarded with full rollback
            boot_snapshot = _snapshot_boot_files(theorem_dir)
            act = _Activation(theorem_dir, src_dir)
            with _deferred_signals():
                act.activate(new_src)
                try:
                    _regenerate_bootstrap(python, theorem_dir, src_dir, tmp_path)
                except BaseException:
                    act.rollback()
                    _restore_boot_files(theorem_dir, boot_snapshot)
                    raise
                act.commit()

    common.log("canon-kit upgraded — open a new shell or re-source the loader.")
    return {"from": __version__, "to": target_tag, "noop": False}


# --------------------------------------------------------------------------- #
# bootstrap-files command body
# --------------------------------------------------------------------------- #
def write_bootstrap_files(
    theorem_dir: Optional[str], python: Optional[str], platform: str
) -> List[Path]:
    td = bootstrap.theorem_dir_for(theorem_dir)
    src_dir = td / "src"
    return bootstrap.write_for_platform(td, src_dir, python=python, platform=platform)
