# Contributing to gsd-pstack

Thin superproject: this repo owns the skeleton (submodule layout, installer
entry points, repo-level CI, bump automation). Core logic lives upstream in
`gsd-core` and `plugins` — never duplicate or vendor it here.

## Prerequisites

- git (with submodule support), bash, and `gh` CLI.
- A fresh clone with initialized submodules (see below).

## Setup

```sh
git clone --recurse-submodules <this-repo-url>
# or, if already cloned without submodules:
git submodule update --init --recursive
./omp-plugin/scripts/install.sh
```

The installer links the skill and installs the Python dependencies; where the
system Python is externally managed it uses `.venv/` and prints that
interpreter.

`gsd-core/` (tracked branch `next`), `plugins/` and `superpowers/` (tracked
branch `main`) are read-only submodules. Never commit inside them from this repo
— make the change upstream. The weekly bump-bot carries in `gsd-core` and
`plugins`; `superpowers` is bumped by hand.

## Before you open a PR

- Install the dependencies (in a venv if your Python is externally managed):
  `python3 -m pip install --require-hashes -r requirements.txt`.
- Lint with the ruff pinned in `requirements-ci.txt` (installed with
  `--require-hashes`, like `requirements.txt`): `ruff check .`.
- Run the tests: `python3 -m unittest discover -s tests`.
- Run the validator: `bash omp-plugin/scripts/validate-plugins.sh`.
- CI (`ci.yml`) also runs the script self-tests, the TypeScript tests and type
  check, and the quality gates, and runs the unit tests again on Python 3.11.
- Keep the change to this repo's own files (`omp-plugin/`, installer, docs,
  workflows). Submodule files are out of scope.

## Branches and PRs

- One branch per change, branched from `main`. Never push direct to `main`.
- Open the PR ready for review, never as a draft.
- Title: `type(scope): subject` (e.g. `docs(contrib): lean contributing guide`).
- Body: at most 40 lines, with these `##` headings in this order — drop any
  that are empty:
  `Why`, `What changed`, `Scope`, `Tradeoffs`, `Blast Radius`, `Verification`.
- Put logs, long tables, and run histories in a file or PR comment and link to
  them from the body.

## Merge gate

- Green CI and Muse Code Review 5/5 with zero open comments are required
  before merge.

## License

Copyright (C) 2026 Spectrum Web Co (@swcstudiospace). This project is
licensed under the GNU AGPL-3.0-only license (see [LICENSE](LICENSE)).
`gsd-core/` and `plugins/` are read-only submodules — never edit or copy
their contents here; make changes upstream and let the bump-bot carry them in.
Tests run via `python3 -m unittest discover -s tests`.
