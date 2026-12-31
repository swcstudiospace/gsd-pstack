<!-- openwiki:v1 {"module":"omp-plugin/scripts (6/20)","sourcesHash":"9dbcd735f5bb3e07fc2c010bbae1513ac520af8771950ea368b56f9de7dac002","sourceSha":"7b08c4dca930646e9932f59bfde146d7004d543e","sources":["omp-plugin/scripts/dispatch_once.py","omp-plugin/scripts/dispatch_runtree.py","omp-plugin/scripts/dispatch_score.py","omp-plugin/scripts/dispatch_trace.py","omp-plugin/scripts/docs_ingest_inventory.py","omp-plugin/scripts/duet-poteto.sh","omp-plugin/scripts/duet_steer.py"]} -->
# omp-plugin/scripts (6/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part provides idempotent dispatch, read-only inspection and scoring of dispatch runs, a documentation inventory tool, and bridges for driving work through Claude Duet.

## Interface

- `omp-plugin/scripts/dispatch_once.py` exports `dispatch_key`, `index_path`, `load_index`, `save_index`, `dispatch_once`, and `exercise`; its CLI `main` offers `dispatch`, `exercise`, and `--self-test`, and is invoked via `runner.run_cli(main)`.
- `omp-plugin/scripts/dispatch_runtree.py` exports `view_state`, `build_tree`, `initial_ui`, `handle_key`, `render_tui`, `render_html`, `render_json`, and `self_test`; its CLI `main` renders `tui`, `html`, or `json` for `--run-id` (default `latest`), with `--watch`, `--interactive`, `--out`, and `--self-test`.
- `omp-plugin/scripts/dispatch_score.py` exports `FIXTURES`, `DIFF_FIXTURES`, `score_table`, `check_fixtures`, `dry_run_diff`, and `self_test`; its CLI `main` supports `--fixtures`, `--registry`, `--live`, `--dry-run-diff`, and `--self-test`.
- `omp-plugin/scripts/dispatch_trace.py` exports `collect`, `render_json`, `render_html`, `render_tui`, and `self_test`; its CLI `main` renders `json` (default), `html`, or `tui`, with `--manifest`, `--limit`, `--out`, and `--self-test`.
- `omp-plugin/scripts/docs_ingest_inventory.py` exports `extract_headings`, `extract_links`, `is_broken_link`, and `inventory`; its CLI `main` requires repeatable `--root` and supports `--self-test`.
- `omp-plugin/scripts/duet-poteto.sh` provides `run`, `status`, `answer`, and `log` subcommands taking a project name (plus key/option or line count where applicable).
- `omp-plugin/scripts/duet_steer.py` provides the `Steer` class with `open`, `read`, `close`, `status`, `sessions`, `send`, `message`, `receipts`, and `mark_read`, plus `private_dirs` and `repo_slug`; its CLI `main` dispatches those subcommands by fixed arity.

## Contracts

- `dispatch_once` in `omp-plugin/scripts/dispatch_once.py` keys on the sha256 of the canonical `{prompt, explicit}` pair; a repeat with a live indexed run returns `EXIT_OK` with `deduplicated: True` without calling `runner.dispatch`, a stale entry (missing record, unknown tool, or lookup error) falls through to a fresh dispatch, and only results containing `work_order` are indexed. `load_index` returns an empty index on unreadable JSON or a malformed `entries` value, and drops entries without a string `run_id`.
- `omp-plugin/scripts/dispatch_runtree.py` treats the model as untrusted: `_text` clips to `VALUE_CLIP` (300) and replaces control and Unicode category Cf characters with `?`, `_int` rejects bools and negatives, and `view_state` returns `error` for unknown states. `handle_key` returns a new `ui` dict and leaves unknown keys unchanged. Exit codes are 1 for `partial`/`error`, 0 otherwise, and 2 for usage errors reported as JSON on stderr.
- `omp-plugin/scripts/dispatch_score.py` `score_table` excludes `runner.FALLBACK_TOOL`, keeps only scores above zero, and sorts by descending score then registry order. `dry_run_diff` compares dry-run preview to real work order after dropping `run_id` and `record_path`, and reports whether the `.gsd/` tree snapshot changed during the dry run.
- `omp-plugin/scripts/dispatch_trace.py` confines manifest-derived reads under the resolved repo via `_confined`, requires `TOOL_RE` and `RUN_ID_RE` matches before building run-record paths, and computes per-fan-out invariants (`distinct_subcommands`, `distinct_workbooks`, `runs_recorded`, `kickoff_contract`, `workbook_verbatim`, `steps_consistent`, `unique_unit_ids`) over bound units only. `collect` turns unreadable manifests into problem entries; `main` exits 1 when `problems` is non-empty and 2 for usage errors.
- `omp-plugin/scripts/docs_ingest_inventory.py` inventories suffixes `.md`, `.markdown`, `.mdx`, `.txt`, `.rst` (case-insensitive), prunes hidden directories, does not follow symlinked directories, and dedupes files by resolved path across roots. A link is broken only when relative, non-anchor, scheme-less, and its decoded target (fragment/query stripped, leading `/` resolved against the document root) does not exist. Unreadable or non-UTF-8 files still appear with an empty digest or raw-bytes digest respectively and empty headings/links. Exits are 0 clean, 1 on unreadable files or broken links, 2 on usage errors or no documents.
- `omp-plugin/scripts/duet-poteto.sh` validates project names against `^[A-Za-z0-9][A-Za-z0-9._-]*$` and requires the folder to exist under the root, exiting 2 otherwise; `run` returns the `omp` exit code captured via `PIPESTATUS`, and `POTETO_READONLY=1` adds `--no-tools`, a restricted `--tools` list, and `--no-session`.
- `omp-plugin/scripts/duet_steer.py` validates project, task, surface, session, and directive identifiers against `NAME_RE`, `SURFACE_RE`, `SESSION_RE`, and `DIRECTIVE_RE`; body limits are 4096 characters for `send` and 1024 for `message`. A missing, empty, non-regular, or group/other-accessible token file raises `BridgeError` with exit 3, as does a refusal from Substrate on renewal; usage errors exit 2 and other failures exit 1.

