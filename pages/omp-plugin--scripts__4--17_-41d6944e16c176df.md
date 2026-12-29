<!-- openwiki:v1 {"module":"omp-plugin/scripts (4/17)","sourcesHash":"ecb8de03916fb4e96bdf2a824ab6f8053534255455d7cb267982cd32b23c361f","sourceSha":"a6814ac9f093634364b90ffaf95c81291b5cf926","sources":["omp-plugin/scripts/cursor_sdk_scan.py","omp-plugin/scripts/dispatch_events.py","omp-plugin/scripts/dispatch_once.py","omp-plugin/scripts/dispatch_runtree.py","omp-plugin/scripts/dispatch_score.py"]} -->
# omp-plugin/scripts (4/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone command-line utilities for scanning `@​cursor/sdk` usage, recording and rendering dispatch events, deduplicating dispatch, and checking dispatch scoring.

## Interface

- `omp-plugin/scripts/cursor_sdk_scan.py` exports `scan_source`, `scan_sources`, and `collect_root`; its CLI accepts `--root`, `--input`, or stdin JSON and `--self-test`, printing `{"findings": [...], "counts": {"by_id": {...}}}`.
- `omp-plugin/scripts/dispatch_events.py` exports `Emitter`, `emit`, `log_path`, `read_log`, `list_runs`, `latest_run_id`, `reduce_events`, and `load_model`; its CLI provides `show RUN_ID|latest` and `emit RUN_ID TYPE` with optional unit, workbook, record, duration, and error fields.
- `omp-plugin/scripts/dispatch_once.py` exports `dispatch_key`, `index_path`, `load_index`, `save_index`, `dispatch_once`, and `exercise`; its CLI provides `dispatch` and `exercise`.
- `omp-plugin/scripts/dispatch_runtree.py` exports `build_tree`, `initial_ui`, `handle_key`, `view_state`, `render_tui`, `render_html`, and `render_json`; its CLI renders `tui`, `html`, or `json`, optionally with `--watch`, `--interactive`, and `--out`.
- `omp-plugin/scripts/dispatch_score.py` exports `FIXTURES`, `DIFF_FIXTURES`, `score_table`, `check_fixtures`, and `dry_run_diff`; its CLI supports `--self-test`, `--fixtures`, `--registry`, `--live`, and `--dry-run-diff`.

## Contracts

- `omp-plugin/scripts/cursor_sdk_scan.py` scans only `.ts`, `.js`, and `.mjs` sources, skips `.git` and `node_modules` under `--root`, and reports findings only when `@​cursor/sdk` is imported in code after strings and comments are masked. It emits `sdk/auth-missing`, `sdk/resume-without-id`, `sdk/unhandled-stream-error`, and `sdk/cloud-without-workspace`, sorted by file, line, and id; completed scans exit `0`, input errors exit `2`, and unresolvable option expressions produce no `sdk/auth-missing` finding.
- `omp-plugin/scripts/dispatch_events.py` writes schema-version `1` JSONL envelopes through an allowlist builder; invalid run ids, event types, unit ids, workbooks, details, durations, or errors make `Emitter.emit` and `emit` return `False` without raising. It rejects symlinked event paths and non-regular logs, caps lines at `16384` bytes and logs at `4 MiB`, assigns `seq` as the previous maximum plus one under `flock` when available, and treats timestamps as display data. `reduce_events` validates event identity and sequence, deduplicates by canonical event content, reports gaps and orphan units, and derives `empty`, `live`, `complete`, `partial`, or `error` state.
- `omp-plugin/scripts/dispatch_once.py` keys idempotency by SHA-256 of canonical JSON containing `prompt` and `explicit`. A repeat with a live indexed run returns that run's id, tool, status, and work order without calling `runner.dispatch`; a missing indexed run falls through to fresh dispatch, and only results containing `work_order` are indexed.
- `omp-plugin/scripts/dispatch_runtree.py` treats the reducer model as untrusted data, neutralises control and Unicode format characters, clips values, and HTML-escapes rendered values. `handle_key` returns a new UI state without mutating its input, workbook status comes from aligned `steps` entries and otherwise falls back to unit status, and runs above `LARGE_THRESHOLD` units start collapsed with TUI output capped by `ROW_CAP`.
- `omp-plugin/scripts/dispatch_score.py` includes only tools scoring above zero, excludes the runner fallback tool, sorts by descending score then registry order, and compares dry-run previews with real work orders after removing `run_id` and `record_path`.

## Connections

- `omp-plugin/scripts/cursor_sdk_scan.py` uses only the Python standard library and operates on supplied source text or files collected from disk.
- `omp-plugin/scripts/dispatch_events.py` imports sibling `core_contract` for secret patterns, optionally imports `fcntl`, and stores logs under `<​repo>/.gsd/_events/<​run_id>.jsonl`.
- `omp-plugin/scripts/dispatch_once.py` depends on sibling `runner`, `tool_registry`, and `fsio`, storing its index through `runner.assert_state_path` under `.gsd/_dispatch/idempotency.json`.
- `omp-plugin/scripts/dispatch_runtree.py` dynamically loads sibling `dispatch_events`, uses `fsio` for `--out`, and imports `curses` only for interactive mode.
- `omp-plugin/scripts/dispatch_score.py` depends on sibling `runner` and `tool_registry`, using `runner._fixture_registry`, `runner.score_tool`, and `runner.dispatch`.

## Review notes

- For `omp-plugin/scripts/cursor_sdk_scan.py`, check masking preserves offsets and newlines, template expressions remain code, import detection cannot fire from comments or strings, and argument-span or identifier-resolution changes do not create findings for unresolvable options.
- For `omp-plugin/scripts/dispatch_events.py`, check validation remains fail-closed for paths, workbooks, details, and error summaries; secret-pattern changes are tested against glued, quoted, URL-userinfo, JWT, and authorization forms; sequence assignment remains contiguous under concurrent emitters and after truncated final lines.
- For `omp-plugin/scripts/dispatch_once.py`, check stale-index fallthrough, non-indexing of results without `work_order`, and that repeats create no new run record or selection-log entry.
- For `omp-plugin/scripts/dispatch_runtree.py`, check hostile model values in both TUI and HTML, filter and cursor behaviour after model reload, large-run ordering, and status rendering as glyph plus text.
- For `omp-plugin/scripts/dispatch_score.py`, check registry-order tie-breaking, dry-run state snapshots, and fixture expectations against `runner._fixture_registry` rather than the live registry.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/cursor_sdk_scan.py`
- `omp-plugin/scripts/dispatch_events.py`
- `omp-plugin/scripts/dispatch_once.py`
- `omp-plugin/scripts/dispatch_runtree.py`
- `omp-plugin/scripts/dispatch_score.py`
