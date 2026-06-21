"""Input-translation token gateway (Python port of ``lib/translate.sh``).

Translates non-English user input to English with a CHEAP, fast model before it
reaches the main (expensive) agent, to minimize tokens. Pure-ASCII input is
assumed to be English and passes straight through with NO model call. The backend
and model are configurable in ``.theorem/config.json`` (``translate.*`` keys).

Token discipline: only obviously non-English (non-ASCII) input triggers a backend
call, and that call uses the cheapest configured model. On any failure the original
input passes through unchanged (the canon's language-fallback policy) — the gateway
never drops or blocks input.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path
from typing import Optional

from . import common
from .config import Config


def _is_true(value: object) -> bool:
    """Treat JSON bool ``True`` and legacy string ``"true"`` as truthy."""
    if isinstance(value, bool):
        return value
    return isinstance(value, str) and value.strip().lower() == "true"


def _has_nonascii(text: str) -> bool:
    """True if ``text`` contains any byte outside printable ASCII.

    Mirrors the shell ``grep '[^ -~]'``: printable ASCII is ``0x20``..``0x7E``;
    common whitespace (``\\n``, ``\\t``, ``\\r``) is also treated as ASCII so that
    plain multi-line English does not trigger a backend call.
    """
    for ch in text:
        o = ord(ch)
        if o in (0x09, 0x0A, 0x0D):
            continue
        if o < 0x20 or o > 0x7E:
            return True
    return False


class TranslateGateway:
    def __init__(self, cfg: Config, cache_dir: Optional[Path] = None) -> None:
        self.cfg = cfg
        self.cache_dir = Path(cache_dir) if cache_dir is not None else None

    # ------------------------------------------------------------------ #
    # config helpers
    # ------------------------------------------------------------------ #
    def _target(self) -> str:
        return os.environ.get("TR_TARGET") or self.cfg.get("translate.target", "en")

    def _instr(self) -> str:
        target = self._target()
        return (
            f"Translate the following text to {target} (English). If it is already "
            f"in {target}, return it verbatim. Output ONLY the translation — no "
            "preamble, quotes, or explanation."
        )

    # ------------------------------------------------------------------ #
    # backend dispatch
    # ------------------------------------------------------------------ #
    def _backend(self, text: str) -> Optional[str]:
        """Run the configured backend; return English text, or ``None`` on failure."""
        backend = self.cfg.get("translate.backend", "claude-haiku")
        model = self.cfg.get("translate.model", "") or ""
        instr = self._instr()

        try:
            if backend in ("claude-haiku", "claude"):
                if not common.have("claude"):
                    return None
                if not model:
                    model = "claude-haiku-4-5"
                res = subprocess.run(
                    ["claude", "-p", "--model", model],
                    input=f"{instr}\n\n{text}\n",
                    text=True,
                    capture_output=True,
                )
                if res.returncode != 0:
                    return None
                return (res.stdout or "").strip()

            if backend in ("gemini-flash", "gemini"):
                if not common.have("gemini"):
                    return None
                if not model:
                    model = "gemini-2.5-flash"
                res = common.run(
                    ["gemini", "-m", model, "-p", f"{instr}\n\n{text}"],
                    check=False,
                    capture=True,
                )
                if res.returncode != 0:
                    return None
                return res.stdout

            if backend == "cmd":
                c = self.cfg.get("translate.cmd", "") or ""
                if not c:
                    return None
                # the ONE place a shell command is allowed
                res = subprocess.run(
                    c, shell=True, input=text, text=True, capture_output=True
                )
                if res.returncode != 0:
                    return None
                return res.stdout

            return None
        except Exception:  # noqa: BLE001 - any backend failure -> passthrough
            return None

    # ------------------------------------------------------------------ #
    # gateway
    # ------------------------------------------------------------------ #
    def gateway(self, text: str) -> str:
        """Return English text, or the original on passthrough/failure."""
        # disabled -> passthrough, no model call
        if not _is_true(self.cfg.get("translate.enabled", False)):
            return text

        # already (assumed) English -> passthrough, no model call
        if not _has_nonascii(text):
            return text

        caching = _is_true(self.cfg.get("translate.cache", True)) and self.cache_dir is not None
        cache_file: Optional[Path] = None
        if caching:
            key = hashlib.sha256(text.encode("utf-8")).hexdigest()
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            cache_file = self.cache_dir / key
            if cache_file.is_file():
                return cache_file.read_text(encoding="utf-8")

        out = self._backend(text)
        if not out:
            common.warn(
                "translation backend unavailable/empty — passing original input through"
            )
            return text

        if cache_file is not None:
            cache_file.write_text(out, encoding="utf-8")
        return out
