<!-- openwiki:v1 {"module":"rust/gsd/src (1/3)","sourcesHash":"76e1d63b57cfd8b769c9e98b768b522849ec49bc57043c5b8a88b983feb7cd42","sourceSha":"ec117dc7001645a4ee0d07b914ed0c0f910e5425","sources":["rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/cli_agent_lint.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/cursor_sdk_scan.rs","rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs"]} -->
# rust/gsd/src (1/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `rust/gsd/src` contains Rust ports of Python subcommand scripts behind the `gsd` binary, plus the shared argument, path, and reporting helpers used to reproduce their output and exit codes.

## Interface

`rust/gsd/src/main.rs` collects `std::env::args_os` as byte slices in `main() -> ExitCode`, dispatches the first argument to a subcommand `run(rest)`, routes `-h`/`--help` to `args::help(HELP)`, an unknown name to `args::usage_error`, and no argument to `args::warn(HELP)` with `USAGE`. `rust/gsd/src/lib.rs` declares the public modules described here plus `marketplace_inventory`, `milestone_close_check`, `new_plugin_pr_check`, `nyquist_gap_audit`, `planning_stats`, `progress_report`, `pstack_docs_check`, `pyjson`, `pytext`, `verification_map_check`, and private `pyregex` and `roadmap`.

`rust/gsd/src/args.rs` exports constants `FAILED = 1` and `USAGE = 2`; functions `print`, `print_bytes`, `help`, `warn`, `printable`, `usage_error`, `parse`, `is_value`, and `split_attached`; types `Spec { values, flags, python_only, operand }`, `Parsed::{Help, Values}`, and `Unusable`. Every shown subcommand exposes `pub fn run(arguments: &[&[u8]]) -> ExitCode` and calls `args::parse` with its own `SPEC` and `HELP`: `bench_claim_check::run` in `rust/gsd/src/bench_claim_check.rs`, `cli_agent_lint::run` in `rust/gsd/src/cli_agent_lint.rs`, `codebase_inventory::run` in `rust/gsd/src/codebase_inventory.rs`, `cursor_sdk_scan::run` in `rust/gsd/src/cursor_sdk_scan.rs`, `docs_ingest_inventory::run` in `rust/gsd/src/docs_ingest_inventory.rs`, and `harness_drift::run` in `rust/gsd/src/harness_drift.rs`. `codebase_inventory::extension` is reused by the bench, cursor, and docs ports. `rust/gsd/src/files.rs` provides `pure`, `join`, `parent`, `name`, `sorted_names`, `normpath`, `resolve`, `stat`, `is_dir`, `is_file`, and `walk`, called throughout the ports.

## Contracts

`args::parse` defers unknown arguments so a later `-h`/`--help` still returns `Parsed::Help`; `-h` with attached non-`=` text also returns `Help`. Values are collected in order, and callers that search in reverse make the last occurrence win. `python_only` names count as known options when deciding whether the next argument is a value, so they are never swallowed as another option's value. A flag given `=value` fails with `"takes no value"`, a missing option value with `"expected one argument"`, and any leftover with `"unrecognized argument"`. At most one operand is taken, including after `--`; a `--` immediately after the operand consumes one following argument as unknown. `is_value` treats a non-dash argument, a lone `-`, a negative number, or text containing a space as a value unless it names a known option whole, as `name=value`, or as a one-letter prefix. `printable` replaces ASCII control bytes with `?` before lossy UTF-8 conversion. `print`/`print_bytes` return `FAILED` on stdout write or flush error; `warn` ignores stderr errors.

Each command returns `USAGE` for parse and usage-level input errors, prints its JSON report to stdout, and maps its own domain result to `FAILED`: unproven claims in `bench_claim_check.rs`, blocker findings in `cli_agent_lint.rs`, any finding in `codebase_inventory.rs`, broken links or unreadable documents in `docs_ingest_inventory.rs`. Internal `Stop::Unusable` maps to `USAGE` and `Stop::Failed` to `FAILED` where that enum exists. `cursor_sdk_scan.rs` always completes a successful scan with the print result, including when findings exist. `harness_drift.rs` has no findings-based failure: only an unreadable path produces `FAILED`. Text is carried as `Vec<​u32>` code points in several ports, preserving lone surrogates from JSON instead of dropping them at parse time.

## Connections

The ports depend on internal `crate::args`, `crate::files`, `crate::pyjson` (`loads`, `dumps`, `dumps_unicode`, `Loaded`, `LoadError`, `Value`), and `crate::pytext` helpers for decoding, stripping, line splitting, and Python-compatible spacing. `codebase_inventory.rs` also uses `gsd_run::pyfmt::repr_bytes`. External crates shown are `regex` for the fixed `LazyLock` patterns, whose construction panics via `expect` on an invalid pattern, and `sha2` for SHA-256 digests in `docs_ingest_inventory.rs` and `harness_drift.rs`. Filesystem and process access go through `std::fs`, `std::io`, `std::path`, and Unix `OsStrExt`/`OsStringExt`, so paths are handled as raw bytes.

## Review notes

Check any change to a `SPEC` for parity across `values`, `flags`, and `python_only`, since misclassification changes whether the next argument is consumed as a value. Check exit-code paths separately from stdout success, because several `run` functions only apply `FAILED` when printing succeeded. In `files.rs`, verify `pure`, `join`, `normpath`, and `resolve` against double-slash, `.`/`..`, missing-tail, and symlink-loop cases; `stat` deliberately returns errors other than not-found, not-a-directory, and `ELOOP` rather than treating them as absence. In the scanning ports, check ordering (`BTreeMap`, sorted names, code-point ordering), surrogate handling through `pyjson`/`pytext`, and that directory walks skip `.git`, symlinks to directories, and unreadable directories exactly as each file's own code specifies, because those choices differ between ports.

<!-- openwiki:generated -->

## Files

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
