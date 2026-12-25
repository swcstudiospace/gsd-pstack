<!-- openwiki:v1 {"module":"omp-plugin/scripts (4/16)","sourcesHash":"64762e436d4886eec36168738693610f731f20f0dd43065040edc179603924c8","sourceSha":"9ad4a77ffe3e6715be8ee561b2285b28dfafc0e5","sources":["omp-plugin/scripts/dispatch_score.py","omp-plugin/scripts/dispatch_trace.py","omp-plugin/scripts/docs_ingest_inventory.py","omp-plugin/scripts/duet-poteto.sh","omp-plugin/scripts/duet_steer.py","omp-plugin/scripts/duet_ultrathink.py","omp-plugin/scripts/fanout_dispatch.py","omp-plugin/scripts/fsio.py"]} -->
# omp-plugin/scripts (4/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides command-line tools and shared helpers for scoring, tracing, inventorying, and bridging dispatch, fan-out, documentation, and Duet steering and planning state.

## Interface

- `omp-plugin/scripts/dispatch_score.py`: `FIXTURES`, `DIFF_FIXTURES`, `score_table`, `check_fixtures`, `dry_run_diff`, `self_test`, and `main` with `--self-test`, `--fixtures`, `--registry`, `--live`, `--dry-run-diff`, and `--json`; invoked as a script.
- `omp-plugin/scripts/dispatch_trace.py`: `collect`, `render_json`, `render_html`, `render_tui`, `self_test`, `main`, `TraceError`, and constants including `SCHEMA_VERSION`, `INVARIANTS`, and `KICKOFF_LINE1`; invoked with a positional `json`, `html`, or `tui` format.
- `omp-plugin/scripts/docs_ingest_inventory.py`: `extract_headings`, `extract_links`, `is_broken_link`, `inventory`, and `main` with repeatable `--root` and `--self-test`.
- `omp-plugin/scripts/duet-poteto.sh`: shell functions and subcommands `run`, `status`, `answer`, and `log`.
- `omp-plugin/scripts/duet_steer.py`: `Steer` with `open`, `read`, `close`, `status`, `sessions`, `send`, `message`, `receipts`, and `mark_read`, plus `repo_slug`, `BridgeError`, and `main` dispatching by subcommand name and arity.
- `omp-plugin/scripts/duet_ultrathink.py`: `plan`, `show`, `repos_root`, `project_dir`, `output_dir`, `write_private`, `planner_env`, `max_seconds`, `run_hook`, `spec_of`, `summarise`, and `main` with `plan|show <​project>`.
- `omp-plugin/scripts/fanout_dispatch.py`: `validate_assignment`, `unit_workbooks`, `resolve_binding`, `plan`, `dispatch`, `join`, `load_registry`, `self_test`, `main`, `FanoutError`, and `KICKOFF_LINE1`; CLI subcommands are `plan`, `dispatch`, and `join`.
- `omp-plugin/scripts/fsio.py`: `atomic_write`, `atomic_write_json`, `locked`, and `LockBusy`, imported by sibling scripts.

## Contracts

