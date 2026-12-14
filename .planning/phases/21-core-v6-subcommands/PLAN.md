# Phase 21: Milestone v6 "Subcommands" — PLAN

Goal (`CONTEXT.md`, same directory): commission milestone v6 on
`main` @ `d1af2b5` (v1–v5 COMPLETE, phases 1–20 — not re-executed)
under the locked HITL decisions: `depth=all_code` (every new tool
= executable Python script + unittests), `selection=evidence_audit`
(the frozen twenty, §contract table in `REQUIREMENTS.md`),
`livelegs=allow_host` (honest simulated/unavailable, never a faked
pass), `landing=per_phase_prs` (21 spec → 22 wave-1 → 23 wave-2 →
24 closeout, each PR at Muse 5/5 + green `foundation`).
`gsd-core/` and `plugins/` are read-only; Python stdlib-only,
sorted deterministic JSON, exit `0` clean / `1` findings / `2`
usage-malformed, `--self-test` tempfile fixtures (pattern:
`omp-plugin/scripts/cli_agent_lint.py`, `cursor_sdk_scan.py`,
`roadmap_crud.py`, `planning_health.py`).

## Phased DAG

```
21 spec (this phase) ──► 22 wave-1: GSD-derived 10 ──► 23 wave-2: plugin-derived 10 ──► 24 closeout/audit
    REQUIREMENTS+PLAN        registry 42→52                registry 52→62                 AC mapping audit
```

Every edge is strictly B-after-A: a phase starts only when its
predecessor phase's PR has merged to `main` at Muse 5/5 + green
`foundation` (`REQUIREMENTS.md` AC-GATE-3). Within a wave, lanes
run in parallel only where their file scopes below are disjoint;
the registry is single-writer (see Lanes).

## Phase 21 — Spec (this phase)

- Owner: A02 (requirements; `CONTEXT.md`/`AUDIT-EVIDENCE.md`) +
  A03 (architecture; this `REQUIREMENTS.md`/`PLAN.md`).
- Scope (write): `.planning/phases/21-core-v6-subcommands/CONTEXT.md`,
  `AUDIT-EVIDENCE.md`, `REQUIREMENTS.md`, `PLAN.md` only.
- Exit: all four artifacts exist; the frozen twenty, the exit
  canon, the registry landing contract, and the 42→52→62 pin
  sites are written as machine-checkable criteria; no gate/live
  pass claimed.

## Phase 22 — Wave 1: GSD-derived ten (registry 42 → 52)

Tools (rows 1–10 of the contract table): `planning-stats`,
`progress-report`, `nyquist-gap-audit`, `workflow-forensics`,
`thread-store`, `handoff-packet`, `plan-import-check`,
`docs-ingest-inventory`, `codebase-inventory`,
`milestone-close-check`.

| Lane | Owner | Disjoint file scope (write) |
|---|---|---|
| 22-S1..S10 (one per tool) | A05 ×10 workers, parallel | `omp-plugin/scripts/<underscores>.py` for its one tool only |
| 22-T1..T10 (one per tool) | A08 ×10 workers (or A05 test lane), parallel with the matching S lane | `tests/test_<underscores>.py` for its one tool only |
| 22-REG | A15 (docs/registry single owner), serial after S/T lanes | `omp-plugin/registry/tools.json` (10 new records); the 5 pin sites (`tests/test_tool_registry.py:68,73`, `tests/test_catalogue_conformance.py:98,105`, `tests/test_ralph_milestone_tool.py:500` → 52); `omp-plugin/docs/command-suite.md` `## Core tools` rows (10); `omp-plugin/skills/gsd-poteto/SKILL.md:120` count prose (52) |
| 22-GATE | A08/A09/A10 | read-only review of the wave diff; no product writes |

Entry: phase 21 merged. Exit: AC-CODE-1/2, AC-TEST-1, AC-REG-1/2
(52), AC-DOC-1/2 (52), AC-ROUTE-1 proven for rows 1–10; wave PR
lands at Muse 5/5 + green `foundation` (AC-GATE-1/2/3).

