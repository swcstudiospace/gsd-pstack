<!-- openwiki:v1 {"module":"omp-plugin/scripts (6/19)","sourcesHash":"f43baf40ac01a4a2e13fd0fa6b5580b469970b18294a283a89675d0633110223","sourceSha":"3608f77ebe407c65effe45a58608131cb5a4d829","sources":["omp-plugin/scripts/dispatch_runtree.py","omp-plugin/scripts/dispatch_score.py","omp-plugin/scripts/dispatch_trace.py","omp-plugin/scripts/docs_ingest_inventory.py","omp-plugin/scripts/duet-poteto.sh","omp-plugin/scripts/duet_steer.py","omp-plugin/scripts/duet_ultrathink.py"]} -->
# omp-plugin/scripts (6/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides read-only run inspection, dispatch scoring checks, documentation inventory, and Duet bridging for `/gsd-poteto` workflows.

Interface

- `omp-plugin/scripts/dispatch_runtree.py`: CLI `tui|html|json` plus `--interactive`, `--watch`, `--out`, `--self-test`; exported `build_tree`, `view_state`, `initial_ui`, `handle_key`, `render_tui`, `render_html`, `render_json`, `self_test`, `main`. Consumed by operators viewing one dispatch run.
- `omp-plugin/scripts/dispatch_score.py`: CLI `--self-test`, `--fixtures`, `--registry`, `--live`, `--dry-run-diff`, `--json`; exported `FIXTURES`, `DIFF_FIXTURES`, `score_table`, `check_fixtures`, `dry_run_diff`, `self_test`, `main`.
- `omp-plugin/scripts/dispatch_trace.py`: CLI `json|html|tui` plus `--manifest`, `--limit`, `--out`, `--self-test`; exported `collect`, `render_json`, `render_html`, `render_tui`, `self_test`, `main`, `INVARIANTS`.
- `omp-plugin/scripts/docs_ingest_inventory.py`: CLI `--root` repeatable and `--self-test`; exported `extract_headings`, `extract_links`, `is_broken_link`, `inventory`, `main`.
- `omp-plugin/scripts/duet-poteto.sh`: shell subcommands `run`, `status`, `answer`, `log` for one project.
- `omp-plugin/scripts/duet_steer.py`: CLI `open|read|close|status|sessions|send|message|receipts|mark-read`; class `Steer` with methods of the same names, plus `private_dirs`, `repo_slug`, `main`.
- `omp-plugin/scripts/duet_ultrathink.py`: CLI `plan|show <​project>`; exported `repos_root`, `project_dir`, `output_dir`, `summarise`, `Runner`, `plan`, `show`, `main`.

Contracts

- `omp-plugin/scripts/dispatch_runtree.py` treats the model as untrusted data: `_text` replaces control and Unicode category `Cf` characters with `?` and clips values, `_int` accepts only non-negative ints, missing or malformed `state` maps to `error` via `view_state`. Exit codes are `0` for empty/live/complete, `1` for partial/error, `2` for usage; errors are JSON on stderr. Large runs over `LARGE_THRESHOLD=50` sort failed then running and cap TUI units at `ROW_CAP=200`.
- `omp-plugin/scripts/dispatch_score.py` excludes `runner.FALLBACK_TOOL`, returns only scores above zero sorted by descending score then registry order, and in `dry_run_diff` compares previews after removing `run_id` and `record_path` while checking the `.gsd/` snapshot is unchanged after the dry run.
- `omp-plugin/scripts/dispatch_trace.py` confines reads under the resolved repo root via `_confined`, allowlists tool and run identifiers with `TOOL_RE` and `RUN_ID_RE` before building paths, and computes six invariants only over bound units. A malformed manifest becomes a problem entry; exit is `1` when `trace["problems"]` is non-empty.
- `omp-plugin/scripts/docs_ingest_inventory.py` inventors each resolved file once, keeps unreadable files with empty headings/links and a raw-bytes digest when readable, and marks a link broken only for relative targets whose stripped, decoded path does not exist. Exit is `1` for unreadable files or broken links, `2` for missing roots or no documents.
- `omp-plugin/scripts/duet_steer.py` requires the token file to be a non-empty regular file with no group/other permission bits, validates project, task, session, surface, action, and directive identifiers against regexes, and enforces body limits of 4096 bytes for `send` and 1024 for `message`. Exit codes are `0`, `1`, `2`, and `3` for not-set-up or refused.
- `omp-plugin/scripts/duet_ultrathink.py` writes plans with mode `0600` via `fsio.atomic_write`, returns `4` when planning is skipped, and reuses an uncollected runner plan only when its marker is younger than `COLLECT_SECONDS`.
- `omp-plugin/scripts/duet-poteto.sh` validates the project name against a regex, requires the project directory to exist, and caps `log` line counts to digits.

Connections

- `omp-plugin/scripts/dispatch_runtree.py` dynamically loads sibling `dispatch_events` and calls `latest_run_id` and `load_model`; it uses `fsio.atomic_write` for `--out` and `curses` only in interactive mode.
- `omp-plugin/scripts/dispatch_score.py` depends on sibling `runner` and `tool_registry`, including `runner._fixture_registry`, `runner.score_tool`, and `runner.dispatch`.
- `omp-plugin/scripts/dispatch_trace.py` loads sibling `fanout_dispatch` for `KICKOFF_LINE1` and `unit_workbooks`, optionally loads `dispatch_events` for per-unit status and steps, and reads manifests, run records, selections, kickoffs, and assignments under `.gsd`.
- `omp-plugin/scripts/docs_ingest_inventory.py` uses only the standard library and walks the filesystem without following symlinked directories.
- `omp-plugin/scripts/duet-poteto.sh` invokes `omp`, `poteto_flow.py`, and `hitl_queue.py`; `omp-plugin/scripts/duet_steer.py` invokes the Substrate CLI via `bun` and `git remote get-url origin`; `omp-plugin/scripts/duet_ultrathink.py` invokes either `bin/ultrathink-duet` or the `hooks/uplift.ts` prompt hook from a claude-ultrathink checkout.

Review notes

- Check that any new model, manifest, or log field in `omp-plugin/scripts/dispatch_runtree.py` and `omp-plugin/scripts/dispatch_trace.py` is still passed through the existing neutralisation, clipping, escaping, and confinement helpers before reaching TUI or HTML.
- Verify exit-code changes against callers: runtree, trace, and inventory distinguish findings (`1`) from usage (`2`), while steering adds refused (`3`) and ultrathink adds skipped (`4`).
- When changing tie-breaking, workbook alignment, or step handling, re-run the embedded self-tests, which cover hostile values, bidi characters, misaligned steps, shared workbooks, broken links, and dry-run persistence.
- For the Duet bridges, check identifier validation, token-file permission checks, private directory modes, and that free text continues to travel through files or stdin rather than shell arguments.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/dispatch_runtree.py`
- `omp-plugin/scripts/dispatch_score.py`
- `omp-plugin/scripts/dispatch_trace.py`
- `omp-plugin/scripts/docs_ingest_inventory.py`
- `omp-plugin/scripts/duet-poteto.sh`
- `omp-plugin/scripts/duet_steer.py`
- `omp-plugin/scripts/duet_ultrathink.py`
