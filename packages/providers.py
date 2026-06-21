"""Vendor agent-rules providers (port of ``lib/providers/*.sh``).

Each provider knows how to *detect* its CLI, where its rules file lives, the docs
URL describing its rules format, a one-line format hint for the authoring prompt,
and how to *invoke* the CLI to author the file. ``agents-gen`` orchestrates them:
it builds a prompt from the canon and asks a detected engine to write the file.

A provider is intentionally a tiny dataclass wrapping the per-vendor closures, so
the registry stays declarative and the call sites in :mod:`packages.agents` read
the same way the Bash ``provider_<name>_<fn>`` dispatch did.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List

from . import common


@dataclass(frozen=True)
class Provider:
    """A single vendor agent (Claude, Cursor, Gemini, Copilot, ...).

    ``invoke_fn`` receives ``(prompt_file, out_file)`` and must write the authored
    file content to ``out_file``; it returns ``True`` only on a clean, non-empty run.
    """

    name: str
    _detect: Callable[[], bool]
    _outfile: str
    _docs_url: str
    _format_hint: str
    _invoke: Callable[[Path, Path], bool]

    def detect(self) -> bool:
        """True if this vendor's CLI is available on PATH."""
        return self._detect()

    def outfile(self) -> str:
        """Repo-relative path of the rules file this vendor reads."""
        return self._outfile

    def docs_url(self) -> str:
        """Official documentation URL for this vendor's rules format."""
        return self._docs_url

    def format_hint(self) -> str:
        """One-line hint embedded in the authoring prompt."""
        return self._format_hint

    def invoke(self, prompt_file: Path, out_file: Path) -> bool:
        """Run the CLI to author ``out_file`` from ``prompt_file``; return success."""
        return self._invoke(prompt_file, out_file)


# --------------------------------------------------------------------------- #
# subprocess helpers (no shell=True; all exceptions swallowed -> False)
# --------------------------------------------------------------------------- #
def _run_stdin(cmd: List[str], prompt_file: Path, out_file: Path) -> bool:
    """Run ``cmd`` with ``prompt_file`` on STDIN, capturing stdout to ``out_file``.

    Returns True only when the command exits 0 *and* produced non-empty output.
    """
    try:
        prompt = Path(prompt_file).read_text(encoding="utf-8")
        proc = subprocess.run(
            cmd,
            input=prompt,
            text=True,
            capture_output=True,
        )
        if proc.returncode != 0:
            return False
        Path(out_file).write_text(proc.stdout, encoding="utf-8")
        return Path(out_file).stat().st_size > 0
    except Exception:  # noqa: BLE001 - any failure means "engine unavailable"
        return False


def _run_arg(cmd_prefix: List[str], prompt_file: Path, out_file: Path) -> bool:
    """Run ``cmd_prefix + [<prompt text>]``, capturing stdout to ``out_file``.

    Mirrors the shell ``gemini -p "$(cat "$1")"`` / ``copilot -p ...`` forms where the
    prompt is passed as a positional argument rather than on STDIN.
    """
    try:
        prompt = Path(prompt_file).read_text(encoding="utf-8")
        proc = subprocess.run(
            list(cmd_prefix) + [prompt],
            text=True,
            capture_output=True,
        )
        if proc.returncode != 0:
            return False
        Path(out_file).write_text(proc.stdout, encoding="utf-8")
        return Path(out_file).stat().st_size > 0
    except Exception:  # noqa: BLE001
        return False


# --------------------------------------------------------------------------- #
# per-vendor invoke closures
# --------------------------------------------------------------------------- #
def _claude_invoke(prompt_file: Path, out_file: Path) -> bool:
    # -p / --print: non-interactive; reads the prompt on stdin and prints the result.
    return _run_stdin(["claude", "-p"], prompt_file, out_file)


def _cursor_invoke(prompt_file: Path, out_file: Path) -> bool:
    if common.have("cursor-agent"):
        return _run_stdin(["cursor-agent", "-p"], prompt_file, out_file)
    return _run_stdin(["cursor", "-p"], prompt_file, out_file)


def _gemini_invoke(prompt_file: Path, out_file: Path) -> bool:
    return _run_arg(["gemini", "-p"], prompt_file, out_file)


def _copilot_invoke(prompt_file: Path, out_file: Path) -> bool:
    return _run_arg(["copilot", "-p"], prompt_file, out_file)


# --------------------------------------------------------------------------- #
# registry
# --------------------------------------------------------------------------- #
PROVIDERS: Dict[str, Provider] = {
    "claude": Provider(
        name="claude",
        _detect=lambda: common.have("claude"),
        _outfile="AGENTS.md",
        _docs_url="https://docs.claude.com/en/docs/claude-code/memory",
        _format_hint=(
            "Format: GitHub-flavored Markdown for an AGENTS.md file at the "
            "repository root."
        ),
        _invoke=_claude_invoke,
    ),
    "cursor": Provider(
        name="cursor",
        _detect=lambda: common.have("cursor-agent") or common.have("cursor"),
        _outfile=".cursor/rules/canon.mdc",
        _docs_url="https://docs.cursor.com/context/rules",
        _format_hint=(
            'Format: Cursor MDC. Begin the file with YAML frontmatter delimited '
            'by --- containing a "description:" line and "alwaysApply: true", then '
            "the Markdown rules body."
        ),
        _invoke=_cursor_invoke,
    ),
    "gemini": Provider(
        name="gemini",
        _detect=lambda: common.have("gemini"),
        _outfile="GEMINI.md",
        _docs_url=(
            "https://github.com/google-gemini/gemini-cli/blob/main/docs/index.md"
        ),
        _format_hint=(
            "Format: GitHub-flavored Markdown for a GEMINI.md file at the "
            "repository root."
        ),
        _invoke=_gemini_invoke,
    ),
    "copilot": Provider(
        name="copilot",
        _detect=lambda: common.have("copilot"),
        _outfile=".github/copilot-instructions.md",
        _docs_url=(
            "https://docs.github.com/en/copilot/customizing-copilot/"
            "adding-repository-custom-instructions-for-github-copilot"
        ),
        _format_hint=(
            "Format: GitHub-flavored Markdown for .github/copilot-instructions.md "
            "(repository custom instructions)."
        ),
        _invoke=_copilot_invoke,
    ),
}

# All built-in services (parity with AG_SERVICES_ALL).
KNOWN: List[str] = ["claude", "cursor", "gemini", "copilot"]

# Preference order when picking an engine CLI to author the file (AG_ENGINE_ORDER).
ENGINE_ORDER: List[str] = ["claude", "gemini", "cursor", "copilot"]
