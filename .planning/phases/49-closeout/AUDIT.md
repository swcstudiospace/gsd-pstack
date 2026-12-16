# Phase 49 — v11 closeout audit

Scope: the remaining items of the `/gsd-poteto` brief — "Introduce additional
cross GSD-Core/Cursor plugin resources. We need more powerful ones. Potentially
stacking workflows we already have to run together like a circuit breaker",
plus the slash-command and Tornado requirements that follow it.

Every verdict below cites something observed in this milestone. Where evidence
is partial the verdict says so.

## A. Criteria to evidence

| # | Criterion | Verdict | Evidence |
|---|---|---|---|
| 1 | New cross GSD-Core/Cursor resources | pass | Phase 47, PR #87 `ebdd2e9`: `omp-plugin/stacks/*.json` — `plan-build-ship` (4 steps), `review-ladder` (4), `debug-to-proof` (3), `ui-deliver` (3), `milestone-run` (7). Each chains registered suite entries and names upstream GSD-Core workflows and Cursor plugin skills/playbooks (repo-relative references, validated; nothing copied). |
| 2 | Stacks are runnable from the slash command | pass | `workflow-stack` registry entry (`suite_entry: null`, cues) dispatches by first token: `/gsd-poteto workflow-stack plan-build-ship <goal>` -> mode `explicit_first_token`, tool `workflow-stack`; "stack the workflows together with a circuit breaker" routes autonomously to it. Existing routing unchanged (`please ship this PR` -> `ci-ship`). |
| 3 | A stack can be validated and resolved | pass | `omp-plugin/scripts/workflow_stack.py validate/list/plan` (phase 47). Fail-closed rules: unknown/duplicate/legless tool, unresolved playbook, kind/path mismatch, `.`/`..`/absolute path, symlink escaping the repo, duplicate resource, breaker bounds/types, id/file-name mismatch. `plan_stack` refuses when any stack in the set is invalid (Muse F-1 fix, PR #87). Deterministic output, no writes. `tests/test_workflow_stack.py` (29 tests). |
| 4 | Stacking runs under a circuit breaker | pass | Phase 48, PR #88 `27e4cd6`: `closed` / `open` / `half_open`, opens at `failure_threshold`, refuses (exit 3) until `cooldown_seconds`, probe pass closes (`closes`+1, failures reset), probe failure reopens (`trips`+1). Atomic confined state file `.gsd/workflow-stacks/<id>/breaker.json`; deterministic `--now`. Result contract: full pass or fail-fast prefix, ordered indices/tools, bounded evidence/run_id; invalid input exits 1 with no state change and no write. `tests/test_workflow_stack_breaker.py` (24 tests). |
| 5 | Read surface through Core's Tornado application | pass | `core_app/bridge.py` (phase 48): bearer-gated read-only `stacks`, `stack-plan`, `stack-breaker`; unknown stack 404 `stack_not_found`, bad `now`/args 400, invalid set/state 503; no write path (snapshot test). `tests/test_core_bridge_stacks.py` (15 tests). Live check against `core_app.server` on the repo root: 200/400/404/401 as expected; no `.gsd/workflow-stacks` created. |
| 6 | Docs and contract surfaces current | pass | `docs/core/WORKFLOW-STACKS.md` (shape, rules, shipped stacks, CLI, breaker), `docs/core/HTTP-BRIDGE.md` (new rows, `stack_not_found`), `omp-plugin/docs/command-suite.md` Core tools row, `omp-plugin/skills/gsd-poteto/SKILL.md` paragraph, `README.md`, `docs/core/ARCHITECTURE.md`, `docs/core/CROSS-PROJECT.md`, registry tool wording. |
| 7 | Merged via PR with green CI and Muse 5/5 | pass | PR #87: Muse 4/5 first round (2 minor findings: `plan` not failing closed on a sibling invalid stack; registry advertising the breaker before it existed) -> both fixed in `263f4ee` -> 5/5, `foundation` pass, merged `ebdd2e9`. PR #88: Muse round-1 fixes pushed by Muse (`9dc0236`: invalid-date UTC maps to 400; state write OSErrors wrapped) -> 5/5, `foundation` pass, merged `27e4cd6`. |
| 8 | Tests are not weakened | pass | Registry count pins updated 78 -> 79 (five test files + docstrings) because one tool was added; all existing tests kept, new behaviour has new tests (68 tests across the three new suites). |

## B. Verification matrix

- Full suite after last phase 48 edit: **2084 tests OK** (skipped 8, expected failures 1); was 2045 after phase 47 (+24 breaker, +15 bridge), 2045 was +29 over 2015 (+28 stack tests, +1 generated negative-case test).
- Gates exit 0: `tool_registry.py`, `run_record.py scan`, `catalog_lint.py`, `quality_gate.py` (`--self-test`, `yaml`, `secrets`, `links`). Self-tests exit 0: runner, fanout_dispatch, dispatch_events, dispatch_runtree, dispatch_trace, workflow_stack (26 checks). `workflow_stack.py --self-test` and `py_compile` are in the CI core-tools guard.
- `workflow_stack.py validate` on the repo: `ok: true`, 5 stacks, 0 errors.
- Mutation checks (sources restored byte-identical, sha256): phase 47 — 7 mutants killed (bool-as-int, duplicate tool, id mismatch, symlink containment, kind mismatch, missing stacks dir, unresolved playbook); phase 48 — 9 breaker mutants killed (threshold `>` vs `>=`, closes on normal pass, open never fails fast, symlinked state, state counters, incomplete results, wrong tool, index order, state-dir escape) and 3 bridge mutants killed (auth off, unknown stack not 404, breaker ignores `now`).
- Live Tornado check (repo-root server): `stacks` 200 (5 resources), `stack-plan` 200, `stack-breaker` 200 (stored + `now`), unknown stack 404, no token 401.

## C. Gaps and open items (not hidden)

1. **Stacks are declarative.** `workflow_stack.py` validates, plans and tracks the breaker; it does not spawn step workers. The orchestrator runs steps in order through their own suite entries (`/gsd-poteto <tool> ...`), checking/recording the breaker per stack run.
2. **The breaker is per stack, not per tool.** Two stacks sharing a tool share the tool's workbooks but not breaker state.
3. **`workflow-stack` is not a suite-router entry** (`suite_entry: null`): explicit first token and declared cues only, like `fanout-dispatch`. Adding a router entry would touch the trio + TS twin; not done.
4. **The bridge is read-only for breaker state.** Recording a run outcome requires the CLI (`record`); the bridge exposes `stack-breaker` for reading/checking only.
5. **`--now` is caller-supplied.** The tool never reads the wall clock (deterministic); a caller that does not pass a real clock can keep a breaker open or closed by reporting the wrong time.
6. **No latency/throughput claims**; nothing in v11 introduces a dependency (Tornado pin unchanged).
7. Carried forward from v10: no real `tools.json` entry declares more than one workbook; workbook nodes show the unit's status (no per-workbook progress); the bridge loads its scripts together; the UI polls (2 s); single shared bearer token, loopback default, no TLS.
8. **Trackers:** Linear graph nodes SPE-50873..SPE-50880 updated; the 61 step sub-issues (SPE-50881..SPE-50941) remain plan-reasoning records and were not individually verified, so they stay open.

## D. Trackers

Linear graph `ut-1fdbafd309-b7b8fd57`: nodes SPE-50873..SPE-50880 (n1..n8) and 61 step sub-issues SPE-50881..SPE-50941.

- All eight nodes now have merged deliverables across v10 (#82–#86) and v11 (#87–#88, this PR); they are set to Done after this PR merges.
- Notion Task row `438bc1a0c7ae815d8b8fd49274255738` carries the PR URL / branch; no new rows created.
