<!-- openwiki:v1 {"module":"rust/gsd/src (1/3)","sourcesHash":"ba1e0432f05fef963fc3b75c082b9ed2d1fc0355c555c1eff719225522b81b23","sourceSha":"61a904c9bea2de2529853046436dd7ebd2d40ecd","sources":["rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/cli_agent_lint.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/cursor_sdk_scan.rs","rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs"]} -->
# rust/gsd/src (1/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements the `gsd` binary and several read-only subcommands that parse arguments, inspect files or text, and print JSON reports.

## Interface

- `rust/gsd/src/main.rs`: `main()` dispatches the first argument to `run(rest)` in `bench_claim_check`, `cli_agent_lint`, `codebase_inventory`, `cursor_sdk_scan`, `docs_ingest_inventory`, `harness_drift`, `marketplace_inventory`, `new_plugin_pr_check`, `nyquist_gap_audit`, `pstack_docs_check`, or `verification_map_check`; `-h`/`--help` prints top-level help, an unknown name calls `args::usage_error`, and no argument warns and returns `USAGE`.
- `rust/gsd/src/lib.rs`: declares the public modules above plus `args`, `files`, `pyjson`, and `pytext`, and the private module `pyregex`.
- `rust/gsd/src/args.rs`: exports `FAILED` (`1`), `USAGE` (`2`), `print`, `print_bytes`, `help`, `warn`, `printable`, `usage_error`, `Spec`, `Parsed`, `Unusable`, `parse`, `is_value`, and `split_attached`. Every shown subcommand calls `args::parse` with its own `SPEC`, then `args::help`, `args::print`/`print_bytes`, or `args::usage_error`.
- Each shown subcommand exports `run(arguments: &[&[u8]]) -> ExitCode`: `bench_claim_check::run` in `rust/gsd/src/bench_claim_check.rs`, `cli_agent_lint::run` in `rust/gsd/src/cli_agent_lint.rs`, `codebase_inventory::run` in `rust/gsd/src/codebase_inventory.rs`, `cursor_sdk_scan::run` in `rust/gsd/src/cursor_sdk_scan.rs`, `docs_ingest_inventory::run` in `rust/gsd/src/docs_ingest_inventory.rs`, and `harness_drift::run` in `rust/gsd/src/harness_drift.rs`.
- `rust/gsd/src/files.rs`: exports `pure`, `join`, `parent`, `name`, `normpath`, `resolve`, `stat`, `is_dir`, `is_file`, and `walk` for callers in the shown subcommands; `extension` in `rust/gsd/src/codebase_inventory.rs` is `pub(crate)` and reused by `bench_claim_check`, `cursor_sdk_scan`, and `docs_ingest_inventory`.

## Contracts

- `args::parse` returns `Parsed::Help`, `Parsed::Values` in given order, or `Err((message, argument))`. It treats `-h` with attached non-`=` text as help, defers unknown arguments so later `--help` can win, allows at most one operand, and after `--` allows only one operand value before reporting further arguments as unknown. A value option consumes the next argument only if `is_value` accepts it; otherwise it returns `expected one argument`. A known flag with `=value` returns `takes no value`.
- `args::print` and `print_bytes` return `SUCCESS` only after write and flush succeed, else `FAILED`. `warn` ignores its write result. `printable` replaces ASCII control bytes with `?` and lossily decodes UTF-8.
- Subcommands map internal `Stop::Unusable` to exit `2` and `Stop::Failed` to exit `1` where that enum exists. Successful JSON printing can still yield `FAILED`: `bench_claim_check` when not all claims are evidenced, `cli_agent_lint` when blockers exist, `codebase_inventory` when findings are non-empty, and `docs_ingest_inventory` when broken or unreadable counts are non-zero. `cursor_sdk_scan` returns `print_bytes` result directly except for mapped errors. `harness_drift` returns `FAILED` only when a path cannot be read; drift itself returns the print result.
- `files::stat` returns `None` for `NotFound`, `NotADirectory`, or `ELOOP`, and returns the original `(path, error)` otherwise. `resolve` follows symlink chains iteratively, returns `Err(resolved)` on `ELOOP`, and keeps non-existent trailing names. `walk` skips unreadable directories but returns `Err(directory)` if an entry iteration fails.
- Text is frequently held as `Vec<​u32>` code points; sorting, JSON keys, and suffix checks in the shown files use that representation.

## Connections

- All shown subcommands depend on `crate::args`; most depend on `crate::files`, `crate::pyjson`, and `crate::pytext`. `bench_claim_check`, `cli_agent_lint`, and `cursor_sdk_scan` also use `regex` with `LazyLock` statics. `codebase_inventory` uses `gsd_run::pyfmt` for path `repr` in error details. `docs_ingest_inventory` and `harness_drift` use `sha2::Sha256`. Only Unix APIs are used in the shown code, notably `OsStrExt`/`OsStringExt`.

## Review notes

- Check any `Spec` change against `args::parse` interactions: attached `=value`, `-h` prefix handling, `--` handling, operand position, repeated options and last-wins selection, and `python_only` options consuming no value.
- Check exit-code changes at both layers: print failure versus report outcome, and `Unusable` versus `Failed` mapping in each `run`.
- Check `files::resolve`, `stat`, and `walk` changes for symlink loops, permission errors, missing paths, and relative-path handling, since several reports depend on distinguishing absence from other failures.
- Check regex and masking changes in `bench_claim_check`, `cli_agent_lint`, and `cursor_sdk_scan`, especially word-boundary handling, code-point text, and position preservation between original and masked text.
- Check sorting changes where `Vec<​u32>`, `BTreeMap`, or `BTreeSet` determine output order.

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
