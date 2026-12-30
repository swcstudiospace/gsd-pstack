<!-- openwiki:v1 {"module":"rust/gsd/src (1/4)","sourcesHash":"e3b3b2d6bb6af6ae721ba88ad61b1aee7cfbcb01b190c0c1c66107f3cf37ab3a","sourceSha":"3c4c4401c449d991af7ab1bae3372a03b8225f56","sources":["rust/gsd/src/ai_spec_check.rs","rust/gsd/src/argparse.rs","rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/capture_queue.rs","rust/gsd/src/cli_agent_lint.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/cursor_sdk_scan.rs"]} -->
# rust/gsd/src (1/4)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `rust/gsd/src` contains Rust ports of Python check, lint, scan, inventory, and queue commands, plus the shared argument-parsing code they use to interpret command lines and produce reports.

## Interface

- `rust/gsd/src/ai_spec_check.rs`, `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/capture_queue.rs`, `rust/gsd/src/cli_agent_lint.rs`, `rust/gsd/src/codebase_inventory.rs`, and `rust/gsd/src/cursor_sdk_scan.rs` each export `pub fn run(arguments: &[&[u8]]) -> ExitCode`. No dispatcher calling these functions is shown in the provided source.
- `rust/gsd/src/args.rs` exports `Spec`, `Parsed`, `Unusable`, `FAILED`, `USAGE`, `parse`, `parse_checked`, `parse_words`, `print`, `print_bytes`, `help`, `warn`, `printable`, and `usage_error`. The simpler command modules call `args::parse` with a static `Spec`; `bench_claim_check.rs`, `ai_spec_check.rs`, and others also use its output and error helpers.
- `rust/gsd/src/argparse.rs` provides `pub(crate)` `Parser`, `Argument`, `Takes`, `Given`, and `Stop`. `rust/gsd/src/capture_queue.rs` uses `Parser::parse` directly for its subcommands; other shown modules use the flatter parser in `rust/gsd/src/args.rs`.
- `rust/gsd/src/codebase_inventory.rs` also exports `pub(crate) fn extension`, called by `rust/gsd/src/bench_claim_check.rs` and `rust/gsd/src/cursor_sdk_scan.rs`.
- Commands write JSON or JSON lines to stdout through `args::print`, `args::print_bytes`, or returned strings printed by their own `run` functions.

## Contracts

- Exit behaviour is command-specific: usage or specified input errors generally return `2` via `args::USAGE`; operational failures return `1` via `args::FAILED`; success returns `0`. Several commands print a successful report first and then convert it to `1` when the report contains unproven claims, findings, blockers, or a missing spec.
- `rust/gsd/src/args.rs` and `rust/gsd/src/argparse.rs` preserve argument order in collected values, and callers that use `last` make the final occurrence of an option effective. Unknown arguments are retained until parsing ends in the flat parser, allowing a later help request to take precedence in cases shown by the code.
- `rust/gsd/src/ai_spec_check.rs` reports nine canonical sections in fixed order. A section counts as present only when a matching heading has a non-heading, non-blank body line. Evaluation claims come from the first table in that section, or from bullets when no table rows are found.
- `rust/gsd/src/bench_claim_check.rs` marks a claim evidenced only when its extracted evidence path resolves to a file under the resolved root. Empty claims collections are usage errors.
- `rust/gsd/src/capture_queue.rs` treats the store as append-only JSONL records, folds records by taking the last version of each `id`, and rejects changes to records whose status is not `open`. Its `add`, `promote`, and `close` paths hold the `<​store>.lock` file lock while loading and appending.
- `rust/gsd/src/cli_agent_lint.rs` aggregates findings by rule id across targets, separates blockers from warnings, and returns failure when any blocker is present.
- `rust/gsd/src/codebase_inventory.rs` does not descend into directories named `.git`, records directories containing a `.git` file as submodules, and reports symlink, unreadable-entry, and unsupported-type findings instead of following every path.
- `rust/gsd/src/cursor_sdk_scan.rs` scans only sources whose names pass its suffix test and whose unmasked code imports `@​cursor/sdk`; findings are sorted by file, line, id, summary, and severity through the derived ordering on `Finding`.

## Connections

- Most modules depend on sibling internal modules: `crate::args`, `crate::files`, `crate::pyjson`, and `crate::pytext` for argument handling, path operations, JSON values, and Python-like text handling.
- `rust/gsd/src/capture_queue.rs` additionally depends on `crate::argparse` and `crate::pyint`.
- `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, and `rust/gsd/src/cursor_sdk_scan.rs` use the external `regex` crate and `std::sync::LazyLock` for compiled patterns.
- `rust/gsd/src/codebase_inventory.rs` depends on `gsd_run::pyfmt` for path representation formatting.
- Filesystem access uses `std::fs`, Unix-specific byte-string path APIs, and in `rust/gsd/src/capture_queue.rs`, Unix file locking and permission APIs.

## Review notes

- Check any parser change against both `rust/gsd/src/args.rs` and `rust/gsd/src/argparse.rs`: option attachment, `--`, abbreviated long options, negative-number-like values, required arguments, choices, exclusive groups, help precedence, and subcommand positional allocation all have separate implementations or callers.
- Check exit-code changes at each `run` boundary, especially cases where a report is printed successfully before being converted to exit `1`.
- Check path handling where `resolve`, `join`, `pure`, prefix checks, and byte-oriented Unix paths interact, particularly evidence lookup in `rust/gsd/src/ai_spec_check.rs` and `rust/gsd/src/bench_claim_check.rs`.
- Check text changes for code-point, surrogate, newline, and word-boundary behaviour in `crate::pytext`-dependent paths; several modules represent Python strings as `Vec<​u32>`.
- Check ordering changes against `BTreeMap`, explicit sorts, derived `Ord`, and “last value wins” lookups, since report order and folded queue state depend on them.
- For `rust/gsd/src/cursor_sdk_scan.rs`, verify that masking preserves byte positions and newlines, because findings derive line numbers from the original text while searching the masked text.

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
