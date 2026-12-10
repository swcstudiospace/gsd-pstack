# Synthesis (n7): what was built, deviations, residual risk

Graph: ut-bd8cac5914-5f06c31c. All n1–n6 steps closed with evidence.

## Step outcomes

- n7.1 Contract spike gate: PASSED. `docs/spikes/omp-gsd-contract.md`,
  `poteto-swarm-contract.md`, `pin-audit.md` record every manifest field,
  entrypoint, catalog path, pin, and CI check with file:line evidence.
- n7.2 Pins + startup validation: DONE. `.gitmodules` (gsd-core→next@bc63f54,
  plugins→main@86f7cde) + `omp-plugin/required-plugins.txt` +
  `omp-plugin/scripts/validate-plugins.sh` (11 PASS live, exit 1 fail-closed
  on empty dir) wired into `ci.yml`.
- n7.3 Invoke wrapper + verdict schema: DONE as skill-native contract.
  `docs/subtask-verdict-schemas.md` (subtask record, strict verdict object,
  correlation ids, aggregation, isolation) + SKILL.md kickoff line-1 rule.
- n7.4 Bounded workpool: DONE as documented default. Native `workpool()` is
  the engine; `subtask-verdict-schemas.md` §1/§5 set caps, timeouts,
  branch-per-subagent isolation, single-writer aggregation. No custom
  scheduler built (out of scope per spec).
- n7.5 Tracking + HITL: DONE live. Linear P-SPE-17 + graph rows SPE-46719..25
  updated in place by stable key (zero duplicates created this run);
  Notion milestone/task/step rows mirror status. HITL only for blockers
  (this run: 1 pre-graph decision gate + q1/q2 kickoff gate).
- n7.6 Thin state machine: DONE. `SKILL.md` Poteto-inner delegates discovery
  and discuss-plan-execute-audit-cleanup to GSD-Core; glue owns only fan-out,
  verdict aggregation, and waits. q1 retry-then-decide encoded.
- n7.7 Drills + gate: validator fail-closed drill, yaml/bash-n/link drills
  all green (evidence in pin-audit.md). Merge gate for this branch: PR +
  Muse 5/5 + green CI, never overridable (q4).

## Planned-vs-actual deviations (repo evidence over plan)

| Planned file | Actual | Rationale |
|---|---|---|
| `plugins/gsd-poteto/*.ts` (adapter, verdict-schema, workpool, tracking-outbox, hitl, command, aggregator) | `omp-plugin/skills/gsd-poteto/*` + `omp-plugin/docs/*` (markdown) + `scripts/*.sh` (bash) | gsd-pstack has no `package.json`, no TS toolchain, no test runner; Omp skills are markdown + scripts. Inventing a TS package would add an unmaintained toolchain for zero runtime benefit. |
| `scripts/check-upstream-updates.sh` updater | `.github/workflows/submodule-bump.yml` (gh-native) | Same effect (weekly + dispatch bump PR, atomic SHAs, revert = revert commit) with no new code to maintain. |
| Local-only tracking outbox | Live Linear/Notion writes | Trackers were configured and working; local-only would have manufactured sync debt. Rerun idempotency holds via stable keys. |

## Residual risks

1. poteto-mode never executed end-to-end (no live run yet) — integration is
   fail-closed; first real `/gsd-poteto` run is the proving drill.
2. 30-way concurrency unproven — default stays well below 30 with
   branch-per-subagent isolation.
3. Muse Code Review scoring is external (org reviewer `swcstudiospace/ultrathink`
`src/ship/muse-ci.ts` via `.github/workflows/muse-review.yml`) — gate is
hard-block; findings route to fix work + re-review.

