"""`tait init` agent-rules generation: the canon's purpose framing and the
clarify-first protocol must land in BOTH the engine prompt and the deterministic
fallback, for known and custom services."""

import os as _os, sys as _sys

_sys.path[:0] = [
    p
    for p in (
        _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),  # repo root
        _os.path.dirname(_os.path.abspath(__file__)),  # this test dir
    )
    if p not in _sys.path
]

from _support import TempCase

from packages import common
from packages.agents import AgentRulesGenerator
from packages.cli import _core_dir
from packages.config import Config
from packages.project import Project


class AgentRulesContentTest(TempCase):
    def _gen(self) -> AgentRulesGenerator:
        cfg = Config(self.tmp / "config.json")
        core = self.tmp / "core"
        core.mkdir(parents=True, exist_ok=True)
        (core / "core.compact.md").write_text("# canon\n\nbody\n", encoding="utf-8")
        # No engine CLI fetch during tests.
        _os.environ["THEOREM_DOCS_FETCH"] = "0"
        self.addCleanup(lambda: _os.environ.pop("THEOREM_DOCS_FETCH", None))
        return AgentRulesGenerator(cfg, core, self.tmp / "proj")

    def test_prompt_carries_purpose_and_clarify_first(self) -> None:
        prompt = self._gen().build_prompt("claude")
        low = prompt.lower()
        # Goals #1-#3: canon as expert onboarding for a non-expert user.
        self.assertIn("does not know ai-agent theory", low)
        self.assertIn("expert collaborator", low)
        # Goal #4: clarify-first protocol is a hard requirement.
        self.assertIn("clarify-first", low)
        self.assertIn("ask targeted clarifying questions before acting", low)

    def test_fallback_carries_clarify_first_for_known_service(self) -> None:
        text = self._gen().fallback_text("claude")
        low = text.lower()
        self.assertIn("clarify first when the request is underspecified", low)
        self.assertIn("ask targeted clarifying questions before acting", low)
        self.assertIn("expert-quality results", low)

    def test_generated_rules_resolve_core_via_manifest_not_local_dir(self) -> None:
        # The project has no local .theorem/core/ (only manifest.json with core_path),
        # so generated rules must resolve the canon via the manifest, never a bare
        # `.theorem/core/core.compact.md` literal that does not exist at runtime.
        text = self._gen().fallback_text("claude")
        self.assertIn("core_path", text)
        self.assertIn(".theorem/manifest.json", text)
        self.assertNotIn(".theorem/core/core.compact.md", text)
        prompt = self._gen().build_prompt("claude")
        self.assertIn("core_path", prompt)
        self.assertNotIn(".theorem/core/core.compact.md", prompt)

    def test_fallback_carries_clarify_first_for_custom_service(self) -> None:
        # An unknown/custom service still gets the same binding behavior.
        text = self._gen().fallback_text("acme-bot")
        self.assertIn("Clarify first when the request is underspecified", text)

    def test_agents_md_carries_claude_code_import_note(self) -> None:
        # claude's outfile is AGENTS.md, which Claude Code does NOT auto-load; the
        # generated file must tell the user to create a CLAUDE.md importing it.
        gen = self._gen()
        self.assertEqual(gen.outfile("claude"), "AGENTS.md")
        text = gen.fallback_text("claude")
        self.assertIn("Claude Code loads `CLAUDE.md`, not `AGENTS.md`", text)
        self.assertIn("@AGENTS.md", text)
        prompt = gen.build_prompt("claude")
        self.assertIn("Claude Code loads CLAUDE.md", prompt)
        # cursor uses its own outfile, so it must NOT carry the AGENTS.md note.
        self.assertNotIn("@AGENTS.md", gen.fallback_text("cursor"))

    def test_core_dir_guides_install_when_canon_core_missing(self) -> None:
        # A project whose manifest points at a core_path with no built canon must get an
        # actionable "install first" error, not generate rules against a missing canon.
        proj_root = self.tmp / "proj"
        (proj_root / ".theorem").mkdir(parents=True)
        common.write_json(
            proj_root / ".theorem" / "manifest.json",
            {
                "canon_repo": "the-ai-theorem/canon",
                "core_path": str(self.tmp / "global" / "missing" / "core"),
            },
        )
        with self.assertRaises(common.TheoremError) as ctx:
            _core_dir(Project(proj_root))
        msg = str(ctx.exception)
        self.assertIn("canon core not found", msg)
        self.assertIn("tait install the-ai-theorem/canon", msg)


if __name__ == "__main__":
    import unittest

    unittest.main()
