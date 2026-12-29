<!-- openwiki:v1 {"module":"rust/gsd/src (2/3)","sourcesHash":"bd47a48aef1abcb916607d4d54828fbb636f8c82e416f899f0a289b6ab26c4e8","sourceSha":"ab6a9efa50f92fa2843184cd184aee300a6d26d6","sources":["rust/gsd/src/marketplace_inventory.rs","rust/gsd/src/milestone_close_check.rs","rust/gsd/src/new_plugin_pr_check.rs","rust/gsd/src/nyquist_gap_audit.rs","rust/gsd/src/orchestrate_plan_check.rs","rust/gsd/src/planning_stats.rs","rust/gsd/src/progress_report.rs","rust/gsd/src/pstack_docs_check.rs"]} -->
# rust/gsd/src (2/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides read-only Rust ports of Python `gsd` subcommands that validate planning, plugin, and documentation trees and print JSON reports.

## Interface

All eight modules export `run(arguments: &[&[u8]]) -> ExitCode`, parse arguments through their `SPEC`/`HELP` constants, support `-h`, and reject `--self-test` as Python-only.

- `rust/gsd/src/marketplace_inventory.rs`: `gsd marketplace-inventory --root DIR`; prints `{counts, marketplace, results}`. Exit `0` when no row has errors, `1` for findings, `2` for usage errors.
- `rust/gsd/src/milestone_close_check.rs`: `gsd milestone-close-check --root DIR`; prints `{phases, ready, blockers}`. Exit `0` when ready, `1` when blocked, `2` for usage or malformed input.
- `rust/gsd/src/new_plugin_pr_check.rs`: `gsd new-plugin-pr-check [--fixture-file FILE] [--fixture-json JSON] [--root DIR] [fixture]`; `fixture` may be `-` for stdin. Prints `{qualifies, reasons}`; exits `0`, `1`, or `2` accordingly.
- `rust/gsd/src/nyquist_gap_audit.rs`: `gsd nyquist-gap-audit --phase-dir DIR`; prints `{phase, checks, gaps}`. Exit `0` only when checks exist and no gaps remain.
- `rust/gsd/src/orchestrate_plan_check.rs`: `gsd orchestrate-plan-check --root DIR`; prints `{adapters, findings}`. Exit `1` when findings exist.
- `rust/gsd/src/planning_stats.rs`: `gsd planning-stats --root DIR [--commits-file FILE]`; prints `{findings, git, phases, plans, requirements, timeline}`. Exit `1` when findings exist, `2` for usage or malformed commits input.
- `rust/gsd/src/progress_report.rs`: `gsd progress-report --root DIR`; prints `{blockers, completed, in_progress, next}`. Exit `1` when blockers exist.
- `rust/gsd/src/pstack_docs_check.rs`: `gsd pstack-docs-check [--root DIR]`; prints `{counts, findings}`. Exit `1` when findings exist. Unlike the others, it takes the last parsed value rather than explicitly selecting `--root`.

## Contracts

- `rust/gsd/src/marketplace_inventory.rs` validates marketplace and plugin manifests against embedded schemas unless usable `schemas/*.schema.json` files replace them. It reports missing or malformed manifests, duplicate names or normalized sources, sources escaping the root, missing plugin directories, name mismatches, and orphan plugin directories. Remote sources starting `http:​//`, `https:​//`, `git@​`, or `ssh:​//` are counted but not checked locally. Errors are sorted and deduplicated per row.
- `rust/gsd/src/milestone_close_check.rs` requires `ROADMAP.md` to name at least one phase. `STATE.md` must exist, each named phase needs a directory, and at least one matching directory must contain `SUMMARY.MD` or `*-SUMMARY.MD`, case-insensitively.
- `rust/gsd/src/new_plugin_pr_check.rs` requires exactly one fixture source and a fixture object containing string `name` and `source`, a string list `files`, and object `manifest`. It enforces `source == third_party/<​name>`, allowed plugin files and image assets, presence of `.cursor-plugin/plugin.json`, matching manifest name, review reasons for `hooks`, `commands`, `agents`, `skills`, and `rules`, and restrictions on `logo` and `mcpServers` references and inline MCP servers.
- `rust/gsd/src/nyquist_gap_audit.rs` extracts requirement IDs from `PLAN.MD` and `REQUIREMENTS.MD` files. An ID is `covered` only when mentioned by `VALIDATION.MD` or `VERIFICATION.MD`; execution-only mentions are `unproven`, and absent mentions are `gap`.
- `rust/gsd/src/orchestrate_plan_check.rs` requires each adapter to advertise stdin, stdout, and exit codes. `contract.json` takes precedence over source scanning; malformed contracts still produce a `malformed_contract` finding.
- `rust/gsd/src/planning_stats.rs` reports missing `ROADMAP.md`/`STATE.md`, roadmap/directory phase mismatches, plan and requirement counts, file-date timeline, and optional commit dates. It rejects malformed commit structures and out-of-range years.
- `rust/gsd/src/progress_report.rs` derives completion from the roadmap, phase status from directories, plans, summaries, and `STATE.md` headings, and emits stale-roadmap and missing-directory blockers.
- `rust/gsd/src/pstack_docs_check.rs` checks README and guide claims for counts, slash commands, links, anchors, agents, and models against skills, playbooks, agents, and the setup skill.

Common failure behaviour: missing or empty roots are usage errors; unreadable filesystem entries become either findings, empty results, or `Failed` stops depending on the module; successful printing followed by findings maps to exit `1`.

## Connections

All modules depend on `crate::args` and `crate::pyjson`. Most use `crate::files` and `crate::pytext`. `rust/gsd/src/milestone_close_check.rs`, `rust/gsd/src/planning_stats.rs`, and `rust/gsd/src/progress_report.rs` also use `crate::roadmap`. `rust/gsd/src/marketplace_inventory.rs` additionally uses `crate::pyread` and `crate::pyregex`; `rust/gsd/src/orchestrate_plan_check.rs` uses `crate::pyread`; `rust/gsd/src/pstack_docs_check.rs` uses the external `regex` crate.

## Review notes

Check Python-parity edge cases when changing these files: `Vec<​u32>` text handling for lone surrogates, exact numeric comparison, schema recursion depth, sorted output, duplicate handling, path normalization, and exit-code mapping when printing itself fails. Verify unreadable-file behaviour separately for each command because it is not uniform. Also check argument precedence, especially repeated `--root` values and fixture-source mutual exclusion.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/marketplace_inventory.rs`
- `rust/gsd/src/milestone_close_check.rs`
- `rust/gsd/src/new_plugin_pr_check.rs`
- `rust/gsd/src/nyquist_gap_audit.rs`
- `rust/gsd/src/orchestrate_plan_check.rs`
- `rust/gsd/src/planning_stats.rs`
- `rust/gsd/src/progress_report.rs`
- `rust/gsd/src/pstack_docs_check.rs`
