<!-- openwiki:v1 {"module":"omp-plugin/scripts (3/16)","sourcesHash":"25811f030f374021c8a62259f9f26c12eabcd9f62380dd5e948f83cc7c842510","sourceSha":"59c8d5f23a11da0f68f3fb33a3ecda1fbaa85fdc","sources":["omp-plugin/scripts/cursor_brief.py","omp-plugin/scripts/cursor_sdk_scan.py","omp-plugin/scripts/dispatch_events.py","omp-plugin/scripts/dispatch_once.py","omp-plugin/scripts/dispatch_runtree.py"]} -->
# omp-plugin/scripts (3/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone Python tools for generating a Cursor hand-off brief, scanning for `@​cursor/sdk` misuse, and recording, deduplicating, and rendering fan-out dispatch events.

## Interface

- `omp-plugin/scripts/cursor_brief.py`: CLI `main()` with `--root`, `--phase`, `--plan`, and `--self-test`; `build()` orchestrates `find_phase_dir()`, `select_plan()`, `read_plan()`, `parse_plan()`, `classify_paths()`, and `atomic_write()`.
- `omp-plugin/scripts/cursor_sdk_scan.py`: CLI `main()` with `--root`, `--input`, and `--self-test`; exports `scan_source()`, `scan_sources()`, and `collect_root()`.
- `omp-plugin/scripts/dispatch_events.py`: `Emitter.emit()` and module-level `emit()` append events; `read_log()`, `list_runs()`, `latest_run_id()`, `reduce_events()`, and `load_model()` read and fold them; CLI `main()` provides `show` and `emit`.
- `omp-plugin/scripts/dispatch_once.py`: `dispatch_key()`, `load_index()`, `save_index()`, and `dispatch_once()`; CLI `main()` provides `dispatch` and `exercise`.
- `omp-plugin/scripts/dispatch_runtree.py`: `build_tree()`, `initial_ui()`, `handle_key()`, `view_state()`, `render_tui()`, `render_html()`, and `render_json()`; CLI `main()` renders or watches a run model and optionally starts the curses viewer.

## Contracts

- `omp-plugin/scripts/cursor_brief.py` exits `0` on success, `1` when no phase directory or PLAN exists, `2` for usage, symlink, containment, or size violations, and `3` when the brief is written without a detected Cursor surface. Injection-prefixed lines are dropped and counted, secret-shaped tokens are redacted and counted, and copied plan text is placed inside dynamically sized code fences.
- `omp-plugin/scripts/cursor_sdk_scan.py` returns findings only for `.ts`, `.js`, or `.mjs` sources containing an `@​cursor/sdk` import in code. Completed scans exit `0` regardless of findings; malformed input exits `2`. Unresolvable option expressions and top-level spreads suppress the `sdk/auth-missing` finding.
- `omp-plugin/scripts/dispatch_events.py` validates run, unit, workbook, detail, and error fields before writing. `Emitter.emit()` catches exceptions and returns `False` without intentionally propagating failures. Sequence assignment reads the tail under an exclusive `flock` when available, then appends with a single `os.write`.
- `omp-plugin/scripts/dispatch_events.py` rejects oversized lines and logs, symlinked event paths, and non-regular log files. Its reducer deduplicates by `event_id`, reports sequence gaps and invalid lines, and derives `empty`, `live`, `complete`, `partial`, or `error` state.
- `omp-plugin/scripts/dispatch_once.py` keys briefs by SHA-256 of canonical JSON containing `prompt` and explicit `tool`. A live indexed run is returned without calling `runner.dispatch`; an unresolvable indexed record falls through to fresh dispatch.
- `omp-plugin/scripts/dispatch_runtree.py` treats its input model as untrusted data, normalizes missing or mistyped fields, neutralizes control and Unicode format characters, and bounds displayed values. It exits `0` for `empty`/`live`/`complete`, `1` for `partial`/`error`, and `2` for usage errors.

## Connections

- `omp-plugin/scripts/cursor_brief.py` uses only the Python standard library and reads one PLAN under `.planning/phases/`; it writes under `.gsd/cursor-brief/`.
- `omp-plugin/scripts/cursor_sdk_scan.py` uses only the standard library and scans either directory trees, JSON files, or stdin.
- `omp-plugin/scripts/dispatch_events.py` inserts its own directory into `sys.path` and imports `core_contract` for shared secret patterns; event logs live under `.gsd/_events/`.
- `omp-plugin/scripts/dispatch_once.py` imports sibling modules `fsio`, `runner`, and `tool_registry`, and stores its index through `runner.assert_state_path`.
- `omp-plugin/scripts/dispatch_runtree.py` imports `fsio` and dynamically loads sibling `dispatch_events.py` to call `load_model()` and `latest_run_id()`.

## Review notes

- Check symlink, containment, file-type, and size checks together whenever path handling changes in `omp-plugin/scripts/cursor_brief.py` or `omp-plugin/scripts/dispatch_events.py`.
- Check that masking in `omp-plugin/scripts/cursor_sdk_scan.py` preserves offsets and newlines, including template-literal expressions, before changing bracket or argument parsing.
- Check reducer changes against duplicate, permuted, orphaned, gapped, and unsupported-version events in `omp-plugin/scripts/dispatch_events.py`.
- Check that stale-index handling in `omp-plugin/scripts/dispatch_once.py` still avoids recording parked dispatches, which produce no `work_order`.
- Check workbook status in `omp-plugin/scripts/dispatch_runtree.py` only follows `steps` when length, order, workbook strings, and boolean values align exactly.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/cursor_brief.py`
- `omp-plugin/scripts/cursor_sdk_scan.py`
- `omp-plugin/scripts/dispatch_events.py`
- `omp-plugin/scripts/dispatch_once.py`
- `omp-plugin/scripts/dispatch_runtree.py`
