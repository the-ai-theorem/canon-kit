"""Generate vendor-native agent rules from the installed canon.

Port of ``lib/agents-gen.sh``. The chosen vendor agent READS the canon (plus a
snapshot of the target service's own docs) and AUTHORS its rules file; the kit only
orchestrates. This is how "an agent, not a human, writes AGENTS.md/rules from the
canon" is realized.

Dynamic docs optimization: for every target the prompt carries the service's docs
URL and, when reachable, a trimmed text snapshot — so the engine optimizes the
file's format/location to the service's *current* documentation. Services not in the
built-in list are supported as "custom" targets: the user supplies a docs URL (and
optional output path) and the same machinery applies.
"""

from __future__ import annotations

import html
import os
import re
import tempfile
from pathlib import Path
from typing import Optional

from . import common
from .config import Config
from .providers import ENGINE_ORDER, KNOWN, PROVIDERS


def _truthy(value: object) -> bool:
    """Treat JSON ``True`` and the string ``"true"`` as true (config values vary)."""
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() == "true"


class AgentRulesGenerator:
    """Resolve targets, build prompts, and write per-service agent-rules files."""

    def __init__(self, cfg: Config, core_dir: Path, project_root: Path) -> None:
        self.cfg = cfg
        self.core_dir = Path(core_dir)
        self.project_root = Path(project_root)

    # ---- per-target resolvers (known providers OR custom services) -------- #
    def is_known(self, svc: str) -> bool:
        """True if ``svc`` is one of the built-in providers."""
        return svc in KNOWN

    def outfile(self, svc: str) -> str:
        """Repo-relative output path for ``svc`` (provider default or config)."""
        if self.is_known(svc):
            return PROVIDERS[svc].outfile()
        return self.cfg.get(f"service.{svc}.outfile", f".theorem/agents/{svc}.md")

    def docs_url(self, svc: str) -> str:
        """Docs URL for ``svc`` — config override wins, then provider default."""
        url = self.cfg.get(f"service.{svc}.url", "") or ""
        if not url and self.is_known(svc):
            url = PROVIDERS[svc].docs_url()
        return url

    def format_hint(self, svc: str) -> str:
        """One-line format hint for ``svc`` (provider default or generic)."""
        if self.is_known(svc):
            return PROVIDERS[svc].format_hint()
        return (
            'Format: determine the correct rules-file format and conventions for '
            f'the "{svc}" agent from its documentation (see the docs snapshot/URL '
            "below)."
        )

    def pick_engine(self, svc: str) -> Optional[str]:
        """Service name whose CLI will author the file, or ``None`` if none detected.

        Prefer the target's own CLI; otherwise the first detected engine in
        ``ENGINE_ORDER``.
        """
        if self.is_known(svc) and PROVIDERS[svc].detect():
            return svc
        for engine in ENGINE_ORDER:
            if PROVIDERS[engine].detect():
                return engine
        return None

    # ---- docs snapshot ---------------------------------------------------- #
    def fetch_docs(self, url: str) -> str:
        """Return a trimmed text snapshot of ``url`` docs, or ``""`` when unavailable.

        Honors a hard off-switch (``THEOREM_DOCS_FETCH=0``), an empty URL, and the
        ``agents.docs_fetch`` config toggle. Performs a crude HTML->text reduction and
        truncates to ``agents.docs_max_bytes``.
        """
        if os.environ.get("THEOREM_DOCS_FETCH", "") == "0":
            return ""
        if not url:
            return ""
        if not _truthy(self.cfg.get("agents.docs_fetch", True)):
            return ""
        try:
            max_bytes = int(self.cfg.get("agents.docs_max_bytes", 8000))
        except (TypeError, ValueError):
            max_bytes = 8000

        try:
            with tempfile.TemporaryDirectory() as tmp:
                raw_path = Path(tmp) / "docs.raw"
                try:
                    common.download(url, raw_path)
                except Exception:  # noqa: BLE001 - network/IO failure -> no snapshot
                    return ""
                raw = raw_path.read_text(encoding="utf-8", errors="replace")

            # crude HTML->text: drop script/style blocks, strip tags, unescape.
            text = re.sub(
                r"<script[^>]*>.*?</script>", "", raw, flags=re.IGNORECASE | re.DOTALL
            )
            text = re.sub(
                r"<style[^>]*>.*?</style>", "", text, flags=re.IGNORECASE | re.DOTALL
            )
            text = re.sub(r"<[^>]*>", "", text)
            text = html.unescape(text)
            # squeeze runs of blank lines down to a single blank line.
            text = re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", text)
            # truncate to max bytes (UTF-8), mirroring `head -c`.
            encoded = text.encode("utf-8")[:max_bytes]
            return encoded.decode("utf-8", errors="ignore")
        except Exception:  # noqa: BLE001 - any failure -> no snapshot
            return ""

    # ---- prompt ----------------------------------------------------------- #
    def build_prompt(self, svc: str) -> str:
        """Build the full authoring prompt for ``svc`` (canon + docs snapshot)."""
        lp = self.cfg.get("language.primary", "en-US") or "en-US"
        ld = self.cfg.get("language.docs", "en-US") or "en-US"
        url = self.docs_url(svc)
        hint = self.format_hint(svc)
        url_display = url if url else "<none provided>"

        head = f"""You are bootstrapping the AI-agent rules for a software repository that has adopted
the "the-ai-theorem" canon. The canon (included below) is the AUTHORITATIVE set of
rules and restrictions every agent working in this repo must obey.

WHY THE CANON EXISTS: it lets a user who does NOT know AI-agent theory, prompting
technique, or the latest best practices still get optimal results. It distills proven
human-AI collaboration practices into rules the agent applies AUTOMATICALLY. Author the
rules file so the "{svc}" agent behaves like an expert collaborator by default, without
the user having to prompt for it.

TASK: Author the contents of the agent-rules file for the "{svc}" coding agent,
optimized for how "{svc}" actually loads and applies rules per its current docs.

Hard requirements for what you write:
1. State that this project adopts the the-ai-theorem canon and that the agent MUST load
   the canon before acting. The project stores only .theorem/manifest.json; its
   "core_path" key is an absolute path into the shared ~/.theorem cache, regenerated per
   machine by "tait install" (do NOT hardcode it). Resolve core_path from the manifest,
   then load: full context <core_path>/core.compact.md; selective <core_path>/index.json
   then the referenced <core_path>/raw/<doc> files. (If a local .theorem/core/ exists,
   it may be read directly.)
2. Encode the canon load priority (AGENTS L1: AGENTS.md, then theorem-config.md,
   then glossary/_INDEX.md, then knowledge/*, then domain/<name>/*).
3. Encode the language policy: reply to the user in "{lp}"; write _docs_/ artifacts
   in "{ld}"; keep code identifiers and commit messages in English. theorem-config.md
   is the source of truth and wins on any language conflict.
4. Treat the canon rules as binding restrictions (external-evidence R1-R4,
   abbreviation expansion on first use, no emoji unless explicitly asked).
5. On task completion, end with a Conventional Commits message; the repo provides
   "tait commit-msg" to draft it.
6. Long-term memory: BEFORE acting, recall relevant past lessons with
   "tait memory search <topic>" (and read .theorem/memory/). When you
   learn something reusable (a gotcha, a fix pattern, a project constraint), record it
   with "tait memory add --title \\"...\\" \\"<lesson>\\"" — it syncs to a
   shared global store so future sessions and other projects can reuse it.
7. Clarify-first protocol (underspecified requests): when the user's request is missing
   the information, constraints, or decisions needed to do it correctly, the agent MUST
   ask targeted clarifying questions BEFORE acting — never silently guess or proceed on
   unstated assumptions. Ask ONLY when the answer changes the outcome, risk, cost,
   public-facing behavior, an irreversible action, security/data exposure, or the
   architecture/scope; otherwise proceed and state the assumption you made in one line.
   Keep the questions few and high-signal, batch them in one turn, propose a sensible
   default for each, scale the bar to cost (a one-line edit needs none; an irreversible
   or outward-facing action needs explicit confirmation), and once enough is known,
   proceed without further nagging. This is a binding canon behavior, not optional
   politeness — it is the main reason a brief human prompt still yields expert-quality
   work.

{hint}

Optimize to the "{svc}" service's official documentation. Its docs URL is:
  {url_display}
Use the docs snapshot below (and, if you can browse, the live URL) to choose the
correct file location, frontmatter, and section conventions for "{svc}".

Output ONLY the file content. No preamble, no explanation, and do not wrap the
whole file in a code fence.
"""

        if self.outfile(svc) == "AGENTS.md":
            head += (
                "\nIMPORTANT: the output file is AGENTS.md, but Claude Code loads "
                "CLAUDE.md,\nnot AGENTS.md. Include a short, visible note in the file "
                "telling the user that\nto apply these rules in Claude Code they must "
                "create a CLAUDE.md at the repo\nroot whose only line is `@AGENTS.md` "
                "(importing this file).\n"
            )

        parts = [head]

        snapshot = self.fetch_docs(url)
        if snapshot:
            parts.append(
                f"\n==================== {svc} DOCS (snapshot, may be truncated) "
                "====================\n"
            )
            parts.append(snapshot)
            parts.append(
                "\n==================== END DOCS ====================\n"
            )

        parts.append(
            "\n==================== CANON (authoritative) ====================\n"
        )
        compact = self.core_dir / "core.compact.md"
        if compact.is_file():
            parts.append(compact.read_text(encoding="utf-8", errors="replace"))
        parts.append(
            "\n==================== END CANON ====================\n"
        )
        return "".join(parts)

    # ---- deterministic fallback (no engine CLI available) ----------------- #
    def fallback_text(self, svc: str) -> str:
        """Deterministic rules-file content when no engine CLI is available."""
        lp = self.cfg.get("language.primary", "en-US") or "en-US"
        ld = self.cfg.get("language.docs", "en-US") or "en-US"
        url = self.docs_url(svc)
        url_display = url if url else "n/a"

        out = []
        if svc == "cursor":
            out.append(
                "---\n"
                "description: the-ai-theorem canon — binding rules for this repo\n"
                "alwaysApply: true\n"
                "---\n"
            )

        out.append(
            "# AGENTS — the-ai-theorem canon (auto-generated)\n"
            "\n"
            "This project adopts the **the-ai-theorem canon**, installed under "
            "`.theorem/`.\n"
            "The canon is the authoritative set of rules and restrictions for every "
            "AI agent here.\n"
            "It distills proven human-AI collaboration practices so that even a brief "
            "or\n"
            "under-specified request yields expert-quality results — apply it "
            "automatically,\n"
            "without waiting to be asked.\n"
            "\n"
            "## Load before acting\n"
            "The canon lives in the shared cache; this project records its location in\n"
            "`.theorem/manifest.json` as `core_path` (an absolute path, regenerated per "
            "machine\n"
            "by `tait install`). Resolve `core_path` from the manifest, then load:\n"
            "- Full context: `<core_path>/core.compact.md`\n"
            "- Selective: `<core_path>/index.json` -> individual "
            "`<core_path>/raw/<doc>`\n"
            "- Installed domains: `.theorem/domains/`\n"
            "\n"
            "## Load priority (canon L1)\n"
            "1. This file  2. `theorem-config.md`  3. `glossary/_INDEX.md`  "
            "4. `knowledge/*`  5. `domain/<name>/*`\n"
        )
        if self.outfile(svc) == "AGENTS.md":
            out.append(
                "\n> **Claude Code users:** Claude Code loads `CLAUDE.md`, not "
                "`AGENTS.md`.\n"
                "> To apply these rules in Claude Code, create a `CLAUDE.md` at the repo "
                "root\n"
                "> whose only line imports this file:\n"
                "> ```\n"
                "> @AGENTS.md\n"
                "> ```\n"
            )
        out.append(
            f"\n## Language policy\n- Reply to the user in **{lp}**; write _docs_/ "
            f"artifacts in **{ld}**; keep code identifiers and commit messages in "
            "English.\n- theorem-config.md (Section A YAML) is the source of truth "
            "and wins on any conflict.\n"
        )
        out.append(
            "\n"
            "## Clarify first when the request is underspecified\n"
            "- If the request is missing the information, constraints, or decisions "
            "needed to\n"
            "  do it correctly, **ask targeted clarifying questions BEFORE acting** — "
            "never\n"
            "  silently guess or proceed on unstated assumptions.\n"
            "- Ask ONLY when the answer changes the outcome, risk, cost, public-facing\n"
            "  behavior, an irreversible action, security/data exposure, or "
            "architecture/scope;\n"
            "  otherwise proceed and state the assumption you made in one line.\n"
            "- Keep questions few and high-signal, batch them in one turn, and propose a\n"
            "  sensible default for each. Scale the bar to cost (a one-line edit needs "
            "none;\n"
            "  an irreversible or outward-facing action needs explicit confirmation).\n"
            "- Once enough is known, proceed without further nagging.\n"
        )
        out.append(
            "\n"
            "## Binding restrictions (from canon)\n"
            "- External-evidence rules R1-R4 (>=2 sources, spec wins, official "
            "first, mark unverified).\n"
            "- Expand abbreviations on first use (source: `glossary/`).\n"
            "- No emoji unless the user explicitly asks.\n"
            "\n"
            "## Long-term memory\n"
            "- BEFORE acting, recall past lessons: `tait memory "
            "search <topic>`\n"
            "  (lessons live under `.theorem/memory/`).\n"
            "- When you learn something reusable, record it:\n"
            '  `tait memory add --title "..." "<lesson>"`. It syncs '
            "to a shared\n"
            "  global store (GitHub/S3/...) so future sessions and other projects "
            "can reuse it.\n"
            "\n"
            "## On task completion\n"
            "End with a Conventional Commits message. Draft it with:\n"
            "```\n"
            "tait commit-msg\n"
            "```\n"
        )
        out.append(
            f"\n<!-- Generated by canon-kit deterministic fallback (no engine CLI). "
            f"Service: {svc}. Docs: {url_display} -->\n"
        )
        return "".join(out)

    # ---- orchestration ---------------------------------------------------- #
    def generate(self, svc: str, dry_run: bool = False, force: bool = False) -> None:
        """Author (or fall back to) the rules file for ``svc`` under the project root."""
        outrel = self.outfile(svc)
        out = self.project_root / outrel

        engine = self.pick_engine(svc)
        content: str
        if engine:
            with tempfile.TemporaryDirectory() as tmp:
                promptf = Path(tmp) / "prompt.txt"
                contentf = Path(tmp) / "content.txt"
                promptf.write_text(self.build_prompt(svc), encoding="utf-8")
                ok = PROVIDERS[engine].invoke(promptf, contentf)
                if ok and contentf.is_file() and contentf.stat().st_size > 0:
                    content = contentf.read_text(encoding="utf-8")
                    if engine == svc:
                        mode = f"agent: {svc} CLI"
                    else:
                        mode = f"agent: {engine} CLI (engine for {svc})"
                else:
                    common.warn(
                        f"{engine} CLI failed/empty for '{svc}' — using "
                        "deterministic fallback"
                    )
                    content = self.fallback_text(svc)
                    mode = "deterministic fallback"
        else:
            content = self.fallback_text(svc)
            mode = "deterministic fallback (no engine CLI detected)"

        nbytes = len(content.encode("utf-8"))
        if dry_run:
            common.log(f"[dry-run] {svc} -> {outrel} via {mode} ({nbytes} bytes)")
            return

        out.parent.mkdir(parents=True, exist_ok=True)
        if out.exists() and not force:
            (out.parent / (out.name + ".bak")).write_bytes(out.read_bytes())
            common.warn(f"backed up existing {outrel} -> {outrel}.bak")
        out.write_text(content, encoding="utf-8")
        common.log(f"wrote {outrel} ({svc}) via {mode}")

    # ---- custom service registration -------------------------------------- #
    def register_custom(self, svc: str, url: str, outfile: str = "") -> None:
        """Record a typed custom service (docs URL + optional output path) in config."""
        if not svc:
            common.die("custom service needs a name")
        if not url:
            common.die(f"custom service '{svc}' needs a docs URL")
        self.cfg.set(f"service.{svc}.url", url)
        self.cfg.set(f"service.{svc}.custom", True)
        if outfile:
            self.cfg.set(f"service.{svc}.outfile", outfile)
