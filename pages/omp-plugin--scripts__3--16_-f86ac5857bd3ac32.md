<!-- openwiki:v1 {"module":"omp-plugin/scripts (3/16)","sourcesHash":"5dee74fa850abb8cfac4a91eb016dcdd37e2b7212b43de5576b05e1c0bea5ce4","sourceSha":"12a1df34f0a09c12b96e021bb9a584b724a02b7a","sources":["omp-plugin/scripts/cursor_brief.py","omp-plugin/scripts/cursor_sdk_scan.py","omp-plugin/scripts/dispatch_events.py","omp-plugin/scripts/dispatch_once.py","omp-plugin/scripts/dispatch_runtree.py"]} -->
# omp-plugin/scripts (3/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part provides stdlib Python command-line tooling for generating Cursor hand-off briefs, scanning for `@​cursor/sdk` usage traps, logging and reducing fan-out dispatch events, dispatching briefs idempotently, and rendering dispatch run-trees.

## Interface

- `omp-plugin/scripts/cursor_brief.py`: CLI `--root --phase [--plan] [--self-test]` via `main()`; `build()` orchestrates `find_phase_dir()`, `select_plan()`, `read_plan()`, `parse_plan()`, `extract_paths()`/`classify_paths()`, `render_brief()`, and `atomic_write()`. Result JSON goes to stdout on exits 0/3, error JSON to stderr otherwise.
- `omp-plugin/scripts/cursor_sdk_scan.py`: CLI `--root | --input FILE|- [--self-test]`, otherwise JSON from stdin; exported `scan_source()`, `scan_sources()`, and `collect_root()` return `{"findings": [...], "counts": {"by_id": {...}}}`.
- `omp-plugin/scripts/dispatch_events.py`: CLI `show RUN_ID|latest` and `emit RUN_ID TYPE [options]`, plus `--self-test`; library surface includes `Emitter.emit()`, module-level `emit()`, `read_log()`, `list_runs()`, `latest_run_id()`, `reduce_events()`, and `load_model()`.
- `omp-plugin/scripts/dispatch_once.py`: CLI `dispatch [--tool] [--prompt]` and `exercise`, plus `--self-test`; exported `dispatch_key()`, `index_path()`, `load_index()`, `save_index()`, `dispatch_once()`, and `exercise()`.
- `omp-plugin/scripts/dispatch_runtree.py`: CLI `[--repo] [--run-id] [--watch] [--interactive] [--out] tui|html|json` and `--self-test`; pure/rendering surface includes `build_tree()`, `initial_ui()`, `handle_key()`, `view_state()`, `render_tui()`, `render_html()`, and `render_json()`. Its CLI loads models through the sibling `dispatch_events` module.

## Contracts