## Connections

- `omp-plugin/scripts/dispatch_once.py`, `omp-plugin/scripts/dispatch_score.py` depend on sibling `runner` and `tool_registry`; the former also uses `fsio.atomic_write_json` for index writes.
- `omp-plugin/scripts/dispatch_runtree.py` depends on `fsio` and loads sibling `dispatch_events` via `_load_sibling` for `load_model` and `latest_run_id`; interactive mode uses `curses`.
- `omp-plugin/scripts/dispatch_trace.py` loads sibling `fanout_dispatch` at import for `KICKOFF_LINE1` and `unit_workbooks`, lazily loads `dispatch_events`, and uses `fsio` for `--out` writes.
- `omp-plugin/scripts/docs_ingest_inventory.py` uses only the standard library and, in its self-test, invokes itself via `subprocess`.
- `omp-plugin/scripts/duet-poteto.sh` invokes `omp`, `poteto_flow.py`, and `hitl_queue.py`; `omp-plugin/scripts/duet_steer.py` invokes `bun` on the Substrate CLI under `SUBSTRATE_HOME` and `git` for the origin remote slug, and uses `fsio.atomic_write` for session records.

## Review notes

- Check any change to `dispatch_key`, index load/save filtering, or the stale-entry fallback in `omp-plugin/scripts/dispatch_once.py` against repeat, different-brief, and removed-record cases; the self-test asserts one run record and one selection-log line after a repeat.
- Check changes to tree building, workbook/step alignment, large-run ordering (`LARGE_THRESHOLD` 50, `ROW_CAP` 200), or `_text` neutralisation in `omp-plugin/scripts/dispatch_runtree.py` against the hostile-value and bidi cases in `self_test`.
- Check tie-breaking and fallback exclusion in `omp-plugin/scripts/dispatch_score.py`, and that `dry_run_diff` still proves no persistence and no order differences beyond `run_id`/`record_path`.
- Check path confinement, allowlist regexes, and invariant scope (bound units only) in `omp-plugin/scripts/dispatch_trace.py` when manifest or event-log handling changes, including the single-workbook and steps-on-single-workbook-unit cases.
- Check heading/link extraction edge cases, root-relative link resolution, and dedupe behaviour in `omp-plugin/scripts/docs_ingest_inventory.py` against its clean, broken-link, unreadable, repeated-root, and no-documents self-test cases.
- Check project-name validation, `PIPESTATUS` capture, and read-only flag assembly in `omp-plugin/scripts/duet-poteto.sh`, and token-file mode checks, directory mode handling in `private_dirs`, and arity dispatch in `omp-plugin/scripts/duet_steer.py` when either bridge changes.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/dispatch_once.py`
- `omp-plugin/scripts/dispatch_runtree.py`
- `omp-plugin/scripts/dispatch_score.py`
- `omp-plugin/scripts/dispatch_trace.py`
- `omp-plugin/scripts/docs_ingest_inventory.py`
- `omp-plugin/scripts/duet-poteto.sh`
- `omp-plugin/scripts/duet_steer.py`
