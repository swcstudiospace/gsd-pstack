<!-- openwiki:v1 {"module":"rust/gsd/src (1/3)","sourcesHash":"ca63dc3bfa1aa7a4c4a56d292eaf9722a862f4c370f57a02881ecb0eb09a4f18","sourceSha":"47a3241bad92e16870de71e2c29418e04deda9a0","sources":["rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/cli_agent_lint.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/cursor_sdk_scan.rs","rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs"]} -->
# rust/gsd/src (1/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase is the Rust `gsd` binary and the shared argument, path, and read-only reporting subcommands it dispatches to.

## Interface

- `rust/gsd/src/main.rs`: `main()` matches the first byte-string argument exactly against twelve subcommand names and calls that module's `run(rest)`; `-h`/`--help` calls `args::help`, an unknown name calls `args::usage_error`, and no argument warns with the help text and returns `USAGE`.
- `rust/gsd/src/lib.rs` declares the public modules `args`, `bench_claim_check`, `cli_agent_lint`, `codebase_inventory`, `cursor_sdk_scan`, `docs_ingest_inventory`, `files`, `harness_drift`, `marketplace_inventory`, `new_plugin_pr_check`, `nyquist_gap_audit`, `progress_report`, `pstack_docs_check`, `pyjson`, and `pytext`, plus private `pyregex`.
- `rust/gsd/src/args.rs` exports `FAILED` (`1`), `USAGE` (`2`), `print`, `print_bytes`, `help`, `warn`, `printable`, `usage_error`, `Spec`, `Parsed`, `Unusable`, `parse`, `is_value`, and `split_attached`. Every shown `run` calls `parse` with its own `SPEC`, then maps `Help` to `help(HELP)`, `Values` to its logic, and `Err` to `usage_error(COMMAND, ...)`.
- `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, `rust/gsd/src/codebase_inventory.rs`, `rust/gsd/src/cursor_sdk_scan.rs`, `rust/gsd/src/docs_ingest_inventory.rs`, and `rust/gsd/src/harness_drift.rs` each export only `run(arguments: &[&[u8]]) -> ExitCode` publicly.
- `rust/gsd/src/files.rs` exports crate-internal `pure`, `join`, `parent`, `name`, `normpath`, and `stat`, plus public `resolve`, `is_dir`, `is_file`, and `walk`. `rust/gsd/src/codebase_inventory.rs` also exposes crate-internal `extension`, used by the bench, cursor, and docs modules.

## Contracts

- `parse` in `rust/gsd/src/args.rs` builds the known set from `-h`, `--help`, `spec.values`, `spec.flags`, and `spec.python_only`. An unknown argument is recorded but scanning continues, so a later `-h`-prefixed argument (unless followed by `=`) or `--help` returns `Parsed::Help` instead of the error. A value option consumes an attached `=value` or the next argument only if `is_value` accepts it, otherwise `("expected one argument", name)`; a known flag with an attached value returns `("takes no value", name)`; anything left unknown returns `("unrecognized argument", argument)`. At most one operand is recorded, including after `--`; a second operand becomes the unknown argument.
- `print`/`print_bytes` return `SUCCESS` only after write and flush succeed, else `FAILED`; `warn` discards its own write result. `printable` replaces every ASCII control byte with `?` and lossily decodes UTF-8.
- Callers resolve duplicate value options differently: `rust/gsd/src/bench_claim_check.rs` and `rust/gsd/src/cursor_sdk_scan.rs` take the last occurrence (bench also drops empty values), `rust/gsd/src/codebase_inventory.rs` takes the last value overall, `rust/gsd/src/cli_agent_lint.rs` regroups all `--input` values before all `--help-file` values, `rust/gsd/src/docs_ingest_inventory.rs` treats every value as a `--root`, and `rust/gsd/src/harness_drift.rs` assigns by name with any non-`--repo`/source name falling through to mirror.
- Exit codes are computed in code, not just stated in help: bench, CLI lint, codebase, and docs return `FAILED` after a successful print when their unproven/blocker/finding condition holds; cursor returns the `print_bytes` result regardless of finding count and uses `FAILED` only for too-deep JSON or an unencodable report path; harness returns the `print` result regardless of drift and `FAILED` on an unreadable path.
- `rust/gsd/src/files.rs`: `pure` drops empty and `.` parts and preserves exactly two leading slashes; `resolve` walks link targets itself and returns `Err(resolved)` only when the final metadata reports `ELOOP`; `stat` maps `NotFound`, `NotADirectory`, and `ELOOP` to `None` and returns other errors with the path.

## Connections

All shown subcommands depend on `crate::args`; most also use `crate::files`, `crate::pyjson`, and `crate::pytext`. `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cursor_sdk_scan.rs`, and `rust/gsd/src/docs_ingest_inventory.rs` import `extension` from `crate::codebase_inventory`. External crates visible here are `regex` (bench, CLI lint, cursor, docs), `sha2` (codebase's sibling docs and harness), and `gsd_run::pyfmt` in `rust/gsd/src/codebase_inventory.rs`. Ordering in reports is repeatedly by `Vec<​u32>` code points rather than by Rust `String` order.

## Review notes

- Any change to `parse`, `is_value`, or `split_attached` in `rust/gsd/src/args.rs` affects every subcommand at once; check `--`, operand, attached-value, and late-`--help` cases against its inline tests.
- Check duplicate-option handling per caller before changing `Parsed::Values` ordering; the modules do not share a single last-wins helper.
- In `rust/gsd/src/files.rs`, verify `pure`/`join`/`parent` together: several callers assume paths already written by `pure`.
- For report changes, confirm both the JSON shape built with `pyjson::Value` and the exit-code branch that reads the print result; a correct report can still return the wrong code.
- Where a file shows `[redacted]` in place of code, this page makes no claim about that code's behaviour.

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
