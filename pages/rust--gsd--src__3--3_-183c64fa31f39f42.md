<!-- openwiki:v1 {"module":"rust/gsd/src (3/3)","sourcesHash":"0d010661aa6bf2122e8cfd1c059f336145c735d6637259458abd42208e9e45a4","sourceSha":"9c8b66f56a7be844cb4ac91217c8fc48b46ad5fd","sources":["rust/gsd/src/planning_stats.rs","rust/gsd/src/pr_tidy_check.rs","rust/gsd/src/progress_report.rs","rust/gsd/src/pstack_docs_check.rs","rust/gsd/src/pyint.rs","rust/gsd/src/pyjson.rs","rust/gsd/src/pyread.rs","rust/gsd/src/pyregex.rs","rust/gsd/src/pytext.rs","rust/gsd/src/roadmap.rs","rust/gsd/src/verification_map_check.rs"]} -->
# rust/gsd/src (3/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements read-only `gsd` reporting and checking subcommands together with shared helpers that reproduce Python text, integer, JSON, regex, and `.planning/` parsing behaviour.

## Interface

- `rust/gsd/src/planning_stats.rs`, `rust/gsd/src/pr_tidy_check.rs`, `rust/gsd/src/progress_report.rs`, `rust/gsd/src/pstack_docs_check.rs`, and `rust/gsd/src/verification_map_check.rs` each export `pub fn run(arguments: &[&[u8]]) -> ExitCode`; no caller of `run` is shown in the given source.
- `rust/gsd/src/planning_stats.rs:run` takes `--root` and optional `--commits-file`; `rust/gsd/src/pr_tidy_check.rs:run` takes `--input`, `--max-files`, and `--max-diff`; the other three commands take `--root`.
- `rust/gsd/src/pyjson.rs` exports `Value`, `Loaded`, `LoadError`, `loads`, `dumps`, `dumps_unicode`, `dumps_line`, and `explain`, used by the command modules to parse input and emit JSON.
- `rust/gsd/src/pyint.rs` exports crate-internal `MOST_DIGITS`, `Number`, `number`, `parse`, `add`, and `printed`; `rust/gsd/src/roadmap.rs` re-exports `Number`, `number`, and `printed` and provides `planning`, `parse`, `phase_directories`, `plan_names`, and `summary_name`.
- `rust/gsd/src/pytext.rs`, `rust/gsd/src/pyread.rs`, and `rust/gsd/src/pyregex.rs` provide crate-internal decoding, line, whitespace, file-reading, JSON-reading, and pattern-matching helpers used across the commands.

## Contracts

- Each command prints JSON to stdout on success and maps internal `Stop::Unusable` or equivalent usage failures to exit code `2`, traceback-style failures to `1`, and successful printing with findings, blockers, or gaps to `1`; otherwise a successful print returns `0`.
- `rust/gsd/src/planning_stats.rs:report` requires a non-empty `--root` naming an existing directory; missing `ROADMAP.md` or `STATE.md` becomes sorted findings rather than an abort, while unreadable filesystem lookups and out-of-range timestamps become `Stop::Failed`.
- `rust/gsd/src/pr_tidy_check.rs:validate` requires a JSON object with string `title` and `body` and an array `files`, each entry having a non-empty string `path` and non-negative integer `added` and `deleted`; malformed fixtures become `Stop::Unusable`.
- `rust/gsd/src/progress_report.rs:compute` treats a missing roadmap or state file as blockers, whereas `rust/gsd/src/verification_map_check.rs:report` treats finding no `SKILL.md` entries under the root as `Stop::Unusable`.
- `rust/gsd/src/pyjson.rs:loads` rejects a leading BOM, trailing data, integers over `4300` digits, and nesting beyond depth `990`; duplicate object keys keep the last value.
- `rust/gsd/src/pyregex.rs:Pattern::new` returns `None` for unsupported pattern forms, and `Pattern::search` returns `None` when surrogate-bearing text could be distinguished by a pattern naming U+FFFD or a surrogate range.
- `rust/gsd/src/pytext.rs:decode` maps each undecodable byte to `U+DC00 + byte`, and `rust/gsd/src/roadmap.rs:parse` returns `None` when a phase number exceeds the integer digit limit.

## Connections

- The command modules depend on `crate::args` for argument parsing, help, printing, warnings, and exit-code constants, and on `crate::files` for path joining, directory checks, walking, and sorted names.
- `rust/gsd/src/planning_stats.rs` and `rust/gsd/src/progress_report.rs` depend on `rust/gsd/src/roadmap.rs` and `rust/gsd/src/pytext.rs` for `.planning/` structure; `rust/gsd/src/pstack_docs_check.rs` additionally uses the external `regex` crate and `std::sync::LazyLock` for compiled patterns.
- `rust/gsd/src/pyread.rs` depends on `rust/gsd/src/pyjson.rs` and `rust/gsd/src/pytext.rs`; `rust/gsd/src/pyregex.rs` depends on the external `regex` crate; all modules otherwise use `std` filesystem, path, collection, and process APIs.

## Review notes

- Check that exit-code behaviour stays distinct for usage errors, failures, successful output without findings, and successful output with findings or blockers in each `run`.
- Check sorting and ordering changes: findings in `rust/gsd/src/planning_stats.rs`, `rust/gsd/src/progress_report.rs`, and `rust/gsd/src/pstack_docs_check.rs` are sorted before output, and `rust/gsd/src/pyjson.rs` objects sort keys as code-point vectors.
- Check Python-parity edge cases when touching `rust/gsd/src/pyjson.rs`, `rust/gsd/src/pyint.rs`, `rust/gsd/src/pytext.rs`, or `rust/gsd/src/pyregex.rs`: digit limits, float formatting, surrogate handling, universal newlines, whitespace definitions, and unsupported-regex rejection.
- Check path handling in `rust/gsd/src/roadmap.rs` and `rust/gsd/src/pstack_docs_check.rs`, especially phase-directory naming, plan-to-summary renaming, root resolution, and link or anchor resolution, since several checks silently skip entries that are not directories, files, or parseable names.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/planning_stats.rs`
- `rust/gsd/src/pr_tidy_check.rs`
- `rust/gsd/src/progress_report.rs`
- `rust/gsd/src/pstack_docs_check.rs`
- `rust/gsd/src/pyint.rs`
- `rust/gsd/src/pyjson.rs`
- `rust/gsd/src/pyread.rs`
- `rust/gsd/src/pyregex.rs`
- `rust/gsd/src/pytext.rs`
- `rust/gsd/src/roadmap.rs`
- `rust/gsd/src/verification_map_check.rs`
