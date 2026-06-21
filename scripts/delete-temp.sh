#!/usr/bin/env bash
#
# delete-temp.sh — remove *.tar.gz files beneath a root directory.
#
# WARNING: the default root is "/". On Linux that targets EVERY *.tar.gz on the
# whole filesystem, which is destructive and irreversible. For that reason this
# script runs in DRY-RUN mode by default: it only lists what it *would* delete.
# You must pass --apply to actually remove anything.

set -euo pipefail

root="/"
apply=0
quiet=0
include_tgz=0

usage() {
  cat <<'EOF'
delete-temp.sh — remove *.tar.gz files beneath a root directory.

WARNING: default root is "/", i.e. every *.tar.gz on the system (Linux).
Runs as DRY-RUN by default; pass --apply to actually delete.

Usage:
  delete-temp.sh [--root DIR] [--apply] [--include-tgz] [--quiet] [DIR]

  --root DIR      directory to scan (default: /); a positional DIR also works
  --apply, --yes  actually delete (omit to only preview)
  --include-tgz   also match *.tgz in addition to *.tar.gz
  -q, --quiet     print only the final summary line
  -h, --help      show this help and exit

Exit codes: 0 success, 2 usage error.
EOF
}

die() { printf 'delete-temp: %s\n' "$*" >&2; exit 2; }
log() { [ "$quiet" -eq 1 ] || printf '%s\n' "$*"; }

while [ $# -gt 0 ]; do
  case "$1" in
    --root)           [ $# -ge 2 ] || die "--root requires a value"; root="$2"; shift 2 ;;
    --root=*)         root="${1#*=}"; shift ;;
    --apply|--yes|-y) apply=1; shift ;;
    --include-tgz)    include_tgz=1; shift ;;
    -q|--quiet)       quiet=1; shift ;;
    -h|--help)        usage; exit 0 ;;
    --)               shift; break ;;
    -*)               die "unknown option: $1 (try --help)" ;;
    *)                root="$1"; shift ;;
  esac
done

[ $# -eq 0 ] || root="$1"
[ -d "$root" ] || die "not a directory: $root"

# Build the find predicate (kept in $@ so spaces/globs stay intact).
if [ "$include_tgz" -eq 1 ]; then
  set -- -type f '(' -name '*.tar.gz' -o -name '*.tgz' ')'
else
  set -- -type f -name '*.tar.gz'
fi

count=0
# -print0 + read -d '' makes this safe for names with spaces/newlines.
while IFS= read -r -d '' f; do
  count=$((count + 1))
  if [ "$apply" -eq 1 ]; then
    rm -f -- "$f"
    log "deleted: $f"
  else
    log "would delete: $f"
  fi
done < <(find "$root" "$@" -print0 2>/dev/null)

if [ "$apply" -eq 1 ]; then
  log "delete-temp: removed $count file(s) under '$root'"
else
  log "delete-temp: DRY-RUN — $count file(s) under '$root' would be removed (use --apply to delete)"
fi
