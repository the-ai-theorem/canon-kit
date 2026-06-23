"""Feature: install / update / remove orchestration (packages/installer.py).

Focus: the default-version policy — a fresh ``install`` with no ``--ref`` pins to the
source's *latest release tag*, errors if none can be resolved, and an explicit ``--ref``
or a local source bypasses tag resolution. Network is fully mocked.
"""

import os as _os, sys as _sys
_sys.path[:0] = [p for p in (
    _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
    _os.path.dirname(_os.path.abspath(__file__)),
) if p not in _sys.path]
from _support import unittest, make_canon_source, TempCase

from pathlib import Path
from unittest import mock

from packages import installer
from packages.common import TheoremError
from packages.release import LatestRelease
from packages.store import GlobalStore


def _fake_fetch_factory(record):
    """A fetch_source stand-in: writes a tiny canon tree and records how it was called."""

    def fake_fetch(url, ref, workdir, local=None, explicit_ref=False):
        record["ref"] = ref
        record["explicit_ref"] = explicit_ref
        tree = make_canon_source(Path(workdir) / "tree")
        return tree, f"git:{url}@{ref}", ref

    return fake_fetch


def _no_network_commit(test):
    """Default resolve_commit to None so installer tests never hit the network.

    With None, the cache key falls back to the sanitized ref — identical to pre-P0
    behavior — which keeps the existing assertions valid. Tests that want to exercise
    commit-keying override this with their own nested patch.
    """
    p = mock.patch.object(installer.release_mod, "resolve_commit", return_value=None)
    test.addCleanup(p.stop)
    p.start()


class InstallDefaultVersionTest(TempCase):
    def setUp(self):
        super().setUp()
        self.store = GlobalStore(self.tmp / "global")
        self.project = self.tmp / "proj"
        self.project.mkdir()
        _no_network_commit(self)

    def test_commit_keys_cache_dir(self):
        rec = {}
        sha = "a" * 40
        with mock.patch.object(
            installer.release_mod, "resolve_latest_release",
            return_value=LatestRelease("v1.2.3", "tags"),
        ), mock.patch.object(
            installer.release_mod, "resolve_commit", return_value=sha
        ), mock.patch.object(
            installer.source_mod, "fetch_source", side_effect=_fake_fetch_factory(rec)
        ):
            res = installer.install(self.store, "the-ai-theorem/canon", ref=None, dest=self.project)

        # cache is keyed by the immutable commit; the tag is only a display label
        self.assertEqual(res["commit"], sha)
        self.assertEqual(res["cache_key"], sha)
        self.assertEqual(res["version"], "v1.2.3")
        self.assertTrue(
            (self.store.source_dir("the-ai-theorem-canon", sha) / "core" / "index.json").exists()
        )
        manifest = installer.Project(self.project).manifest()
        self.assertEqual(manifest["canon_commit"], sha)
        self.assertEqual(manifest["canon_cache_key"], sha)
        self.assertEqual(manifest["canon_version"], "v1.2.3")
        # source.json records the ref <-> commit mapping
        meta = self.store.read_source_meta("the-ai-theorem-canon", sha)
        self.assertEqual(meta["resolved_ref"], "v1.2.3")
        self.assertEqual(meta["resolved_commit"], sha)

    def test_no_ref_uses_latest_release_tag(self):
        rec = {}
        with mock.patch.object(
            installer.release_mod, "resolve_latest_release",
            return_value=LatestRelease("v9.9.9", "releases/latest"),
        ) as resolve, mock.patch.object(
            installer.source_mod, "fetch_source", side_effect=_fake_fetch_factory(rec)
        ):
            res = installer.install(self.store, "the-ai-theorem/canon", ref=None, dest=self.project)

        resolve.assert_called_once()
        self.assertEqual(res["version"], "v9.9.9")
        self.assertEqual(res["ref"], "v9.9.9")
        # resolved tag is checked out exactly (no branch fallback)
        self.assertTrue(rec["explicit_ref"])
        self.assertEqual(rec["ref"], "v9.9.9")
        # manifest records the resolved tag
        manifest = installer.Project(self.project).manifest()
        self.assertEqual(manifest["canon_version"], "v9.9.9")
        self.assertEqual(manifest["canon_ref"], "v9.9.9")

    def test_explicit_ref_bypasses_resolution(self):
        rec = {}
        with mock.patch.object(
            installer.release_mod, "resolve_latest_release",
            side_effect=AssertionError("must NOT resolve latest when --ref is given"),
        ), mock.patch.object(
            installer.source_mod, "fetch_source", side_effect=_fake_fetch_factory(rec)
        ):
            res = installer.install(self.store, "the-ai-theorem/canon", ref="v1.0.0", dest=self.project)

        self.assertEqual(res["ref"], "v1.0.0")
        self.assertTrue(rec["explicit_ref"])

    def test_no_ref_and_unresolvable_errors(self):
        with mock.patch.object(installer.release_mod, "resolve_latest_release", return_value=None):
            with self.assertRaises(TheoremError):
                installer.install(self.store, "https://example.com/x/y.git", ref=None, dest=self.project)

    def test_local_source_no_ref_defaults_to_main(self):
        # A local tree has no remote release to resolve — version label is "main".
        local = make_canon_source(self.tmp / "localsrc")
        with mock.patch.object(
            installer.release_mod, "resolve_latest_release",
            side_effect=AssertionError("must NOT resolve latest for a local source"),
        ):
            res = installer.install(
                self.store, "the-ai-theorem/canon", ref=None, dest=self.project, local=str(local)
            )
        self.assertEqual(res["version"], "main")


class UpdateRemoveTest(TempCase):
    def setUp(self):
        super().setUp()
        self.store = GlobalStore(self.tmp / "global")
        self.project = self.tmp / "proj"
        self.project.mkdir()
        _no_network_commit(self)

    def _install_v1(self):
        rec = {}
        with mock.patch.object(
            installer.release_mod, "resolve_latest_release", return_value=LatestRelease("v1.0.0", "tags")
        ), mock.patch.object(installer.source_mod, "fetch_source", side_effect=_fake_fetch_factory(rec)):
            return installer.install(self.store, "the-ai-theorem/canon", ref=None, dest=self.project)

    def test_update_to_new_ref(self):
        self._install_v1()
        rec = {}
        with mock.patch.object(installer.source_mod, "fetch_source", side_effect=_fake_fetch_factory(rec)):
            res = installer.update(self.store, dest=self.project, ref="v2.0.0")
        self.assertEqual(res["version"], "v2.0.0")
        self.assertEqual(installer.Project(self.project).manifest()["canon_ref"], "v2.0.0")

    def test_remove_drops_manifest(self):
        self._install_v1()
        proj = installer.Project(self.project)
        self.assertTrue(proj.manifest_path.exists())
        installer.remove(self.store, dest=self.project)
        self.assertFalse(proj.manifest_path.exists())


if __name__ == "__main__":
    unittest.main()
