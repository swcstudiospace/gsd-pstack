<!-- openwiki:v1 {"module":"rust/gsd/src (3/6)","sourcesHash":"4588215f07a65b7883dce4e97ad1214a17b073aaf56d310800841ecb3e3bf320","sourceSha":"a8fc9968a66b37bdb8dbf825ac3a51d3e9d06652","sources":["rust/gsd/src/merge_conflict_scan.rs","rust/gsd/src/milestone_close_check.rs","rust/gsd/src/new_plugin_pr_check.rs","rust/gsd/src/nyquist_gap_audit.rs","rust/gsd/src/orchestrate_plan_check.rs","rust/gsd/src/plan_import_check.rs","rust/gsd/src/planning_health.rs","rust/gsd/src/planning_stats.rs"]} -->
# rust/gsd/src (3/6)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `rust/gsd/src` implements eight `gsd` subcommands that read repository, planning, or fixture data and emit JSON reports with findings-dependent exit codes.

## Interface

Every file exports only `pub fn run(arguments: &[&[u8]]) -> ExitCode`; no caller is shown in the given sources.

- `rust/gsd/src/merge_conflict_scan.rs`: accepts `--root` and `--porcelain-file`, with empty option values treated as absent.
- `rust/gsd/src/milestone_close_check.rs`: requires a non-empty `--root`.
- `rust/gsd/src/new_plugin_pr_check.rs`: accepts one fixture from the positional operand, `--fixture-file`, or `--fixture-json`, plus optional `--root`; `-` selects stdin.
- `rust/gsd/src/nyquist_gap_audit.rs`: requires a non-empty `--phase-dir`.
- `rust/gsd/src/orchestrate_plan_check.rs`: requires a non-empty `--root`.
- `rust/gsd/src/plan_import_check.rs`: requires a non-empty `--plan`; `--root` defaults to `.`.
- `rust/gsd/src/planning_health.rs`: accepts positional `path`, `--root`, its alias `--repo`, and explicit `--planning`.
- `rust/gsd/src/planning_stats.rs`: requires `--root` and optionally accepts `--commits-file`.

## Contracts

- `rust/gsd/src/merge_conflict_scan.rs`: porcelain records require two status characters, a space, and a path; malformed records fail the whole scan. Unmerged paths are deduplicated and sorted. It skips `.git`, does not descend into symlinked directories, skips unreadable directories and files, counts binary files as scanned, and reports only `<​<​<​<​<​<​<​` followed by whitespace or end-of-line. The live leg runs `git status --porcelain -z` with a 30-second capture timeout.
- `rust/gsd/src/milestone_close_check.rs`: an unreadable or non-UTF-8 `ROADMAP.md`, or one naming no phases, produces no report. Missing `STATE.md`, an unlistable `phases/`, missing phase directories, and missing summaries become blockers; readiness requires zero blockers.
- `rust/gsd/src/new_plugin_pr_check.rs`: more than one fixture source is rejected. The fixture must be an object containing string `name` and `source`, a list-of-strings `files`, and an object `manifest`. Reasons accumulate in code order for invalid names, mismatched source, disallowed files, blocked manifest keys, external paths, missing referenced MCP files, inline MCP servers, and existing case-insensitive `third_party/<​name>` directories.
- `rust/gsd/src/nyquist_gap_audit.rs`: requirement IDs are extracted only from source-classified files. An ID is `covered` only when validation-classified evidence mentions it, `unproven` when only execution evidence mentions it, and `gap` otherwise. Success requires at least one check and no gaps. Unreadable artifact files are treated as empty text.
- `rust/gsd/src/orchestrate_plan_check.rs`: a present `contract.json` takes precedence over source scanning. Without it, adapters need textual stdin, stdout or `console.log`, and literal exit-code evidence. Source-derived and manifest exit codes are restricted to 0..=255; an exit-code digit run over 4300 characters aborts the report.
- `rust/gsd/src/plan_import_check.rs`: the first decision source wins for each ID. A later plan entry with the same ID but different normalized text is a conflict, and an ID with any conflict is removed from `accepted`. No decision sources or no extracted decision IDs produces no report.
- `rust/gsd/src/planning_health.rs`: roadmap/directory cross-checks run only when the roadmap yields phases and the `phases/` listing is complete. A valid `run-ledger/consolidation-map.json` entry can excuse a roadmap phase without its own directory. `STATE.md` references must resolve inside the chosen containment root and exist.
- `rust/gsd/src/planning_stats.rs`: commit entries must be strings or objects; unsupported shapes and malformed commit data produce no report. Findings are sorted by code, path, then detail.

In each `run`, a successful report containing findings maps to `args::FAILED`, reportable bad input maps to `args::USAGE`, and internal failures map to `args::FAILED`; the numeric values of those constants are not shown.

## Connections

All eight use `crate::args` and `crate::pyjson`. Most use `crate::files` and `crate::pytext` for path, directory, and code-point text handling. `rust/gsd/src/merge_conflict_scan.rs` additionally uses `crate::process::capture` and `crate::pyread`; `rust/gsd/src/milestone_close_check.rs`, `rust/gsd/src/planning_stats.rs`, and the shared planning logic use `crate::roadmap`; `rust/gsd/src/planning_health.rs` also uses `crate::pyint`; `rust/gsd/src/plan_import_check.rs` also uses `crate::codebase_inventory::extension`, `crate::pyread`, and `crate::pytext`. Filesystem and process access otherwise comes directly from `std`.

## Review notes

Check byte-oriented paths, non-UTF-8 names, lone surrogates, and `Vec<​u32>` text handling whenever parsing or sorting changes. Check whether unreadable entries are skipped, converted into findings, or abort the report, because that choice differs by file. Check precedence rules: `contract.json` over source evidence, first decision source over later ones, explicit `--planning` over root-derived locations, and fixture-source exclusivity. Check sorting and deduplication before output, report ordering, and that print failure is not masked by the findings-based exit code.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/merge_conflict_scan.rs`
- `rust/gsd/src/milestone_close_check.rs`
- `rust/gsd/src/new_plugin_pr_check.rs`
- `rust/gsd/src/nyquist_gap_audit.rs`
- `rust/gsd/src/orchestrate_plan_check.rs`
- `rust/gsd/src/plan_import_check.rs`
- `rust/gsd/src/planning_health.rs`
- `rust/gsd/src/planning_stats.rs`
