<!-- openwiki:v1 {"module":"rust/gsd/src (1/4)","sourcesHash":"5208313a8d6b3ad6de3ce406ca8c0091f40e98cbbc38e0cb3e0acefa4cb40fa7","sourceSha":"0d2a173184b5f978ac36da8f7adce6b7cbb4f5f4","sources":["rust/gsd/src/ai_spec_check.rs","rust/gsd/src/argparse.rs","rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/capture_queue.rs","rust/gsd/src/cli_agent_lint.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/cursor_sdk_scan.rs"]} -->
# rust/gsd/src (1/4)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements several `gsd` subcommands in Rust, together with shared argument-parsing and output helpers that reproduce the behaviour of the Python scripts they replace.

## Interface

- `rust/gsd/src/ai_spec_check.rs`, `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, `rust/gsd/src/codebase_inventory.rs`, and `rust/gsd/src/cursor_sdk_scan.rs` each export `pub fn run(arguments: &[&[u8]]) -> ExitCode`; `rust/gsd/src/capture_queue.rs` does the same but parses through its own static `PARSER`. No caller of these `run` functions is shown in the given source.
- `rust/gsd/src/args.rs` exports `Spec`, `Parsed`, `parse`, `parse_checked`, `parse_words`, `print`, `print_bytes`, `help`, `warn`, `printable`, and `usage_error`, plus `FAILED = 1` and `USAGE = 2`. The command modules above call `parse` (or `parse_checked`/`parse_words` elsewhere), `help`, `usage_error`, `print`/`print_bytes`, and `warn`; `capture_queue.rs` calls `help`, `usage_error`, `print`, `warn`, and `printable`.
- `rust/gsd/src/argparse.rs` is `pub(crate)`: it exports `Takes`, `Argument` (with `flag`, `option`, `positional`, `choices`), `Parser::parse`, `Given` (`has`, `last`, `all`), and `Stop`. Only `rust/gsd/src/capture_queue.rs` is shown using it.
- `rust/gsd/src/codebase_inventory.rs` also exports `pub(crate) fn extension`, called by `rust/gsd/src/bench_claim_check.rs` and `rust/gsd/src/cursor_sdk_scan.rs`.

## Contracts

- In `rust/gsd/src/ai_spec_check.rs`, `report` returns a JSON value with `spec_present`, nine named `sections` in fixed order, and `claims`; a section counts as present only when a matching heading has a non-heading, non-blank body line. Claims come from the first table in the Evaluation section, or its bullets if that yields none. Claim status is `unchecked` with no review rows, `missing` with no matching row or a `missing` row, `implemented-and-evidenced` only for `covered` with an evidence path that resolves under the repo root, otherwise `implemented-unproven`. `Stop::Unusable` maps to exit 2 and `Stop::Failed` to exit 1 in `run`; a missing spec still prints a report and then exits 1.
- In `rust/gsd/src/bench_claim_check.rs`, `check` requires non-empty `--claims` and `--root`, rejects a missing root directory, missing claims file, empty claim set, and malformed JSON with exit 2, and reports each claim `evidenced` only when `backed` resolves its evidence to a file under the resolved root; any unproven claim makes `run` exit 1 after printing.
- In `rust/gsd/src/capture_queue.rs`, `load` accepts only JSONL objects with a string `id`; `latest` keeps the last record per id and `folded` sorts by prefix text then trailing number. `add` and `change` hold the `flock` from `lock` while appending; `change` refuses unknown ids and non-`open` records. `Failed::Refused` exits 2 and `Failed::Broken` exits 1.
- In `rust/gsd/src/cli_agent_lint.rs`, `lint` reports a finding per rule id aggregating target names; the five `RULES` produce warnings, `cli/interactive-default` is the only blocker, and any blocker makes `run` exit 1. In `rust/gsd/src/codebase_inventory.rs`, `Inventory::of` skips `.git` directories, records submodule directories without descending, and classifies symlinks as files, directory links, escaping, looping, or broken; findings make `run` exit 1. In `rust/gsd/src/cursor_sdk_scan.rs`, `scan` emits nothing for a source whose path lacks a `.ts`/`.js`/`.mjs` suffix or that does not import `@​cursor/sdk` in unmasked code; its `Stop` variants map to exits 2 and 1, with no exit-1-on-findings branch.
- In `rust/gsd/src/args.rs`, `read` defers unknown arguments so a later `-h`/`--help` still wins, but returns `invalid value`, `expected one argument`, and `takes no value` immediately. In `rust/gsd/src/argparse.rs`, `Parser::parse` returns `Stop::Help` or `Stop::Refused` for ambiguous options, invalid choices, exclusive-group conflicts, and missing required arguments or positionals.

## Connections

- All command modules depend on `crate::args`; most also use `crate::files`, `crate::pyjson`, and `crate::pytext`. `rust/gsd/src/ai_spec_check.rs` and `rust/gsd/src/cursor_sdk_scan.rs` gate output through `pytext::encode` and `pytext::forgiving_locale` before `args::print_bytes`.
- `rust/gsd/src/argparse.rs` depends on `regex::Regex` and `crate::args::split_attached`; `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, and `rust/gsd/src/cursor_sdk_scan.rs` build `LazyLock<​Regex>` patterns. `rust/gsd/src/capture_queue.rs` additionally uses `crate::pyint`. `rust/gsd/src/codebase_inventory.rs` uses the external `gsd_run::pyfmt` for `repr`.
- Filesystem access goes through `std::fs` plus `crate::files` helpers (`is_file`, `is_dir`, `join`, `pure`, `resolve`, `parent`, `stat`); `rust/gsd/src/capture_queue.rs` creates directories and appends under `<​store>.lock`.

## Review notes

- Check changes to the fixed pattern tables and regexes in `rust/gsd/src/ai_spec_check.rs`, `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, and `rust/gsd/src/cursor_sdk_scan.rs` against the inline `#[cfg(test)]` cases, which pin heading, bullet, path-token, word-boundary, and masking edge cases.
- Check exit-code mapping whenever `Stop`/`Failed` variants, `args::FAILED`, or `args::USAGE` change, and whenever a command gains or loses a findings-based exit 1.
- Check path handling in `evidence`, `backed`, `Inventory::link`, and `collect` for resolution order and the `starts_with(root)` containment test, and check surrogate/code-point handling (`Vec<​u32>` text, `pytext::encode`, `pytext::decode`) in the JSON-producing commands.
- Check ordering guarantees: section order and claim numbering in `rust/gsd/src/ai_spec_check.rs`, id ordering and `next_id` in `rust/gsd/src/capture_queue.rs`, sorted output in `rust/gsd/src/codebase_inventory.rs`, and `BTreeMap`-ordered findings in `rust/gsd/src/cli_agent_lint.rs` and `rust/gsd/src/cursor_sdk_scan.rs`.
- Check the two parsers separately: `rust/gsd/src/args.rs` handles flat parsers with at most one operand, while `rust/gsd/src/argparse.rs` handles subcommands, choices, and exclusive groups; a parsing change in one is not shown to affect the other.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/ai_spec_check.rs`
- `rust/gsd/src/argparse.rs`
- `rust/gsd/src/args.rs`
- `rust/gsd/src/bench_claim_check.rs`
- `rust/gsd/src/capture_queue.rs`
- `rust/gsd/src/cli_agent_lint.rs`
- `rust/gsd/src/codebase_inventory.rs`
- `rust/gsd/src/cursor_sdk_scan.rs`
