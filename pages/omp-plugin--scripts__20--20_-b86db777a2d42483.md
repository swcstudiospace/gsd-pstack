<!-- openwiki:v1 {"module":"omp-plugin/scripts (20/20)","sourcesHash":"9f69947daea5bbedd18b5323899f6dbff56bf3a46aa56aeb7d80916512fe7044","sourceSha":"98373bf26cb65e0858572b3e96e4ff5752a9286c","sources":["omp-plugin/scripts/workbook_sync.py","omp-plugin/scripts/workbook_verifier.py","omp-plugin/scripts/workflow_forensics.py","omp-plugin/scripts/workflow_stack.py","omp-plugin/scripts/workpool_plan.py"]} -->
# omp-plugin/scripts (20/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides scripts for selecting and verifying workbooks, auditing planning trees, managing workflow stacks with circuit breakers, and planning concurrent workpools.

## Interface

- `omp-plugin/scripts/workbook_sync.py` exposes `sync`, `resolve`, `find_block`, `strip_block`, `render_block`, `apply_block`, `locate_context`, `read_context`, `write_atomic`, `load_registry`, `known_workbooks`, and `entry_workbook`; its `main` CLI accepts `--root`, `--phase`, `--workbook`, `--prompt`, `--registry`, and `--self-test`, and is invoked as a script.
- `omp-plugin/scripts/workbook_verifier.py` exports `WorkbookError`, `VerdictError`, `discover_workbooks`, `resolve_workbook_path`, `run_workbook_checks`, `verify_and_complete`, `self_test`, and `main` via `__all__`; its CLI provides `discover` and `--self-test`.
- `omp-plugin/scripts/workflow_forensics.py` exposes `check_root`, `parse_events`, `ForensicsError`, and `main`; its CLI accepts `--root`, `--events-file`, and `--self-test`.
- `omp-plugin/scripts/workflow_stack.py` exports `validate_stack`, `load_stacks`, `build_plan`, `plan_stack`, `parse_time`, `format_time`, `initial_state`, `breaker_path`, `validate_breaker_state`, `load_breaker`, `save_breaker`, `check_breaker`, `validate_results`, `apply_results`, `self_test`, and `main` via `__all__`; its CLI provides `validate`, `list`, `plan`, `check`, `record`, and `state`.
- `omp-plugin/scripts/workpool_plan.py` exposes `plan_pool`, `validate_roles`, `load_roles`, `persist`, `pool_dir`, `self_test`, and `main`; its CLI provides `plan` and `--self-test`.

## Contracts

- `omp-plugin/scripts/workbook_sync.py` validates workbook names against `NAME_RE` and phase arguments against `PHASE_ARG_RE`, refuses symlinked or escaping `.planning` paths, treats only a trailing begin/end pair as an existing block, preserves all other bytes, delegates writing to `fsio.atomic_write`, skips writing when bytes are unchanged, caps `CONTEXT.md` at 8 MiB and routing text at 20,000 characters, and maps outcomes to exit codes 0, 1, 2, and 3 as encoded in `main` and `sync`.
- `omp-plugin/scripts/workbook_verifier.py` raises `WorkbookError` for empty or invalid workbook lists, workbook ids, check lists, and missing evidence or workbook paths; `run_workbook_checks` validates inputs before running checks, runs every check, records exceptions as failures, and passes the collected names to the gate's `make_verdict`.
- `omp-plugin/scripts/workflow_forensics.py` returns anomalies sorted by code, path, and detail with `diagnosis` always `[]`, uses the closed code set in `CODES`, raises `ForensicsError` for malformed events payloads, and maps no anomalies, anomalies, and usage or malformed input to exit codes 0, 1, and 2.
- `omp-plugin/scripts/workflow_stack.py` enforces stack id, key, length, step, lane, breaker, and resource limits in `validate_stack`, requires resources and playbooks to resolve under the repo, validates breaker state shape in `validate_breaker_state`, accepts only complete passing runs or fail-fast prefixes in `validate_results`, and implements closed/open/half-open transitions in `check_breaker` and `apply_results`.
- `omp-plugin/scripts/workpool_plan.py` requires `pool_size` between 1 and 32, schedules at most one unit per tool per wave, excludes parked units from wave assignments, derives `pool_id` from a SHA-256 hash of goal, pool size, and units, and refuses to persist through symlinked `.gsd` path components.

## Connections

- `omp-plugin/scripts/workbook_sync.py` imports sibling `fsio`, lazily imports `suite_route.route_with_selection`, and reads `registry/tools.json` and `docs/workbook-routing.md` by default.
- `omp-plugin/scripts/workbook_verifier.py` loads sibling `verdict_gate.py` by path at import time, reusing an already-loaded module for the same file when it provides `make_verdict`, `record_verdict`, and `complete`, and reads `registry/tools.json` by default.
- `omp-plugin/scripts/workflow_forensics.py` reads `ROADMAP.md`, `STATE.md`, phase directories, and an optional JSON events file under the supplied root.
- `omp-plugin/scripts/workflow_stack.py` imports sibling `fsio`, lazily loads `tool_registry.py` and `superpowers_overlay.py`, and reads stack JSON from `omp-plugin/stacks`, the registry at `omp-plugin/registry/tools.json`, and breaker state under `.gsd/workflow-stacks`.
- `omp-plugin/scripts/workpool_plan.py` imports sibling `fsio`, loads `fanout_dispatch` and through it `tool_registry`, and reads the registry and `registry/swarm-roles.json` by default.

## Review notes

- Check exit-code changes against each CLI's mapping, JSON output shape, and stderr handling.
- Check path, symlink, and size-limit handling in workbook sync, stack resources, breaker state, and pool persistence.
- Check marker-block edge cases and byte preservation in `omp-plugin/scripts/workbook_sync.py`, including hostile marker text and idempotent rewrites.
- Check that verifier validation still occurs before checks run and that gate module identity handling remains consistent.
- Check deterministic ordering in forensics output, stack loading and planning, breaker timestamps, and workpool wave and worker assignment.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/workbook_sync.py`
- `omp-plugin/scripts/workbook_verifier.py`
- `omp-plugin/scripts/workflow_forensics.py`
- `omp-plugin/scripts/workflow_stack.py`
- `omp-plugin/scripts/workpool_plan.py`
