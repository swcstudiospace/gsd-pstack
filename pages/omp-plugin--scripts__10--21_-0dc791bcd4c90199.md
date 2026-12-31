<!-- openwiki:v1 {"module":"omp-plugin/scripts (10/21)","sourcesHash":"13c60c8a5f8005fdbbe7e79c61cb5034ecb7f123db101bfe281fa824cf284910","sourceSha":"502a7581be5126627e113c8a7df34fd27d8b773d","sources":["omp-plugin/scripts/lifecycle_fsm.py","omp-plugin/scripts/lifecycle_next.py","omp-plugin/scripts/loop_wrapper.py","omp-plugin/scripts/manifest.py","omp-plugin/scripts/marketplace_inventory.py","omp-plugin/scripts/memory_bridge.py"]} -->
# omp-plugin/scripts (10/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These scripts provide verified run-lifecycle, planning next-step, bounded-loop, manifest, marketplace-inventory, and memory-merge tooling under `omp-plugin/scripts/`.

## Interface

- `omp-plugin/scripts/lifecycle_fsm.py` exports `STATES`, `TERMINAL`, `TRANSITIONS`, `TABLE_VERSION`, `canonical_table()`, `table_digest()`, `pin_note()`, `check_drift()`, `declared_edges()`, `exercise()`, and CLI `main()` with `digest`, `exercise --out`, and `--self-test`.
- `omp-plugin/scripts/lifecycle_next.py` exports `observe()`, `select()`, `integrity_findings()`, `apply_decision()`, `load_registry_names()`, `exit_code()`, `ApplyRefused`, and CLI `main()` with `--root`, `--phase`, `--subcommand`, `--registry`, `--apply`, `--self-test`.
- `omp-plugin/scripts/loop_wrapper.py` exports `LoopError`, `JudgementCriteriaError`, `run_loop()`, `format_hitl_evidence()`, `DEFAULT_STALL_LIMIT`, and CLI `main()` requiring `--self-test`.
- `omp-plugin/scripts/manifest.py` exports `MANIFEST_SCHEMA`, `KINDS`, `NAME_RE`, `validate_manifest()`, `tool_manifest()`, `workbook_manifest()`, `registry_manifests()`, `manifests_to_json()`, `manifests_from_json()`, and CLI `main()` with `--tool`, `--all`, `--validate`, `--registry`, `--self-test`.
- `omp-plugin/scripts/marketplace_inventory.py` exports `validate_instance()` and `inventory_marketplace()`; CLI `main()` takes `--root` or `--self-test`.
- `omp-plugin/scripts/memory_bridge.py` exports `Source`, `collect_sources()`, `dedupe()`, `build_brief()`, `run_check()`, `build_capsule()`, and CLI `main()` with `--repo`, `--out`, `--capsule`, `--check`, `--self-test`.

## Contracts

- `omp-plugin/scripts/lifecycle_fsm.py`: `TRANSITIONS` defines 15 edges across 7 states; `done`, `blocked`, `failed` have no outgoing edges. `check_drift()` compares `TRANSITIONS`, `TERMINAL`, and state set against `runner`. `exercise()` returns `ok` only if drift is empty, no declared edge is missing, every illegal attempt is refused with byte-identical record, and every exercised run ends terminal. CLI returns 0, 1, or 2.
- `omp-plugin/scripts/lifecycle_next.py`: `select()` is pure over its inputs and validates subcommand then phase, then integrity, blocked, explicit override, then lifecycle table. `integrity_findings()` emits codes in `INTEGRITY_ORDER`. `apply_decision()` dedupes on last record's `input_hash` and `subcommand`, increments `seq`, and appends one JSON line. CLI maps `run`/`noop` to 0, `diagnose`/`await_hitl` to 1, other actions to 2.
- `omp-plugin/scripts/loop_wrapper.py`: `run_loop()` rejects non-callable body/callback, non-int or `<​1` bounds, empty/duplicate/invalid criteria, and any `kind == "judgement"` via `JudgementCriteriaError` before iterating. It returns `complete`, `error`, `escalated_hitl`, or `bound_exhausted`; stall is checked before bound exhaustion on the final iteration.
- `omp-plugin/scripts/manifest.py`: `validate_manifest()` returns path-named defects against `MANIFEST_SCHEMA`; `manifests_from_json()` raises `ValueError` aggregating all defects. `tool_manifest()` fixes two inputs (`repo`, `prompt`) and derives gates from playbooks plus `done_check`.
- `omp-plugin/scripts/marketplace_inventory.py`: `inventory_marketplace()` reports missing/malformed marketplace, schema errors, missing source dirs/manifests, escaping sources, name mismatches, duplicates, and orphans; remote sources skip filesystem checks. CLI returns 1 when `counts.invalid` is non-zero.
- `omp-plugin/scripts/memory_bridge.py`: `build_brief()` raises `FileNotFoundError` if `.planning/STATE.md` or `.planning/ROADMAP.md` is absent and dedupes by full SHA-256, first occurrence wins. `build_capsule()` emits `findings` only when non-empty; dangling cited refs produce `capsule/dangling-ref` and exit 1.

