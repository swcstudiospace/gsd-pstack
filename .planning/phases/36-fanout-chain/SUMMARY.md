# Phase 36 — Fan-out dispatch chain — SUMMARY

## What landed

`fanout-dispatch` (kind swarm) — the mechanical execution chain v7 left
prose-only. Registry 77 → 78. An N-unit assignment dispatches as N
recorded subcommand runs, each worker brief carries exactly ONE
workbook's steps, and join gates completion on per-unit evidenced
verdicts. Five spawned subagents use five different subcommands, each
bound to its own workbook.

## Changes

- `omp-plugin/scripts/fanout_dispatch.py` (NEW): plan / dispatch
  (--dry-run) / join / --self-test; composes runner.select_tool,
  dispatch, validate_verdict, transition. Stdlib only.
- `tests/test_fanout_dispatch.py` (NEW, 21 tests).
- `omp-plugin/registry/tools.json`: fanout-dispatch entry (78 tools).
- `tests/test_selection_corpus.py`: positive (margin 5), P36 coverage +
  margin tests, count pins 77 → 78; negatives regenerated.
- `tests/test_tool_registry.py`, `tests/test_catalogue_conformance.py`,
  `tests/test_ralph_milestone_tool.py`: count pins 77 → 78.
- `.github/workflows/ci.yml`: Core tools guard compile + self-test.
- `omp-plugin/docs/command-suite.md`: Core tools row.
- `omp-plugin/skills/gsd-poteto/SKILL.md`: "Swarm workpool fan-out"
  binding paragraph.
- `omp-plugin/docs/workbook-routing.md`: "Fan-out binding (v8)" section.

## Real-artifact drill (AC-FANOUT-6, evidence in drill/)

5-unit assignment on the LIVE registry (78 tools) + playbook tree:

| Unit | Subcommand | Workbook | Run record |
|---|---|---|---|
| u1 | ralph-exec | autonomous-run.md | run-…-a8ef9bd3 |
| u2 | ci-ship | shipping.md | run-…-259c3e31 |
| u3 | watch-pr | babysit.md | run-…-ccff04d0 |
| u4 | investigate | investigation.md | run-…-39656af4 |
| u5 | refactor | refactoring.md | run-…-d7e567e2 |

- dispatch: 5 bound, 0 parked, 5 distinct subcommands → 5 distinct
  workbooks, 5 run records (record-before-work).
- kickoff line 1 exact (`drill/unit-u1.kickoff.txt`); assignment carries
  verbatim playbook steps + source attribution
  (`drill/unit-u1.assignment.md`).
- join: 5 done, 0 refused, 0 no_result (`drill/join.json`).
- fanout_id `fanout-20261215T221252Z-d217b592`; manifest in
  `drill/manifest.json`.

## Verification (join)

- Full suite: **1699 tests OK** (8 skipped, 1 expected failure), pinned
  tornado 6.4.1.
- catalog_lint exit 0 (78 tools, trio 31, TS parity 33).
- fanout_dispatch --self-test exit 0 (23 PASS).
- quality_gate links + secrets OK; run_record scan OK (single writer).
- Canonical positive margin: fanout-dispatch 7 vs quick-fanout 2 (≥ 2).

## AC mapping

- AC-FANOUT-1 ✓ (tool + suite land, stdlib, deterministic, dry-run).
- AC-FANOUT-2 ✓ (N runs, exact line-1, ONE workbook verbatim per brief).
- AC-FANOUT-3 ✓ (ambiguity/fallback/no-leg/same-tool park; join refuses
  unevidenced completion, record untouched).
- AC-FANOUT-4 ✓ (join verdict gate).
- AC-FANOUT-5 ✓ (dry-run zero-mutation, byte-identical).
- AC-FANOUT-6 ✓ (5-worker drill on live registry, evidence filed; 78).
- AC-FANOUT-7 ✓ (SKILL.md + workbook-routing.md + Core tools row + CI).

## Deviations

None. The drill ran in a temp dir against the live registry + playbook
tree (no repo pollution); evidence copied into drill/.
