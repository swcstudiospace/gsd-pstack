# Phase 16: Milestone v5 "Core" — CONTEXT (commissioning record)

Milestone: v5 "Core" (phases 16–20). This file is the commissioning
record for phase 16: the locked HITL decisions, the ground truth it
starts from, the hard constraints, and the simulated-vs-live policy.
It commissions new work; it does not re-execute any completed phase.

## Ground truth at commissioning

- Repository: `gsd-pstack`; branch `main` @ `ad143d7`.
- Milestones v1–v4 are COMPLETE (phases 1–15, PRs #1–#50) and are
  not re-executed:
  - v1 `gsd-poteto` (phases 1–5): repo foundation, poteto command,
    omp adaptation, Linear + Notion + HITL trackers, gates + landing.
  - v2 Core Quality (phases 6–9): planning truth + tracking,
    enterprise CI gates vs BAR, core-tool tests + thin TS twin,
    cross-project wiring + audit.
  - v3 Core upgrade closeout (phases 10–11): workbook coverage
    completion, restored-tools verification.
  - v4 GSD-Core/Cursor crossover expansion (phases 12–15): v4
    commissioning, GSD-Core crossovers, plugin crossovers,
    live-leg closure + quality hardening.
- Existing stack, unchanged by v5 except where a HITL decision below
  says otherwise: Python stdlib-only canonical tools;
  tests via `python3 -m unittest discover -s tests`; 42-tool registry
  at `omp-plugin/registry/tools.json`.
- There is no outstanding v1–v4 phase to resume: v5 is commissioned
  new on top of the completed `main` @ `ad143d7`.

## HITL decisions (locked; do not relitigate)

Recorded verbatim-ish from the commissioning contract. Every
deliverable in phases 17–20 traces to one or more of these decisions;
`REQUIREMENTS.md` turns each into machine-checkable criteria.

1. License: license = AGPL-3.0-only, copyright Spectrum Web Co
   (@swcstudiospace). The holder line is
   `Copyright (C) 2026 Spectrum Web Co (@swcstudiospace)` wherever a
   copyright holder line is shown.
2. Tornado: Tornado = pinned dependency via `pyproject.toml` +
   `requirements.txt`, CI installs it. `pyproject.toml` is canonical
   (`tornado>=6.4.1,<6.6` at commissioning) and `requirements.txt`
   carries the exact pin (`tornado==6.4.1` at commissioning); the
   two must stay in sync, and CI installs the pinned set.
3. Substrate legs: substrate legs (Solana devnet, Databend/BendSQL,
   TimescaleDB, GreptimeDB, DragonflyDB, Hindsight, LightRAG,
   Anda/KIP) = real interfaces + local/simulated legs now, live only
   when env credentials present, NEVER fake a pass. A leg whose
   credentials are absent reports `simulated` or `unavailable`
   honestly; it never reports `live` and never records an
   unrun leg as passed.
4. Checkpoint scope: checkpoint scope = all projects registered in
   checkpoint config, per-project manifests under ONE global
   checkpoint, rollback all-or-none. Trigger: PR creation captures
   snapshot of all registered projects' sessions/files.
5. Rebrand: display name "Core" user-facing only (README/icon/banner/
   installer/CHANGELOG/docs), repo paths, `/gsd-poteto` command,
   omp-plugin paths and registry IDs UNCHANGED.

## Checkpoint data shape (name first)

The checkpoint manifest is specified before any implementation. Field
names here are the contract; `REQUIREMENTS.md` restates them as
acceptance criteria and phase 19 implements against them:

```
CheckpointManifest{
  checkpoint_id,
  created_at,
  trigger_pr{repo, number, sha, url},
  projects[{name, path, head_sha, dirty, session_ids[], manifest_digest}],
  anchors{solana{network: devnet, signature, slot, status: live|simulated}},
  substrate{resource->{digest, status: live|simulated|unavailable}}
}
```

Reading of the shape:

- `checkpoint_id` and `created_at` identify the one global checkpoint.
- `trigger_pr{repo, number, sha, url}` identifies the PR whose
  creation triggered capture. All four fields are required; the
  trigger is recorded, never inferred after the fact.
- `projects[]` has exactly one entry per project registered in the
  checkpoint config — no more, no fewer. Each entry carries `name`
  (the project's registered name, listed first because every other
  reference keys off it), `path`, `head_sha`, `dirty`,
  `session_ids[]`, and `manifest_digest`.
- `anchors.solana` anchors the global checkpoint on Solana devnet:
  `network: devnet` is constant, and `signature`, `slot`, and
  `status: live|simulated` record the anchor honestly — `live` only
  when a real devnet transaction was submitted and observed,
  `simulated` otherwise.
- `substrate{resource->{digest, status: live|simulated|unavailable}}`
  records, per substrate resource, the digest of what was captured
  and the leg's honest status. `simulated` means a local/simulated
  leg ran; `unavailable` means no leg could run. Neither is a pass
  for the live leg.

Rollback is all-or-none across the registered projects: a rollback
either restores every project in the manifest to the captured state
or restores none of them; a partial restore is a failure, not a
degraded success.

## Simulated-vs-live policy (binding on every leg)

- Real interfaces first: each substrate leg is a real interface
  (adapter/contract) with a local or simulated implementation that
  runs now, in tests and on this host, without credentials.
- Live only when env credentials present: a leg flips to `live`
  only when the environment credentials for that leg are present
  and the live call is actually made and observed.
- NEVER fake a pass: absent credentials, an unreachable service, or
  an unrun leg produces `simulated`/`unavailable` (or an explicit
  inconclusive/refused result), never `live`, never a recorded
  pass. Credentials are read from the environment at runtime and
  are never committed, logged, or written into a manifest.

Leg inventory under this policy: Solana devnet (anchor, phase 19),
Databend/BendSQL (adapter + DDL, phase 19), TimescaleDB, GreptimeDB,
DragonflyDB, Hindsight, LightRAG, Anda/KIP (stubs/interfaces with
simulated legs, phase 19).

## Hard constraints (all v5 phases)

- `gsd-core/` and `plugins/` are read-only submodules — never
  edit/copy. No v5 change writes inside either tree, and no v5
  artifact vendors content from them.
- Rebrand surface limit (decision 5): "Core" appears only in
  user-facing surfaces — README, icon, banner, installer,
  CHANGELOG, docs. Repo paths, the `/gsd-poteto` command,
  `omp-plugin` paths, and registry IDs are UNCHANGED.
- Python stdlib-only remains the rule for the existing tool estate;
  the single sanctioned exception is the Tornado application leg
  (decision 2), whose dependency is pinned exactly as above.
- Tests: `python3 -m unittest discover -s tests` is the test
  command; the registry stays at `omp-plugin/registry/tools.json`
  (42 tools at commissioning; any v5 registry change is a phase
  18/19 deliverable with its own criteria).
- Quality gates (phase 20, per-phase PRs): unittest green,
  `foundation` CI green, Muse 5/5 per-phase PRs to `main`.
  No gate is waived by this record, and no score is claimed for a
  review that did not run.

## Deliverables commissioned

1. Core display rebrand + icon/banner (phase 17).
2. AGPL-3.0-only holder line (phase 17).
3. CHANGELOG Unreleased v5 entries (phase 17).
4. Installer installs pinned Tornado deps (phase 17; CI installs
   the same pinned set).
5. Tornado app fully configured — health/version endpoints, config,
   graceful shutdown — hosting Core subcommand dispatch (phase 18).
6. Checkpointing: PR-triggered capture of all registered projects,
   the manifest shape above, all-or-none rollback, Solana devnet
   anchor with honest `live|simulated` status, Databend/BendSQL
   adapter + DDL, and stubs/interfaces for TimescaleDB, GreptimeDB,
   DragonflyDB, Hindsight, LightRAG, Anda/KIP (phase 19).
7. Quality gates: unittest green, `foundation` CI green, Muse 5/5
   per-phase PRs to `main` (phase 20, with per-phase evidence in
   phases 17–19).

## Out of scope

- Re-executing or reopening v1–v4 phases 1–15.
- Renaming the repository, any repo path, the `/gsd-poteto`
  command, any `omp-plugin` path, or any registry ID.
- Editing or copying `gsd-core/` or `plugins/` content.
- Claiming any substrate leg `live`, or any gate passed, without
  the corresponding run observed in that phase's evidence.
