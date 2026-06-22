"""Feature: latest-release-tag resolution + version comparison (packages/release.py)."""

import os as _os, sys as _sys
_sys.path[:0] = [p for p in (
    _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
    _os.path.dirname(_os.path.abspath(__file__)),
) if p not in _sys.path]
from _support import unittest

from unittest import mock

from packages import release


class VersionCompareTest(unittest.TestCase):
    def test_normalize_and_same_version(self):
        self.assertEqual(release.normalize("v1.2.3"), "1.2.3")
        self.assertTrue(release.same_version("v1.2", "1.2"))
        self.assertFalse(release.same_version("v1.2", "1.3"))

    def test_is_newer(self):
        self.assertTrue(release.is_newer("v2.0.0", "v1.9.9"))
        self.assertTrue(release.is_newer("v1.10.0", "v1.9.0"))   # numeric, not lexical
        self.assertFalse(release.is_newer("v1.0.0", "v1.0.0"))
        self.assertFalse(release.is_newer("v1.0.0", "v2.0.0"))

    def test_release_outranks_its_prerelease(self):
        # a final release sorts ABOVE its own pre-releases of the same base
        self.assertTrue(release.is_newer("v1.2.0", "v1.2.0-rc.1"))
        self.assertTrue(release.is_newer("v1.2.0-rc.2", "v1.2.0-rc.1"))

    def test_newest_by_key(self):
        tags = ["v1.0.0", "v1.2.0", "v1.10.0", "v1.2.0-rc.1"]
        self.assertEqual(max(tags, key=release.version_key), "v1.10.0")


class ResolveLatestReleaseTest(unittest.TestCase):
    def test_prefers_releases_latest(self):
        with mock.patch.object(release, "_api_get", return_value={"tag_name": "v3.1.0"}):
            got = release.resolve_latest_release("https://github.com/acme/widgets.git")
        self.assertIsNotNone(got)
        self.assertEqual(got.tag, "v3.1.0")
        self.assertEqual(got.source, "releases/latest")

    def test_falls_back_to_tags_when_no_release(self):
        calls = {"n": 0}

        def fake_api(url, timeout=10):
            calls["n"] += 1
            if url.endswith("/releases/latest"):
                raise OSError("404 no releases")
            return [{"name": "v0.9.0"}, {"name": "v1.4.0"}, {"name": "v1.4.0-rc.1"}]

        with mock.patch.object(release, "_api_get", side_effect=fake_api):
            got = release.resolve_latest_release("https://github.com/acme/widgets")
        self.assertEqual(got.tag, "v1.4.0")        # newest by version sort
        self.assertEqual(got.source, "tags")

    def test_non_github_returns_none(self):
        self.assertIsNone(release.resolve_latest_release("https://gitlab.com/x/y.git"))

    def test_api_unreachable_returns_none(self):
        with mock.patch.object(release, "_api_get", side_effect=OSError("network down")):
            self.assertIsNone(release.resolve_latest_release("https://github.com/acme/widgets"))


if __name__ == "__main__":
    unittest.main()
