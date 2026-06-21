#!/usr/bin/env bash
# release-install.sh — stamped as install.sh at release tags.
#
# Self-contained, nvm-style bootstrap for the canon-kit `tait` CLI — NO uv / pipx / pip.
# The CLI is pure-stdlib Python, so the installer just drops the kit source under a single
# directory ($THEOREM_DIR, default ~/.theorem) and wires a launcher + a shell loader:
#
#   $THEOREM_DIR/                      # one home for the tool AND its data (like NVM_DIR)
#     src/                             # the kit source for this tag (packages/, …)
#     bin/tait                         # launcher -> python3 -m packages
#     tait.sh                          # loader: puts $THEOREM_DIR/bin on PATH (sourced by profile)
#     canon/  plugins/  memory/  …     # the global store (created on first use; never wiped here)
#
# It then appends an nvm-style block to your shell profile so new shells find `tait`:
#
#   export THEOREM_DIR="$HOME/.theorem"
#   [ -s "$THEOREM_DIR/tait.sh" ] && \. "$THEOREM_DIR/tait.sh"   # This loads tait
#
# Requirements: bash, curl or wget, tar, and Python 3.9+ on PATH.
#
# Stamp before tagging:
#   sed "s/__KIT_VERSION__/$(tr -d '[:space:]' < VERSION)/" \
#       scripts/release-install.sh > install.sh
#
# One-liner usage:
#   curl -o- https://raw.githubusercontent.com/the-ai-theorem/canon-kit/<tag>/install.sh | bash
#   wget -qO- https://raw.githubusercontent.com/the-ai-theorem/canon-kit/<tag>/install.sh | bash
#   curl -o- ...install.sh | bash -s -- the-ai-theorem/canon     # + link a canon into ./
#
# Verify this installer without touching your system or your profile:
#   ./install.sh --sandbox init     # install the CLI + store under ./sandbox and verify it
#   ./install.sh --sandbox clear    # remove the sandbox install (keeps .gitkeep)

set -euo pipefail

KIT_REPO="${CANON_KIT_REPO:-the-ai-theorem/canon-kit}"
KIT_VERSION="__KIT_VERSION__"

# Refuse to run unless the template was version-stamped. The sentinel is assembled
# from two literals so the stamping step (sed s/__KIT_VERSION__/<ver>/) only rewrites
# the KIT_VERSION assignment above — never this guard line.
if [ "$KIT_VERSION" = "__KIT""_VERSION__" ]; then
  printf 'error: install.sh was not stamped with a version (see scripts/release-install.sh)\n' >&2
  exit 1
fi

log()  { printf '[theorem] %s\n' "$*" >&2; }
warn() { printf '[theorem] warning: %s\n' "$*" >&2; }
die()  { printf '[theorem] error: %s\n' "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

# ---- arg parse: --sandbox [init|clear]; the rest passes through to `tait install` --
# `--sandbox init`  installs everything under ./sandbox (CLI + store + a fake profile) and
#                   verifies it, WITHOUT touching the real ~/.theorem or your shell profile.
# `--sandbox clear` removes the sandbox install (wipes ./sandbox, keeps .gitkeep).
SANDBOX_MODE=0
for _a in "$@"; do [ "$_a" = "--sandbox" ] && SANDBOX_MODE=1; done

SANDBOX_ACTION="init"
_args=()
_saw_action=0
for _a in "$@"; do
  case "$_a" in
    --sandbox) ;;                         # consumed
    init|clear)
      if [ "$SANDBOX_MODE" -eq 1 ] && [ "$_saw_action" -eq 0 ]; then
        SANDBOX_ACTION="$_a"; _saw_action=1
      else
        _args+=("$_a")
      fi
      ;;
    *) _args+=("$_a") ;;
  esac
done
set -- ${_args[@]+"${_args[@]}"}

