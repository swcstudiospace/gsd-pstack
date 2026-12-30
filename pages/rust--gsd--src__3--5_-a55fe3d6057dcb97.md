<!-- openwiki:v1 {"module":"rust/gsd/src (3/5)","sourcesHash":"e2ff13c74bbb934ead6e0fc0c2b1eb7a7cc1908877cb6c87d6b3488072c5bf19","sourceSha":"b96794cfda7427e828b719e2ffd002e8a4e0b4a1","sources":["rust/gsd/src/orchestrate_plan_check.rs","rust/gsd/src/plan_import_check.rs","rust/gsd/src/planning_health.rs","rust/gsd/src/planning_stats.rs","rust/gsd/src/pr_tidy_check.rs","rust/gsd/src/progress_report.rs","rust/gsd/src/pstack_docs_check.rs","rust/gsd/src/pyint.rs"]} -->
# rust/gsd/src (3/5)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `rust/gsd/src` implements six read-only check/report subcommands plus a shared arbitrary-precision integer helper, each porting a Python script's observable behaviour including its exit-code and text-handling quirks.

## Interface

All subcommand files expose only `pub fn run(arguments: &[&[u8]]) -> ExitCode`; no caller is shown in the given sources. They are in `rust/gsd/src/orchestrate_plan_check.rs` (`--root`), `rust/gsd/src/plan_import_check.rs` (`--plan`, `--root`), `rust/gsd/src/planning_health.rs` (operand `path`, `--root`/`--repo`/`--planning`), `rust/gsd/src/planning_stats.rs` (`--root`, `--commits-file`), `rust/gsd/src/pr_tidy_check.rs` (`--input`, `--max-files`, `--max-diff`), `rust/gsd/src/progress_report.rs` (`--root`), and `rust/gsd/src/pstack_docs_check.rs` (`--root`). Each returns help, a usage error, or prints sorted JSON to stdout via `args::print`. `rust/gsd/src/pyint.rs` is `pub(crate)` only: `MOST_DIGITS`, `Number`, `number`, `parse`, `add`, `printed`, and `Int` with `read`/`negated`/`add`/`Ord`/`Display`/`From<​u64>`.

## Contracts

Uniformly, `Stop::Unusable` maps to exit 2 and `Stop::Failed` to exit 1 in most files; successful printing plus findings/blockers also yields 1, otherwise 0. `rust/gsd/src/orchestrate_plan_check.rs` requires a non-empty existing `--root` directory, resolves an adapters directory from four candidate shapes, and emits findings `missing_adapters_dir`, `no_adapters`, `malformed_contract`, `missing_contract_stdin`, `missing_contract_stdout`, `missing_contract_exit_codes`, sorted as `(id, path, detail)` tuples; a `contract.json`, when present, suppresses source scanning even when malformed. `rust/gsd/src/plan_import_check.rs` defaults `--root` to `.`, errors 2 when the plan or decision sources are missing, empty, or malformed, takes the first decision per id across its ordered source list, and excludes any conflicted id from `accepted`. `rust/gsd/src/planning_health.rs` errors 2 only for an explicitly given missing planning directory; otherwise it reports issues, and only cross-checks roadmap against phase directories when the roadmap parsed non-empty and the phases listing succeeded. `rust/gsd/src/planning_stats.rs` requires `--root`, treats a malformed `--commits-file` as exit 2, and reports missing `ROADMAP.md`/`STATE.md` as findings rather than stops. `rust/gsd/src/pr_tidy_check.rs` exits 1 only on blocker severities, validates fixture shape and non-negative added/deleted counts in field order, and defaults ceilings to 20 files and 400 lines. `rust/gsd/src/progress_report.rs` converts missing `ROADMAP.md`/`STATE.md` into blockers, picks `next` as the first incomplete roadmap phase, and derives its action from plan/summary presence. `rust/gsd/src/pstack_docs_check.rs` has no `Stop` enum: bad root is exit 2, other failures exit 1, and findings sort by `(id, path, detail)` with a `counts.by_id` tally. In `rust/gsd/src/pyint.rs`, `Number` is `(digit_count, digits_without_leading_zeros)`, so tuple ordering is numeric ordering; parsing caps at 4300 digits, rejects empty underscore groups, and normalises `-0` to non-negative.

## Connections

All subcommands depend on `crate::args` for parsing and printing, `crate::files` for path joining, walking and stat checks, and `crate::pyjson` for Python-shaped JSON. Text emulation comes from `crate::pytext` and `crate::pyread`; most files model Python strings as `Text = Vec<​u32>` to preserve surrogates. `rust/gsd/src/planning_stats.rs` and `rust/gsd/src/progress_report.rs` share `crate::roadmap`. `rust/gsd/src/plan_import_check.rs` also uses `crate::codebase_inventory::extension`. `rust/gsd/src/pstack_docs_check.rs` alone depends on the external `regex` crate and `std::sync::LazyLock`.

## Review notes

Check argument precedence carefully: most files take the last repeated value, but `rust/gsd/src/pstack_docs_check.rs` takes `given.last()` regardless of name, and `rust/gsd/src/planning_health.rs` gives `--planning` priority over `path` over `--root` over `--repo`. Verify any change to sorting keys, since report order and exit-1-vs-0 depend on the sorted findings vec being empty. Watch silent-skip sites: unreadable sources are passed over in `rust/gsd/src/orchestrate_plan_check.rs`, unreadable directories yield empty lists in `rust/gsd/src/pstack_docs_check.rs`, and unreadable roadmap/state files become `missing_*` findings in the planning files rather than errors. Any edit to ID, heading, checkbox, or boundary matching, digit limits, or surrogate handling in `crate::pytext`-adjacent code needs the in-file unit tests re-run, as these encode Python regex/`int` edge cases.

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
