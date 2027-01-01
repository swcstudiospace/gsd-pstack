<!-- openwiki:v1 {"module":"rust/gsd/src (3/6)","sourcesHash":"b1895ee6020a844c31d6ae15986fd6c8299aedde0723ee8878f61dce9330fb50","sourceSha":"3272e97df103c9e6509f45168f1078a2166f213a","sources":["rust/gsd/src/marketplace_inventory.rs","rust/gsd/src/merge_conflict_scan.rs","rust/gsd/src/milestone_close_check.rs","rust/gsd/src/new_plugin_pr_check.rs","rust/gsd/src/nyquist_gap_audit.rs","rust/gsd/src/orchestrate_plan_check.rs","rust/gsd/src/plan_import_check.rs"]} -->
# rust/gsd/src (3/6)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module implements seven read-only `gsd` subcommands that validate plugin, planning, orchestration, and version-control state and emit JSON reports.

## Interface

All given files expose only `pub fn run(arguments: &[&[u8]]) -> ExitCode`; all other items are private, with unit tests under `#[cfg(test)]`.

- `rust/gsd/src/marketplace_inventory.rs`: `run` requires the last non-empty `--root`; `--self-test` is in `SPEC.python_only`.
- `rust/gsd/src/merge_conflict_scan.rs`: `run` uses `PARSER` with `--root`, `--porcelain-file`, and `--self-test`; `--self-test` returns a usage error, and empty option values are treated as absent.
- `rust/gsd/src/milestone_close_check.rs`: `run` requires the last non-empty `--root`.
- `rust/gsd/src/new_plugin_pr_check.rs`: `run` accepts positional `fixture`, `--fixture-file`, `--fixture-json`, and optional `--root`.
- `rust/gsd/src/nyquist_gap_audit.rs`: `run` requires the last non-empty `--phase-dir`.
- `rust/gsd/src/orchestrate_plan_check.rs`: `run` requires the last non-empty `--root`.
- `rust/gsd/src/plan_import_check.rs`: `run` requires non-empty `--plan`; `--root` defaults to `b"."`.

## Contracts

- Each `run` returns the print result when printing succeeds except that findings convert success to `args::FAILED`; usage-shaped failures return `args::USAGE`, and internal `Stop::Failed`/`Failed::Broken` cases return `args::FAILED`.
- `rust/gsd/src/marketplace_inventory.rs` sorts and deduplicates row errors, counts duplicates, entries, checked/missing manifests, on-disk plugins, orphans, remote sources, valid and invalid rows, rejects sources whose resolved directory is not inside the resolved base, and caps schema recursion at `MAX_DEPTH` of 990.
- `rust/gsd/src/merge_conflict_scan.rs` deduplicates and sorts unmerged paths and markers, treats a NUL-containing input as `-z` porcelain, skips `.git` directories and symlinked directories during traversal, skips files containing NUL when scanning markers, and times out live `git` after 30 seconds.
- `rust/gsd/src/milestone_close_check.rs` reports a phase as `complete`, `missing_dir`, or `missing_summary`; blockers also include missing `STATE.md` and an unreadable `phases/` directory, and readiness is exactly an empty blocker list.
- `rust/gsd/src/new_plugin_pr_check.rs` enforces mutual exclusion of fixture sources, requires fixture `files`, `manifest`, `name`, and `source`, and accumulates qualification reasons in a fixed order rather than stopping at the first.
- `rust/gsd/src/nyquist_gap_audit.rs` classifies each requirement id as `covered` only when validation evidence mentions it, `unproven` when only execution evidence mentions it, and `gap` when no evidence mentions it; provenance requires at least one check and no gaps.
- `rust/gsd/src/orchestrate_plan_check.rs` prefers `contract.json` over source-text heuristics for an adapter, sorts findings, and treats missing, unreadable, or empty adapters directories as findings.
- `rust/gsd/src/plan_import_check.rs` keeps the first decision seen for an id, flags duplicate plan entries whose normalized text differs, flags plan text differing from the locked decision, and removes conflicted ids from `accepted`.

## Connections

- Shared: `crate::args` for parsing, help, warnings, printing, and exit-code constants; `crate::files` for path joining, normalization, resolution, and filesystem probes; `crate::pyjson` for Python-shaped JSON values and printing.
- `rust/gsd/src/marketplace_inventory.rs` also uses `crate::pyread`, `crate::pyregex::Pattern`, and `crate::pytext`; it validates against embedded schemas or `schemas/marketplace.schema.json` and `schemas/plugin.schema.json` when those files parse as JSON objects.
- `rust/gsd/src/merge_conflict_scan.rs` also uses `crate::argparse`, `crate::process::capture`, `crate::pyread`, and `crate::pytext`, and runs `git status --porcelain -z` when no fixture file is given.
- `rust/gsd/src/milestone_close_check.rs` also uses `crate::roadmap` and `crate::pytext`.
- `rust/gsd/src/nyquist_gap_audit.rs` and `rust/gsd/src/orchestrate_plan_check.rs` also use `crate::pytext`; the latter also uses `crate::pyread`.
- `rust/gsd/src/plan_import_check.rs` also uses `crate::codebase_inventory::extension`, `crate::pyread`, and `crate::pytext`.

## Review notes

- Check changes to `Text = Vec<​u32>` handling, surrogate handling, and Python-compatible number, equality, and case logic in `rust/gsd/src/marketplace_inventory.rs`, `rust/gsd/src/new_plugin_pr_check.rs`, and `rust/gsd/src/plan_import_check.rs`.
- Check sort, dedup, and ordering changes wherever report arrays are built, especially row errors, unmerged paths, markers, findings, and conflicts.
- Check filesystem-error mapping carefully: several paths convert lookup failures to `Stop::Failed`, while others deliberately substitute empty results, skip entries, or add blockers/findings.
- Check path-boundary logic in `normalized`/`inside`, `outside`, `exists_below`, `decision_sources`, and adapter discovery, since these decide containment, duplicates, orphans, and precedence.
- Check parser changes against each file's `SPEC` or `PARSER`, including repeated-option “last wins” behaviour, empty-value handling, and the divergent `--self-test` handling.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/marketplace_inventory.rs`
- `rust/gsd/src/merge_conflict_scan.rs`
- `rust/gsd/src/milestone_close_check.rs`
- `rust/gsd/src/new_plugin_pr_check.rs`
- `rust/gsd/src/nyquist_gap_audit.rs`
- `rust/gsd/src/orchestrate_plan_check.rs`
- `rust/gsd/src/plan_import_check.rs`