# ---- where everything lands --------------------------------------------------
# THEOREM_DIR is the single home for the tool and its store (the nvm NVM_DIR analogue).
SANDBOX_ROOT=""
if [ "$SANDBOX_MODE" -eq 1 ]; then
  SANDBOX_ROOT="$(pwd)/sandbox"

  # `--sandbox clear`: wipe the sandbox install and stop (no download/install).
  if [ "$SANDBOX_ACTION" = "clear" ]; then
    if [ -d "$SANDBOX_ROOT" ] && \
       [ -n "$(find "$SANDBOX_ROOT" -mindepth 1 -not -name .gitkeep -print -quit 2>/dev/null)" ]; then
      find "$SANDBOX_ROOT" -mindepth 1 -not -name .gitkeep -exec rm -rf {} +
      log "cleared ${SANDBOX_ROOT} (kept .gitkeep)"
    else
      log "nothing to clear (${SANDBOX_ROOT})"
    fi
    exit 0
  fi

  # `--sandbox init` (default): make ./sandbox a fake $HOME so the layout mirrors a REAL
  # install — $THEOREM_DIR and the profile we edit all land under ./sandbox.
  mkdir -p "$SANDBOX_ROOT"
  export HOME="$SANDBOX_ROOT"
  export USERPROFILE="$SANDBOX_ROOT"           # (Windows parity)
  unset THEOREM_GLOBAL_HOME                     # store default -> $THEOREM_DIR
fi

THEOREM_DIR="${THEOREM_DIR:-${HOME}/.theorem}"
SRC_DIR="${THEOREM_DIR}/src"
BIN_DIR="${THEOREM_DIR}/bin"
LOADER="${THEOREM_DIR}/tait.sh"
TAIT="${BIN_DIR}/tait"

# ---- brand banner ------------------------------------------------------------
# Shown once at the top of an install. Degrades 24-bit truecolor gradient ->
# basic color -> plain text based on TTY / NO_COLOR / TERM / COLORTERM.
_color=0
if [[ -t 2 && -z "${NO_COLOR:-}" && "${TERM:-}" != "dumb" ]]; then
  _color=1
  case "${COLORTERM:-}" in
    *truecolor*|*24bit*) _color=2 ;;
  esac
fi
_grad=( '79;143;247' '106;130;240' '138;120;232' '168;111;216' '197;102;192' '221;94;158' '232;92;122' )

_paint() {
  if [[ "${_color}" -ge 1 ]]; then printf '\033[%sm%s\033[0m' "$1" "$2"; else printf '%s' "$2"; fi
}

_brow() {
  local ind='   '
  if [[ "${_color}" -ge 2 ]]; then
    printf '%s' "$ind"
    printf '\033[1;38;2;%sm%s' "${_grad[0]}" "$1"
    printf '\033[1;38;2;%sm%s' "${_grad[1]}" "$2"
    printf '\033[1;38;2;%sm%s' "${_grad[2]}" "$3"
    printf '\033[1;38;2;%sm%s' "${_grad[3]}" "$4"
    printf '\033[1;38;2;%sm%s' "${_grad[4]}" "$5"
    printf '\033[1;38;2;%sm%s' "${_grad[5]}" "$6"
    printf '\033[1;38;2;%sm%s' "${_grad[6]}" "$7"
    printf '\033[0m\n'
  elif [[ "${_color}" -eq 1 ]]; then
    printf '%s\033[1;38;5;75m%s%s%s%s%s%s%s\033[0m\n' "$ind" "$1" "$2" "$3" "$4" "$5" "$6" "$7"
  else
    printf '%s%s%s%s%s%s%s%s\n' "$ind" "$1" "$2" "$3" "$4" "$5" "$6" "$7"
  fi
}

