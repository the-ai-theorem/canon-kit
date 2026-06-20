# canon-kit

## 1. Overview

canon-kit is a **one-command installer and packager** for
**[the-ai-theorem/canon](https://github.com/the-ai-theorem/canon)**. It installs canon
under your project's `.theorem/` directory as an **AI-optimized core**, and lets you add
**domains** later.

- **Independence** — canon-kit and canon are fully independent. canon is *pure content*;
  canon-kit fetches it only through GitHub's auto-generated source tarball.
- **Cross-platform Python CLI** — the CLI is built in **Python (3.9+, zero third-party
  dependencies)** and installed **self-contained** under `$THEOREM_DIR` (default `~/.theorem`)
  as the `tait` command — **no uv / pipx / pip**. It runs natively on Linux, macOS, and Windows.

> **About this branch.** `main` is the repository's front page only — it contains just this
> README and the LICENSE. **There is no installer on `main`.** canon-kit is installed and
> versioned through **release tags**; always use a tagged URL (e.g. `v0.0.1`) as shown below.
> See [all releases](https://github.com/the-ai-theorem/canon-kit/releases).

## 2. Installation

Installs the self-contained `tait` CLI under `$THEOREM_DIR` (default `~/.theorem`) — pure
Python, **no uv / pipx / pip**. The installer adds a loader to your shell profile (nvm-style)
so new shells find `tait`. Requires Python 3.9+.

**Current release:** `v0.0.1` · [All releases](https://github.com/the-ai-theorem/canon-kit/releases)

**macOS / Linux:**

```bash
curl -o- https://raw.githubusercontent.com/the-ai-theorem/canon-kit/v0.0.1/install.sh | bash
```

Then open a new terminal, or load `tait` into the current shell:

```bash
export THEOREM_DIR="$HOME/.theorem"
[ -s "$THEOREM_DIR/tait.sh" ] && \. "$THEOREM_DIR/tait.sh"
```

**Windows (PowerShell):**

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/the-ai-theorem/canon-kit/v0.0.1/install.ps1 | iex"
```

Install the CLI and link a canon to the current project in one step:

```bash
curl -o- https://raw.githubusercontent.com/the-ai-theorem/canon-kit/v0.0.1/install.sh \
  | bash -s -- the-ai-theorem/canon
```

> **Always install from a release tag, never from `main`.** The `main` branch ships no
> `install.sh`; only tagged releases contain a working installer.

## 3. Usage

`tait` (The AI Theorem) is the single command.

```bash
tait status              # global store + current project state
tait install the-ai-theorem/canon   # cache canon globally + link this project
tait outdated            # compare installed canon to the latest release tag
tait update              # re-fetch + rebuild this project's canon
tait update --latest     # move to canon's newest release tag
tait domain list         # installed + available domains
tait domain add sw-development
tait doctor              # verify the environment
tait init --services claude,cursor   # generate vendor agent rules from the canon
tait lang set ko-KR      # set the output language
```

## 4. Contact

- **Issues / bugs / feature requests:** [GitHub Issues](https://github.com/the-ai-theorem/canon-kit/issues)
- **Email:** desk@the-ai-theorem.org

## 5. License

MIT — see [LICENSE](./LICENSE).
