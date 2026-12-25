<!-- openwiki:v1 {"module":"omp-plugin/scripts (3/16)","sourcesHash":"c3cbeb9b4e65eef45324e9c8a4bb332c0ce8adca40ae16c30481a7e86aada8d0","sourceSha":"f0e1fea16a4ea621b41ea238d3be4af741a3b628","sources":["omp-plugin/scripts/cursor_brief.py","omp-plugin/scripts/cursor_sdk_scan.py","omp-plugin/scripts/dispatch_events.py","omp-plugin/scripts/dispatch_once.py","omp-plugin/scripts/dispatch_runtree.py"]} -->
# omp-plugin/scripts (3/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone Python tools for Cursor hand-off, Cursor SDK checks, and recording, replaying, and viewing fan-out dispatch runs.

## Interface

`omp-plugin/scripts/cursor_brief.py` exposes `main()` with `--root`, `--phase`, `--plan`, and `--self-test`; `build()` returns an exit code and result dictionary, while `parse_plan()`, `extract_paths()`, `classify_paths()`, and `render_brief()` form its pure processing pipeline.

`omp-plugin/scripts/cursor_sdk_scan.py` exposes `main()` with `--root`, `--input`, and `--self-test`; `scan_source()`, `scan_sources()`, and `collect_root()` produce `{"findings", "counts"}` reports.

`omp-plugin/scripts/dispatch_events.py` exposes `Emitter.emit()`, module-level `emit()`, `read_log()`, `list_runs()`, `latest_run_id()`, `reduce_events()`, and `load_model()`, plus `show` and `emit` CLI subcommands.

`omp-plugin/scripts/dispatch_once.py` exposes `dispatch_key()`, `load_index()`, `save_index()`, `dispatch_once()`, and `exercise()`, plus `dispatch` and `exercise` CLI subcommands.

`omp-plugin/scripts/dispatch_runtree.py` exposes `build_tree()`, `initial_ui()`, `handle_key()`, `view_state()`, `render_tui()`, `render_html()`, and `render_json()`, plus a CLI accepting `tui`, `html`, or `json`.

## Contracts

`omp-plugin/scripts/cursor_brief.py` selects the first sorted `*PLAN*.md` unless `--plan` names a `.md` file resolving inside the phase directory; any symlinked path component is refused. Plans over `MAX_PLAN_BYTES` are refused. Instruction-like lines are dropped and counted, secret-shaped text is redacted, and extracted goal, step, and acceptance text is emitted inside dynamically sized code fences. Output is deterministic and written by temporary file plus `os.replace` under `.gsd/cursor-brief/`. Exits are `0` success, `1` no plan, `2` usage or refused path, and `3` when the brief was written without a detected Cursor surface.

`omp-plugin/scripts/cursor_sdk_scan.py` reports findings only for `.ts`, `.js`, or `.mjs` sources containing an `@​cursor/sdk` import in code position, using `_mask_code()` so comments and string contents preserve offsets but cannot trigger matches. It emits `sdk/auth-missing`, `sdk/resume-without-id`, `sdk/unhandled-stream-error`, and `sdk/cloud-without-workspace`, sorted by file, line, and id. Completed scans exit `0` regardless of findings; malformed input exits `2`.

`omp-plugin/scripts/dispatch_events.py` builds schema-version-1 events from allowlisted fields only, validates identifiers, workbooks, steps, detail, and duration, and assigns contiguous `seq` under an exclusive file lock when available. `Emitter.emit()` catches exceptions and returns `False` without writing on invalid input, symlink or non-regular paths, oversize events, lock timeout, or log-size excess. `reduce_events()` deduplicates by `event_id`, reports gaps, and derives unit status from the highest-sequence event.

`omp-plugin/scripts/dispatch_once.py` keys briefs by SHA-256 of canonical JSON containing `prompt` and `tool`. A live indexed run is returned without calling `runner.dispatch`; a missing or unreadable indexed record falls through to fresh dispatch. Only results containing `work_order` are indexed.

`omp-plugin/scripts/dispatch_runtree.py` treats the reducer model as untrusted: `_text()` replaces control and Unicode format characters, clips values, and HTML output additionally escapes values. Status is rendered as glyph plus text.

## Connections

`omp-plugin/scripts/cursor_brief.py` and `omp-plugin/scripts/dispatch_events.py` import `core_contract` from their own directory. `omp-plugin/scripts/dispatch_once.py` depends on `fsio`, `runner`, and `tool_registry`. `omp-plugin/scripts/dispatch_runtree.py` loads `dispatch_events` as a sibling module at runtime and uses `fsio` only for `--out`. `omp-plugin/scripts/cursor_brief.py` detects `omp-plugin/scripts/cursor_sdk_scan.py` as one possible Cursor surface.

## Review notes

Check symlink, containment, and atomic-write handling in `omp-plugin/scripts/cursor_brief.py` and `omp-plugin/scripts/dispatch_events.py`; offset preservation in `_mask_code()` and argument-span logic in `omp-plugin/scripts/cursor_sdk_scan.py`; deduplication and stale-entry handling in `omp-plugin/scripts/dispatch_once.py`; and escaping, clipping, tree alignment of `steps` to `workbooks`, and pure keyboard-state transitions in `omp-plugin/scripts/dispatch_runtree.py`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/cursor_brief.py`
- `omp-plugin/scripts/cursor_sdk_scan.py`
- `omp-plugin/scripts/dispatch_events.py`
- `omp-plugin/scripts/dispatch_once.py`
- `omp-plugin/scripts/dispatch_runtree.py`
