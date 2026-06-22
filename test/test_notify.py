"""Feature: once-a-day loader update check (packages/notify.py)."""

import os as _os, sys as _sys
_sys.path[:0] = [p for p in (
    _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
    _os.path.dirname(_os.path.abspath(__file__)),
) if p not in _sys.path]
from _support import unittest, TempCase

import os
from unittest import mock

from packages import notify
from packages.release import LatestRelease
from packages.store import GlobalStore


def _link_project(root, repo="acme/repo", ref="v1.0.0"):
    """Write a minimal project manifest under ``root/.theorem``."""
    theorem = root / ".theorem"
    theorem.mkdir(parents=True, exist_ok=True)
    import json
    (theorem / "manifest.json").write_text(
        json.dumps({"canon_repo": repo, "canon_ref": ref, "canon_version": ref}),
        encoding="utf-8",
    )
    return root


class StampTest(TempCase):
    def setUp(self):
        super().setUp()
        self.store = GlobalStore(self.tmp / "g")
        self.store.ensure()
        os.environ.pop(notify.OPT_OUT_ENV, None)
        # A globally-cached canon (with a recorded URL) so the project-less check has a target.
        core = self.store.canon_root / "acme-repo" / "v1.0.0" / "core"
        core.mkdir(parents=True)
        (core / "index.json").write_text("[]", encoding="utf-8")
        self.store.write_repo_url("acme-repo", "https://github.com/acme/repo.git")

    def test_stamp_roundtrip_and_checked_today(self):
        self.assertIsNone(notify.read_stamp(self.store))
        self.assertFalse(notify.checked_today(self.store))
        notify.write_stamp(self.store)
        self.assertTrue(notify.checked_today(self.store))
        self.assertEqual(notify.read_stamp(self.store), notify._today())

    def test_loader_check_throttles_to_once_a_day(self):
        calls = {"n": 0}

        def fake(_repo, timeout=4):
            calls["n"] += 1
            return LatestRelease("v2.0.0", "releases/latest")

        with mock.patch.object(notify.release_mod, "resolve_latest_release", side_effect=fake):
            first = notify.run_loader_check(self.store)   # checks + stamps
            second = notify.run_loader_check(self.store)  # throttled: no network
        self.assertEqual(calls["n"], 1)
        self.assertTrue(first and "v2.0.0" in first[0])
        self.assertEqual(second, [])

    def test_force_bypasses_throttle(self):
        with mock.patch.object(notify.release_mod, "resolve_latest_release",
                               return_value=LatestRelease("v2.0.0", "tags")):
            notify.run_loader_check(self.store)
            forced = notify.run_loader_check(self.store, force=True)
        self.assertTrue(forced)

    def test_opt_out_env_silences(self):
        os.environ[notify.OPT_OUT_ENV] = "1"
        self.addCleanup(lambda: os.environ.pop(notify.OPT_OUT_ENV, None))
        with mock.patch.object(notify.release_mod, "resolve_latest_release",
                               return_value=LatestRelease("v9.9.9", "tags")) as m:
            self.assertEqual(notify.run_loader_check(self.store), [])
        m.assert_not_called()


class CollectNoticesTest(TempCase):
    def setUp(self):
        super().setUp()
        self.store = GlobalStore(self.tmp / "g")
        self.store.ensure()

    def test_project_in_cwd_is_checked(self):
        proj = _link_project(self.tmp / "proj", repo="acme/repo", ref="v1.0.0")
        with mock.patch.object(notify.release_mod, "resolve_latest_release",
                               return_value=LatestRelease("v1.1.0", "releases/latest")):
            notices = notify.collect_notices(self.store, cwd=proj)
        self.assertEqual(len(notices), 1)
        self.assertIn("v1.0.0 → v1.1.0", notices[0])

    def test_up_to_date_yields_no_notice(self):
        proj = _link_project(self.tmp / "proj", ref="v2.0.0")
        with mock.patch.object(notify.release_mod, "resolve_latest_release",
                               return_value=LatestRelease("v2.0.0", "tags")):
            self.assertEqual(notify.collect_notices(self.store, cwd=proj), [])

    def test_global_fallback_when_no_project(self):
        # cache a canon globally + record its url, with no project in cwd
        core = self.store.canon_root / "acme-repo" / "v1.0.0" / "core"
        core.mkdir(parents=True)
        (core / "index.json").write_text("[]", encoding="utf-8")
        self.store.write_repo_url("acme-repo", "https://github.com/acme/repo.git")
        empty = self.tmp / "nowhere"
        empty.mkdir()
        with mock.patch.object(notify.release_mod, "resolve_latest_release",
                               return_value=LatestRelease("v1.2.0", "tags")):
            notices = notify.collect_notices(self.store, cwd=empty)
        self.assertEqual(len(notices), 1)
        self.assertIn("acme-repo", notices[0])

    def test_network_failure_is_silent(self):
        proj = _link_project(self.tmp / "proj")
        with mock.patch.object(notify.release_mod, "resolve_latest_release",
                               side_effect=OSError("offline")):
            self.assertEqual(notify.collect_notices(self.store, cwd=proj), [])


if __name__ == "__main__":
    unittest.main()
