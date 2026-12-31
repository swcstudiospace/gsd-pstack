<!-- openwiki:v1 {"module":"omp-plugin/scripts (20/20)","sourcesHash":"a8a36aa5f599d793a4c956311af56da28af3813f2c44a790ea5f2ac19484279d","sourceSha":"7b08c4dca930646e9932f59bfde146d7004d543e","sources":["omp-plugin/scripts/workpool_plan.py"]} -->
# omp-plugin/scripts (20/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module turns a fan-out assignment into a deterministic, wave-scheduled pool plan for concurrent subagents in `omp-plugin/scripts/workpool_plan.py`.

## Interface

- `plan_pool(repo, registry, assignment, pool_size=10, roles=None)` returns `(exit_code, payload)`. It is called by `main()` and by `self_test()`. The payload contains `pool_id`, `goal`, `pool_size`, `registry_tools`, `units`, `waves`, `workers`, `shared_workbooks`, `assignments`, `bound`, `parked`, and `would_persist`.
- `persist(repo, payload)` writes the plan under `pool_dir(repo, pool_id)` and returns that directory. It is called by `main()` only when `--persist` is set, and by `self_test()`.
- `validate_roles(roles, tool_names)` returns the `tools` mapping from a roles document. `load_roles(path, tool_names)` reads a JSON file and passes it to `validate_roles`. Both are used by `main()` before planning.
- `pool_dir(repo, pool_id)` returns `repo/.gsd/_pool/<​pool_id>`.
- `self_test()` builds a four-tool fixture registry and exercises `plan_pool` and `persist` end to end.
- Constants `POOL_DEFAULT = 10`, `POOL_MAX = 32`, `POOL_SUBDIR`, `DEFAULT_ROLES`, `ROLES_SCHEMA_VERSION = 1`, `GENERIC_AGENT = "task"`, and the 30-entry `ROSTER` (`a01-orchestrator` through `a30-custody-compliance`) are module-level.
- `PoolError` signals usage-class failures. The CLI is `workpool_plan.py plan --assignment FILE|- [--pool-size N] [--repo DIR] [--registry PATH] [--roles PATH] [--persist]` and `workpool_plan.py --self-test`. Exit code 0 means every unit bound, 1 means some unit parked, 2 means usage/IO error.

## Contracts

- `_check_pool_size` rejects non-`int`, `bool`, and values outside `1..32` with `PoolError`.
- `validate_roles` rejects non-`dict` input, unknown top-level keys, `schema_version` not equal to `1` (or a `bool`), `default_agent` not equal to `"task"`, non-`dict` `tools`, tools not in `tool_names`, and agent values not in `ROSTER | {"task"}`.
- Only units whose binding `status` is `"bound"` receive workbooks, an `agent`, a wave, a worker, and an entry in `assignments`. Unbound units keep `workbooks=[]`, `wave=None`, `worker=None`, `agent=None` in the unit row.
- `_schedule` places at most `pool_size` units per wave, at most one unit per `tool` per wave, preserves input order, and sets `defer_reason` on deferred units to `same-tool` or `pool-full` prefixed text naming the later wave.
- `_assign_workers` assigns each unit in a wave a distinct worker number in `1..pool_size`, preferring by workbook overlap with that worker's earlier units, then lower cumulative load, then lower worker index. It sets `affinity` from whether the chosen worker had seen the unit's workbooks before.
- `pool_id` is `pool-` plus the first 12 hex characters of SHA-256 over a JSON serialization of `{goal, pool_size, units}`.
- `plan_pool` itself performs no writes. `persist` refuses to write when `repo/.gsd`, `repo/.gsd/_pool`, or the pool directory is a symlink, and writes each `wave-<​n>.assignment.json` before `plan.json` using mode `0o600`; the stored plan has `would_persist=True` while the returned in-memory payload keeps `False` unless `main()` overwrites it after persisting.
- `main` catches `OSError`, `ValueError`, `PoolError`, and `fanout.FanoutError`, prints a JSON `{"error": ...}` object to stderr, and returns 2. Missing/`--self-test`-less invocation without `plan` prints usage and returns 2.

## Connections

- `fsio` (sibling import) provides `atomic_write_json`, used only by `persist`.
- `_load_sibling` loads `fanout_dispatch` from the same directory at import time; `tool_registry` is taken from `fanout.tool_registry`. `plan_pool` relies on `fanout.validate_assignment`, `fanout.resolve_binding`, and `fanout.unit_workbooks`, and `main` uses `fanout.load_registry`, `fanout.DEFAULT_REGISTRY`, and `fanout.FanoutError`.
- The default roles path resolves to `registry/swarm-roles.json` relative to the parent of the script directory.
- Standard library only apart from siblings: `argparse`, `hashlib`, `importlib.util`, `json`, `tempfile` (self-test), `pathlib`, `typing`.

## Review notes

- Check changes to `fanout.validate_assignment`, `resolve_binding`, or `unit_workbooks` shapes, and to the `registry["tools"]` length assumption in `_summarise`, since `plan_pool` indexes binding and unit fields directly.
- Verify the one-unit-per-tool-per-wave invariant and the `pool_size` cap hold if `_schedule` is touched, and that deferred units retain a `defer_reason`.
- Verify worker tie-breaking in `_assign_workers` stays deterministic and that workers never repeat within a wave.
- Check `persist` still validates all three path components for symlinks and writes wave files before `plan.json`.
- Keep `ROSTER`, `GENERIC_AGENT`, and `ROLES_SCHEMA_VERSION` in sync with the external roles document shape, and keep `self_test` assertions aligned with wave, worker-affinity, shared-workbook, and idempotent-persist expectations.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/workpool_plan.py`
