# Phase 53 — v12 closeout audit

Scope: close the actionable gaps recorded by the v10 and v11 audits (and a live
join-event defect found while scoping). Every verdict cites evidence observed in
this milestone.

## A. Criteria to evidence

| # | Criterion | Verdict | Evidence |
|---|---|---|---|
| 1 | `workflow-stack` is a first-class suite-router entry | pass | PR #90 `08f821f`, commit `4cf226c`: `suite_route.py` + `suite_route.ts` `_ENTRIES` row and `PRIORITY` entry after `author-skill`, two self-test cases; `command-suite.md` `## workflow-stack`; SKILL.md Suite selection row; `tools.json` `suite_entry: "workflow-stack"`. `catalog_lint.py`: trio in sync (32 coupled entries), TS twin parity (34 entries), registry in sync (79 tools, 34 suite-linked, 32 coupled claimed). |
| 2 | Routing is safe for existing entries | pass | `tests/test_suite_route.py::test_workflow_stack_routes_and_respects_rivals`: six canonical phrases route to `workflow-stack`; `PR checks are red inside the ship flow, land the stack` -> `ci-ship`; generic `stack` scores 0 for `workflow-stack`; no bare `\bstack\b` pattern. TS `--self-test` and py `--self-test` both exit 0. |
| 3 | Bridge isolates a missing/broken script per subcommand | pass | PR #90 commit `afa8129`: `core_app/bridge.py` `_libs(config, needed)` caches `(repo root, script)` on success only; a missing/broken script returns 503 naming it only for dependents. `tests/test_core_bridge_isolation.py` (8 tests): broken `dispatch_trace.py` / `workflow_stack.py`, missing `dispatch_events.py` (trace still 200), recovery without restart, empty root. |
| 4 | Join events carry `workbooks` and per-workbook `steps`; K==1 unchanged | pass | PR #90 commit `5198646`: `fanout_dispatch.join` `ident` carries `workbooks` for K>1 only and `steps` on the three post-verification emits; `dispatch_events` optional `steps` envelope key (omitted when absent), tolerant reader, reduced unit `steps`, `MAX_LINE_BYTES` 16384. `tests/test_multiwb_observability.py::TestJoinSteps`: real dispatch+join with a failing middle predicate -> join `unit.failed` carries workbooks and `steps` `[ok, not-ok, ok]`, K==1 succeeded event has no `steps` key and `workbooks: null`. |
| 5 | Run-tree shows per-workbook status; trace validates it | pass | `dispatch_runtree.build_tree`: workbook nodes take `succeeded`/`failed` from aligned steps else unit status (`tests/test_dispatch_runtree.py`). `dispatch_trace`: `steps_consistent` invariant (`tests/test_dispatch_trace.py::TestStepsConsistent`: absent passes; aligned passes; order/length mismatch flagged; steps on K==1 flagged; succeeded-with-failed-step flagged; failed unit mixed/all-ok steps pass). |
| 6 | Real artifact verification | pass | Live Tornado `/dispatch` on a demo repo: `run-tree` unit failed, workbook 1 succeeded, workbook 2 failed; model unit `steps` present; `trace` 200. Real headless browser on `GET /ui`: tree shows `WORKBOOK ...alpha-fix-1.md ✓ succeeded` and `WORKBOOK ...alpha-fix-2.md ✗ failed`, detail box fills on selection (screenshot `/tmp/p52_ui.png`). |
| 7 | Merged via PR with green CI and Muse 5/5 | pass | PR #90 `08f821f`: `foundation` pass, Ultralight Muse Review 5/5 round 1; four focused commits (planning, phase 50, phase 51, phase 52). |
| 8 | Tests are not weakened | pass | Full suite grew 2084 -> 2114 tests; existing pins updated only where the contract changed (reduced unit `steps` key, expected unit dict). 13 mutants killed with sources restored sha256-identical. |

## B. Verification matrix

- Full suite after last code edit: **2114 tests OK** (skipped 8, expected failures 1); was 2084 (+30: 8 bridge isolation, 6 events steps + 1 existing pin, 4 multiwb join steps, 2 runtree, 8 trace, 2 router corpus/routing including strengthened non-steal assertions).
- Gates exit 0: `tool_registry.py`, `run_record.py scan`, `catalog_lint.py`, `quality_gate.py` (`--self-test`, `yaml`, `secrets`, `links`). Self-tests exit 0: runner, fanout_dispatch, dispatch_events, dispatch_runtree, dispatch_trace, workflow_stack, suite_route (py and node TS twin).
- Mutation checks: 13 mutants, all killed (ts parity, priority, registry claim, bare stack pattern, bridge loads all, nameless detail, join no steps, non-bool ok, reducer drops steps, runtree ignores steps, trace skips succeeded check, K==1 workbooks list, line budget 4096); sources restored byte-identical (sha256). The bare-`stack` mutant initially survived and was killed after strengthening the non-steal assertion (`score_entry == 0`).
- `catalog_lint.py`: TS twin in parity (34 entries); registry in sync (79 tools, 34 suite-linked, 32 coupled entries claimed).

## C. Gaps and honest limits (not hidden)

1. **Workers blocked by realm sandbox.** The sandbox went off mid-run; delegated workers could not write (`POLICY_DENIED`) except P50RouterCode, so the orchestrator applied their prepared edits and verified them. No gate or test was relaxed.
2. **K>1 without steps is still valid.** A pre-verification refusal (bad verdict) emits no `steps`; the trace invariant only validates when steps are present (so old logs and pre-verification refusals pass). A succeeded multi-workbook run missing steps is not flagged as a breach by `steps_consistent` (absent passes by design).
3. **`steps` is an optional envelope key.** Events without steps keep the exact 14-key envelope (K==1 byte-identical); the schema docstring documents the optional key rather than "every key always present".
4. **Carried from v10/v11 (unchanged):** no real `tools.json` entry declares more than one workbook; UI polls every 2 s; single bearer token on loopback; bridge read-only for breaker state; `--now` caller-supplied; 61 planner step sub-issues remain open.
5. **Open legacy PRs untouched:** #77 (superseded v9 phase 38 branch, conflicting), #29 (wave 3 selection hardening, stale), #63 (weekly submodule bump) were not closed or merged by this milestone.

## D. Trackers

Existing rows only (no new Notion rows or Linear issues): Notion Task row `438bc1a0c7ae815d8b8fd49274255738`
updated with PR #90 / branch / status; Linear SPE-50880 linked to PR #90.
