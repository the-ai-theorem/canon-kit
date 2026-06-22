"""Feature: the global ~/.theorem store (packages/store.py)."""

import os as _os, sys as _sys
_sys.path[:0] = [p for p in (
    _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
    _os.path.dirname(_os.path.abspath(__file__)),
) if p not in _sys.path]
from _support import unittest, TempCase

import os

from packages import store
from packages.store import GlobalStore


class GlobalHomeTest(TempCase):
    def test_env_override_wins(self):
        os.environ["THEOREM_GLOBAL_HOME"] = str(self.tmp / "custom")
        self.assertEqual(store.global_home(), (self.tmp / "custom"))

    def test_default_is_home_dot_theorem(self):
        os.environ.pop("THEOREM_GLOBAL_HOME", None)
        self.assertEqual(store.global_home().name, ".theorem")


class StoreLayoutTest(TempCase):
    def test_paths_and_ensure(self):
        s = GlobalStore(self.tmp / "g")
        s.ensure()
        for d in (s.canon_root, s.plugins_root, s.memory_dir, s.bin_dir):
            self.assertTrue(d.is_dir())
        self.assertEqual(s.source_dir("acme-repo", "v1.0.0"), s.canon_root / "acme-repo" / "v1.0.0")

    def test_last_installed_roundtrip(self):
        s = GlobalStore(self.tmp / "g")
        s.ensure()
        self.assertIsNone(s.read_last_installed())
        s.write_last_installed("acme-repo@v1.0.0")
        self.assertEqual(s.read_last_installed(), "acme-repo@v1.0.0")

    def test_repo_url_roundtrip(self):
        s = GlobalStore(self.tmp / "g")
        s.ensure()
        self.assertIsNone(s.read_repo_url("acme-repo"))
        s.write_repo_url("acme-repo", "https://github.com/acme/repo.git")
        self.assertEqual(s.read_repo_url("acme-repo"), "https://github.com/acme/repo.git")

    def test_discover_installed(self):
        s = GlobalStore(self.tmp / "g")
        s.ensure()
        core = s.canon_root / "acme-repo" / "v1.0.0" / "core"
        core.mkdir(parents=True)
        (core / "index.json").write_text("[]", encoding="utf-8")
        found = s.discover_installed()
        self.assertEqual(len(found), 1)
        self.assertEqual((found[0].repo_id, found[0].version), ("acme-repo", "v1.0.0"))


if __name__ == "__main__":
    unittest.main()
