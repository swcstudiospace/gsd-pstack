<!-- openwiki:v1 {"module":"omp-plugin/scripts (18/18)","sourcesHash":"9f69947daea5bbedd18b5323899f6dbff56bf3a46aa56aeb7d80916512fe7044","sourceSha":"92ab8593f92802990a0f45753c3d59662478f9b8","sources":["omp-plugin/scripts/workbook_sync.py","omp-plugin/scripts/workbook_verifier.py","omp-plugin/scripts/workflow_forensics.py","omp-plugin/scripts/workflow_stack.py","omp-plugin/scripts/workpool_plan.py"]} -->
# omp-plugin/scripts (18/18)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase records workbook choices for phases, verifies workbooks through a verdict gate, audits planning trees, composes workflow stacks with circuit breakers, and plans concurrent workpools.

## Interface

- `omp-plugin/scripts/workbook_sync.py`: CLI `--root`, `--phase`, `--workbook`, `--prompt`, `--registry`, `--self-test`; exports `sync`, `resolve`, `locate_context`, `read_context`, `write_atomic`, `load_registry`, `known_workbooks`, `entry_workbook`, `playbook_stem`, `find_block`, `strip_block`, `render_block`, `apply_block`, `Refusal`, `main`. Result JSON to stdout, errors as JSON to stderr.
- `omp-plugin/scripts/workbook_verifier.py`: `__all__` exports `WorkbookError`, `VerdictError`, `DEFAULT_REGISTRY`, `DEFAULT_REPO_ROOT`, `discover_workbooks`, `resolve_workbook_path`, `run_workbook_checks`, `verify_and_complete`, `self_test`, `main`. CLI only exposes `discover ENTRY [--registry] [--repo-root]` and `--self-test`; checks are in-process callables.
- `omp-plugin/scripts/workflow_forensics.py`: exports `check_root`, `parse_events`, `ForensicsError`, `CODES`, `main`. CLI `--root`, `--events-file`, `--self-test`; prints `{anomalies, diagnosis}` JSON.
- `omp-plugin/scripts/workflow_stack.py`: `__all__` exports `StackError`, `STACKS_REL`, `REGISTRY_REL`, `STATE_REL`, `validate_stack`, `load_stacks`, `build_plan`, `plan_stack`, `parse_time`, `format_time`, `initial_state`, `breaker_path`, `validate_breaker_state`, `load_breaker`, `save_breaker`, `check_breaker`, `validate_results`, `apply_results`, `self_test`, `main`. CLI subcommands `validate`, `list`, `plan`, `check`, `record`, `state`, plus `--self-test`.
- `omp-plugin/scripts/workpool_plan.py`: exports `PoolError`, `validate_roles`, `load_roles`, `plan_pool`, `pool_dir`, `persist`, `self_test`, `main`. CLI `plan --assignment FILE|- [--pool-size] [--repo] [--registry] [--roles] [--persist]` and `--self-test`.

## Contracts

- `omp-plugin/scripts/workbook_sync.py`: workbook names must match `^[a-z0-9][a-z0-9_-]{0,40}$`, phase `^[0-9]{1,6}$`, directories `^(\d+)(?:[-_].*)?$`. Only a trailing ``/`end` pair starting a line with no intervening end marker is replaced; other bytes and trailing whitespace are preserved, and unchanged output is not rewritten. `.planning`, `phases`, phase dir, and `CONTEXT.md` symlink or escape cases raise `Refusal`; size limit is 8 MiB, route text truncated to 20000 chars, values rendered via `_clean`. Exits 0 written/unchanged, 1 missing phase, 2 usage/symlink, 3 degraded with `chosen: none` recorded.
- `omp-plugin/scripts/workbook_verifier.py`: missing `verdict_gate.py` or non-callable gate functions raise `WorkbookError` at load. Empty/invalid workbook lists, empty check lists, malformed pairs, and missing evidence raise `WorkbookError` before any check runs. All checks run; exceptions count as failures. Missing workbook path raises `WorkbookError` naming the resolved path. `verify_and_complete` propagates `VerdictError` from the gate.
- `omp-plugin/scripts/workflow_forensics.py`: `diagnosis` is always `[]`; anomaly codes are the closed set `event_gap`, `orphan_artifact`, `plan_without_summary`, `stale_state`, sorted by code/path/detail. Non-list events, non-object events, or non-integer `seq`/`id` raise `ForensicsError` (exit 2). Exits 0 no anomalies, 1 anomalies.
- `omp-plugin/scripts/workflow_stack.py`: stack `id` is kebab-case ≤64 and equals file stem; `steps` 1–12, unique tools including lanes 1–9; `breaker.failure_threshold` 1–20, `cooldown_seconds` 0–604800, booleans rejected as ints; `resources` 0–20, repo-relative, de-duplicated, kind matched to path prefix/suffix and resolving under repo. Breaker state has fixed keys; `open` requires `opened_at`. Results must be all steps passing or a prefix ending in one failure. Exits vary per subcommand, including 3 when breaker refuses.
- `omp-plugin/scripts/workpool_plan.py`: `pool_size` must be int 1–32. Waves hold at most `pool_size` units and one unit per tool. Parked units get no wave, worker, or assignment. `plan_pool` performs no writes; `pool_id` is `pool-` plus 12 hex chars of SHA-256 over goal, pool size, and units.

## Connections

- `omp-plugin/scripts/workbook_sync.py` depends on sibling `fsio`, dynamically on `suite_route.route_with_selection`, `registry/tools.json`, and `docs/workbook-routing.md`.
- `omp-plugin/scripts/workbook_verifier.py` loads sibling `verdict_gate.py` by path, reusing an already-loaded module for the same file, and reads `registry/tools.json`.
- `omp-plugin/scripts/workflow_forensics.py` uses only stdlib and reads `<​root>/.planning/` plus an optional events file.
- `omp-plugin/scripts/workflow_stack.py` depends on `fsio`, `tool_registry.py`, `superpowers_overlay.py`, `omp-plugin/stacks/*.json`, `omp-plugin/registry/tools.json`, and `.gsd/workflow-stacks/<​id>/breaker.json` with a `breaker.lock` flock.
- `omp-plugin/scripts/workpool_plan.py` depends on `fsio`, `fanout_dispatch.py` (and its `tool_registry`), `registry/swarm-roles.json`, and writes `.gsd/_pool/<​pool_id>/` atomically with mode `0o600` when persisting.

## Review notes

- Check exit-code and JSON-shape changes against CLI callers, especially degraded (3), breaker-refused (3), and parked-unit (1) paths.
- In `omp-plugin/scripts/workbook_sync.py`, test `find_block`/`apply_block` with mid-file markers, missing trailing newline, and idempotent re-runs; verify symlink and realpath checks in `locate_context`.
- In `omp-plugin/scripts/workbook_verifier.py`, preserve gate module identity and that validation precedes check execution; confirm callers persist the returned record, as this module writes none.
- In `omp-plugin/scripts/workflow_stack.py`, check `_contained_path`, `_breaker_lock`, and `validate_results` prefix rule together; time handling must stay explicit `YYYY-MM-DDTHH:MM:SSZ` in helpers.
- In `omp-plugin/scripts/workpool_plan.py`, verify scheduling determinism, worker affinity tie-breaking in `_assign_workers`, and that parked units never appear in wave assignments.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/workbook_sync.py`
- `omp-plugin/scripts/workbook_verifier.py`
- `omp-plugin/scripts/workflow_forensics.py`
- `omp-plugin/scripts/workflow_stack.py`
- `omp-plugin/scripts/workpool_plan.py`
