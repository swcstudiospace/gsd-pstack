<!-- openwiki:v1 {"module":"rust/gsd/src (2/3)","sourcesHash":"bdb5f74d81b6f29e73f95cea64cbd2da7f948642b718f95036cb743293e85bae","sourceSha":"9c8b66f56a7be844cb4ac91217c8fc48b46ad5fd","sources":["rust/gsd/src/marketplace_inventory.rs","rust/gsd/src/milestone_close_check.rs","rust/gsd/src/new_plugin_pr_check.rs","rust/gsd/src/nyquist_gap_audit.rs","rust/gsd/src/orchestrate_plan_check.rs","rust/gsd/src/plan_import_check.rs","rust/gsd/src/planning_health.rs"]} -->
# rust/gsd/src (2/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module implements seven read-only `gsd` subcommands, ported from Python scripts, that audit plugin, planning, and adapter trees and print JSON reports to stdout.

## Interface

All exported entry points have the same signature, `pub fn run(arguments: &[&[u8]]) -> ExitCode`; no caller is shown in the provided sources, and all other items are private except unit tests.

- `rust/gsd/src/marketplace_inventory.rs`: `run` requires the last non-empty `--root`; inventories `.cursor-plugin/marketplace.json` against plugin manifests.
- `rust/gsd/src/milestone_close_check.rs`: `run` requires `--root`; reports roadmap phases, `ready`, and `blockers`.
- `rust/gsd/src/new_plugin_pr_check.rs`: `run` accepts a fixture operand, `--fixture-file`, `--fixture-json`, and optional `--root`; reports `qualifies` and `reasons`.
- `rust/gsd/src/nyquist_gap_audit.rs`: `run` requires `--phase-dir`; reports `phase`, `checks`, and `gaps`.
- `rust/gsd/src/orchestrate_plan_check.rs`: `run` requires `--root`; reports adapter contracts and `findings`.
- `rust/gsd/src/plan_import_check.rs`: `run` requires `--plan`, defaults `--root` to `.`, and reports `accepted` and `conflicts`.
- `rust/gsd/src/planning_health.rs`: `run` accepts a path operand, `--root`/`--repo`, or explicit `--planning`; reports `root`, `issues`, and `summary`.

## Contracts

Common behaviour is: `args::parse` handles help and usage errors; a successful print is downgraded to `args::FAILED` when the report contains findings; `Stop::Failed` maps to `FAILED`, while `Stop::Unusable` and marketplace `Stop::Unsupported` map to `args::USAGE`.

`rust/gsd/src/marketplace_inventory.rs` treats a root named `.cursor-plugin` as its parent, prefers tree schemas under `schemas/` only when they parse as JSON objects, otherwise uses embedded schemas with a note, rejects sources escaping the resolved root, skips remote-prefixed sources, and counts duplicate names/sources, missing manifests, and orphan directories. Per-row errors are sorted and deduplicated; recursion beyond depth 990 fails.

`rust/gsd/src/milestone_close_check.rs` fails as unusable when `ROADMAP.md` cannot be read as UTF-8, names no phases, or contains an overlong phase number. Missing `STATE.md`, an unreadable `phases/` listing, missing phase directories, and directories without a case-insensitive `SUMMARY.MD` or `*-SUMMARY.MD` file are blockers.

`rust/gsd/src/new_plugin_pr_check.rs` makes fixture sources mutually exclusive, strictly validates fixture shape, requires `source` to equal `third_party/<​name>`, restricts automatically allowed files and asset suffixes, flags blocked manifest keys and file trees, requires inline MCP server URLs to be `https:​//` without a local `command`, and case-insensitively detects an existing `third_party` entry.

`rust/gsd/src/nyquist_gap_audit.rs` extracts requirement IDs only from source-named files, classifies evidence as validation or execution by filename suffix, and marks an ID `covered` only with validation evidence, `gap` with none, and `unproven` otherwise. Success requires at least one check and no gaps.

`rust/gsd/src/orchestrate_plan_check.rs` searches adapter locations in a fixed order, prefers `contract.json` when present, otherwise infers stdin/stdout/exit-code advertising from source files while excluding test/support directories. Exit codes are literal values in `0..=255`; an overlong numeric literal fails.

`rust/gsd/src/plan_import_check.rs` parses Markdown or JSON plans, uppercases IDs, normalizes comparison text, flags duplicate plan IDs with differing text and plan entries differing from the first decision seen for that ID, and requires at least one decision source and one decision ID.

`rust/gsd/src/planning_health.rs` cross-checks roadmap phases, numbered phase directories, duplicate numbers, orphan artifacts, broken symlinks, consolidation-map entries, and `STATE.md` references that must resolve inside the containment root. A NUL byte in a state reference fails rather than becoming an issue.

## Connections

These files depend on `crate::args` for parsing, help, printing, and exit codes; `crate::files` for path joining, normalization, resolution, and directory inspection; `crate::pyjson` for Python-shaped JSON values and output; and `crate::pytext` for code-point text handling. Individual files also use `crate::pyread` and `crate::pyregex` in `rust/gsd/src/marketplace_inventory.rs`, `crate::roadmap` in `rust/gsd/src/milestone_close_check.rs`, `crate::codebase_inventory::extension` and `crate::pyread` in `rust/gsd/src/plan_import_check.rs`, and `crate::pyint` plus `crate::pyread` in `rust/gsd/src/planning_health.rs`.

## Review notes

Check Python-fidelity edges first: `Vec<​u32>` text and lone-surrogate handling, exact integer/float comparison, regex and word-boundary emulation, case folding, sorting and deduplication, and depth limits. Verify that filesystem failures map to the intended `Stop` variant rather than being swallowed, except where the code explicitly treats unreadable listings or files as empty. Check containment after path normalization and symlink resolution, especially source escapes, state references, and existing-plugin detection. Confirm that changes to report fields preserve key names, ordering inputs, counts, and the success/failure exit-code condition in each `run`.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/marketplace_inventory.rs`
- `rust/gsd/src/milestone_close_check.rs`
- `rust/gsd/src/new_plugin_pr_check.rs`
- `rust/gsd/src/nyquist_gap_audit.rs`
- `rust/gsd/src/orchestrate_plan_check.rs`
- `rust/gsd/src/plan_import_check.rs`
- `rust/gsd/src/planning_health.rs`
