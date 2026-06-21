# canon-kit release checklist

Human-driven release. canon-kit and canon version independently — releasing the kit does
**not** require a canon release, and vice versa.

## Version pins

- [`VERSION`](./VERSION) — canon-kit SemVer (drives the git tag `vX.Y.Z` and Quick start URLs).
- [`CANON_VERSION`](./CANON_VERSION) — the canon ref a **fresh** install pulls by default
  (`main`, or a `vX.Y.Z` once canon publishes tags). Bumping this is optional and unrelated
  to the kit's own SemVer.
- [`CANON_REPO`](./CANON_REPO) — canon repo slug (rarely changes).

## Before tagging

1. Smoke-test the CLI in an isolated sandbox (no automated suite):
   ```bash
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
   the Python `tait` / `theorem` / `canon` CLI globally via `uv tool install` (prompting to
   auto-install uv when absent; falling back to pipx/pip if the user declines).
4. **Restore `main`**: revert both installers to their refuse-stubs.
   ```bash
   git checkout main -- install.sh install.ps1
   ```

## Verify

After stamping locally (or from the tagged release URL):

```bash
# macOS / Linux — install CLI only
bash -n install.sh
sed "s/__KIT_VERSION__/$(tr -d '[:space:]' < VERSION)/" scripts/release-install.sh > /tmp/install-test.sh
chmod +x /tmp/install-test.sh
bash /tmp/install-test.sh
theorem version
theorem --help

# macOS / Linux — install CLI + link canon (optional)
bash /tmp/install-test.sh the-ai-theorem/canon
theorem status
```

```powershell
# Windows (PowerShell) — stamp and run locally
$v = (Get-Content VERSION).Trim()
(Get-Content scripts/release-install.ps1) -replace '__KIT_VERSION__', $v | Set-Content install-test.ps1
.\install-test.ps1
theorem version
Remove-Item install-test.ps1 -ErrorAction SilentlyContinue
```

From a published tag (smoke-test the one-liners):

```bash
# macOS / Linux
curl -fsSL "https://raw.githubusercontent.com/the-ai-theorem/canon-kit/v$(tr -d '[:space:]' < VERSION)/install.sh" \
  | bash
theorem version
```

```powershell
# Windows
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/the-ai-theorem/canon-kit/v$(Get-Content VERSION)/install.ps1 | iex"
theorem version
```

## Do not

- Use `main` in public Quick start URLs (tracks HEAD, not the latest SemVer tag).
- Make the kit depend on canon shipping an installer or release assets — canon stays pure
  content; the kit only consumes its source tarball.
- Expect users who copied an old one-liner to auto-upgrade — document `theorem update` instead.
