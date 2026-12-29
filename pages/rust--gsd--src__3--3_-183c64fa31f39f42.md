<!-- openwiki:v1 {"module":"rust/gsd/src (3/3)","sourcesHash":"7702d2f3e48e3ca51175daaaeaa0272e262f9bc62004b3847ce5cb4e2c34f0c3","sourceSha":"0ecff0b2695cba5b6d909000287b522bbba5e5e3","sources":["rust/gsd/src/pr_tidy_check.rs","rust/gsd/src/progress_report.rs","rust/gsd/src/pstack_docs_check.rs","rust/gsd/src/pyint.rs","rust/gsd/src/pyjson.rs","rust/gsd/src/pyread.rs","rust/gsd/src/pyregex.rs","rust/gsd/src/pytext.rs","rust/gsd/src/roadmap.rs","rust/gsd/src/verification_map_check.rs"]} -->
# rust/gsd/src (3/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part implements four read-only `gsd` subcommands and the Python-compatible text, integer, JSON, file-reading, regex, and roadmap helpers they share.

## Interface

- `rust/gsd/src/pr_tidy_check.rs`, `rust/gsd/src/progress_report.rs`, `rust/gsd/src/pstack_docs_check.rs`, and `rust/gsd/src/verification_map_check.rs` each export `pub fn run(arguments: &[&[u8]]) -> ExitCode`; no caller of `run` is shown in the given sources. Internally, `report`/`check`/`compute`/`value` build a `pyjson::Value`, print it via `args::print` and `pyjson::dumps`, and map outcomes to exit codes.
- `rust/gsd/src/pyint.rs` exports crate-visible `MOST_DIGITS`, `Number`, `number`, `parse`, `add`, and `printed`; used by `rust/gsd/src/pr_tidy_check.rs` and re-exported by `rust/gsd/src/roadmap.rs`.
- `rust/gsd/src/pyjson.rs` exports `Value`, `Loaded`, `LoadError`, `dumps`, `dumps_unicode`, `dumps_line`, `loads`, and `explain`.
- `rust/gsd/src/pyread.rs` exports crate-visible `quote`, `read_text`, and `read_json`; `rust/gsd/src/pyregex.rs` exports crate-visible `Pattern::new` and `Pattern::search`.
- `rust/gsd/src/pytext.rs` exports `decode`, `encode`, `strip_points`, `lines`, `strip`, `universal_newlines`, `is_space`, `is_word`, `is_decimal`, `digit`, `upper`, `lower`, `newer_case`, `from_stdin`, `forgiving_locale`, and the `space`/`start`/`end` macros.
- `rust/gsd/src/roadmap.rs` exports crate-visible `phase`, `heading`, `heading_phase`, `item`, `checkbox`, `named_phase`, `directory_digits`, `planning`, `parse`, `Directory`, `phase_directories`, `plan_names`, and `summary_name`.

## Contracts

- Subcommands return success only when printing succeeds and no blocker/finding/gap condition holds: `pr_tidy_check.rs` returns failure when blockers exist, `progress_report.rs` when its blocker list is non-empty, `pstack_docs_check.rs` when findings are non-empty, and `verification_map_check.rs` when any entry has missing items.
- `Stop::Unusable` maps to `args::USAGE`, `Stop::Failed` maps to `args::FAILED` in `pr_tidy_check.rs`, `progress_report.rs`, and `verification_map_check.rs`; `pstack_docs_check.rs` uses usage failure for a missing or non-directory root and failure for filesystem-look errors and oversized counts.
- `pr_tidy_check.rs` requires `--input`, non-negative ceilings, a JSON object with `title`, `body`, and `files`, non-empty string paths, and non-negative integer `added`/`deleted`; it emits warnings for blank title/body, missing summary/test mentions, and empty diffs, and blockers for file/line ceilings, generated-only diffs, and source changes without test files.
- `progress_report.rs` requires `--root` to name a directory; missing `ROADMAP.md` or `STATE.md` become blockers rather than aborting the report. `verification_map_check.rs` treats no `SKILL.md` entries under the root as a usage error, and an unreadable or non-UTF-8 skill file as empty text.
- `pyint.rs` represents a non-negative integer as `(digit_count, digits_without_leading_zeros)` and refuses digit strings longer than `MOST_DIGITS` (4300). `pyjson.rs` refuses nesting beyond `MAX_DEPTH` (990) and integer literals beyond 4300 digits, accepts `NaN`/`Infinity`/`-Infinity`, and keeps duplicate object keys at their last value.
- `pytext.rs` decodes invalid UTF-8 bytes as `0xDC00 + byte`; `encode` returns `None` for a surrogate that does not encode a byte. `pyregex.rs` returns `None` from `Pattern::new` for constructs it does not translate, and `None` from `search` when surrogate text could be distinguished by the pattern.

## Connections

- The subcommands depend on `crate::args` for parsing and output, `crate::files` for path handling, `crate::pyjson` for output values, and `crate::pytext` for text operations; `pr_tidy_check.rs` also uses `crate::pyint` and `crate::pyread`, and `progress_report.rs` uses `crate::roadmap`.
- `pyread.rs` depends on `std::fs`, `regex`, `pyjson`, and `pytext`. `pstack_docs_check.rs` and `pyregex.rs` depend on the `regex` crate; `pyregex.rs` builds a `regex::Regex` from a translated pattern.
- `roadmap.rs` depends on `crate::files`, `crate::pytext`, and `crate::pyint`.

## Review notes

- Check exit-code changes against each `run` function's mapping of print success, blocker/finding state, `Stop::Unusable`, and `Stop::Failed`.
- Check changes to `pyint.rs`, `pyjson.rs`, and `pytext.rs` for Unicode digits, lone surrogates, case mappings including `ſ`, `İ`, and `ı`, 4300-digit limits, and ordering by code points.
- Check changes to classification or phrase lists in the four check modules against their sorting of findings, counting of generated/test/source files, and handling of unreadable or missing files.
- Check changes to `pyregex.rs` for newly accepted or rejected pattern constructs; unsupported constructs must still produce `None` rather than an approximate match.

<!-- openwiki:generated -->

## Files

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
