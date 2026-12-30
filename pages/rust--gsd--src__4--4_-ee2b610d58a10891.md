<!-- openwiki:v1 {"module":"rust/gsd/src (4/4)","sourcesHash":"3311d24187df4481dfa44d407949fec9577989e64ce2c16cfba1be4f0b696980","sourceSha":"09f0f77a886cee9bcf2621415cd44d081faaa6d3","sources":["rust/gsd/src/pyread.rs","rust/gsd/src/pyregex.rs","rust/gsd/src/pytext.rs","rust/gsd/src/roadmap.rs","rust/gsd/src/thread_store.rs","rust/gsd/src/verification_map_check.rs","rust/gsd/src/workbook_select.rs","rust/gsd/src/workbook_table.rs","rust/gsd/src/workflow_forensics.rs"]} -->
# rust/gsd/src (4/4)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase reimplements Python text, file and regex semantics in Rust and provides several read-only `gsd` subcommands that report on planning, thread, skill and workbook data.

## Interface

- `rust/gsd/src/pytext.rs` exports `decode` publicly and `is_word`, `is_decimal`, `newer_case`, `upper`, `lower`, `digit`, `is_space`, `strip_points`, `encode`, `lines`, `strip`, `from_stdin`, `forgiving_locale` and `universal_newlines` as `pub(crate)`, plus the `space!`, `start!` and `end!` macros.
- `rust/gsd/src/pyread.rs` exports `quote`, `read_text` and `read_json` as `pub(crate)`; `rust/gsd/src/thread_store.rs` calls `read_text` and `quote`, and `rust/gsd/src/workflow_forensics.rs` calls `read_json`.
- `rust/gsd/src/pyregex.rs` exports `Pattern::new` and `Pattern::search` as `pub(crate)`; no caller is shown in the given sources.
- `rust/gsd/src/roadmap.rs` exports `phase`, `heading`, `heading_phase`, `item`, `checkbox`, `named_phase`, `directory_digits`, `planning`, `parse`, `phase_directories`, `plan_names` and `summary_name` as `pub(crate)`, re-exports `Number`, `number` and `printed` from `pyint`, and defines the `Directory` type alias.
- `rust/gsd/src/workbook_table.rs` exports `Entry`, `ENTRIES` and `PRIORITY` as `pub(crate)`; `rust/gsd/src/workbook_select.rs` reads them in `read` and `entry`.
- `rust/gsd/src/thread_store.rs`, `rust/gsd/src/verification_map_check.rs`, `rust/gsd/src/workbook_select.rs` and `rust/gsd/src/workflow_forensics.rs` each export `pub fn run(arguments: &[&[u8]]) -> ExitCode`.

## Contracts

- `pytext::decode` maps each invalid UTF-8 byte to `0xDC00 + byte`; `encode` reverses `0xDC80..=0xDCFF` to bytes and returns `None` for any other code point that is not a valid `char`. `strip_points`, `is_space` and `lines` treat `\x1c..=\x1f` as space or break characters beyond Rust defaults.
- `pyread::read_text` returns `Err` as formatted message text for both I/O errors and UTF-8 decode errors, applying `universal_newlines` only on success. `read_json` wraps read and parse failures in `Ok(Err(_))` and propagates only `LoadError::TooDeep` as the outer `Err`.
- `pyregex::Pattern::new` returns `None` for patterns containing surrogates, unbalanced groups, non-`(?:` groups, trailing or misplaced `$`, unrepeatable repeats, `{m,n}` with `m > n` or either count above 1000, reversed class ranges, and escapes outside its listed set. `search` returns `None` when the text contains surrogates and the pattern names `U+FFFD` directly or via a range covering surrogates.
- `roadmap::parse` returns `None` if any phase number fails `pyint::number`. `phase_directories` and `plan_names` return `Err(path)` when directory checks fail, and skip non-directories and names without leading digits.
- `thread_store::report` records findings as `Finding { path, code, detail }` sorted by those fields, requires `slug` and `status` fields, restricts `status` to `open`, `in_progress`, `resolved`, and treats unreadable text, malformed front matter and dangling `.planning/threads/*.md` references as findings rather than aborting.
- `verification_map_check::report` returns `Stop::Unusable` when `--root` is missing or empty, not a directory, or yields no `SKILL.md` entries. `workbook_select` rejects mutually exclusive `--explain`/`--shape`/positional input and any `--log` with exit code `args::USAGE`, and selects `fallback` below score 2.
- `workflow_forensics::check` returns `Stop::Unusable` for a missing root or events file and `Stop::Failed` for unreadable entries, overly long phase numbers, malformed events payloads and gaps wider than 4294967296 sequence numbers.

## Connections

- `rust/gsd/src/pyread.rs` depends on `crate::pyjson` and `crate::pytext`; `rust/gsd/src/roadmap.rs` depends on `crate::files`, `crate::pyint` and `crate::pytext`.
- `rust/gsd/src/thread_store.rs` depends on `crate::argparse`, `crate::args`, `crate::files`, `crate::pyjson`, `crate::pyread` and `crate::pytext`; `rust/gsd/src/workflow_forensics.rs` depends on `crate::args`, `crate::files`, `crate::pyint`, `crate::pyjson`, `crate::pyread` and `crate::pytext`.
- `rust/gsd/src/verification_map_check.rs` depends on `crate::args`, `crate::files`, `crate::pyjson` and `crate::pytext`; `rust/gsd/src/workbook_select.rs` depends on `crate::args`, `crate::pytext` and `crate::workbook_table`.
- `rust/gsd/src/pyread.rs`, `rust/gsd/src/pyregex.rs`, `rust/gsd/src/pytext.rs`, `rust/gsd/src/thread_store.rs` and `rust/gsd/src/workflow_forensics.rs` use the external `regex` crate; `workbook_select.rs` uses `regex::bytes`.

## Review notes

- Check surrogate handling end to end: `decode`, `encode`, `Pattern::search` returning `None`, `roadmap::directory_digits` substituting `U+FFFD`, and `workflow_forensics::upper` preserving non-`char` points.
- Check Python-parity edges in `pytext::upper`/`lower` against `NEWER_CASE`, in `quote` for quote selection and `\x`/`\u`/`\U` thresholds, and in `pyregex::Reader` for `$`, lazy repeats and class ranges.
- Check numeric limits: `pyregex::MAX_REPEAT`, `workbook_select::THRESHOLD`, `MAX_CUE_CHARS` and `NAMED`, `workflow_forensics::TOO_WIDE`, and `Seq::next` for negative and multi-digit values.
- Check ordering stability: `thread_store` sorts sound threads by slug and findings by struct order; `verification_map_check` sorts files by decoded path then stably by skill; `workbook_select` relies on stable sort to keep `PRIORITY` order on ties and asserts `ENTRIES.len() == PRIORITY.len()` in tests.
- Check exit-code mapping in each `run`: success, findings or incomplete, and usage or failure codes are assigned differently per command.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/pyread.rs`
- `rust/gsd/src/pyregex.rs`
- `rust/gsd/src/pytext.rs`
- `rust/gsd/src/roadmap.rs`
- `rust/gsd/src/thread_store.rs`
- `rust/gsd/src/verification_map_check.rs`
- `rust/gsd/src/workbook_select.rs`
- `rust/gsd/src/workbook_table.rs`
- `rust/gsd/src/workflow_forensics.rs`
