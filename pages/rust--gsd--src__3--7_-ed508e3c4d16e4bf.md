<!-- openwiki:v1 {"module":"rust/gsd/src (3/7)","sourcesHash":"b1895ee6020a844c31d6ae15986fd6c8299aedde0723ee8878f61dce9330fb50","sourceSha":"f43d942d9bfc840e8ab3a35be7521d3c420f9fed","sources":["rust/gsd/src/marketplace_inventory.rs","rust/gsd/src/merge_conflict_scan.rs","rust/gsd/src/milestone_close_check.rs","rust/gsd/src/new_plugin_pr_check.rs","rust/gsd/src/nyquist_gap_audit.rs","rust/gsd/src/orchestrate_plan_check.rs","rust/gsd/src/plan_import_check.rs"]} -->
# rust/gsd/src (3/7)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements seven `gsd` subcommands that inspect plugin, planning, and working-tree state and print JSON reports.

## Interface

- `rust/gsd/src/marketplace_inventory.rs`: `pub fn run(arguments: &[&[u8]]) -> ExitCode`; requires non-empty `--root`, rejects `--self-test` via `SPEC.python_only`, prints sorted JSON with `counts`, `marketplace.plugins`, and per-path `results`.
- `rust/gsd/src/merge_conflict_scan.rs`: `pub fn run(arguments: &[&[u8]]) -> ExitCode`; takes `--root` and `--porcelain-file`, explicitly rejects `--self-test`, prints `unmerged`, `conflict_markers`, and `counts`.
- `rust/gsd/src/milestone_close_check.rs`: `pub fn run(arguments: &[&[u8]]) -> ExitCode`; requires non-empty `--root`, prints `{blockers, phases, ready}`.
- `rust/gsd/src/new_plugin_pr_check.rs`: `pub fn run(arguments: &[&[u8]]) -> ExitCode`; takes positional `fixture`, `--fixture-file`, `--fixture-json`, or `--root`, prints `{qualifies, reasons}`.
- `rust/gsd/src/nyquist_gap_audit.rs`: `pub fn run(arguments: &[&[u8]]) -> ExitCode`; requires non-empty `--phase-dir`, prints `{checks, gaps, phase}`.
- `rust/gsd/src/orchestrate_plan_check.rs`: `pub fn run(arguments: &[&[u8]]) -> ExitCode`; requires non-empty `--root`, prints `{adapters, findings}`.
- `rust/gsd/src/plan_import_check.rs`: `pub fn run(arguments: &[&[u8]]) -> ExitCode`; requires non-empty `--plan`, defaults `--root` to `.`, prints `{accepted, conflicts}`. No caller is shown in these files.

## Contracts

