<!-- openwiki:v1 {"module":"omp-plugin/scripts (21/21)","sourcesHash":"27342b0ff27823b6ea97cb1a5a366d46939c66f9e56b73e01c4a80fe5b070058","sourceSha":"706b6fcbaddc26b22d698b16273c442eb256f662","sources":["omp-plugin/scripts/workflow_stack.py","omp-plugin/scripts/workpool_plan.py"]} -->
# omp-plugin/scripts (21/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides two deterministic planners: workflow-stack composition with circuit-breaker state, and workpool scheduling of assignment units across concurrent workers.

## Interface

- `omp-plugin/scripts/workflow_stack.py` exports `StackError`, `STACKS_REL`, `REGISTRY_REL`, `STATE_REL`, `validate_stack`, `load_stacks`, `build_plan`, `plan_stack`, `parse_time`, `format_time`, `initial_state`, `breaker_path`, `validate_breaker_state`, `load_breaker`, `save_breaker`, `check_breaker`, `validate_results`, `apply_results`, `self_test`, and `main`. Its CLI provides `validate`, `list`, `plan`, `check`, `record`, `state`, and `--self-test`; `main` dispatches to `load_stacks`, `plan_stack`, `load_breaker`, `check_breaker`, `validate_results`, `apply_results`, and `save_breaker`.
- `omp-plugin/scripts/workpool_plan.py` exports `PoolError`, `validate_roles`, `load_roles`, `plan_pool`, `pool_dir`, `persist`, `self_test`, and `main`. Its CLI provides `plan --assignment FILE|-` with `--pool-size`, `--repo`, `--registry`, `--roles`, and `--persist`, plus `--self-test`; `main` calls `plan_pool` and optionally `persist`.

## Contracts

- `omp-plugin/scripts/workflow_stack.py` requires stack `schema_version` 1, kebab-case `id` matching the file stem and at most 64 characters, bounded non-empty `title`/`goal`/`when`, 1–12 steps, no duplicate tool across steps and lanes, 1–9 lanes per step, and tools declaring a verification leg whose playbooks resolve under the repo. Breaker `failure_threshold` must be an integer 1–20 and `cooldown_seconds` an integer 0–604800, with booleans rejected as integers. Resources are capped at 20, must use safe repo-relative paths without `.` or `..` segments, must resolve to files under the repo, must not duplicate, and kind must match path patterns for `gsd-workflow`, `pstack-playbook`, `cursor-skill`, or `superpowers-skill`.
- Breaker helpers use strict `YYYY-MM-DDTHH:MM:SSZ` timestamps via `parse_time`. `check_breaker` allows closed breakers, refuses open breakers before `opened_at + cooldown_seconds` with a `retry_at`, and treats open-after-cooldown or `half_open` as a probe. `apply_results` closes and resets failures on pass, increments failures on fail, opens at threshold or on probe failure, and returns unchanged state with `admitted: False` when refused. `validate_results` accepts either all steps passing in order or a prefix ending in the sole `ok: false`; other shapes raise `StackError`. CLI exit codes are 0 for success, 1 for invalid/unknown, 2 for usage, and 3 for breaker refusal in `check`/`record`; JSON results go to stdout and error JSON to stderr.
- `omp-plugin/scripts/workpool_plan.py` requires `pool_size` to be an integer 1–32. `_schedule` puts at most `pool_size` units and at most one unit per tool in each wave; same-tool or pool-full units are deferred with `defer_reason`, while non-`bound` bindings remain parked with `wave` unset and no assignment entry. `_assign_workers` chooses among free workers by workbook overlap, then lower load, then lower worker index via the `max` key. `validate_roles` requires roles `schema_version` 1, `default_agent` equal to `task`, known registry tools, and agents in `ROSTER` or `task`.

## Connections

- `omp-plugin/scripts/workflow_stack.py` inserts its script directory into `sys.path`, imports sibling `fsio`, dynamically loads sibling `tool_registry.py` and `superpowers_overlay.py` by file location, reads stack JSON from `omp-plugin/stacks` by default, reads the registry from `omp-plugin/registry/tools.json` by default, and stores breaker state under `.gsd/workflow-stacks/<​id>/breaker.json`. `save_breaker` delegates writes to `fsio.atomic_write`; `record` holds `fsio.locked` on `breaker.lock` across load, apply, and save.
- `omp-plugin/scripts/workpool_plan.py` imports sibling `fsio`, dynamically loads `fanout_dispatch.py`, reuses `fanout.tool_registry`, calls `fanout.validate_assignment`, `fanout.resolve_binding`, and `fanout.unit_workbooks`, and reads swarm roles from `omp-plugin/registry/swarm-roles.json` by default. `persist` writes under `.gsd/_pool/<​pool_id>/` using `fsio.atomic_write_json`.

## Review notes

- Check that any change to validation preserves unknown-key rejection, boolean-versus-integer handling, duplicate detection across steps and lanes, path containment after resolution, and symlink refusal for breaker paths in `_contained_path`.
- Check that breaker transitions keep `trips`, `closes`, `consecutive_failures`, `opened_at`, `last_run_at`, and `last_outcome` consistent for closed, open, and probe cases, and that refused `record` runs write nothing.
- Check that `plan_pool` remains write-free, `pool_id` remains a SHA-256-derived `pool-<​12 hex>` of goal, pool size, and units, reruns remain byte-identical in `self_test`, and `persist` rejects symlinked `.gsd`, `_pool`, or pool directories.
- Check that worker affinity changes preserve input order, one-tool-per-wave scheduling, parked-unit exclusion from assignments, and exit code 1 when any unit is parked.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/workflow_stack.py`
- `omp-plugin/scripts/workpool_plan.py`
