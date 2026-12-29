<!-- openwiki:v1 {"module":"rust/gsd/src (1/2)","sourcesHash":"64dac4e44664e2f11616fa676a3ace98591a073b1550bd1cbe52e54b39c6def2","sourceSha":"a1e993188be03c9be4c59a124e376dae1d5d807e","sources":["rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/cli_agent_lint.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/cursor_sdk_scan.rs","rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs"]} -->
# rust/gsd/src (1/2)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase is the Rust implementation of the `gsd` subcommands and their shared argument-parsing, path, and output helpers.

## Interface

- `rust/gsd/src/lib.rs` exposes `args`, `bench_claim_check`, `cli_agent_lint`, `codebase_inventory`, `cursor_sdk_scan`, `docs_ingest_inventory`, `files`, `harness_drift`, `marketplace_inventory`, `new_plugin_pr_check`, `nyquist_gap_audit`, `pstack_docs_check`, `pyjson`, and `pytext` as public modules, and `pyregex` as private; sources for the last five named subcommand modules and for `pyjson`, `pytext`, and `pyregex` are not in the given set.
- `rust/gsd/src/main.rs` `main()` collects `args_os` as byte slices and dispatches the first argument by exact byte match to each subcommand's `run(rest)`, to `args::help` for `-h`/`--help`, or to `args::usage_error` for anything else.
- `rust/gsd/src/args.rs` exports `FAILED` (1), `USAGE` (2), `print`, `print_bytes`, `help`, `warn`, `printable`, `usage_error`, `Spec`, `Parsed`, `Unusable`, `parse`, `is_value`, and `split_attached`; every subcommand shown declares a `SPEC: args::Spec` and a `pub fn run(arguments: &[&[u8]]) -> ExitCode` that calls `args::parse` first.
- `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, `rust/gsd/src/codebase_inventory.rs`, `rust/gsd/src/cursor_sdk_scan.rs`, `rust/gsd/src/docs_ingest_inventory.rs`, and `rust/gsd/src/harness_drift.rs` each export only `run`; their other items are private.
- `rust/gsd/src/files.rs` exports `resolve`, `is_dir`, `is_file`, and `walk` publicly and `pure`, `join`, `parent`, `normpath`, and `stat` as `pub(crate)`, and `rust/gsd/src/codebase_inventory.rs` exports `extension` as `pub(crate)` for reuse by `bench_claim_check`, `cursor_sdk_scan`, and `docs_ingest_inventory`.

## Contracts

- `args::parse` returns `Parsed::Help` for `-h`, `--help`, or any argument starting `-h` not followed by `=`; it defers the first unknown argument so a later help token still wins, returns `("expected one argument", name)` when a value option lacks a following value under `is_value`, returns `("takes no value", name)` when a known flag has an attached `=value`, and otherwise returns ordered `Values` where callers take the last occurrence. `--` consumes at most one operand and makes any further token unknown. `Spec.python_only` entries count as known options for `is_value` and the attached-value check but produce no `Values` entry and fall through to the unknown-argument path.
- `args::print` and `print_bytes` return `SUCCESS` only when the write and flush both succeed, else `FAILED`; `warn` discards its own write result; `printable` replaces ASCII control bytes with `?` and lossy-decodes. Successful printing combined with an adverse finding overrides to `FAILED` in `bench_claim_check`, `cli_agent_lint` (blockers only), `codebase_inventory`, and `docs_ingest_inventory`, while a failed print is returned unchanged.
- Each `run` maps its private `Stop::Unusable` to `USAGE` and `Stop::Failed` to `FAILED` where that enum exists; `bench_claim_check` and `cli_agent_lint` map JSON nesting depth to `Failed` and malformed JSON to `Unusable`. `codebase_inventory` instead returns `FAILED` with `cannot read {path}` for unreadable paths and treats an empty `--root` value as missing. `cursor_sdk_scan` exits only 0 via `print_bytes` or 2/1 via `Stop`, and `harness_drift` always prints its report on success, mapping any unreadable path to `FAILED`.
- `files::stat` returns `None` only for `NotFound`, `NotADirectory`, or raw OS error 40 and propagates other errors with the path; `resolve` walks link targets itself, detects a revisited unresolved link, and errors on loops; `is_dir` and `is_file` propagate the stored lookup error rather than re-statting.
- Text is carried as `Vec<​u32>` code points in `bench_claim_check`, `cli_agent_lint`, `codebase_inventory`, `cursor_sdk_scan`, and `docs_ingest_inventory` keys, and sorting uses that representation.

## Connections

- All subcommands depend on `crate::args` for parsing and output, on `crate::pyjson` for JSON parsing and serialization, on `crate::pytext` for decoding and whitespace helpers, and on `crate::files` for path handling.
- `bench_claim_check`, `cli_agent_lint`, and `cursor_sdk_scan` also depend on the external `regex` crate with `LazyLock` patterns; `codebase_inventory` depends on `gsd_run::pyfmt::repr_bytes`; `docs_ingest_inventory` and `harness_drift` depend on `sha2`.
- All path handling assumes Unix via `std::os::unix::ffi::OsStrExt`/`OsStringExt`.

## Review notes

- Check changes to `args::parse`, `is_value`, and `split_attached` against the inline tests covering attached values, negative numbers, lone `-`, `--`, and operand placement, since every subcommand inherits the behavior.
- Check that any new `Spec` entry is also handled by the caller's option matching; in `harness_drift` unmatched value names fall into the mirror branch.
- Check exit-code paths where `args::print` succeeds but the report is adverse, and where it fails, so the finding code does not mask or get masked by the print code.
- Check `files::resolve` changes against the long-chain and loop tests, and any caller relying on resolved-root containment (`bench_claim_check::backed`, `codebase_inventory::Inventory::link`).
- Check surrogate and invalid-UTF-8 handling in `pytext`-facing code paths, including `cursor_sdk_scan` output encoding and file-name decoding.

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
