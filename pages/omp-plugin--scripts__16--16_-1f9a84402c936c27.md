<!-- openwiki:v1 {"module":"omp-plugin/scripts (16/16)","sourcesHash":"4bf5f663f65722269cb98858e83e5a21d1adaf0f2f1dca09b5162f1996d91aa3","sourceSha":"12c3d1564d972cd265fefa403c2dcef7aa02866e","sources":["omp-plugin/scripts/workbook_sync.py","omp-plugin/scripts/workbook_verifier.py","omp-plugin/scripts/workflow_forensics.py","omp-plugin/scripts/workflow_stack.py","omp-plugin/scripts/workpool_plan.py"]} -->
# omp-plugin/scripts (16/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These scripts select and record workbooks for phases, verify workbook completion, audit planning trees, and plan stacked or parallel tool runs.

## Interface (exported names and what calls them)

- `omp-plugin/scripts/workbook_sync.py` provides the CLI `main`, `sync`, `resolve`, `known_workbooks`, `entry_workbook`, `find_block`, `strip_block`, `render_block`, `apply_block`, `locate_context`, `read_context`, `write_atomic`, and `Refusal`; it is invoked with `--root`, `--phase`, optional `--workbook`, `--prompt`, `--registry`, or `--self-test`.
- `omp-plugin/scripts/workbook_verifier.py` exports `WorkbookError`, `VerdictError`, `discover_workbooks`, `resolve_workbook_path`, `run_workbook_checks`, `verify_and_complete`, `self_test`, and `main`; its CLI supports `discover ENTRY` and `--self-test`, while checks themselves are supplied as in-process callables.
- `omp-plugin/scripts/workflow_forensics.py` provides `check_root`, `parse_events`, `ForensicsError`, and `main`, invoked with `--root`, optional `--events-file`, or `--self-test`.
- `omp-plugin/scripts/workflow_stack.py` exports `StackError`, `validate_stack`, `load_stacks`, `build_plan`, `plan_stack`, breaker functions `parse_time`, `format_time`, `initial_state`, `breaker_path`, `validate_breaker_state`, `load_breaker`, `save_breaker`, `check_breaker`, `validate_results`, `apply_results`, plus `self_test` and `main`; its CLI subcommands are `validate`, `list`, `plan`, `check`, `record`, and `state`.
- `omp-plugin/scripts/workpool_plan.py` provides `PoolError`, `validate_roles`, `load_roles`, `plan_pool`, `pool_dir`, `persist`, `self_test`, and `main`, invoked as `plan --assignment FILE|-` with optional `--pool-size`, `--repo`, `--registry`, `--roles`, and `--persist`.

## Contracts (invariants and failure behaviour the code enforces)

- In `omp-plugin/scripts/workbook_sync.py`, workbook names must match `^[a-z0-9][a-z0-9_-]{0,40}$`; the rewritten block must be the trailing ``/`` pair, earlier bytes and trailing whitespace are preserved, and unchanged content is not rewritten. Symlinked planning components, phase directories, and `CONTEXT.md`, path escapes, ambiguous phase directories, and oversize `CONTEXT.md` are refused. Exits are `0` success/unchanged, `1` missing phase, `2` usage or path errors, and `3` degraded resolution with `chosen: none` recorded.
- In `omp-plugin/scripts/workbook_verifier.py`, workbook lists and check lists must be non-empty and well formed, evidence must be an existing file before any check runs, and every check runs even after failures or exceptions. A failing or unlisted workbook propagates `VerdictError` from the gate, and the caller's record is not mutated.
- In `omp-plugin/scripts/workflow_forensics.py`, output is always `{"anomalies": [...], "diagnosis": []}` with anomalies sorted by code, path, and detail, limited to `event_gap`, `orphan_artifact`, `plan_without_summary`, and `stale_state`. Malformed events, a missing root, or a missing events file exit `2`; anomalies exit `1`.
- In `omp-plugin/scripts/workflow_stack.py`, stack ids, step counts, tool uniqueness, verification legs, breaker ranges, resource counts, repo-relative resource paths, kind/path matches, and breaker-state fields are validated, with booleans rejected where integers are required. Results must be either all steps passing in order or a prefix ending in the sole failure. An open breaker refuses `record` with exit `3` and writes nothing; other invalid input exits `1`, usage errors `2`.
- In `omp-plugin/scripts/workpool_plan.py`, pool size must be `1..32`, each wave holds at most that many units with at most one unit per tool, parked units never appear in wave assignments, and planning itself writes nothing unless `persist` is called. The plan exit is `0` when every unit is bound and `1` when any unit is parked.

## Connections (what it depends on)

- `omp-plugin/scripts/workbook_sync.py` reads `registry/tools.json` and `docs/workbook-routing.md` relative to the plugin directory and dynamically imports `suite_route.route_with_selection` for autonomous routing.
- `omp-plugin/scripts/workbook_verifier.py` loads the sibling `verdict_gate.py` by path at import time and uses its `entry_workbooks`, `make_verdict`, `record_verdict`, and `complete` functions; it defaults to the plugin `registry/tools.json`.
- `omp-plugin/scripts/workflow_forensics.py` uses only the standard library and reads `ROADMAP.md`, `STATE.md`, phase artifacts, and an optional JSON events file.
- `omp-plugin/scripts/workflow_stack.py` loads sibling `tool_registry.py` and `superpowers_overlay.py`, reads stack JSON under `omp-plugin/stacks`, the registry at `omp-plugin/registry/tools.json`, and breaker state under `.gsd/workflow-stacks`.
- `omp-plugin/scripts/workpool_plan.py` loads sibling `fanout_dispatch.py` (and through it the tool registry), reads `registry/swarm-roles.json`, and on `--persist` writes `.gsd/_pool/<​pool_id>/plan.json` and per-wave assignment files.

## Review notes (what to check when it changes)

- Check that marker detection in `omp-plugin/scripts/workbook_sync.py` still treats mid-file markers as ordinary text, preserves all non-block bytes, and remains idempotent; exercise explicit, explicit-none, autonomous, ambiguous, unknown, malformed-registry, symlink, and missing-phase cases.
- Check that `omp-plugin/scripts/workbook_verifier.py` still fails closed when `verdict_gate.py` is absent, validates inputs before running checks, runs all checks, and never mutates the input record.
- Check that `omp-plugin/scripts/workflow_forensics.py` keeps the closed anomaly code set, sorted deterministic output, and empty `diagnosis`.
- Check that `omp-plugin/scripts/workflow_stack.py` keeps stack and breaker validation exhaustive, rejects boolean integers and path escapes, preserves breaker transitions for closed/open/half-open states, and writes breaker state atomically.
- Check that `omp-plugin/scripts/workpool_plan.py` keeps deterministic wave, worker-affinity, parked-unit, and shared-workbook behaviour, and that re-persisting a plan remains idempotent.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/workbook_sync.py`
- `omp-plugin/scripts/workbook_verifier.py`
- `omp-plugin/scripts/workflow_forensics.py`
- `omp-plugin/scripts/workflow_stack.py`
- `omp-plugin/scripts/workpool_plan.py`
