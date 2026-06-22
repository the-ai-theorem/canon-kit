"""Feature: CLI argument parsing + branding (packages/cli.py)."""

import os as _os, sys as _sys
_sys.path[:0] = [p for p in (
    _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
    _os.path.dirname(_os.path.abspath(__file__)),
) if p not in _sys.path]
from _support import unittest, REPO_ROOT

import subprocess
import sys

from packages import cli


class ParserTest(unittest.TestCase):
    def setUp(self):
        self.parser = cli.build_parser()

    def test_install_flags(self):
        ns = self.parser.parse_args(["install", "the-ai-theorem/canon", "--ref", "v1.2.0"])
        self.assertEqual(ns.command, "install")
        self.assertEqual(ns.url, "the-ai-theorem/canon")
        self.assertEqual(ns.ref, "v1.2.0")

    def test_install_ref_optional(self):
        ns = self.parser.parse_args(["install", "the-ai-theorem/canon"])
        self.assertIsNone(ns.ref)            # default => resolve latest release tag

    def test_update_latest_flag(self):
        ns = self.parser.parse_args(["update", "--latest"])
        self.assertTrue(ns.latest)

    def test_subcommands_present(self):
        for cmd in ("install", "update", "status", "doctor", "outdated",
                    "check-updates", "remove", "version"):
            ns = self.parser.parse_args([cmd] if cmd != "install" else [cmd, "x/y"])
            self.assertEqual(ns.command, cmd)

    def test_check_updates_flags(self):
        ns = self.parser.parse_args(["check-updates", "--quiet"])
        self.assertTrue(ns.quiet)
        self.assertFalse(ns.force)


class HelpBrandingTest(unittest.TestCase):
    def test_help_usage_says_tait(self):
        # The bundled launcher runs `python -m packages`; help must brand as `tait`.
        out = subprocess.run(
            [sys.executable, "-m", "packages", "--help"],
            cwd=REPO_ROOT, capture_output=True, text=True,
        )
        self.assertEqual(out.returncode, 0)
        self.assertIn("usage: tait", out.stdout)

    def test_version_runs(self):
        out = subprocess.run(
            [sys.executable, "-m", "packages", "version"],
            cwd=REPO_ROOT, capture_output=True, text=True,
        )
        self.assertEqual(out.returncode, 0)
        self.assertIn("canon-kit", out.stdout)


if __name__ == "__main__":
    unittest.main()
