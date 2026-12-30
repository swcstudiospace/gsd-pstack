<!-- openwiki:v1 {"module":"omp-plugin/scripts (5/18)","sourcesHash":"ecb8de03916fb4e96bdf2a824ab6f8053534255455d7cb267982cd32b23c361f","sourceSha":"92ab8593f92802990a0f45753c3d59662478f9b8","sources":["omp-plugin/scripts/cursor_sdk_scan.py","omp-plugin/scripts/dispatch_events.py","omp-plugin/scripts/dispatch_once.py","omp-plugin/scripts/dispatch_runtree.py","omp-plugin/scripts/dispatch_score.py"]} -->
# omp-plugin/scripts (5/18)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone dispatch tooling for scanning Cursor SDK usage, recording and rendering fan-out run events, deduplicating dispatches, and verifying dispatch scoring.

## Interface

`omp-plugin/scripts/cursor_sdk_scan.py` exports `scan_source(path, text)`, `scan_sources(sources)`, `collect_root(root)`, and `main()` with `--root`, `--input`, and `--self-test`; it emits `{"findings": [...], "counts": {"by_id": {...}}}` sorted by file, line, and id. `omp-plugin/scripts/dispatch_events.py` exports `Emitter.emit()`, module-level `emit()`, `read_log()`, `list_runs()`, `latest_run_id()`, `reduce_events()`, `load_model()`, and `log_path()`, plus `show`/`emit` CLI subcommands. `omp-plugin/scripts/dispatch_once.py` exports `dispatch_key()`, `index_path()`, `load_index()`, `save_index()`, `dispatch_once()`, and `exercise()`, with `dispatch`/`exercise` CLI subcommands. `omp-plugin/scripts/dispatch_runtree.py` exports `build_tree()`, `initial_ui()`, pure `handle_key()`, `view_state()`, `render_tui()`, `render_html()`, `render_json()`, and a CLI taking `tui`/`html`/`json`. `omp-plugin/scripts/dispatch_score.py` exports `FIXTURES`, `DIFF_FIXTURES`, `score_table()`, `check_fixtures()`, and `dry_run_diff()`.

## Contracts

`omp-plugin/scripts/cursor_sdk_scan.py` scans only `.ts`/`.js`/`.mjs` paths and only files with an in-code `@​cursor/sdk` import; `_mask_code()` blanks strings and comments while preserving offsets. It reports `sdk/auth-missing`, `sdk/resume-without-id`, `sdk/unhandled-stream-error`, and `sdk/cloud-without-workspace`; unresolvable option expressions and top-level spreads are not flagged for missing `apiKey`. Scan completion exits 0 even with findings; input errors exit 2.

`omp-plugin/scripts/dispatch_events.py` builds events from an allowlist, validates run/unit/record/workbook/detail fields, scrubs `error.summary`, and drops the whole event on any invalid field. `Emitter.emit()` catches all exceptions and returns `False` without propagating; sequence numbers are assigned under `flock` from the log tail. `reduce_events()` deduplicates by `event_id`, reports gaps, duplicates, orphans, and derives `empty`/`live`/`complete`/`partial`/`error` state.

`omp-plugin/scripts/dispatch_once.py` keys briefs by SHA-256 of canonical `{prompt, tool}` JSON; a repeat with a live indexed run returns that run without calling `runner.dispatch()`, while a stale entry falls through to a fresh dispatch. Only results containing `work_order` are indexed.

`omp-plugin/scripts/dispatch_runtree.py` treats the reducer model as untrusted data: values are clipped, control and Unicode-format characters are neutralised, and HTML output is escaped. `handle_key()` returns a new UI dict rather than mutating its input.

`omp-plugin/scripts/dispatch_score.py` excludes the fallback tool, sorts positive scores descending with registry order breaking ties, and requires dry-run previews to match real work orders except `run_id`/`record_path`, with no persisted state change.

## Connections

All five files use the standard library. `omp-plugin/scripts/dispatch_events.py` imports `core_contract.SECRET_PATTERNS` and optionally `fcntl`. `omp-plugin/scripts/dispatch_once.py` depends on sibling `fsio`, `runner`, and `tool_registry`. `omp-plugin/scripts/dispatch_runtree.py` loads sibling `dispatch_events` via `importlib` and imports `fsio`; curses is imported only for interactive mode. `omp-plugin/scripts/dispatch_score.py` depends on `runner` and `tool_registry`.

## Review notes

Check changes to `_mask_code`, import gating, identifier resolution, and the `cloud:` value handling in `omp-plugin/scripts/cursor_sdk_scan.py` against string/comment false positives. In `omp-plugin/scripts/dispatch_events.py`, verify size caps, symlink and `st_nlink` checks, lock behaviour, and reducer determinism under shuffled or duplicated events. In `omp-plugin/scripts/dispatch_once.py`, confirm stale-entry fallback and that parked results remain unindexed. In `omp-plugin/scripts/dispatch_runtree.py`, check aligned versus misaligned `steps`, large-run ordering, and filter/navigation state. In `omp-plugin/scripts/dispatch_score.py`, preserve tie-breaking and the dry-run no-persistence proof.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/cursor_sdk_scan.py`
- `omp-plugin/scripts/dispatch_events.py`
- `omp-plugin/scripts/dispatch_once.py`
- `omp-plugin/scripts/dispatch_runtree.py`
- `omp-plugin/scripts/dispatch_score.py`
