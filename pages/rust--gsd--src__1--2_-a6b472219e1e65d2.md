<!-- openwiki:v1 {"module":"rust/gsd/src (1/2)","sourcesHash":"d664250ceb4f5f0eec8cb4a895d6f53c832c02af551ea0a5c3333ad82cacae38","sourceSha":"107f4e7900d6035789dd26e09045ad2cfc7a52cd","sources":["rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/cli_agent_lint.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/cursor_sdk_scan.rs","rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs"]} -->
# rust/gsd/src (1/2)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase is a Rust port of Python `gsd` subcommands that is intended to reproduce their stdout bytes and exit codes.

## Interface

The binary in `rust/gsd/src/main.rs` dispatches on the first argument to `run` in one of nine modules: `bench_claim_check::run` in `rust/gsd/src/bench_claim_check.rs`, `cli_agent_lint::run` in `rust/gsd/src/cli_agent_lint.rs`, `codebase_inventory::run` in `rust/gsd/src/codebase_inventory.rs`, `cursor_sdk_scan::run` in `rust/gsd/src/cursor_sdk_scan.rs`, `docs_ingest_inventory::run` in `rust/gsd/src/docs_ingest_inventory.rs`, and `harness_drift::run` in `rust/gsd/src/harness_drift.rs`, plus `marketplace_inventory`, `new_plugin_pr_check`, and `pstack_docs_check` declared in `rust/gsd/src/lib.rs` whose sources are not shown here. `-h`/`--help` at top level prints top-level help, a missing subcommand warns and exits `2`, and any other first argument is an `unknown subcommand` usage error.

`rust/gsd/src/args.rs` exports `FAILED = 1`, `USAGE = 2`, `print`, `print_bytes`, `help`, `warn`, `printable`, `usage_error`, `Spec`, `Parsed`, `Unusable`, `parse`, `is_value`, and `split_attached`. Every shown subcommand calls `args::parse` with a static `Spec`, returns `args::help` on `Parsed::Help`, `args::usage_error` on `Err`, and otherwise prints JSON via `args::print` or `args::print_bytes`.

`rust/gsd/src/files.rs` exports `resolve`, `is_dir`, `is_file`, and `walk`, plus `pub(crate)` `pure`, `join`, `parent`, `normpath`, and `stat`; `rust/gsd/src/codebase_inventory.rs` also exposes `pub(crate) fn extension`, used by `bench_claim_check`, `cursor_sdk_scan`, and `docs_ingest_inventory`.

## Contracts

`args::parse` implements `allow_abbrev=False` with at most one optional operand: it accepts `name=value` and attached one-letter forms via `split_attached`, defers the first unknown argument so a later `--help` still returns `Parsed::Help`, treats `-h` with attached text (except `-h=`) as help, reports `expected one argument` when a value option lacks a following `is_value`, reports `takes no value` for a flag with `=`, and after `--` allows at most one operand. `is_value` returns true for non-dash text, a lone `-`, and dash text that is a number (`\d+` or `\d*\.\d+`) or contains a space and names no known option. `printable` replaces ASCII control bytes with `?` and lossily decodes UTF-8 before any name reaches stderr. `print`/`print_bytes` return `1` on stdout write or flush failure; `warn` ignores stderr failure.

Each subcommand maps findings to `1` only after a successful print: `bench_claim_check` when any claim is unproven, `cli_agent_lint` when any blocker exists, `codebase_inventory` and `docs_ingest_inventory` when findings exist. Input, usage, and missing-required-option paths return `2`; filesystem lookups that `files::stat` classifies as errors (anything other than `NotFound`, `NotADirectory`, or `ELOOP`/`40`) and JSON nesting-too-deep paths return or propagate `1`. `files::resolve` expands symlink chains iteratively and returns `Err(path)` on a loop, `files::walk` skips unreadable directories but returns `Err(directory)` if an entry read fails partway, and symlink-to-directory entries are listed but not descended by the walkers that check `is_symlink`.

## Connections

All subcommands depend on `crate::args`, `crate::files`, `crate::pyjson`, and `crate::pytext`; `codebase_inventory` additionally uses `gsd_run::pyfmt::repr_bytes`. External crates used in the shown code are `regex` (with `std::sync::LazyLock` for compiled patterns) in `bench_claim_check`, `cli_agent_lint`, `cursor_sdk_scan`, and `docs_ingest_inventory`, and `sha2` in `codebase_inventory` (indirectly), `docs_ingest_inventory`, and `harness_drift`. Several modules represent Python strings as `Vec<​u32>` code points, so ordering and JSON output follow code-point order rather than byte order.

## Review notes

Check any change to `args::parse` or `is_value` against the operand-after-`--`, `-h` attached, and `name=value` cases in the inline tests, and confirm unknown-argument precedence still lets `--help` win. Verify exit-code changes preserve the print-then-downgrade pattern so a broken pipe yields `1`, not a findings code. For path changes, test symlink loops, chains longer than the OS limit, `//` prefixes, and permission-denied lookups, since `stat` distinguishes absence from error. For parser changes in claims, help text, sources, or docs, re-check the Turkish dotted/dotless `i` patterns, lone-surrogate handling through `Vec<​u32>`, and sorting keys before assuming byte order matches.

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
