<!-- openwiki:v1 {"module":"rust/gsd/src (1/4)","sourcesHash":"9eef57e79b8eb369076146fba1ae383697538af14e2a03651745f5d0b770975f","sourceSha":"919ee10b1affb7fb622ec0cd8b0fb1bb1221ff3c","sources":["rust/gsd/src/ai_spec_check.rs","rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/cli_agent_lint.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/cursor_sdk_scan.rs","rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs"]} -->
# rust/gsd/src (1/4)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase is the Rust `gsd` binary and shared support code that dispatch and implement ported read-only checking subcommands.

## Interface

- `rust/gsd/src/main.rs` matches the first argument as bytes against subcommand names and calls that module's `run(rest)`; it calls `args::help` for `-h`/`--help`, and `args::usage_error` for an unknown subcommand.
- `rust/gsd/src/lib.rs` exposes `ai_spec_check`, `args`, `bench_claim_check`, `cli_agent_lint`, `codebase_inventory`, `cursor_sdk_scan`, `docs_ingest_inventory`, `files`, `harness_drift`, and other named modules, while keeping `pyint`, `pyread`, `pyregex`, `roadmap`, and `workbook_table` private.
- `rust/gsd/src/ai_spec_check.rs`, `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, `rust/gsd/src/codebase_inventory.rs`, `rust/gsd/src/cursor_sdk_scan.rs`, `rust/gsd/src/docs_ingest_inventory.rs`, and `rust/gsd/src/harness_drift.rs` each export `pub fn run(arguments: &[&[u8]]) -> ExitCode`.
- `rust/gsd/src/args.rs` exports `FAILED` (`1`), `USAGE` (`2`), `print`, `print_bytes`, `help`, `warn`, `printable`, `usage_error`, `Spec`, `Parsed`, `Unusable`, `parse`, `parse_checked`, `parse_words`, `is_value`, and `split_attached`.
- `rust/gsd/src/files.rs` exports `resolve`, `is_dir`, `is_file`, and `walk` publicly, and `pure`, `join`, `parent`, `name`, `sorted_names`, `normpath`, and `stat` as `pub(crate)`. `rust/gsd/src/codebase_inventory.rs` also exposes `extension` as `pub(crate)`.

## Contracts

- In `rust/gsd/src/args.rs`, unknown arguments are recorded and reported only after scanning, so a later `--help` can still return help; `-h` with attached non-`=` text returns help immediately, options in `python_only` are recognized but not returned as values, and value options reject a following argument unless `is_value` accepts it.
- Callers that use `last`-style lookups take the final occurrence of a value option; `rust/gsd/src/bench_claim_check.rs` also treats an empty final value as absent for `--claims` and `--root`.
- Most shown subcommands map internal `Stop::Unusable` to exit `2` and `Stop::Failed` to exit `1`; `rust/gsd/src/cli_agent_lint.rs` and `rust/gsd/src/cursor_sdk_scan.rs` use the same split for input and nested-JSON failures.
- `rust/gsd/src/ai_spec_check.rs` prints a JSON report with `spec_present: false` when the spec file is absent, then returns `1` if printing succeeded; individual claims become `unchecked` without review rows, `missing` without a matching row, and `implemented-and-evidenced` only when `evidence` resolves a token to a file under the resolved root.
- `rust/gsd/src/bench_claim_check.rs` returns `1` after printing when any claim is not `evidenced`; `backed` requires the resolved evidence path to start with the resolved root and satisfy `is_file`.
- `rust/gsd/src/cli_agent_lint.rs` returns `1` after printing only when a blocker finding exists; missing text-shape rules are accumulated as warnings except the interactive-default rule, which is a blocker.
- `rust/gsd/src/codebase_inventory.rs` returns `1` after printing when `findings` is non-empty; `rust/gsd/src/docs_ingest_inventory.rs` returns `1` after printing when broken-link or unreadable counts are positive, and `2` when no roots are given, a root does not exist, or no documents are found.
- `rust/gsd/src/harness_drift.rs` returns the result of printing its diff report; differing, only-in-source, and only-in-mirror entries do not themselves change the exit code, while an unreadable path returns `1`.
- `rust/gsd/src/files.rs` treats `NotFound`, `NotADirectory`, and link-loop errors from `stat` as absence, propagates other metadata errors with the path, and `resolve` returns an error path for link loops detected during resolution.

## Connections

- Subcommands depend on `crate::args` for parsing and output, `crate::files` for path normalization, resolution, stat, and walking, `crate::pyjson` for JSON values and parsing, and `crate::pytext` for text decoding, spacing, line splitting, and newline handling.
- `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cursor_sdk_scan.rs`, and `rust/gsd/src/docs_ingest_inventory.rs` use `extension` from `rust/gsd/src/codebase_inventory.rs`; that file also uses `gsd_run::pyfmt`.
- Shown code uses `std` filesystem, process, IO, collections, and Unix `OsStr` byte APIs, plus `regex` in the lint, bench, cursor, and docs modules and `sha2` in the codebase, docs, and harness modules.

## Review notes

- Check changes to parsing in `rust/gsd/src/args.rs` against operand, `--`, attached `=value`, `-h`, negative-number-like values, and late `--help` cases, because all shown subcommands share that parser.
- Check changes to section aliases, claim extraction, evidence matching, regexes, suffix lists, heading/link rules, or masking logic against the inline `#[cfg(test)]` cases in the same file, since output strings and statuses are derived from those exact matchers.
- Check path changes for resolved-root containment, symlink-loop handling, hidden `.git` handling, skipped-directory handling, and ordering by decoded code points.
- Check JSON changes for key names, ordered versus object construction, surrogate/code-point handling (`Vec<​u32>` text), and whether a failure is printed as a report with exit `1` or warned to stderr with exit `2`.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/ai_spec_check.rs`
- `rust/gsd/src/args.rs`
- `rust/gsd/src/bench_claim_check.rs`
- `rust/gsd/src/cli_agent_lint.rs`
- `rust/gsd/src/codebase_inventory.rs`
- `rust/gsd/src/cursor_sdk_scan.rs`
- `rust/gsd/src/docs_ingest_inventory.rs`
- `rust/gsd/src/files.rs`
- `rust/gsd/src/harness_drift.rs`
- `rust/gsd/src/lib.rs`
- `rust/gsd/src/main.rs`
