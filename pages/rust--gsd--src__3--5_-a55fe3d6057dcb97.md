<!-- openwiki:v1 {"module":"rust/gsd/src (3/5)","sourcesHash":"9fa031ae50048f595347743b2d5bc84b1f59cffc73cffcdce2d73c8d5ac2e383","sourceSha":"d9fe7ce56eb42c0ecfdd675c67bd7fc89fae4559","sources":["rust/gsd/src/nyquist_gap_audit.rs","rust/gsd/src/orchestrate_plan_check.rs","rust/gsd/src/plan_import_check.rs","rust/gsd/src/planning_health.rs","rust/gsd/src/planning_stats.rs","rust/gsd/src/pr_tidy_check.rs","rust/gsd/src/progress_report.rs","rust/gsd/src/pstack_docs_check.rs"]} -->
# rust/gsd/src (3/5)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `rust/gsd/src` contains read-only Rust ports of Python audit scripts that inspect planning, orchestrate, pull-request, and pstack trees and print JSON reports to stdout.

## Interface

- Each file exports only `run(arguments: &[&[u8]]) -> ExitCode`; no caller is shown in the given sources.
- `rust/gsd/src/nyquist_gap_audit.rs`: `gsd nyquist-gap-audit --phase-dir DIR`, printing `{phase, checks, gaps}`.
- `rust/gsd/src/orchestrate_plan_check.rs`: `gsd orchestrate-plan-check --root DIR`, printing `{adapters, findings}`.
- `rust/gsd/src/plan_import_check.rs`: `gsd plan-import-check --plan FILE [--root DIR]`, printing `{accepted, conflicts}`; `--root` defaults to `.`.
- `rust/gsd/src/planning_health.rs`: `gsd planning-health [--root DIR] [--repo DIR] [--planning DIR] [path]`, printing `{root, issues, summary}`.
- `rust/gsd/src/planning_stats.rs`: `gsd planning-stats --root DIR [--commits-file FILE]`, printing `{findings, git, phases, plans, requirements, timeline}`.
- `rust/gsd/src/pr_tidy_check.rs`: `gsd pr-tidy-check --input FILE [--max-files N] [--max-diff N]`, with defaults `20` and `400`, printing `{counts, findings}`.
- `rust/gsd/src/progress_report.rs`: `gsd progress-report --root DIR`, printing `{blockers, completed, in_progress, next}`.
- `rust/gsd/src/pstack_docs_check.rs`: `gsd pstack-docs-check [--root DIR]`, printing `{counts, findings}`; its implementation uses the last parsed value as `--root`.

## Contracts

- All commands return `0` on success with no reportable findings, `1` when findings/blockers/gaps/conflicts are present or a `Stop::Failed` path is taken, and `2` for usage errors or specified unusable inputs; a failed `args::print` result is returned unchanged instead of being converted to `1`.
- `nyquist_gap_audit.rs` classifies files by upper-cased suffix into source, validation, and execution kinds; each requirement id is `covered`, `gap`, or `unproven`, and success requires at least one check and no gaps.
- `orchestrate_plan_check.rs` prefers `contract.json` when present, otherwise infers `stdin`, `stdout`, and literal exit codes in `0..=255` from source files, excluding test/support directories and excluded child names.
- `plan_import_check.rs` extracts ids from Markdown headings, list items, and decision lines, or from JSON list/object entries; duplicate differing plan text and text differing from the first-seen locked decision become conflicts, and conflicted ids are removed from `accepted`.
- `planning_health.rs` cross-checks `ROADMAP.md`, numbered `phases/` directories, consolidation-map entries, orphan artifacts, broken symlinks, and `.planning/` references in `STATE.md`, including containment checks for resolved state references.
- `planning_stats.rs` counts roadmap phases, phase directories, plans with summaries, requirement checkboxes, file-mtime timeline dates, and optional commit dates; malformed commit data and out-of-range years are split between exit `1` and exit `2` paths.
- `pr_tidy_check.rs` validates the fixture shape before checking, rejects negative or over-long counts, separates warnings from blockers, and blocks on file/diff ceilings, generated-only diffs, and source changes without test changes.
- `progress_report.rs` derives `next.action` as `plan-phase`, `execute-plan`, or `complete-phase` for the first incomplete roadmap phase, and treats missing roadmap/state files and complete-but-unchecked phases as blockers.
- `pstack_docs_check.rs` checks count claims, slash commands, links and heading anchors, `subagent_type` names, and model mentions against the resolved pstack tree and `skills/setup-pstack/SKILL.md`.

## Connections

- Shared local modules used across these files include `crate::args`, `crate::files`, `crate::pyjson`, and `crate::pytext`.
- `orchestrate_plan_check.rs`, `plan_import_check.rs`, `planning_health.rs`, and `pr_tidy_check.rs` also use `crate::pyread`; `plan_import_check.rs` uses `crate::codebase_inventory::extension`.
- `planning_health.rs` and `pr_tidy_check.rs` use `crate::pyint`; `planning_stats.rs` and `progress_report.rs` use `crate::roadmap`.
- `pstack_docs_check.rs` additionally depends on the external `regex` crate and `std::sync::LazyLock` for its fixed patterns.

## Review notes

- Check Python-parity edge cases in pattern emulation: word boundaries, case-insensitive letter equivalences, hyphenated and numbered ids, checkbox and heading parsing, and claim/model matching.
- Check `Vec<​u32>` text handling for surrogate or non-UTF-8 names, plus `strip_points`, `universal_newlines`, and decoded path output.
- Verify sort order for checks, findings, conflicts, issues, and blockers, since several reports sort before serialisation.
- Verify unreadable-input behaviour file by file, because some paths skip unreadable files, some emit findings, and some return `Stop::Failed` or `Stop::Unusable`.
- When changing parsing or classification, update the embedded `#[cfg(test)]` cases that pin boundary behaviour for ids, mentions, dates, checkboxes, counts, slash commands, and model names.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/nyquist_gap_audit.rs`
- `rust/gsd/src/orchestrate_plan_check.rs`
- `rust/gsd/src/plan_import_check.rs`
- `rust/gsd/src/planning_health.rs`
- `rust/gsd/src/planning_stats.rs`
- `rust/gsd/src/pr_tidy_check.rs`
- `rust/gsd/src/progress_report.rs`
- `rust/gsd/src/pstack_docs_check.rs`
