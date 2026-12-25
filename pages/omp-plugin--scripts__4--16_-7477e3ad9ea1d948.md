<!-- openwiki:v1 {"module":"omp-plugin/scripts (4/16)","sourcesHash":"ef905cdf778f981ac8cc62a5e597ae0a8d515f8e68b1be3805616a40bc91653a","sourceSha":"da83607a5d5c022ab0471dc2fc28928af3d7a07d","sources":["omp-plugin/scripts/dispatch_score.py","omp-plugin/scripts/dispatch_trace.py","omp-plugin/scripts/docs_ingest_inventory.py","omp-plugin/scripts/duet-poteto.sh","omp-plugin/scripts/duet_steer.py","omp-plugin/scripts/duet_ultrathink.py","omp-plugin/scripts/fanout_dispatch.py","omp-plugin/scripts/fsio.py"]} -->
# omp-plugin/scripts (4/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone command-line tooling for dispatch scoring and tracing, fan-out binding, documentation inventory, Duet bridges, and shared atomic file writes.

## Interface

- `omp-plugin/scripts/dispatch_score.py` exports `FIXTURES`, `DIFF_FIXTURES`, `score_table`, `check_fixtures`, `dry_run_diff`, `self_test`, and `main`; its CLI supports `--self-test`, `--fixtures`, `--registry`, `--live`, `--dry-run-diff`, and `--json`.
- `omp-plugin/scripts/dispatch_trace.py` exports `TraceError`, `collect`, `render_json`, `render_html`, `render_tui`, `self_test`, and `main`; its CLI takes `--repo`, repeated `--manifest`, `--limit`, `--out`, `--no-color`, `--self-test`, and a `json|html|tui` format.
- `omp-plugin/scripts/docs_ingest_inventory.py` exports `DOC_SUFFIXES`, `extract_headings`, `extract_links`, `is_broken_link`, `inventory`, and `main`; its CLI requires repeatable `--root` or `--self-test`.
- `omp-plugin/scripts/duet-poteto.sh` provides `run`, `status`, `answer`, and `log` subcommands, reading free text from `<​runs>/<​project>/args.txt`.
- `omp-plugin/scripts/duet_steer.py` exports `BridgeError`, `Steer` with `open`, `read`, `close`, `status`, `sessions`, `send`, `message`, `receipts`, `mark_read`, plus `repo_slug` and `main`.
- `omp-plugin/scripts/duet_ultrathink.py` exports `BridgeError`, `repos_root`, `project_dir`, `output_dir`, `run_hook`, `spec_of`, `summarise`, `plan`, `show`, and `main`, with `plan|show <​project>` subcommands.
- `omp-plugin/scripts/fanout_dispatch.py` exports `FanoutError`, `KICKOFF_LINE1`, `validate_assignment`, `unit_workbooks`, `resolve_binding`, `plan`, `dispatch`, `join`, `self_test`, and `main`; its CLI provides `plan`, `dispatch`, and `join` subcommands.
- `omp-plugin/scripts/fsio.py` exports `LockBusy`, `atomic_write`, `atomic_write_json`, and `locked`. Scripts are invoked through their `__main__` guards; sibling loading is explicit in `dispatch_trace.py` and `fanout_dispatch.py`.

## Contracts

