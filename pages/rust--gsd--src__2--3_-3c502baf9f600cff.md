<!-- openwiki:v1 {"module":"rust/gsd/src (2/3)","sourcesHash":"4e0a0ffac8ebf578f0d7fd98b7889e061074608a91f03f0222cdc6c35aa63e6c","sourceSha":"cec03814a2151ab30457b6ecf853f163bb169e61","sources":["rust/gsd/src/marketplace_inventory.rs","rust/gsd/src/milestone_close_check.rs","rust/gsd/src/new_plugin_pr_check.rs","rust/gsd/src/nyquist_gap_audit.rs","rust/gsd/src/progress_report.rs","rust/gsd/src/pstack_docs_check.rs","rust/gsd/src/pyjson.rs"]} -->
# rust/gsd/src (2/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements six read-only `gsd` subcommands that inspect plugin, planning, and documentation trees and report findings as JSON, plus a Python-compatible JSON layer shared by them.

## Interface (exported names and what calls them)

- `rust/gsd/src/marketplace_inventory.rs`, `rust/gsd/src/milestone_close_check.rs`, `rust/gsd/src/new_plugin_pr_check.rs`, `rust/gsd/src/nyquist_gap_audit.rs`, `rust/gsd/src/progress_report.rs`, and `rust/gsd/src/pstack_docs_check.rs` each export `pub fn run(arguments: &[&[u8]]) -> ExitCode`. No caller of `run` is shown in the given source; each `run` parses its own arguments, prints JSON via `args::print` and `pyjson::dumps`, and returns an exit code.
- `rust/gsd/src/marketplace_inventory.rs` requires `--root` and prints `counts`, `marketplace.plugins`, and `results`. `rust/gsd/src/milestone_close_check.rs` requires `--root` and prints `phases`, `ready`, and `blockers`. `rust/gsd/src/progress_report.rs` requires `--root` and prints `blockers`, `completed`, `in_progress`, and `next`.
- `rust/gsd/src/nyquist_gap_audit.rs` requires `--phase-dir` and prints `phase`, `checks`, and `gaps`. `rust/gsd/src/pstack_docs_check.rs` requires `--root` and prints `counts.by_id` and `findings`. `rust/gsd/src/new_plugin_pr_check.rs` accepts a positional `fixture`, `--fixture-file`, `--fixture-json`, and optional `--root`, and prints `qualifies` and `reasons`.
- `rust/gsd/src/pyjson.rs` exports `Value`, `Loaded`, `LoadError`, `Value::text`, `Value::count`, `Value::object`, `dumps`, `dumps_unicode`, `dumps_line`, `loads`, and `explain`. The other files in this set call these for parsing input JSON and formatting output.

## Contracts (invariants and failure behaviour the code enforces)

- All six commands map argument-parse failures to usage errors and help requests to help output. A successfully printed report with logical failure returns exit code 1: invalid marketplace rows, milestone not ready, PR reasons present, Nyquist gaps or no checks, progress blockers, or pstack findings. A failed print takes precedence over that remapping.
- `Stop::Unusable` maps to usage exit code 2 and `Stop::Failed` to 1 in `rust/gsd/src/milestone_close_check.rs`, `rust/gsd/src/new_plugin_pr_check.rs`, `rust/gsd/src/nyquist_gap_audit.rs`, and `rust/gsd/src/progress_report.rs`. In `rust/gsd/src/marketplace_inventory.rs`, `Stop::Unsupported` maps to 2 and `Stop::Failed` to 1; missing or non-directory roots map to 2. In `rust/gsd/src/pstack_docs_check.rs`, missing or non-directory roots map to 2 and `Failed` maps to 1.
- `rust/gsd/src/marketplace_inventory.rs` validates only the implemented schema subset: `$ref`, `const`, `enum`, `oneOf`, `type`, `required`, `properties`, `additionalProperties`, `items`, `uniqueItems`, count and length limits, `pattern`, `format` for `email` and `uri`, and numeric bounds, with recursion depth above 990 returning `Failed`. It rejects duplicate names and normalized sources, counts remote sources without checking them, flags sources escaping the resolved root, missing manifests and directories, name mismatches, and orphan top-level directories. Rows sort and deduplicate their errors.
- `rust/gsd/src/new_plugin_pr_check.rs` requires exactly one fixture source, a JSON object with string `name` and `source`, a string list `files`, and an object `manifest`; otherwise it returns usage failure, with empty `--fixture-file` and overly deep JSON returning `Failed`. Reasons are emitted in code order for invalid names, wrong `source`, disallowed or escaping files, missing `plugin.json`, name mismatch, blocked manifest keys, external `logo`/`mcpServers` paths, missing referenced MCP files, inline MCP servers with a `command` or non-`https:​//` `url`, and an existing case-insensitive `third_party/<​name>`.
- `rust/gsd/src/pyjson.rs` represents strings as `Vec<​u32>`, integers as decimal strings in `Loaded`, and objects in `BTreeMap`, so duplicate keys keep the last value and keys iterate in map order. Nesting above 990 yields `LoadError::TooDeep`; integers over 4300 digits, a leading BOM, trailing data, malformed escapes, and control characters yield `LoadError::Malformed`. `dumps` writes indented ASCII-escaped JSON; `dumps_unicode` keeps non-ASCII code points.

