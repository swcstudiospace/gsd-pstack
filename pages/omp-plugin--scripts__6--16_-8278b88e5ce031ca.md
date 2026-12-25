<!-- openwiki:v1 {"module":"omp-plugin/scripts (6/16)","sourcesHash":"4fae70f60e45f4614d468134c18b634a70442e2838d21491f6c7485844ec5572","sourceSha":"9ad4a77ffe3e6715be8ee561b2285b28dfafc0e5","sources":["omp-plugin/scripts/issue_sync.py","omp-plugin/scripts/lifecycle_events.py","omp-plugin/scripts/lifecycle_fsm.py","omp-plugin/scripts/lifecycle_next.py","omp-plugin/scripts/loop_wrapper.py","omp-plugin/scripts/manifest.py"]} -->
# omp-plugin/scripts (6/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python scripts in `omp-plugin/scripts/` for Linear-to-Notion issue sync, run lifecycle recording and selection, bounded evidence loops, and tool/workbook manifests.

## Interface

- `omp-plugin/scripts/issue_sync.py`: exports `sync`, `status`, `dry_run`, `validate_items`, `correlation_token`, `sync_status`, `validate_managed`, `load_state`, `save_state`, `blank_state`, `SyncError`, `RateLimited`, `Unavailable`, and `main`. `main` dispatches `sync`/`status` CLI commands and `--self-test`; `sync` calls injected `linear_client`/`notion_client` objects with `lookup`, `create`, `update`, `read`.
- `omp-plugin/scripts/lifecycle_events.py`: exports `bus_path`, `read_events`, `drive_transition`, `record_checkpoint`, `events_for`, `verify_chain`, `exercise`, and `main` with `exercise`/`show`/`verify` commands.
- `omp-plugin/scripts/lifecycle_fsm.py`: exports `STATES`, `TERMINAL`, `TRANSITIONS`, `canonical_table`, `table_digest`, `pin_note`, `check_drift`, `declared_edges`, `exercise`, and `main` with `exercise`/`digest` commands.
- `omp-plugin/scripts/lifecycle_next.py`: exports `observe`, `select`, `apply_decision`, `integrity_findings`, `load_registry_names`, `exit_code`, `ApplyRefused`, and `main`.
- `omp-plugin/scripts/loop_wrapper.py`: `__all__` is `LoopError`, `JudgementCriteriaError`, `run_loop`, `format_hitl_evidence`; `main` only runs `--self-test`.
- `omp-plugin/scripts/manifest.py`: exports `validate_manifest`, `tool_manifest`, `workbook_manifest`, `registry_manifests`, `manifests_to_json`, `manifests_from_json`, and `main` with `--tool`, `--all`, `--validate`, `--self-test`.

## Contracts

