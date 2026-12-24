# Core (gsd-pstack)

![gsd-pstack banner](docs/assets/banner.svg)

[![CI](https://github.com/swcstudiospace/gsd-pstack/actions/workflows/ci.yml/badge.svg)](https://github.com/swcstudiospace/gsd-pstack/actions/workflows/ci.yml)
[![Muse Code Review](https://github.com/swcstudiospace/gsd-pstack/actions/workflows/muse-review.yml/badge.svg)](https://github.com/swcstudiospace/gsd-pstack/actions/workflows/muse-review.yml)
[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)

**Core** is the user-facing display name for this project (the `gsd-pstack` repository; paths and commands are unchanged). It is a USSR Toolkit component by Spectrum Web Co (@swcstudiospace), licensed under the GNU AGPL-3.0-only license — see [LICENSE](LICENSE). Copyright (C) 2026 Spectrum Web Co (@swcstudiospace).

**What this repo is:** a thin superproject that composes `gsd-core` and the `plugins` collection into one working tree for the **gsd-poteto** milestone, plus the `omp-plugin` adapter that lets the poteto runner execute in an OMP session — this repo owns the skeleton (submodule layout, installer entry points, repo-level CI, bump automation) while core install and runtime logic lives upstream and is never duplicated here.

**Why it exists:** autonomous milestone runs need one stable, reproducible checkout where the outer loop (discuss → plan → execute → verify per phase, with Linear/Notion tracking and HITL checkpoints) meets agentic verification inside — pinned submodules give every run the same baseline, the weekly bump-bot carries upstream fixes in as atomic PRs, and the thin adapter keeps OMP-specific glue out of the upstream codebases so neither core nor plugins are ever forked.

## Layout

| Path | Remote | Tracked branch | Pin |
|------|--------|----------------|-----|
| `gsd-core` | https://github.com/open-gsd/gsd-core.git | `next` | `bc63f54` |
| `plugins` | https://github.com/cursor/plugins.git | `main` | `86f7cde` |

The pins above are the Phase 1 baseline (`gsd-core` `bc63f5476676e6dcc47cb258aa0ed448715badcc`, `plugins` `86f7cdeff476dad1196e2edc7137488e68b97788`). `omp-plugin/`, `.planning/`, `.github/workflows/`, and docs are tracked directly in this repo; submodule contents are never edited here.

## Fresh-clone install

```sh
git clone --recurse-submodules https://github.com/swcstudiospace/gsd-pstack.git
cd gsd-pstack
# or, if already cloned without submodules:
git submodule update --init --recursive
./omp-plugin/scripts/install.sh
```

The installer also installs the pinned Python dependencies declared in `pyproject.toml` / `requirements.txt`, including Tornado (CI installs the same pinned set).

`/gsd-poteto` usage:

1. Open a session in this repo with submodules initialized.
2. Invoke `/gsd-poteto` to run the milestone unattended (phase-by-phase: discuss → plan → execute → verify per wave unit).
3. Track progress in Linear/Notion; approve HITL checkpoints when prompted.

## Checkpointing

PR creation captures a snapshot of all projects registered in the checkpoint config under one global checkpoint, with a per-project manifest for each project (path, HEAD, dirty state, session ids); rollback is all-or-none across the registered projects. Before it changes anything, a rollback saves the current state as a backup checkpoint and records its progress under `<store>/rollbacks/`; if it fails or is interrupted the record stays `held`, and rolling back to its `backup_checkpoint_id` recovers that state. Rollback puts the captured branch back at the captured commit (earlier tips stay under `refs/core-rollback/`). Substrate legs (Solana devnet, Databend/BendSQL, TimescaleDB, GreptimeDB, DragonflyDB, Hindsight, LightRAG, Anda/KIP) use real interfaces with local/simulated legs now, and go live only when the environment credentials for a leg are present — each leg is honestly reported as live, simulated, or unavailable, never as a fake pass.

## Update policy

- `gsd-core` and `plugins` stay as **git submodules** — never vendored copies.
- Day-to-day updates flow through the **weekly bump-bot**: every Monday `.github/workflows/submodule-bump.yml` runs `git submodule update --remote` on the tracked branches and opens a PR; merge the PR when CI is green.
- To bump on demand: trigger the workflow via `workflow_dispatch`, or run the same `git submodule update --remote` locally and open a PR.
- Never commit directly inside `gsd-core/` or `plugins/` from this repo; make the change upstream and let the bump-bot carry it in.
- Never edit submodule contents to work around a local issue — fix forward upstream or in the `omp-plugin` adapter layer.
- This repo's own files land via normal PRs (CI + Muse Code Review must be green); rollback of a bump is reverting the bump commit, since pins are SHAs.

## Recognition

This project stands on the work of its upstreams — see [ATTRIBUTION.md](ATTRIBUTION.md) for full credit, and the source projects at https://github.com/open-gsd/gsd-core and https://github.com/cursor/plugins.

## Core tools

- [`omp-plugin/scripts/suite_route.py`](omp-plugin/scripts/suite_route.py) — deterministic autonomous suite selection for the gsd-poteto runner
- [`omp-plugin/scripts/memory_bridge.py`](omp-plugin/scripts/memory_bridge.py) — memory merge: recall/reflect + MemPalace + planning state into one deterministic brief
- [`omp-plugin/scripts/ralph_milestone.py`](omp-plugin/scripts/ralph_milestone.py) — bounded milestone-goal loop for Omp workers
- [`omp-plugin/scripts/workflow_stack.py`](omp-plugin/scripts/workflow_stack.py) — workflow stack resources: validate, list and plan cross GSD-Core/Cursor workflow stacks ([docs](docs/core/WORKFLOW-STACKS.md))
- [`omp-plugin/scripts/workpool_plan.py`](omp-plugin/scripts/workpool_plan.py) — autonomous pool planner: up to 32 subagents, one subcommand and workbook each, waves, worker affinity, Swarm roster hints ([docs](docs/core/WORKPOOL.md))
- [`omp-plugin/scripts/memory_fabric.py`](omp-plugin/scripts/memory_fabric.py) — scoped, concurrency-safe memory fabric with ranked briefs, memory_bridge capsule export and a Substrate outbox ([docs](docs/core/WORKPOOL.md))
- [`omp-plugin/scripts/skill_chains.py`](omp-plugin/scripts/skill_chains.py) — declarative skill cross-reference chains: subcommand → Superpowers / Cursor-plugin skills → pstack workbook, validated (`skill-chains.json`) and runnable with structured output and per-class exit codes ([docs](docs/core/SKILL-CHAINS.md))
- [`omp-plugin/scripts/core_contract.py`](omp-plugin/scripts/core_contract.py) — shared Core contract spine: frozen exit-code table, outcome/failure-class routing, structured result envelope and secret-scan harness ([docs](docs/core/CORE-CONTRACT.md))
- [`omp-plugin/scripts/phase_loop.py`](omp-plugin/scripts/phase_loop.py) — phase-loop attachment dispatch at the four invocation points and bounded worker-failure routing ([docs](docs/core/PHASE-LOOP.md))
- [`omp-plugin/scripts/poteto_flow.py`](omp-plugin/scripts/poteto_flow.py) — `/gsd-poteto` single-entrypoint phase flow: preflight, attachments, worker, verification gate, sync, PR/merge, resumable state ([docs](docs/core/POTETO-FLOW.md))
- [`omp-plugin/scripts/superpowers_overlay.py`](omp-plugin/scripts/superpowers_overlay.py) — layers the pinned `superpowers` skill pack over every subcommand brief (iron laws, directives, orchestrator step flow) with a single off switch and drift check ([docs](docs/core/SUPERPOWERS.md))
- [`omp-plugin/scripts/session_steer.py`](omp-plugin/scripts/session_steer.py) — explainable session steering: accept/retry/escalate/hold decisions, pool and stack breakers, human overrides ([docs](docs/core/WORKPOOL.md))
- [`omp-plugin/registry/tools.json`](omp-plugin/registry/tools.json) — the machine-readable registry of the 28 named `/gsd-poteto` subcommand tools (one contract record per tool), validated by [`tool_registry.py`](omp-plugin/scripts/tool_registry.py) and guarded against drift from the suite docs by [`catalog_lint.py`](omp-plugin/scripts/catalog_lint.py)
- [`omp-plugin/scripts/runner.py`](omp-plugin/scripts/runner.py) — subcommand dispatch + enforcement core: explicit-name or autonomous selection with recorded rationale (material ambiguity parks for HITL), run records written before work under `.gsd/<tool>/runs/`, and verdict-gated completion

`/gsd-poteto <SUBCOMMAND> <PROMPT>` dispatches a registered tool by name (e.g. `ralph-milestone`, `ci-ship`, `verify-uat`); with no subcommand, the milestone run proceeds with flags and agent-autonomous selection as before.

See [docs/core/ARCHITECTURE.md](docs/core/ARCHITECTURE.md) for how the core pieces fit together.

## More docs

- [CHANGELOG.md](CHANGELOG.md) — release history
- [docs/core/WORKFLOW-STACKS.md](docs/core/WORKFLOW-STACKS.md) — workflow stacks
- [docs/core/CORE-CONTRACT.md](docs/core/CORE-CONTRACT.md) — shared Core contract spine
- [docs/core/PHASE-LOOP.md](docs/core/PHASE-LOOP.md) — phase-loop attachments and failure routing
- [docs/core/POTETO-FLOW.md](docs/core/POTETO-FLOW.md) — single-entrypoint /gsd-poteto phase flow
- [CONTRIBUTING.md](CONTRIBUTING.md) — how to contribute
- [SECURITY.md](SECURITY.md) — how to report vulnerabilities
- [LICENSE](LICENSE) — AGPL-3.0-only license text