_banner() {
  printf '\n'
  _brow '████████╗' '██╗  ██╗' '███████╗' ' ██████╗ ' '██████╗ ' '███████╗' '███╗   ███╗'
  _brow '╚══██╔══╝' '██║  ██║' '██╔════╝' '██╔═══██╗' '██╔══██╗' '██╔════╝' '████╗ ████║'
  _brow '   ██║   ' '███████║' '█████╗  ' '██║   ██║' '██████╔╝' '█████╗  ' '██╔████╔██║'
  _brow '   ██║   ' '██╔══██║' '██╔══╝  ' '██║   ██║' '██╔══██╗' '██╔══╝  ' '██║╚██╔╝██║'
  _brow '   ██║   ' '██║  ██║' '███████╗' '╚██████╔╝' '██║  ██║' '███████╗' '██║ ╚═╝ ██║'
  _brow '   ╚═╝   ' '╚═╝  ╚═╝' '╚══════╝' ' ╚═════╝ ' '╚═╝  ╚═╝' '╚══════╝' '╚═╝     ╚═╝'
  printf '\n'
  printf '   '; _paint '2' "installing canon-kit v${KIT_VERSION} · tait CLI · the-ai-theorem/canon"; printf '\n\n'
}

# ---- find a Python 3.9+ interpreter -----------------------------------------
_find_python() {
  local c
  for c in python3 python; do
    if have "$c" && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
      printf '%s' "$c"
      return 0
    fi
  done
  return 1
}

# ---- write the launcher + loader --------------------------------------------
_write_launcher() {
  mkdir -p "$BIN_DIR"
  # bin/tait — self-contained launcher. The kit source path is baked in; Python is
  # resolved at runtime so the launcher keeps working if python3/python moves on PATH.
  cat > "$TAIT" <<EOF
#!/bin/sh
# tait — canon-kit launcher (self-contained; runs the bundled Python source).
TAIT_SRC="${SRC_DIR}"
for _py in python3 python; do
  command -v "\$_py" >/dev/null 2>&1 && exec env PYTHONPATH="\${TAIT_SRC}\${PYTHONPATH:+:\$PYTHONPATH}" "\$_py" -m packages "\$@"
done
echo "tait: Python 3.9+ is required but was not found on PATH" >&2
exit 1
EOF
  chmod +x "$TAIT"
}

_write_loader() {
  # tait.sh — sourced from the shell profile; puts $THEOREM_DIR/bin on PATH (idempotently).
  # When *executed* directly (./tait.sh) it prints usage instead, since a child process
  # cannot change the parent shell's PATH.
  cat > "$LOADER" <<'EOF'
#!/bin/sh
# tait loader — *source* this from your shell profile to put `tait` on PATH.
# Sourcing adds the launcher to PATH for the current shell; running it directly
# (./tait.sh) only prints usage, since a child process can't change your PATH.

# Detect sourced-vs-executed across sh / bash / zsh.
_tait_sourced=0
if [ -n "${BASH_SOURCE:-}" ]; then
  [ "${BASH_SOURCE}" != "${0}" ] && _tait_sourced=1
elif [ -n "${ZSH_VERSION:-}" ]; then
  case "${ZSH_EVAL_CONTEXT:-}" in *file*) _tait_sourced=1 ;; esac
else
  case "${0##*/}" in tait.sh) _tait_sourced=0 ;; *) _tait_sourced=1 ;; esac
fi

if [ "${_tait_sourced}" = "1" ]; then
  THEOREM_DIR="${THEOREM_DIR:-$HOME/.theorem}"
  case ":${PATH}:" in
    *":${THEOREM_DIR}/bin:"*) ;;
    *) PATH="${THEOREM_DIR}/bin:${PATH}" ;;
  esac
  export THEOREM_DIR PATH
  unset _tait_sourced
