<!-- openwiki:v1 {"module":"rust/gsd/src (3/5)","sourcesHash":"4835b73186d196f919778c17063854a29417ddbae19779947412a547989df196","sourceSha":"afd99a9a55ed0d0627a7d34eb204c112d888ac72","sources":["rust/gsd/src/nyquist_gap_audit.rs","rust/gsd/src/orchestrate_plan_check.rs","rust/gsd/src/plan_import_check.rs","rust/gsd/src/planning_health.rs","rust/gsd/src/planning_stats.rs","rust/gsd/src/pr_tidy_check.rs","rust/gsd/src/process.rs","rust/gsd/src/progress_report.rs","rust/gsd/src/pstack_docs_check.rs"]} -->
# rust/gsd/src (3/5)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements read-only `gsd` audit, check, and report subcommands, plus a timed subprocess helper.

## Interface

Each command exposes `pub fn run(arguments: &[&[u8]]) -> ExitCode`; no external caller is shown in the given source.

- `rust/gsd/src/nyquist_gap_audit.rs`: `gsd nyquist-gap-audit --phase-dir DIR` prints `{phase, checks, gaps}`.
- `rust/gsd/src/orchestrate_plan_check.rs`: `gsd orchestrate-plan-check --root DIR` prints `{adapters, findings}`.
- `rust/gsd/src/plan_import_check.rs`: `gsd plan-import-check --plan FILE [--root DIR]` prints `{accepted, conflicts}`.
- `rust/gsd/src/planning_health.rs`: `gsd planning-health [--root|--repo DIR] [--planning DIR] [path]` prints `{root, issues, summary}`.
- `rust/gsd/src/planning_stats.rs`: `gsd planning-stats --root DIR [--commits-file FILE]` prints `{findings, git, phases, plans, requirements, timeline}`.
- `rust/gsd/src/pr_tidy_check.rs`: `gsd pr-tidy-check --input FILE [--max-files N] [--max-diff N]` prints `{counts, findings}`.
- `rust/gsd/src/progress_report.rs`: `gsd progress-report --root DIR` prints `{blockers, completed, in_progress, next}`.
- `rust/gsd/src/pstack_docs_check.rs`: `gsd pstack-docs-check --root DIR` prints `{counts, findings}`.
- `rust/gsd/src/process.rs`: `pub(crate) fn capture(command, limit)` returns `io::Result<​Option<​Output>>`.

## Contracts

Exit behaviour is uniform where shown: successful printing returns `0` unless findings, gaps, conflicts, blockers, or issues make it `1`; `Stop::Unusable` maps to `2`, `Stop::Failed` to `1`.

In `rust/gsd/src/nyquist_gap_audit.rs`, files ending, after upper-casing, in `PLAN.MD`/`REQUIREMENTS.MD` supply requirement ids, `VALIDATION.MD`/`VERIFICATION.MD` are validation evidence, and `SUMMARY.MD`/`UAT.MD` are execution evidence. An id is `covered` only with a validation mention, otherwise `gap` if unmentioned or `unproven`. Unreadable files read as empty. Empty checks count as not proven.

In `rust/gsd/src/orchestrate_plan_check.rs`, adapters are child directories not excluded or dot-prefixed. A present `contract.json` overrides source scanning, while malformed fields produce a `malformed_contract` finding. Without it, sources outside test/support directories must mention `stdin`, `stdout` or `console.log`, and literal `process.exit`/`sys.exit`/`process.exitCode` codes in `0..=255`. Unreadable or non-UTF-8 sources are skipped.

In `rust/gsd/src/plan_import_check.rs`, Markdown entries come from headings, list items, and `decision` lines; JSON entries require an `id` and a text field. Decisions are loaded in candidate order from `STATE.md`/`CONTEXT.md` locations, with the first entry per id winning. Duplicate plan ids with differing normalized text and differing locked decisions are conflicts.

In `rust/gsd/src/planning_health.rs`, cross-checks between roadmap and phase directories run only when roadmap and phase listings are both trusted. `missing_state_ref` increments `dangling`. Consolidation-map entries suppress a roadmap-without-directory issue only when their directory or owner phase matches an existing phase.

In `rust/gsd/src/planning_stats.rs`, roadmap/state absence produces findings, not failure. A commits file may be a list, or an object with a `commits` list or integer count. Requirements count checkbox markers in `REQUIREMENTS.md`.

In `rust/gsd/src/pr_tidy_check.rs`, validation requires string `title`/`body`, an array `files`, each with non-empty `path` and non-negative integer `added`/`deleted`. Blockers are file/line ceilings, generated-only diffs, and source changes without test changes; other findings are warnings.

In `rust/gsd/src/progress_report.rs`, missing roadmap or state adds a blocker string. `next` is the first incomplete roadmap phase, with action `plan-phase`, `execute-plan`, or `complete-phase` from plan/summary presence.

In `rust/gsd/src/pstack_docs_check.rs`, a missing pstack tree returns a single `missing_pstack_tree` finding rather than an error. Documents are `README.md` plus `docs/guide/*.md`, checked for count claims, slash commands, links and anchors, `subagent_type` names, and model names against `skills/setup-pstack/SKILL.md`.

In `rust/gsd/src/process.rs`, `capture` drains stdout and stderr on threads, waits for both pipes and process exit before the deadline, and on timeout kills and waits for the child and returns `Ok(None)`.

## Connections

Commands depend on `crate::args` for parsing and printing, `crate::files` for path and listing helpers, and `crate::pyjson` for JSON output. Text and Python-compatible behaviour use `crate::pytext`, `crate::pyread`, and `crate::pyint`. `rust/gsd/src/planning_stats.rs` and `rust/gsd/src/progress_report.rs` also use `crate::roadmap`; `rust/gsd/src/plan_import_check.rs` uses `crate::codebase_inventory::extension`; `rust/gsd/src/pstack_docs_check.rs` uses the `regex` crate.

## Review notes

Check changes to hand-written pattern matching, word-boundary logic, case folding, and surrogate handling via `Vec<​u32>` text, especially in `rust/gsd/src/nyquist_gap_audit.rs`, `rust/gsd/src/plan_import_check.rs`, and `rust/gsd/src/pstack_docs_check.rs`. Verify sorting of checks, findings, issues, and conflicts, because output order is derived from `BTreeSet`, `BTreeMap`, or explicit sorts. Check unreadable-input handling file by file, as it differs: empty text, skipped source, finding, `Unusable`, or `Failed`. Verify that print failure is not overwritten by the findings-based exit code, and that repeated flags take the last value where the code searches in reverse.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/nyquist_gap_audit.rs`
- `rust/gsd/src/orchestrate_plan_check.rs`
- `rust/gsd/src/plan_import_check.rs`
- `rust/gsd/src/planning_health.rs`
- `rust/gsd/src/planning_stats.rs`
- `rust/gsd/src/pr_tidy_check.rs`
- `rust/gsd/src/process.rs`
- `rust/gsd/src/progress_report.rs`
- `rust/gsd/src/pstack_docs_check.rs`
