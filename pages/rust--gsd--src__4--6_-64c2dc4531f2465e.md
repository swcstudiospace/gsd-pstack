<!-- openwiki:v1 {"module":"rust/gsd/src (4/6)","sourcesHash":"e6910462f3f80487fd2f2e66399349712a661afe17728a85a2cffd1ac84947f4","sourceSha":"a8fc9968a66b37bdb8dbf825ac3a51d3e9d06652","sources":["rust/gsd/src/pr_tidy_check.rs","rust/gsd/src/process.rs","rust/gsd/src/progress_report.rs","rust/gsd/src/pstack_docs_check.rs","rust/gsd/src/pyint.rs","rust/gsd/src/pyjson.rs","rust/gsd/src/pyread.rs","rust/gsd/src/pyregex.rs","rust/gsd/src/pytext.rs","rust/gsd/src/pytime.rs","rust/gsd/src/ralph_milestone.rs","rust/gsd/src/roadmap.rs"]} -->
# rust/gsd/src (4/6)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `rust/gsd/src` ports several Python review and planning scripts to Rust, backed by shared helpers that reproduce Python text, number, JSON, regex, file, date, and subprocess behaviour.

## Interface

- `rust/gsd/src/pr_tidy_check.rs`, `rust/gsd/src/progress_report.rs`, and `rust/gsd/src/pstack_docs_check.rs` each export `run(arguments: &[&[u8]]) -> ExitCode`; `ralph_milestone.rs` also exports `run`, dispatching `init`, `step`, `complete`, and `status`. Given sources do not show their external callers.
- `rust/gsd/src/process.rs` exports crate-internal `capture(command, limit) -> io::Result<​Option<​Output>>`.
- `rust/gsd/src/pyint.rs` provides `Number`, `Int`, `parse`, `number`, `add`, `printed`, and `MOST_DIGITS`; `rust/gsd/src/pyjson.rs` provides `Value`, `Loaded`, `loads`, `dumps`, `dumps_unicode`, `dumps_line`, `dumps_canonical`, `dumps_indented`, `member_keys`, `keys_at`, `explain`, and `float`.
- `rust/gsd/src/pyread.rs` provides `read_text`, `decode`, `read_json`, `os_error`, and `quote`; `rust/gsd/src/pyregex.rs` provides `Pattern::new`, `Pattern::search`, and `compiles`, all returning `Option` where exact matching cannot be determined.
- `rust/gsd/src/pytext.rs` provides code-point conversion and Python-like helpers including `decode`, `encode`, `strip_points`, `strip`, `lines`, `upper`, `lower`, `digit`, `is_space`, `is_word`, `is_decimal`, `from_stdin`, `universal_newlines`, and `is_slug`, plus `space!`, `start!`, and `end!` macros.
- `rust/gsd/src/pytime.rs` provides `civil`, `days`, and `month_length`. `rust/gsd/src/roadmap.rs` provides `phase`, `heading`, `heading_phase`, `item`, `checkbox`, `named_phase`, `directory_digits`, `planning`, `parse`, `phase_directories`, `plan_names`, `summary_name`, and `split_name`, and re-exports `Number`, `number`, and `printed` from `pyint.rs`.

## Contracts

- Command exit codes are explicit: most checks return 0 for success or clean, 1 for blockers or findings, and 2 for usage errors; `rust/gsd/src/ralph_milestone.rs` additionally returns 3 for `BLOCKED` and 4 for `COMPLETE`.
- `rust/gsd/src/pr_tidy_check.rs` validates fixture shape, required fields, non-empty paths, and non-negative integer counts before checking; findings are sorted, and counts use arbitrary-precision addition.
- Python-integer limits are enforced at 4300 digits in `rust/gsd/src/pyint.rs` and `rust/gsd/src/pyjson.rs`; `-0` normalises to zero, and `Number` orders by digit length then digits.
- `rust/gsd/src/pyjson.rs` preserves lone surrogates as code points, keeps duplicate object keys at their last value, limits nesting depth, and distinguishes malformed input from `TooDeep`.
- `rust/gsd/src/pyregex.rs` returns `None` for unsupported or inexact pattern constructs rather than approximating a match, including surrogate-sensitive searches.
- `rust/gsd/src/process.rs` returns `Ok(None)` after killing and waiting for a command that exceeds its deadline; otherwise it returns the completed `Output` after both pipes close.

## Connections

- Commands depend on `crate::args` for parsing and output, `crate::files` for path handling, and combinations of `pyint`, `pyjson`, `pyread`, `pytext`, and `roadmap`.
- `rust/gsd/src/progress_report.rs` depends on `rust/gsd/src/roadmap.rs` for roadmap parsing, phase directories, plan names, and summary names.
- `rust/gsd/src/pstack_docs_check.rs` uses the `regex` crate and `LazyLock` for fixed patterns; `rust/gsd/src/ralph_milestone.rs` uses `sha2` for its plan hash and `crate::argparse` for subcommand parsing.
- `rust/gsd/src/pyread.rs` connects filesystem reads to `pyjson` decoding and `pytext` newline and code-point conversion.

## Review notes

- Check Python-parity edges first: Unicode digits, word boundaries, case handling, surrogate code points, whitespace classes, and the 4300-digit limits.
- Preserve validation order, error-to-exit-code mapping, sorted output, and duplicate-key or first-match behaviour when changing parsers or report builders.
- For `rust/gsd/src/roadmap.rs` and `rust/gsd/src/progress_report.rs`, verify heading, checkbox, phase-number, and directory-name boundaries together, since small parsing changes alter totals, completion, blockers, and `next`.
- For `rust/gsd/src/process.rs`, test both the timeout path and a fast command; the visible test covers `sleep` exceeding 50 ms and `echo` succeeding.
- For state changes in `rust/gsd/src/ralph_milestone.rs`, check required keys, pointer and iteration updates, stall and cap branches, and writes that exceed the integer digit limit.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/pr_tidy_check.rs`
- `rust/gsd/src/process.rs`
- `rust/gsd/src/progress_report.rs`
- `rust/gsd/src/pstack_docs_check.rs`
- `rust/gsd/src/pyint.rs`
- `rust/gsd/src/pyjson.rs`
- `rust/gsd/src/pyread.rs`
- `rust/gsd/src/pyregex.rs`
- `rust/gsd/src/pytext.rs`
- `rust/gsd/src/pytime.rs`
- `rust/gsd/src/ralph_milestone.rs`
- `rust/gsd/src/roadmap.rs`
