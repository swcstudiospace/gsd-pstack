<!-- openwiki:v1 {"module":"omp-plugin/scripts (4/17)","sourcesHash":"e037ba170d4a0e42dd08a0c146ee6c3c6904ae9ecb3f5bdfb11fec8fdbc2c1d9","sourceSha":"eea697b9601b8f51ac77dcf3c41f41ee0cf1019e","sources":["omp-plugin/scripts/dispatch_runtree.py","omp-plugin/scripts/dispatch_score.py","omp-plugin/scripts/dispatch_trace.py","omp-plugin/scripts/docs_ingest_inventory.py","omp-plugin/scripts/duet-poteto.sh","omp-plugin/scripts/duet_steer.py","omp-plugin/scripts/duet_ultrathink.py"]} -->
# omp-plugin/scripts (4/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides dispatch observability and scoring tools plus documentation inventory and Claude Duet bridging scripts.

## Interface

- `omp-plugin/scripts/dispatch_runtree.py` exports `view_state`, `build_tree`, `initial_ui`, `handle_key`, `render_tui`, `render_html`, `render_json`, `self_test`, and `main`; its CLI renders `tui` (default), `html`, or `json`, with `--watch`, `--interactive`, `--out`, `--run-id`, and `--self-test`.
- `omp-plugin/scripts/dispatch_score.py` exports `FIXTURES`, `DIFF_FIXTURES`, `score_table`, `check_fixtures`, `dry_run_diff`, `self_test`, and `main`; its CLI supports `--fixtures`, `--registry`, `--live`, `--dry-run-diff`, and `--json`.
- `omp-plugin/scripts/dispatch_trace.py` exports `collect`, `render_json`, `render_html`, `render_tui`, `self_test`, and `main`; its CLI takes `--repo`, repeatable `--manifest`, `--limit`, `--out`, `--no-color`, and a `json`/`html`/`tui` format.
- `omp-plugin/scripts/docs_ingest_inventory.py` exports `extract_headings`, `extract_links`, `is_broken_link`, `inventory`, and `main`; its CLI requires repeatable `--root`.
- `omp-plugin/scripts/duet-poteto.sh` provides `run`, `status`, `answer`, and `log` subcommands, dispatched from its final `case` statement.
- `omp-plugin/scripts/duet_steer.py` exposes class `Steer` with `open`, `read`, `close`, `status`, `sessions`, `send`, `message`, `receipts`, and `mark_read`, plus `private_dirs`, `repo_slug`, and `main` with fixed per-command arity.
- `omp-plugin/scripts/duet_ultrathink.py` exports `plan`, `show`, `run_hook`, `spec_of`, `summarise`, and `main`; its CLI accepts only `plan|show <​project>`.

## Contracts

- Exit codes differ per file: `dispatch_runtree.py` returns 0 for empty/live/complete, 1 for partial/error, 2 for usage; `dispatch_score.py` and `dispatch_trace.py` return 0/1/2 for pass/findings-or-problems/usage; `docs_ingest_inventory.py` returns 1 when any document is unreadable or any relative link is broken; `duet_steer.py` uses 0/1/2/3 and `duet_ultrathink.py` uses 0/1/2/4.
- `dispatch_runtree.py` treats the model as untrusted: `_text` clips values and replaces control and Unicode category `Cf` characters with `?`, HTML output applies `html.escape`, and workbook status derives from `steps` only when `steps` aligns one-for-one with `workbooks`.
- `dispatch_runtree.py` caps large views: above `LARGE_THRESHOLD` (50) units start collapsed and failed/running sort first; the TUI shows at most `ROW_CAP` (200) units. `handle_key` is pure and leaves unknown keys unchanged.
- `dispatch_trace.py` confines manifest-derived reads under the repo via `_confined` and builds run-record paths only when `TOOL_RE` and `RUN_ID_RE` both match; parked units are excluded from bound-only invariant checks.
- `docs_ingest_inventory.py` dedupes files reached through multiple roots by resolved path, prunes hidden directories, does not follow symlinked directories, and counts non-UTF-8 files as unreadable while retaining their raw-bytes `sha256`.
- `duet-poteto.sh` validates project names against `^[A-Za-z0-9][A-Za-z0-9._-]*$` and requires the folder to exist under `POTETO_ROOT`; `duet_steer.py` requires the token file to be a non-empty regular file with no group/other permission bits, and validates session, surface, task, and directive identifiers by regex before use.
- `duet_ultrathink.py` deletes any prior `plan.md` before invoking the planner and writes the new plan via `write_private` at mode `0600`; a `## Planning degraded` marker in the returned context causes exit 1 after that write.

## Connections

- `dispatch_runtree.py` loads sibling `dispatch_events` and imports `fsio`; `dispatch_trace.py` loads siblings `fanout_dispatch` (for `KICKOFF_LINE1` and `unit_workbooks`) and lazily `dispatch_events`, and imports `fsio`.
- `dispatch_score.py` imports `runner` and `tool_registry`, scoring against `runner._fixture_registry` by default.
- `duet-poteto.sh` invokes `omp`, `poteto_flow.py`, and `hitl_queue.py`; `duet_steer.py` runs the Substrate CLI via `bun` and calls `git remote get-url origin`; `duet_ultrathink.py` runs the `claude-ultrathink` hook through its `bin/run-bun` runner and imports `fsio`.

## Review notes

- Check that any new model, manifest, or selection field passes through `_text`/`_cell` and HTML escaping in both renderers, and that new statuses are added to `STATUSES`, `GLYPHS`, filter cycles, and count orderings consistently.
- Verify aligned versus misaligned `steps` handling stays identical between `dispatch_runtree.py` workbook status and `dispatch_trace.py` `steps_consistent`, including the single-workbook case.
- For path changes, test `..`, absolute, and symlink escapes against `_confined`, `project_dir`, and `Steer.paths`; for CLI changes, test each exit-code branch and the JSON-on-stderr error shape.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/dispatch_runtree.py`
- `omp-plugin/scripts/dispatch_score.py`
- `omp-plugin/scripts/dispatch_trace.py`
- `omp-plugin/scripts/docs_ingest_inventory.py`
- `omp-plugin/scripts/duet-poteto.sh`
- `omp-plugin/scripts/duet_steer.py`
- `omp-plugin/scripts/duet_ultrathink.py`
