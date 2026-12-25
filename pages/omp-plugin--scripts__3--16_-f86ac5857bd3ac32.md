<!-- openwiki:v1 {"module":"omp-plugin/scripts (3/16)","sourcesHash":"b2713f548bf47f9e560b868853cfc0fa21c245460c3dd591cc6660b68ba09b9e","sourceSha":"f5bef2d7b992bdf1da29ab1c705139d5197a2588","sources":["omp-plugin/scripts/cursor_brief.py","omp-plugin/scripts/cursor_sdk_scan.py","omp-plugin/scripts/dispatch_events.py","omp-plugin/scripts/dispatch_once.py","omp-plugin/scripts/dispatch_runtree.py"]} -->
# omp-plugin/scripts (3/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides deterministic CLI tooling for Cursor hand-off, `@​cursor/sdk` misuse scanning, and fan-out dispatch event logging, deduplication, and visualisation.

## Interface

- `omp-plugin/scripts/cursor_brief.py`: `main()` with `--root`, `--phase`, `--plan`, `--self-test`; `build()` writes `.gsd/cursor-brief/phase-<​NN>.md` and prints result JSON to stdout on exits 0/3, error JSON to stderr otherwise. Pure helpers include `parse_plan()`, `extract_paths()`, `redact()`, `neutralise()`, `render_brief()`.
- `omp-plugin/scripts/cursor_sdk_scan.py`: `main()` with `--root`, `--input` (`-` for stdin), or bare stdin, plus `--self-test`; also `scan_source()`, `scan_sources()`, `collect_root()`. Prints one `{"findings": [...], "counts": {"by_id": {...}}}` object to stdout.
- `omp-plugin/scripts/dispatch_events.py`: `Emitter.emit()` / module-level `emit()` (never raises, returns `bool`), `read_log()`, `list_runs()`, `latest_run_id()`, pure `reduce_events()`, `load_model()`; CLI `show RUN_ID|latest` and `emit RUN_ID TYPE [...]`, plus `--self-test`.
- `omp-plugin/scripts/dispatch_once.py`: `dispatch_key()`, `load_index()`/`save_index()`, `dispatch_once()` returning `(code, dict)`, `exercise()`; CLI `dispatch` and `exercise` subcommands, plus `--self-test`.
- `omp-plugin/scripts/dispatch_runtree.py`: `build_tree()`, `initial_ui()`, pure `handle_key()`, `render_tui()`/`render_html()`/`render_json()`, `view_state()`; CLI positional `tui|html|json` with `--repo`, `--run-id`, `--watch`, `--interactive`, `--out`, `--self-test`.

## Contracts

- `omp-plugin/scripts/cursor_brief.py`: exits 0 (written, Cursor surface present), 1 (no phase directory or no PLAN), 2 (usage, bad phase, `--plan` outside the phase directory, symlinked component, plan over `MAX_PLAN_BYTES` = 1 MiB, unreadable plan), 3 (written but no Cursor surface). `redact()` runs before `neutralise()` in `build()`; output contains no timestamps and clips goal/step/acceptance text to `MAX_TEXT` = 300.
- `omp-plugin/scripts/cursor_sdk_scan.py`: findings fire only in `.ts`/`.js`/`.mjs` sources where `_has_sdk_import()` finds an `@​cursor/sdk` import whose match start is unmasked code. `_mask_code()` blanks strings/comments preserving length and newlines. Rules emit `sdk/auth-missing` and `sdk/cloud-without-workspace` and `sdk/resume-without-id` (error) and `sdk/unhandled-stream-error` (warning). Exit 0 even when findings exist; exit 2 on missing root or malformed input/sources.
- `omp-plugin/scripts/dispatch_events.py`: `emit()` returns `False` and writes nothing on invalid run id/type/fields, oversize line (`MAX_LINE_BYTES`), or log over `MAX_LOG_BYTES`. `seq` is assigned under exclusive `flock` on the append descriptor; `_tail_state()` isolates a truncated final line rather than extending it. `reduce_events()` dedupes by `event_id`, reports gaps/duplicates, and enforces `schema_version` handling.
- `omp-plugin/scripts/dispatch_once.py`: key is SHA-256 of canonical JSON `{"prompt", "tool"}`. A repeat with a live indexed run returns `EXIT_OK` with `deduplicated: True` without calling `runner.dispatch`; a stale entry (missing record) falls through to fresh dispatch. Index writes occur only when the dispatch result contains `work_order`.
- `omp-plugin/scripts/dispatch_runtree.py`: exits 0 for `empty`/`live`/`complete`, 1 for `partial`/`error`, 2 for usage. Model values are treated as untrusted: `_text()` clips, replaces control and Unicode category Cf characters with `?`.

## Connections

- `omp-plugin/scripts/cursor_brief.py` imports `core_contract` (secret scrubbing/patterns) and `fsio.atomic_write`; detects Cursor surface via `<​root>/.cursor/` or existence of `omp-plugin/scripts/cursor_sdk_scan.py`.
- `omp-plugin/scripts/cursor_sdk_scan.py` uses only the standard library and reads files under `--root` skipping `.git` and `node_modules`.
- `omp-plugin/scripts/dispatch_events.py` imports `core_contract.SECRET_PATTERNS` (excluding `bearer_token`) plus local secret patterns; optionally imports `fcntl`.
- `omp-plugin/scripts/dispatch_once.py` imports `fsio`, `runner` (`dispatch`, `find_run`, `assert_state_path`, `_work_order`, `_now`), and `tool_registry`.
- `omp-plugin/scripts/dispatch_runtree.py` imports `fsio` and loads sibling `dispatch_events` via `importlib.util` in `_load_sibling()`; curses is imported only inside `_interactive()`.

## Review notes

- `omp-plugin/scripts/cursor_brief.py`: check `_no_symlinks()`/`_contained()` on any new path handling, `PEM_RE` collapse counting in `redact()`, and that plan-derived text is only emitted via `_fenced()`.
- `omp-plugin/scripts/cursor_sdk_scan.py`: check `_mask_code()` template `${...}` handling, `_auth_missing()` unresolvable-expression branches (bare identifier, top-level spread return `False`), and `_cloud_without_workspace()` original-text inspection for string values.
- `omp-plugin/scripts/dispatch_events.py`: check `_build_fields()` allowlist, `_valid_workbooks`/`_valid_steps` rejection of any unsafe entry, secret scrubbing of identity fields, and lock/append ordering in `Emitter._emit()`.
- `omp-plugin/scripts/dispatch_once.py`: check `load_index()` filtering of malformed entries, stale-entry fallthrough exception tuple, and that `save_index()` is gated on `work_order` presence.
- `omp-plugin/scripts/dispatch_runtree.py`: check steps/workbooks alignment logic in `build_tree()`, `handle_key()` immutability, HTML escaping via `_h()`, and `ROW_CAP`/`LARGE_THRESHOLD` behaviour.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/cursor_brief.py`
- `omp-plugin/scripts/cursor_sdk_scan.py`
- `omp-plugin/scripts/dispatch_events.py`
- `omp-plugin/scripts/dispatch_once.py`
- `omp-plugin/scripts/dispatch_runtree.py`
