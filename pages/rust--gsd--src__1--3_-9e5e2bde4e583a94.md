<!-- openwiki:v1 {"module":"rust/gsd/src (1/3)","sourcesHash":"5a0c9bb29a02356fa204892b24f5373102969ca624a6866802815439d356347c","sourceSha":"9c8b66f56a7be844cb4ac91217c8fc48b46ad5fd","sources":["rust/gsd/src/ai_spec_check.rs","rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/cli_agent_lint.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/cursor_sdk_scan.rs","rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs"]} -->
# rust/gsd/src (1/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements the `gsd` command-line subcommands that inspect specs, claims, help text, source trees, and documentation and print JSON reports without modifying the inspected trees except where a subcommand's own code does so.

## Interface (exported names and what calls them)

`rust/gsd/src/main.rs` reads `std::env::args_os()` as byte slices and dispatches the first argument to `run(rest)` in `rust/gsd/src/ai_spec_check.rs`, `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, `rust/gsd/src/codebase_inventory.rs`, `rust/gsd/src/cursor_sdk_scan.rs`, `rust/gsd/src/docs_ingest_inventory.rs`, and `rust/gsd/src/harness_drift.rs`; it also names other subcommands whose sources are not in this set. `rust/gsd/src/lib.rs` declares the public modules. Each shown `run(arguments: &[&[u8]]) -> ExitCode` parses via `rust/gsd/src/args.rs`. `rust/gsd/src/args.rs` exports `FAILED`, `USAGE`, `print`, `print_bytes`, `help`, `warn`, `printable`, `usage_error`, `Spec`, `Parsed`, `Unusable`, `parse`, `parse_checked`, `is_value`, and `split_attached`. `rust/gsd/src/files.rs` exports `resolve`, `is_dir`, `is_file`, and `walk`, plus `pub(crate)` path helpers used inside the crate.

## Contracts (invariants and failure behaviour the code enforces)

In `rust/gsd/src/args.rs`, `-h`/`--help` returns `Parsed::Help` even when an unknown argument was seen earlier; unknown arguments are reported only after the scan. Attached `name=value` is split at the first `=`, a value-taking option consumes the next argument only when `is_value` accepts it, and flags with an attached value return `("takes no value", name)`. `printable` replaces ASCII control bytes with `?` before a byte string is placed in an error message. Print failures map to exit `1`, usage errors to exit `2`, and `warn` ignores its own write failure.

Callers select repeated options by scanning in reverse or by taking the last parsed value. `rust/gsd/src/ai_spec_check.rs` prints a report with `spec_present: false` when the spec is not a readable file and then exits `1`. `rust/gsd/src/bench_claim_check.rs` and `rust/gsd/src/docs_ingest_inventory.rs` treat missing required inputs as exit `2`. In `rust/gsd/src/files.rs`, `stat` maps `NotFound`, `NotADirectory`, and `ELOOP` to `None`, and returns other I/O errors with the path; `resolve` follows symlink chains iteratively and reports a loop as an error path.

## Connections (what it depends on)

Subcommands depend on `crate::args` for parsing and output, `crate::files` for `pure`, `join`, `parent`, `resolve`, `is_file`, `is_dir`, and `stat`, and on `crate::pyjson` and `crate::pytext` for JSON values, encoding, decoding, and line handling. `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cursor_sdk_scan.rs`, and `rust/gsd/src/docs_ingest_inventory.rs` reuse `extension` from `rust/gsd/src/codebase_inventory.rs`. External crates shown are `regex` in `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, `rust/gsd/src/cursor_sdk_scan.rs`, and `rust/gsd/src/docs_ingest_inventory.rs`; `sha2` in `rust/gsd/src/docs_ingest_inventory.rs` and `rust/gsd/src/harness_drift.rs`; and `gsd_run::pyfmt` in `rust/gsd/src/codebase_inventory.rs`.

## Review notes (what to check when it changes)

Check exit-code routing for every new error variant against the `Stop::Unusable`/`Stop::Failed` split in each subcommand, and confirm that a failed stdout write still yields `1`. Verify ordering changes against the code-point (`Vec<​u32>`) sorting and `BTreeMap`/`BTreeSet` use in `rust/gsd/src/codebase_inventory.rs`, `rust/gsd/src/docs_ingest_inventory.rs`, and `rust/gsd/src/harness_drift.rs`. For path changes, test `pure`, `join`, `parent`, `resolve`, and `stat` in `rust/gsd/src/files.rs` with `//`, `.`/`..`, missing trailing components, symlink chains, and symlink loops. For parsing changes in `rust/gsd/src/cursor_sdk_scan.rs`, confirm `mask` preserves byte offsets and newline positions while blanking strings and comments, since findings report line numbers from the original text.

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
