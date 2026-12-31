<!-- openwiki:v1 {"module":"omp-plugin/scripts (9/20)","sourcesHash":"29744cdddf8ffeb1c42b494f1d15f50400f772e83b938659186ea19bee05a2af","sourceSha":"7b08c4dca930646e9932f59bfde146d7004d543e","sources":["omp-plugin/scripts/lifecycle_events.py","omp-plugin/scripts/lifecycle_fsm.py","omp-plugin/scripts/lifecycle_next.py","omp-plugin/scripts/loop_wrapper.py","omp-plugin/scripts/manifest.py","omp-plugin/scripts/marketplace_inventory.py","omp-plugin/scripts/memory_bridge.py"]} -->
# omp-plugin/scripts (9/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python tooling for Core run lifecycles, planning-state selection, evidence loops, tool/workbook manifests, marketplace inventory, and deterministic memory briefs.

## Interface

- `omp-plugin/scripts/lifecycle_events.py`: exports `bus_path`, `read_events`, `drive_transition`, `record_checkpoint`, `events_for`, `verify_chain`, and `exercise`; its CLI provides `show`, `verify`, `exercise`, and `--self-test`. `drive_transition` and `record_checkpoint` are called by its own `exercise` and self-test.
- `omp-plugin/scripts/lifecycle_fsm.py`: exports `canonical_table`, `table_digest`, `pin_note`, `check_drift`, `declared_edges`, and `exercise`; its CLI provides `digest`, `exercise`, and `--self-test`. `lifecycle_events.py` calls `pin_note`, `table_digest`, and reads `TABLE_VERSION`, `TRANSITIONS`, and `FIXTURE_VERDICT`.
- `omp-plugin/scripts/lifecycle_next.py`: exports `observe`, `integrity_findings`, `select`, `apply_decision`, `load_registry_names`, and `exit_code`; its `main` calls `observe` then `select`, and calls `apply_decision` only with `--apply`.
- `omp-plugin/scripts/loop_wrapper.py`: exports `LoopError`, `JudgementCriteriaError`, `run_loop`, and `format_hitl_evidence` via `__all__`; its CLI only accepts `--self-test`.
- `omp-plugin/scripts/manifest.py`: exports `validate_manifest`, `tool_manifest`, `workbook_manifest`, `registry_manifests`, `manifests_to_json`, and `manifests_from_json`; its CLI supports `--tool`, `--all`, `--validate`, and `--self-test`.
- `omp-plugin/scripts/marketplace_inventory.py`: exports `validate_instance` and `inventory_marketplace`; its CLI requires `--root` unless `--self-test` is given.
- `omp-plugin/scripts/memory_bridge.py`: exports `Source`, `collect_sources`, `dedupe`, `build_brief`, `run_check`, and `build_capsule`; its CLI supports `--check`, `--capsule`, `--out`, and `--self-test`.

## Contracts

