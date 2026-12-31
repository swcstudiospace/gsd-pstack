<!-- openwiki:v1 {"module":"rust/gsd/src (2/6)","sourcesHash":"11c0a12b5e789e0edd1c250e2a261918e02d6fc793eeb07ba41354f2608e80c4","sourceSha":"68d0913474160b075acb7ca403db83e50436c810","sources":["rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/handoff_packet.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs","rust/gsd/src/marketplace_inventory.rs","rust/gsd/src/merge_conflict_scan.rs","rust/gsd/src/milestone_close_check.rs","rust/gsd/src/new_plugin_pr_check.rs"]} -->
# rust/gsd/src (2/6)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase is the Rust port of several read-only `gsd` subcommands and the shared `pathlib`-style path handling they use.

## Interface

`rust/gsd/src/main.rs` dispatches the first argument as bytes to each module's `run(rest) -> ExitCode`: `docs-ingest-inventory` to `rust/gsd/src/docs_ingest_inventory.rs`, `handoff-packet` to `rust/gsd/src/handoff_packet.rs`, `harness-drift` to `rust/gsd/src/harness_drift.rs`, `marketplace-inventory` to `rust/gsd/src/marketplace_inventory.rs`, `merge-conflict-scan` to `rust/gsd/src/merge_conflict_scan.rs`, `milestone-close-check` to `rust/gsd/src/milestone_close_check.rs`, and `new-plugin-pr-check` to `rust/gsd/src/new_plugin_pr_check.rs`; `-h`/`--help` prints help, an unknown name is a usage error, and no argument warns and returns usage. `rust/gsd/src/lib.rs` declares these as `pub mod` alongside internal modules `argparse`, `process`, `pyint`, `pyread`, `pyregex`, `pytime`, `roadmap`, `superpowers`, `tool_registry`, and `workbook_table`. `rust/gsd/src/files.rs` exports `resolve`, `is_dir`, `is_file`, and `walk` publicly, and `pure`, `plugin_dir`, `make_dirs`, `atomic_write`, `join`, `parent`, `name`, `sorted_names`, `normpath`, and `stat` as `pub(crate)`.

## Contracts

All shown commands follow 0 = clean/complete/qualifying, 1 = findings or missing content, 2 = usage or malformed input, with variations in the source: `rust/gsd/src/docs_ingest_inventory.rs` returns 1 on broken links or unreadable files and 2 when no `--root` is given or no documents are found; `rust/gsd/src/harness_drift.rs` returns 1 only when a file cannot be read, so drift alone does not change the exit code; `rust/gsd/src/marketplace_inventory.rs` maps unsupported schema patterns to 2 and deep schema recursion to 1. `rust/gsd/src/files.rs` treats `NotFound`, `NotADirectory`, and `ELOOP` in `stat` as absence and propagates other metadata errors as errors; `resolve` returns `Err` on link loops and keeps non-existent trailing parts by name. `rust/gsd/src/docs_ingest_inventory.rs` deduplicates documents by resolved path, skips directories starting with `.` and symlinked directories, counts non-regular files as unreadable without opening them, and counts invalid UTF-8 as unreadable after recording byte length and SHA-256. `rust/gsd/src/handoff_packet.rs` appends structural and missing-section entries to `blockers` and reports completeness only when both are empty. `rust/gsd/src/merge_conflict_scan.rs` requires porcelain records to start with two status letters, a space, and a path, and scans only regular files outside `.git` without following symlinked directories.

## Connections

`rust/gsd/src/docs_ingest_inventory.rs` depends on `args`, `codebase_inventory::extension`, `files::{join, parent, pure}`, `pyjson`, `pytext`, `regex`, and `sha2`. `rust/gsd/src/handoff_packet.rs` depends on `argparse`, `args`, `files`, `pyint`, `pyjson`, `pyread`, `pytext`, and `roadmap`. `rust/gsd/src/harness_drift.rs` depends on `args`, `files::{is_dir, is_file, resolve, walk}`, `pyjson`, `pytext`, and `sha2`. `rust/gsd/src/marketplace_inventory.rs` depends on `args`, `files`, `pyjson`, `pyread`, `pyregex`, and `pytext`. `rust/gsd/src/merge_conflict_scan.rs` depends on `argparse`, `args`, `files`, `process::capture`, `pyjson`, `pyread`, and `pytext`, and invokes `git status --porcelain -z` with a 30-second timeout when no porcelain file is supplied. `rust/gsd/src/milestone_close_check.rs` depends on `args`, `files`, `pyjson`, `pytext`, and `roadmap`. `rust/gsd/src/new_plugin_pr_check.rs` depends on `args`, `files::{is_dir, join, normpath, pure}`, `pyjson`, and `pytext`.

## Review notes

Check byte-for-byte output and exit-code parity when parsing, sorting, or error paths change, since ordering uses decoded code points (`Vec<​u32>`) in several modules rather than native string order. In `rust/gsd/src/files.rs`, verify `pure`, `join`, `parent`, and `normpath` separately for `/`, `//`, `.`, and `..` cases, and re-check symlink-loop handling in `resolve` and `follow`. In `rust/gsd/src/docs_ingest_inventory.rs`, test percent-decoding runs, Setext versus ATX heading exclusion, reference-style links, and absolute links rebased under the root. In `rust/gsd/src/marketplace_inventory.rs`, exercise schema keywords, `$ref` resolution, numeric comparison across integers and floats, and the depth limit before changing the validator. In `rust/gsd/src/merge_conflict_scan.rs`, cover both NUL-separated and newline porcelain, rename/copy records, and quoted paths.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/docs_ingest_inventory.rs`
- `rust/gsd/src/files.rs`
- `rust/gsd/src/handoff_packet.rs`
- `rust/gsd/src/harness_drift.rs`
- `rust/gsd/src/lib.rs`
- `rust/gsd/src/main.rs`
- `rust/gsd/src/marketplace_inventory.rs`
- `rust/gsd/src/merge_conflict_scan.rs`
- `rust/gsd/src/milestone_close_check.rs`
- `rust/gsd/src/new_plugin_pr_check.rs`
