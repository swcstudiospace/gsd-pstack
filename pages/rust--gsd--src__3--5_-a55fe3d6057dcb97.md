<!-- openwiki:v1 {"module":"rust/gsd/src (3/5)","sourcesHash":"65f4a01e808f6a3be22f2bff4174e5364830bce45ae29e468311c992d20cfaa0","sourceSha":"87b9765e0fc27d8acb59e6e0f875d4945c54a1f8","sources":["rust/gsd/src/orchestrate_plan_check.rs","rust/gsd/src/plan_import_check.rs","rust/gsd/src/planning_health.rs","rust/gsd/src/planning_stats.rs","rust/gsd/src/pr_tidy_check.rs","rust/gsd/src/progress_report.rs","rust/gsd/src/pstack_docs_check.rs","rust/gsd/src/pyint.rs"]} -->
# rust/gsd/src (3/5)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides read-only Rust ports of Python check and report scripts, plus a shared arbitrary-size integer helper, each printing JSON and signalling the outcome through its exit code.

## Interface

Each command module exports `run(arguments: &[&[u8]]) -> ExitCode`:

- `rust/gsd/src/orchestrate_plan_check.rs`: `gsd orchestrate-plan-check --root DIR`; prints `{adapters, findings}`.
- `rust/gsd/src/plan_import_check.rs`: `gsd plan-import-check --plan FILE [--root DIR]`; root defaults to `.`; prints `{accepted, conflicts}`.
- `rust/gsd/src/planning_health.rs`: `gsd planning-health [--root|--repo DIR] [--planning DIR] [path]`; prints `{root, issues, summary}`.
- `rust/gsd/src/planning_stats.rs`: `gsd planning-stats --root DIR [--commits-file FILE]`; prints `{findings, git, phases, plans, requirements, timeline}`.
- `rust/gsd/src/pr_tidy_check.rs`: `gsd pr-tidy-check --input FILE [--max-files N] [--max-diff N]`; defaults are 20 and 400; prints `{counts, findings}`.
- `rust/gsd/src/progress_report.rs`: `gsd progress-report --root DIR`; prints `{blockers, completed, in_progress, next}`.
- `rust/gsd/src/pstack_docs_check.rs`: `gsd pstack-docs-check [--root DIR]`; prints `{counts: {by_id}, findings}`; it takes the last parsed value as the root.

`rust/gsd/src/pyint.rs` is crate-internal: `MOST_DIGITS` (4300), type `Number = (usize, String)`, and `number`, `parse`, `add`, `printed`.

No caller is shown in the given source.

## Contracts

All `run` functions delegate argument handling to `args::parse` (or `parse_checked` in `rust/gsd/src/pr_tidy_check.rs`): help returns `args::help(HELP)`, parse errors return `args::usage_error`, and `--self-test` is listed as `python_only` where present. Repeated options are resolved by reverse search, so the last occurrence wins, except in `rust/gsd/src/pstack_docs_check.rs` as noted.

The general exit pattern is: a successfully printed report returns `args::FAILED` (1) only when findings, conflicts, issues or blockers are present, otherwise the print result; `Stop::Unusable` maps to `args::USAGE` and `Stop::Failed` to `args::FAILED`, with the message written via `args::warn`. `rust/gsd/src/pr_tidy_check.rs` differs: exit 1 requires a blocker, warnings alone pass. `rust/gsd/src/pstack_docs_check.rs` has no `Stop` enum; missing root is usage, unreadable root is failed.

Module invariants:

