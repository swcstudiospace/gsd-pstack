#!/usr/bin/env bash
# Assert every upstream plugin path declared in required-plugins.txt resolves.
# Usage: validate-plugins.sh [repo-root]  (defaults to this script's grandparent dir)
set -euo pipefail

ROOT="${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
LIST="$ROOT/omp-plugin/required-plugins.txt"
FAILED=0
MISSING=()

pass() { printf 'PASS: %s\n' "$1"; }
fail() { printf 'FAIL: %s\n' "$1"; FAILED=1; MISSING+=("$1"); }
# Uninitialized submodules fail closed by default: a green run must have
# verified the real upstream tree. Set ALLOW_UNINITIALIZED_SUBMODULES=1 only
# for environments that deliberately check out without submodules.
skip() {
  if [ "${ALLOW_UNINITIALIZED_SUBMODULES:-0}" = "1" ]; then
    printf 'SKIP: %s (submodule not checked out; cannot verify)\n' "$1"
  else
    fail "$1 (submodule not checked out; cannot verify)"
  fi
}

# Submodule not initialized when its top-level dir is absent or holds no entries.
submodule_uninitialized() {
  top="$1"
  case "$top" in
    plugins|gsd-core|superpowers)
      [ -d "$ROOT/$top" ] || return 0
      [ -z "$(ls -A "$ROOT/$top")" ] && return 0
      return 1
      ;;
    *) return 1 ;;
  esac
}

if [ ! -s "$LIST" ]; then
  fail "required-plugins.txt is missing or empty: $LIST"
  printf 'missing: %s\n' "${MISSING[@]}"
  exit 1
fi
pass "required-plugins.txt present and non-empty"

while IFS= read -r line || [ -n "$line" ]; do
  # Strip comments; skip blanks.
  entry="${line%%#*}"
  entry="$(printf '%s' "$entry" | tr -d '[:space:]')"
  [ -n "$entry" ] || continue
  top="${entry%%/*}"
  if [ -e "$ROOT/$entry" ]; then
    pass "$entry resolves"
  elif submodule_uninitialized "$top"; then
    skip "$entry"
  else
    fail "$entry does not resolve"
  fi
done < "$LIST"

# poteto-mode SKILL.md must exist and be non-empty.
SKILL="plugins/pstack/skills/poteto-mode/SKILL.md"
if [ -s "$ROOT/$SKILL" ]; then
  pass "$SKILL present and non-empty"
elif submodule_uninitialized "plugins"; then
  skip "$SKILL"
else
  fail "$SKILL is missing or empty"
fi

# playbooks/ must hold at least one playbook.
PLAYBOOKS="plugins/pstack/skills/poteto-mode/playbooks"
if [ -d "$ROOT/$PLAYBOOKS" ] && [ -n "$(ls "$ROOT/$PLAYBOOKS"/*.md 2>/dev/null)" ]; then
  pass "$PLAYBOOKS non-empty"
elif submodule_uninitialized "plugins"; then
  skip "$PLAYBOOKS"
else
  fail "$PLAYBOOKS has no playbooks"
fi

# Submodule dirs: absent always fails; present-but-empty is uninitialized
# (skip-gated); populated passes.
for sub in plugins gsd-core; do
  if [ ! -d "$ROOT/$sub" ]; then
    fail "submodule dir missing: $sub"
  elif [ -z "$(ls -A "$ROOT/$sub")" ]; then
    skip "$sub is not checked out; cannot verify"
  else
    pass "submodule present and initialized: $sub"
  fi
done

if [ "$FAILED" -ne 0 ]; then
  printf 'missing:\n'
  printf '  - %s\n' "${MISSING[@]}"
  exit 1
fi
echo "All plugin dependency checks passed."
