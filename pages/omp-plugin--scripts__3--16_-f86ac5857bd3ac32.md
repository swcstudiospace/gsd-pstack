<!-- openwiki:v1 {"module":"omp-plugin/scripts (3/16)","sourcesHash":"1a0ae141d008160001ce120116caec2b2a55fd673d4fcd356eb939e8521ef357","sourceSha":"12c3d1564d972cd265fefa403c2dcef7aa02866e","sources":["omp-plugin/scripts/cursor_brief.py","omp-plugin/scripts/cursor_sdk_scan.py","omp-plugin/scripts/dispatch_events.py","omp-plugin/scripts/dispatch_once.py","omp-plugin/scripts/dispatch_runtree.py"]} -->
# omp-plugin/scripts (3/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone Python tools that generate a Cursor brief from a phase plan, scan TypeScript/JavaScript for `@​cursor/sdk` traps, and record, deduplicate, and render fan-out dispatch state.

## Interface

- `omp-plugin/scripts/cursor_brief.py`: CLI `--root`, `--phase`, `--plan`, `--self-test` via `main()`; `build(root, phase, explicit_plan)` returns `(exit_code, dict)`, using `find_phase_dir()`, `select_plan()`, `read_plan()`, `parse_plan()`, `extract_paths()`, `classify_paths()`, `detect_cursor_surface()`, `render_brief()`, and `atomic_write()`. Result JSON is printed on exits 0/3, error JSON on stderr otherwise.
- `omp-plugin/scripts/cursor_sdk_scan.py`: CLI `--root`, `--input`, `--self-test` via `main()`; `scan_source(path, text)`, `scan_sources(sources)`, and `collect_root(root)` return `{"findings": [...], "counts": {"by_id": {...}}}`.
- `omp-plugin/scripts/dispatch_events.py`: `Emitter.emit()` and module-level `emit()` append events; `read_log()`, `list_runs()`, `latest_run_id()`, `reduce_events()`, and `load_model()` read and fold logs; CLI subcommands `show` and `emit` plus `--self-test` via `main()`.
- `omp-plugin/scripts/dispatch_once.py`: `dispatch_key()`, `load_index()`, `save_index()`, and `dispatch_once(repo, registry, prompt, explicit)` wrap dispatch; CLI subcommands `dispatch` and `exercise` plus `--self-test` via `main()`.
- `omp-plugin/scripts/dispatch_runtree.py`: `build_tree()`, `initial_ui()`, `handle_key()`, `view_state()`, `render_tui()`, `render_html()`, and `render_json()` render a reducer model; CLI formats `tui`/`html`/`json`, `--watch`, `--interactive`, `--out`, `--self-test` via `main()`.

## Contracts

- `omp-plugin/scripts/cursor_brief.py` refuses symlinked path components, plans outside the phase directory, non-`.md` plans, and plans over `MAX_PLAN_BYTES` (1 MiB); exits are 0 success, 1 no plan/phase, 2 usage or refusal, 3 brief written without a detected Cursor surface. It drops lines matching `INJECTION_RE`, redacts lines matching its secret patterns, clips extracted text, sorts and deduplicates extracted paths, and writes via temporary file plus `os.replace`.
- `omp-plugin/scripts/cursor_sdk_scan.py` returns no findings for files without an `@​cursor/sdk` import in code position, as determined with `_mask_code()` and `_has_sdk_import()`; it reports `sdk/auth-missing`, `sdk/resume-without-id`, `sdk/cloud-without-workspace`, and `sdk/unhandled-stream-error` with sorted findings and counts, exits 0 on a completed scan and 2 on input errors.
- `omp-plugin/scripts/dispatch_events.py` validates run/unit/record identifiers, workbook paths, detail keys, and field types before appending; `Emitter.emit()` catches exceptions and returns `False` without propagating. Sequence is assigned under `flock` when available, line and log sizes are capped, and `reduce_events()` deduplicates by `event_id`, sorts by `seq`, reports gaps, duplicates, and invalid lines, and derives unit status from the last unit event.
- `omp-plugin/scripts/dispatch_once.py` keys briefs by SHA-256 of canonical JSON `{"prompt": prompt, "tool": explicit}`; it returns the indexed run without calling `runner.dispatch` when the run record still resolves, treats an unresolvable entry as stale, and only writes the index when the fresh dispatch result contains `work_order`.
- `omp-plugin/scripts/dispatch_runtree.py` treats the model as untrusted data: `_text()` replaces control and Unicode category `Cf` characters and clips values, HTML output applies `html.escape`, and `handle_key()` returns a new UI dict without mutating its input.

## Connections

- All five files use the Python standard library; `omp-plugin/scripts/dispatch_events.py` imports `fcntl` optionally.
- `omp-plugin/scripts/cursor_brief.py` detects a Cursor surface via `<​root>/.cursor/` or `omp-plugin/scripts/cursor_sdk_scan.py`, and its self-test invokes itself with `subprocess`.
- `omp-plugin/scripts/dispatch_once.py` inserts its own directory into `sys.path` and imports sibling `runner` and `tool_registry`; it calls `runner.dispatch`, `runner.find_run`, `runner.transition`, `runner._work_order`, and `runner.assert_state_path`.
- `omp-plugin/scripts/dispatch_runtree.py` loads sibling `dispatch_events` at runtime with `importlib.util` in `_load_sibling()`, calling `latest_run_id()` and `load_model()`; curses is imported only inside `_interactive()`.
- `omp-plugin/scripts/dispatch_events.py` is consumed as a library by `omp-plugin/scripts/dispatch_runtree.py` and through its own CLI; no other intra-module imports are shown in the given sources.

## Review notes

- Check exit-code changes against callers: 3 in `omp-plugin/scripts/cursor_brief.py` is success-with-warning, 1 in `omp-plugin/scripts/dispatch_events.py` and `omp-plugin/scripts/dispatch_runtree.py` signals partial/error state, and findings alone do not change the exit code in `omp-plugin/scripts/cursor_sdk_scan.py`.
- When touching path handling, re-test symlink components, `..` traversal, absolute paths, and containment after `resolve()` in `omp-plugin/scripts/cursor_brief.py` and `omp-plugin/scripts/dispatch_events.py`.
- When touching parsing in `omp-plugin/scripts/cursor_brief.py`, verify fenced blocks are skipped, goal/steps/acceptance section routing, injection-line counting, and redaction counting stay consistent between the brief header and result JSON.
- When touching `omp-plugin/scripts/cursor_sdk_scan.py`, verify `_mask_code()` preserves offsets and newlines, template-literal `${...}` handling, identifier-object resolution, top-level spread handling, and `try`/`catch` range detection.
- When touching `omp-plugin/scripts/dispatch_events.py`, verify `seq` contiguity under concurrent emitters, truncated-final-line handling, duplicate/permutation invariance of `reduce_events()`, and that optional `steps` does not change the envelope for events without it.
- When touching `omp-plugin/scripts/dispatch_once.py`, verify parked results are not indexed, stale entries fall through to a fresh dispatch, and a different brief mints a new run after the first run terminates.
- When touching `omp-plugin/scripts/dispatch_runtree.py`, verify large-run collapsing and ordering, aligned versus misaligned `steps` for workbook status, filter/cursor snapping in `handle_key()`, and escaping/neutralisation in both TUI and HTML output.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/cursor_brief.py`
- `omp-plugin/scripts/cursor_sdk_scan.py`
- `omp-plugin/scripts/dispatch_events.py`
- `omp-plugin/scripts/dispatch_once.py`
- `omp-plugin/scripts/dispatch_runtree.py`
