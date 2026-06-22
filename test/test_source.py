"""Feature: source acquisition helpers + core build (packages/source.py)."""

import os as _os, sys as _sys
_sys.path[:0] = [p for p in (
    _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
    _os.path.dirname(_os.path.abspath(__file__)),
) if p not in _sys.path]
from _support import unittest, make_canon_source, TempCase

import json

from packages import source
from packages.store import repo_id_from_url


class UrlNormalizeTest(unittest.TestCase):
    def test_owner_name_slug_expands_to_github(self):
        self.assertEqual(
            source.normalize_repo_url("the-ai-theorem/canon"),
            "https://github.com/the-ai-theorem/canon.git",
        )

    def test_full_urls_pass_through(self):
        for u in (
            "https://github.com/acme/repo.git",
            "git@github.com:acme/repo.git",
            "ssh://git@host/acme/repo.git",
            "/local/path/to/canon",
        ):
            self.assertEqual(source.normalize_repo_url(u), u)


class RepoIdTest(unittest.TestCase):
    def test_repo_id_from_url(self):
        self.assertEqual(repo_id_from_url("https://github.com/the-ai-theorem/canon.git"), "the-ai-theorem-canon")
        self.assertEqual(repo_id_from_url("git@github.com:Acme/Repo.git"), "acme-repo")
        self.assertEqual(repo_id_from_url("acme/widgets"), "acme-widgets")


class SanitizeVersionTest(unittest.TestCase):
    def test_branch_slash_becomes_dash(self):
        self.assertEqual(source.sanitize_version("feature/x"), "feature-x")
        self.assertEqual(source.sanitize_version("v1.2.3"), "v1.2.3")


class DocMetaTest(TempCase):
    def test_front_matter_title_and_description(self):
        p = self.tmp / "a.md"
        p.write_text("---\ntitle: Hello\ndescription: world\n---\n\n# Heading\n", encoding="utf-8")
        title, desc = source.doc_meta(p)
        self.assertEqual((title, desc), ("Hello", "world"))

    def test_falls_back_to_first_heading(self):
        p = self.tmp / "b.md"
        p.write_text("# Just A Heading\n\nbody\n", encoding="utf-8")
        title, _ = source.doc_meta(p)
        self.assertEqual(title, "Just A Heading")


class BuildCoreTest(TempCase):
    def test_build_core_emits_index_and_compact(self):
        tree = make_canon_source(self.tmp / "src")
        core = self.tmp / "out" / "core"
        n = source.build_core(tree, core, "v1.2.3", "git:example@v1.2.3")

        self.assertGreaterEqual(n, 3)                       # AGENTS + K01 + glossary + config
        self.assertTrue((core / "index.json").exists())
        self.assertTrue((core / "core.compact.md").exists())

        index = json.loads((core / "index.json").read_text(encoding="utf-8"))
        paths = {e["path"] for e in index}
        self.assertIn("templates/AGENTS.md", paths)

        compact = (core / "core.compact.md").read_text(encoding="utf-8")
        self.assertIn("canon-ref: v1.2.3", compact)
        self.assertIn("key: value", compact)                # yaml hoisted into machine settings


if __name__ == "__main__":
    unittest.main()
