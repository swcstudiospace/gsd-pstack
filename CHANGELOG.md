# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Wave 1 — 10 GSD-derived subcommands (PR #57): planning-stats,
  progress-report, nyquist-gap-audit, workflow-forensics,
  thread-store, handoff-packet, plan-import-check,
  docs-ingest-inventory, codebase-inventory, milestone-close-check.
- Wave 2 — 10 plugin-derived subcommands (PR #58): pstack-docs-check,
  new-plugin-pr-check, marketplace-inventory,
  orchestrate-plan-check, merge-conflict-scan, pr-tidy-check,
  bench-claim-check, verification-map-check, work-digest,
  blast-radius-scan.
- Tool registry grows from 42 tools to 52 after wave 1 and 62 after
  wave 2 (phase 21 spec PR #56; wave 1 PR #57; wave 2 PR #58).
- Live-leg honesty: the live git legs in merge-conflict-scan and
  work-digest are host-side honest-unavailable when absent; their
  fixture legs are proven, and no live claim is made beyond that.
- Autonomous routing solidification (v7, PRs #64-#67 + this
  closeout): every `/gsd-poteto` call now autonomously selects its
  subcommand — first-token explicit parsing, single-+5 name
  scoring, cue rebalance (all 71 tools reachable by natural
  phrasing), canonical selection log, `dispatch --dry-run`;
  pstack workbook wiring (22 playbooks: sole-leg routing incl.
  new `watch-pr` babysit split and 8 new entries; registry
  42 -> 63 -> 71 tools); full selection corpus (positives for
  every tool, negatives, parked ties; programme-brief case stays
  xfail); `roadmap_crud` write guardrail (refuses when Progress
  phases exceed its heading model); pure SHA-bound merge-gate
  evaluator + HITL record validation (`integration_gate.py`);
  live tracker sync stays projection-mode until a parent
  live-read record exists (no live claim).
- Muse provider (in progress): phase-25 spec + protocol ledger
  (PR #60) and a pre-freeze Omp extension skeleton at
  `omp-plugin/providers/muse-app/` (PR #61) registering one
  `Muse Wonder Full` model whose stream reports honest
  unavailable. Live Muse app chat does not work yet: the
  phase-26 logged-in protocol capture is blocked (no browser
  relay / HAR / X session on the build host); no endpoint is
  guessed and no live claim is made.

## [5.0.0] - 2026-12-14

### Added

- Checkpointing: PR creation captures a snapshot of all projects registered
  in the checkpoint config under one global checkpoint, with per-project
  manifests; rollback is all-or-none (phase 19, PR #53).
- Substrate adapters for the Solana devnet, Databend/BendSQL, TimescaleDB,
  GreptimeDB, DragonflyDB, Hindsight, LightRAG, and Anda/KIP legs — real
  interfaces with local/simulated legs now, and live legs only when the
  environment credentials are present (never a fake pass) (phase 19,
  PR #53). No live leg is claimed: no such credentials existed on the
  dev host or CI, so every leg is simulated/unavailable as designed.
- Pinned Tornado app (Tornado is a pinned dependency via `pyproject.toml`
  and `requirements.txt`; CI installs it).
- Core Tornado app, fully configured (phase 18, PR #52): health/version
  endpoints, config, and graceful shutdown, hosting Core subcommand
  dispatch.
- Checkpoint hardening landed with phase 19 (PR #53): 401
  unauthenticated capture/rollback rejection, roots confinement,
  project existence/overlap validation, and symlink/mode/empty-dir
  snapshot fidelity.

### Changed

- Display name rebranded to "Core" (user-facing only; repository paths, the
  `/gsd-poteto` command, and `omp-plugin` paths are unchanged) (phase 17,
  PR #51).
- License clarified as AGPL-3.0-only; copyright holder is Spectrum Web Co
  (@swcstudiospace) (phase 17, PR #51).
- Installer now also installs the pinned Python dependencies
  (`pyproject.toml` / `requirements.txt`), including Tornado (phase 17,
  PR #51).

## [1.0.0] - 2026-12-10

### Added

- Initial submodule wiring (`7a9ddc0`): `gsd-core` and `plugins`
  submodules plus the `/gsd-poteto` Omp plugin.
- Poteto waves 2-4 glue, SKILL instructions, omp adapter, validator,
  schemas, and robustness docs (`ccdb9a1`, PR #1), reviewed via Muse.
