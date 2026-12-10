# gsd-pstack

Thin superproject that composes `gsd-core` and the `plugins` collection into one
working tree for the **gsd-poteto** milestone, plus the `omp-plugin` adapter that
lets the runner execute in an OMP session without forking core behavior.

This repo owns the skeleton (submodule layout, installer entry points, repo-level
CI, bump automation). Core install and runtime logic lives upstream and is never
duplicated here.

## Layout

| Path | What | Source |
|------|------|--------|
| `gsd-core/` | GSD core (commands, skills, runner) | git submodule, branch `next` |
| `plugins/` | Plugin collection (incl. `pstack`) | git submodule, branch `main` |
| `omp-plugin/` | Thin OMP adapter (no forked core logic) | tracked directly in this repo |
| `.planning/` | Milestone roadmap + state (`ROADMAP.md`, `STATE.md`) | tracked directly |
| `.github/workflows/` | `ci.yml`, `submodule-bump.yml` | tracked directly |
| `install.sh` | Fresh-clone installer entry point | tracked directly |

### Submodules (exact)

| Path | Remote | Tracked branch | Pinned HEAD (Phase 1 baseline) |
|------|--------|----------------|-------------------------------|
| `gsd-core` | `https://github.com/open-gsd/gsd-core.git` | `next` | `bc63f5476676e6dcc47cb258aa0ed448715badcc` |
| `plugins` | `https://github.com/cursor/plugins.git` | `main` | `86f7cdeff476dad1196e2edc7137488e68b97788` |

Fresh clone:

```sh
git clone --recurse-submodules <this-repo-url>
# or, if already cloned without submodules:
git submodule update --init --recursive
```

## `/gsd-poteto` — install + usage

`/gsd-poteto` is the poteto-mode playbook runner for GSD milestones: it picks a
playbook per phase type and dispatches each phase's wave units to background
workers while GSD keeps ownership of state (todos, `.planning/`, verification).

Install (fresh clone resolves both submodules, no manual steps):

```sh
./install.sh
```

Usage:

1. Open a session in this repo with submodules initialized.
2. Invoke `/gsd-poteto` to run the milestone unattended (phase-by-phase:
   discuss → plan → execute → verify per wave unit).
3. Track progress in Linear/Notion; approve HITL checkpoints when prompted.

The poteto command itself lands in Phase 2; until then this repo provides the
stable base it will build on.

## Update policy

- `gsd-core` and `plugins` stay as **git submodules** — never vendored copies.
  (Decision: submodules + bump-bot, recorded in `.planning/STATE.md`.)
- Day-to-day updates flow through the **weekly bump-bot**: every Monday
  `.github/workflows/submodule-bump.yml` runs
  `git submodule update --remote gsd-core plugins` (tracked branches
  `gsd-core/next`, `plugins/main`) and opens a PR with `GITHUB_TOKEN` via
  `gh pr create`. Merge the PR when CI is green.
- To bump on demand: trigger the workflow via `workflow_dispatch`, or run the
  same `git submodule update --remote` locally and open a PR.
- Never commit directly inside `gsd-core/` or `plugins/` from this repo; make
  the change upstream and let the bump-bot carry it in.
- Never edit submodule contents to work around a local issue — fix forward
  upstream or in the `omp-plugin` adapter layer.
- This repo's own files (`omp-plugin/`, installer, docs, workflows) land via
  normal PRs; the initial milestone bootstrap lands with a direct push per the
  recorded decision.
