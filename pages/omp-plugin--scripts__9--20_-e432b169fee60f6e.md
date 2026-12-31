<!-- openwiki:v1 {"module":"omp-plugin/scripts (9/20)","sourcesHash":"be98f0079fa817e85057215df3aff2f4b69fcebd42023468468cc2b2aa5d5a5d","sourceSha":"98373bf26cb65e0858572b3e96e4ff5752a9286c","sources":["omp-plugin/scripts/issue_sync.py","omp-plugin/scripts/lifecycle_events.py","omp-plugin/scripts/lifecycle_fsm.py","omp-plugin/scripts/lifecycle_next.py","omp-plugin/scripts/loop_wrapper.py","omp-plugin/scripts/manifest.py"]} -->
# omp-plugin/scripts (9/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone Python engines and validators for issue synchronisation, run-lifecycle state, next-step selection, bounded evidence loops, and tool/workbook manifests.

## Interface

- `omp-plugin/scripts/issue_sync.py`: exports `sync()`, `status()`, `dry_run()`, `validate_items()`, `load_state()`, `save_state()`, `correlation_token()`, `sync_status()`, `validate_managed()`, `IssueClient`, `SyncError`, `RateLimited`, `Unavailable`; `main()` dispatches `sync`/`status`/`--self-test` CLI and loads injected clients via `make_clients(root)`.
- `omp-plugin/scripts/lifecycle_events.py`: exports `bus_path()`, `read_events()`, `drive_transition()`, `record_checkpoint()`, `events_for()`, `verify_chain()`, `exercise()`; `main()` provides `exercise`/`show`/`verify`.
- `omp-plugin/scripts/lifecycle_fsm.py`: exports `canonical_table()`, `table_digest()`, `pin_note()`, `check_drift()`, `declared_edges()`, `exercise()`; `main()` provides `exercise`/`digest`/`--self-test`.
- `omp-plugin/scripts/lifecycle_next.py`: exports `observe()`, `select()`, `integrity_findings()`, `apply_decision()`, `load_registry_names()`, `exit_code()`, `ApplyRefused`; CLI calls `observe()` then `select()`, optionally `apply_decision()`.
- `omp-plugin/scripts/loop_wrapper.py`: exports `run_loop()`, `format_hitl_evidence()`, `LoopError`, `JudgementCriteriaError`; CLI only runs `self_test()` via `--self-test`.
- `omp-plugin/scripts/manifest.py`: exports `validate_manifest()`, `tool_manifest()`, `workbook_manifest()`, `registry_manifests()`, `manifests_to_json()`, `manifests_from_json()`; CLI handles `--tool`, `--all`, `--validate`, `--self-test`.

## Contracts

- `omp-plugin/scripts/issue_sync.py`: payload keys outside `LINEAR_MANAGED_FIELDS`/`NOTION_MANAGED_FIELDS` raise `SyncError` before client calls. `validate_items()` enforces key pattern, title length, status/`blocked_reason` pairing, and `pr_ref` as `#<​digits>`; findings return exit 1. Existing state ids are reused, otherwise correlation token lookup precedes create. `RateLimited`/`Unavailable` retry with capped exponential backoff; exhaustion appends/replaces a pending record for that target+entity, processing continues, and result exits 3. Divergent Notion `Status` is recorded then updated with the desired value. State requires `schema_version == 1`.
- `omp-plugin/scripts/lifecycle_events.py`: events carry `seq`, `event_id`, `prev_digest`, and `digest` as SHA-256 of canonical JSON excluding `digest`; first event chains to `GENESIS`. `_locked_bus()` holds an exclusive `flock` and raises `runner.GateRefused` on parse problems before yielding. `drive_transition()` calls `runner.transition()` inside the lock, then appends using the newly written record entry. `verify_chain()` checks sequence, chain, digest recomputation, run tool, table legality, and ordered matching against record transitions.
- `omp-plugin/scripts/lifecycle_fsm.py`: `STATES` has 7 entries, `TERMINAL` is `done`/`blocked`/`failed`, and `TRANSITIONS` defines the adjacency used by `declared_edges()`; `check_drift()` compares it against `runner.TRANSITIONS`/`TERMINAL`.
- `omp-plugin/scripts/lifecycle_next.py`: `select()` validates subcommand/phase, then applies integrity, blocked, explicit-override, then lifecycle precedence; `DIAGNOSTIC` subcommands bypass integrity/blocked refusal. `integrity_findings()` returns codes in `INTEGRITY_ORDER`. `apply_decision()` refuses symlinked dispatch paths or resolution outside `<​root>/.gsd/`, and dedupes against the last record on `input_hash`+`subcommand`.
- `omp-plugin/scripts/loop_wrapper.py`: criteria must be a non-empty list with unique non-empty ids, callable `evaluate`, and `kind == "evidence"`; `judgement` raises `JudgementCriteriaError` before `body` runs. `run_loop()` returns `complete`, `error`, `escalated_hitl`, or `bound_exhausted`; stall is checked before loop exhaustion. `format_hitl_evidence()` raises `LoopError` on non-mapping results or iterations.
- `omp-plugin/scripts/manifest.py`: `validate_manifest()` walks `MANIFEST_SCHEMA` collecting path-named errors; `manifests_from_json()` raises `ValueError` listing all defects across all manifests.

## Connections

- `omp-plugin/scripts/issue_sync.py` depends on sibling `fsio` for atomic JSON writes and on caller-injected Linear/Notion clients; no transport code is present in the file shown.
- `omp-plugin/scripts/lifecycle_events.py` depends on `runner` and `lifecycle_fsm`; `omp-plugin/scripts/lifecycle_fsm.py` depends on `runner`.
- `omp-plugin/scripts/lifecycle_next.py` depends on `fsio` and loads sibling `progress_report.py` via `importlib`; its default registry path is the parent directory's `registry/tools.json`.
- `omp-plugin/scripts/loop_wrapper.py` uses only standard-library imports shown.
- `omp-plugin/scripts/manifest.py` loads sibling `tool_registry.py` via `importlib` and reuses its `NAME_RE`; registry access goes through `tool_registry.load_registry()`/`tools_by_name()`.

## Review notes

- Check any change to managed-field sets, status maps, key/token formats, state normalisation, pending dedup keys, or retry bounds in `omp-plugin/scripts/issue_sync.py` against both Linear and Notion payload construction.
- Check `runner.TRANSITIONS` changes together with `omp-plugin/scripts/lifecycle_fsm.py` constants, digest canonicalisation, and pin format; divergence is reported by `check_drift()` and `verify_chain()`.
- Check lock scope, parse-refusal timing, and append-after-transition ordering in `omp-plugin/scripts/lifecycle_events.py`.
- Check precedence reordering, diagnostic bypass, marker handling, and symlink checks in `omp-plugin/scripts/lifecycle_next.py`.
- Check stall counting, `on_iteration` exception handling, and criteria validation order in `omp-plugin/scripts/loop_wrapper.py`.
- Check schema/validator parity and `_search()` anchor handling in `omp-plugin/scripts/manifest.py`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/issue_sync.py`
- `omp-plugin/scripts/lifecycle_events.py`
- `omp-plugin/scripts/lifecycle_fsm.py`
- `omp-plugin/scripts/lifecycle_next.py`
- `omp-plugin/scripts/loop_wrapper.py`
- `omp-plugin/scripts/manifest.py`
