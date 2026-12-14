---
phase: "13"
plan: "01"
status: executed-locally; merge = this phase PR (Refs SPE-47943)
---

# Phase 13: GSD-Core crossovers — SUMMARY

## Landed enhancements (E-G1..E-G7)

- `planning-health` (`planning_health.py`, covered): read-only
  `.planning/` tree vs ROADMAP/STATE invariants; JSON issue codes.
  Real-tree run found 1 genuine dangling STATE reference
  (`.planning/phases/08-tests-ts/SUMMARY.md`) — pre-existing,
  recorded here, not silently fixed in this phase.
- `roadmap-crud` (`roadmap_crud.py`, ww-task): ROADMAP phase
  list/add/insert/remove/rename over a parsed model; dry-run
  default, refusal guards on phases with artifacts.
- `discuss-forge` (ww-task): `suite_route.py` + `suite_route.ts`
  entry at parity, `command-suite.md#discuss-forge` workbook,
  SKILL.md suite-table row; routing tests prove plan-forge/
  spec-sharpen intents are not stolen.
- `uat-test-plan` (`uat_test_plan.py`, ww-task): VERIFICATION/UAT
  criteria → cases/gaps JSON, every criterion line mapped once.
- `ai-spec-check` (`ai_spec_check.py`, covered): AI-SPEC sections
  + claim statuses; evidenced status never without evidence path.
- `capture-queue` (`capture_queue.py`, covered): append-only
  JSONL seeds at `.gsd/capture-queue/seeds.jsonl` (state_dir
  boundary), append-new-version status flips; inbox triage doc
  leg under ci-ship (no gh wrapper).
- `graphify-lite` (`graphify_lite.py`, covered): stdlib-ast import
  graph JSON (imports edges only in v4), external marking,
  build/query/diff; state_dir `.gsd/graphify-lite`, build output
  default `.planning/graphs/graph.json` (ww_note recorded).

## Integration (serialized lane + corrective lane)

Registry 28 → 35 tools (7 rows, artefact paths resolve,
done_checks name `--self-test` legs); CI py_compile + self-test
entries for the 6 scripts; count pins updated 28 → 35 in
conformance/registry/ralph tests; boundary-map `state_dir`
corrections applied to capture-queue and graphify-lite.

## Verification (local, pre-PR)

- `python3 -m unittest discover -s tests` — 449 tests OK.
- `catalog_lint.py` — exit 0 (trio 22 synced; TS parity 24;
  registry 35 tools, 24 suite-linked).
- `--self-test` green: all 6 new scripts + suite_route.py/.ts.
- `gsd-core/` untouched.

## Confidence / rollback

Rubric scored in the PR body from CI + Muse evidence; no 5/5
claimed locally. Rollback: revert the phase PR; registry returns
to 28 tools, new scripts/tests removed with it.
