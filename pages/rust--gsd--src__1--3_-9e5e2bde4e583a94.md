<!-- openwiki:v1 {"module":"rust/gsd/src (1/3)","sourcesHash":"fdae4e115e7692ca72e7a323e79c91451627a9f8ed5d5ceb83e1e54bd02ca888","sourceSha":"0ecff0b2695cba5b6d909000287b522bbba5e5e3","sources":["rust/gsd/src/ai_spec_check.rs","rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/cli_agent_lint.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/cursor_sdk_scan.rs","rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs"]} -->
# rust/gsd/src (1/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase is a set of Rust subcommands under `rust/gsd/src` that parse Python-style arguments, inspect files read-only, and emit JSON reports with shared exit-code handling.

## Interface

- `rust/gsd/src/main.rs` exposes `main()`, which dispatches the first byte argument to one subcommand `run(rest)`; unknown names call `args::usage_error`, no argument writes `HELP` to stderr and returns `args::USAGE`, and `-h`/`--help` calls `args::help`.
- `rust/gsd/src/lib.rs` declares the public modules shown in the dispatch, including `ai_spec_check`, `args`, `bench_claim_check`, `cli_agent_lint`, `codebase_inventory`, `cursor_sdk_scan`, `docs_ingest_inventory`, `files`, `harness_drift`, `pyjson`, and `pytext`.
- Each shown subcommand exposes `pub fn run(arguments: &[&[u8]]) -> ExitCode`: `rust/gsd/src/ai_spec_check.rs`, `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, `rust/gsd/src/codebase_inventory.rs`, `rust/gsd/src/cursor_sdk_scan.rs`, `rust/gsd/src/docs_ingest_inventory.rs`, and `rust/gsd/src/harness_drift.rs`.
- `rust/gsd/src/args.rs` exports `FAILED = 1`, `USAGE = 2`, `Spec`, `Parsed`, `Unusable`, `parse`, `parse_checked`, `is_value`, `split_attached`, `print`, `print_bytes`, `help`, `warn`, `printable`, and `usage_error`; subcommands call `parse` with their own `SPEC`, then take the last occurrence of each value option.
- `rust/gsd/src/files.rs` exports `resolve`, `is_dir`, `is_file`, and `walk`, plus crate-internal `pure`, `join`, `parent`, `name`, `sorted_names`, `normpath`, and `stat`; `rust/gsd/src/codebase_inventory.rs` also exposes crate-internal `extension`, reused by `bench_claim_check`, `cursor_sdk_scan`, and `docs_ingest_inventory`.

## Contracts

- `args::parse_checked` in `rust/gsd/src/args.rs` returns `Parsed::Help` for `-h`/`--help` forms, records values in order, reports unknown arguments only after scanning, and returns errors such as `expected one argument`, `invalid value`, `takes no value`, or `unrecognized argument`; `usage_error` sanitizes control bytes through `printable` and returns exit code 2.
- `args::print` and `args::print_bytes` return `SUCCESS` only after write and flush succeed, otherwise `FAILED`; `warn` ignores stderr write failure.
- In `rust/gsd/src/files.rs`, `pure` collapses empty and `.` parts while preserving exactly two leading slashes, `join` replaces the base when the remainder starts with `/`, and `resolve` walks path parts and symlink targets itself, returning `Err(resolved)` when final metadata reports `ELOOP`.
- `files::stat` maps `NotFound`, `NotADirectory`, and `ELOOP` to `Ok(None)` and returns other metadata errors as `Err((path, error))`; `is_dir` and `is_file` turn that error into `Err(path)`.
- Exit-code behaviour differs by command in code: `ai_spec_check::run` returns `FAILED` when the printed report has `spec_present == false`; `bench_claim_check::run` returns `FAILED` when not every claim is evidenced; `cli_agent_lint::run` returns `FAILED` when a blocker finding exists; `codebase_inventory::run` returns `FAILED` when findings are non-empty; `docs_ingest_inventory::run` returns `FAILED` when broken or unreadable counts are non-zero and `USAGE` when no documents are found; `cursor_sdk_scan::run` returns the stdout write result for a completed scan; `harness_drift::report` returns `FAILED` only when `build` yields an unreadable path.

## Connections

- All shown commands depend on `crate::args`; most also depend on `crate::files`, `crate::pyjson`, and `crate::pytext` for path handling, JSON values, and code-point text handling.
- `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, `rust/gsd/src/cursor_sdk_scan.rs`, and `rust/gsd/src/docs_ingest_inventory.rs` use `regex::Regex` with `std::sync::LazyLock` patterns.
- `rust/gsd/src/codebase_inventory.rs` uses `gsd_run::pyfmt` for Python-style path repr in error details; `rust/gsd/src/docs_ingest_inventory.rs` and `rust/gsd/src/harness_drift.rs` use `sha2::Sha256`.
- Several modules use Unix-only byte paths through `std::os::unix::ffi::OsStrExt` or `OsStringExt`.

## Review notes

- Check changes in `rust/gsd/src/args.rs` and `rust/gsd/src/files.rs` against every subcommand, because option-value detection, `pure`/`join` normalization, and `resolve`/`stat` error mapping affect parsing, evidence lookup, containment checks, and reported paths.
- Check sorting and text changes carefully: multiple files order names as `Vec<​u32>` code points from `pytext::decode`, and `cursor_sdk_scan::mask` must preserve byte length and newline positions while blanking strings and comments.
- Check stdin and terminal branches in `cli_agent_lint::read_all` and `cursor_sdk_scan::sources`, required-option handling, empty-value filtering, and the exact mapping among `Stop::Unusable`, `Stop::Failed`, `args::USAGE`, and `args::FAILED` before accepting behaviour changes.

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
