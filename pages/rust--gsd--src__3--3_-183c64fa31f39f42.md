<!-- openwiki:v1 {"module":"rust/gsd/src (3/3)","sourcesHash":"695d8e52df6c5f403b0ff792273b5c830ac733387b6bf37baf958df14862a633","sourceSha":"b89e5b139f05a64b7c537a737e01499b8e488b06","sources":["rust/gsd/src/pstack_docs_check.rs","rust/gsd/src/pyint.rs","rust/gsd/src/pyjson.rs","rust/gsd/src/pyread.rs","rust/gsd/src/pyregex.rs","rust/gsd/src/pytext.rs","rust/gsd/src/roadmap.rs","rust/gsd/src/verification_map_check.rs"]} -->
# rust/gsd/src (3/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `rust/gsd/src` provides Python-compatible text, number, JSON, and pattern primitives plus shared roadmap parsing and two read-only consistency checkers for the Rust port.

## Interface

- `rust/gsd/src/pstack_docs_check.rs` exports `run(arguments: &[&[u8]]) -> ExitCode`. It accepts `--root`, rejects `--self-test` as Python-only through its `args::Spec`, and prints a JSON report.
- `rust/gsd/src/verification_map_check.rs` also exports `run(arguments: &[&[u8]]) -> ExitCode` with the same `--root` shape.
- `rust/gsd/src/pytext.rs` exports `decode` publicly and crate-visible `space!`, `start!`, `end!`, `is_word`, `is_decimal`, `digit`, `is_space`, `strip_points`, `encode`, `lines`, `strip`, `from_stdin`, `forgiving_locale`, and `universal_newlines`.
- `rust/gsd/src/pyjson.rs` exports `Value`, `Loaded`, `LoadError`, `dumps`, `dumps_unicode`, `loads`, `explain`, and `dumps_line`; `Value::text`, `Value::count`, and `Value::object` construct values.
- `rust/gsd/src/pyint.rs` exposes crate-visible `MOST_DIGITS`, `Number`, `number`, `parse`, `add`, and `printed`.
- `rust/gsd/src/pyread.rs` exposes crate-visible `quote`, `read_text`, and `read_json`.
- `rust/gsd/src/pyregex.rs` exposes crate-visible `Pattern::new` and `Pattern::search`, both returning `Option`.
- `rust/gsd/src/roadmap.rs` exposes crate-visible `phase`, `heading`, `heading_phase`, `item`, `checkbox`, `named_phase`, `directory_digits`, `planning`, `parse`, `Directory`, `phase_directories`, `plan_names`, `summary_name`, and re-exports `pyint::{Number, number, printed}`.

## Contracts

- `rust/gsd/src/pstack_docs_check.rs` requires a non-empty existing directory for `--root`; otherwise it warns and returns the usage code. It sorts findings by `(id, path, detail)` before counting by id. A clean run returns success, findings return the failure code, and printing failure is propagated.
- Its checks emit specific finding ids for missing trees, documents and setup skill, count mismatches, renamed or unknown slash commands, dangling links and anchors, unknown agents, and unknown models. Count words using more than 4300 digits and nouns with no expected count become `Failed`.
- `rust/gsd/src/verification_map_check.rs` distinguishes `Stop::Unusable` (usage code) from `Stop::Failed` (failure code). Missing or non-directory roots and trees with no `SKILL.md` are unusable; incomplete entries produce gaps and the failure code. An unreadable or non-UTF-8 skill file is treated as empty text.
- `rust/gsd/src/pytext.rs` decodes invalid UTF-8 bytes as `0xDC00 + byte`; `encode` returns `None` for surrogates that do not represent a byte and for invalid code points.
- `rust/gsd/src/pyint.rs` rejects digit strings over 4300 digits, malformed underscore grouping, and non-decimal content; `-0` parses as non-negative zero. `Number` orders by digit length then digit string.
- `rust/gsd/src/pyjson.rs` rejects a UTF-8 BOM, trailing data, malformed escapes and controls, integers over 4300 digits, and nesting beyond depth 990 via `LoadError::TooDeep`.
- `rust/gsd/src/pyregex.rs` returns `None` for unsupported or ambiguous patterns, including repeats over 1000, inverted ranges, unsupported escapes and groups, and surrogate text when the pattern can distinguish replacement characters from surrogates.
- `rust/gsd/src/roadmap.rs` returns `None` from `parse` if any phase number exceeds the integer limit, and propagates directory-lookup failures as the offending `PathBuf`.

## Connections

- Both checkers depend on `crate::args` for parsing, help, warnings, printing, and exit-code constants, on `crate::files` for path joining, normalisation, directory tests and walking, and on `crate::pyjson` and `crate::pytext` for output and text handling.
- `rust/gsd/src/pstack_docs_check.rs` additionally uses `regex` and the standard filesystem, process exit codes, and Unix byte-oriented path APIs.
- `rust/gsd/src/pyread.rs` calls `pyjson::loads` and `pyjson::explain`; `rust/gsd/src/pyint.rs` calls `pytext::decode`, `digit`, `is_decimal`, and `is_space`; `rust/gsd/src/roadmap.rs` calls `crate::files` and `crate::pytext`.

## Review notes

- Check Python-parity edges first: Turkish and long-s letter handling, non-ASCII decimal digits, underscore grouping, surrogate ordering and encoding, and the 4300-digit limits.
- For `rust/gsd/src/pyjson.rs`, verify float formatting, surrogate-pair handling in strings, duplicate-key behaviour in `Loaded::Object`, and error line, column, and character positions.
- For `rust/gsd/src/pyregex.rs`, test any newly admitted syntax against both matching and non-matching surrogate-bearing text; rejected patterns must stay rejected rather than approximated.
- For the checkers, verify exit codes separately from printed JSON, sorting stability for equal skills or findings, heading-anchor slugging with repeated headings, slash-command preceding-character rules, and model-prefix derivation from the setup skill text.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/pstack_docs_check.rs`
- `rust/gsd/src/pyint.rs`
- `rust/gsd/src/pyjson.rs`
- `rust/gsd/src/pyread.rs`
- `rust/gsd/src/pyregex.rs`
- `rust/gsd/src/pytext.rs`
- `rust/gsd/src/roadmap.rs`
- `rust/gsd/src/verification_map_check.rs`