- `omp-plugin/scripts/lifecycle_events.py`: `_locked_bus` takes an exclusive `flock` and raises `runner.GateRefused` if any non-empty line fails `_parse`, before yielding. `_append` sets `seq = len(events) + 1`, `event_id` as `<​run_id>:<​seq>`, `prev_digest` to the last event digest or `GENESIS`, then computes `digest` as SHA-256 over the canonical JSON of the event without `digest`. `verify_chain` recomputes `seq`, `prev_digest`, and `digest` for every event, checks `tool` against the run record found via `runner.find_run`, checks transition moves against `lifecycle_fsm.TRANSITIONS`, consumes matching recorded transitions in order, and flags a table pin only when its version equals the current `TABLE_VERSION` but its digest differs.
- `omp-plugin/scripts/lifecycle_fsm.py`: `STATES` has 7 entries, `TERMINAL` is `done`/`blocked`/`failed` with empty target tuples, and `TRANSITIONS` declares 15 edges counted by `declared_edges`. `check_drift` compares `TRANSITIONS`, `TERMINAL`, and the state set against `runner.TRANSITIONS` and `runner.TERMINAL`.
- `omp-plugin/scripts/lifecycle_next.py`: `select` validates subcommand and phase first, then returns `diagnose` on any `integrity_findings`, then `await_hitl` on blockers, then an explicit override, else the `_lifecycle` row; `DIAGNOSTIC` subcommands bypass the integrity and blocked branches as explicit runs. `apply_decision` refuses symlinked `.gsd`, `_dispatch`, or `lifecycle.jsonl`, refuses a dispatch dir resolving outside `<​root>/.gsd/`, dedupes on the last record's `input_hash` and `subcommand`, and writes with `fsio.atomic_write` at mode `0o600`.
- `omp-plugin/scripts/loop_wrapper.py`: `run_loop` raises `LoopError` for non-callable `body`/`on_iteration`, bounds below 1 or non-`int`, empty or duplicate-id criteria, non-`evidence` kinds, and malformed evaluator returns; `kind == "judgement"` raises `JudgementCriteriaError` before any iteration. It returns `complete`, `error`, `escalated_hitl`, or `bound_exhausted`; stall is tested before the loop bound on the final iteration.
- `omp-plugin/scripts/manifest.py`: `validate_manifest` walks `MANIFEST_SCHEMA` for type, enum, `minLength`, `pattern`, required keys, and nested items/properties, collecting path-named errors. `manifests_from_json` raises `ValueError` aggregating all defects.
- `omp-plugin/scripts/marketplace_inventory.py`: `inventory_marketplace` reports missing or malformed marketplace manifests, schema errors, escaping or missing sources, missing plugin manifests, name mismatches, duplicate names/sources, and orphan top-level directories; remote sources prefixed `http:​//`, `https:​//`, `git@​`, or `ssh:​//` skip filesystem checks.
- `omp-plugin/scripts/memory_bridge.py`: `collect_sources` reads required `.planning/STATE.md` and `.planning/ROADMAP.md` first, then sorted matches for `.gsd/memory/*.md` and `.planning/mempalace*`; `dedupe` drops later sources with an already-seen content digest. `build_brief` raises `FileNotFoundError` if a required source is absent. `build_capsule` records `capsule/dangling-ref` findings for cited refs that do not resolve to a file under the repo.

## Connections

- `omp-plugin/scripts/lifecycle_events.py` and `omp-plugin/scripts/lifecycle_fsm.py` depend on `runner` for `transition`, `find_run`, `dispatch`, `assert_state_path`, `clean_text`, `_now`, `_fixture_registry`, `GateRefused`, and `RunnerError`.
- `omp-plugin/scripts/lifecycle_next.py` loads `progress_report.py` by file path for `_planning_dir`, `_read_text`, `parse_roadmap`, `parse_state_blocker_bullets`, and `PHASE_DIR_RE`, and depends on `fsio.locked` and `fsio.atomic_write`.
- `omp-plugin/scripts/manifest.py` loads `tool_registry.py` as a sibling for `NAME_RE`, `default_registry_path`, `load_registry`, and `tools_by_name`.
- `omp-plugin/scripts/marketplace_inventory.py` reads `schemas/marketplace.schema.json` and `schemas/plugin.schema.json` under the root when present, otherwise uses embedded fallback schemas.
- `omp-plugin/scripts/loop_wrapper.py` has no filesystem, sibling-module, or network dependency in the shown code.

## Review notes

- Check any change to canonical JSON encoding, digest inputs, `seq` assignment, or `_parse` acceptance in `omp-plugin/scripts/lifecycle_events.py`, as `verify_chain` and existing bus files depend on byte-stable recomputation.
- Check that `omp-plugin/scripts/lifecycle_fsm.py` still mirrors `runner.TRANSITIONS` exactly; `check_drift` compares tuple values and state sets.
- In `omp-plugin/scripts/lifecycle_next.py`, check precedence ordering in `select`, sorted ordering in `observe`, and the symlink and dedupe guards in `apply_decision`.
- In `omp-plugin/scripts/loop_wrapper.py`, check stall counting against `best_progress`, `on_iteration` invocation on terminal records, and that validation still precedes the first `body` call.
- In `omp-plugin/scripts/manifest.py`, check `_search` handling of `$` in patterns and `tool_manifest` handling of a non-dict `entry_point`.
- In `omp-plugin/scripts/marketplace_inventory.py`, check `_norm_source` and `_inside` for path-escape cases, and the top-level-only orphan scan.
- In `omp-plugin/scripts/memory_bridge.py`, check glob ordering, first-wins dedupe and scalar extraction, and transcript/unverified learning classification in `_make_learning`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/lifecycle_events.py`
- `omp-plugin/scripts/lifecycle_fsm.py`
- `omp-plugin/scripts/lifecycle_next.py`
- `omp-plugin/scripts/loop_wrapper.py`
- `omp-plugin/scripts/manifest.py`
- `omp-plugin/scripts/marketplace_inventory.py`
- `omp-plugin/scripts/memory_bridge.py`
