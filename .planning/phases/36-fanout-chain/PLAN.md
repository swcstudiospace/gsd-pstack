# Phase 36 — Fan-out dispatch chain — PLAN

One wave; implementation prepared and verified in scratch before the
branch (the tool depends only on main's runner, not phase 35's
registry). Verify at join: full suite + catalog_lint + self-test +
real-artifact drill.

## U1 — fanout_dispatch.py (stdlib, swarm-kind)

`plan` (pure), `dispatch` (real / --dry-run), `join`, `--self-test`.
Composes runner.select_tool / dispatch / validate_verdict / transition.
Binding rules: explicit-or-autonomous selection; ONE playbook leg under
playbooks/; ambiguity / fallback / no-leg / same-tool park (no record).
Kickoff line-1 exact; assignment brief carries verbatim playbook steps
+ source attribution. Join validates before transitioning. Dry-run
zero-mutation, byte-identical.

## U2 — tests/test_fanout_dispatch.py

21 tests: plan binding/refusals, real dispatch records + briefs, dry-run
zero-write + byte-identical, join pass/refused/no-result/wrong-leg,
validation, self-test.

## U3 — registry + corpus

fanout-dispatch entry (kind swarm, suite_entry null, cues, code entry
point, artefact legs). Registry 77 → 78. Corpus positive
"fanout dispatch the wave to bound workers" (margin 5 vs quick-fanout
2); P36 coverage + margin tests; count pins 77 → 78 in four suites.

## U4 — wiring

CI Core tools guard (compile + self-test); command-suite.md Core tools
row; SKILL.md "Swarm workpool fan-out" binding paragraph;
workbook-routing.md "Fan-out binding (v8)" section.

## U5 — real-artifact drill (AC-FANOUT-6)

5-unit assignment on the LIVE registry + playbook tree: ralph-exec,
ci-ship, watch-pr, investigate, refactor → autonomous-run, shipping,
babysit, investigation, refactoring. Real dispatch (5 run records) +
join (5 done). Evidence filed under drill/.

## U6 — planning records

CONTEXT/PLAN/SUMMARY; STATE + ROADMAP updates.

## Join verification

1. Full suite green (1699 tests).
2. catalog_lint exit 0 (78 tools).
3. fanout_dispatch --self-test exit 0 (23 PASS).
4. Drill: 5 bound / 0 parked, 5 distinct workbooks, join 5 done.
5. quality_gate links + secrets OK; run_record scan OK.