- Common pattern: `args::parse`/`Parser::parse` handles `-h` and usage errors; successful printing is followed by exit `1` (`args::FAILED`) when findings exist, otherwise the print result is returned. `Stop::Unusable`-style errors map to `2`, `Stop::Failed`-style errors map to `1`, with wording differing per file.
- `rust/gsd/src/marketplace_inventory.rs`: Missing or malformed `.cursor-plugin/marketplace.json` and per-plugin `.cursor-plugin/plugin.json` become sorted, deduplicated row errors. Remote sources (`http:​//`, `https:​//`, `git@​`, `ssh:​//`) are counted, not checked. Local sources escaping the resolved root, missing directories, duplicate names, duplicate normalized sources, name mismatches, and top-level on-disk directories not listed are reported. Schemas under `schemas/` are used only when they parse as JSON objects; otherwise embedded `MARKETPLACE_SCHEMA`/`PLUGIN_SCHEMA` are used and a note is added to manifest errors. Schema recursion beyond `MAX_DEPTH` (990) and unmatchable patterns produce `Stop` errors; `repr` of multi-key objects is unsupported.
- `rust/gsd/src/merge_conflict_scan.rs`: Porcelain input is treated as `-z` output iff it contains NUL. Lines must start with two status letters, a space, and a path, otherwise the whole scan is refused with exit `2`. Unmerged selection covers `U` in either position plus `DD`/`AA`; rename/copy originals are skipped in `-z` mode and ` -> ` targets are taken in line mode. Marker scan skips `.git`, does not descend into symlinked directories, skips unreadable entries/files and files containing NUL, and counts only files actually read; a marker is a line beginning with seven `<​` followed by end-of-line or whitespace. Live git is run with a 30-second timeout.
- `rust/gsd/src/milestone_close_check.rs`: `ROADMAP.md` under the resolved planning directory must be readable UTF-8 and name at least one phase, otherwise exit `2`. Missing `STATE.md`, an unlistable `phases/` directory, missing phase directories, and phases with no `SUMMARY.MD` or `*-SUMMARY.MD` file (case-insensitive) are blockers; `ready` is true only when `blockers` is empty.
- `rust/gsd/src/new_plugin_pr_check.rs`: Exactly one fixture source is allowed; the fixture must be an object with string `name`/`source`, a string list `files`, and an object `manifest`. Reasons accumulate in code order: invalid name, `source` not equal to `third_party/<​name>`, file placement/type violations, blocked top-level entries (`hooks`, `commands`, `agents`, `skills`, `rules`), missing or mismatched plugin manifest name, blocked manifest keys, `logo`/`mcpServers` paths escaping the folder, `mcpServers` file references not added, inline MCP servers with `command` or non-`https:​//` `url`, and a case-insensitively existing `third_party/<​name>` under `--root`.
- `rust/gsd/src/nyquist_gap_audit.rs`: Requirement ids are extracted only from source-classified files (`PLAN.MD`, `REQUIREMENTS.MD` suffixes after upper-casing). An id is `covered` only if a validation-classified file (`VALIDATION.MD`, `VERIFICATION.MD`) mentions it with word boundaries; execution-only mentions (`SUMMARY.MD`, `UAT.MD`) yield `unproven`, no mentions yield `gap`. Exit `1` occurs when there are no checks or any gap/unproven id.
- `rust/gsd/src/orchestrate_plan_check.rs`: The adapters directory is resolved in fixed candidate order, including the root itself when named `adapters`. A present `contract.json` takes precedence over source scanning; malformed manifests produce a `malformed_contract` finding and an empty contract. Without a manifest, stdin/stdout advertisement and literal exit codes in `0..=255` are inferred from source files outside excluded directories; each missing element is a separate finding.
- `rust/gsd/src/plan_import_check.rs`: Plans are parsed as JSON when the file extension is `.json` or the first non-space character is `[` or `{`; otherwise Markdown entries are extracted. Decision sources are tried in fixed order (`STATE.md`, `CONTEXT.md`, then `.planning/` variants, then phase folders), resolved-path duplicates are dropped, and the first entry per id wins. Conflicts are reported for duplicate plan ids with differing normalized text and for plan text differing from the locked decision; ids with any conflict are removed from `accepted`.

## Connections

- Shared: `crate::args` for parsing, help, printing, and exit codes; `crate::files` for path joining, normalization, and filesystem probes; `crate::pyjson` for Python-shaped JSON values and output; `crate::pytext` and `crate::pyread` for code-point text and file reading.
- File-specific: `rust/gsd/src/marketplace_inventory.rs` also uses `crate::pyregex::Pattern`; `rust/gsd/src/merge_conflict_scan.rs` uses `crate::argparse` and `crate::process::capture` for the git subprocess; `rust/gsd/src/milestone_close_check.rs` uses `crate::roadmap`; `rust/gsd/src/plan_import_check.rs` uses `crate::codebase_inventory::extension`.

## Review notes

- Check any change to `Text = Vec<​u32>` handling, surrogate handling, and sorting/dedup, since output ordering and Python-style string comparison depend on them.
- Check exit-code mapping separately for usage errors, malformed input, filesystem `cannot look at` failures, and successful-print-with-findings; the classification differs across files.
- Check path containment and normalization in `rust/gsd/src/marketplace_inventory.rs` and `rust/gsd/src/new_plugin_pr_check.rs`, especially `..`, backslash, `./`, and symlink resolution.
- Check parser edge cases against the inline `#[cfg(test)]` modules, which cover number comparison, porcelain parsing, marker matching, plugin names/allowed files, requirement-id extraction, adapter contract detection, and plan-id extraction.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/marketplace_inventory.rs`
- `rust/gsd/src/merge_conflict_scan.rs`
- `rust/gsd/src/milestone_close_check.rs`
- `rust/gsd/src/new_plugin_pr_check.rs`
- `rust/gsd/src/nyquist_gap_audit.rs`
- `rust/gsd/src/orchestrate_plan_check.rs`
- `rust/gsd/src/plan_import_check.rs`
