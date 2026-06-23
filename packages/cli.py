"""``theorem`` / ``canon`` command-line entrypoint (cross-platform Python CLI).

The full command surface of the original Bash CLI, ported to the stdlib-only Python
package: install / update / remove, the ``outdated`` release check, project
``init`` (agent-rules generation), ``lang`` / ``tr`` (translation gateway),
``memory`` (long-term lesson store), ``domain`` / ``plugin`` management,
``commit-msg`` drafting, ``providers`` introspection and ``self-update``.
"""

from __future__ import annotations

import argparse
import os
import platform
import re
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__, common, installer, release
from .agents import AgentRulesGenerator
from .commitmsg import build_commit_msg
from .config import Config
from .memory import MemoryStore
from .project import Project, find_project
from .providers import KNOWN, PROVIDERS
from .store import GlobalStore
from .translate import TranslateGateway
from . import domains
from . import sandbox as sandbox_mod


# --------------------------------------------------------------------------- #
# parser
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    # Brand help by the actual invoked command name (argv[0]). The self-contained
    # launcher runs `python -m packages`, so fall back to "tait" for that and `-c`/`-m`.
    _prog = os.path.basename(sys.argv[0] or "")
    if not _prog or _prog in ("__main__.py", "_tait.py", "-c", "-m"):
        _prog = "tait"
    parser = argparse.ArgumentParser(
        prog=_prog,
        description=(
            "Install a canon (or any git repo) under .theorem/ as an AI-optimized "
            "core for coding agents."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "-V", "--version", action="version", version=f"canon-kit {__version__}"
    )
    sub = parser.add_subparsers(dest="command", metavar="<command>")

    sub.add_parser("version", help="show the canon-kit version")
    sub.add_parser("status", help="show global store + current project state")
    sub.add_parser("doctor", help="check the environment is ready")
    sub.add_parser("providers", help="list agent services + detected CLIs")

    p_install = sub.add_parser("install", help="install a canon into .theorem/")
    p_install.add_argument("url", help="git URL or owner/name slug of the source repo")
    p_install.add_argument("--ref", help="tag or branch to install (default: latest release tag)")
    p_install.add_argument("--dest", default=".", help="project root to link (default: .)")
    p_install.add_argument("--local", help="use a local source tree instead of fetching")
    p_install.add_argument("--force", action="store_true", help="re-fetch even if cached")

    p_update = sub.add_parser("update", help="re-fetch + rebuild this project's canon")
    p_update.add_argument("--ref", help="move to a different tag/branch")
    p_update.add_argument("--latest", action="store_true", help="move to the latest release tag of the source")
    p_update.add_argument("--dest", default=".", help="project root (default: .)")
    p_update.add_argument("--local", help="use a local source tree instead of fetching")

    p_out = sub.add_parser("outdated", help="compare the installed canon to the latest release tag")
    p_out.add_argument("--dest", default=".", help="project root (default: .)")

    p_chk = sub.add_parser("check-updates", help="once-a-day update notice used by the shell loader")
    p_chk.add_argument("--quiet", action="store_true", help="loader mode: throttle to once/day, print only when an update exists")
    p_chk.add_argument("--force", action="store_true", help="ignore the once-a-day throttle")

    p_remove = sub.add_parser("remove", help="drop the project canon, or purge a cached version")
    p_remove.add_argument("target", nargs="?", help="<repo-id>[@<version>] (required with --global)")
    p_remove.add_argument("--global", dest="global_", action="store_true", help="purge from the global cache")
    p_remove.add_argument("--dest", default=".", help="project root (default: .)")
    p_remove.add_argument("--all", dest="all_", action="store_true", help="remove the entire project .theorem/ dir")

    p_su = sub.add_parser("self-update", help="upgrade the canon-kit CLI to the latest release")
    p_su.add_argument("--force", action="store_true", help="reinstall even if already current")
    p_su.add_argument("--local", help="update from a local source tree instead of downloading")

    # bootstrap-files (internal): (re)write the launcher + loader from packages/bootstrap.py
    p_bf = sub.add_parser("bootstrap-files", help="(internal) regenerate the launcher + loader files")
    p_bf.add_argument("--theorem-dir", dest="theorem_dir", help="install home (default: the running install)")
    p_bf.add_argument("--python", help="interpreter to bake into the Windows launcher (default: current)")
    p_bf.add_argument("--platform", default="auto", choices=["auto", "unix", "windows"])

    # config get|set|list -----------------------------------------------------
    cfg = sub.add_parser("config", help="get/set/list kit configuration")
    cfg_sub = cfg.add_subparsers(dest="config_cmd", metavar="<get|set|list>")
    for name in ("get", "set", "list"):
        c = cfg_sub.add_parser(name)
        c.add_argument("--project", action="store_true", help="target the project config (default: global)")
        if name == "get":
            c.add_argument("key")
            c.add_argument("default", nargs="?", default=None)
        elif name == "set":
            c.add_argument("key")
            c.add_argument("value")

    # init ---------------------------------------------------------------------
    p_init = sub.add_parser("init", help="generate vendor agent-rules from the canon")
    p_init.add_argument("--services", help=f"comma/space list of services ({', '.join(KNOWN)})")
    p_init.add_argument("--service-custom", action="append", default=[], metavar="name|url[|path]",
                        help="typed custom service (repeatable)")
    p_init.add_argument("--lang", help="output language to bake into the rules (e.g. ko-KR)")
    p_init.add_argument("--translate-backend", help="enable the input gateway (claude-haiku|gemini-flash|cmd)")
    p_init.add_argument("--no-translate", action="store_true", help="disable the input gateway")
    p_init.add_argument("--dry-run", action="store_true", help="show what would be generated")
    p_init.add_argument("--force", action="store_true", help="overwrite without a .bak backup")
    p_init.add_argument("--dest", default=".", help="project root (default: .)")

    # lang show|set ------------------------------------------------------------
    p_lang = sub.add_parser("lang", help="show / set output language")
    lang_sub = p_lang.add_subparsers(dest="lang_cmd", metavar="<show|set>")
    lang_sub.add_parser("show")
    l_set = lang_sub.add_parser("set")
    l_set.add_argument("locale")

    # tr ----------------------------------------------------------------------
    p_tr = sub.add_parser("tr", help="translate input to English (token gateway)")
    p_tr.add_argument("--to", help="target language (default: en)")
    p_tr.add_argument("--from", dest="from_", help="(accepted, ignored — detection is automatic)")
    p_tr.add_argument("text", nargs="*", help="text to translate (default: read stdin)")

    # commit-msg --------------------------------------------------------------
    p_cm = sub.add_parser("commit-msg", aliases=["cm"], help="draft a Conventional Commits message")
    p_cm.add_argument("--staged", action="store_true", help="only consider staged changes")

    # domain list|add|remove ---------------------------------------------------
    p_dom = sub.add_parser("domain", help="list/add/remove canon domains")
    dom_sub = p_dom.add_subparsers(dest="domain_cmd", metavar="<list|add|remove>")
    dom_sub.add_parser("list")
    d_add = dom_sub.add_parser("add")
    d_add.add_argument("name")
    d_rm = dom_sub.add_parser("remove", aliases=["rm"])
    d_rm.add_argument("name")
    p_dom.add_argument("--dest", default=".", help=argparse.SUPPRESS)

    # plugin list|add|remove ---------------------------------------------------
    p_plug = sub.add_parser("plugin", help="list/add/remove global plugins")
    plug_sub = p_plug.add_subparsers(dest="plugin_cmd", metavar="<list|add|remove>")
    pl_list = plug_sub.add_parser("list")
    pl_list.add_argument("type", nargs="?")
    pl_add = plug_sub.add_parser("add")
    pl_add.add_argument("spec", help="type:name")
    pl_rm = plug_sub.add_parser("remove", aliases=["rm"])
    pl_rm.add_argument("spec", help="type:name")

    # sandbox init|selftest|clear ---------------------------------------------
    p_sb = sub.add_parser("sandbox", help="throwaway ./sandbox for trying canon-kit safely")
    sb_sub = p_sb.add_subparsers(dest="sandbox_cmd", metavar="<init|selftest|clear>")
    sb_init = sb_sub.add_parser("init", help="install a canon into ./sandbox/.theorem")
    sb_init.add_argument("url", nargs="?", default="the-ai-theorem/canon",
                         help="git URL or owner/name slug (default: the-ai-theorem/canon)")
    sb_init.add_argument("--ref", help="tag or branch to install")
    sb_init.add_argument("--local", help="use a local source tree instead of fetching")
    sb_sub.add_parser("selftest", help="fresh offline install + verify the build")
    sb_sub.add_parser("clear", help="remove ./sandbox")

    # memory <sub> ------------------------------------------------------------
    p_mem = sub.add_parser("memory", aliases=["mem"], help="long-term lesson store")
    mem_sub = p_mem.add_subparsers(dest="memory_cmd", metavar="<add|list|search|...>")
    m_add = mem_sub.add_parser("add")
    m_add.add_argument("--title")
    m_add.add_argument("--tags")
    m_add.add_argument("text", nargs="+")
    mem_sub.add_parser("list", aliases=["ls"])
    mem_sub.add_parser("status")
    m_search = mem_sub.add_parser("search", aliases=["find"])
    m_search.add_argument("query", nargs="+")
    mem_sub.add_parser("pull")
    mem_sub.add_parser("push")
    mem_sub.add_parser("sync")
    m_cfg = mem_sub.add_parser("configure", aliases=["config"])
    m_cfg.add_argument("--backend")
    m_cfg.add_argument("--repo")
    m_cfg.add_argument("--url")
    m_cfg.add_argument("--bucket")
    m_cfg.add_argument("--path")
    m_cfg.add_argument("--prefix")
    m_cfg.add_argument("--namespace")
    m_cfg.add_argument("--branch")
    p_mem.add_argument("--dest", default=".", help=argparse.SUPPRESS)

    return parser


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def _project_required(dest: Optional[str]) -> Project:
    start = Path(dest) if dest else None
    project = find_project(start)
    if project is None and dest:
        cand = Project(Path(dest))
        if cand.manifest_path.exists():
            project = cand
    if project is None or not project.manifest_path.exists():
        common.die("no installed project here — run 'tait install <git-url>' first")
    return project


def _core_dir(project: Project) -> Path:
    manifest = project.manifest() or {}
    cp = manifest.get("core_path")
    if not cp:
        common.die("project manifest has no core_path — re-run 'tait install'")
    core = Path(cp)
    if not (core / "core.compact.md").is_file():
        repo = manifest.get("canon_repo") or manifest.get("canon_repo_id") or "<git-url>"
        common.die(
            "canon core not found at:\n"
            f"    {core}\n"
            "The canon is not installed here (or the global cache was cleared), so there "
            "is\nnothing to generate rules from. Install the canon first:\n"
            f"    tait install {repo}\n"
            "or, if this project was installed before, rebuild it:\n"
            "    tait update"
        )
    return core


def _config_pref_project(store: GlobalStore) -> Config:
    """Project config if we're inside a project, else the global config."""
    project = find_project()
    return Config(project.config_path) if project else Config(store.config_path)


# --------------------------------------------------------------------------- #
# commands
# --------------------------------------------------------------------------- #
def cmd_version() -> int:
    print(f"canon-kit {__version__}")
    return 0


def cmd_status(store: GlobalStore) -> int:
    print(f"canon-kit (python) v{__version__}")
    print(f"global home : {store.home}")
    git_state = "available" if common.have("git") else "not found (GitHub tarball fallback)"
    print(f"git         : {git_state}")

    installed = store.discover_installed()
    print("installed canon sources:")
    if installed:
        for src in installed:
            # ``version`` is now a commit SHA; show the human ref when source.json has it.
            label = f"{src.ref} ({src.version[:12]})" if src.ref else src.version
            print(f"  - {src.repo_id} @ {label}   ({src.path})")
    else:
        print("  (none yet — 'tait install <git-url>')")

    last = store.read_last_installed()
    if last:
        print(f"last-installed : {last}")

    project = find_project()
    if project:
        manifest = project.manifest() or {}
        repo = manifest.get("canon_repo")
        ver = manifest.get("canon_version")
        suffix = f"  ({repo} @ {ver})" if ver else ""
        print(f"project     : {project.theorem_dir}{suffix}")
        doms = manifest.get("domains") or []
        if doms:
            print(f"domains     : {', '.join(doms)}")
    else:
        print("project     : not initialized in this directory")
    return 0


def cmd_doctor(store: GlobalStore) -> int:
    ok = True
    py_ok = sys.version_info >= (3, 9)
    print(f"  {'ok  ' if py_ok else 'FAIL'} python >= 3.9 ({platform.python_version()})")
    ok = ok and py_ok

    if common.have("git"):
        print("  ok   git available (arbitrary repo install)")
    else:
        print("  warn git not found — GitHub tarball fallback will be used")

    try:
        store.ensure()
        probe = store.home / ".write-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        print(f"  ok   global home writable ({store.home})")
    except OSError as exc:
        print(f"  FAIL global home not writable ({store.home}): {exc}")
        ok = False

    if ok:
        common.log("doctor: healthy")
        return 0
    common.err("doctor: problems found")
    return 1


def cmd_providers() -> int:
    for svc in KNOWN:
        prov = PROVIDERS[svc]
        if prov.detect():
            print(f"  {svc:<8} detected   -> {prov.outfile()}")
        else:
            print(f"  {svc:<8} not found  -> {prov.outfile()} (fallback / use another engine)")
    return 0


def _config_target(args: argparse.Namespace, store: GlobalStore) -> Config:
    if getattr(args, "project", False):
        project = find_project()
        if not project:
            common.die("no .theorem/ project found here; omit --project for the global config")
        return Config(project.config_path)
    return Config(store.config_path)


def cmd_config(args: argparse.Namespace, store: GlobalStore) -> int:
    action = args.config_cmd or "list"
    cfg = _config_target(args, store)
    if action == "get":
        value = cfg.get(args.key, args.default)
        if value is None:
            return 1
        print(value)
        return 0
    if action == "set":
        cfg.set(args.key, args.value)
        common.log(f"set {args.key} = {args.value}  ({cfg.path})")
        return 0
    data = cfg.dump()
    if not data:
        common.log(f"(empty config at {cfg.path})")
        return 0
    for key, value in data.items():
        print(f"{key} = {value}")
    return 0


def cmd_install(args: argparse.Namespace, store: GlobalStore) -> int:
    res = installer.install(
        store, url=args.url, ref=args.ref, dest=Path(args.dest),
        local=args.local, force=args.force,
    )
    common.log(f"installed {res['repo_id']}@{res['version']} (core: {res['core_path']})")
    return 0


def cmd_update(args: argparse.Namespace, store: GlobalStore) -> int:
    ref = args.ref
    if args.latest:
        project = _project_required(args.dest)
        manifest = project.manifest() or {}
        repo = manifest.get("canon_repo")
        if not repo:
            common.die("project manifest has no canon_repo — re-run 'tait install'")
        latest = release.resolve_latest_release(repo)
        if latest is None:
            common.die(f"could not resolve a latest release tag for {repo}")
        common.log(f"latest release tag: {latest.tag} (via {latest.source})")
        current = manifest.get("canon_ref") or manifest.get("canon_version") or ""
        if release.same_version(latest.tag, current):
            common.log(f"already on {latest.tag} — nothing to do")
            return 0
        ref = latest.tag
    res = installer.update(store, dest=Path(args.dest), ref=ref, local=args.local)
    common.log(f"updated to {res['repo_id']}@{res['version']}")
    return 0


def cmd_outdated(args: argparse.Namespace, store: GlobalStore) -> int:
    project = _project_required(args.dest)
    manifest = project.manifest() or {}
    repo = manifest.get("canon_repo")
    cur_ref = manifest.get("canon_ref") or manifest.get("canon_version") or "?"
    cur_ver = manifest.get("canon_version") or "?"
    print(f"canon repo     : {repo}")
    print(f"installed ref  : {cur_ref}  (version {cur_ver})")

    latest = release.resolve_latest_release(repo) if repo else None
    if latest is None:
        common.warn("could not resolve a latest release tag (non-GitHub repo or API unreachable)")
        return 1
    print(f"latest release : {latest.tag}  (via {latest.source})")

    if release.same_version(latest.tag, cur_ref) or release.same_version(latest.tag, cur_ver):
        common.log("up to date.")
        return 0
    if release.is_newer(latest.tag, cur_ref):
        common.log(f"update available: {cur_ref} -> {latest.tag}   (run: tait update --latest)")
    else:
        common.log(f"installed '{cur_ref}' is ahead of / unrelated to latest tag '{latest.tag}'")
    return 0


def cmd_check_updates(args: argparse.Namespace, store: GlobalStore) -> int:
    from . import notify

    if args.quiet:
        # Loader path: throttled, fully silent on any failure, one stderr line per notice.
        try:
            for line in notify.run_loader_check(store, force=args.force):
                common.log(line)
        except Exception:
            pass
        return 0

    # Manual path: always check now (bypass throttle), report verbosely.
    notices = notify.collect_notices(store)
    notify.write_stamp(store)
    if not notices:
        common.log("up to date.")
        return 0
    for line in notices:
        print(line)
    return 0


def cmd_remove(args: argparse.Namespace, store: GlobalStore) -> int:
    installer.remove(store, target=args.target, global_=args.global_,
                     dest=Path(args.dest), all_=args.all_)
    return 0


def cmd_self_update(args: argparse.Namespace, store: GlobalStore) -> int:
    from . import selfupdate

    selfupdate.self_update(force=args.force, local=args.local)
    return 0


def cmd_bootstrap_files(args: argparse.Namespace) -> int:
    from . import selfupdate

    written = selfupdate.write_bootstrap_files(args.theorem_dir, args.python, args.platform)
    for path in written:
        common.log(f"wrote {path}")
    return 0


def cmd_init(args: argparse.Namespace, store: GlobalStore) -> int:
    project = _project_required(args.dest)
    cfg = Config(project.config_path)
    cfg.init_defaults()
    gen = AgentRulesGenerator(cfg, _core_dir(project), project.root)

    services: List[str] = []
    for spec in args.service_custom or []:
        if not spec:
            continue
        parts = spec.split("|")
        name = parts[0]
        url = parts[1] if len(parts) > 1 else ""
        out = parts[2] if len(parts) > 2 else ""
        gen.register_custom(name, url, out)
        services.append(name)
    if args.services:
        services += [s for s in re.split(r"[,\s]+", args.services) if s]
    if not services:
        common.die("no services given; e.g. tait init --services claude,cursor")

    if args.lang:
        cfg.set("language.primary", args.lang)
    if args.translate_backend:
        cfg.set("translate.enabled", True)
        cfg.set("translate.backend", args.translate_backend)
    if args.no_translate:
        cfg.set("translate.enabled", False)

    seen: List[str] = []
    for svc in services:
        if not gen.is_known(svc) and not cfg.get(f"service.{svc}.url", ""):
            common.die(f"custom service '{svc}' has no docs URL; use --service-custom '{svc}|<url>'")
        gen.generate(svc, dry_run=args.dry_run, force=args.force)
        seen.append(svc)

    if not args.dry_run and seen:
        cfg.set("services", " ".join(seen))
    common.log(
        f"init done. services: {' '.join(seen) or 'none'} | "
        f"output language: {cfg.get('language.primary', 'en-US')} | "
        f"translate: {cfg.get('translate.enabled', False)}"
    )
    return 0


def cmd_lang(args: argparse.Namespace, store: GlobalStore) -> int:
    cfg = _config_pref_project(store)
    sub = args.lang_cmd or "show"
    if sub == "set":
        cfg.init_defaults()
        cfg.set("language.primary", args.locale)
        common.log(f"output language set to {args.locale}")
        return 0
    print(f"primary  : {cfg.get('language.primary', 'en-US')}")
    print(f"docs     : {cfg.get('language.docs', 'en-US')}")
    print(f"fallback : {cfg.get('language.fallback', 'en-US')}")
    print(
        f"translate: {cfg.get('translate.enabled', False)} "
        f"(backend={cfg.get('translate.backend', '-')}, model={cfg.get('translate.model', '-')})"
    )
    return 0


def cmd_tr(args: argparse.Namespace, store: GlobalStore) -> int:
    cfg = _config_pref_project(store)
    project = find_project()
    cache_dir = (project.theorem_dir / "cache" / "tr") if project else None
    if args.to:
        os.environ["TR_TARGET"] = args.to
    text = " ".join(args.text) if args.text else sys.stdin.read()
    gateway = TranslateGateway(cfg, cache_dir=cache_dir)
    print(gateway.gateway(text))
    return 0


def cmd_commit_msg(args: argparse.Namespace) -> int:
    if not common.have("git"):
        common.die("git is required")
    res = common.run(["git", "rev-parse", "--show-toplevel"], check=False, capture=True)
    if res.returncode != 0:
        common.die("not inside a git repository")
    root = Path(res.stdout.strip())
    msg = build_commit_msg(root, args.staged)
    if msg:
        print(msg, end="")
    return 0


def cmd_domain(args: argparse.Namespace, store: GlobalStore) -> int:
    sub = args.domain_cmd or "list"
    if sub == "add":
        domains.domain_add(store, args.name, dest=Path(args.dest))
    elif sub in ("remove", "rm"):
        domains.domain_remove(args.name, dest=Path(args.dest))
    else:
        domains.domain_list(store, dest=Path(args.dest))
    return 0


def cmd_plugin(args: argparse.Namespace, store: GlobalStore) -> int:
    sub = args.plugin_cmd or "list"
    if sub == "add":
        domains.plugin_add(store, args.spec)
    elif sub in ("remove", "rm"):
        domains.plugin_remove(args.spec)
    else:
        domains.plugin_list(store, getattr(args, "type", None))
    return 0


def cmd_sandbox(args: argparse.Namespace) -> int:
    sub = args.sandbox_cmd
    if sub == "init":
        sandbox_mod.init(url=args.url, ref=args.ref, local=args.local)
        return 0
    if sub == "selftest":
        return sandbox_mod.selftest()
    if sub == "clear":
        return sandbox_mod.clear()
    common.err("usage: tait sandbox <init|selftest|clear>")
    return 1


def cmd_memory(args: argparse.Namespace, store: GlobalStore) -> int:
    project = _project_required(getattr(args, "dest", None))
    cfg = Config(project.config_path)
    mem = MemoryStore(cfg, project.memory_dir, project.theorem_dir / "cache")
    sub = args.memory_cmd or "status"

    if sub == "add":
        mem.add(" ".join(args.text), title=args.title, tags=args.tags)
    elif sub in ("list", "ls"):
        mem.list_lessons()
    elif sub in ("search", "find"):
        mem.search(" ".join(args.query))
    elif sub == "pull":
        mem.require(); mem.pull(); common.log("memory pulled")
    elif sub == "push":
        mem.require(); mem.push(); common.log("memory pushed")
    elif sub == "sync":
        mem.require(); mem.sync(); common.log("memory synced")
    elif sub in ("configure", "config"):
        mem.configure(
            backend=args.backend, repo=args.repo, url=args.url, bucket=args.bucket,
            path=args.path, prefix=args.prefix, namespace=args.namespace,
            project_dir=project.root,
        )
        if args.branch:
            cfg.set("memory.branch", args.branch)
        common.log(
            f"memory configured (backend={cfg.get('memory.backend')}, "
            f"namespace={cfg.get('memory.namespace')})"
        )
        try:
            mem.pull()
        except common.TheoremError:
            common.warn("initial memory pull skipped/failed")
    else:
        mem.status()
    return 0


# --------------------------------------------------------------------------- #
# entrypoint
# --------------------------------------------------------------------------- #
def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    store = GlobalStore()
    command = args.command
    try:
        if command is None:
            parser.print_help()
            return 0
        dispatch = {
            "version": lambda: cmd_version(),
            "status": lambda: cmd_status(store),
            "doctor": lambda: cmd_doctor(store),
            "providers": lambda: cmd_providers(),
            "config": lambda: cmd_config(args, store),
            "install": lambda: cmd_install(args, store),
            "update": lambda: cmd_update(args, store),
            "outdated": lambda: cmd_outdated(args, store),
            "check-updates": lambda: cmd_check_updates(args, store),
            "remove": lambda: cmd_remove(args, store),
            "self-update": lambda: cmd_self_update(args, store),
            "bootstrap-files": lambda: cmd_bootstrap_files(args),
            "init": lambda: cmd_init(args, store),
            "lang": lambda: cmd_lang(args, store),
            "tr": lambda: cmd_tr(args, store),
            "commit-msg": lambda: cmd_commit_msg(args),
            "cm": lambda: cmd_commit_msg(args),
            "domain": lambda: cmd_domain(args, store),
            "plugin": lambda: cmd_plugin(args, store),
            "sandbox": lambda: cmd_sandbox(args),
            "memory": lambda: cmd_memory(args, store),
            "mem": lambda: cmd_memory(args, store),
        }
        handler = dispatch.get(command)
        if handler is None:
            parser.print_help()
            return 1
        return handler()
    except common.TheoremError as exc:
        common.err(str(exc))
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
