#!/usr/bin/env bash
# validate-canon-layout.sh — verify a ./canon checkout follows the canon layout convention.
# The layout convention is mirrored from packages/source.py (LayoutConfig);
# overridable via the same env vars so it stays in sync with the installer.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
content="$root/canon"

# Layout convention (keep in sync with LayoutConfig.from_env in packages/source.py).
CANON_CORE_DIRS="${CANON_CORE_DIRS:-templates knowledge glossary}"
CANON_CORE_FILES="${CANON_CORE_FILES:-theorem-config.md}"
CANON_DOMAIN_DIR="${CANON_DOMAIN_DIR:-domain}"

errors=0 warnings=0
err()  { printf 'ERROR: %s\n' "$*" >&2; errors=$((errors+1)); }
warn() { printf 'WARN:  %s\n' "$*"; warnings=$((warnings+1)); }
ok()   { printf 'ok:    %s\n' "$*"; }

[ -d "$content" ] || { printf 'ERROR: canon/ not found at %s\n  Place a canon checkout there (e.g. git clone https://github.com/the-ai-theorem/canon.git canon)\n' "$content" >&2; exit 1; }

# required dirs (CANON_CORE_DIRS from layout.sh)
for d in $CANON_CORE_DIRS; do
  if [ -d "$content/$d" ]; then
    ok "$d/"
  else
    err "$d/ missing (required by CANON_CORE_DIRS)"
  fi
done

# required root files (CANON_CORE_FILES from layout.sh)
for f in $CANON_CORE_FILES; do
  if [ -f "$content/$f" ]; then
    ok "$f"
  else
    err "$f missing (required by CANON_CORE_FILES)"
  fi
done

# domain dir
ddir="$content/$CANON_DOMAIN_DIR"
if [ -d "$ddir" ]; then
  ok "$CANON_DOMAIN_DIR/"
  for dd in "$ddir"/*/; do
    [ -d "$dd" ] || continue
    name="$(basename "$dd")"
    if [ -f "$dd/_DOMAIN.md" ]; then
      ok "domain/$name/_DOMAIN.md"
    else
      warn "domain/$name/ missing _DOMAIN.md"
    fi
  done
else
  warn "$CANON_DOMAIN_DIR/ not found (no domains defined yet)"
fi

# frontmatter check on all .md files
while IFS= read -r f; do
  rel="${f#"$content"/}"
  first="$(head -n1 "$f")"
  if [ "$first" != "---" ]; then
    warn "$rel: no YAML frontmatter (first line is not '---')"
    continue
  fi
  for key in title description status; do
    grep -q "^${key}:" "$f" || warn "$rel: frontmatter missing '${key}:'"
  done
done < <(find "$content" -name '*.md' | LC_ALL=C sort)

printf '\nvalidate-canon-layout: %d error(s), %d warning(s)\n' "$errors" "$warnings"
[ "$errors" -eq 0 ] || exit 1
