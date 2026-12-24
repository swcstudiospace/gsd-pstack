# Phase 70 - v16 closeout audit

Scope: Superpowers layer (phases 68-69, PR #107 `ca21c76`). Planner graph
`ut-1068380c28-e48641bf` (Linear SPE-51723..51730 with 61 sub-issues).

## A. Criteria to evidence

| # | Criterion | Verdict | Evidence |
|---|---|---|---|
| 1 | Written integration map covering every /gsd-poteto step with skills and precedence | pass | `docs/core/SUPERPOWERS.md` step table (discuss, plan, execute, debug, review, address-review, verify, ship, author) + `precedence` in `omp-plugin/registry/superpowers.json`; doc/registry agreement tested (`DocsAndWiringTests`) |
| 2 | Superpowers skills trigger at the mapped points; GSD artifacts unchanged | pass | `fanout_dispatch.py` injects the section between Task and Bar; real dispatch against the real registry, playbooks and pack showed kickoff line 1, verbatim workbook and the layered section; `tests/test_fanout_superpowers.py` proves the section is the only difference from the plain brief |
| 3 | Disabled or pack absent behaves as before, warning only when expected | pass | `GSD_POTETO_SUPERPOWERS=off` / `enabled:false` give briefs and plans with no superpowers keys; missing pack: one WARNING, dispatch continues; missing skill dropped with a warning; tests in `test_superpowers_overlay.py`, `test_fanout_superpowers.py`, `test_workflow_stack.py` |
| 4 | No skill introduces a prompt that bypasses HITL; pause contract preserved | pass | workers receive only `worker` audience skills (validated, an orchestrator skill cannot be attached); precedence text in every brief overrides "ask your human partner" for reversible choices; kickoff line 1 and Bar unchanged |
| 5 | No double trigger or recursion | pass | single `superpowers-applied:` marker per brief (`has_marker`), `using-superpowers` excluded (its SUBAGENT-STOP), overlay holds no skill-to-skill calls |
| 6 | Lint/type/tests pass for touched code; CI green | pass | full suite 2411 OK (8 skipped, pre-existing) on the PR head; `foundation` green on `d92826d`; gates `fail=0` |
| 7 | Merge to main only after 5/5 and green CI | **exception** | `foundation` green; Muse Code Review failed before scoring on both attempts (`429 Subscription quota exhausted`, window resets 2026-12-21; qwen leg errored). Merged on the owner's explicit two-step authorisation by temporarily removing the Muse required check; protection was restored and read back byte-identical |
| 8 | Minimal diff, pack untouched, disable path documented | pass | pack is a pinned gitlink (never edited); 27 files all integration points; `docs/core/SUPERPOWERS.md` "Switch and degradation" |
| 9 | Cross-resource workflows as subcommands | pass | `superpowers-skill` stack kind + `superpowers-delivery` stack (10th) chaining GSD, pstack, Cursor and Superpowers resources |

## B. Verification observed

- Targeted: overlay 25, fan-out injection 8, stacks 108, bridge 39, UI 1 module; mutants killed for every new rule (overlay 16/16, fan-out 7/7, stacks 6/6, bridge 6/6, UI 3/3).
- Full suite on the PR head 2411 OK (skipped 8); gates `fail=0`; real-artifact dispatch verified.

## C. HITL decisions

- Precedence: "layer them in together" => layered, stricter rule wins.
- Default state: merge like pstack/Cursor => on by default with one switch, plus stack resource kind.
- Muse quota exhausted: owner chose the one-time override, then temp-relax of the required check (restored).

## D. Gaps

- #107 merged without a Muse score (quota). Muse has not reviewed the Superpowers layer; re-run it when quota resets 2026-12-21 and treat findings as follow-ups.
- Orchestrator skills (worktrees, subagent-driven-development, review request, branch finishing) are applied by the dispatcher reading `superpowers_overlay.py flow`, not injected mechanically; only worker skills reach briefs.
- Planner q3/q4 were settled from repo evidence; q1 chosen by the owner.
- Duplicate tracker rows SPE-51760..51803 (created by mistake before the planner's rows were found) were cancelled.
- Another session's untracked files (`lifecycle_*.py`, `run_graph.py`, ...) were present in the shared worktree and ran in the suite; they are not part of this change.
- The 61 planner step sub-issues were not closed individually; node issues n1-n8 and the Task row carry the state.
