<!-- openwiki:v1 {"module":"omp-plugin/scripts (16/16)","sourcesHash":"a225543698a5190be58c93cf9736775605bb6ae7d6427f1e61042bb71da111f0","sourceSha":"8932b56c47c36fa0f63fed041ec7418d544af812","sources":["omp-plugin/scripts/workbook_sync.py","omp-plugin/scripts/workbook_verifier.py","omp-plugin/scripts/workflow_forensics.py","omp-plugin/scripts/workflow_stack.py","omp-plugin/scripts/workpool_plan.py"]} -->
# omp-plugin/scripts (16/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides command-line and library utilities for choosing and verifying workbooks, auditing planning trees, validating and executing workflow stacks, and scheduling concurrent workpools.

## Interface

- `omp-plugin/scripts/workbook_sync.py` exports `resolve`, `sync`, `locate_context`, `find_block`, `apply_block`, `render_block`, `load_registry`, `known_workbooks`, and `entry_workbook`; its CLI accepts `--root`, `--phase`, `--workbook`, `--prompt`, `--registry`, and `--self-test`, prints JSON to stdout, and writes errors as JSON to stderr.
- `omp-plugin/scripts/workbook_verifier.py` exports `discover_workbooks`, `resolve_workbook_path`, `run_workbook_checks`, `verify_and_complete`, `WorkbookError`, and re-exported `VerdictError`; its CLI provides `discover ENTRY` and `--self-test`.
- `omp-plugin/scripts/workflow_forensics.py` exports `check_root` and `parse_events`; its CLI accepts `--root`, `--events-file`, and `--self-test` and prints `{anomalies, diagnosis}` JSON.
- `omp-plugin/scripts/workflow_stack.py` exports `validate_stack`, `load_stacks`, `build_plan`, `plan_stack`, `load_breaker`, `save_breaker`, `check_breaker`, `validate_results`, and `apply_results`; its CLI provides `validate`, `list`, `plan`, `check`, `record`, and `state`.
- `omp-plugin/scripts/workpool_plan.py` exports `validate_roles`, `load_roles`, `plan_pool`, `pool_dir`, and `persist`; its CLI provides `plan --assignment FILE|-` with `--pool-size`, `--repo`, `--registry`, `--roles`, and `--persist`.

## Contracts

- `omp-plugin/scripts/workbook_sync.py` accepts workbook names matching `^[a-z0-9][a-z0-9_-]{0,40}$`, recognises a workbook block only as the trailing begin/end pair, preserves bytes outside it, and skips writing when unchanged. It refuses symlinked or escaping planning paths and oversized `CONTEXT.md` files. Exit codes are `0` success, `1` missing phase, `2` usage/path errors, and `3` degraded resolution with `chosen: none` recorded.
- `omp-plugin/scripts/workbook_verifier.py` requires non-empty workbook lists, workbook ids, check lists, and an existing evidence file before running checks. Every check runs even after failures or exceptions; failures produce a `fail` verdict through the gate. `WorkbookError` covers discovery, resolution, and input validation, while `VerdictError` from the gate propagates from `verify_and_complete`.
- `omp-plugin/scripts/workflow_forensics.py` emits only `event_gap`, `orphan_artifact`, `plan_without_summary`, and `stale_state`, sorted by code, path, and detail, with `diagnosis` always `[]`. Exit codes are `0` for no anomalies, `1` when anomalies exist, and `2` for missing roots or malformed events.
- `omp-plugin/scripts/workflow_stack.py` enforces stack, step, lane, resource, breaker, result, and timestamp limits, including duplicate-tool and duplicate-resource rejection. Breaker `record` accepts only complete passing runs or prefixes ending in the first failure; an open breaker refuses admission until cooldown expiry, then treats the next run as a probe. Command-specific exit codes include `3` for breaker refusal.
- `omp-plugin/scripts/workpool_plan.py` requires pool sizes from `1` to `32`, schedules at most one unit per tool per wave, defers same-tool units, excludes parked units from wave assignments, and derives `pool_id` from a hash of goal, pool size, and units.

## Connections

- `omp-plugin/scripts/workbook_sync.py` imports sibling `fsio`, dynamically loads sibling `suite_route`, and reads `registry/tools.json` and `docs/workbook-routing.md` under the plugin directory.
- `omp-plugin/scripts/workbook_verifier.py` loads sibling `verdict_gate.py` by path and reuses an already-loaded module for the same file when it provides the required callables.
- `omp-plugin/scripts/workflow_stack.py` loads sibling `tool_registry.py` and `superpowers_overlay.py`, uses sibling `fsio` for locking and atomic writes, and reads stack JSON, registry JSON, and breaker state from repository-relative locations.
- `omp-plugin/scripts/workpool_plan.py` loads sibling `fanout_dispatch.py`, which supplies assignment validation, tool selection, registry access, and workbook binding; it also uses sibling `fsio` when persisting.
- `omp-plugin/scripts/workflow_forensics.py` reads only the supplied `.planning/` tree and optional events file using the standard library.

## Review notes

- Check changes to name, phase, stack-id, timestamp, and path regexes against every CLI parser and validator that duplicates them.
- Check symlink, containment, size-limit, and atomic-write handling in any change touching `CONTEXT.md`, breaker state, or pool persistence.
- Check that deterministic ordering, byte-identical rewrites, sorted JSON, and exit-code mapping remain intact.
- Check that verifier checks still all run after failures, evidence validation still precedes execution, and gate errors retain their original exception type.
- Check stack lane validation, breaker probe transitions, result-prefix validation, and workpool wave/worker assignment when scheduling rules change.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/workbook_sync.py`
- `omp-plugin/scripts/workbook_verifier.py`
- `omp-plugin/scripts/workflow_forensics.py`
- `omp-plugin/scripts/workflow_stack.py`
- `omp-plugin/scripts/workpool_plan.py`
