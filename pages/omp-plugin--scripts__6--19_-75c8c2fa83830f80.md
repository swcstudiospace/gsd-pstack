<!-- openwiki:v1 {"module":"omp-plugin/scripts (6/19)","sourcesHash":"9dbcd735f5bb3e07fc2c010bbae1513ac520af8771950ea368b56f9de7dac002","sourceSha":"fe6245fe5a0a425567e2923e2f656b67e5c231dc","sources":["omp-plugin/scripts/dispatch_once.py","omp-plugin/scripts/dispatch_runtree.py","omp-plugin/scripts/dispatch_score.py","omp-plugin/scripts/dispatch_trace.py","omp-plugin/scripts/docs_ingest_inventory.py","omp-plugin/scripts/duet-poteto.sh","omp-plugin/scripts/duet_steer.py"]} -->
# omp-plugin/scripts (6/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides idempotent dispatch, dispatch scoring checks, read-only run-tree and trace views, a documentation inventory, and shell and Python bridges for driving Duet tasks.

## Interface

- `omp-plugin/scripts/dispatch_once.py` exports `dispatch_key`, `index_path`, `load_index`, `save_index`, `dispatch_once`, and `exercise`; its CLI offers `dispatch`, `exercise`, and `--self-test`, and is invoked via `runner.run_cli(main)`.
- `omp-plugin/scripts/dispatch_runtree.py` exports `view_state`, `build_tree`, `initial_ui`, `handle_key`, `render_tui`, `render_html`, `render_json`, and `self_test`; its CLI renders `tui`, `html`, or `json`, with `--watch`, `--interactive`, `--out`, `--run-id`, and `--self-test`.
- `omp-plugin/scripts/dispatch_score.py` exports `FIXTURES`, `DIFF_FIXTURES`, `score_table`, `check_fixtures`, `dry_run_diff`, and `self_test`; its CLI supports `--fixtures`, `--registry`, `--live`, `--dry-run-diff`, and `--self-test`.
- `omp-plugin/scripts/dispatch_trace.py` exports `collect`, `render_json`, `render_html`, `render_tui`, `self_test`, and `TraceError`; its CLI takes a format (`json`, `html`, `tui`), `--manifest`, `--limit`, `--out`, and `--self-test`.
- `omp-plugin/scripts/docs_ingest_inventory.py` exports `extract_headings`, `extract_links`, `is_broken_link`, and `inventory`; its CLI requires repeatable `--root` and supports `--self-test`.
- `omp-plugin/scripts/duet-poteto.sh` provides `run`, `status`, `answer`, and `log` subcommands taking a project name validated by `project_dir`.
- `omp-plugin/scripts/duet_steer.py` provides the `Steer` class with `open`, `read`, `close`, `status`, `sessions`, `send`, `message`, `receipts`, and `mark_read`, plus `private_dirs`, `repo_slug`, and a CLI dispatching by fixed arity per subcommand.

## Contracts

- `dispatch_once` keys on the sha256 of the canonical `{prompt, tool}` pair; a hit returns the indexed run without calling `runner.dispatch`, a stale entry (missing record or unknown tool) falls through to a fresh dispatch, and only results containing `work_order` are indexed. A corrupt or malformed index file loads as empty.
- `dispatch_runtree` treats the model as untrusted: `_text` replaces control and Unicode format characters with `?` and clips values, `_int` rejects bools and negatives, and workbook status comes from `steps` only when the step list aligns exactly with `workbooks`. Exit codes are 0 for empty/live/complete, 1 for partial/error, 2 for usage.
- `dispatch_score` ranks tools scoring above zero by descending score, ties by registry order, skipping `runner.FALLBACK_TOOL`; `dry_run_diff` strips `run_id` and `record_path` before comparing dry-run and real work orders.
- `dispatch_trace` computes six invariants per fan-out over bound units only, allowlists tool names and run ids with `TOOL_RE` and `RUN_ID_RE` before building paths, confines reads under the repo root via `_confined`, and turns malformed manifests into problem entries. Exit codes are 0 with no problems, 1 with any problem, 2 for usage.
- `docs_ingest_inventory` marks a link broken only when it is relative, has no scheme, and its decoded target does not exist; unreadable files keep their raw-bytes digest with empty headings and links. Exit codes are 0 clean, 1 for unreadable files or broken links, 2 for usage errors or no documents.
- `duet_steer.py` requires the token file to be a non-empty regular file with no group/other permission bits, validates project, task, session, surface, and directive ids against regexes, enforces body limits of 4096 (operator) and 1024 (agent) characters, and uses exit codes 0, 1, 2, and 3.

## Connections

- `dispatch_once.py`, `dispatch_score.py` depend on `runner` and `tool_registry`; `dispatch_once.py` and `dispatch_trace.py` and `dispatch_runtree.py` write via `fsio.atomic_write` or `fsio.atomic_write_json`.
- `dispatch_runtree.py` loads `dispatch_events` as a sibling module; `dispatch_trace.py` loads `fanout_dispatch` and lazily `dispatch_events` as siblings, and reads manifests, run records, and `.gsd/_dispatch/selections.jsonl`.
- `duet-poteto.sh` invokes `omp`, `poteto_flow.py`, and `hitl_queue.py`; `duet_steer.py` invokes the Substrate CLI via `bun` and `git remote get-url origin` for the repo slug.

## Review notes

- Check that any change to `dispatch_once` preserves the stale-entry fall-through, the no-indexing of results without `work_order`, and the atomic index write mode `0o600`.
- Check that renderers in `dispatch_runtree.py` and `dispatch_trace.py` keep every model value through the neutralising and escaping paths, and that `handle_key` stays pure and non-mutating.
- Check that `dispatch_score` fixture expectations still match `runner._select_tool` tie-breaking, and that trace invariant changes update `INVARIANTS`, both renderers, and `self_test` fixtures together.
- Check that `duet_steer.py` changes keep the credential out of argv, preserve the token-file mode check in `_env`, and keep `private_dirs` creating owner-only directories.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/dispatch_once.py`
- `omp-plugin/scripts/dispatch_runtree.py`
- `omp-plugin/scripts/dispatch_score.py`
- `omp-plugin/scripts/dispatch_trace.py`
- `omp-plugin/scripts/docs_ingest_inventory.py`
- `omp-plugin/scripts/duet-poteto.sh`
- `omp-plugin/scripts/duet_steer.py`