- `dispatch_score.py` excludes `runner.FALLBACK_TOOL`, keeps only scores above zero, sorts by descending score then registry index, and compares dry-run previews to real work orders after dropping `run_id` and `record_path`; its exit codes are 0, 1 for fixture or diff failure, and 2 for usage errors.
- `dispatch_trace.py` checks bound units for distinct tools and workbooks, recorded runs matching the unit tool, exact kickoff first line, verbatim workbook text in briefs, steps alignment, and unique unit IDs; parked units are counted but excluded from those checks, manifest tool and run IDs must match allowlist regexes, and paths are confined under the repo root; exit codes are 0, 1 for any problem, and 2 for usage.
- `docs_ingest_inventory.py` accepts `.md`, `.markdown`, `.mdx`, `.txt`, and `.rst`, prunes hidden directories, does not follow symlinked directories, deduplicates files by resolved path across roots, marks only relative non-anchor links broken when the decoded target does not exist, and keeps unreadable files with raw-byte hashes but empty headings and links; exit codes are 0 clean, 1 for unreadable files or broken links, and 2 for usage errors or no documents.
- `duet-poteto.sh` validates project names against a strict pattern and that the project directory exists, exits 2 on usage errors, and otherwise returns the `omp` exit code from `run`.
- `duet_steer.py` validates project, task, session, surface, action, and directive formats, enforces body length limits, requires a non-empty token file with no group or other permissions, and uses exit codes 0, 1, 2, and 3 for refusal or missing setup.
- `duet_ultrathink.py` uses exit codes 0, 1, 2, and 4 for skipped planning, kills the planner process group on timeout, and writes plans with mode `0600` under directories with mode `0700`.
- `fanout_dispatch.py` requires unit IDs matching its regex and being unique, non-empty tasks, workbook legs under a `playbooks/` path that resolve in the repo, one predicate per workbook for multi-workbook units, parks same-tool collisions, creates the fan-out directory exclusively, marks aborted dispatches in the manifest while moving recorded runs to `failed`, validates verdicts before transitions, and re-executes only orchestrator-supplied `verify` predicates with a 120-second timeout; `plan` and dry-run `dispatch` perform no writes.
- `fsio.py` writes via an unpredictable `O_EXCL` temporary file in the target directory then `os.replace`, defaults mode to the existing regular file's mode or `0600`, and `locked` uses `O_NOFOLLOW` with `flock`, raising `LockBusy` only for non-blocking acquisition.

## Connections

- `dispatch_score.py` inserts its own directory into `sys.path` and imports `runner` and `tool_registry`.
- `dispatch_trace.py` imports `fsio`, dynamically loads `fanout_dispatch` for `KICKOFF_LINE1` and lazily loads `dispatch_events`, and reads manifests, run records, selection logs, kickoffs, assignments, and workbooks under `.gsd`.
- `docs_ingest_inventory.py` uses only the standard library and invokes itself via `subprocess` in its self-test.
- `duet-poteto.sh` invokes `omp`, `poteto_flow.py`, and `hitl_queue.py`, with paths derived from `POTETO_ROOT`, `POTETO_RUNS_DIR`, and `POTETO_MAX_TIME`.
- `duet_steer.py` invokes the Substrate CLI via `bun` and `git remote get-url origin` to derive the repository slug.
- `duet_ultrathink.py` imports `fsio` and invokes the Ultrathink checkout's `bin/run-bun` and `hooks/uplift.ts`.
- `fanout_dispatch.py` imports `fsio` and dynamically loads `runner`, `tool_registry`, `superpowers_overlay`, `skill_chains`, and lazily `dispatch_events`.

## Review notes

- Check that any change to scoring keeps the tie-break aligned with the registry-order logic in `score_table` and the fields excluded from dry-run comparison.
- Check that new trace inputs remain confined, allowlisted, escaped in HTML, and stripped of control characters in terminal output, and that parked units stay excluded from bound-only invariants.
- Check that inventory changes preserve deterministic sorting, resolved-path deduplication, and the relative-link broken test.
- Check that Duet bridges keep free text out of shell arguments, keep credentials out of argv and output, and preserve project-name validation.
- Check that fan-out changes preserve record-before-brief ordering, exclusive fan-out creation, aborted-manifest handling, and that join never executes a verdict author's command.
- Check that `fsio.py` changes preserve atomic replacement, exact mode setting, and non-following of symlinks for both data and lock files.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/dispatch_score.py`
- `omp-plugin/scripts/dispatch_trace.py`
- `omp-plugin/scripts/docs_ingest_inventory.py`
- `omp-plugin/scripts/duet-poteto.sh`
- `omp-plugin/scripts/duet_steer.py`
- `omp-plugin/scripts/duet_ultrathink.py`
- `omp-plugin/scripts/fanout_dispatch.py`
- `omp-plugin/scripts/fsio.py`
