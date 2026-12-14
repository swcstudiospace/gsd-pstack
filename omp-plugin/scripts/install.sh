#!/usr/bin/env bash
# Install (link) the gsd-poteto skill into $HOME/.agents/skills/.
# Idempotent: safe to re-run; an existing link is replaced, anything else is left alone.
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../skills/gsd-poteto" && pwd)"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
DEST_DIR="${HOME}/.agents/skills/gsd-poteto"

# Initialize submodules when git metadata is present (a fresh clone may
# have been made without --recurse-submodules). Fail-soft: warn and
# continue so the link and dependency steps below still run.
if [ -f "${REPO_ROOT}/.gitmodules" ] && command -v git >/dev/null 2>&1; then
  git -C "${REPO_ROOT}" submodule update --init --recursive \
    || echo "warning: submodule init failed; continuing (run 'git submodule update --init --recursive' manually)" >&2
fi

mkdir -p "$(dirname "${DEST_DIR}")"

if [ -e "${DEST_DIR}" ] && [ ! -L "${DEST_DIR}" ]; then
  echo "exists (not a link, leaving alone): ${DEST_DIR}" >&2
  exit 1
fi

ln -sfn "${SRC_DIR}" "${DEST_DIR}"

echo "linked: ${DEST_DIR} -> $(readlink "${DEST_DIR}")"
for f in "${DEST_DIR}/SKILL.md"; do
  if [ -f "${f}" ]; then
    echo "linked file: ${f}"
  fi
done

# Install Python dependencies into the user/venv python when pip is
# available. Fail-soft: if python3/pip is absent (or the install
# fails), warn and continue so a fresh-clone install is not broken.
if [ -f "${REPO_ROOT}/requirements.txt" ]; then
  if command -v python3 >/dev/null 2>&1 && python3 -m pip --version >/dev/null 2>&1; then
    python3 -m pip install -r "${REPO_ROOT}/requirements.txt" \
      || echo "warning: dependency install failed; continuing (run 'python3 -m pip install -r requirements.txt' manually)" >&2
  else
    echo "warning: python3/pip not available; skipping dependency install (run 'python3 -m pip install -r requirements.txt' manually)" >&2
  fi
fi
