# canon-kit tests

Feature-organized tests using the **standard-library `unittest`** only — no `pytest`, no
install step (matches the kit's zero-dependency policy). Just need Python 3.9+.

## Run

```bash
# everything (from the repo root)
python3 -m unittest discover -s test -t . -v
#   or
test/run.sh

# one feature module
test/run.sh test_installer
python3 -m unittest -v test.test_release

# one test
python3 -m unittest -v test.test_installer.InstallDefaultVersionTest.test_no_ref_uses_latest_release_tag

# skip the slower shell installer integration test
SKIP_SHELL_TESTS=1 test/run.sh
```

Each module is also directly runnable: `python3 test/test_release.py`.

## Layout — one module per feature

| File | Feature under test |
|---|---|
| `test_release.py`    | latest-release-tag resolution + version comparison (`release.py`) |
| `test_source.py`     | URL/repo-id/version normalization, doc metadata, core build (`source.py`) |
| `test_store.py`      | the global `~/.theorem` store layout + discovery (`store.py`) |
| `test_installer.py`  | install/update/remove — **default = latest tag**, `--ref`, error-on-unresolved, local source |
| `test_cli.py`        | argument parsing + `tait` help branding (`cli.py`) |
| `test_install_sh.py` | the self-contained `install.sh` + `tait.sh` loader (source-vs-execute, profile injection) |

Helpers: `_support.py` (`TempCase`, `make_canon_source`, `REPO_ROOT`). Each module begins
with a small `sys.path` header so it runs both directly and via `unittest` discovery.

## Notes

- Tests never touch your real `~/.theorem`: `TempCase` points `THEOREM_GLOBAL_HOME` at a temp dir.
- Network is mocked in `test_installer.py` / `test_release.py`; `test_install_sh.py` sets
  `CANON_LOCAL` so it stays offline and asserts only on installer mechanics.
