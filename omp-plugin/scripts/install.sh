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

# Install Python dependencies with pip when available. An externally managed
# system Python (PEP 668) outside a venv rejects pip installs, so use
# ${REPO_ROOT}/.venv there. Fail-soft: if python3/pip is absent (or the venv or
# install fails), warn and continue so a fresh-clone install is not broken.
if [ -f "${REPO_ROOT}/requirements.txt" ]; then
  python=python3
  if command -v python3 >/dev/null 2>&1 && python3 -c '
import os, sys, sysconfig
marker = os.path.join(sysconfig.get_path("stdlib"), "EXTERNALLY-MANAGED")
sys.exit(0 if sys.prefix == sys.base_prefix and os.path.isfile(marker) else 1)
'; then
    # Re-running reuses .venv. It is as trusted as the checkout: whoever can plant one here can
    # also edit this script. A failed venv step leaves python=python3.
    if python3 -m venv "${REPO_ROOT}/.venv"; then
      python="${REPO_ROOT}/.venv/bin/python"
    else
      echo "warning: could not create ${REPO_ROOT}/.venv (is the python3 venv package installed?)" >&2
    fi
  fi
  manual="run '${python} -m pip install --require-hashes -r ${REPO_ROOT}/requirements.txt' manually"
  if command -v "${python}" >/dev/null 2>&1 && "${python}" -m pip --version >/dev/null 2>&1; then
    if "${python}" -m pip install --require-hashes -r "${REPO_ROOT}/requirements.txt"; then
      echo "dependencies installed; run the server with: $(command -v "${python}")"
    else
      echo "warning: dependency install failed; continuing (${manual})" >&2
    fi
  else
    echo "warning: python3/pip not available; skipping dependency install (${manual})" >&2
  fi
fi
