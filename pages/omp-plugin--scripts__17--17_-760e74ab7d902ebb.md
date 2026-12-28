<!-- openwiki:v1 {"module":"omp-plugin/scripts (17/17)","sourcesHash":"9f69947daea5bbedd18b5323899f6dbff56bf3a46aa56aeb7d80916512fe7044","sourceSha":"eea697b9601b8f51ac77dcf3c41f41ee0cf1019e","sources":["omp-plugin/scripts/workbook_sync.py","omp-plugin/scripts/workbook_verifier.py","omp-plugin/scripts/workflow_forensics.py","omp-plugin/scripts/workflow_stack.py","omp-plugin/scripts/workpool_plan.py"]} -->
# omp-plugin/scripts (17/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These scripts select and verify workbooks, audit planning trees, compose workflow stacks with circuit breakers, and plan concurrent workpools for `omp-plugin`.

## Interface

- `omp-plugin/scripts/workbook_sync.py`: CLI `main()` with `--root`, `--phase`, `--workbook`, `--prompt`, `--registry`, and `--self-test`; library entry points are `sync()`, `resolve()`, `locate_context()`, `find_block()`, `strip_block()`, `render_block()`, and `apply_block()`.
- `omp-plugin/scripts/workbook_verifier.py`: exports `WorkbookError`, `VerdictError`, `discover_workbooks()`, `resolve_workbook_path()`, `run_workbook_checks()`, `verify_and_complete()`, `self_test()`, and `main()`. Its CLI provides only `discover` and `--self-test`; checks are supplied as in-process callables through the API.
- `omp-plugin/scripts/workflow_forensics.py`: `check_root()` and `parse_events()`; CLI `main()` accepts `--root`, `--events-file`, and `--self-test` and prints `{anomalies, diagnosis}` JSON.
- `omp-plugin/scripts/workflow_stack.py`: exports `validate_stack()`, `load_stacks()`, `build_plan()`, `plan_stack()`, breaker functions (`parse_time()`, `load_breaker()`, `save_breaker()`, `check_breaker()`, `validate_results()`, `apply_results()`), and CLI subcommands `validate`, `list`, `plan`, `check`, `record`, and `state`.
- `omp-plugin/scripts/workpool_plan.py`: `plan_pool()`, `persist()`, `validate_roles()`, and `load_roles()`; CLI `main()` provides `plan --assignment FILE|-` with `--pool-size`, `--repo`, `--registry`, `--roles`, and `--persist`.

## Contracts

- `workbook_sync.py` writes only the trailing marked block in `CONTEXT.md`. It treats the block as existing only when the file ends with the end marker ignoring trailing whitespace, the begin marker starts a line, and no end marker lies between them. It preserves all other bytes, skips the write when unchanged, and writes via `fsio.atomic_write`. Phase arguments must match `^[0-9]{1,6}$`, workbook names `^[a-z0-9][a-z0-9_-]{0,40}$`; symlinked `.planning`, `phases`, phase directory, or `CONTEXT.md`, path escapes, and ambiguous phase directories are refused. Exits are `0` success, `1` missing phase, `2` usage/path errors, and `3` degraded resolution, which still records `chosen: none`.
- `workbook_verifier.py` raises `WorkbookError` for invalid entries, workbook ids, registries, checks, or evidence paths. `run_workbook_checks()` validates inputs before running any check, runs every check, counts exceptions as failures, and builds the verdict through the gate. `verify_and_complete()` propagates `VerdictError` from the gate.
- `workflow_forensics.py` emits only `event_gap`, `orphan_artifact`, `plan_without_summary`, and `stale_state`, sorted by code, path, and detail. `diagnosis` is always `[]`. Event sequences must be integers, not booleans, from a list or `{events: [...]}`; malformed events exit `2`, anomalies exit `1`, and no anomalies exit `0`.
- `workflow_stack.py` rejects unknown keys and enforces stack id, size, step, lane, resource, and breaker limits. Steps and lanes may not repeat a tool; resources must be safe repo-relative paths resolving to files under the repo with kind-matching prefixes. Breaker state is schema-validated; `record` holds a lock across load, apply, and save, and persists only admitted runs. Results must be either all steps passing or a prefix ending in one failure.
- `workpool_plan.py` requires pool size `1..32`. Each wave has at most `pool_size` units and one unit per tool; duplicate-tool units are deferred, not parked. Parked units receive no wave, worker, or assignment. Worker choice prefers workbook affinity, then lower load, then lower worker index. `persist()` refuses symlinked pool path components and writes plan and wave assignments atomically with mode `0o600`.

## Connections

- `workbook_sync.py` depends on sibling `fsio`, lazily imports `suite_route.route_with_selection`, and reads `registry/tools.json` and `docs/workbook-routing.md`.
- `workbook_verifier.py` loads sibling `verdict_gate.py` by path, reusing an already-loaded module for the same file when present, and uses its `entry_workbooks`, `make_verdict`, `record_verdict`, and `complete` functions.
- `workflow_stack.py` depends on `fsio`, lazily loads `tool_registry.py` and `superpowers_overlay.py`, reads stack JSON under `omp-plugin/stacks`, the registry at `omp-plugin/registry/tools.json`, and breaker state under `.gsd/workflow-stacks`.
- `workpool_plan.py` loads `fanout_dispatch.py`, reuses its `tool_registry`, assignment validation, binding resolution, and workbook selection, and reads `registry/swarm-roles.json`.
- `workflow_forensics.py` uses only the standard library and reads `.planning/ROADMAP.md`, `.planning/STATE.md`, phase directories, and an optional events file.

## Review notes

- Check marker, regex, size-limit, and symlink changes in `workbook_sync.py` against hostile mid-file markers, byte-identical reruns, and every exit-code branch.
- Check `workbook_verifier.py` changes for gate-module identity, validation before check execution, and that all checks still run after failures.
- Check `workflow_forensics.py` pairing rules for bare versus prefixed artifact names, dangling STATE phase references, and duplicate or missing event sequences.
- Check `workflow_stack.py` time-boundary behaviour at exactly `opened_at + cooldown_seconds`, breaker-state validation, lock scope, and result-prefix validation.
- Check `workpool_plan.py` scheduling when pool size, tool duplication, workbook sharing, and worker affinity interact, and that `plan_pool()` itself still performs no writes.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/workbook_sync.py`
- `omp-plugin/scripts/workbook_verifier.py`
- `omp-plugin/scripts/workflow_forensics.py`
- `omp-plugin/scripts/workflow_stack.py`
- `omp-plugin/scripts/workpool_plan.py`
