<!-- openwiki:v1 {"module":"omp-plugin/scripts (16/16)","sourcesHash":"161568003ea09aa285b7a52c2b7f2e8972f4f2fa91531b496b45e8547ff8392e","sourceSha":"a27f4780465019231808fae3e22b9c55210ce05e","sources":["omp-plugin/scripts/workbook_sync.py","omp-plugin/scripts/workbook_verifier.py","omp-plugin/scripts/workflow_forensics.py","omp-plugin/scripts/workflow_stack.py","omp-plugin/scripts/workpool_plan.py"]} -->
# omp-plugin/scripts (16/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone scripts for recording workbook choices, verifying workbook-gated completion, auditing planning trees, managing workflow stacks, and planning concurrent work pools.

## Interface

- `omp-plugin/scripts/workbook_sync.py` exposes `main()` with `--root`, `--phase`, `--workbook`, `--prompt`, `--registry`, and `--self-test`; its programmatic entry points include `sync()`, `resolve()`, `locate_context()`, `find_block()`, `strip_block()`, `render_block()`, and `apply_block()`.
- `omp-plugin/scripts/workbook_verifier.py` exports `WorkbookError`, `VerdictError`, `DEFAULT_REGISTRY`, `DEFAULT_REPO_ROOT`, `discover_workbooks()`, `resolve_workbook_path()`, `run_workbook_checks()`, `verify_and_complete()`, `self_test()`, and `main()`; its CLI supports `discover ENTRY` and `--self-test`.
- `omp-plugin/scripts/workflow_forensics.py` exposes `check_root()`, `parse_events()`, `CODES`, and `ForensicsError`; its CLI accepts `--root`, `--events-file`, and `--self-test`.
- `omp-plugin/scripts/workflow_stack.py` exports `StackError`, `validate_stack()`, `load_stacks()`, `build_plan()`, `plan_stack()`, breaker functions including `load_breaker()`, `save_breaker()`, `check_breaker()`, `validate_results()`, and `apply_results()`, plus `self_test()` and `main()` with `validate`, `list`, `plan`, `check`, `record`, and `state` subcommands.
- `omp-plugin/scripts/workpool_plan.py` exposes `PoolError`, `validate_roles()`, `load_roles()`, `plan_pool()`, `pool_dir()`, `persist()`, `self_test()`, and `main()` with a `plan` subcommand.

## Contracts

- `omp-plugin/scripts/workbook_sync.py` writes one trailing workbook block to `CONTEXT.md`, preserving bytes before that block and trailing whitespace after it; invalid phase or workbook names produce exit 2, a missing phase directory exit 1, and unknown workbooks or unavailable registry/router inputs produce a recorded `none` result with exit 3.
- `omp-plugin/scripts/workbook_verifier.py` raises `WorkbookError` for invalid entries, workbook ids, evidence paths, or check lists; `run_workbook_checks()` executes every supplied check, treats exceptions as failures, and `verify_and_complete()` lets `VerdictError` from the gate propagate without mutating the caller's record directly.
- `omp-plugin/scripts/workflow_forensics.py` returns `{"anomalies": [...], "diagnosis": []}`, sorts anomalies by code, path, and detail, and uses exit 0 for no anomalies, 1 for anomalies, and 2 for missing roots or malformed events.
- `omp-plugin/scripts/workflow_stack.py` validates stack identifiers, steps, lanes, resources, breaker limits, result shape, and breaker-state shape; `record` writes breaker state only for admitted runs, while an open breaker can return exit 3 without changing state.
- `omp-plugin/scripts/workpool_plan.py` requires pool sizes from 1 to 32, schedules at most one unit per tool in a wave, parks unbound units outside assignments, returns exit 1 when any unit is parked, and makes `plan_pool()` itself write nothing.

## Connections

- `omp-plugin/scripts/workbook_sync.py` imports sibling `fsio`, dynamically loads sibling `suite_route`, reads `registry/tools.json`, and reads `docs/workbook-routing.md`.
- `omp-plugin/scripts/workbook_verifier.py` loads sibling `verdict_gate.py` at import time and delegates workbook derivation and verdict creation, recording, and completion to that module.
- `omp-plugin/scripts/workflow_forensics.py` reads `.planning/ROADMAP.md`, `.planning/STATE.md`, phase directories under `.planning/phases/`, and an optional JSON events file.
- `omp-plugin/scripts/workflow_stack.py` loads sibling `tool_registry.py` and `superpowers_overlay.py`, reads stack JSON under `omp-plugin/stacks`, reads `omp-plugin/registry/tools.json`, and stores breaker state under `.gsd/workflow-stacks`.
- `omp-plugin/scripts/workpool_plan.py` loads sibling `fanout_dispatch.py`, uses its assignment validation, registry handling, binding resolution, and workbook selection, and reads `registry/swarm-roles.json` by default.

## Review notes

- Check changes to marker detection in `omp-plugin/scripts/workbook_sync.py` against mid-file markers, trailing whitespace, unchanged-file detection, symlink checks, and path containment.
- Check changes in `omp-plugin/scripts/workbook_verifier.py` for gate-module identity, pre-check validation before any check runs, collection of all check failures, and non-mutation of caller records.
- Check changes in `omp-plugin/scripts/workflow_forensics.py` for artifact-suffix pairing, phase-number extraction, duplicate and missing event sequences, and deterministic anomaly ordering.
- Check changes in `omp-plugin/scripts/workflow_stack.py` for duplicate tools across steps and lanes, resource kind/path matching, repository containment, explicit timestamp handling, breaker transitions, and incomplete or non-prefix run results.
- Check changes in `omp-plugin/scripts/workpool_plan.py` for wave deferral, worker-affinity selection, parked-unit exclusion, plan determinism, pool-id derivation, and atomic persistence.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/workbook_sync.py`
- `omp-plugin/scripts/workbook_verifier.py`
- `omp-plugin/scripts/workflow_forensics.py`
- `omp-plugin/scripts/workflow_stack.py`
- `omp-plugin/scripts/workpool_plan.py`
