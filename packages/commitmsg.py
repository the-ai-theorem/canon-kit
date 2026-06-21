"""Draft a Conventional Commits message from git working-tree changes.

This is the Python port of the Bash ``commit-msg.sh`` ``build_commit_msg`` drafter:
the kit feature behind "output a commit message when the agent's work completes". It
analyzes the changed paths (staged or the whole working tree), infers a Conventional
Commits ``type(scope):`` header, lists the paths under ``Added``/``Modified``/
``Removed``/``Renamed`` sections, and appends two ``#`` comment lines summarizing the
inference so an AI agent (or a human) fills in a precise subject line.
"""

from __future__ import annotations

from fnmatch import fnmatchcase
from pathlib import Path
from typing import List, Tuple

from . import common

# (label, status-code) groups, emitted in this order.
_GROUPS: List[Tuple[str, str]] = [
    ("Added", "A"),
    ("Modified", "M"),
    ("Removed", "D"),
    ("Renamed", "R"),
]

_DOC_PATTERNS = ("*.md", "LICENSE", "docs/*", "*/docs/*")
_TEST_PATTERNS = ("test/*", "*/test/*", "*_test.*", "*.test.*")


def _changed(root: Path, staged: bool) -> List[Tuple[str, str]]:
    """Return ``(status, path)`` pairs with status in A/M/D/R."""
    if staged:
        res = common.run(
            ["git", "-C", str(root), "diff", "--staged", "--name-status"],
            check=False,
            capture=True,
        )
        out: List[Tuple[str, str]] = []
        for line in (res.stdout or "").splitlines():
            if not line:
                continue
            fields = line.split("\t")
            s = fields[0][:1]
            if s == "R":
                # rename: destination path is the 3rd field
                path = fields[2] if len(fields) >= 3 else fields[-1]
                out.append(("R", path))
            elif s == "A":
                out.append(("A", fields[1] if len(fields) > 1 else ""))
            elif s == "D":
                out.append(("D", fields[1] if len(fields) > 1 else ""))
            else:
                out.append(("M", fields[1] if len(fields) > 1 else ""))
        return out

    res = common.run(
        ["git", "-C", str(root), "status", "--porcelain", "--untracked-files=all"],
        check=False,
        capture=True,
    )
    out = []
    for line in (res.stdout or "").splitlines():
        if not line:
            continue
        x = line[0:1]
        y = line[1:2]
        path = line[3:]
        idx = path.find(" -> ")
        if idx >= 0:
            path = path[idx + 4:]
        if x == "?":
            st = "A"
        elif x == "A" or y == "A":
            st = "A"
        elif x == "D" or y == "D":
            st = "D"
        elif x == "R":
            st = "R"
        else:
            st = "M"
        out.append((st, path))
    return out


def _group(label: str, code: str, lines: List[Tuple[str, str]]) -> str:
    body = [f"- {p}" for s, p in lines if s == code]
    if not body:
        return ""
    return f"{label}:\n" + "\n".join(body) + "\n\n"


def build_commit_msg(root: Path, staged: bool) -> str:
    """Return a Conventional Commits message skeleton for the changes under ``root``.

    Mirrors the Bash ``build_commit_msg``: warns and returns ``""`` when there is
    nothing to summarize.
    """
    lines = _changed(root, staged)
    if not lines:
        common.warn("no changes to summarize")
        return ""

    n_a = sum(1 for s, _ in lines if s == "A")
    n_m = sum(1 for s, _ in lines if s == "M")
    n_d = sum(1 for s, _ in lines if s == "D")
    n_r = sum(1 for s, _ in lines if s == "R")

    paths = [p for _, p in lines if p]

    # type inference (Conventional Commits)
    all_docs = all(any(fnmatchcase(p, pat) for pat in _DOC_PATTERNS) for p in paths)
    all_test = all(any(fnmatchcase(p, pat) for pat in _TEST_PATTERNS) for p in paths)

    if all_docs:
        ctype = "docs"
    elif all_test:
        ctype = "test"
    elif n_a > 0 and n_a >= n_m:
        ctype = "feat"
    elif n_d > 0:
        ctype = "refactor"
    else:
        ctype = "chore"

    # scope = the single common top-level dir, else omitted
    top_dirs = sorted({p.split("/", 1)[0] for p in paths if "/" in p})
    scopestr = f"({top_dirs[0]})" if len(top_dirs) == 1 else ""

    parts: List[str] = []
    parts.append(
        f"{ctype}{scopestr}: <summary — replace with an imperative one-line "
        f"description>\n\n"
    )
    for label, code in _GROUPS:
        parts.append(_group(label, code, lines))
    parts.append(
        f"# canon-kit commit-msg — inferred type={ctype} "
        f"scope={scopestr or 'none'} | A={n_a} M={n_m} D={n_d} R={n_r}\n"
    )
    parts.append(
        "# Conventional Commits; subject <=72 chars, imperative mood. "
        "Replace <summary>.\n"
    )
    return "".join(parts)