else
  # Executed directly: a child process can't change the parent shell's PATH, but we can
  # still locate tait and show its help. Resolve THEOREM_DIR from env, else this file's dir.
  if [ -z "${THEOREM_DIR:-}" ]; then
    case "$0" in
      */*) THEOREM_DIR=$(CDPATH= cd -- "${0%/*}" 2>/dev/null && pwd) ;;
    esac
    [ -n "${THEOREM_DIR:-}" ] || THEOREM_DIR="$HOME/.theorem"
  fi
  cat <<'USAGE'
tait.sh is a shell loader — *source* it to put `tait` on your PATH for this shell:
  . "$THEOREM_DIR/tait.sh"     # new terminals do this automatically (shell profile)

Showing `tait --help`:

USAGE
  _tait="${THEOREM_DIR}/bin/tait"
  if [ -x "$_tait" ]; then
    "$_tait" --help
  else
    echo "tait launcher not found at ${_tait}" >&2
    exit 1
  fi
fi
EOF
  chmod +x "$LOADER"
}

# ---- inject the nvm-style block into the shell profile -----------------------
TAIT_BLOCK_BEGIN="# >>> theorem (canon-kit) initialize >>>"
TAIT_BLOCK_END="# <<< theorem (canon-kit) initialize <<<"

# The literal THEOREM_DIR to export in the profile: keep it portable ("$HOME/.theorem")
# for the default location; otherwise pin the absolute custom path.
_profile_dir_literal() {
  if [ "$THEOREM_DIR" = "${HOME}/.theorem" ]; then
    printf '%s' '"$HOME/.theorem"'
  else
    printf '"%s"' "$THEOREM_DIR"
  fi
}

_profile_block() {
  printf '%s\n' "$TAIT_BLOCK_BEGIN"
  printf 'export THEOREM_DIR=%s\n' "$(_profile_dir_literal)"
  printf '%s\n' '[ -s "$THEOREM_DIR/tait.sh" ] && \. "$THEOREM_DIR/tait.sh"  # This loads tait'
  printf '%s\n' "$TAIT_BLOCK_END"
}

# Profiles to edit: an explicit $THEOREM_PROFILE wins; otherwise every common rc that
# exists, PLUS ~/.profile (created if needed). ~/.profile is always included so login
# shells find tait — interactive bash reads ~/.bashrc, but a bash *login* shell reads
# ~/.bash_profile||~/.profile, while zsh reads ~/.zshrc. The block is idempotent, so the
# overlap is harmless.
_profile_targets() {
  if [ -n "${THEOREM_PROFILE:-}" ]; then
    printf '%s\n' "$THEOREM_PROFILE"
    return
  fi
  local f
  for f in "${HOME}/.bashrc" "${HOME}/.zshrc" "${HOME}/.bash_profile"; do
    [ -f "$f" ] && printf '%s\n' "$f"
  done
  printf '%s\n' "${HOME}/.profile"   # always (login-shell fallback; created if missing)
}

_inject_profiles() {
  local edited="" f
  while IFS= read -r f; do
    [ -n "$f" ] || continue
    if [ -f "$f" ] && grep -qF "$TAIT_BLOCK_BEGIN" "$f" 2>/dev/null; then
      log "profile already configured: $f"
      edited="${edited} ${f}"
      continue
    fi
    mkdir -p "$(dirname "$f")"
    { printf '\n'; _profile_block; } >> "$f"
    log "added tait to profile: $f"
    edited="${edited} ${f}"
  done <<EOF
$(_profile_targets)
EOF
  printf '%s' "${edited# }"
}

# ---- download kit source tarball --------------------------------------------
# Base host for the source tarball; override for enterprise mirrors or offline/sandbox
# tests (e.g. a local http server). Defaults to github.com.
KIT_BASE_URL="${CANON_KIT_BASE_URL:-https://github.com}"
kit_url="${KIT_BASE_URL}/${KIT_REPO}/archive/refs/tags/v${KIT_VERSION}.tar.gz"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

_banner >&2
[ "$SANDBOX_MODE" -eq 1 ] && \
  log "sandbox init → installing into ${THEOREM_DIR} (fake HOME=${SANDBOX_ROOT}; real ~/ untouched)"

PY="$(_find_python || true)"
[ -n "$PY" ] || die "Python 3.9+ is required but was not found — install Python 3.9+ and re-run"

log "downloading canon-kit v${KIT_VERSION}..."
if have curl; then
  curl -fsSL -o "$tmp/kit.tgz" "$kit_url" \
    || die "could not download canon-kit v${KIT_VERSION} (tag v${KIT_VERSION} in ${KIT_REPO} not found?)"
elif have wget; then
  wget -qO "$tmp/kit.tgz" "$kit_url" \
    || die "could not download canon-kit v${KIT_VERSION}"
else
  die "curl or wget is required"
fi

stage="${tmp}/kit"
mkdir -p "$stage"
tar -xzf "$tmp/kit.tgz" -C "$stage" --strip-components=1
[ -f "${stage}/pyproject.toml" ] && [ -d "${stage}/packages" ] \
  || die "downloaded kit is missing packages/ — corrupt tarball?"

# ---- install (self-contained): refresh src/, keep the data store -------------
log "installing tait into ${THEOREM_DIR} (self-contained; no uv/pip)..."
mkdir -p "$THEOREM_DIR"
rm -rf "$SRC_DIR"
mkdir -p "$SRC_DIR"
cp -R "${stage}/packages" "${SRC_DIR}/packages"
[ -f "${stage}/pyproject.toml" ] && cp "${stage}/pyproject.toml" "${SRC_DIR}/pyproject.toml"

_write_launcher
_write_loader

# Make the launcher usable in THIS process for the verify + passthrough below.
case ":${PATH}:" in *":${BIN_DIR}:"*) ;; *) export PATH="${BIN_DIR}:${PATH}" ;; esac

[ -x "$TAIT" ] || die "install finished but ${TAIT} is missing"
log "installed: ${TAIT} ($("$TAIT" version 2>/dev/null || echo '?'))"

edited_profiles="$(_inject_profiles)"

# ---- sandbox mode: populate the store like a real install, then verify -------
if [ "$SANDBOX_MODE" -eq 1 ]; then
  if [ $# -eq 0 ]; then set -- the-ai-theorem/canon; fi
  log "populating store  (${TAIT} install $*)"
  "$TAIT" install "$@" --dest "${SANDBOX_ROOT}/project" >&2 \
    || { warn "canon install failed (offline / not found) — creating an empty store skeleton"; "$TAIT" doctor >&2 || true; }

  log "sandbox verify: 'tait version' && 'status' && loader on a fresh shell"
  "$TAIT" version >&2 || die "sandbox verify failed: 'version' did not run"
  ( cd "${SANDBOX_ROOT}/project" 2>/dev/null && "$TAIT" status >&2 ) || "$TAIT" status >&2 || true
  # prove the profile block makes `tait` resolvable in a brand-new login shell
  if env -i HOME="$SANDBOX_ROOT" PATH="/usr/bin:/bin" sh -lc 'command -v tait >/dev/null && tait version' >&2 2>/dev/null; then
    log "fresh-shell check: profile block puts 'tait' on PATH ✓"
  else
    warn "fresh-shell check: could not confirm 'tait' via the profile (sh -l may not read it)"
  fi
  cat >&2 <<EOF

✓ install.sh works — installed under ./sandbox as a fake \$HOME (≡ a real ~/ install):
  ${BIN_DIR}/tait        # the launcher (≡ ~/.theorem/bin/tait)
  ${SRC_DIR}/            # the bundled kit source
  ${LOADER}              # the shell loader (sourced by your profile)
  ${THEOREM_DIR}/canon/  # the global store (cached canons)
  ${edited_profiles:-<none>}   # profile(s) the block was added to

Use it:
  HOME="${SANDBOX_ROOT}" ${TAIT} status
Remove it (keeps .gitkeep):
  find ${SANDBOX_ROOT} -mindepth 1 -not -name .gitkeep -exec rm -rf {} +
EOF
  exit 0
fi

# ---- optional: install a canon into the current project ----------------------
if [ $# -gt 0 ]; then
  log "running: tait install $*"
  "$TAIT" install "$@"
fi

cat >&2 <<EOF

canon-kit installed — the 'tait' CLI lives in ${THEOREM_DIR}.

  tait    : ${TAIT}
  version : $("$TAIT" version 2>/dev/null || echo '?')

To start using tait, open a NEW terminal, or run this in the current one:

  export THEOREM_DIR="${THEOREM_DIR}"
  [ -s "\$THEOREM_DIR/tait.sh" ] && \. "\$THEOREM_DIR/tait.sh"

Then:
  tait install the-ai-theorem/canon     # cache canon + link this project
  tait status
  tait doctor
EOF