- `omp-plugin/scripts/cursor_brief.py`: `--phase` must match `^\d{1,3}$`; default plan is the first sorted `*PLAN*.md`, an explicit `--plan` must resolve inside the phase directory, end in `.md`, contain no NUL, and have no symlinked component. Plans over 1 MiB are refused; reads use `O_NOFOLLOW` where available. Instruction-like lines are dropped and counted, secret-shaped text is redacted and counted, extracted text is clipped, goal lines are capped, and output is written atomically only under `.gsd/cursor-brief/`. Exits are 0 success, 1 no phase/PLAN, 2 usage or refused path, 3 brief written with no Cursor surface detected.
- `omp-plugin/scripts/cursor_sdk_scan.py`: Only `.ts`/`.js`/`.mjs` sources that import `@​cursor/sdk` in code produce findings; `_mask_code()` blanks strings and comments while preserving offsets and `${...}` code. It reports `sdk/auth-missing`, `sdk/resume-without-id`, `sdk/unhandled-stream-error`, and `sdk/cloud-without-workspace`; unresolvable identifiers or top-level spreads are not flagged for `auth-missing`. Findings and `by_id` keys are sorted; scans exit 0 even with findings, 2 on input errors.
- `omp-plugin/scripts/dispatch_events.py`: `emit()` catches all exceptions and returns `False` without writing on invalid run/type/field values, symlink or non-regular log paths, oversize lines/logs, or lock timeout. Fields are allowlisted and validated by regex, length, and workbook-path rules; `error.summary` is neutralised, scrubbed, relativised, and clipped. `seq` is assigned under exclusive `flock` when available from the tail scan. `read_log()` never raises and reports problems in its result dict; `reduce_events()` is pure, dedupes by `event_id`, and derives state `empty|live|complete|partial|error` plus gaps and per-unit status. CLI exits are 0, 1, or 2 as documented in code per subcommand.
- `omp-plugin/scripts/dispatch_once.py`: The key is SHA-256 of canonical JSON `{"prompt": ..., "tool": ...}`. A hit with a live run record returns that run without calling `runner.dispatch`; a stale entry falls through to fresh dispatch. Only results containing `work_order` are indexed; the index is filtered to entries with string `run_id` on load and saved atomically.
- `omp-plugin/scripts/dispatch_runtree.py`: Model values are treated as untrusted: `_text()` replaces control and Unicode format characters and clips values, HTML output escapes values, and `handle_key()` returns a new UI dict without mutating its input. Above 50 units, ordering and collapse behaviour change; the TUI caps listed units at 200. Exits are 0 for empty/live/complete, 1 for partial/error, 2 for usage errors.

## Connections

- `omp-plugin/scripts/cursor_brief.py` depends only on the standard library and checks for `<​root>/.cursor/` or `omp-plugin/scripts/cursor_sdk_scan.py` to set its warning/exit status.
- `omp-plugin/scripts/cursor_sdk_scan.py` depends only on the standard library; it reads files under a root, skipping `.git` and `node_modules`, or consumes supplied `{path, text}` JSON.
- `omp-plugin/scripts/dispatch_events.py` inserts its own directory into `sys.path` and imports `core_contract.SECRET_PATTERNS`; `fcntl` is optional. Logs live under `<​repo>/.gsd/_events/`.
- `omp-plugin/scripts/dispatch_once.py` imports sibling `runner` and `tool_registry`, uses `runner.assert_state_path()` for `<​repo>/.gsd/_dispatch/idempotency.json`, and calls `runner.dispatch()`, `runner.find_run()`, and `runner.transition()` in its exercise path.
- `omp-plugin/scripts/dispatch_runtree.py` loads sibling `dispatch_events.py` dynamically and calls `latest_run_id()`/`load_model()`; `curses` is imported only for `--interactive`.

## Review notes

- Check regex and masking changes against offset preservation, template-literal handling, identifier/spread resolution, and import detection in comments or strings in `omp-plugin/scripts/cursor_sdk_scan.py`.
- Check containment, symlink, `O_NOFOLLOW`, size-cap, and atomic-replace changes together in `omp-plugin/scripts/cursor_brief.py` and `omp-plugin/scripts/dispatch_events.py`; a change to one check without the others can reopen path escape.
- Verify secret-pattern and clipping order in `omp-plugin/scripts/cursor_brief.py` and `omp-plugin/scripts/dispatch_events.py`, especially text glued to preceding characters or straddling clip boundaries.
- For `omp-plugin/scripts/dispatch_events.py`, test concurrent emitters, truncated final lines, gaps, duplicates/permutations, unsupported versions, and orphan units; for `omp-plugin/scripts/dispatch_runtree.py`, test hostile model strings in both TUI and HTML and large-run ordering.
- For `omp-plugin/scripts/dispatch_once.py`, test identical versus different briefs, stale index entries, malformed index JSON, and results without `work_order`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/cursor_brief.py`
- `omp-plugin/scripts/cursor_sdk_scan.py`
- `omp-plugin/scripts/dispatch_events.py`
- `omp-plugin/scripts/dispatch_once.py`
- `omp-plugin/scripts/dispatch_runtree.py`
