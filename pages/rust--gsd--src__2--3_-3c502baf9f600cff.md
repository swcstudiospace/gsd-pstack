<!-- openwiki:v1 {"module":"rust/gsd/src (2/3)","sourcesHash":"dcc8dac5bd757d1a316ede0b7917818119189094faa08466afce06c8cd378e54","sourceSha":"47a3241bad92e16870de71e2c29418e04deda9a0","sources":["rust/gsd/src/marketplace_inventory.rs","rust/gsd/src/new_plugin_pr_check.rs","rust/gsd/src/nyquist_gap_audit.rs","rust/gsd/src/progress_report.rs","rust/gsd/src/pstack_docs_check.rs","rust/gsd/src/pyjson.rs"]} -->
# rust/gsd/src (2/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `rust/gsd/src` implements five read-only `gsd` subcommands and a shared Python-compatible JSON layer used to validate plugin, phase, and documentation trees and print JSON reports.

## Interface

- `rust/gsd/src/marketplace_inventory.rs`, `rust/gsd/src/new_plugin_pr_check.rs`, `rust/gsd/src/nyquist_gap_audit.rs`, `rust/gsd/src/progress_report.rs`, and `rust/gsd/src/pstack_docs_check.rs` each export `pub fn run(arguments: &[&[u8]]) -> ExitCode`. The caller of `run` is not in the given source. Each parses bytes arguments via `args::parse` with a file-local `SPEC`/`HELP`, supports `-h` help via that spec, and rejects `--self-test` as `python_only`.
- `rust/gsd/src/marketplace_inventory.rs`: `gsd marketplace-inventory --root DIR`; last `--root` wins; `--root` is required and must be an existing directory.
- `rust/gsd/src/new_plugin_pr_check.rs`: `gsd new-plugin-pr-check [--fixture-file FILE] [--fixture-json JSON] [--root DIR] [fixture]`; `fixture` may be `-` for stdin; the three fixture sources are mutually exclusive.
- `rust/gsd/src/nyquist_gap_audit.rs`: `gsd nyquist-gap-audit --phase-dir DIR`; last `--phase-dir` wins.
- `rust/gsd/src/progress_report.rs`: `gsd progress-report --root DIR`; last `--root` wins.
- `rust/gsd/src/pstack_docs_check.rs`: `gsd pstack-docs-check --root DIR`; takes the last parsed value as root.
- `rust/gsd/src/pyjson.rs` exports `Value`, `Loaded`, `LoadError`, `dumps`, `dumps_unicode`, `dumps_line`, `loads`, and `explain`. The other files in this set call `loads`, `dumps`, `dumps_line`, and the `Value` constructors.

## Contracts

- All five commands write reports with `args::print(&​pyjson::dumps(...))` to stdout and errors with `args::warn`; no file writes appear in the given code. If printing fails, that exit code is returned instead of the findings-based code.
- Exit codes: `marketplace_inventory.rs` returns 0 when no row has errors, 1 when any row is invalid, 2 for usage errors and unsupported schema patterns. `new_plugin_pr_check.rs` returns 0 when `reasons` is empty, 1 when non-empty, 2 for malformed fixtures or usage errors. `nyquist_gap_audit.rs` returns 0 only when `checks` is non-empty and `gaps` is empty, 1 otherwise on success, 2 for usage errors. `progress_report.rs` returns 0 with no `blockers`, 1 with blockers, 2 for usage errors. `pstack_docs_check.rs` returns 0 with no findings, 1 with findings, 2 for usage errors.
- Each file defines a local `Stop`-like error: unsupported or unusable input maps to exit 2, and failures corresponding to unhandled script errors map to exit 1. Depth over `990` in `pyjson.rs` is `LoadError::TooDeep`; integers over 4300 digits are malformed.
- `rust/gsd/src/marketplace_inventory.rs` validates against `schemas/marketplace.schema.json` and `schemas/plugin.schema.json` under the base when present and readable as JSON objects, otherwise embedded `MARKETPLACE_SCHEMA`/`PLUGIN_SCHEMA`, recording a note as a marketplace-row error when a present schema is unusable. Row errors are sorted and deduplicated in `Row::new`.
- `rust/gsd/src/pyjson.rs` represents strings as `Vec<​u32>` code points, preserves lone surrogates, treats duplicate object keys by last value, and sorts object keys by code point via `BTreeMap`.

## Connections

- All five commands depend on `crate::args` for parsing, help, printing, and `USAGE`/`FAILED` codes, and on `crate::files` for path joining, normalization, `pure`, `is_file`/`is_dir`/`stat`, and resolution checks.
- `rust/gsd/src/marketplace_inventory.rs` also uses `crate::pyregex::Pattern`, `crate::pytext`, and the `regex` crate for a fixed unprintable-character pattern.
- `rust/gsd/src/new_plugin_pr_check.rs`, `rust/gsd/src/nyquist_gap_audit.rs`, `rust/gsd/src/progress_report.rs`, and `rust/gsd/src/pstack_docs_check.rs` use `crate::pytext` helpers for decoding filenames, newline conversion, and Python-like character classes; `pstack_docs_check.rs` additionally uses the `regex` crate extensively.
- Filesystem access is through `std::fs`, `std::io`, `std::path`, and Unix `OsStrExt`/`OsStringExt` byte handling.

## Review notes

- Check exit-code changes at the `args::print` boundary: every command returns the print failure code when stdout writing fails, overriding the 0/1 result.
- Check any change to `Text`/`Name` (`Vec<​u32>`) handling, sorting, or deduplication, since filenames, manifest strings, and JSON keys may contain lone surrogates.
- Check schema, pattern, and recursion changes in `marketplace_inventory.rs` against the `Stop::Unsupported` versus `Stop::Failed` split and the 990 depth limit.
- Check fixture-source selection in `new_plugin_pr_check.rs`, especially the empty `--fixture-file` case, stdin decoding failure, and `--root` existence validation.
- Check ID extraction and mention boundaries in `nyquist_gap_audit.rs`, and phase-number, roadmap, and blocker-heading parsing in `progress_report.rs`, where missing `ROADMAP.md`/`STATE.md` are report blockers rather than usage errors.
- Check count, link, anchor, slash-command, agent, and model checks in `pstack_docs_check.rs` for ordering, since findings are sorted before counting by `id`.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/marketplace_inventory.rs`
- `rust/gsd/src/new_plugin_pr_check.rs`
- `rust/gsd/src/nyquist_gap_audit.rs`
- `rust/gsd/src/progress_report.rs`
- `rust/gsd/src/pstack_docs_check.rs`
- `rust/gsd/src/pyjson.rs`
