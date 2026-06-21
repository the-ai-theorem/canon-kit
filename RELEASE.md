# canon-kit release checklist

Human-driven release. canon-kit and canon version independently — releasing the kit does
**not** require a canon release, and vice versa.

## Version pins

- [`VERSION`](./VERSION) — canon-kit SemVer (drives the git tag `vX.Y.Z` and Quick start URLs).
- [`CANON_VERSION`](./CANON_VERSION) / [`CANON_REPO`](./CANON_REPO) — informational pins only
  (not read by the CLI). A fresh `tait install <repo>` resolves the source's **latest release
  tag** at install time (falling back with an error if none can be found — pass `--ref` to pick
  a version explicitly). The kit's own SemVer is independent of any canon release.

## Before tagging

1. Run the test suite (stdlib `unittest`; no deps), then smoke-test in an isolated sandbox:
   ```bash
   python3 -m unittest discover -s test -t .     # or: test/run.sh
   python3 scripts/sandbox.py setup
   python3 scripts/sandbox.py run -- status
   ```
2. Regenerate the README Quick start from `VERSION`:
   ```bash
   ./scripts/render-readme-quickstart.sh
   ```
3. Stamp the release installers from their templates and commit on the tagged commit only:
   ```bash
   _v="$(tr -d '[:space:]' < VERSION)"

   # bash (macOS / Linux)
   sed "s/__KIT_VERSION__/${_v}/" scripts/release-install.sh > install.sh
   chmod +x install.sh

   # PowerShell (Windows)
   sed "s/__KIT_VERSION__/${_v}/" scripts/release-install.ps1 > install.ps1

   git add install.sh install.ps1 README.md
   git commit -m "Release canon-kit v${_v}"
   git tag -a "v${_v}" -m "canon-kit v${_v}"
   git push origin "v${_v}"
   ```
   The tagged `install.sh` / `install.ps1` download the kit source at their tag and install
   the pure-Python `tait` CLI **self-contained** under `$THEOREM_DIR` (default `~/.theorem`) —
   no uv/pipx/pip. They wire a launcher (`~/.theorem/bin/tait`) + a loader (`~/.theorem/tait.sh`)
   and append an nvm-style block to the user's shell profile. Requires Python 3.9+.
4. **Restore `main`**: revert both installers to their refuse-stubs.
   ```bash
   git checkout main -- install.sh install.ps1
   ```

## Verify

After stamping locally (or from the tagged release URL):

Prefer the **sandbox** for a no-touch end-to-end check (installs under `./sandbox`, never
edits your real `~/.theorem` or shell profile):

```bash
bash -n install.sh
./install.sh --sandbox init      # self-contained install + loader + profile + verify
./install.sh --sandbox clear     # remove it (keeps .gitkeep)
```

```bash
# macOS / Linux — stamp + install for real, then load tait into this shell
bash -n install.sh
sed "s/__KIT_VERSION__/$(tr -d '[:space:]' < VERSION)/" scripts/release-install.sh > /tmp/install-test.sh
chmod +x /tmp/install-test.sh
bash /tmp/install-test.sh
export THEOREM_DIR="$HOME/.theorem"; . "$THEOREM_DIR/tait.sh"
tait version
tait --help

# macOS / Linux — install CLI + link canon (optional)
bash /tmp/install-test.sh the-ai-theorem/canon
tait status
```

```powershell
# Windows (PowerShell) — stamp and run locally
$v = (Get-Content VERSION).Trim()
(Get-Content scripts/release-install.ps1) -replace '__KIT_VERSION__', $v | Set-Content install-test.ps1
.\install-test.ps1
$env:THEOREM_DIR = "$HOME\.theorem"; . "$env:THEOREM_DIR\tait.ps1"
tait version
Remove-Item install-test.ps1 -ErrorAction SilentlyContinue
```

From a published tag (smoke-test the one-liners):

```bash
# macOS / Linux
curl -o- "https://raw.githubusercontent.com/the-ai-theorem/canon-kit/v$(tr -d '[:space:]' < VERSION)/install.sh" \
  | bash
exec "$SHELL" -l   # new login shell picks up the profile block
tait version
```

```powershell
# Windows
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/the-ai-theorem/canon-kit/v$(Get-Content VERSION)/install.ps1 | iex"
# open a new terminal (USER PATH was updated), then:
tait version
```

## Do not

- Use `main` in public Quick start URLs (tracks HEAD, not the latest SemVer tag).
- Make the kit depend on canon shipping an installer or release assets — canon stays pure
  content; the kit only consumes its source tarball.
- Expect users who copied an old one-liner to auto-upgrade — document `tait update` instead.
