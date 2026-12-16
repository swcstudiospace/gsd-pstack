# Phase 46 — v10 closeout audit

Scope: the `/gsd-poteto` brief ("raise Core to production grade, execute outstanding phases through tracked issues, solidify subcommand dispatch and the subcommand -> workbook -> subagent mapping, add Omp UI showing which subcommands and workbooks are called, adopt Tornado and build out the framework") and the owner's HITL answer "build it" (multi-workbook units).

Every verdict below cites something that was observed in this programme. Where evidence is partial the verdict says so.

## A. Criteria to evidence

| # | Criterion | Verdict | Evidence |
|---|---|---|---|
| 1 | Dispatch chain is traceable and join is hardened (v9) | pass | Phases 38–41 merged earlier (PRs #76–#81): `dispatch_trace.py`, idempotent `fanout_dispatch join`, event envelope + run-tree, near-miss warning. |
| 2 | Core serves the real dispatch chain over its Tornado app | pass | Phase 42, PR #82 `59e2af8`: seven read-only bearer-gated subcommands on `/dispatch` (`core_app/bridge.py`), `tests/test_core_bridge*.py`, `docs/core/HTTP-BRIDGE.md`. |
| 3 | Omp UI shows which subcommands and workbooks were called | pass | Phase 43, PR #83 `5637955` (`/ui`, strict CSP, `textContent`-only rendering; `tests/test_core_ui.py`, node-driven `tests/test_core_ui_js.py`). Phase 45 re-verified in a real headless browser against a dispatcher-built repo: 5 units -> 5 subcommands -> 1/3/5/2/5 = 16 workbook nodes in order; selection and detail box correct. |
| 4 | One subagent -> one subcommand -> up to K workbooks (HITL "build it") | pass | Phase 44, PR #84 `d4d969d`: K briefs (one workbook verbatim each), one run, one verdict, `verify` list, join runs every predicate with no short-circuit. `tests/test_fanout_multiworkbook.py` incl. 5x5 (`TestFiveByFive`: five tools x five workbooks, and a 1..5 mix). |
| 5 | The mapping is observable end to end | pass | Phase 45, PR #85 `c402df7`: `workbooks` through events, reducer, run-tree (K nodes), trace invariants (per-brief verbatim, no sibling text, distinct across units). `tests/test_multiwb_observability.py` incl. 5x5. |
| 6 | Tornado is installed, pinned and built out | pass | `pyproject.toml` `tornado>=6.4.1,<6.6`, `requirements.txt` `tornado==6.4.1` (v5 decision 2); app serves health, version, checkpoint routes, `/dispatch` bridge and `/ui`. No dependency added in v10. Decision record: `docs/core/TORNADO-DECISION.md`. |
| 7 | Merged only via PR with green CI and Muse 5/5 | pass | #82–#85 merged via PR; `foundation` pass on each. Muse 5/5 on #84 and #85 (1 round, 0 findings). Earlier PRs recorded in STATE. A 4/5 cap occurred once during the programme when the Muse `claude` stage could not run (exit 127); the final round scored 5/5. Muse also found a real `name`-shadowing bug in `_libs` during #82, fixed before merge. |
| 8 | Tests are not weakened | pass | New behaviour has new tests; the only edits to existing assertions were the pinned event key set and reduced-unit shape in `tests/test_dispatch_events.py` (field added deliberately), plus one new assertion in the multi-workbook test. |

## B. Verification matrix (last full run on this branch)

- Full suite: `python -m unittest discover -s tests` (venv with `tornado==6.4.1`).
- Phase 44 after last edit: 2005 tests OK; phase 45 after last edit: 2015 tests OK (skipped 8, expected failures 1).
- Gates exit 0: `tool_registry.py`, `run_record.py scan`, `catalog_lint.py`, `quality_gate.py` (`--self-test`, `yaml`, `secrets`, `links`). Self-tests exit 0: runner, fanout_dispatch, dispatch_events, dispatch_runtree, dispatch_trace.
- Mutation checks (sources restored byte-identical, sha256): phase 44 six mutants, phase 45 five mutants, all killed. One phase-44 mutant (`assignment` set for K>1) initially survived; an assertion was added and it now dies.

## C. Gaps and open items (not hidden)

1. **No real tool has more than one workbook.** 0 of 78 `tools.json` entries declare more than one playbook leg. The capability is proven with fixture registries; giving real tools multiple workbooks is a data change for the owner.
2. **No per-workbook progress.** One run and one verdict cover a unit, so workbook nodes show the unit's status. Per-workbook step events would need per-workbook evidence the single-verdict model does not have.
3. **Bridge loads its scripts together.** One failing script import returns 503 for every bridge subcommand (the UI says so).
4. **UI polls (2 s), it does not push.** Tornado could serve WebSockets; none are built.
5. **Auth is one shared bearer token, loopback by default, no TLS.** Remote or multi-user exposure is out of scope; see the revisit triggers in the Tornado decision.
6. **`fanout_dispatch --self-test` was not extended** for multi-workbook; `tests/test_fanout_multiworkbook.py` covers it.
7. **Process note:** the realm sandbox was off for part of the programme, so delegated workers could not write files reliably; the orchestrator made the code edits directly. No quality gate or test was relaxed because of it.
8. **Historical records keep "ONE workbook per brief"** (phases 29–37, run-ledger). That rule still holds per brief; a unit with K workbooks now has K briefs.

## D. Risks considered (tracker node n6)

- Backward compatibility of manifests, events and trace: K==1 output is byte-identical; old manifests/logs fall back to the singular key (tested).
- Tampered manifests: trace now flags `workbook`/`workbooks` disagreement, sibling workbook text in a brief, and a shared workbook leg.
- Untrusted event input: an unsafe entry anywhere in a `workbooks` list drops the whole event (tested).
- Verdict forgery: join still never executes the verdict author's command; only orchestrator-supplied predicates run (tested with a hostile verdict).
- Delivery: every phase went through PR with CI and Muse; CI workflow was not modified.

## E. Trackers

Linear graph `ut-1fdbafd309-b7b8fd57`: nodes SPE-50873..SPE-50880 (n1..n8) and 61 step sub-issues SPE-50881..SPE-50941.

- Nodes n3, n4, n5, n8 have merged deliverables (#82–#85 and this PR) and are closed Done after merge.
- Nodes n1, n2, n6, n7 are analysis nodes whose outputs are this audit, the phase CONTEXT/PLAN files, ROADMAP v10 and sections B–D here; closed Done after merge.
- The 61 step sub-issues are plan-reasoning records. They are **not** bulk-closed: each would need its own verdict and none has been individually verified, so they stay as they are.
- Issues SPE-50942 and above belong to a different graph and were not touched.
