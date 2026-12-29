<!-- openwiki:v1 {"module":"rust/gsd","sourcesHash":"840157c2f65384d9077f8aa654f3d122c512b553b446497ba87a49913af98a9d","sourceSha":"54a0cb2c5415737f6ffff64858dce8bd99691795","sources":["rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs","rust/gsd/src/new_plugin_pr_check.rs","rust/gsd/src/pyjson.rs","rust/gsd/src/pytext.rs"]} -->
# rust/gsd

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module implements the `gsd` command-line tool, its five subcommands, and shared argument, filesystem, JSON, and text handling under `rust/gsd`.

## Interface

- `rust/gsd/src/main.rs` dispatches the first argument to `bench_claim_check::run`, `codebase_inventory::run`, `docs_ingest_inventory::run`, `harness_drift::run`, or `new_plugin_pr_check::run` in `rust/gsd/src/lib.rs`; `-h`/`--help` prints top-level help, an unknown subcommand returns usage status, and no subcommand prints help to stderr with usage status.
- Each subcommand exposes `run(arguments: &[&[u8]]) -> ExitCode` and defines its own `SPEC` and `HELP` for `rust/gsd/src/args.rs`.
- `rust/gsd/src/args.rs` exports `FAILED` (`1`), `USAGE` (`2`), `Spec`, `Parsed`, `Unusable`, `parse`, `print`, `help`, `warn`, `printable`, and `usage_error`.
- `rust/gsd/src/pyjson.rs` exports `Value`, `Loaded`, `LoadError`, `loads`, `dumps`, and `dumps_line`; `rust/gsd/src/files.rs` exports `resolve`, `is_dir`, `is_file`, and `walk`, with `pure`, `join`, `parent`, and `stat` crate-internal. `rust/gsd/src/pytext.rs` exports `decode`, with other helpers crate-internal.

## Contracts

- `args::print` writes one line to locked stdout and flushes; success returns `ExitCode::SUCCESS`, any write/flush error returns `FAILED`. `warn` writes to stderr and discards its result. `printable` replaces ASCII control bytes with `?` before lossy UTF-8 conversion.
- `args::parse` always recognises `-h`/`--help`; an argument starting `-h` whose third byte is not `=` returns `Parsed::Help` immediately. Value options use an attached `=value` or a following argument accepted by `is_value`, otherwise `("expected one argument", name)`. Known flags with attached values return `("takes no value", name)`. The first unrecognised argument is retained and reported after scanning, so a later help token can supersede it; `python_only` names count as options for value detection but are not stored. At most one operand is stored, including after `--`.
- Callers resolve repeated options differently: `rust/gsd/src/bench_claim_check.rs` and `rust/gsd/src/new_plugin_pr_check.rs` search values in reverse, `rust/gsd/src/codebase_inventory.rs` takes the last entry, `rust/gsd/src/docs_ingest_inventory.rs` collects every `--root`, and `rust/gsd/src/harness_drift.rs` treats an empty value as unset. Empty-value filtering also differs by caller and option.
- Subcommands convert a successful print plus a negative finding into `FAILED`: unproven claims in `rust/gsd/src/bench_claim_check.rs`, non-empty findings in `rust/gsd/src/codebase_inventory.rs`, broken or unreadable documents in `rust/gsd/src/docs_ingest_inventory.rs`, and non-empty reasons in `rust/gsd/src/new_plugin_pr_check.rs`. `rust/gsd/src/harness_drift.rs` returns the print result without a separate drift failure. Usage or malformed-input paths generally return `USAGE`; selected filesystem and excessive-nesting paths return `FAILED`.
- `rust/gsd/src/files.rs` treats `NotFound`, `NotADirectory`, and link-loop metadata errors as absence in `stat`; other metadata errors propagate with their path. `resolve` follows links component-wise, preserves non-existent trailing components by name, and returns `Err(resolved)` when final metadata reports a link loop. `pure` drops empty and `.` components, preserves exactly two leading slashes, and yields `.` for an empty result.
- `rust/gsd/src/pyjson.rs` stores strings and object keys as `Vec<​u32>` code points in `BTreeMap`s, so ordering is code-point order and lone surrogates are representable. `loads` accepts `NaN`/`Infinity`, keeps the last duplicate object key, rejects integers over 4300 digits as `Malformed`, and returns `TooDeep` beyond depth 990. `dumps` emits two-space indentation and escapes every code point outside `0x20..=0x7E` except recognised string escapes, splitting astral points into surrogate escapes.
- Domain checks are local to each file: `rust/gsd/src/bench_claim_check.rs` counts evidence only when the resolved path is under the resolved root and is a file; `rust/gsd/src/docs_ingest_inventory.rs` counts only relative links with no scheme as potentially broken; `rust/gsd/src/new_plugin_pr_check.rs` accumulates qualification reasons in a fixed sequence rather than stopping at the first.

## Connections

- All subcommands depend on `crate::args`; most also use `crate::files`, `crate::pyjson`, and `crate::pytext`. `rust/gsd/src/bench_claim_check.rs` and `rust/gsd/src/docs_ingest_inventory.rs` reuse `extension` from `rust/gsd/src/codebase_inventory.rs`.
- `rust/gsd/src/bench_claim_check.rs` and `rust/gsd/src/docs_ingest_inventory.rs` use `regex` and `std::sync::LazyLock` for fixed patterns; the latter and `rust/gsd/src/harness_drift.rs` use `sha2::Sha256`.
- `rust/gsd/src/codebase_inventory.rs` uses `gsd_run::pyfmt::repr_bytes` for path representations. Several files use Unix-only `OsStrExt`/`OsStringExt`, so byte-oriented path handling is Unix-specific in the shown code.

## Review notes

- Changes to `rust/gsd/src/args.rs`, `rust/gsd/src/files.rs`, `rust/gsd/src/pyjson.rs`, or `rust/gsd/src/pytext.rs` affect every subcommand; check parsing boundaries, exit-code mapping, code-point sorting, surrogate handling, and symlink resolution together.
- When a `Spec` changes, verify attached values, option-like values, `--`, the single operand, repeated-option selection, empty values, and deferred unknown-argument reporting.
- When output construction changes, check object key order, string escaping, integer/count representation, and whether a failed stdout write still overrides a finding-based exit code.
- The shown tests cover `is_value`/operand cases and control-byte printing in `rust/gsd/src/args.rs`, claim evidence extraction in `rust/gsd/src/bench_claim_check.rs`, suffix handling in `rust/gsd/src/codebase_inventory.rs`, percent-decoding and headings in `rust/gsd/src/docs_ingest_inventory.rs`, path/stat/resolve behaviour in `rust/gsd/src/files.rs`, name/path helpers in `rust/gsd/src/new_plugin_pr_check.rs`, JSON load/dump cases in `rust/gsd/src/pyjson.rs`, and surrogate decoding in `rust/gsd/src/pytext.rs`; no tests are shown in `rust/gsd/src/harness_drift.rs`, `rust/gsd/src/lib.rs`, or `rust/gsd/src/main.rs`.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/args.rs`
- `rust/gsd/src/bench_claim_check.rs`
- `rust/gsd/src/codebase_inventory.rs`
- `rust/gsd/src/docs_ingest_inventory.rs`
- `rust/gsd/src/files.rs`
- `rust/gsd/src/harness_drift.rs`
- `rust/gsd/src/lib.rs`
- `rust/gsd/src/main.rs`
- `rust/gsd/src/new_plugin_pr_check.rs`
- `rust/gsd/src/pyjson.rs`
- `rust/gsd/src/pytext.rs`
