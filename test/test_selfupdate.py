"""Feature: self-contained, reinstall-free `tait self-update` (packages/selfupdate.py)."""

import os as _os, sys as _sys
_sys.path[:0] = [p for p in (
    _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
    _os.path.dirname(_os.path.abspath(__file__)),
) if p not in _sys.path]
from _support import unittest, TempCase, REPO_ROOT

import os
import shutil
import subprocess
import sys
from pathlib import Path

from packages import common, selfupdate


def _make_release(root: Path, *, version=None, sentinel=None) -> Path:
    """Copy the kit source into ``root`` as a release tree (packages/ + pyproject)."""
    root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(REPO_ROOT / "packages", root / "packages",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(REPO_ROOT / "pyproject.toml", root / "pyproject.toml")
    if version is not None:
        init = root / "packages" / "__init__.py"
        lines = []
        for ln in init.read_text(encoding="utf-8").splitlines():
            lines.append(f'__version__ = "{version}"' if ln.startswith("__version__") else ln)
        init.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if sentinel is not None:
        bs = root / "packages" / "bootstrap.py"
        bs.write_text(bs.read_text(encoding="utf-8").replace(
            "LOADER_SH = \"\"\"\\\n#!/bin/sh",
            f"LOADER_SH = \"\"\"\\\n#!/bin/sh\n# {sentinel}",
        ), encoding="utf-8")
    return root


class BuildingBlocksTest(TempCase):
    def test_stage_tree_copies_and_validates(self):
        src = _make_release(self.tmp / "rel")
        staged = selfupdate._stage_tree(src, self.tmp / ".src.new")
        self.assertTrue((staged / "packages" / "__init__.py").exists())
        self.assertTrue((staged / "pyproject.toml").exists())

    def test_stage_tree_rejects_missing_packages(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        with self.assertRaises(common.TheoremError):
            selfupdate._stage_tree(empty, self.tmp / ".src.new")

    def test_boot_check_true_for_real_src_false_for_empty(self):
        self.assertTrue(selfupdate._boot_check(sys.executable, REPO_ROOT, self.tmp))
        bad = self.tmp / "nope"
        bad.mkdir()
        self.assertFalse(selfupdate._boot_check(sys.executable, bad, self.tmp))

    def test_swap_in_keeps_backup(self):
        src = self.tmp / "src"; src.mkdir(); (src / "old.txt").write_text("old")
        new = self.tmp / ".src.new"; new.mkdir(); (new / "new.txt").write_text("new")
        backup = self.tmp / ".src.bak"
        selfupdate._swap_in(new, src, backup)
        self.assertTrue((src / "new.txt").exists())
        self.assertFalse((src / "old.txt").exists())
        self.assertTrue((backup / "old.txt").exists())   # previous tree preserved

    def test_lock_is_exclusive(self):
        lock = self.tmp / ".update.lock"
        with selfupdate._Lock(lock):
            self.assertTrue(lock.exists())
            with self.assertRaises(common.TheoremError):
                with selfupdate._Lock(lock):
                    pass
        self.assertFalse(lock.exists())   # released on exit

    def test_stale_lock_from_dead_pid_is_reclaimed(self):
        lock = self.tmp / ".update.lock"
        lock.write_text("pid=2147480000\n", encoding="utf-8")   # a PID that isn't running
        with selfupdate._Lock(lock):                            # should reclaim, not die
            self.assertTrue(lock.exists())

    @unittest.skipIf(os.name == "nt", "POSIX symlink activation")
    def test_activation_symlink_makes_src_a_symlink(self):
        td = self.tmp / "th"; td.mkdir()
        src = td / "src"; src.mkdir(); (src / "marker").write_text("OLD")
        staged = td / ".src.new"; staged.mkdir(); (staged / "marker").write_text("NEW")
        act = selfupdate._Activation(td, src)
        act.activate(staged)
        self.assertTrue(src.is_symlink(), "src should become a symlink (windowless swap)")
        self.assertEqual((src / "marker").read_text(), "NEW")
        act.commit()
        # the old real dir backup is gone; src resolves to a live versioned dir
        self.assertFalse((td / ".src.bak").exists())
        self.assertTrue((src.resolve() / "marker").read_text() == "NEW")

    @unittest.skipIf(os.name == "nt", "POSIX symlink activation")
    def test_activation_rollback_restores_previous(self):
        td = self.tmp / "th"; td.mkdir()
        src = td / "src"; src.mkdir(); (src / "marker").write_text("OLD")
        staged = td / ".src.new"; staged.mkdir(); (staged / "marker").write_text("NEW")
        act = selfupdate._Activation(td, src)
        act.activate(staged)
        act.rollback()
        self.assertEqual((src / "marker").read_text(), "OLD")   # original restored


class WriteBootstrapTest(TempCase):
    def test_writes_for_explicit_theorem_dir(self):
        td = self.tmp / "th"
        written = selfupdate.write_bootstrap_files(str(td), None, "unix")
        self.assertIn(td / "tait.sh", written)
        self.assertTrue((td / "bin" / "tait").exists())


def _install_tree(root: Path) -> Path:
    """Build a realistic install: root/.theorem/src/packages + generated launcher/loader."""
    theorem = root / ".theorem"
    src = theorem / "src"
    src.mkdir(parents=True)
    shutil.copytree(REPO_ROOT / "packages", src / "packages",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(REPO_ROOT / "pyproject.toml", src / "pyproject.toml")
    subprocess.run(
        [sys.executable, "-m", "packages", "bootstrap-files",
         "--theorem-dir", str(theorem), "--platform", "unix"],
        env=dict(os.environ, PYTHONPATH=str(src), PYTHONSAFEPATH="1"),
        cwd=str(root), check=True, capture_output=True, text=True,
    )
    return theorem


class IntegrationTest(TempCase):
    """End-to-end: an installed tree updates itself from a local release, no reinstall."""

    def _self_update(self, theorem: Path, newrel: Path, neutral: Path):
        # invoke the INSTALLED code (PYTHONPATH=its own src), from a neutral cwd
        return subprocess.run(
            [sys.executable, "-m", "packages", "self-update", "--local", str(newrel)],
            env=dict(os.environ, PYTHONPATH=str(theorem / "src"), PYTHONSAFEPATH="1"),
            cwd=str(neutral), capture_output=True, text=True, timeout=120,
        )

    def test_update_swaps_src_and_regenerates_loader(self):
        theorem = _install_tree(self.tmp / "inst")
        neutral = self.tmp / "neutral"; neutral.mkdir()
        newrel = _make_release(self.tmp / "rel", version="9.9.9", sentinel="SENTINEL-XYZ")

        loader = theorem / "tait.sh"
        self.assertNotIn("SENTINEL-XYZ", loader.read_text())

        res = self._self_update(theorem, newrel, neutral)
        self.assertEqual(res.returncode, 0, msg=res.stderr)

        # src swapped: version bumped
        ver = subprocess.run([sys.executable, "-m", "packages", "version"],
                             env=dict(os.environ, PYTHONPATH=str(theorem / "src"), PYTHONSAFEPATH="1"),
                             cwd=str(neutral), capture_output=True, text=True)
        self.assertIn("9.9.9", ver.stdout)
        # loader regenerated FROM THE NEW CODE (the whole point: reinstall-free)
        self.assertIn("SENTINEL-XYZ", loader.read_text())
        # clean: no staging/backup left behind
        leftovers = [p.name for p in theorem.iterdir() if p.name in (".src.new", ".src.bak")]
        self.assertEqual(leftovers, [])

    def test_two_consecutive_updates(self):
        # exercises the real-dir->symlink conversion AND the symlink->symlink atomic path
        theorem = _install_tree(self.tmp / "inst")
        neutral = self.tmp / "neutral"; neutral.mkdir()
        for ver, sent in (("8.8.8", "SENT-A"), ("8.8.9", "SENT-B")):
            rel = _make_release(self.tmp / f"rel-{ver}", version=ver, sentinel=sent)
            res = self._self_update(theorem, rel, neutral)
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            self.assertIn(sent, (theorem / "tait.sh").read_text())
            out = subprocess.run([sys.executable, "-m", "packages", "version"],
                                 env=dict(os.environ, PYTHONPATH=str(theorem / "src"), PYTHONSAFEPATH="1"),
                                 cwd=str(neutral), capture_output=True, text=True)
            self.assertIn(ver, out.stdout)
        if os.name != "nt":
            self.assertTrue((theorem / "src").is_symlink())

    def test_broken_release_is_rejected_and_install_untouched(self):
        theorem = _install_tree(self.tmp / "inst")
        neutral = self.tmp / "neutral"; neutral.mkdir()
        bad = _make_release(self.tmp / "bad")
        # corrupt the release so it cannot boot
        (bad / "packages" / "__init__.py").write_text("raise SyntaxError('boom'\n", encoding="utf-8")

        res = self._self_update(theorem, bad, neutral)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("boot check", res.stderr)
        # original still boots
        ver = subprocess.run([sys.executable, "-m", "packages", "version"],
                             env=dict(os.environ, PYTHONPATH=str(theorem / "src"), PYTHONSAFEPATH="1"),
                             cwd=str(neutral), capture_output=True, text=True)
        self.assertEqual(ver.returncode, 0)
        leftovers = [p.name for p in theorem.iterdir() if p.name in (".src.new", ".src.bak")]
        self.assertEqual(leftovers, [])


if __name__ == "__main__":
    unittest.main()
