"""Fetch a source repo and transform it into an AI-optimized ``core``.

This is the Python port of the Bash ``layout.sh`` + ``fetch-canon.sh`` +
``build-core.sh`` trio. It encodes the single *independence contract*: a source repo
ships pure content in a conventional layout; the kit reads it here and never requires the
source to know anything about ``.theorem/``.

Acquisition order (cross-platform, no curl/wget needed):
  1. ``local`` path / ``$CANON_LOCAL``   — dev / offline
  2. ``git clone``                        — any repo URL, when git is on PATH
  3. GitHub source tarball via urllib     — fallback when git is absent (github.com only)
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import List, Optional, Tuple

from . import common


# --------------------------------------------------------------------------- #
# layout convention (overridable via environment, mirroring layout.sh)
# --------------------------------------------------------------------------- #
class LayoutConfig:
    def __init__(
        self,
        core_dirs: List[str],
        core_files: List[str],
        domain_dir: str,
    ) -> None:
        self.core_dirs = core_dirs
        self.core_files = core_files
        self.domain_dir = domain_dir

    @classmethod
    def from_env(cls) -> "LayoutConfig":
        def split(name: str, default: List[str]) -> List[str]:
            raw = os.environ.get(name)
            return raw.split() if raw else list(default)

        return cls(
            core_dirs=split("CANON_CORE_DIRS", ["templates", "knowledge", "glossary"]),
            core_files=split("CANON_CORE_FILES", ["theorem-config.md"]),
            domain_dir=os.environ.get("CANON_DOMAIN_DIR", "domain"),
        )

    def domain_dir_in(self, root: Path) -> Optional[str]:
        for name in (self.domain_dir, "domains"):
            if (root / name).is_dir():
                return name
        return None


def sanitize_version(ref: str) -> str:
    """Make a ref safe as a single path component (``feature/x`` -> ``feature-x``).

    This is a *display label* and a *fallback* cache key only. The cache is keyed by the
    immutable commit SHA when it can be resolved (see ``commit_from_tree`` /
    ``release.resolve_commit``); ``sanitize_version`` is used as the key solely when the
    commit is unknowable (local trees, offline non-git installs).
    """
    return re.sub(r"[^A-Za-z0-9._-]+", "-", ref).strip("-") or "version"


_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")


def commit_from_tree(tree: Path) -> Optional[str]:
    """Return the 40-hex commit SHA a fetched ``tree`` is checked out at, or ``None``.

    Works only for a git-cloned tree (``tree/.git`` present) with git on PATH; a GitHub
    tarball extract or a local directory has no commit identity and yields ``None``.
    """
    if not (tree / ".git").exists() or not common.have("git"):
        return None
    res = common.run(
        ["git", "-C", str(tree), "rev-parse", "HEAD"], check=False, capture=True
    )
    sha = (res.stdout or "").strip() if res.returncode == 0 else ""
    return sha.lower() if _SHA_RE.match(sha) else None


def normalize_repo_url(url: str) -> str:
    """Expand a bare ``owner/name`` slug to a GitHub URL; pass everything else through.

    Full URLs (``https://``, ``git@``, ``ssh://``) and local-looking paths are returned
    unchanged — only the convenience ``owner/name`` form is rewritten.
    """
    s = url.strip()
    if "://" in s or s.startswith("git@"):
        return s
    if re.fullmatch(r"[\w.-]+/[\w.-]+", s):
        return f"https://github.com/{s}.git"
    return s


# --------------------------------------------------------------------------- #
# fetch
# --------------------------------------------------------------------------- #
def _github_owner_name(url: str) -> Optional[Tuple[str, str]]:
    s = re.sub(r"\.git/?$", "", url.strip())
    m = re.search(r"github\.com[/:]([^/]+)/([^/]+?)/?$", s)
    return (m.group(1), m.group(2)) if m else None


def _git_fetch(
    url: str, ref: str, workdir: Path, explicit_ref: bool
) -> Tuple[Path, str, str]:
    tree = workdir / "tree"

    candidates = [ref] if explicit_ref else [ref, "master"]
    for cand in candidates:
        shutil.rmtree(tree, ignore_errors=True)
        res = common.run(
            ["git", "clone", "--depth", "1", "--branch", cand, url, str(tree)],
            check=False,
            capture=True,
        )
        if res.returncode == 0:
            return tree, f"git:{url}@{cand}", cand

    # default-branch clone (then checkout an explicit ref if one was requested)
    shutil.rmtree(tree, ignore_errors=True)
    res = common.run(["git", "clone", "--depth", "1", url, str(tree)], check=False, capture=True)
    if res.returncode != 0:
        common.die(f"git clone failed for {url}: {(res.stderr or '').strip()}")

    if explicit_ref:
        common.run(
            ["git", "-C", str(tree), "fetch", "--depth", "1", "origin", ref],
            check=False,
            capture=True,
        )
        co = common.run(["git", "-C", str(tree), "checkout", ref], check=False, capture=True)
        if co.returncode != 0:
            common.die(f"ref '{ref}' not found in {url}")
        return tree, f"git:{url}@{ref}", ref

    head = common.run(
        ["git", "-C", str(tree), "rev-parse", "--abbrev-ref", "HEAD"],
        check=False,
        capture=True,
    )
    branch = head.stdout.strip() if head.returncode == 0 and head.stdout.strip() else "main"
    return tree, f"git:{url}@{branch}", branch


def _tarball_fetch(
    url: str, ref: str, workdir: Path, explicit_ref: bool
) -> Tuple[Path, str, str]:
    owner_name = _github_owner_name(url)
    if not owner_name:
        common.die(
            "git is not installed and the URL is not a github.com repo — "
            "install git to fetch arbitrary repositories"
        )
    owner, name = owner_name
    tree = workdir / "tree"

    def tarball_url(r: str) -> str:
        kind = "tags" if re.match(r"^v?[0-9]", r) else "heads"
        return f"https://github.com/{owner}/{name}/archive/refs/{kind}/{r}.tar.gz"

    candidates = [ref] if explicit_ref else [ref, "master"]
    last_err: Optional[Exception] = None
    for cand in candidates:
        tgz = workdir / "src.tar.gz"
        try:
            common.download(tarball_url(cand), tgz)
        except Exception as exc:  # noqa: BLE001 - try the next candidate
            last_err = exc
            continue
        shutil.rmtree(tree, ignore_errors=True)
        common.extract_tar(tgz, tree, strip=1)
        return tree, tarball_url(cand), cand

    common.die(f"could not download {url} at ref '{ref}': {last_err}")


def fetch_source(
    url: str,
    ref: str,
    workdir: Path,
    local: Optional[str] = None,
    explicit_ref: bool = False,
) -> Tuple[Path, str, str]:
    """Return ``(tree_path, source_description, resolved_ref)``."""
    local_path = local or os.environ.get("CANON_LOCAL")
    if local_path:
        p = Path(local_path).expanduser()
        if not p.is_dir():
            common.die(f"local source is not a directory: {p}")
        common.log(f"using local source: {p}")
        return p, f"local:{p}", ref

    if common.have("git"):
        return _git_fetch(url, ref, workdir, explicit_ref)
    common.warn("git not found — falling back to GitHub source tarball")
    return _tarball_fetch(url, ref, workdir, explicit_ref)


# --------------------------------------------------------------------------- #
# document metadata + index
# --------------------------------------------------------------------------- #
def _strip_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def doc_meta(path: Path) -> Tuple[str, str]:
    """Extract ``(title, description)`` from YAML front-matter.

    Falls back to the first ``# `` heading for the title, mirroring the Bash helper.
    """
    title = ""
    desc = ""
    first_heading = ""
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()

    if lines and lines[0].strip() == "---":
        for line in lines[1:]:
            if line.strip() == "---":
                break
            if line.startswith("title:") and not title:
                title = _strip_quotes(line[len("title:"):])
            elif line.startswith("description:") and not desc:
                desc = _strip_quotes(line[len("description:"):])

    for line in lines:
        if line.startswith("# "):
            first_heading = line[2:].strip()
            break

    if not title:
        title = first_heading
    return title, desc


def _md_files(root: Path) -> List[Path]:
    return sorted(
        root.rglob("*.md"),
        key=lambda p: str(p.relative_to(root)).replace(os.sep, "/"),
    )


def emit_index(raw_root: Path) -> List[dict]:
    entries: List[dict] = []
    for f in _md_files(raw_root):
        rel = str(f.relative_to(raw_root)).replace(os.sep, "/")
        title, desc = doc_meta(f)
        entries.append(
            {
                "path": rel,
                "title": title,
                "description": desc,
                "bytes": f.stat().st_size,
            }
        )
    return entries


# --------------------------------------------------------------------------- #
# compact bundle
# --------------------------------------------------------------------------- #
def _extract_yaml_inner(path: Path) -> List[str]:
    inner: List[str] = []
    in_block = False
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if not in_block and stripped == "```yaml":
            in_block = True
            continue
        if in_block and stripped == "```":
            in_block = False
            continue
        if in_block:
            inner.append(line)
    return inner


def build_compact(raw_root: Path, ref: str, source: str) -> str:
    files = _md_files(raw_root)
    rels = [str(f.relative_to(raw_root)).replace(os.sep, "/") for f in files]

    out: List[str] = []
    out.append("# canon — compact bundle (AI-optimized)\n\n")
    out.append("<!-- GENERATED by canon-kit. Do not hand-edit; run `tait update`. -->\n")
    out.append(f"<!-- canon-ref: {ref} -->\n")
    out.append(f"<!-- canon-source: {source} -->\n\n")
    out.append(
        "Flattened, deterministically-ordered concatenation of the canon under "
        "`core/raw/`, for loading into an AI context window. Machine-readable settings "
        "are hoisted first; full documents follow with `canon:file` delimiters.\n\n"
    )
    out.append("## Machine settings (canon)\n\n")
    out.append("Every fenced `yaml` block found in the canon, hoisted for fast parsing.\n\n")

    had_yaml = False
    for f, rel in zip(files, rels):
        inner = _extract_yaml_inner(f)
        if inner:
            had_yaml = True
            out.append(f"<!-- yaml from: {rel} -->\n```yaml\n")
            out.append("\n".join(inner) + "\n")
            out.append("```\n\n")
    if not had_yaml:
        out.append("_None found._\n\n")

    out.append("---\n\n## Table of contents\n\n")
    for rel in rels:
        out.append(f"- `{rel}`\n")
    out.append("\n---\n\n## Documents\n\n")

    for f, rel in zip(files, rels):
        out.append(f"<!-- ===== canon:file path={rel} ===== -->\n\n")
        out.append(f.read_text(encoding="utf-8", errors="replace"))
        out.append("\n\n")

    return "".join(out)


# --------------------------------------------------------------------------- #
# build core
# --------------------------------------------------------------------------- #
def build_core(
    tree: Path,
    core_dir: Path,
    ref: str,
    source: str,
    layout: Optional[LayoutConfig] = None,
) -> int:
    """Build ``core/{raw,index.json,core.compact.md}`` from a source ``tree``.

    Returns the number of Markdown docs included in the core.
    """
    layout = layout or LayoutConfig.from_env()
    raw = core_dir / "raw"
    if core_dir.exists():
        shutil.rmtree(core_dir)
    raw.mkdir(parents=True)

    for d in layout.core_dirs:
        src = tree / d
        if src.is_dir():
            shutil.copytree(src, raw / d)
        else:
            common.warn(f"source has no '{d}/' — skipping")

    for fname in layout.core_files:
        src = tree / fname
        if src.is_file():
            shutil.copy2(src, raw / fname)
        else:
            common.warn(f"source has no '{fname}' — skipping")

    common.write_json(core_dir / "index.json", emit_index(raw))
    (core_dir / "core.compact.md").write_text(
        build_compact(raw, ref, source), encoding="utf-8"
    )

    doc_count = len(_md_files(raw))
    common.log(f"core built: {doc_count} docs")
    return doc_count
