<!-- openwiki:v1 {"module":"rust/gsd/src (3/6)","sourcesHash":"4835b73186d196f919778c17063854a29417ddbae19779947412a547989df196","sourceSha":"68d0913474160b075acb7ca403db83e50436c810","sources":["rust/gsd/src/nyquist_gap_audit.rs","rust/gsd/src/orchestrate_plan_check.rs","rust/gsd/src/plan_import_check.rs","rust/gsd/src/planning_health.rs","rust/gsd/src/planning_stats.rs","rust/gsd/src/pr_tidy_check.rs","rust/gsd/src/process.rs","rust/gsd/src/progress_report.rs","rust/gsd/src/pstack_docs_check.rs"]} -->
# rust/gsd/src (3/6)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements read-only `gsd` audit, check, and report subcommands, plus a timeout-bounded subprocess helper.

## Interface

No caller is shown in the given sources; each command file exposes `pub fn run(arguments: &[&[u8]]) -> ExitCode`.

- `rust/gsd/src/nyquist_gap_audit.rs`: `run` parses `--phase-dir` and prints `{phase, checks, gaps}`.
- `rust/gsd/src/orchestrate_plan_check.rs`: `run` parses `--root` and prints `{adapters, findings}`.
- `rust/gsd/src/plan_import_check.rs`: `run` parses `--plan` and optional `--root` (default `.`) and prints `{accepted, conflicts}`.
- `rust/gsd/src/planning_health.rs`: `run` parses optional operand `path`, `--root`, `--repo`, `--planning` and prints `{root, issues, summary}`.
- `rust/gsd/src/planning_stats.rs`: `run` parses `--root` and optional `--commits-file` and prints `{findings, git, phases, plans, requirements, timeline}`.
- `rust/gsd/src/pr_tidy_check.rs`: `run` parses `--input`, `--max-files`, `--max-diff` and prints `{counts, findings}`.
- `rust/gsd/src/progress_report.rs`: `run` parses `--root` and prints `{blockers, completed, in_progress, next}`.
- `rust/gsd/src/pstack_docs_check.rs`: `run` takes the last parsed value as `--root` and prints `{counts: {by_id}, findings}`.
- `rust/gsd/src/process.rs`: `pub(crate) fn capture(command: &​mut Command, limit: Duration) -> io::Result<​Option<​Output>>`; no caller is shown.

## Contracts

Common exit behaviour in the command files is `0` for printed success with no finding/blocker/gap, `1` when a report has findings/blockers/gaps or a `Stop::Failed` path occurs, and `2` for `Stop::Unusable`, missing or empty required values, and usage errors routed through `args`. If printing itself fails, that `ExitCode` is returned unchanged.

`rust/gsd/src/nyquist_gap_audit.rs` classifies directory entries by upper-cased suffix into source, validation, or execution files; a requirement is `covered` if any validation file mentions it word-bounded, `gap` if none mentions it, otherwise `unproven`; `proven` requires non-empty `checks` and empty `gaps`. `rust/gsd/src/orchestrate_plan_check.rs` prefers `contract.json` per adapter, records `malformed_contract` but still uses its parsed contract, otherwise scans non-excluded source suffixes for `stdin`, `stdout`/`console.log`, and literal exit codes in `0..=255`. `rust/gsd/src/plan_import_check.rs` upper-cases ids, normalizes entry text for comparison, emits a conflict for differing duplicate plan ids and for plan text differing from the first-seen decision for that id, and excludes any conflicted id from `accepted`. `rust/gsd/src/planning_health.rs` cross-checks roadmap against phase directories only when the roadmap is trusted and the phase listing is complete, counts `missing_state_ref` issues as dangling, and sorts issues before reporting. `rust/gsd/src/planning_stats.rs` treats malformed commits data, unreadable commits files, and oversized phase numbers via its `Unusable`/`Failed` split, and derives `git` as `null` without a commits file. `rust/gsd/src/pr_tidy_check.rs` validates fixture shape, non-empty path, and non-negative integer `added`/`deleted` before checking; blockers are `too_many_files`, `diff_too_large`, `generated_only_diff`, and `missing_test_change`, while blank title/body, missing summary marker, missing test mention, and `empty_diff` are warnings. `rust/gsd/src/progress_report.rs` selects `next` from the first incomplete roadmap phase and marks the report blocked by any collected blocker string. `rust/gsd/src/pstack_docs_check.rs` sorts findings, aggregates `counts.by_id` from those findings, and returns `missing_pstack_tree` as a finding rather than an error when the tree is absent. `rust/gsd/src/process.rs` waits for both output pipes and the child; on timeout it kills the child, waits for it, and returns `Ok(None)`.

## Connections

The command files depend on `crate::args` for parsing, help, printing, and usage errors; `crate::files` for path, directory, listing, walking, and stat operations; `crate::pyjson` for JSON values and printing; and `crate::pytext` for Python-like text, case, newline, and decoding helpers. `rust/gsd/src/orchestrate_plan_check.rs`, `rust/gsd/src/plan_import_check.rs`, and `rust/gsd/src/planning_health.rs` also use `crate::pyread`; `rust/gsd/src/planning_health.rs`, `rust/gsd/src/planning_stats.rs`, and `rust/gsd/src/pr_tidy_check.rs` use `crate::pyint`; `rust/gsd/src/planning_stats.rs` and `rust/gsd/src/progress_report.rs` use `crate::roadmap`; `rust/gsd/src/plan_import_check.rs` uses `crate::codebase_inventory::extension`; `rust/gsd/src/pstack_docs_check.rs` uses the external `regex` crate and additionally `crate::files::normpath` and `parent`. `rust/gsd/src/process.rs` depends only on `std` process, I/O, threading, channel, and time facilities.

## Review notes

Check repeated-argument handling, because several `run` implementations take the last matching value and filter out empty values. Check Python-parity edge cases in `rust/gsd/src/nyquist_gap_audit.rs`, `rust/gsd/src/plan_import_check.rs`, and `rust/gsd/src/pstack_docs_check.rs`: Unicode word boundaries, upper/lower mapping, surrogate-carrying `Vec<​u32>` text, backtracking in id patterns, and digit-length limits. Check sort order whenever new finding, conflict, blocker, or issue codes are added, since reports sort tuples containing code/id, path, and detail. Check that `contract.json` precedence in `rust/gsd/src/orchestrate_plan_check.rs` and first-decision-wins insertion in `rust/gsd/src/plan_import_check.rs` remain intact. Check that any new filesystem access preserves the existing mapping between unreadable, missing, malformed, `Unusable`, and `Failed` outcomes.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/nyquist_gap_audit.rs`
- `rust/gsd/src/orchestrate_plan_check.rs`
- `rust/gsd/src/plan_import_check.rs`
- `rust/gsd/src/planning_health.rs`
- `rust/gsd/src/planning_stats.rs`
- `rust/gsd/src/pr_tidy_check.rs`
- `rust/gsd/src/process.rs`
- `rust/gsd/src/progress_report.rs`
- `rust/gsd/src/pstack_docs_check.rs`
