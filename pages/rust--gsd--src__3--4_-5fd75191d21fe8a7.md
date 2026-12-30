<!-- openwiki:v1 {"module":"rust/gsd/src (3/4)","sourcesHash":"65f4a01e808f6a3be22f2bff4174e5364830bce45ae29e468311c992d20cfaa0","sourceSha":"3c4c4401c449d991af7ab1bae3372a03b8225f56","sources":["rust/gsd/src/orchestrate_plan_check.rs","rust/gsd/src/plan_import_check.rs","rust/gsd/src/planning_health.rs","rust/gsd/src/planning_stats.rs","rust/gsd/src/pr_tidy_check.rs","rust/gsd/src/progress_report.rs","rust/gsd/src/pstack_docs_check.rs","rust/gsd/src/pyint.rs"]} -->
# rust/gsd/src (3/4)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `rust/gsd/src` provides read-only Rust ports of Python check/report scripts, plus shared arbitrary-precision integer handling.

## Interface

Each command module exports `run(arguments: &[&[u8]]) -> ExitCode`, parsing via its private `SPEC`, `HELP`, and `COMMAND`: `orchestrate-plan-check` in `rust/gsd/src/orchestrate_plan_check.rs` (`--root`), `plan-import-check` in `rust/gsd/src/plan_import_check.rs` (`--plan`, `--root`), `planning-health` in `rust/gsd/src/planning_health.rs` (operand `path`, `--root`/`--repo`/`--planning`), `planning-stats` in `rust/gsd/src/planning_stats.rs` (`--root`, `--commits-file`), `pr-tidy-check` in `rust/gsd/src/pr_tidy_check.rs` (`--input`, `--max-files`, `--max-diff`), `progress-report` in `rust/gsd/src/progress_report.rs` (`--root`), and `pstack-docs-check` in `rust/gsd/src/pstack_docs_check.rs` (`--root`, also taking the last supplied value). `rust/gsd/src/pyint.rs` exports crate-internal `MOST_DIGITS`, `Number = (usize, String)`, `number`, `parse`, `add`, and `printed`. No callers of `run` are shown in the given sources.

## Contracts

All commands print sorted JSON to stdout via `pyjson::dumps` and follow the pattern: successful print plus findings/blockers becomes exit `1`; `Stop::Unusable` becomes `2`; `Stop::Failed` becomes `1`, with errors warned as `<​command>: error: <​message>`. `rust/gsd/src/orchestrate_plan_check.rs` requires non-empty `--root` as a directory, locates `adapters`, `scripts/adapters`, or `skills/orchestrate/scripts/adapters`, prefers a present `contract.json` (emitting `malformed_contract` for bad shape) over scanning source suffixes outside excluded directories, and emits `missing_adapters_dir`, `no_adapters`, or per-adapter `missing_contract_*` findings. `rust/gsd/src/plan_import_check.rs` requires `--plan` to be a file and `--root` (default `.`) a directory yielding decision ids, rejects empty/malformed plans, and reports `{accepted, conflicts}` including duplicate-with-differing-text and differs-from-locked-decision conflicts. `rust/gsd/src/planning_health.rs` returns `{root, issues, summary}`; explicit `--planning`/`path`/`--root`/`--repo` inputs must be existing directories (exit `2`), while a missing non-explicit planning tree is reported as an `unparseable_roadmap` issue, and cross-checks run only when roadmap and phase listing are both trusted/complete. `rust/gsd/src/planning_stats.rs` requires `--root`; missing `ROADMAP.md`/`STATE.md` become findings, while malformed `--commits-file` shapes/dates are `Unusable` and oversized timestamps/phase numbers are `Failed`. `rust/gsd/src/pr_tidy_check.rs` validates fixture shape and non-negative integer counts, defaults ceilings to 20 files/400 lines, and exits `1` only for blockers, not warnings. `rust/gsd/src/progress_report.rs` treats a missing `--root` as usage error but missing `ROADMAP.md`/`STATE.md` as blockers, deriving `next` action `plan-phase`/`execute-plan`/`complete-phase` from the lowest incomplete phase. `rust/gsd/src/pstack_docs_check.rs` emits `{counts.by_id, findings}`, short-circuits with `missing_pstack_tree`, and otherwise accumulates per-document findings. `rust/gsd/src/pyint.rs` normalises numbers by digit-count then digit string, rejects >4300 digits and malformed underscore/sign groupings, and `printed` falls back to `Value::Digits` when parsing to the JSON integer type fails.

## Connections

The modules depend on `crate::args` for parsing/help/printing, `crate::files` for path joining, walking, `pure`, `sorted_names`, `stat`, and `resolve`, `crate::pyjson` (`Loaded`, `Value`, `LoadError`) for JSON, and `crate::pytext`/`crate::pyread` for Python-compatible text, casing, and JSON/text reading. `rust/gsd/src/planning_stats.rs` and `rust/gsd/src/progress_report.rs` share `crate::roadmap`; `rust/gsd/src/plan_import_check.rs` also uses `crate::codebase_inventory::extension`; `rust/gsd/src/planning_health.rs`, `rust/gsd/src/planning_stats.rs`, and `rust/gsd/src/pr_tidy_check.rs` use `crate::pyint`. `rust/gsd/src/pstack_docs_check.rs` additionally depends on the external `regex` crate and `std::sync::LazyLock` for its compiled patterns.

## Review notes

Check Python-parity edge behaviour when changing shared helpers: `Text = Vec<​u32>` surrogate handling, case folding via `SAME_LETTERS`/`same_letter` in `rust/gsd/src/plan_import_check.rs`, word-boundary emulation in `mentions`/`found`, digit-length limits, and sorting keys for findings/conflicts/issues. Verify both `Stop` variants map to the intended exit code and that a failed stdout print is not masked by findings logic. In `rust/gsd/src/planning_health.rs`, review containment checks in `state`, broken-symlink handling, and the gating of `cross_check` on `trusted && complete`. In `rust/gsd/src/pstack_docs_check.rs`, review regex boundary handling (`claims`, `model_ids`), count parsing in `number`, and link/anchor resolution through `normpath`. Existing in-file tests cover only selected pattern/date/count cases; broader filesystem and JSON-shape behaviour is not shown as tested.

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
