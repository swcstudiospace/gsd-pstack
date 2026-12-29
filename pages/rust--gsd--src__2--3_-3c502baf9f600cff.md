<!-- openwiki:v1 {"module":"rust/gsd/src (2/3)","sourcesHash":"cf698f0add9626295c464bddc0145bd7a52a2326f22a70bc1b9a39f43169357a","sourceSha":"0ecff0b2695cba5b6d909000287b522bbba5e5e3","sources":["rust/gsd/src/marketplace_inventory.rs","rust/gsd/src/milestone_close_check.rs","rust/gsd/src/new_plugin_pr_check.rs","rust/gsd/src/nyquist_gap_audit.rs","rust/gsd/src/orchestrate_plan_check.rs","rust/gsd/src/plan_import_check.rs","rust/gsd/src/planning_stats.rs"]} -->
# rust/gsd/src (2/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These modules implement read-only `gsd` subcommands that validate planning, plugin, and adapter trees and print JSON reports.

## Interface

- `rust/gsd/src/marketplace_inventory.rs`, `rust/gsd/src/milestone_close_check.rs`, `rust/gsd/src/new_plugin_pr_check.rs`, `rust/gsd/src/nyquist_gap_audit.rs`, `rust/gsd/src/orchestrate_plan_check.rs`, `rust/gsd/src/plan_import_check.rs`, and `rust/gsd/src/planning_stats.rs` each export `pub fn run(arguments: &[&[u8]]) -> ExitCode`.
- No caller is shown in the provided sources; `run` parses arguments through each module’s private `SPEC`, invokes its internal check, and returns an exit code.
- `rust/gsd/src/new_plugin_pr_check.rs` additionally accepts a fixture positionally, by file, inline JSON, or stdin.

## Contracts

- All modules map success or findings to exit `0` or `1`, and usage, malformed-input, or unsupported cases to `1` or `2` according to their private `Stop` variants; successful printing is required before a findings code replaces success.
- `rust/gsd/src/marketplace_inventory.rs` validates marketplace and plugin manifests against tree schemas or embedded fallbacks, reports duplicate names/sources, missing or malformed manifests, remote sources, escaping sources, and orphan directories, and caps schema recursion at depth `990`.
- `rust/gsd/src/milestone_close_check.rs` requires named roadmap phases, `STATE.md`, and a summary in each phase directory.
- `rust/gsd/src/new_plugin_pr_check.rs` requires mutually exclusive fixture inputs and enforces plugin naming, `third_party/<​name>` source layout, allowed files, manifest name, blocked top-level capabilities, contained paths, and MCP server rules.
- `rust/gsd/src/nyquist_gap_audit.rs` extracts requirement IDs from source artifacts and marks each as `covered`, `gap`, or `unproven` from validation and execution artifacts.
- `rust/gsd/src/orchestrate_plan_check.rs` requires each adapter to advertise stdin, stdout, and exit codes, either through `contract.json` or recognized source patterns.
- `rust/gsd/src/plan_import_check.rs` rejects malformed or entry-less plans and decision sources, and reports duplicate differing plan entries and conflicts with locked decisions.
- `rust/gsd/src/planning_stats.rs` reports missing roadmap/state files, roadmap-directory mismatches, plan completion, requirements checkboxes, file timeline, and optional commit dates.

## Connections

- All modules depend on `crate::args` for parsing and output, `crate::files` for path handling, and `crate::pyjson` for JSON values and printing.
- `rust/gsd/src/marketplace_inventory.rs` also uses `crate::pyread` and `crate::pyregex`.
- `rust/gsd/src/milestone_close_check.rs` and `rust/gsd/src/planning_stats.rs` use `crate::roadmap`; `rust/gsd/src/planning_stats.rs` also uses filesystem metadata for timeline dates.
- `rust/gsd/src/plan_import_check.rs` uses `crate::codebase_inventory::extension`, `crate::pyread`, and `crate::pytext`.
- `rust/gsd/src/orchestrate_plan_check.rs` uses `crate::pyread` and `crate::pytext`.

## Review notes

- Check changes to argument parsing, `Stop` mappings, and output printing together, since they jointly determine exit behavior.
- Preserve Python-compatible text handling based on `Vec<​u32>` code points, numeric comparison, casing, path normalization, and sorting or deduplication where present.
- Re-test malformed JSON, missing files or directories, unreadable directories, escaping paths, duplicate entries, boundary numbers, and empty collections.
- In `rust/gsd/src/marketplace_inventory.rs`, review schema-keyword, `$ref`, pattern, and recursion changes against embedded-schema fallback behavior.
- In `rust/gsd/src/new_plugin_pr_check.rs` and `rust/gsd/src/plan_import_check.rs`, review case handling and path containment before changing reasons or conflict ordering.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/marketplace_inventory.rs`
- `rust/gsd/src/milestone_close_check.rs`
- `rust/gsd/src/new_plugin_pr_check.rs`
- `rust/gsd/src/nyquist_gap_audit.rs`
- `rust/gsd/src/orchestrate_plan_check.rs`
- `rust/gsd/src/plan_import_check.rs`
- `rust/gsd/src/planning_stats.rs`