## Connections

- `omp-plugin/scripts/lifecycle_fsm.py` inserts its directory into `sys.path` and calls `runner.dispatch`, `runner.transition`, `runner.find_run`, `runner._fixture_registry`, `runner.TRANSITIONS`, `runner.TERMINAL`, `runner.GateRefused`, `runner.RunnerError`.
- `omp-plugin/scripts/lifecycle_next.py` loads sibling `progress_report.py` dynamically for `_planning_dir`, `_read_text`, `parse_roadmap`, `parse_state_blocker_bullets`, `PHASE_DIR_RE`; uses `fsio.locked` and `fsio.atomic_write`; reads `tools.json` registry and `.planning/` plus `.gsd/_dispatch/` markers.
- `omp-plugin/scripts/loop_wrapper.py` uses only `argparse`, `sys`, `collections.abc.Mapping`, and caller-supplied `body`, criteria evaluators, and `ctx`.
- `omp-plugin/scripts/manifest.py` loads sibling `tool_registry.py` dynamically and reuses its `NAME_RE`, `default_registry_path()`, `load_registry()`, `tools_by_name()`.
- `omp-plugin/scripts/marketplace_inventory.py` reads `.cursor-plugin/marketplace.json`, per-plugin `.cursor-plugin/plugin.json`, and `schemas/marketplace.schema.json` / `schemas/plugin.schema.json` when present, otherwise embedded fallback schemas.
- `omp-plugin/scripts/memory_bridge.py` reads `.planning/STATE.md`, `.planning/ROADMAP.md`, `.gsd/memory/*.md`, `.planning/mempalace*` in that fixed order.

## Review notes

- Check `omp-plugin/scripts/lifecycle_fsm.py` table edits against `runner.TRANSITIONS`/`TERMINAL`, digest/version pinning, edge coverage in `exercise()` paths, and illegal-attempt byte-identity.
- Check `omp-plugin/scripts/lifecycle_next.py` precedence order, `INTEGRITY_ORDER`, marker handling, symlink refusal in `_dispatch_dir()`/`apply_decision()`, and that `observe()` sorting keeps output deterministic.
- Check `omp-plugin/scripts/loop_wrapper.py` criterion validation before first body call, stall counter reset only on strict progress increase, and `on_iteration` error handling.
- Check `omp-plugin/scripts/manifest.py` schema/validator parity, `_search()` pattern handling, and error-path aggregation in `manifests_from_json()`.
- Check `omp-plugin/scripts/marketplace_inventory.py` subset validator limits, source normalization/escape checks, duplicate/orphan counting, and fallback-schema divergence.
- Check `omp-plugin/scripts/memory_bridge.py` merge order, duplicate-hash handling, capsule cue extraction, ref resolution under repo root, and `unverified` learning marking.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/lifecycle_fsm.py`
- `omp-plugin/scripts/lifecycle_next.py`
- `omp-plugin/scripts/loop_wrapper.py`
- `omp-plugin/scripts/manifest.py`
- `omp-plugin/scripts/marketplace_inventory.py`
- `omp-plugin/scripts/memory_bridge.py`
