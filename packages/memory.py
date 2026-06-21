"""Long-term memory store for AI agents (Python port of ``lib/memory.sh``).

Agents accumulate lessons / know-how while working on a project and persist them to
a GLOBAL store (GitHub repo, S3 bucket, or a local/git directory) so future sessions
— and other projects — can recall them. Lessons live as front-matter Markdown under
``.theorem/memory/`` and are synced to the store under ``<prefix>/<namespace>/``, where
the namespace scopes one shared store across many projects.

Backends (``memory.backend``):
  github  git over ``https://github.com/<memory.repo>.git``
  git     any git URL in ``memory.url`` (incl. ``file://`` — used by the test suite)
  s3      ``aws s3 sync`` to ``s3://<memory.bucket>/<prefix>/<namespace>``
  local   plain directory copy to ``<memory.path>/<namespace>``

Unlike the Bash original, every dependency (config, the lesson directory, and the
git clone cache) is injected, so the store is fully testable without global env vars.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import List, Optional

from . import common
from . import source
from .config import Config


def _truthy(value: object) -> bool:
    """Treat JSON bool ``True`` and legacy string ``"true"`` as truthy."""
    if isinstance(value, bool):
        return value
    return isinstance(value, str) and value.strip().lower() == "true"


class MemoryStore:
    def __init__(self, cfg: Config, memory_dir: Path, cache_dir: Path) -> None:
        self.cfg = cfg
        self.memory_dir = Path(memory_dir)
        self.cache_dir = Path(cache_dir)

    # ------------------------------------------------------------------ #
    # helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def slug(text: str) -> str:
        """Lowercase, collapse non ``[a-z0-9]`` runs to ``-``, trim, cap at 50 chars."""
        s = text.lower()
        s = re.sub(r"[^a-z0-9]+", "-", s)
        s = s.strip("-")
        return s[:50]

    def enabled(self) -> bool:
        return _truthy(self.cfg.get("memory.enabled", False))

    def require(self) -> None:
        if not self.enabled():
            common.die("memory is not enabled — run: theorem memory configure ...")

    def _backend(self) -> str:
        return self.cfg.get("memory.backend", "local")

    def _namespace(self) -> str:
        return self.cfg.get("memory.namespace", "default")

    def _prefix(self) -> str:
        return self.cfg.get("memory.prefix", "memory")

    def _branch(self) -> str:
        return self.cfg.get("memory.branch", "main")

    # ------------------------------------------------------------------ #
    # operations
    # ------------------------------------------------------------------ #
    def add(
        self,
        text: str,
        title: Optional[str] = None,
        tags: Optional[str] = None,
    ) -> Path:
        if not text:
            common.die(
                "usage: theorem memory add [--title T] [--tags a,b] <lesson text>"
            )
        if not title:
            title = text.splitlines()[0][:60] if text.splitlines() else ""
        slug = self.slug(title) or "lesson"

        self.memory_dir.mkdir(parents=True, exist_ok=True)
        f = self.memory_dir / f"{slug}.md"
        n = 2
        while f.exists():
            f = self.memory_dir / f"{slug}-{n}.md"
            n += 1

        lines: List[str] = ["---\n", f"title: {title}\n"]
        if tags:
            lines.append(f"tags: {tags}\n")
        lines.append(f"project: {self._namespace()}\n")
        lines.append(f"created: {common.now_iso()}\n")
        lines.append("---\n\n")
        lines.append(f"{text}\n")
        f.write_text("".join(lines), encoding="utf-8")

        common.log(f"recorded lesson: {f.name}")

        if self.enabled() and _truthy(self.cfg.get("memory.autosync", True)):
            self.sync()
            common.log(f"synced to {self._backend()} store")
        return f

    def list_lessons(self) -> None:
        found = False
        for f in sorted(self.memory_dir.glob("*.md")):
            found = True
            title, _ = source.doc_meta(f)
            print(f"  - {title or '(untitled)'}  [{f.name}]")
        if not found:
            common.log("no lessons recorded yet")

    # keep the shell verb name available too
    list = list_lessons

    def search(self, query: str) -> None:
        if not query:
            common.die("usage: theorem memory search <query>")
        needle = query.lower()
        hits: List[Path] = []
        for f in self.memory_dir.rglob("*.md"):
            try:
                body = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if needle in body.lower():
                hits.append(f)
        if not hits:
            common.log(f"no lessons match: {query}")
            return
        for f in sorted(hits):
            title, _ = source.doc_meta(f)
            print(f"  - {title or '(untitled)'}  [{f.name}]")

    def status(self) -> None:
        count = len(list(self.memory_dir.glob("*.md")))
        backend = self._backend()
        print(f"enabled   : {self.cfg.get('memory.enabled', False)}")
        print(f"backend   : {backend}")
        if backend == "github":
            print(
                f"target    : github {self.cfg.get('memory.repo', '-')} "
                f"(branch {self._branch()})"
            )
        elif backend == "git":
            print(
                f"target    : {self.cfg.get('memory.url', '-')} "
                f"(branch {self._branch()})"
            )
        elif backend == "s3":
            print(
                f"target    : s3://{self.cfg.get('memory.bucket', '-')}/{self._prefix()}"
            )
        elif backend == "local":
            print(f"target    : {self.cfg.get('memory.path', '-')}")
        print(f"namespace : {self._namespace()}")
        print(f"autosync  : {self.cfg.get('memory.autosync', True)}")
        print(f"lessons   : {count} ({self.memory_dir})")

    def configure(
        self,
        backend: Optional[str] = None,
        repo: Optional[str] = None,
        url: Optional[str] = None,
        bucket: Optional[str] = None,
        path: Optional[str] = None,
        prefix: Optional[str] = None,
        namespace: Optional[str] = None,
        project_dir: Optional[Path] = None,
    ) -> None:
        self.cfg.init_defaults()
        self.cfg.set("memory.enabled", "true")
        if backend:
            self.cfg.set("memory.backend", backend)
        if repo:
            self.cfg.set("memory.repo", repo)
        if url:
            self.cfg.set("memory.url", url)
        if bucket:
            self.cfg.set("memory.bucket", bucket)
        if path:
            self.cfg.set("memory.path", path)
        if prefix:
            self.cfg.set("memory.prefix", prefix)
        ns = namespace
        if not ns and project_dir is not None:
            ns = Path(project_dir).name
        if ns:
            self.cfg.set("memory.namespace", ns)

    # ------------------------------------------------------------------ #
    # sync dispatch
    # ------------------------------------------------------------------ #
    def push(self) -> None:
        self._dispatch("push")

    def pull(self) -> None:
        self._dispatch("pull")

    def sync(self) -> None:
        # merge remote first, then publish local additions
        self.pull()
        self.push()

    def _dispatch(self, op: str) -> None:
        backend = self._backend()
        if backend in ("github", "git"):
            self._git(op)
        elif backend == "s3":
            self._s3(op)
        elif backend == "local":
            self._local(op)
        else:
            common.die(f"memory: unknown backend '{backend}'")

    # ------------------------------------------------------------------ #
    # git backend
    # ------------------------------------------------------------------ #
    def _git_url(self) -> str:
        url = self.cfg.get("memory.url", "")
        if not url:
            repo = self.cfg.get("memory.repo", "")
            if repo:
                url = f"https://github.com/{repo}.git"
        return url

    def _git_ensure(self) -> Path:
        url = self._git_url()
        if not url:
            common.die("memory(git): set memory.url or memory.repo")
        clone = self.cache_dir / "memory-remote"
        branch = self._branch()
        if not (clone / ".git").exists():
            shutil.rmtree(clone, ignore_errors=True)
            clone.mkdir(parents=True, exist_ok=True)
            res = common.run(
                ["git", "clone", "--quiet", url, str(clone)],
                check=False,
                capture=True,
            )
            if res.returncode != 0:
                common.run(["git", "-C", str(clone), "init", "-q"], check=False, capture=True)
                common.run(
                    ["git", "-C", str(clone), "remote", "add", "origin", url],
                    check=False,
                    capture=True,
                )
        verify = common.run(
            ["git", "-C", str(clone), "rev-parse", "--verify", "-q", branch],
            check=False,
            capture=True,
        )
        if verify.returncode == 0:
            common.run(
                ["git", "-C", str(clone), "checkout", "-q", branch],
                check=False,
                capture=True,
            )
        else:
            common.run(
                ["git", "-C", str(clone), "checkout", "-q", "-B", branch],
                check=False,
                capture=True,
            )
        return clone

    def _git(self, op: str) -> None:
        clone = self._git_ensure()
        branch = self._branch()
        prefix = self._prefix()
        ns = self._namespace()
        self.memory_dir.mkdir(parents=True, exist_ok=True)

        if op == "pull":
            common.run(
                ["git", "-C", str(clone), "pull", "-q", "origin", branch],
                check=False,
                capture=True,
            )
            src = clone / prefix / ns
            if src.is_dir():
                _merge_tree(src, self.memory_dir)
        elif op == "push":
            dst = clone / prefix / ns
            dst.mkdir(parents=True, exist_ok=True)
            _merge_tree(self.memory_dir, dst)
            common.run(["git", "-C", str(clone), "add", "-A"], check=False, capture=True)
            staged = common.run(
                ["git", "-C", str(clone), "diff", "--cached", "--quiet"],
                check=False,
                capture=True,
            )
            if staged.returncode != 0:  # non-zero => there is a staged diff
                common.run(
                    [
                        "git", "-C", str(clone),
                        "-c", "user.email=theorem@canon-kit",
                        "-c", "user.name=canon-kit memory",
                        "commit", "-q", "-m", f"memory: sync lessons ({ns})",
                    ],
                    check=False,
                    capture=True,
                )
            pushed = common.run(
                ["git", "-C", str(clone), "push", "-q", "-u", "origin", branch],
                check=False,
                capture=True,
            )
            if pushed.returncode != 0:
                common.warn(
                    f"memory(git): push failed (check remote access / branch '{branch}')"
                )

    # ------------------------------------------------------------------ #
    # s3 backend
    # ------------------------------------------------------------------ #
    def _s3(self, op: str) -> None:
        if not common.have("aws"):
            common.die("memory(s3): the aws CLI is required")
        bucket = self.cfg.get("memory.bucket", "")
        if not bucket:
            common.die("memory(s3): set memory.bucket")
        prefix = self._prefix()
        ns = self._namespace()
        uri = f"s3://{bucket}/{prefix}/{ns}"
        self.memory_dir.mkdir(parents=True, exist_ok=True)
        if op == "push":
            common.run(
                ["aws", "s3", "sync", str(self.memory_dir), uri, "--only-show-errors"],
                check=False,
                capture=True,
            )
        elif op == "pull":
            common.run(
                ["aws", "s3", "sync", uri, str(self.memory_dir), "--only-show-errors"],
                check=False,
                capture=True,
            )

    # ------------------------------------------------------------------ #
    # local backend
    # ------------------------------------------------------------------ #
    def _local(self, op: str) -> None:
        path = self.cfg.get("memory.path", "")
        if not path:
            common.die("memory(local): set memory.path")
        ns = self._namespace()
        dst = Path(path) / ns
        dst.mkdir(parents=True, exist_ok=True)
        self.memory_dir.mkdir(parents=True, exist_ok=True)
        if op == "push":
            _merge_tree(self.memory_dir, dst)
        elif op == "pull":
            if dst.is_dir():
                _merge_tree(dst, self.memory_dir)


def _merge_tree(src: Path, dst: Path) -> None:
    """Copy the contents of ``src`` into ``dst``, merging (like ``cp -R src/. dst/``).

    Never deletes the destination — additions and overwrites only.
    """
    src = Path(src)
    dst = Path(dst)
    if not src.is_dir():
        return
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dst, dirs_exist_ok=True)