## Phase 23 — Wave 2: plugin-derived ten (registry 52 → 62)

Tools (rows 11–20): `pstack-docs-check`, `new-plugin-pr-check`,
`marketplace-inventory`, `orchestrate-plan-check`,
`merge-conflict-scan`, `pr-tidy-check`, `bench-claim-check`,
`verification-map-check`, `work-digest`, `blast-radius-scan`.

Same lane shape as phase 22 (23-S1..S10 A05 scripts, 23-T1..T10
tests, 23-REG A15 registry/docs/pins serial-last), scoped to rows
11–20. Pin sites move 52 → 62 in this PR; `## Core tools` gains
the second 10 rows; SKILL.md prose reads 62.

Entry: phase 22 merged (registry at 52). Exit: AC-* proven for
rows 11–20; registry exactly 62 (AC-SELECT-1/AC-REG-2); wave PR
at Muse 5/5 + green `foundation` (AC-GATE-1/2/3).

CI ownership: A11 owns `.github/workflows/**` and is **not**
assigned any v6 lane — CI is untouched by both waves (no new
workflow steps, no browser/network installs; the existing
`foundation` suite discovers the new tests and `--self-test`s via
`unittest` as for the current estate-code cohort). Any future CI
change is proposed to A11, never landed inside a wave PR.

## Phase 24 — Closeout / audit

- Owner: A02/A15 (audit record), A08/A09/A10 gates read-only.
- Scope (write): `.planning/phases/21-core-v6-subcommands/` audit
  mapping + `STATE.md`/`ROADMAP.md` v6-complete lines only.
- Exit: AC-GATE-5 (every AC-* and every one of the twenty mapped
  to observed evidence or an honest simulated/unavailable record,
  zero unmapped), AC-GATE-4 (submodule pins byte-identical to
  `d1af2b5`) proven; Muse 5/5 + green `foundation` on the
  closeout PR.

## Parallelization & dependency notes

- **Script + test per tool run in parallel.** The contract table
  fixes each tool's INPUT → OUTPUT → EXIT shape, fixture modes,
  and registry `done_check` text up front, so the A08 test lane
  for a tool codes against the table (exit 0 clean fixture, exit
  1 seeded findings, exit 2 malformed, `--help` + `--self-test`
  exits 0) without waiting for the A05 script lane. No tool
  depends on another tool's script: all twenty are independent
  read-mostly checkers over disjoint input shapes, so all 10
  S-lanes + 10 T-lanes of a wave are file-disjoint and parallel.
- **Registry is single-owner and serial.** `tools.json` (plus its
  5 pin sites, the `## Core tools` rows, and the SKILL.md count)
  is one-writer (A15) and lands only after that wave's scripts +
  tests exist, because records must resolve to real
  `entry_point.ref` files and `verification.artefacts` (AC-REG-1)
  and `catalog_lint` couples registry ↔ docs ↔ router at join.
  Cues (if any) are frozen-corpus-safe by construction: added
  records default to `cues: []` unless a phrase demonstrably
  cannot flip AC-ROUTE-1.
- **Docs rows** are written by the same 22-REG/23-REG owner in the
  same commit series as the records, so registry/docs counts can
  never drift apart between PRs (AC-DOC-1/2).
- **Host legs stay behind fixture modes.** `merge-conflict-scan`
  proves its leg via `--porcelain-file` fixtures (live
  `git status --porcelain` is the same shape, host-side);
  `work-digest` proves via `--events-file` fixtures (live
  `git log` emits the same shape). CI never depends on host git
  history shape beyond the fixture; absent host legs record
  `unavailable`, never pass (AC-CODE-2, honesty rules).
- **Rework cap:** a lane that fails its own `--self-test`/tests
  reworks inside its file scope; a table-shape defect found at
  join is amended in `REQUIREMENTS.md` under the same AC/tool ID
  with a `CONTEXT.md` note (IDs/names never renumbered), then the
  lane re-runs — no silent scope change.
