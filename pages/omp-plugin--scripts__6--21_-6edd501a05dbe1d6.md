<!-- openwiki:v1 {"module":"omp-plugin/scripts (6/21)","sourcesHash":"aa2ce37ebcdcebcd8ffe587a41ea0a69ce5361f2079b52fcac22ef65362c679c","sourceSha":"706b6fcbaddc26b22d698b16273c442eb256f662","sources":["omp-plugin/scripts/dispatch_events.py","omp-plugin/scripts/dispatch_once.py","omp-plugin/scripts/dispatch_runtree.py","omp-plugin/scripts/dispatch_score.py","omp-plugin/scripts/dispatch_trace.py"]} -->
# omp-plugin/scripts (6/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements fan-out dispatch observability, idempotency, scoring checks, and read-only run inspection over persisted dispatch state.

## Interface

`omp-plugin/scripts/dispatch_events.py` exports `Emitter.emit()`, module-level `emit()`, `log_path()`, `read_log()`, `list_runs()`, `latest_run_id()`, `reduce_events()`, `load_model()`, and CLI commands `show` and `emit`; `dispatch_runtree.py` loads it as a sibling and calls `latest_run_id()` and `load_model()`, while `dispatch_trace.py` calls `read_log()` and `reduce_events()`.

`omp-plugin/scripts/dispatch_once.py` exports `dispatch_key()`, `index_path()`, `load_index()`, `save_index()`, `dispatch_once()`, and `exercise()`, exposed through CLI `dispatch` and `exercise` commands.

`omp-plugin/scripts/dispatch_runtree.py` exports `view_state()`, `build_tree()`, `initial_ui()`, `handle_key()`, `render_tui()`, `render_html()`, and `render_json()` for TUI, HTML, and JSON rendering.

`omp-plugin/scripts/dispatch_score.py` exports `score_table()`, `check_fixtures()`, and `dry_run_diff()` over its built-in `FIXTURES`.

`omp-plugin/scripts/dispatch_trace.py` exports `collect()`, `render_json()`, `render_html()`, and `render_tui()`, producing a trace from manifests, run records, selections, and event logs.

## Contracts

In `omp-plugin/scripts/dispatch_events.py`, `Emitter.emit()` catches exceptions and returns `False` without writing on invalid run IDs, event types, fields, oversize lines, oversize logs, lock timeout, symlink or non-regular paths, or failed writes. Validation rejects absolute, drive-prefixed, NUL-containing, or `..`-containing workbook paths; invalid workbook lists, steps, details, record IDs, durations, or error values drop the whole event. Sequence numbers are assigned as last accepted `seq` + 1 under `flock` on the append descriptor, and truncated final lines are isolated by prepending a newline. `reduce_events()` deduplicates by `event_id` using canonical JSON, sorts by `seq`, reports gaps, duplicates, invalid lines, orphans, and derives `empty`, `live`, `complete`, `partial`, or `error` state.

In `omp-plugin/scripts/dispatch_once.py`, `dispatch_key()` is the SHA-256 of canonical JSON containing `prompt` and `tool`. A cached entry returns the existing run only if `runner.find_run()` and tool lookup succeed; lookup exceptions fall through to fresh dispatch. New index entries are written only when the dispatch result contains `work_order`.

In `omp-plugin/scripts/dispatch_runtree.py`, model values are treated as data: `_text()` replaces control and Unicode format characters, clips values, and HTML output escapes values. `handle_key()` copies UI state rather than mutating its input.

In `omp-plugin/scripts/dispatch_trace.py`, only `bound` units contribute to invariant checks. `collect()` reports unreadable or non-object manifests as problems. Steps must align in length, order, workbook string, and boolean `ok` with manifest workbooks, and must not appear for single-workbook units.

## Connections

`omp-plugin/scripts/dispatch_events.py` depends on `core_contract.SECRET_PATTERNS`, the standard library, and optional `fcntl`; logs live under `.gsd/_events/<​run_id>.jsonl`.

`omp-plugin/scripts/dispatch_once.py` depends on `runner`, `tool_registry`, and `fsio.atomic_write_json()`; its index path is gated by `runner.assert_state_path()`.

`omp-plugin/scripts/dispatch_runtree.py` depends on `dispatch_events.py` and `fsio.atomic_write()` for `--out`.

`omp-plugin/scripts/dispatch_score.py` depends on `runner.score_tool()`, `runner.dispatch()`, `runner._fixture_registry()`, and `tool_registry`.

`omp-plugin/scripts/dispatch_trace.py` depends on `fanout_dispatch.KICKOFF_LINE1` and `unit_workbooks()`, optional `dispatch_events`, `fsio`, manifests under `.gsd/fanout-dispatch/`, run records under `.gsd/<​tool>/runs/`, and `.gsd/_dispatch/selections.jsonl`.

## Review notes

Check changes to secret-pattern composition, workbook validation, envelope construction, and clipping in `omp-plugin/scripts/dispatch_events.py`, since one invalid field can discard an event and error summaries are neutralised, relativised, scrubbed, and clipped before writing. Check `flock`, tail scanning, `O_NOFOLLOW`, regular-file checks, and byte caps when touching append or read paths. Check reducer canonicalisation and duplicate handling for permutation invariance.

Check stale-index fallthrough and the `work_order`-only indexing condition in `omp-plugin/scripts/dispatch_once.py`. Check status alignment for multi-workbook `steps` in both `omp-plugin/scripts/dispatch_runtree.py` and `omp-plugin/scripts/dispatch_trace.py`. Check trace path confinement, tool and run-ID allowlists, and object-identity keying in cross-workbook brief checks.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/dispatch_events.py`
- `omp-plugin/scripts/dispatch_once.py`
- `omp-plugin/scripts/dispatch_runtree.py`
- `omp-plugin/scripts/dispatch_score.py`
- `omp-plugin/scripts/dispatch_trace.py`
