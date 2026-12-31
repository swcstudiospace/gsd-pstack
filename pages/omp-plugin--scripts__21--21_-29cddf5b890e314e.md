<!-- openwiki:v1 {"module":"omp-plugin/scripts (21/21)","sourcesHash":"f3a8830b2f1acaece7340975a22a816db2dc0568ce54d4210567cae6eaad2740","sourceSha":"502a7581be5126627e113c8a7df34fd27d8b773d","sources":["omp-plugin/scripts/workbook_verifier.py","omp-plugin/scripts/workbook_versions.py","omp-plugin/scripts/workflow_forensics.py","omp-plugin/scripts/workflow_stack.py","omp-plugin/scripts/workpool_plan.py"]} -->
# omp-plugin/scripts (21/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone scripts for verifying workbooks, versioning them through canary rollout, auditing planning trees, composing workflow stacks behind circuit breakers, and planning concurrent work pools.

## Interface

- `omp-plugin/scripts/workbook_verifier.py` exports `WorkbookError`, `VerdictError`, `DEFAULT_REGISTRY`, `DEFAULT_REPO_ROOT`, `discover_workbooks`, `resolve_workbook_path`, `run_workbook_checks`, `verify_and_complete`, `self_test`, and `main`. Its CLI offers `discover ENTRY` and `--self-test`; `verify_and_complete` is the in-process entry point chaining discovery-independent checks into a verdict.
- `omp-plugin/scripts/workbook_versions.py` exports `VersionError`, `WorkbookVersions`, `exercise`, `self_test`, and `main`. `WorkbookVersions` exposes `register`, `promote_canary`, `promote_stable`, `rollback`, `status`, `promotion_log`, and `resolve`; its CLI offers `--self-test` and `--exercise [--store]`.
- `omp-plugin/scripts/workflow_forensics.py` defines `ForensicsError`, `parse_events`, `check_root`, and `main`, plus the closed `CODES` tuple. Its CLI takes `--root`, optional `--events-file`, and `--self-test`, printing `{anomalies, diagnosis}` JSON.
- `omp-plugin/scripts/workflow_stack.py` exports `StackError`, path constants, `validate_stack`, `load_stacks`, `build_plan`, `plan_stack`, breaker functions `parse_time`, `format_time`, `initial_state`, `breaker_path`, `validate_breaker_state`, `load_breaker`, `save_breaker`, `check_breaker`, `validate_results`, `apply_results`, `self_test`, and `main`. Its CLI offers `validate`, `list`, `plan`, `check`, `record`, and `state`.
- `omp-plugin/scripts/workpool_plan.py` defines `PoolError`, `validate_roles`, `load_roles`, `plan_pool`, `pool_dir`, `persist`, `self_test`, and `main`. Its CLI offers `plan --assignment FILE|-` with `--pool-size`, `--repo`, `--registry`, `--roles`, and `--persist`.

## Contracts

- `omp-plugin/scripts/workbook_verifier.py`: workbook lists and check lists must be non-empty with non-empty string names and callables; a missing evidence file raises `WorkbookError` before any check runs; every check runs even after failures, and a raising callable counts as a failed check recorded by name; `resolve_workbook_path` strips `#fragment`, resolves relative ids under the repo root, and raises naming the missing path.
- `omp-plugin/scripts/workbook_versions.py`: names must match `^[a-z0-9][a-z0-9_-]{0,40}$`; duplicate content digests, promoting the stable version as canary, fractions outside `(0, 1]`, promoting with no canary, and rollback with fewer than two history entries each raise `VersionError`; store loading rejects wrong `store_version`, dangling stable/canary/history references, a `next` counter that would overwrite a version, malformed version metadata, and non-sequential promotion-log `seq` values.
- `omp-plugin/scripts/workflow_forensics.py`: anomaly codes are limited to `event_gap`, `orphan_artifact`, `plan_without_summary`, and `stale_state`, sorted by code/path/detail; `diagnosis` is always `[]`; malformed events payloads raise `ForensicsError`; exit codes are 0 (clean), 1 (anomalies), 2 (usage, missing root, or malformed events).
- `omp-plugin/scripts/workflow_stack.py`: stack ids are kebab-case matching the file stem; steps are 1..12 distinct registered tools each declaring a verification leg, with lanes 1..9 distinct tools owning a `/playbooks/` workbook; resource paths must be safe repo-relative paths matching their kind and resolving to files under the repo; breaker thresholds are 1..20 and cooldowns 0..604800, with booleans rejected as integers; run results must be either all steps passing or a prefix ending in one failure; an open breaker within cooldown returns an unadmitted verdict with unchanged state.
- `omp-plugin/scripts/workpool_plan.py`: `pool_size` must be an integer 1..32; each wave holds at most `pool_size` units and at most one unit per tool, deferring same-tool units to later waves; parked units carry their reason and never appear in wave assignments; `persist` refuses symlinked `.gsd`, `_pool`, or pool directories.

## Connections

- `omp-plugin/scripts/workbook_verifier.py` loads the sibling `verdict_gate.py` by path at import, re-exporting its `VerdictError`, and calls its `entry_workbooks`, `make_verdict`, `record_verdict`, and `complete`; the default registry is `registry/tools.json` relative to the parent directory.
- `omp-plugin/scripts/workbook_versions.py` depends only on the standard library, using `fcntl.flock` on a sibling `.lock` file when available, and persists one JSON store written via a temporary file and atomic replace.
- `omp-plugin/scripts/workflow_stack.py` imports sibling `fsio`, lazily loads `tool_registry.py` and `superpowers_overlay.py` by path, reads stacks from `omp-plugin/stacks` and the registry from `omp-plugin/registry/tools.json`, and writes breaker state under `.gsd/workflow-stacks/<​id>/breaker.json` while holding a `breaker.lock`.
- `omp-plugin/scripts/workpool_plan.py` imports sibling `fsio`, loads `fanout_dispatch` (and its `tool_registry`) by path, validates roles against `registry/swarm-roles.json`, and with `--persist` writes `.gsd/_pool/<​pool_id>/plan.json` plus one assignment file per wave.

## Review notes

- Check that validation in `omp-plugin/scripts/workbook_verifier.py` still precedes check execution, and that new gate calls go through `_gate_fn` so a missing callable fails as `WorkbookError`.
- Check that `omp-plugin/scripts/workbook_versions.py` mutations still reload under the lock before mutating and saving, since reads and writes both reload from disk.
- Check that `omp-plugin/scripts/workflow_forensics.py` keeps the anomaly code set closed and `diagnosis` empty, and that new artifact suffixes are added to both the known-suffix and stem-kind logic consistently.
- Check that `omp-plugin/scripts/workflow_stack.py` keeps breaker admission purely time-explicit in `check_breaker`/`apply_results`, that `record` persists only admitted verdicts under the lock, and that exit code 3 is preserved for breaker refusals.
- Check that `omp-plugin/scripts/workpool_plan.py` scheduling stays deterministic in input order, worker affinity still prefers prior workbook overlap then least load then lowest index, and `pool_id` remains a hash of goal, pool size, and units only.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/workbook_verifier.py`
- `omp-plugin/scripts/workbook_versions.py`
- `omp-plugin/scripts/workflow_forensics.py`
- `omp-plugin/scripts/workflow_stack.py`
- `omp-plugin/scripts/workpool_plan.py`
