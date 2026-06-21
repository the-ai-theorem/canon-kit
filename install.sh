#!/usr/bin/env bash
# canon-kit entrypoint on branch 'main' — intentionally NOT installable.
# Release tags ship a stamped install.sh (from scripts/release-install.sh) that
# self-installs the pure-Python `tait` CLI under $THEOREM_DIR (~/.theorem) and wires a
# shell loader, nvm-style. See RELEASE.md.
#
# Running this stub prints a banner + the available install options, then exits 1
# (only tagged releases install — see the note at the bottom of the screen).
set -euo pipefail

_root="$(cd "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
_ver="$(tr -d '[:space:]' < "${_root}/VERSION" 2>/dev/null || true)"
_tag="${_ver:+v${_ver}}"

if [[ -z "${_tag}" ]]; then
  _tag="<tag>"
  _hint="See https://github.com/the-ai-theorem/canon-kit/releases for the latest tag."
else
  _hint="Current release tag (from VERSION): ${_tag}"
fi

_url="https://raw.githubusercontent.com/the-ai-theorem/canon-kit/${_tag}/install.sh"
_psurl="https://raw.githubusercontent.com/the-ai-theorem/canon-kit/${_tag}/install.ps1"

# ---- dev sandbox install (from THIS checkout; no release/download needed) ------
# Branch 'main' ships a refuse-stub, but a developer still needs to verify the install
# flow locally. `--sandbox` installs the CLI from this working tree into ./sandbox
# (an isolated fake $HOME) exactly the way the release installer does — self-contained
# under ./sandbox/.theorem, with a launcher, loader, and an injected profile block.
#   ./install.sh --sandbox init     install this checkout into ./sandbox + verify
#   ./install.sh --sandbox clear    remove the sandbox install (keeps .gitkeep)
_is_sandbox=0
for _a in "$@"; do [ "$_a" = "--sandbox" ] && _is_sandbox=1; done
if [ "$_is_sandbox" -eq 1 ]; then
  _sandbox_action="init"; _saw_action=0
  _canon_args=()
  for _a in "$@"; do
    case "$_a" in
      --sandbox) ;;
      init|clear) if [ "$_saw_action" -eq 0 ]; then _sandbox_action="$_a"; _saw_action=1; else _canon_args+=("$_a"); fi ;;
      *) _canon_args+=("$_a") ;;
    esac
  done

  _log()  { printf '[theorem] %s\n' "$*" >&2; }
  _die()  { printf '[theorem] error: %s\n' "$*" >&2; exit 1; }
  _have() { command -v "$1" >/dev/null 2>&1; }
  _sandbox_home="$(pwd)/sandbox"

  if [ "$_sandbox_action" = "clear" ]; then
    if [ -d "$_sandbox_home" ] && \
       [ -n "$(find "$_sandbox_home" -mindepth 1 -not -name .gitkeep -print -quit 2>/dev/null)" ]; then
      find "$_sandbox_home" -mindepth 1 -not -name .gitkeep -exec rm -rf {} +
      _log "cleared ${_sandbox_home} (kept .gitkeep)"
    else
      _log "nothing to clear (${_sandbox_home})"
    fi
    exit 0
  fi

  # init: install AS IF ./sandbox were $HOME, so the layout matches a REAL install —
  # $THEOREM_DIR (~/.theorem), its src/bin/loader, and the edited profile all land
  # under ./sandbox. Self-contained: copy this checkout's source; no uv/pip/download.
  [ -d "${_root}/packages" ] || _die "${_root}/packages not found"
  [ ${#_canon_args[@]} -eq 0 ] && _canon_args=("the-ai-theorem/canon")

  _py=""
  for _c in python3 python; do
    if _have "$_c" && "$_c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
      _py="$_c"; break
    fi
  done
  [ -n "$_py" ] || _die "Python 3.9+ is required but was not found"

  export HOME="$_sandbox_home"
  export USERPROFILE="$_sandbox_home"
  unset THEOREM_GLOBAL_HOME
  _theorem_dir="${_sandbox_home}/.theorem"
  _src="${_theorem_dir}/src"
  _bin="${_theorem_dir}/bin"
  _loader="${_theorem_dir}/tait.sh"
  _tait="${_bin}/tait"

  _log "sandbox init → installing this checkout into ${_theorem_dir} (self-contained; no uv/pip)"
  rm -rf "$_src"; mkdir -p "$_src" "$_bin"
  cp -R "${_root}/packages" "${_src}/packages"
  [ -f "${_root}/pyproject.toml" ] && cp "${_root}/pyproject.toml" "${_src}/pyproject.toml"

  cat > "$_tait" <<EOF
#!/bin/sh
# tait — canon-kit launcher (self-contained; runs the bundled Python source).
TAIT_SRC="${_src}"
for _py in python3 python; do
  command -v "\$_py" >/dev/null 2>&1 && exec env PYTHONPATH="\${TAIT_SRC}\${PYTHONPATH:+:\$PYTHONPATH}" "\$_py" -m packages "\$@"
done
echo "tait: Python 3.9+ is required but was not found on PATH" >&2
exit 1
EOF
  chmod +x "$_tait"

  cat > "$_loader" <<'EOF'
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
  chmod +x "$_loader"

  _profile="${_sandbox_home}/.profile"
  _begin="# >>> theorem (canon-kit) initialize >>>"
  if [ -f "$_profile" ] && grep -qF "$_begin" "$_profile" 2>/dev/null; then
    _log "profile already configured: $_profile"
  else
    {
      printf '\n%s\n' "$_begin"
      printf '%s\n' 'export THEOREM_DIR="$HOME/.theorem"'
      printf '%s\n' '[ -s "$THEOREM_DIR/tait.sh" ] && \. "$THEOREM_DIR/tait.sh"  # This loads tait'
      printf '%s\n' "# <<< theorem (canon-kit) initialize <<<"
    } >> "$_profile"
    _log "added tait to profile: $_profile"
  fi

  export PATH="${_bin}:${PATH}"

  # Populate the store exactly like a real install: cache the canon + link a sample project.
  _log "populating store  (tait install ${_canon_args[*]})"
  if "$_tait" install "${_canon_args[@]}" --dest "${_sandbox_home}/project" >&2; then
    :
  else
    _log "warning: canon install failed (offline / not found) — creating an empty store skeleton"
    "$_tait" doctor >&2 || true
  fi

  _log "sandbox verify: 'tait version' && 'status'"
  "$_tait" version >&2 || _die "verify failed: 'version' did not run"
  ( cd "${_sandbox_home}/project" 2>/dev/null && "$_tait" status >&2 ) || "$_tait" status >&2 || true
  if env -i HOME="$_sandbox_home" PATH="/usr/bin:/bin" sh -lc 'command -v tait >/dev/null && tait version' >&2 2>/dev/null; then
    _log "fresh-shell check: profile block puts 'tait' on PATH ✓"
  fi
  cat >&2 <<EOF

✓ install.sh works — installed under ./sandbox as a fake \$HOME (≡ a real ~/ install):
  ${_bin}/tait        # the launcher (≡ ~/.theorem/bin/tait)
  ${_src}/            # the bundled kit source
  ${_loader}          # the shell loader (sourced by your profile)
  ${_theorem_dir}/canon/   # the global store (cached canons)
  ${_profile}              # profile the block was added to

Use it:
  HOME="${_sandbox_home}" ${_tait} status
Remove it (keeps .gitkeep):
  ./install.sh --sandbox clear
EOF
  exit 0
fi

# ---- color support -----------------------------------------------------------
#   0 = none, 1 = basic ANSI color, 2 = 24-bit truecolor gradient
_color=0
if [[ -t 2 && -z "${NO_COLOR:-}" && "${TERM:-}" != "dumb" ]]; then
  _color=1
  case "${COLORTERM:-}" in
    *truecolor*|*24bit*) _color=2 ;;
  esac
fi

# blue -> pink, one stop per glyph of "THEOREM"
_grad=(
  '79;143;247'
  '106;130;240'
  '138;120;232'
  '168;111;216'
  '197;102;192'
  '221;94;158'
  '232;92;122'
)

# _paint <sgr-params> <text> — wrap text in an SGR sequence when color is on
_paint() {
  if [[ "${_color}" -ge 1 ]]; then
    printf '\033[%sm%s\033[0m' "$1" "$2"
  else
    printf '%s' "$2"
  fi
}

# _brow <seg1> .. <seg7> — print one banner row, gradient per glyph group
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

_screen() {
  printf '\n'
  _brow '████████╗' '██╗  ██╗' '███████╗' ' ██████╗ ' '██████╗ ' '███████╗' '███╗   ███╗'
  _brow '╚══██╔══╝' '██║  ██║' '██╔════╝' '██╔═══██╗' '██╔══██╗' '██╔════╝' '████╗ ████║'
  _brow '   ██║   ' '███████║' '█████╗  ' '██║   ██║' '██████╔╝' '█████╗  ' '██╔████╔██║'
  _brow '   ██║   ' '██╔══██║' '██╔══╝  ' '██║   ██║' '██╔══██╗' '██╔══╝  ' '██║╚██╔╝██║'
  _brow '   ██║   ' '██║  ██║' '███████╗' '╚██████╔╝' '██║  ██║' '███████╗' '██║ ╚═╝ ██║'
  _brow '   ╚═╝   ' '╚═╝  ╚═╝' '╚══════╝' ' ╚═════╝ ' '╚═╝  ╚═╝' '╚══════╝' '╚═╝     ╚═╝'
  printf '\n'
  printf '   '; _paint '2' 'canon-kit · self-contained installer for the tait CLI · the-ai-theorem/canon'; printf '\n'
  printf '   '; _paint '2' "${_hint}"; printf '\n\n'

  printf '   '; _paint '1;4' 'Get started'; printf '\n\n'

  printf '   '; _paint '1;36' '1'; printf '  '; _paint '1' 'Install the tait CLI'; printf '  '; _paint '2' '(macOS / Linux · no uv/pip needed)'; printf '\n'
  printf '       '; _paint '2' "curl -o- ${_url} | bash"; printf '\n'
  printf '       '; _paint '2' "wget -qO- ${_url} | bash"; printf '\n\n'

  printf '   '; _paint '1;36' '2'; printf '  '; _paint '1' 'Load tait in your shell'; printf '  '; _paint '2' '(added to your profile automatically; for the current shell)'; printf '\n'
  printf '       '; _paint '2' 'export THEOREM_DIR="$HOME/.theorem"'; printf '\n'
  printf '       '; _paint '2' '[ -s "$THEOREM_DIR/tait.sh" ] && \. "$THEOREM_DIR/tait.sh"'; printf '\n\n'

  printf '   '; _paint '1;36' '3'; printf '  '; _paint '1' 'Install the CLI and link a canon in one step'; printf '\n'
  printf '       '; _paint '2' "curl -o- ${_url} | bash -s -- the-ai-theorem/canon"; printf '\n\n'

  printf '   '; _paint '1;36' '4'; printf '  '; _paint '1' 'Windows'; printf '  '; _paint '2' '(PowerShell)'; printf '\n'
  printf '       '; _paint '2' "powershell -ExecutionPolicy ByPass -c \"irm ${_psurl} | iex\""; printf '\n\n'

  printf '   '; _paint '1;36' '5'; printf '  '; _paint '1' 'Develop / verify from this checkout'; printf '  '; _paint '2' '(no release needed)'; printf '\n'
  printf '       '; _paint '2' './install.sh --sandbox init     # install this tree into ./sandbox + verify'; printf '\n'
  printf '       '; _paint '2' './install.sh --sandbox clear    # remove the sandbox install'; printf '\n\n'

  printf '   '; _paint '33' '!'; printf '  '; _paint '2' "Branch 'main' ships this stub and does not install — use a tagged URL above."; printf '\n\n'
}

_screen >&2
exit 1
