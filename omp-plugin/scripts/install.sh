#!/usr/bin/env bash
# Install (link) the gsd-poteto skill into $HOME/.agents/skills/.
# Idempotent: safe to re-run; an existing link is replaced, anything else is left alone.
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../skills/gsd-poteto" && pwd)"
DEST_DIR="${HOME}/.agents/skills/gsd-poteto"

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
