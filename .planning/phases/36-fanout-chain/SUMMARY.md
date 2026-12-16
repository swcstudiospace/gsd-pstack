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

- Full suite: **1702 tests OK** (8 skipped, 1 expected failure), pinned
  tornado 6.4.1.
- catalog_lint exit 0 (78 tools, trio 31, TS parity 33).
- fanout_dispatch --self-test exit 0 (27 PASS).
- quality_gate links + secrets OK; run_record scan OK (single writer).
- Canonical positive margin: fanout-dispatch 7 vs quick-fanout 2 (≥ 2).

## Muse review fixes (PR #72, Session Lane — workflow-touching PR)

- **F-1 (major, correctness):** dispatch() recorded earlier units before
  validating later units' explicit tool names → an unknown later tool
  left orphan records + a manifest-less dir. Fixed: pre-validate ALL
  explicit tool names before minting/recording (usage errors atomic).
  Regression: test_unknown_later_tool_is_atomic_usage_error + self-test.
- **F-2 (minor, security):** join accepted a verdict whose only evidence
  was the pre-existing playbook leg (always exists) → self-certified
  completion with zero work product. Fixed: refuse a verdict citing only
  the declared leg(s). Regression: test_command_evidence_accepted.
- **F-3 (major, security, hardening PR #74):** the F-2 fix was
  incomplete — join still trusted self-attested evidence: the assignment
  brief is DISPATCHER-created (not worker work product), and a forged
  `{command, exit_code: 0}` passed without verification. Fixed:
  join RE-EXECUTES command evidence (claimed exit_code never trusted).
- **F-1 (minor, security, orchestrator-predicate PR — owner-directed):**
  the F-3 fix introduced a contradiction — it treated the verdict author
  as untrusted (refusing self-attestation) yet EXECUTED that author's
  command with shell=True in the orchestrator's privileged context,
  converting forgery into arbitrary shell execution; a trivial `exit 0`
  also passed, proving no real predicate ran. Owner chose the
  orchestrator-supplied-predicate model. Fixed: the assignment carries a
  per-unit `verify` predicate (orchestrator-authored, trusted), stored in
  the dispatcher-created manifest; join re-executes THAT predicate to
  exit 0 and NEVER executes the verdict author's command. A unit without
  a predicate, or whose predicate fails, is refused (record untouched);
  the verdict's checks evidence is an attestation, not an execution
  source. Regression: test_no_orchestrator_predicate_refused +
  test_failing_orchestrator_predicate_refused +
  test_verdict_author_command_never_executed + self-test.
- Drill re-run with orchestrator predicates: 5 bound (verify in
  manifest), join 5 done (drill/assignment.json carries the orchestrator
  `verify` predicates; drill/results.json verdicts are attestations).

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
