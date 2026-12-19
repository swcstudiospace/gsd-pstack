# Phase 73 - v17 closeout audit

Scope: skill cross-reference chains for the pinned Superpowers pack and the
Cursor-plugin/GSD-Core skill trees (phases 71-72, PR #109 `2f617d2`).
Planner graph `ut-852479e384-063e271b` (Linear SPE-51966..SPE-51973 with 62
step sub-issues).

## A. Criteria to evidence

| # | Criterion | Verdict | Evidence |
|---|---|---|---|
| 1 | Declarative cross-reference layer: subcommand -> skills (Superpowers + Cursor plugin) -> pstack workbook; adding a skill is a manifest entry | pass | `omp-plugin/registry/skill-chains.json` (15 entries: 11 Superpowers refs, 4 Cursor-plugin refs); `omp-plugin/scripts/skill_chains.py`; `docs/core/SKILL-CHAINS.md` "Add a skill" |
| 2 | Core Python subcommand invokes a declared Superpowers skill then a pstack workbook in one execution, structured result + per-class exit codes | pass | `skill_chains.py run`: loads SKILL.md (digest, name, description, iron_law, directives), asserts `expected_output`, invokes the workbook with `workbook_call.params` (goal, phase, skill_results); exit 0/1/2/3/4/5/6; `tests/test_skill_chains.py` |
| 3 | Strict validation names the offending entry: dangling skill refs, duplicates, unresolvable invocation points, precedence ties, verification_participating + degrade, unknown keys, unknown subcommand, bad workbook | pass | `validate()` findings; `ValidationTests`; `skill_chains.py check` in CI |
| 4 | Skill-to-skill invocation bounded by depth limit and cycle detection | pass | static `_chain_checks` (cycle path `a -> b -> a`, `max_depth`) + runtime `_expand` backstop; tests |
| 5 | Worker brief and work order carry the cross-references | pass | fanout brief `## Cross-referenced skills` (Cursor-plugin skill paths + descriptions, from `tools.json` `skills`); runner work order/preview `superpowers` list from the overlay; CLI line |
| 6 | Absent/disabled = unchanged behaviour | pass | no manifest -> `resolve` empty / `run` `no_chains` exit 0; overlay off -> `superpowers: []`; fixture before/after assertions |
| 7 | CI gate + docs | pass | `.github/workflows/ci.yml` self-test + check + py_compile; `docs/core/SKILL-CHAINS.md`; SKILL.md, README, SUPERPOWERS.md |
| 8 | HITL blocking questions asked and recorded | pass | q1 Muse bypass = temporary required-check removal; q2 sync targets = existing SPE + Notion Agent Task Graph; non-blocking defaults one PR per phase, squash |
| 9 | Merge to Main via PR with required checks; Muse bypass scoped and reversible | pass with exception | PR #109 `2f617d2` merged on green `foundation`; Muse failed before scoring (429 quota, resets 2026-12-21); required check removed for the merge and restored, protection read back byte-identical |
| 10 | Linear/Notion rows programmed for the phases | pass | planner created 8 node issues + 62 sub-issues and Notion Task/Issue/Sub-Issue rows; PR URL/branch/status synced; see C |
| 11 | Planner programme beyond the direct ask (Agentic Verification gate state machine, Linear->Notion sync engine, HITL queue persistence, PR/merge module) | gap | not built in this pass; existing mechanisms (`verdict_gate.py`, `workbook_verifier.py`, `memory_bridge.py`, `.planning/` HITL flow) unchanged |

## B. Verification observed

- `tests/test_skill_chains.py`: 36 OK (real manifest, validation negative
  paths, resolve/run/CLI, brief + runner wiring).
- Affected modules (skill_chains, fanout_superpowers, fanout_dispatch,
  fanout_multiworkbook, runner, superpowers_overlay, workflow_stack,
  core_bridge_pool): 257 OK.
- Gates: `validate-plugins`, all self-tests incl. `skill_chains --self-test`,
  `skill_chains check`, `code_quality`, `catalog_lint`, `tool_registry`,
  `run_record scan`, `quality_gate yaml|secrets|links`: fail=0.
- Mutants killed 19/19: skill_chains 13 (audience, ambiguity, cycle, depth,
  vp+degrade, precedence order, tie, expected_output, verification mapping,
  degrade, skill_results, heading, empty workbook), fanout 2, runner 4.
- Real run: `skill_chains.py run --subcommand ralph-debug --goal ...` exit 0
  with systematic-debugging + test-driven-development then bug-fix.md.

## C. Gaps

- PR #109 merged without a Muse score (quota). Re-run Muse after 2026-12-21
  and treat findings as follow-ups.
- The planner's full v17 scope item 11 above is not implemented; this pass
  delivered the direct request (Superpowers cross-references usable through
  subcommands alongside pstack workbooks).
- `chain` is supported and tested but empty in the shipped manifest.
- The 62 planner step sub-issues were not individually closed.
