<!-- openwiki:v1 {"module":"omp-plugin/scripts (10/19)","sourcesHash":"82189c84526416007ecaa92b12bb344b1fbb6e4dfec6284b2d4dcac411298c40","sourceSha":"3608f77ebe407c65effe45a58608131cb5a4d829","sources":["omp-plugin/scripts/merge_conflict_scan.py","omp-plugin/scripts/milestone_close_check.py","omp-plugin/scripts/new_plugin_pr_check.py","omp-plugin/scripts/nyquist_gap_audit.py","omp-plugin/scripts/orchestrate_plan_check.py","omp-plugin/scripts/phase_graph.py","omp-plugin/scripts/phase_loop.py","omp-plugin/scripts/plan_import_check.py"]} -->
# omp-plugin/scripts (10/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone Python scripts for read-only repository checks, plus a persisted phase graph and phase-loop dispatch logic.

## Interface

- `omp-plugin/scripts/merge_conflict_scan.py`: `main()` with `--root`, `--porcelain-file`, `--self-test`; exports `parse_porcelain()`, `scan_markers()`, `live_porcelain()`, `build_result()`, `LiveLegUnavailable`.
- `omp-plugin/scripts/milestone_close_check.py`: `main()` with required `--root` or `--self-test`; exports `parse_roadmap_phases()`, `check_milestone()`.
- `omp-plugin/scripts/new_plugin_pr_check.py`: `main()` taking a positional fixture, `--fixture-file`, `--fixture-json`, `--root`, `--self-test`; exports `validate_fixture()`, `check_pr()`.
- `omp-plugin/scripts/nyquist_gap_audit.py`: `main()` with `--phase-dir` or `--self-test`; exports `extract_requirement_ids()`, `audit_phase()`, `STATES`.
- `omp-plugin/scripts/orchestrate_plan_check.py`: `main()` with required `--root` or `--self-test`; exports `check_orchestrate_tree()`.
- `omp-plugin/scripts/phase_graph.py`: CLI `show` and `--self-test`; exports `PhaseGraph`, `Node`, `GraphError`, `Refused`, `read_jsonl()`, `append_jsonl()`, `STATES`, `EVENTS`, `TRANSITIONS`.
- `omp-plugin/scripts/phase_loop.py`: CLI `points`, `dispatch`, `dispatch-phase`, `classify`, `--self-test`; exports `dispatch_point()`, `dispatch_phase()`, `step_report()`, `classify_worker_failure()`, `route_worker_failure()`, `run_with_retry()`, `PHASE_POINTS`.
- `omp-plugin/scripts/plan_import_check.py`: `main()` with `--plan`, `--root`, `--self-test`; exports `extract_entries()`, `parse_plan_json()`, `load_plan()`, `load_decisions()`, `check_plan()`.

All use `sys.exit(main())` when run as scripts; most checks also expose importable functions called directly by their `_self_test()`.

## Contracts

- Most checks print sorted JSON to stdout. Exit `0` means pass, `1` means findings, `2` means usage or malformed input with JSON on stderr and empty stdout; `phase_loop.py` additionally returns `3` skill, `4` workbook, `5` verification, and `6` chain errors.
- `merge_conflict_scan.py` treats porcelain XY values `DD, AU, UD, UA, DU, AA, UU` plus any `U`-containing pair as unmerged, raises `ValueError` for lines under four characters or without a space at index 2, skips `.git`, symlinks, and NUL-containing files in `scan_markers()`, and matches only seven leading `<​` characters not followed by an eighth. `live_porcelain()` converts git absence, failure, or 30-second timeout into `LiveLegUnavailable`.
- `milestone_close_check.py` raises `ValueError` if `ROADMAP.md` is unreadable or names no phases. A phase is `complete` only when a direct child file is `SUMMARY.md` or ends `-SUMMARY.md`, case-insensitively; blockers are ordered STATE, unreadable `phases/`, then ascending phase numbers.
- `new_plugin_pr_check.py` raises `ValueError` unless the fixture is an object with string `name`/`source` and list-of-string `files` plus object `manifest`. `check_pr()` accumulates reasons rather than failing fast: invalid name, wrong `third_party/<​name>` source, blocked folders/keys, disallowed files, missing `.cursor-plugin/plugin.json`, manifest name mismatch, outside paths, unadded `mcpServers` file references, local-command servers, and non-`https:​//` URLs.
- `nyquist_gap_audit.py` classifies filenames by uppercased suffix; requirement IDs come only from `PLAN.MD`/`REQUIREMENTS.MD` files. State is `covered` if any validation/verification file mentions the ID, else `unproven` if any summary/UAT file does, else `gap`. No checks still returns exit `1`.
- `orchestrate_plan_check.py` accepts `contract.json` only with non-empty `stdin`/`stdout` strings and unique integers `0..255` in `exit_codes`; otherwise it emits `malformed_contract`. Without a manifest it infers advertisement from source regexes and emits missing-contract findings for undisclosed parts.
- `phase_graph.py` folds state solely from `<​root>/.gsd/_graph/<​graph>.jsonl`; `fold()` raises `GraphError` when `seq`, `from`, or computed `to` disagree with history. `send()` validates the event under a lock, enforces `expect_seq` when given, and requires a non-empty evidence ref for `LAND`. `read_jsonl()` ignores an unterminated final line; `append_jsonl()` truncates such a tail before appending and `fsync`s.
- `phase_loop.py` raises `PhaseLoopError` for unknown points or non-positive phases. Missing manifest yields `no_manifest`/exit `0`; an unattached point yields `not_attached`/exit `0`. `run_with_retry()` retries only failures whose route is `retry`, bounded by the contract `max_attempts` and `BACKOFF_SECONDS`.
- `plan_import_check.py` normalises IDs to uppercase and compares text after removing the ID token, backticks, asterisks, case, whitespace runs, and edge punctuation. A conflicting ID is removed from `accepted`; first decision source wins.

## Connections

All scripts use only the standard library at import time. `merge_conflict_scan.py` shells out to `git status --porcelain -z`. `phase_graph.py` inserts its own directory into `sys.path` and imports sibling `fsio` for locking. `phase_loop.py` lazily loads sibling `core_contract.py` and `skill_chains.py` via `importlib.util`, and optionally uses `phase_graph.PhaseGraph` for attempt counting. Other dependencies are filesystem inputs: `.planning/ROADMAP.md`, `STATE.md`, `CONTEXT.md`, phase directories, adapter trees under `adapters/`, `scripts/adapters/`, or `skills/orchestrate/scripts/adapters/`, and JSON fixtures.

## Review notes

Check deterministic ordering, exact exit codes, and stderr-only errors on exit `2` after any CLI change. For parsers, test malformed, duplicate, renamed, quoted, and NUL-separated inputs. For scanners, test symlinks, unreadable files, nested `.git`, and case-variant suffixes. For `phase_graph.py`, test concurrent `send()` via `expect_seq`, interrupted final lines, hold-origin `RESUME`, and `LAND` without evidence. For `phase_loop.py`, test every point in `PHASE_POINTS`, degraded versus verification failures, and that non-transient failures are not retried.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/merge_conflict_scan.py`
- `omp-plugin/scripts/milestone_close_check.py`
- `omp-plugin/scripts/new_plugin_pr_check.py`
- `omp-plugin/scripts/nyquist_gap_audit.py`
- `omp-plugin/scripts/orchestrate_plan_check.py`
- `omp-plugin/scripts/phase_graph.py`
- `omp-plugin/scripts/phase_loop.py`
- `omp-plugin/scripts/plan_import_check.py`
