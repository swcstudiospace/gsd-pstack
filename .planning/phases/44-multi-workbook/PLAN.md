# Phase 44 PLAN

## Contract

### tool_registry.py (lane R)
`validate_registry` rejects a tool whose `verification.playbooks` lists the same path twice (error names the tool and path).
Everything else unchanged (arrays of any length stay valid).

### fanout_dispatch.py (lane F)
Helper `unit_workbooks(unit) -> list[str]`: `unit["workbooks"]` if a non-empty list, else `[unit["workbook"]]` if a string, else `[]`
(historical manifests carry only `workbook`).

1. `validate_assignment`: `verify` may be `null`, a non-empty string, or a non-empty list of non-empty strings; anything else is a `FanoutError`
   (`unit <id> verify must be ...`). Cleaned unit keeps `verify` as given.
2. `resolve_binding` (replaces the single-leg rule). Let `playbooks = tool.verification.playbooks`:
   - `[]`, or exactly one entry that is not under `/playbooks/` -> parked, reason unchanged: `tool <name> has no single steps-playbook leg`.
   - more than one entry and any not under `/playbooks/` -> parked: `tool <name> declares a non-steps playbook leg: <path>`.
   - any entry that does not resolve to a file under the repo -> parked: `workbook leg <path> does not resolve`.
   - `K = len(playbooks)` (>= 1), order preserved. If `K > 1` and `verify` is not null it MUST be a list of exactly `K` strings, else parked:
     `tool <name> has <K> workbooks: verify must be a list of <K> predicates`. For `K == 1`, `verify` may be a string or a one-element list.
   Bound binding dict gains `workbooks` (list, always) and keeps `workbook` = the path when `K == 1`, else `null`.
3. Briefs (dispatch): `K == 1` -> file names, bytes and kickoff text EXACTLY as today. `K > 1` -> `unit-<id>.workbook-<i>.assignment.md` for i = 1..K, each rendered by
   `_render_assignment` with ONE workbook (header line `Workbook: <path> (i of K)`; never another workbook's text), and one `unit-<id>.kickoff.txt`:
   `KICKOFF_LINE1`, blank line, `Goal:`, `Task:`, then `Assignments (run in order, one workbook each):` and one line `  <i>. <assignment_rel>` per brief.
   Binding gains `assignments` (list, always); `assignment` = the rel path when `K == 1`, else `null`; `kickoff` as before.
4. Manifest units gain `workbooks` and `assignments`; singular keys as above; `verify` stored as given.
5. `dispatch` emits `unit.bound` with an extra `workbooks=` field (the events module learns it in phase 45; unknown fields are dropped there, so this is safe now).
6. `plan` / `dispatch --dry-run` payload units include `workbooks` like the binding.
7. `join` (non-terminal bound unit with a verdict, after `validate_verdict` passes): `preds` = `verify` list, or `[verify]` for a string, or `[None]*K` for null; length must equal `K`
   (else refused: `verify does not match the unit's <K> workbooks`). Re-execute EVERY predicate in workbook order via `_verify_unit_predicate` (no short-circuit).
   All ok -> proceed exactly as today. Any failure -> refused, record untouched, reason `workbook <i>/<K> <path>: <reason>` joined with `; ` over failed steps.
   For `K > 1` the unit's result dict gains `steps: [{"workbook": path, "ok": bool, "reason": str}]` (always, for done and refused); for `K == 1` the result dict is unchanged (no `steps`).
   Terminal-run handling, idempotent re-join, no-result handling and event emission otherwise unchanged. Old manifests (no `workbooks`) join as `K == 1`.
8. Docstring "Data shape" and "Binding rules" updated; `self_test` gains multi-workbook checks (fixture tool with 2 legs).

## Lanes (file-disjoint)
- F: `omp-plugin/scripts/fanout_dispatch.py`
- R: `omp-plugin/scripts/tool_registry.py` and `tests/test_tool_registry.py` (one added test)
- T1: `tests/test_fanout_dispatch.py` (adapt existing expectations; add K==1 byte-identity assertions)
- T2: `tests/multiwb_support.py` (new fixture builder) and `tests/test_fanout_multiworkbook.py` (new)

## Success criteria
1. K==1 behaviour byte-identical (existing suite green, plus explicit identity assertions).
2. 5 tools with 1..5 workbooks each: dispatch binds 5 units to 5 distinct subcommands and the right distinct workbooks, one brief per workbook, each brief containing ONLY its workbook.
3. Partial failure: one failing predicate refuses that unit (record untouched, `steps` shows which workbook), the other four units complete; all predicates of the failed unit still ran.
4. Idempotent re-join does not re-run predicates; hostile/misshapen `verify` is refused or parked, never executed.
5. Full suite, self-tests, catalog_lint, quality gates green; Muse 5/5 + green `foundation`.
