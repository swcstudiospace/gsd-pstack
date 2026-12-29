<!-- openwiki:v1 {"module":"rust/gsd/src (1/3)","sourcesHash":"2deb8ed3ad7d3f6465acd8308932b97cf4ecc4a093651c400436431cfd860363","sourceSha":"09b8b051c4c0c4e8fdf30c12da0b884d3bf1700a","sources":["rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/cli_agent_lint.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/cursor_sdk_scan.rs","rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs"]} -->
# rust/gsd/src (1/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides the `gsd` binary, shared argument and path handling for its subcommands, and several read-only check and inventory subcommands.

## Interface

- `rust/gsd/src/main.rs` exposes `main() -> ExitCode`, dispatching the first argument as a byte string to one of sixteen subcommand `run` functions; `-h`/`--help` prints top-level help, an unknown name calls `args::usage_error`, and no argument warns with the help text and returns `args::USAGE`.
- `rust/gsd/src/lib.rs` declares the public modules seen here — `args`, `bench_claim_check`, `cli_agent_lint`, `codebase_inventory`, `cursor_sdk_scan`, `docs_ingest_inventory`, `files`, `harness_drift` — alongside other subcommand modules whose sources are not shown here.
- Each shown subcommand exposes `run(arguments: &[&[u8]]) -> ExitCode`: `bench_claim_check::run`, `cli_agent_lint::run`, `codebase_inventory::run`, `cursor_sdk_scan::run`, `docs_ingest_inventory::run`, and `harness_drift::run` in their respective files under `rust/gsd/src/`.
- `rust/gsd/src/args.rs` exports `FAILED` (`1`), `USAGE` (`2`), `print`, `print_bytes`, `help`, `warn`, `printable`, `usage_error`, `Spec`, `Parsed`, `Unusable`, `parse`, `parse_checked`, `is_value`, and `split_attached`.
- `rust/gsd/src/files.rs` exports `resolve`, `is_dir`, `is_file`, and `walk` publicly, plus crate-internal `pure`, `join`, `parent`, `name`, `sorted_names`, `normpath`, and `stat`; `rust/gsd/src/codebase_inventory.rs` also exports the crate-internal `extension`.

## Contracts

- `args::parse` treats `-h` and `--help` as always present, defers unknown arguments so a later `--help` still returns `Parsed::Help`, returns `("unrecognized argument", …)`, `("expected one argument", …)`, `("takes no value", …)`, or `("invalid value", …)` errors, and accepts at most one operand, including after `--`.
- `args::print` and `args::print_bytes` return success only when writing and flushing stdout succeeds, otherwise `FAILED`; `args::warn` discards stderr write results; `args::usage_error` writes `"{command}: error: {message}: {printable(argument)}"` to stderr and returns `USAGE`. `args::printable` replaces every ASCII control byte with `?` and lossily converts the rest from UTF-8.
- `bench_claim_check::run` in `rust/gsd/src/bench_claim_check.rs` requires non-empty `--claims` and `--root` values, prints a JSON report, and returns `FAILED` after a successful print when any claim is unproven; malformed or empty claims input maps to `USAGE`, and over-deep JSON maps to `FAILED`.
- `cli_agent_lint::run` in `rust/gsd/src/cli_agent_lint.rs` reads `--input`/`--help-file` files in spec order, else stdin when it is not a terminal, and returns `FAILED` only when blocker findings exist after a successful print.
- `codebase_inventory::run` in `rust/gsd/src/codebase_inventory.rs` requires a directory `--root`, never descends into `.git` directories or submodule directories, records symlink and unreadable-entry findings instead of descending, and returns `FAILED` when findings exist or a path cannot be read.
- `cursor_sdk_scan::run` in `rust/gsd/src/cursor_sdk_scan.rs` returns the result of `args::print_bytes` for a completed scan regardless of finding count, with input errors at `USAGE` and over-deep JSON or unwritable output paths at `FAILED`.
- `docs_ingest_inventory::run` in `rust/gsd/src/docs_ingest_inventory.rs` returns `USAGE` when no `--root` is given, a root is missing, or no documents are found, and `FAILED` after printing when broken links or unreadable documents were counted.
- `harness_drift::run` in `rust/gsd/src/harness_drift.rs` returns the print result on success and `FAILED` with `cannot read {path}` when a root, inventory, or digest read fails; differing inventories alone do not change the exit code.
- `files::stat` returns `Ok(None)` only for not-found, not-a-directory, or link-loop errors and propagates other errors with the path; `files::resolve` returns `Err` when the resolved path reports a link loop.

## Connections

- The shown subcommands depend on `crate::args` for parsing and output, `crate::files` for path handling, `crate::pyjson` for JSON load and dump operations, and `crate::pytext` for code-point decoding and text helpers; `bench_claim_check`, `cursor_sdk_scan`, and `docs_ingest_inventory` also use `codebase_inventory::extension`.
- `rust/gsd/src/codebase_inventory.rs` additionally uses `gsd_run::pyfmt::repr_bytes`; `bench_claim_check`, `cli_agent_lint`, `cursor_sdk_scan`, and `docs_ingest_inventory` use the `regex` crate through `LazyLock` patterns, and `docs_ingest_inventory` and `harness_drift` use `sha2::Sha256`.
- All shown code is Unix-specific in places, using `std::os::unix::ffi::{OsStrExt, OsStringExt}` to treat arguments and paths as raw bytes.

## Review notes

- Check `parse_checked` changes against the ordering between immediate `invalid value` errors, deferred unknown arguments, `-h` prefix handling, attached `name=value` values, and the single-operand and trailing `--` cases.
- Check exit-code changes where a failed stdout print must override a would-be success or finding-based code, and where `Stop::Unusable` versus `Stop::Failed` is selected.
- Check ordering changes: inventories and findings sort by decoded code points (`Vec<​u32>`), not by raw bytes.
- Check symlink behaviour in `files::resolve`, `codebase_inventory::Inventory::link`, and the walk functions, since each handles loops, escaping roots, and unreadable directories differently.
- Check surrogate and non-UTF-8 handling when touching `pytext` conversions, `printable`, or JSON string construction, since paths and claim text are carried as code points.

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
