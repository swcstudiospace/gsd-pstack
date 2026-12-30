<!-- openwiki:v1 {"module":"omp-plugin/scripts (19/19)","sourcesHash":"9f69947daea5bbedd18b5323899f6dbff56bf3a46aa56aeb7d80916512fe7044","sourceSha":"3608f77ebe407c65effe45a58608131cb5a4d829","sources":["omp-plugin/scripts/workbook_sync.py","omp-plugin/scripts/workbook_verifier.py","omp-plugin/scripts/workflow_forensics.py","omp-plugin/scripts/workflow_stack.py","omp-plugin/scripts/workpool_plan.py"]} -->
# omp-plugin/scripts (19/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python scripts for workbook selection and verification, workflow forensics, workflow-stack circuit breaking, and autonomous workpool planning.

## Interface

- `omp-plugin/scripts/workbook_sync.py` exposes `sync`, `resolve`, `locate_context`, `find_block`, `strip_block`, `render_block`, `apply_block`, and CLI `main` with `--root`, `--phase`, `--workbook`, `--prompt`, `--registry`, and `--self-test`; `main` prints JSON payloads to stdout and JSON errors to stderr.
- `omp-plugin/scripts/workbook_verifier.py` exports `WorkbookError`, `VerdictError`, `discover_workbooks`, `resolve_workbook_path`, `run_workbook_checks`, `verify_and_complete`, `self_test`, and `main`; its CLI only supports `discover` and `--self-test`, because checks are in-process callables.
- `omp-plugin/scripts/workflow_forensics.py` exposes `check_root`, `parse_events`, and `main` with `--root`, `--events-file`, and `--self-test`; it prints `{anomalies, diagnosis}` JSON.
- `omp-plugin/scripts/workflow_stack.py` exports `validate_stack`, `load_stacks`, `build_plan`, `plan_stack`, `parse_time`, `format_time`, `initial_state`, `breaker_path`, `validate_breaker_state`, `load_breaker`, `save_breaker`, `check_breaker`, `validate_results`, `apply_results`, and CLI subcommands `validate`, `list`, `plan`, `check`, `record`, and `state`.
- `omp-plugin/scripts/workpool_plan.py` exposes `validate_roles`, `load_roles`, `plan_pool`, `pool_dir`, `persist`, and CLI `plan` with `--assignment`, `--pool-size`, `--repo`, `--registry`, `--roles`, and `--persist`.

## Contracts

- In `omp-plugin/scripts/workbook_sync.py`, explicit workbook names must match `^[a-z0-9][a-z0-9_-]{0,40}$`; unknown or unverifiable names and unavailable registry/router resolve to `chosen: none` with exit 3 and still write the block, while usage, symlink, and path-escape refusals exit 2 and missing phase directories exit 1. Only a trailing begin/end block satisfying `find_block` is replaced; other bytes are preserved, unchanged content is not rewritten, and writes go through atomic replacement.
- In `omp-plugin/scripts/workbook_verifier.py`, workbook ids and check lists must be non-empty and well-formed, evidence must be an existing file before any check runs, every check runs even after failures, and raised exceptions count as failures; `verify_and_complete` propagates `VerdictError` from the gate.
- In `omp-plugin/scripts/workflow_forensics.py`, anomaly codes are the closed sorted set `event_gap`, `orphan_artifact`, `plan_without_summary`, and `stale_state`; `diagnosis` is always `[]`, output is sorted, malformed events or missing roots exit 2, anomalies exit 1, and a clean tree exits 0.
- In `omp-plugin/scripts/workflow_stack.py`, stack ids, step counts, text lengths, breaker ranges, lane limits, duplicate tools, resource kinds/paths, and breaker-state fields are validated; result steps must be a complete passing run or a prefix ending in one failure. An open breaker refuses admission with exit 3 until cooldown, after which a probe pass closes or a probe failure reopens it.
- In `omp-plugin/scripts/workpool_plan.py`, pool size must be 1..32, each wave has at most `pool_size` units and one unit per tool, deferred same-tool units move to later waves, parked units receive no wave or assignment, and `plan_pool` returns exit 1 when any unit is parked.

## Connections

- `omp-plugin/scripts/workbook_sync.py` depends on sibling `fsio` and lazily imports sibling `suite_route`; it reads `registry/tools.json` and `docs/workbook-routing.md` under the plugin directory by default.
- `omp-plugin/scripts/workbook_verifier.py` loads sibling `verdict_gate.py` by path at import time, reusing an already-loaded module for the same file when its required callables exist, and reads `registry/tools.json` by default.
- `omp-plugin/scripts/workflow_stack.py` depends on `fsio`, lazily loads `tool_registry.py` and `superpowers_overlay.py`, reads stacks from `omp-plugin/stacks`, the registry from `omp-plugin/registry/tools.json`, and breaker state under `.gsd/workflow-stacks`.
- `omp-plugin/scripts/workpool_plan.py` depends on `fsio`, loads sibling `fanout_dispatch` (and through it `tool_registry`), and reads `registry/swarm-roles.json` by default.
- `omp-plugin/scripts/workflow_forensics.py` uses only the standard library on the given sources and reads `.planning/ROADMAP.md`, `.planning/STATE.md`, and `phases/*/` files.

## Review notes

- Check exit-code mapping and whether a failure writes, leaves unchanged, or refuses before writing, especially degraded versus usage paths in `omp-plugin/scripts/workbook_sync.py` and breaker admission in `omp-plugin/scripts/workflow_stack.py`.
- Check symlink, realpath containment, size-limit, and atomic-write handling whenever path resolution changes.
- Check determinism: sorted JSON, sorted anomalies/stacks, stable scoring output, byte-identical re-runs, and hash-derived pool ids.
- Check that validation rejects booleans where integers are required, duplicate tools/resources, unknown keys, and malformed timestamps or roles.
- Run each script's `--self-test` after changes, since the fixtures encode trailing-block placement, gate propagation, stale-state detection, breaker transitions, wave deferral, and worker affinity.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/workbook_sync.py`
- `omp-plugin/scripts/workbook_verifier.py`
- `omp-plugin/scripts/workflow_forensics.py`
- `omp-plugin/scripts/workflow_stack.py`
- `omp-plugin/scripts/workpool_plan.py`
