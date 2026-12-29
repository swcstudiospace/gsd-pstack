<!-- openwiki:v1 {"module":"rust/gsd/src (2/3)","sourcesHash":"33c352581baa62a0447caaeb477370774cc98fb03c6923018be413d22ce046f8","sourceSha":"ec117dc7001645a4ee0d07b914ed0c0f910e5425","sources":["rust/gsd/src/marketplace_inventory.rs","rust/gsd/src/milestone_close_check.rs","rust/gsd/src/new_plugin_pr_check.rs","rust/gsd/src/nyquist_gap_audit.rs","rust/gsd/src/planning_stats.rs","rust/gsd/src/progress_report.rs","rust/gsd/src/pstack_docs_check.rs"]} -->
# rust/gsd/src (2/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part implements seven read-only `gsd` subcommands that audit plugin, planning, and documentation trees and emit JSON reports.

## Interface (exported names and what calls them)

Each file exposes only `pub fn run(arguments: &[&[u8]]) -> ExitCode`; all other items are private, and no caller is shown in the given source.

- `rust/gsd/src/marketplace_inventory.rs`: `run` requires `--root`; validates `.cursor-plugin/marketplace.json` and local plugins against tree `schemas/*.schema.json` or embedded schemas, printing `{counts, marketplace, results}`.
- `rust/gsd/src/milestone_close_check.rs`: `run` requires `--root`; prints `{phases, ready, blockers}` for roadmap phases.
- `rust/gsd/src/new_plugin_pr_check.rs`: `run` takes a fixture operand, `--fixture-file`, or `--fixture-json`, plus optional `--root`; prints `{qualifies, reasons}`.
- `rust/gsd/src/nyquist_gap_audit.rs`: `run` requires `--phase-dir`; prints `{phase, checks, gaps}`.
- `rust/gsd/src/planning_stats.rs`: `run` requires `--root`, optional `--commits-file`; prints `{findings, git, phases, plans, requirements, timeline}`.
- `rust/gsd/src/progress_report.rs`: `run` requires `--root`; prints `{blockers, completed, in_progress, next}`.
- `rust/gsd/src/pstack_docs_check.rs`: `run` takes the last value as root; prints `{counts: {by_id}, findings}` comparing `pstack` docs against its tree.

## Contracts (invariants and failure behaviour the code enforces)

Successful reports are printed with `args::print(&​pyjson::dumps(...))`; a failed print overrides the report-based exit code. Otherwise exit `1` signals findings (`invalid`, not `ready`, non-empty `reasons`, gaps or no checks, findings, blockers, findings respectively) and exit `2` signals usage or unusable input.

Each file maps its private `Stop`/`Failed` enum to codes: in `rust/gsd/src/marketplace_inventory.rs` `Unsupported(String)` maps to `2` and `Failed(String)` to `1`; the other audit files use `Unusable`/`Failed` similarly, except `rust/gsd/src/pstack_docs_check.rs` which only has `Failed` for exit `1` and inline usage failures for exit `2`.

`rust/gsd/src/marketplace_inventory.rs` caps schema recursion at `MAX_DEPTH = 990`, returns `Unsupported` for unmatchable schema patterns and for `repr` of multi-key objects, sorts and deduplicates each row's errors in `Row::new`, treats remote `source` prefixes separately, rejects sources whose resolved path is not inside the base, counts duplicates by name and by normalized source, and flags top-level on-disk plugin directories whose first path segment is unlisted as orphans.

`rust/gsd/src/new_plugin_pr_check.rs` enforces exactly one fixture source, requires `name`, `source`, `files`, and `manifest` keys with exact types, and appends reasons in a fixed order: name validity, `source == third_party/<​name>`, file allowlist, blocked keys, escaping `logo`/`mcpServers`, and inline MCP servers requiring an object without `command` and with an `https:​//` `url`.

`rust/gsd/src/nyquist_gap_audit.rs` extracts requirement IDs with hand-written scanners for hyphenated and numbered forms; a phase is `covered` only if a validation artifact mentions the ID, `unproven` if only execution artifacts mention it, otherwise `gap`, and `proven` requires at least one check and no gaps.

## Connections (what it depends on)

All files depend on `crate::args` for parsing, help, warnings, and exit-code constants, and on `crate::pyjson` for `Loaded`/`Value` and serialization. Most use `crate::files` for path joining, normalization, and filesystem probes, and `crate::pytext` for Python-compatible text handling; strings are often represented as `Text = Vec<​u32>` of code points to preserve lone surrogates.

`rust/gsd/src/marketplace_inventory.rs` additionally uses `crate::pyregex::Pattern`, the `regex` crate, and the standard library filesystem. `rust/gsd/src/milestone_close_check.rs`, `rust/gsd/src/planning_stats.rs`, and `rust/gsd/src/progress_report.rs` use `crate::roadmap` for planning paths, phase numbers, and directory scanning. `rust/gsd/src/pstack_docs_check.rs` uses the `regex` crate with fixed `LazyLock` patterns.

## Review notes (what to check when it changes)

Check exit-code mapping for every `Stop` variant and every early return, because the mappings differ per file. Check Python-parity helpers in `rust/gsd/src/marketplace_inventory.rs` — numeric comparison, `NaN` equality, `repr` quoting, and `$ref` resolution — and the `Unsupported` paths they can trigger. Verify path containment and normalization changes (`inside`, `normalized`, `normpath`) against symlink and `..` cases, and verify schema fallback notes in `load_schema` still reach the marketplace row.

For the planning files, check that phase-number overflow, summary filename matching, and heading or checkbox parsing stay aligned with `crate::roadmap`. For `rust/gsd/src/pstack_docs_check.rs`, check the fixed regexes, count-claim parsing in `number`, and slash-command and model checks against the `SETUP` skill text.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/marketplace_inventory.rs`
- `rust/gsd/src/milestone_close_check.rs`
- `rust/gsd/src/new_plugin_pr_check.rs`
- `rust/gsd/src/nyquist_gap_audit.rs`
- `rust/gsd/src/planning_stats.rs`
- `rust/gsd/src/progress_report.rs`
- `rust/gsd/src/pstack_docs_check.rs`
