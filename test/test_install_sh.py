"""Feature: the self-contained shell installer + loader (install.sh / tait.sh).

Drives ``install.sh --sandbox init`` against a throwaway copy of the working tree and
checks the install layout, the launcher, the loader's source-vs-execute behavior, and
idempotent shell-profile injection. Skipped on Windows or when bash is unavailable; set
``SKIP_SHELL_TESTS=1`` to skip explicitly.
"""

import os as _os, sys as _sys
_sys.path[:0] = [p for p in (
    _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
    _os.path.dirname(_os.path.abspath(__file__)),
) if p not in _sys.path]
from _support import unittest, REPO_ROOT

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

_SKIP = (
    os.name == "nt"
    or shutil.which("bash") is None
    or os.environ.get("SKIP_SHELL_TESTS") == "1"
)


@unittest.skipIf(_SKIP, "needs bash on a POSIX system (set SKIP_SHELL_TESTS=1 to skip)")
class InstallShellTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix="canon-kit-shtest-")
        cls.work = Path(cls._tmp.name) / "kit"
        cls.work.mkdir(parents=True)
        # Minimal tree the stub's --sandbox path needs: install.sh + packages/ + pyproject + VERSION
        shutil.copy(REPO_ROOT / "install.sh", cls.work / "install.sh")
        shutil.copytree(REPO_ROOT / "packages", cls.work / "packages")
        shutil.copy(REPO_ROOT / "pyproject.toml", cls.work / "pyproject.toml")
        shutil.copy(REPO_ROOT / "VERSION", cls.work / "VERSION")
        (cls.work / "sandbox").mkdir()
        (cls.work / "sandbox" / ".gitkeep").touch()

        cls.sandbox = cls.work / "sandbox"
        cls.theorem = cls.sandbox / ".theorem"
        cls.launcher = cls.theorem / "bin" / "tait"
        cls.loader = cls.theorem / "tait.sh"
        cls.result = cls._run_init()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    @classmethod
    def _run_init(cls):
        # CANON_LOCAL keeps the canon fetch offline/fast; the stub tolerates any canon
        # failure, so this test never depends on network for its assertions.
        env = dict(os.environ, CANON_LOCAL=str(REPO_ROOT))
        return subprocess.run(
            ["bash", "install.sh", "--sandbox", "init"],
            cwd=str(cls.work), env=env, capture_output=True, text=True, timeout=300,
        )

    def test_init_succeeds(self):
        self.assertEqual(self.result.returncode, 0, msg=self.result.stderr[-2000:])

    def test_layout_created(self):
        self.assertTrue(self.launcher.exists(), "bin/tait launcher missing")
        self.assertTrue(os.access(self.launcher, os.X_OK), "launcher not executable")
        self.assertTrue(self.loader.exists(), "tait.sh loader missing")
        self.assertTrue(os.access(self.loader, os.X_OK), "loader not executable (+x expected)")
        self.assertTrue((self.theorem / "src" / "packages").is_dir(), "bundled src missing")

    def test_launcher_runs(self):
        out = subprocess.run([str(self.launcher), "version"], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, msg=out.stderr)
        self.assertIn("canon-kit", out.stdout)

    def test_venv_created_and_preferred(self):
        # The launcher always prefers $THEOREM_DIR/venv (structural); the installer creates
        # it best-effort. On a normal CPython the venv exists and the launcher execs it.
        self.assertIn("/venv/bin/python", self.launcher.read_text())
        venv_py = self.theorem / "venv" / "bin" / "python"
        if not venv_py.exists():
            self.skipTest("python -m venv unavailable in this environment")
        self.assertTrue(os.access(venv_py, os.X_OK), "venv python not executable")

    def test_sourcing_loader_puts_tait_on_path(self):
        script = f'. "{self.loader}"; command -v tait'
        out = subprocess.run(
            ["bash", "-c", script],
            env=dict(os.environ, THEOREM_DIR=str(self.theorem), PATH="/usr/bin:/bin"),
            capture_output=True, text=True,
        )
        self.assertEqual(out.returncode, 0, msg=out.stderr)
        self.assertIn(str(self.launcher), out.stdout)

    def test_executing_loader_shows_tait_help(self):
        # Running the loader directly can't change a parent PATH, so it shows `tait --help`.
        out = subprocess.run(["bash", str(self.loader)], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, msg=out.stderr)
        self.assertIn("usage: tait", out.stdout)

    def test_profile_block_injected_and_idempotent(self):
        profile = self.sandbox / ".profile"
        self.assertTrue(profile.exists())
        marker = ">>> theorem (canon-kit) initialize >>>"
        first = profile.read_text(encoding="utf-8").count(marker)
        self.assertEqual(first, 1)
        # re-run: must not duplicate the block
        again = self._run_init()
        self.assertEqual(again.returncode, 0, msg=again.stderr[-2000:])
        self.assertEqual(profile.read_text(encoding="utf-8").count(marker), 1)


if __name__ == "__main__":
    unittest.main()
