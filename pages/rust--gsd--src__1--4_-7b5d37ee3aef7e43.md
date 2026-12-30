<!-- openwiki:v1 {"module":"rust/gsd/src (1/4)","sourcesHash":"b02d1383b3af82fd028ee669eb0f6edce9672aa571c7e4b093925e33bebab529","sourceSha":"444b02c5e92b8c2e642261da3feceec1e0856e70","sources":["rust/gsd/src/ai_spec_check.rs","rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/cli_agent_lint.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/cursor_sdk_scan.rs","rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs"]} -->
# rust/gsd/src (1/4)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides Rust implementations of the `gsd` subcommands, sharing argument parsing, Python-compatible path and text handling, and JSON output.

## Interface

`rust/gsd/src/main.rs` dispatches the first argument to `run(rest)` in the matching module and returns its `ExitCode`; `-h`/`--help` prints top-level help, an unknown subcommand is a usage error, and no subcommand prints help to stderr with exit 2.

`rust/gsd/src/lib.rs` declares the public modules. Shown here, each command module in `rust/gsd/src/ai_spec_check.rs`, `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, `rust/gsd/src/codebase_inventory.rs`, `rust/gsd/src/cursor_sdk_scan.rs`, `rust/gsd/src/docs_ingest_inventory.rs`, and `rust/gsd/src/harness_drift.rs` exports `pub fn run(arguments: &[&[u8]]) -> ExitCode`. It also declares modules whose sources are not in this excerpt, so nothing is said about their behaviour.

`rust/gsd/src/args.rs` exports `Spec`, `Parsed`, `parse`, `parse_checked`, `parse_words`, `print`, `print_bytes`, `help`, `warn`, `printable`, `usage_error`, `is_value`, `split_attached`, and constants `FAILED = 1` and `USAGE = 2`. Command modules call `parse`/`parse_words` with their own `Spec`, then `print`/`print_bytes` or `usage_error`.

`rust/gsd/src/files.rs` exports `resolve`, `is_dir`, `is_file`, and `walk` publicly, and `pure`, `join`, `parent`, `name`, `sorted_names`, `normpath`, and `stat` as `pub(crate)`. `rust/gsd/src/codebase_inventory.rs` also exports `extension` as `pub(crate)`, used by `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cursor_sdk_scan.rs`, and `rust/gsd/src/docs_ingest_inventory.rs`.

## Contracts

In `rust/gsd/src/args.rs`, `-h` anywhere starting an argument returns `Parsed::Help` immediately, unknown arguments are deferred so a later `--help` still wins, value options accept `name=value` or a following value accepted by `is_value`, and the last occurrence wins where callers search in reverse. `print`/`print_bytes` return failure if stdout cannot be written or flushed; `warn` ignores stderr write failure.

Commands map errors to exit 1 for operational failure and 2 for usage or unreadable input, as encoded by their internal `Stop` enums where present. `rust/gsd/src/ai_spec_check.rs` prints its JSON report even when the spec is absent, then returns 1. `rust/gsd/src/bench_claim_check.rs` and `rust/gsd/src/cli_agent_lint.rs` return 1 after a successful print when claims are unproven or blockers exist. `rust/gsd/src/codebase_inventory.rs` returns 1 when findings are non-empty. `rust/gsd/src/docs_ingest_inventory.rs` returns 1 for broken links or unreadable documents and 2 when no root or no documents are found. `rust/gsd/src/cursor_sdk_scan.rs` returns 0 on a completed scan and 2 on input errors.

`rust/gsd/src/files.rs` treats permission and other non-absence `stat` errors as errors rather than absence; symlink loops from `resolve` are errors. Inventories sort paths as decoded code points.

## Connections

All shown command modules depend on `crate::args`, `crate::pyjson`, and `crate::pytext`. Most also depend on `crate::files`; `rust/gsd/src/codebase_inventory.rs` additionally uses `gsd_run::pyfmt`. `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, `rust/gsd/src/cursor_sdk_scan.rs`, and `rust/gsd/src/docs_ingest_inventory.rs` use the external `regex` crate; the last two inventory-style modules and `rust/gsd/src/harness_drift.rs` use `sha2` for SHA-256 digests.

## Review notes

Check changes for exact stdout bytes, exit-code mapping on print failure versus findings, handling of non-UTF-8 and surrogate code points in names and JSON, ordering by code points rather than bytes, and symlink, `..`, and root-containment behaviour in `rust/gsd/src/files.rs`. Also check argument edge cases in `rust/gsd/src/args.rs`: `--` handling, attached values, repeated options, and whether an unknown argument is reported only after a later `--help` is honoured.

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
