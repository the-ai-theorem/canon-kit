"""Feature: launcher/loader single source of truth (packages/bootstrap.py)."""

import os as _os, sys as _sys
_sys.path[:0] = [p for p in (
    _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
    _os.path.dirname(_os.path.abspath(__file__)),
) if p not in _sys.path]
from _support import unittest, TempCase

import os
import stat

from packages import bootstrap


class RenderTest(unittest.TestCase):
    def test_runner_py_loads_src_and_calls_cli(self):
        text = bootstrap.runner_py()
        self.assertIn('os.path.join(os.path.dirname(_here), "src")', text)
        self.assertIn("sys.path.insert(0, _src)", text)
        self.assertIn("from packages.cli import main", text)

    def test_launcher_sh_runs_runner_script_not_dash_m(self):
        text = bootstrap.launcher_sh("/opt/.theorem/bin/_tait.py")
        self.assertIn('TAIT_RUN="/opt/.theorem/bin/_tait.py"', text)
        self.assertIn('exec "$_py" "$TAIT_RUN"', text)
        self.assertNotIn("-m packages", text)            # script-run avoids CWD shadowing
        self.assertNotIn("__RUN__", text)

    def test_launcher_sh_prefers_venv_then_falls_back(self):
        text = bootstrap.launcher_sh("/opt/.theorem/bin/_tait.py")
        # derives $THEOREM_DIR/venv from TAIT_RUN and execs it before the runtime lookup
        self.assertIn("/venv/bin/python", text)
        self.assertIn('exec "$_tait_venv" "$TAIT_RUN"', text)
        # system python lookup is still present as the fallback
        self.assertIn("for _py in python3 python", text)

    def test_loader_sh_has_daily_check_and_optout(self):
        text = bootstrap.loader_sh()
        self.assertIn("check-updates --quiet", text)
        self.assertIn("THEOREM_NO_UPDATE_NOTIFIER", text)
        self.assertIn(".update-check", text)
        # interactive-only gate
        self.assertIn('case "$-" in', text)

    def test_launcher_cmd_bakes_runner_and_python(self):
        text = bootstrap.launcher_cmd("C:\\\\t\\\\bin\\\\_tait.py", "C:\\\\py\\\\python.exe")
        self.assertIn("C:\\\\t\\\\bin\\\\_tait.py", text)
        self.assertIn("C:\\\\py\\\\python.exe", text)
        self.assertNotIn("__RUN__", text)
        self.assertNotIn("__PYTHON__", text)

    def test_launcher_cmd_prefers_venv_then_falls_back(self):
        text = bootstrap.launcher_cmd("C:\\\\t\\\\bin\\\\_tait.py", "C:\\\\py\\\\python.exe")
        # prefers the per-install venv (relative to %~dp0), baked python is the else branch
        self.assertIn("%~dp0..\\venv\\Scripts\\python.exe", text)
        self.assertIn('if exist "%TAIT_VENV%"', text)
        self.assertIn("C:\\\\py\\\\python.exe", text)   # fallback still baked in

    def test_loader_ps1_bakes_theorem_dir_and_check(self):
        text = bootstrap.loader_ps1("C:\\\\Users\\\\me\\\\.theorem")
        self.assertIn("C:\\\\Users\\\\me\\\\.theorem", text)
        self.assertIn("check-updates --quiet", text)
        self.assertNotIn("__THEOREM_DIR__", text)


class WriteTest(TempCase):
    def test_write_unix_creates_runner_launcher_loader(self):
        td = self.tmp / "th"
        written = bootstrap.write_for_platform(td, td / "src", platform="unix")
        runner = td / "bin" / "_tait.py"
        launcher = td / "bin" / "tait"
        loader = td / "tait.sh"
        self.assertEqual(set(written), {runner, launcher, loader})
        for f in (runner, launcher, loader):
            self.assertTrue(f.exists())
            self.assertTrue(os.access(f, os.X_OK), f"{f} should be +x")
        self.assertIn(str(runner), launcher.read_text())   # launcher points at the runner

    def test_write_windows_creates_runner_cmd_ps1(self):
        td = self.tmp / "th"
        written = bootstrap.write_for_platform(td, td / "src", python="py.exe", platform="windows")
        self.assertEqual(set(written), {td / "bin" / "_tait.py", td / "bin" / "tait.cmd", td / "tait.ps1"})
        self.assertIn("py.exe", (td / "bin" / "tait.cmd").read_text())

    def test_files_are_written_atomically_no_temp_left(self):
        td = self.tmp / "th"
        bootstrap.write_for_platform(td, td / "src", platform="unix")
        leftovers = [p.name for p in (td / "bin").iterdir() if p.name.startswith(".tmp-")]
        self.assertEqual(leftovers, [])


class LocateTest(TempCase):
    def test_theorem_dir_for_explicit_wins(self):
        self.assertEqual(bootstrap.theorem_dir_for("/x/y"), bootstrap.Path("/x/y"))

    def test_installed_paths_raises_in_dev_checkout(self):
        # the test suite imports packages from the repo root (…/packages), not …/src/packages
        with self.assertRaises(bootstrap.NotInstalledError):
            bootstrap.installed_paths()


if __name__ == "__main__":
    unittest.main()
