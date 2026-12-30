<!-- openwiki:v1 {"module":"rust/gsd/src (3/4)","sourcesHash":"8d1673b3ee580ba98f6233013b6536ccfdc00d3d3e8eb7aca667011ba1b8c800","sourceSha":"0d2a173184b5f978ac36da8f7adce6b7cbb4f5f4","sources":["rust/gsd/src/plan_import_check.rs","rust/gsd/src/planning_health.rs","rust/gsd/src/planning_stats.rs","rust/gsd/src/pr_tidy_check.rs","rust/gsd/src/progress_report.rs","rust/gsd/src/pstack_docs_check.rs","rust/gsd/src/pyint.rs","rust/gsd/src/pyjson.rs"]} -->
# rust/gsd/src (3/4)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `rust/gsd/src` ports Python read-only checkers and shared Python-compatibility helpers to Rust, each emitting JSON to stdout without modifying the checked tree except where its interface says otherwise.

## Interface

- `rust/gsd/src/plan_import_check.rs`: `pub fn run(arguments: &[&[u8]]) -> ExitCode`; requires `--plan`, optional `--root`; prints `{accepted, conflicts}`.
- `rust/gsd/src/planning_health.rs`: `pub fn run(arguments: &[&[u8]]) -> ExitCode`; accepts operand `path`, `--root`, `--repo`, or `--planning`; prints `{root, issues, summary}` where summary holds `phase_dirs`, `roadmap_phases`, `dangling_refs`.
- `rust/gsd/src/planning_stats.rs`: `pub fn run(arguments: &[&[u8]]) -> ExitCode`; requires `--root`, optional `--commits-file`; prints `{findings, git, phases, plans, requirements, timeline}`.
- `rust/gsd/src/pr_tidy_check.rs`: `pub fn run(arguments: &[&[u8]]) -> ExitCode`; requires `--input`, optional `--max-files` (default 20) and `--max-diff` (default 400); prints `{counts, findings}`. It validates integer ceilings during argument parsing via `args::parse_checked`.
- `rust/gsd/src/progress_report.rs`: `pub fn run(arguments: &[&[u8]]) -> ExitCode`; requires `--root`; prints `{blockers, completed, in_progress, next}` with `next` nullable.
- `rust/gsd/src/pstack_docs_check.rs`: `pub fn run(arguments: &[&[u8]]) -> ExitCode`; requires last `--root` value; prints `{counts:{by_id}, findings}`.
- `rust/gsd/src/pyint.rs`: `pub(crate)` `MOST_DIGITS`, `Number = (usize, String)`, `number`, `parse`, `add`, `printed`.
- `rust/gsd/src/pyjson.rs`: `pub` `Value`, `Loaded`, `LoadError`, `dumps`, `dumps_unicode`, `loads`, `explain`, `dumps_line`; `Value::text`, `Value::count`, `Value::object`.

## Contracts

All `run` functions map `args::Parsed::Help` to `args::help`, argument errors to `args::usage_error`, and a successful print to `ExitCode::SUCCESS` upgraded to `args::FAILED` (1) when findings/conflicts/blockers exist; print failure returns the print code itself. `Stop::Unusable` maps to `args::USAGE` (2) and `Stop::Failed` to `args::FAILED` (1) in the checkers that define `Stop`; `pstack_docs_check.rs` has only a `Failed(String)` type and handles its usage cases inline.

`plan_import_check.rs` treats a missing/non-file plan, missing/non-directory root, unreadable or non-UTF-8 plan, malformed or entry-less JSON/Markdown plan, absent decision sources, and decision sources yielding no ids as `Unusable`; deeply nested JSON is `Failed`. Decision precedence is first-seen id wins across `STATE.md`, `CONTEXT.md`, `.planning/STATE.md`, `.planning/CONTEXT.md`, then per-phase `CONTEXT.md`/`STATE.md` under sorted `.planning/phases/` entries, deduplicated by resolved path. Duplicate plan ids with differing normalized text conflict and exclude that id from `accepted`.

`planning_health.rs` reports issues rather than failing for missing `ROADMAP.md`, empty roadmap phases, missing/phases-not-directory, duplicates, roadmap/directory mismatches, orphans, and dangling `STATE.md` references; cross-checks run only when roadmap and phase listing are both trusted/complete. Oversized phase numbers and unreadable entries become `Failed`.

`planning_stats.rs` turns missing roadmap/state into findings, not errors; malformed commits data, out-of-range years, and unreadable `--commits-file` are `Unusable`, while timestamp overflow and filesystem lookup failure are `Failed`. `progress_report.rs` similarly converts missing roadmap/state into blockers. `pr_tidy_check.rs` rejects non-object fixtures, missing or mistyped `title`/`body`/`files`, empty `path`, and negative or oversized counts as malformed; blockers are only `too_many_files`, `diff_too_large`, `generated_only_diff`, and `missing_test_change`.

`pyint.rs` caps digit strings at `MOST_DIGITS` (4300), normalizes leading zeros, and orders `Number` by digit count then digits. `pyjson.rs` rejects a leading BOM, enforces `MAX_DEPTH` 990 (`TooDeep`), caps integer digits at 4300, keeps last duplicate object key, and preserves lone surrogates as `Vec<​u32>` code points.

## Connections

Checkers depend on `crate::args` for parsing/help/exit codes, `crate::files` for path joining, existence, sorting, resolution, and walking, `crate::pyjson` for parsing/serialization, and `crate::pytext` for Python-like casing, whitespace, word, and decoding helpers. `plan_import_check.rs` also uses `crate::codebase_inventory::extension` and `crate::pyread`; `planning_health.rs` uses `crate::pyint` and `crate::pyread`; `planning_stats.rs` and `progress_report.rs` use `crate::roadmap`; `pr_tidy_check.rs` uses `crate::pyint` and `crate::pyread`; `pstack_docs_check.rs` uses the external `regex` crate with `LazyLock` patterns.

## Review notes

Check Python-fidelity edges when editing: surrogate handling through `Text = Vec<​u32>` and `pytext` casing, `re.IGNORECASE` letter equivalences in `plan_import_check.rs`, digit limits and `-0` handling in `pyint.rs` and callers, float date rounding in `planning_stats.rs`, sorting of conflicts/issues/findings before output, first-wins versus last-wins semantics for duplicate ids and repeated arguments, and permission-denied branches that skip entries instead of failing. Verify exit codes 0/1/2 separately for success-with-findings, usage errors, and failure paths, and run each file's inline `#[cfg(test)]` tests.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/plan_import_check.rs`
- `rust/gsd/src/planning_health.rs`
- `rust/gsd/src/planning_stats.rs`
- `rust/gsd/src/pr_tidy_check.rs`
- `rust/gsd/src/progress_report.rs`
- `rust/gsd/src/pstack_docs_check.rs`
- `rust/gsd/src/pyint.rs`
- `rust/gsd/src/pyjson.rs`
