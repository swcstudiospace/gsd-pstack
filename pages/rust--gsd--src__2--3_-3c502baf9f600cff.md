<!-- openwiki:v1 {"module":"rust/gsd/src (2/3)","sourcesHash":"11d91ca36dd33b7e709aadd801939d79b3b3a000160a1b460196763e29dcf124","sourceSha":"09b8b051c4c0c4e8fdf30c12da0b884d3bf1700a","sources":["rust/gsd/src/marketplace_inventory.rs","rust/gsd/src/milestone_close_check.rs","rust/gsd/src/new_plugin_pr_check.rs","rust/gsd/src/nyquist_gap_audit.rs","rust/gsd/src/orchestrate_plan_check.rs","rust/gsd/src/planning_stats.rs","rust/gsd/src/pr_tidy_check.rs","rust/gsd/src/progress_report.rs"]} -->
# rust/gsd/src (2/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These files implement eight read-only `gsd` subcommands that check marketplace, planning, plugin, orchestrate, and pull-request data and emit JSON reports.

## Interface

Each file exports `pub fn run(arguments: &[&[u8]]) -> ExitCode`; no other public items are shown. Except where noted, parsing uses `args::parse` with a file-local `SPEC` and `HELP`, rejects `--self-test` as Python-only, and takes the last occurrence of a repeated value option.

- `rust/gsd/src/marketplace_inventory.rs`: `marketplace-inventory --root DIR`; prints `{counts, marketplace:{plugins}, results}`.
- `rust/gsd/src/milestone_close_check.rs`: `milestone-close-check --root DIR`; prints `{blockers, phases, ready}`.
- `rust/gsd/src/new_plugin_pr_check.rs`: `new-plugin-pr-check [--fixture-file FILE|--fixture-json JSON|fixture] [--root DIR]`, with `-` for stdin; prints `{qualifies, reasons}`.
- `rust/gsd/src/nyquist_gap_audit.rs`: `nyquist-gap-audit --phase-dir DIR`; prints `{checks, gaps, phase}`.
- `rust/gsd/src/orchestrate_plan_check.rs`: `orchestrate-plan-check --root DIR`; prints `{adapters, findings}`.
- `rust/gsd/src/planning_stats.rs`: `planning-stats --root DIR [--commits-file FILE]`; prints `{findings, git, phases, plans, requirements, timeline}`.
- `rust/gsd/src/pr_tidy_check.rs`: `pr-tidy-check --input FILE [--max-files N] [--max-diff N]`, parsed via `args::parse_checked`; prints `{counts, findings}`.
- `rust/gsd/src/progress_report.rs`: `progress-report --root DIR`; prints `{blockers, completed, in_progress, next}`.

## Contracts

All `run` functions return exit `0` only when printing succeeds and no failure condition holds; findings produce `args::FAILED` (1), usage or malformed input produces `args::USAGE` (2), via local `Stop::Unusable/Failed/Unsupported` enums. A successful print that itself fails is returned unchanged.

`rust/gsd/src/marketplace_inventory.rs` validates against tree `schemas/*.schema.json` when present and readable as a JSON object, otherwise embedded `MARKETPLACE_SCHEMA`/`PLUGIN_SCHEMA`, recording a note row on fallback. Its `Validator` implements a subset of JSON Schema (`$ref`, `const`, `enum`, `oneOf`, `type`, object/array/string/number keywords, `format: email|uri`), with depth capped at `MAX_DEPTH = 990`, errors sorted and deduplicated per `Row`. Remote sources (`http:​//`, `https:​//`, `git@​`, `ssh:​//`) are counted not checked; local sources escaping the canonicalised root, missing directories/manifests, duplicate names/sources, name mismatches, and on-disk orphans are findings. Results are invalid if any row has errors.

`rust/gsd/src/milestone_close_check.rs` requires readable UTF-8 `ROADMAP.md` naming at least one phase, else exit 2. Missing `STATE.md`, unreadable `phases/`, missing phase directory, or a directory with no case-insensitive `SUMMARY.MD`/`*-SUMMARY.MD` file are blockers.

`rust/gsd/src/new_plugin_pr_check.rs` requires exactly one fixture source and required string/list/object fields. Reasons cover invalid name, `source != third_party/<​name>`, disallowed or blocked paths (`hooks`, `commands`, `agents`, `skills`, `rules`), missing/mismatched manifest name, outside-folder `logo`/`mcpServers`, unadded `mcpServers` files, inline servers with `command` or non-`https:​//` `url`, and an existing case-insensitive `third_party/<​name>` under `--root`.

`rust/gsd/src/nyquist_gap_audit.rs` extracts requirement IDs matching its hyphenated/numbered patterns from `*PLAN.MD`/`*REQUIREMENTS.MD`, classifies each as `covered`, `unproven`, or `gap` from mentions in validation versus execution artifacts, and is proven only with at least one check and no gaps.

`rust/gsd/src/orchestrate_plan_check.rs` locates adapters under `.`, `adapters`, `scripts/adapters`, or `skills/orchestrate/scripts/adapters`, skipping hidden/excluded directories. A `contract.json` overrides source scanning; otherwise `stdin`, `stdout`/`console.log`, and literal exit codes 0–255 must be advertised. Missing directories or contracts are findings.

`rust/gsd/src/planning_stats.rs` counts roadmap phases, plans with summaries, and requirement checkboxes; git span is `null` without `--commits-file`. Missing roadmap/state, phase-directory mismatches, and malformed commits data are findings or exit 2 as coded.

`rust/gsd/src/pr_tidy_check.rs` validates `{title, body, files:[{path, added, deleted}]}` with non-negative integer counts; ceilings default to 20 files and 400 lines. Warnings do not block; blockers are ceiling breaches, generated-only diffs, and source changes without test changes.

`rust/gsd/src/progress_report.rs` derives completed/in-progress phases from `ROADMAP.md`, phase directories, and plan summaries, and takes blockers from missing files, stale or unmatched phases, and bullets under block/unresolved headings in `STATE.md`.

## Connections

All files depend on `crate::args` for parsing, help, printing, and exit codes. Filesystem and path helpers come from `crate::files`; JSON types and serialisation from `crate::pyjson`. Text handling uses `crate::pytext`, with additional `crate::pyread`, `crate::pyregex`, `crate::pyint`, and `crate::roadmap` where named in each file's imports. Only `std` and these crate modules are used; no external crates appear in the given sources.

## Review notes

Check that exit-code mapping after a failed `args::print` is preserved, that findings stay sorted/deduplicated where coded, and that Python-parity edge cases (surrogate code points as `Vec<​u32>`, big-integer comparison, path normalisation, case folding) are not simplified to plain UTF-8 or native integers. Verify filesystem errors map to the intended `Stop` variant per file, since similar failures yield exit 1 in some files and exit 2 in others. Confirm last-wins handling of repeated options, embedded-schema fallback notes, and that no new filesystem writes are introduced.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/marketplace_inventory.rs`
- `rust/gsd/src/milestone_close_check.rs`
- `rust/gsd/src/new_plugin_pr_check.rs`
- `rust/gsd/src/nyquist_gap_audit.rs`
- `rust/gsd/src/orchestrate_plan_check.rs`
- `rust/gsd/src/planning_stats.rs`
- `rust/gsd/src/pr_tidy_check.rs`
- `rust/gsd/src/progress_report.rs`