## Connections (what it depends on)

- All command files depend on `crate::args` for parsing, help, warnings, printing, and exit-code constants. They use `std::fs`, `std::io`, `std::path`, and Unix `OsStrExt`/`OsStringExt` for filesystem access.
- `rust/gsd/src/marketplace_inventory.rs` uses `crate::files`, `crate::pyjson`, `crate::pyregex::Pattern`, `crate::pytext`, and `regex`. `rust/gsd/src/milestone_close_check.rs` and `rust/gsd/src/progress_report.rs` use `crate::files`, `crate::pyjson`, `crate::pytext`, and `crate::roadmap`; `rust/gsd/src/progress_report.rs` also uses `roadmap::checkbox`, `heading`, and related parsers.
- `rust/gsd/src/new_plugin_pr_check.rs` uses `crate::files::normpath` and `pure`, `crate::pyjson`, and `crate::pytext`. `rust/gsd/src/nyquist_gap_audit.rs` uses `crate::files`, `crate::pyjson`, and `crate::pytext`. `rust/gsd/src/pstack_docs_check.rs` uses `crate::files`, `crate::pyjson`, `crate::pytext`, and `regex` with lazily initialized patterns.

## Review notes (what to check when it changes)

- Check exit-code mapping whenever a new `Stop` variant, root check, or print path is added, especially the distinction between usage failure, traceback-style failure, and a printed report that merely reports findings.
- Check ordering assumptions: sorted and deduplicated marketplace errors, sorted pstack findings, sorted progress blockers, `BTreeMap`/`BTreeSet` iteration, and the script-ordered reasons in `rust/gsd/src/new_plugin_pr_check.rs`.
- Check path handling in `normalized`, `inside`, `below`, `files::join`, `normpath`, and `pure`, including backslashes, `./` and trailing slashes, NUL bytes, symlinked targets, and case-insensitive name comparisons.
- Check text handling where Python semantics are emulated: lone surrogates in `Vec<​u32>`, universal newlines, `repr` quoting, Python number comparison and equality, word-boundary logic in `rust/gsd/src/nyquist_gap_audit.rs` and `rust/gsd/src/pstack_docs_check.rs`, and float formatting in `rust/gsd/src/pyjson.rs`.
- Check the two depth and digit limits in `rust/gsd/src/pyjson.rs` and the schema recursion limit in `rust/gsd/src/marketplace_inventory.rs`, plus unsupported-pattern behaviour, because these return `Failed` or `Unsupported` rather than findings.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/marketplace_inventory.rs`
- `rust/gsd/src/milestone_close_check.rs`
- `rust/gsd/src/new_plugin_pr_check.rs`
- `rust/gsd/src/nyquist_gap_audit.rs`
- `rust/gsd/src/progress_report.rs`
- `rust/gsd/src/pstack_docs_check.rs`
- `rust/gsd/src/pyjson.rs`
