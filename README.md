# canon-kit

## 1. Overview

canon-kit is a **one-command installer and packager** for
**[the-ai-theorem/canon](https://github.com/the-ai-theorem/canon)**. It installs canon
under your project's `.theorem/` directory as an **AI-optimized core**, and lets you add
**domains** later.

- **Independence** — canon-kit and canon are fully independent. canon is *pure content*;
  canon-kit fetches it only through GitHub's auto-generated source tarball.
- **Cross-platform Python CLI** — the CLI is built in **Python (3.9+, zero third-party
  dependencies)** and installed as the `tait` / `theorem` / `canon` console script by
  `uv` / `pipx` / `pip`. It runs natively on Linux, macOS, and Windows.

## 2. Installation

Installs the Python `tait` / `theorem` / `canon` CLI globally (uv → pipx/pip).

**Current release:** `v0.0.1` (from [VERSION](./VERSION)) · [All releases](https://github.com/the-ai-theorem/canon-kit/releases)

**macOS / Linux:**

```bash
curl -fsSL https://raw.githubusercontent.com/the-ai-theorem/canon-kit/v0.0.1/install.sh | bash
```

**Windows (PowerShell):**

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/the-ai-theorem/canon-kit/v0.0.1/install.ps1 | iex"
```

Install the CLI and link a canon to the current project in one step:

```bash
curl -fsSL https://raw.githubusercontent.com/the-ai-theorem/canon-kit/v0.0.1/install.sh \
  | bash -s -- the-ai-theorem/canon
```

> **Do not use `main` in the URL.** The `main` branch ships a stub `install.sh` that only
> prints instructions and exits — only tagged releases actually install.

## 3. Usage

`tait` (The AI Theorem) is the single command. `theorem` and `canon` are aliases for the
same tool.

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

Run from a checkout without installing:

```bash
uvx --from . tait status
```

## 4. Contact

- **Issues / bugs / feature requests:** [GitHub Issues](https://github.com/the-ai-theorem/canon-kit/issues)
- **Email:** desk@the-ai-theorem.org

## 5. License

MIT — see [LICENSE](./LICENSE).
