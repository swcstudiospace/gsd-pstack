<!-- openwiki:v1 {"module":"rust/gsd","sourcesHash":"3b99ce9459edf1dae2bcfbff612920a9b7cea3d394504d8a99639310788cd5e5","sourceSha":"0770ae77128fb766f9b6092ee1d5c8ccc2820a2d","sources":["rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/cli_agent_lint.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs","rust/gsd/src/new_plugin_pr_check.rs","rust/gsd/src/pyjson.rs","rust/gsd/src/pytext.rs"]} -->
# rust/gsd

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module is a Rust `gsd` binary containing six read-only subcommand ports plus shared helpers that reproduce Python argument, path, text, and JSON handling.

## Interface

`rust/gsd/src/lib.rs` exposes `args`, `bench_claim_check`, `cli_agent_lint`, `codebase_inventory`, `docs_ingest_inventory`, `files`, `harness_drift`, `new_plugin_pr_check`, `pyjson`, and `pytext`. `rust/gsd/src/main.rs` dispatches the first argument to `run(rest)` in `bench_claim_check`, `cli_agent_lint`, `codebase_inventory`, `docs_ingest_inventory`, `harness_drift`, or `new_plugin_pr_check`; `-h`/`--help` prints top-level help, an unknown name calls `args::usage_error`, and no argument warns and returns usage.

Each `run(arguments: &[&[u8]]) -> ExitCode` parses through `args::Spec`/`args::parse` in `rust/gsd/src/args.rs`. `Spec` declares value options, flags, Python-only options, and an optional operand; `Parsed` is `Help` or ordered `Values`, with the caller applying last-value-wins where coded. Shared entry points called across subcommands include `args::print`, `args::help`, `args::warn`, `args::printable`, `args::usage_error`, `files::resolve`, `files::is_dir`, `files::is_file`, `files::walk`, `pyjson::loads`, `pyjson::dumps`, and `pytext::decode`. `codebase_inventory::extension` is reused by `bench_claim_check` and `docs_ingest_inventory`.

## Contracts

`rust/gsd/src/args.rs` defines `FAILED = 1` and `USAGE = 2`; `print` returns failure if writing or flushing stdout fails, `warn` ignores stderr write failure, `printable` replaces ASCII control bytes with `?`, and `usage_error` returns `2`. `parse` defers unknown arguments so later `--help` can win, treats a leading `-h` attachment as help except `-h=`, handles `--`, attached `=value`, missing values, flags with values, and at most one operand according to the coded `is_value` rules.

Each subcommand returns printed JSON on stdout and propagates a print failure instead of masking it. `rust/gsd/src/bench_claim_check.rs` requires non-empty last `--claims` and `--root`, marks evidenced only when resolved evidence is a file under the resolved root, and returns `1` when any claim is unproven. `rust/gsd/src/cli_agent_lint.rs` reads `--input` values before `--help-file` values, falls back to non-terminal stdin, and returns `1` only for blocker findings. `rust/gsd/src/codebase_inventory.rs` requires the last `--root`, skips `.git`, records submodule directories and directory symlinks without descending through them, and returns `1` when findings are non-empty. `rust/gsd/src/docs_ingest_inventory.rs` accepts repeated `--root`, returns usage when no documents are found, and returns `1` for unreadable documents or broken relative links. `rust/gsd/src/harness_drift.rs` always prints its diff report through `args::print`; differing or missing files are data in that report, not a separate exit failure in `report`. `rust/gsd/src/new_plugin_pr_check.rs` enforces one fixture source among operand, `--fixture-file`, and `--fixture-json`, and returns `1` when reasons are non-empty.

## Connections

All subcommands depend on `rust/gsd/src/args.rs`, `rust/gsd/src/pyjson.rs`, and `rust/gsd/src/pytext.rs` for code-point strings (`Vec<​u32>`) that preserve lone surrogates and Python ordering. `rust/gsd/src/files.rs` supplies `pathlib`-shaped normalization, joining, parent, symlink resolution with loop errors, `stat`, `is_dir`, `is_file`, and `walk`. External crates visible in the sources are `regex` in `bench_claim_check`, `cli_agent_lint`, and `docs_ingest_inventory`; `sha2` in `docs_ingest_inventory` and `harness_drift`; and `gsd_run::pyfmt` only in `codebase_inventory`. The code uses Unix byte extensions for OS strings and reads files, directories, and stdin directly.

## Review notes

Check changes to `args::parse`, `args::is_value`, and `args::split_attached` against every subcommand, because shared parsing changes alter help, unknown-argument, operand, and missing-value behaviour at once. Check any change in `rust/gsd/src/files.rs` for resolved-root containment, symlink loops, nonexistent tails, and errors that must not collapse to “absent.” Check `rust/gsd/src/pyjson.rs` for duplicate-key last-wins objects, integer digit/depth limits, surrogate handling, float formatting, and sorted code-point keys; check `rust/gsd/src/pytext.rs` for surrogateescape decoding, whitespace, splitlines, and stdin locale behaviour. For each subcommand, verify the exact exit path where stdout printing fails, where usage errors are `Stop::Unusable` versus traceback-style `Stop::Failed`, and where filesystem metadata errors become findings, usage errors, or `1` rather than being swallowed.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/args.rs`
- `rust/gsd/src/bench_claim_check.rs`
- `rust/gsd/src/cli_agent_lint.rs`
- `rust/gsd/src/codebase_inventory.rs`
- `rust/gsd/src/docs_ingest_inventory.rs`
- `rust/gsd/src/files.rs`
- `rust/gsd/src/harness_drift.rs`
- `rust/gsd/src/lib.rs`
- `rust/gsd/src/main.rs`
- `rust/gsd/src/new_plugin_pr_check.rs`
- `rust/gsd/src/pyjson.rs`
- `rust/gsd/src/pytext.rs`