- `rust/gsd/src/orchestrate_plan_check.rs`: adapters are non-hidden, non-excluded subdirectories; a present `contract.json` takes precedence over source scanning and yields `malformed_contract` when invalid; otherwise missing stdin, stdout or exit codes yield `missing_contract_*` findings. Exit codes are literal `process.exit`/`sys.exit`/`process.exitCode` values in 0..=255; a digit run over 4300 digits is `Failed`. Findings sort as `(id, path, detail)` tuples.
- `rust/gsd/src/plan_import_check.rs`: ids are upper-cased via `cased`; comparison uses `norm_text` (id and markdown emphasis removed, lower-cased, edge punctuation trimmed). The first decision source wins per id (`or_insert_with_key`); sources are tried in the listed order, then `.planning/phases/*`. A duplicate plan id with differing normalised text, or a first occurrence differing from the locked decision, is a conflict; conflicted ids are removed from `accepted`.
- `rust/gsd/src/planning_health.rs`: roadmap/phase cross-checks run only when the roadmap is trusted and the phase listing is complete. `STATE.md` references must resolve inside the containment root; unresolved containment makes every reference dangling. Issues sort by `(code, path, detail)`.
- `rust/gsd/src/planning_stats.rs`: missing `ROADMAP.md` or `STATE.md` are findings, not stops. Timestamp years must be 1..=9999; out-of-`time_t` values are `Failed`, out-of-range years are `Unusable`.
- `rust/gsd/src/pr_tidy_check.rs`: fixture validation rejects missing fields, non-string title/body, non-list files, empty paths, non-integer or negative counts. Ceilings must not be negative. File kind classification is by lower-cased path; generated-only diffs and source-without-test changes are blockers.
- `rust/gsd/src/progress_report.rs`: `next` is the first incomplete roadmap phase; its action is `plan-phase`, `execute-plan` or `complete-phase` according to plan/summary presence. A phase with plan and summary but unchecked roadmap entry is both a blocker and in progress.
- `rust/gsd/src/pyint.rs`: `Number` stores digit count then digits without leading zeros, so tuple ordering matches integer ordering; `-0` parses as non-negative zero; single underscores between digit groups are accepted, doubled or edge underscores rejected.

## Connections

Shared dependencies are `crate::args` (parsing, printing, exit codes), `crate::files` (path joining, walking, stat, sorted names), `crate::pyjson` (`Value`, `Loaded`, `dumps`, `loads`), `crate::pyread` and `crate::pytext` (Python-compatible text, casing and whitespace handling, with `Text = Vec<​u32>` used where surrogates may occur). `rust/gsd/src/planning_stats.rs` and `rust/gsd/src/progress_report.rs` share `crate::roadmap`; `rust/gsd/src/planning_health.rs`, `rust/gsd/src/pr_tidy_check.rs` and `rust/gsd/src/planning_stats.rs` use `crate::pyint`. `rust/gsd/src/plan_import_check.rs` also uses `crate::codebase_inventory::extension`. `rust/gsd/src/pstack_docs_check.rs` is the only file here using the external `regex` crate.

## Review notes

Check Python-parity edges when changing these files: Unicode casing and `re.IGNORECASE` letter tables, word-boundary rules for `stdin`/`stdout`/ids, surrogate handling in `Text`, and the 4300-digit limit (duplicated as `MAX_DIGITS` in `rust/gsd/src/pstack_docs_check.rs`). Verify boundary values explicitly: exit codes 255 versus 256, ceilings equal to the count, year 9999 versus 10000, and phase-number equality in cross-checks. Confirm sorted output ordering after any change to finding tuple field order, and that unreadable files follow each module's own behaviour — some skip silently (for example unreadable adapter sources in `rust/gsd/src/orchestrate_plan_check.rs`), others produce findings or `Stop`. In `rust/gsd/src/pstack_docs_check.rs`, re-check the `given.last()` root selection and the `skills - principles` count arithmetic if skill collection changes.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/orchestrate_plan_check.rs`
- `rust/gsd/src/plan_import_check.rs`
- `rust/gsd/src/planning_health.rs`
- `rust/gsd/src/planning_stats.rs`
- `rust/gsd/src/pr_tidy_check.rs`
- `rust/gsd/src/progress_report.rs`
- `rust/gsd/src/pstack_docs_check.rs`
- `rust/gsd/src/pyint.rs`
