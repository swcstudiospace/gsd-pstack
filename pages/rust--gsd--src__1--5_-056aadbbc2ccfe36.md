<!-- openwiki:v1 {"module":"rust/gsd/src (1/5)","sourcesHash":"3c5f2e6d1a2f3951af6d52ead25019528f76bc581c78541a55237e511ee4f175","sourceSha":"87b9765e0fc27d8acb59e6e0f875d4945c54a1f8","sources":["rust/gsd/src/ai_spec_check.rs","rust/gsd/src/argparse.rs","rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/capture_queue.rs","rust/gsd/src/cli_agent_lint.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/cursor_sdk_scan.rs"]} -->
# rust/gsd/src (1/5)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module contains Rust implementations of several `gsd` subcommands plus shared command-line parsing helpers.

## Interface

- `rust/gsd/src/ai_spec_check.rs`, `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, `rust/gsd/src/codebase_inventory.rs`, and `rust/gsd/src/cursor_sdk_scan.rs` each export `pub fn run(arguments: &[&[u8]]) -> ExitCode`, parsing their own `args::Spec` via `args::parse` from `rust/gsd/src/args.rs`.
- `rust/gsd/src/capture_queue.rs` instead exports `run` over a static `Parser` from `rust/gsd/src/argparse.rs`, with subcommands `add`, `list`, `promote`, and `close`.
- `rust/gsd/src/args.rs` exports `print`, `print_bytes`, `help`, `warn`, `printable`, `usage_error`, `parse`, `parse_checked`, `parse_words`, `Spec`, `Parsed`, `Unusable`, and constants `FAILED = 1` and `USAGE = 2`.
- `rust/gsd/src/argparse.rs` is crate-internal: `Parser::parse` returns `Given` or `Stop::{Help, Refused}`; `Argument` builders cover `flag`, `option`, `positional`, `choices`, `required`, and `typed`.
- `rust/gsd/src/codebase_inventory.rs` also exports crate-internal `extension`, reused by `rust/gsd/src/bench_claim_check.rs` and `rust/gsd/src/cursor_sdk_scan.rs`. No caller of the `run` functions appears in the given sources.

## Contracts

- Usage failures route through `args::usage_error` or `Stop::Refused` and exit 2; operational failures exit 1; success exits 0. In `rust/gsd/src/ai_spec_check.rs` a missing spec still prints a report with `spec_present: false` and all sections absent, then exits 1 if printing succeeded. In `rust/gsd/src/bench_claim_check.rs` exit 1 means at least one claim is `unproven`; exit 0 requires every claim `evidenced`.
- `rust/gsd/src/args.rs` defers unknown arguments so a later `--help` still wins, except that an invalid typed value returns immediately. Repeated options are kept in order; consumers taking `last` get the final occurrence.
- `rust/gsd/src/ai_spec_check.rs` matches nine canonical sections by normalized heading aliases, takes first match per section, and extracts evaluation claims from the first table's rows or, failing that, bullets. A claim is `implemented-and-evidenced` only when the review row is `covered` and `evidence` resolves a path token to a file whose resolved path strips the repo root prefix.
- `rust/gsd/src/bench_claim_check.rs` counts a claim evidenced only when its evidence path resolves under the resolved root and `is_file` holds.
- `rust/gsd/src/capture_queue.rs` appends JSONL records under an exclusive lock on `<​store>.lock`; `latest` keeps the last record per `id`, `next_id` returns `S-` plus one above the largest trailing number among `S-` ids, and `change` refuses unknown or non-`open` ids.
- `rust/gsd/src/cli_agent_lint.rs` reports missing rule patterns as `warning` and only `cli/interactive-default` as `blocker`; exit 1 occurs exactly when a blocker was reported.
- `rust/gsd/src/codebase_inventory.rs` skips directories named `.git`, records directories containing a `.git` file as submodules without descending, and turns symlinks escaping the root, loops, and broken links into findings rather than following them.
- `rust/gsd/src/cursor_sdk_scan.rs` scans only `.ts`/`.js`/`.mjs` suffixes and only files where an `@​cursor/sdk` import survives string/comment masking; masking preserves byte length and newline positions.

## Connections

- All subcommands depend on `crate::args` for output and exit codes, and most on `crate::files` (`is_file`, `is_dir`, `join`, `pure`, `resolve`) and `crate::pyjson`/`crate::pytext` for JSON emission and Python-compatible text handling.
- `rust/gsd/src/capture_queue.rs` additionally uses `crate::argparse`, `crate::pyint`, and `std::fs::File::lock`.
- `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, and `rust/gsd/src/cursor_sdk_scan.rs` depend on the `regex` crate with lazily built static patterns; `rust/gsd/src/codebase_inventory.rs` depends on `gsd_run::pyfmt` for path `repr`.

## Review notes

- Check any change to `rust/gsd/src/args.rs` or `rust/gsd/src/argparse.rs` against the inline `#[cfg(test)]` tables, since ordering of help, invalid values, `--`, and unknown arguments is load-bearing for every subcommand.
- Check path handling in `evidence`, `backed`, `link`, and `collect` for containment after resolution, not before.
- Check changes to heading, table, bullet, and path-token parsing in `rust/gsd/src/ai_spec_check.rs` and evidence extraction in `rust/gsd/src/bench_claim_check.rs` against their pattern tests, and masking changes in `rust/gsd/src/cursor_sdk_scan.rs` against byte-offset alignment between masked and original text.
- Check `rust/gsd/src/capture_queue.rs` changes for lock scope covering both ID allocation and append, and for `close`/`promote` still refusing blank values before any append.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/ai_spec_check.rs`
- `rust/gsd/src/argparse.rs`
- `rust/gsd/src/args.rs`
- `rust/gsd/src/bench_claim_check.rs`
- `rust/gsd/src/capture_queue.rs`
- `rust/gsd/src/cli_agent_lint.rs`
- `rust/gsd/src/codebase_inventory.rs`
- `rust/gsd/src/cursor_sdk_scan.rs`
