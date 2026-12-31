<!-- openwiki:v1 {"module":"omp-plugin/scripts (9/19)","sourcesHash":"29744cdddf8ffeb1c42b494f1d15f50400f772e83b938659186ea19bee05a2af","sourceSha":"86dbff615b36c6489c6da997a056999f7d01cd0e","sources":["omp-plugin/scripts/lifecycle_events.py","omp-plugin/scripts/lifecycle_fsm.py","omp-plugin/scripts/lifecycle_next.py","omp-plugin/scripts/loop_wrapper.py","omp-plugin/scripts/manifest.py","omp-plugin/scripts/marketplace_inventory.py","omp-plugin/scripts/memory_bridge.py"]} -->
# omp-plugin/scripts (9/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides deterministic lifecycle tracking, next-step selection, evidence looping, and self-describing inventory and memory artefacts for Core runs.

## Interface

- `omp-plugin/scripts/lifecycle_events.py` exports `bus_path`, `read_events`, `drive_transition`, `record_checkpoint`, `events_for`, `verify_chain`, and `exercise`; its CLI provides `--self-test` and `exercise`, `show`, and `verify` subcommands.
- `omp-plugin/scripts/lifecycle_fsm.py` exports `STATES`, `TERMINAL`, `TRANSITIONS`, `TABLE_VERSION`, `FIXTURE_VERDICT`, `canonical_table`, `table_digest`, `pin_note`, `check_drift`, `declared_edges`, and `exercise`; its CLI provides `digest` and `exercise`.
- `omp-plugin/scripts/lifecycle_next.py` exports `observe`, `integrity_findings`, `select`, `apply_decision`, `load_registry_names`, `exit_code`, and `ApplyRefused`; `select` consumes an observation, `phase`/`subcommand` arguments, and registry names.
- `omp-plugin/scripts/loop_wrapper.py` exports `LoopError`, `JudgementCriteriaError`, `run_loop`, and `format_hitl_evidence`; its CLI only accepts `--self-test`.
- `omp-plugin/scripts/manifest.py` exports `validate_manifest`, `tool_manifest`, `workbook_manifest`, `registry_manifests`, `manifests_to_json`, and `manifests_from_json`; its CLI supports `--tool`, `--all`, `--validate`, and `--self-test`.
- `omp-plugin/scripts/marketplace_inventory.py` exports `validate_instance` and `inventory_marketplace`; its CLI requires `--root` unless `--self-test` is given.
- `omp-plugin/scripts/memory_bridge.py` exports `Source`, `collect_sources`, `dedupe`, `build_brief`, `run_check`, and `build_capsule`; its CLI supports `--out`, `--capsule`, `--check`, and `--self-test`.

## Contracts

- In `omp-plugin/scripts/lifecycle_events.py`, `_append` assigns `seq = len(events) + 1`, `event_id = <​run_id>:<​seq>`, `prev_digest` from the preceding event or `GENESIS`, and `digest` as SHA-256 of the canonical event without `digest`. `_locked_bus` holds an exclusive `flock` and raises `runner.GateRefused` on parse problems before yielding. `drive_transition` calls `runner.transition` inside that lock, re-reads the run to obtain the written transition, then appends its event with the current `lifecycle_fsm` table pin. `verify_chain` checks position, sequence, chain linkage, digest recomputation, run tool, table membership, ordered consumption of recorded transitions, and a matching-version table pin.
- `omp-plugin/scripts/lifecycle_fsm.py` defines seven states, terminal `done`/`blocked`/`failed`, and 15 transitions. `check_drift` compares them with `runner.TRANSITIONS`, `runner.TERMINAL`, and the runner state set. Its `exercise` requires every declared edge covered, every illegal attempt refused with a byte-identical record, and every exercised run terminal.
- `omp-plugin/scripts/lifecycle_next.py` applies argument validation, integrity findings in `INTEGRITY_ORDER`, blockers, explicit override, then the lifecycle table. Diagnostic names in `DIAGNOSTIC` may run despite integrity or blocker findings; other explicit requests return `diagnose` or `await_hitl` in those states. `apply_decision` refuses symlinked or escaping dispatch paths, deduplicates against the last record on `(input_hash, subcommand)`, increments `seq`, and writes only `RECORD_FIELDS` plus `schema_version` and `seq`.
- `omp-plugin/scripts/loop_wrapper.py` validates non-empty criteria, unique non-empty IDs, callable evaluators, and integer bounds of at least 1 before calling `body`. A `judgement` criterion raises `JudgementCriteriaError`. `run_loop` returns `complete`, `error`, `escalated_hitl`, or `bound_exhausted`; stall is checked inside the iteration loop, so it takes precedence when reached on the final allowed iteration.
- `omp-plugin/scripts/manifest.py` validates required manifest fields, `kind`, name pattern, nested input and verification fields, and nullable `entry_point`; `manifests_from_json` aggregates every defect into one `ValueError`. `omp-plugin/scripts/marketplace_inventory.py` returns invalid results for missing or malformed manifests, escaping or missing local sources, duplicate names or sources, plugin-name mismatch, and orphan plugin directories, while remote sources skip filesystem checks.
- `omp-plugin/scripts/memory_bridge.py` collects required `.planning/STATE.md` and `.planning/ROADMAP.md`, then sorted `.gsd/memory/*.md` and `.planning/mempalace*` files; `dedupe` keeps the first source per content digest. `build_brief` raises `FileNotFoundError` for missing required sources. `build_capsule` emits `capsule/dangling-ref` findings for cited path-like references that do not resolve to files under the repository.

## Connections

- `omp-plugin/scripts/lifecycle_events.py` imports `lifecycle_fsm` and `runner`; `omp-plugin/scripts/lifecycle_fsm.py` also imports `runner` for transitions, fixture dispatch, and drift comparison.
- `omp-plugin/scripts/lifecycle_next.py` imports `fsio`, dynamically loads sibling `progress_report.py`, and reads registry names from JSON, defaulting to `../registry/tools.json` relative to the script.
- `omp-plugin/scripts/manifest.py` dynamically loads sibling `tool_registry.py` and reuses its `NAME_RE` and registry-loading functions.
- `omp-plugin/scripts/loop_wrapper.py`, `omp-plugin/scripts/marketplace_inventory.py`, and `omp-plugin/scripts/memory_bridge.py` import only the standard library in the shown code; the latter two read schemas or memory files from caller-supplied repository paths.

## Review notes

- Check canonical JSON, digest fields, table version, and pin formatting together in `omp-plugin/scripts/lifecycle_events.py` and `omp-plugin/scripts/lifecycle_fsm.py`, because both digests and stored records depend on them.
- Check lock scope and re-read behaviour in `drive_transition`, ordered-match consumption in `verify_chain`, and changes to `TRANSITIONS` against both `check_drift` and the 15-edge exercise.
- Check precedence changes in `select`, especially diagnostic bypasses, advanced-phase handling, and `apply_decision` deduplication, symlink, and exit-code mapping.
- Check stall counting, evaluator result validation, and `on_iteration` error handling in `run_loop`; check schema-validator parity in `manifest.py` and `marketplace_inventory.py`; and check merge order, first-wins deduplication, and reference resolution in `memory_bridge.py`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/lifecycle_events.py`
- `omp-plugin/scripts/lifecycle_fsm.py`
- `omp-plugin/scripts/lifecycle_next.py`
- `omp-plugin/scripts/loop_wrapper.py`
- `omp-plugin/scripts/manifest.py`
- `omp-plugin/scripts/marketplace_inventory.py`
- `omp-plugin/scripts/memory_bridge.py`
