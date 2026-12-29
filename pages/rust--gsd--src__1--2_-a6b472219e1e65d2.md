<!-- openwiki:v1 {"module":"rust/gsd/src (1/2)","sourcesHash":"02142ca2a261e1499c6c7ff3a2868994f260eb0e3d247fee10a540ebf9517c6f","sourceSha":"76fe687de5a4fdc43b6a96d634757724ad06eff0","sources":["rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/cli_agent_lint.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/cursor_sdk_scan.rs","rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs","rust/gsd/src/new_plugin_pr_check.rs"]} -->
# rust/gsd/src (1/2)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This crate implements the `gsd` command as eight dispatched subcommands sharing argparse-compatible parsing, Python-compatible path handling, and JSON output.

## Interface

- `rust/gsd/src/main.rs`: `main()` converts `args_os()` to `&[u8]` slices, dispatches `bench-claim-check`, `cli-agent-lint`, `codebase-inventory`, `cursor-sdk-scan`, `docs-ingest-inventory`, `harness-drift`, `new-plugin-pr-check`, and `pstack-docs-check` to each module's `run(rest)`, handles `-h`/`--help` itself, reports other names via `args::usage_error`, and exits `USAGE` with no subcommand.
- `rust/gsd/src/lib.rs`: declares public modules `args`, `bench_claim_check`, `cli_agent_lint`, `codebase_inventory`, `cursor_sdk_scan`, `docs_ingest_inventory`, `files`, `harness_drift`, `new_plugin_pr_check`, `pstack_docs_check`, `pyjson`, and `pytext`.
- `rust/gsd/src/args.rs`: exports `FAILED=1`, `USAGE=2`, `print`, `print_bytes`, `help`, `warn`, `printable`, `usage_error`, `Spec { values, flags, python_only, operand }`, `Parsed::{Help, Values}`, `Unusable`, `parse`, `is_value`, and `split_attached`. All subcommand `run` functions call `parse`, then `help` or `usage_error`.
- Each subcommand exports `run(arguments: &[&[u8]]) -> ExitCode`: `bench_claim_check::run` in `rust/gsd/src/bench_claim_check.rs`, `cli_agent_lint::run` in `rust/gsd/src/cli_agent_lint.rs`, `codebase_inventory::run` in `rust/gsd/src/codebase_inventory.rs`, `cursor_sdk_scan::run` in `rust/gsd/src/cursor_sdk_scan.rs`, `docs_ingest_inventory::run` in `rust/gsd/src/docs_ingest_inventory.rs`, `harness_drift::run` in `rust/gsd/src/harness_drift.rs`, and `new_plugin_pr_check::run` in `rust/gsd/src/new_plugin_pr_check.rs`.
- `rust/gsd/src/files.rs`: crate-visible `pure`, `join`, `parent`, `normpath`, `stat`, `is_dir`, `is_file`, plus public `resolve` and `walk`, called by the inventory, scan, drift, and check modules. `rust/gsd/src/codebase_inventory.rs` also exports crate-visible `extension`, reused by `bench_claim_check`, `cursor_sdk_scan`, and `docs_ingest_inventory`.

## Contracts

- `parse` in `rust/gsd/src/args.rs` collects values in order, treats `-h...` (except `-h=`) and `--help` as `Help`, defers unknown arguments so later help wins, treats everything after `--` as at most one operand, rejects flag values with `takes no value`, missing values with `expected one argument`, and leftovers with `unrecognized argument`. `python_only` names count as known options but produce no values. `print`/`print_bytes` return `FAILED` on stdout write or flush failure; `warn` ignores stderr failure; `printable` replaces ASCII control bytes with `?`.
- Exit `2` covers missing/invalid inputs and roots; exit `1` covers `bench_claim_check` unproven claims, `cli_agent_lint` blockers, `codebase_inventory` findings, `docs_ingest_inventory` broken links or unreadable files, `new_plugin_pr_check` disqualifying reasons, and unreadable paths in `harness_drift` and `codebase_inventory`. `cursor_sdk_scan` uses only `0`/`2` in its shown `run`, downgrading un-encodable output to `1`.
- `resolve` in `rust/gsd/src/files.rs` returns `Err(path)` on symlink loops; `stat` maps `NotFound`, `NotADirectory`, and `ELOOP` to `None` and propagates other errors. `bench_claim_check` counts evidence only when the resolved evidence path is under the resolved root and is a file. `new_plugin_pr_check` rejects mutually exclusive fixture sources and validates required fixture fields before listing reasons.

## Connections

- Subcommands depend on `crate::args`, `crate::files`, `crate::pyjson`, and `crate::pytext`; `bench_claim_check`, `cursor_sdk_scan`, and `docs_ingest_inventory` also use `codebase_inventory::extension`.
- `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, and `rust/gsd/src/docs_ingest_inventory.rs` use `regex`; `rust/gsd/src/codebase_inventory.rs` uses `gsd_run::pyfmt`; `rust/gsd/src/docs_ingest_inventory.rs` and `rust/gsd/src/harness_drift.rs` use `sha2`. All shown modules use Unix `OsStrExt` byte paths.

## Review notes

- Check changes to `rust/gsd/src/args.rs` against existing tests for `is_value`, single-operand placement, `--` handling, and control-byte sanitisation, and check every `Spec` for `values`/`flags`/`python_only` overlap.
- Check path changes against symlink loops, escaping roots, `//` preservation, and permission errors being errors rather than absence.
- Check report changes for `Vec<​u32>` code-point ordering, sorted output, exact exit-code mapping when `print` itself fails, and JSON field order constructed via `Value::object`.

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
- `rust/gsd/src/new_plugin_pr_check.rs`