- `omp-plugin/scripts/dispatch_score.py` skips `runner.FALLBACK_TOOL`, keeps only scores above zero, sorts by descending score then registry index, compares fixture rankings for exact equality, and for dry-run differences drops `run_id` and `record_path` and snapshots the `.gsd/` tree before and after the dry run; `main` returns 0 on match and 1 otherwise, and `self_test` exits 1 on a failed check.
- `omp-plugin/scripts/dispatch_trace.py` confines string paths under the resolved repo, returns `None` for undecodable or missing reads, builds run-record paths only when tool and run id match `TOOL_RE` and `RUN_ID_RE`, judges invariants only over `bound` units, records unreadable manifests as problems, and returns 1 when `problems` is non-empty and 2 for a non-directory repo or negative `--limit`.
- `omp-plugin/scripts/docs_ingest_inventory.py` inventories only `DOC_SUFFIXES`, prunes dot-directories, does not follow symlinked directories, deduplicates by resolved path, marks a link broken only for relative targets whose stripped and decoded path does not exist, and returns 1 for unreadable files or broken links and 2 for missing roots or no documents.
- `omp-plugin/scripts/duet-poteto.sh` rejects project names not matching its regex or missing under the root with exit 2, and propagates the `omp` exit code from `run` via `PIPESTATUS`.
- `omp-plugin/scripts/duet_steer.py` requires a regular, non-empty token file with no group or other permission bits, removes `SUBSTRATE_TOKEN` from the child environment, validates project, task, surface, session, and directive patterns, enforces body limits of 4096 and 1024 characters, and maps `BridgeError.code` to exit codes 0, 1, 2, or 3.
- `omp-plugin/scripts/duet_ultrathink.py` rejects bad project names and a zero or non-digit `ULTRATHINK_MAX_TIME` as usage errors, kills the hook process group after a timeout, returns 4 when no context is produced with a status message, and raises a failure when the degraded marker is present after writing the plan.
- `omp-plugin/scripts/fanout_dispatch.py` requires a non-empty goal, unique unit ids and tool names matching `UNIT_ID_RE`, and non-empty tasks and verify commands; parks ambiguous, fallback, workbook-invalid, and same-tool-colliding units, pre-validates explicit tools before recording, returns 3 when the fan-out directory exists, validates verdicts before transitions, re-executes every manifest verify predicate without short-circuit, and leaves refused run records untransitioned.
- `omp-plugin/scripts/fsio.py` creates its temporary file with `O_EXCL` and an unpredictable name, derives mode by `lstat` when not given, fsyncs the file, optionally fsyncs the parent directory while tolerating `EINVAL` and `EOPNOTSUPP`, and raises `LockBusy` only for a held non-blocking flock; `locked` opens its sidecar with `O_NOFOLLOW`.

## Connections

- `omp-plugin/scripts/dispatch_score.py` inserts its own directory into `sys.path` and imports `runner` and `tool_registry`, calling `runner.score_tool`, `runner.dispatch`, `runner._fixture_registry`, and `tool_registry.load_registry`.
- `omp-plugin/scripts/dispatch_trace.py` imports `fsio`, loads `fanout_dispatch` and lazily `dispatch_events` as siblings, and reads manifests, run records, selection logs, kickoffs, assignments, workbooks, and event logs under the repo.
- `omp-plugin/scripts/docs_ingest_inventory.py` uses only the standard library and, in its self-test, invokes itself through `subprocess`.
- `omp-plugin/scripts/duet-poteto.sh` invokes `omp`, `poteto_flow.py`, and `hitl_queue.py`, and reads per-project `args.txt` under its runs directory.
- `omp-plugin/scripts/duet_steer.py` imports `fsio`, runs `bun` against the Substrate CLI under `SUBSTRATE_HOME`, and runs `git remote get-url origin` to derive the repository slug.
- `omp-plugin/scripts/duet_ultrathink.py` imports `fsio` and runs the Ultrathink checkout's `bin/run-bun` with `hooks/uplift.ts`, feeding the request through stdin.
- `omp-plugin/scripts/fanout_dispatch.py` loads `runner`, `tool_registry`, `superpowers_overlay`, and `skill_chains` as siblings, lazily loads `dispatch_events` for emission, and writes briefs and manifests under `.gsd/fanout-dispatch/`.

## Review notes

- Check any change to tie-breaking, fallback exclusion, `run_id`/`record_path` stripping, or tree snapshotting in `omp-plugin/scripts/dispatch_score.py` against fixture order and dry-run persistence.
- Check path confinement, allowlist patterns, bound-only judging, identity-keyed workbook text comparison, and control-character substitution in `omp-plugin/scripts/dispatch_trace.py` when manifest or rendering handling changes.
- Check suffix handling, resolved-path deduplication, root-relative link resolution, and unreadable-file accounting in `omp-plugin/scripts/docs_ingest_inventory.py`.
- Check project-name validation, argument arity, environment-variable handling, and token-file permission checks in `omp-plugin/scripts/duet-poteto.sh`, `omp-plugin/scripts/duet_steer.py`, and `omp-plugin/scripts/duet_ultrathink.py` when invocation or bridging changes.
- Check pre-validation ordering, parking reasons, per-workbook brief generation, verify-predicate sourcing, and terminal-run handling in `omp-plugin/scripts/fanout_dispatch.py` when binding or join logic changes.
- Check temporary-file exclusivity, mode selection, fsync behaviour, and lock refusal in `omp-plugin/scripts/fsio.py` when any on-disk state writer changes.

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