- `omp-plugin/scripts/issue_sync.py`: `validate_managed` raises `SyncError` for any payload key outside `LINEAR_MANAGED_FIELDS`/`NOTION_MANAGED_FIELDS` before client calls in `sync`. `validate_items` returns findings for bad keys (`KEY_RE`), empty/over-300-char titles, unknown statuses, duplicate phase keys, `pr_ref` not matching `^#\d+$`, and `blocked`/`verification-failed` without a non-empty `blocked_reason` (or with one on other statuses); findings make `sync`/`dry_run` return exit 1. `load_state` requires `schema_version == 1`; `save_state` writes via temp file plus `os.replace`. `_retry` retries only `RateLimited`/`Unavailable` up to clamped `max_tries` with capped exponential backoff; exhausted retries append deduplicated-by-target/entity `pending` records and yield exit 3.
- `omp-plugin/scripts/lifecycle_events.py`: `_append` sets `seq = len(events)+1`, `event_id` as `<​run_id>:<​seq>`, `prev_digest` to the prior `digest` or `GENESIS`, and `digest` to sha256 of canonical JSON excluding `digest`. `_locked_bus` holds an exclusive `flock` and raises `runner.GateRefused` if parsing yields problems. `verify_chain` recomputes seq, chain, and digests and checks transition moves against `lifecycle_fsm.TRANSITIONS` and the run record's recorded transitions in order.
- `omp-plugin/scripts/lifecycle_fsm.py`: `TRANSITIONS` gives terminal states `done`/`blocked`/`failed` no outgoing edges; `check_drift` compares `TRANSITIONS`, `TERMINAL`, and state set against `runner`. `exercise` requires every declared edge covered, every listed illegal attempt refused, and refused records byte-identical.
- `omp-plugin/scripts/lifecycle_next.py`: `select` checks argument validity, then integrity findings, then blockers, then explicit override, then the lifecycle table; names in `DIAGNOSTIC` bypass integrity/blocked refusal. `apply_decision` dedupes against the last record on `(input_hash, subcommand)`, refuses symlinked `.gsd`, `_dispatch`, or `lifecycle.jsonl`, and writes via temp file plus `os.replace`.
- `omp-plugin/scripts/loop_wrapper.py`: `run_loop` raises `LoopError` for non-callable `body`/`on_iteration`, bounds below 1 or boolean, empty/duplicate criteria, or non-`evidence` kinds, and `JudgementCriteriaError` for `kind == "judgement"` before any iteration. It returns `complete`, `error`, `escalated_hitl` after `stall_limit` consecutive non-increasing iterations, or `bound_exhausted`; stall takes precedence on the final iteration.
- `omp-plugin/scripts/manifest.py`: `validate_manifest` collects path-named errors against `MANIFEST_SCHEMA`; `manifests_from_json` raises `ValueError` naming all defects across all manifests instead of returning partial results.

## Connections

- `omp-plugin/scripts/issue_sync.py`: stdlib only; loads clients dynamically from a `--client` file requiring `make_clients(root)`, and persists `<​root>/.gsd/_issuesync/state.json`.
- `omp-plugin/scripts/lifecycle_events.py`: imports sibling `lifecycle_fsm` and `runner`; uses `runner.assert_state_path`, `runner.find_run`, `runner.transition`, `runner._now`, and `fcntl`.
- `omp-plugin/scripts/lifecycle_fsm.py`: imports sibling `runner` for `TRANSITIONS`, `TERMINAL`, `transition`, `dispatch`, `find_run`, `_fixture_registry`.
- `omp-plugin/scripts/lifecycle_next.py`: loads sibling `progress_report.py` at import time for roadmap/state parsing, reads a registry JSON for valid subcommand names, and optionally uses `fcntl`.
- `omp-plugin/scripts/loop_wrapper.py`: no file or network I/O; operates only on caller-supplied `body`, criteria `evaluate` callables, and `ctx`.
- `omp-plugin/scripts/manifest.py`: loads sibling `tool_registry.py` at import time, reuses its `NAME_RE`, and reads the registry via `tool_registry.default_registry_path`/`load_registry`.

## Review notes

- Check allowlist, token, retry, and pending-dedupe changes in `omp-plugin/scripts/issue_sync.py` against both milestone (`linear_id`) and phase (`linear_issue`) record shapes, and that state is saved per entity.
- Check any table change in `omp-plugin/scripts/lifecycle_fsm.py` against `runner` via `check_drift`, and that `lifecycle_events.py` `verify_chain` ordering logic still consumes recorded moves in order.
- Check `select` precedence and `DIAGNOSTIC` bypass in `omp-plugin/scripts/lifecycle_next.py` before changing integrity codes, blocker handling, or marker logic; verify `observe` output stays sorted.
- Check stall counting in `omp-plugin/scripts/loop_wrapper.py` resets only on strict progress increase, and that `on_iteration` failures still preserve recorded iterations.
- Check schema changes in `omp-plugin/scripts/manifest.py` against `_search` pattern handling and `tool_manifest` field derivation from registry records.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/issue_sync.py`
- `omp-plugin/scripts/lifecycle_events.py`
- `omp-plugin/scripts/lifecycle_fsm.py`
- `omp-plugin/scripts/lifecycle_next.py`
- `omp-plugin/scripts/loop_wrapper.py`
- `omp-plugin/scripts/manifest.py`
