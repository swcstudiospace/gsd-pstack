<!-- openwiki:v1 {"module":"rust/gsd/src (4/4)","sourcesHash":"61aefde99e28772530563f87435e09c5c02cac70584a630619acb05d500864c8","sourceSha":"3c4c4401c449d991af7ab1bae3372a03b8225f56","sources":["rust/gsd/src/pyjson.rs","rust/gsd/src/pyread.rs","rust/gsd/src/pyregex.rs","rust/gsd/src/pytext.rs","rust/gsd/src/roadmap.rs","rust/gsd/src/thread_store.rs","rust/gsd/src/verification_map_check.rs","rust/gsd/src/workbook_select.rs","rust/gsd/src/workbook_table.rs","rust/gsd/src/workflow_forensics.rs"]} -->
# rust/gsd/src (4/4)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides Python-compatible JSON, text, regex and file handling plus read-only `gsd` subcommands that replicate Python script behaviour over planning and workbook data.

## Interface

`rust/gsd/src/pyjson.rs` exports `Value`, `Loaded`, `LoadError`, `dumps`, `dumps_unicode`, `loads`, `explain` and `dumps_line`, with `Value::text`, `Value::count` and `Value::object` constructors. `rust/gsd/src/pytext.rs` exports `decode` publicly and, crate-internally, `encode`, `strip_points`, `lines`, `strip`, `upper`, `lower`, `digit`, `is_word`, `is_decimal`, `is_space`, `newer_case`, `from_stdin`, `forgiving_locale`, `universal_newlines` and the `space!`, `start!`, `end!` macros. `rust/gsd/src/pyread.rs` exports crate-internally `quote`, `os_error`, `read_text` and `read_json`. `rust/gsd/src/pyregex.rs` exports crate-internally `Pattern::new` and `Pattern::search`. `rust/gsd/src/roadmap.rs` re-exports `Number`, `number`, `printed` from `pyint` and exports crate-internally `phase`, `heading`, `heading_phase`, `item`, `checkbox`, `named_phase`, `directory_digits`, `planning`, `parse`, `Directory`, `phase_directories`, `plan_names` and `summary_name`. `rust/gsd/src/workbook_table.rs` exports crate-internally `Entry`, `ENTRIES` and `PRIORITY`. The public entry points `run` in `rust/gsd/src/thread_store.rs`, `rust/gsd/src/verification_map_check.rs`, `rust/gsd/src/workbook_select.rs` and `rust/gsd/src/workflow_forensics.rs` take `&[&[u8]]` arguments and return `ExitCode`; within the shown sources, `pyread.rs` calls `pyjson::loads`/`explain` and `pytext::decode`, `thread_store.rs` and `verification_map_check.rs` call `pyjson::dumps`, `workflow_forensics.rs` calls `pyread::read_json`, and `workbook_select.rs` reads `workbook_table.rs`.

## Contracts

In `rust/gsd/src/pyjson.rs`, `Value::Object` stores keys in a `BTreeMap<​Vec<​u32>, Value>` while `Value::Ordered` preserves insertion order, and `Value::Str` and object keys are code-point vectors so lone surrogates are representable. `dumps` formats with two-space indentation and newline separators, escapes `"`, `\` and control points, escapes `0x7F..=0xFFFF` and emits surrogate pairs above `0xFFFF` when `ensure_ascii` is set, and passes other points through in `dumps_unicode`. `loads` rejects a leading `0xFEFF`, trailing non-space data, malformed numbers, strings and escapes with `LoadError::Malformed { message, at }`, returns `LoadError::TooDeep` when depth exceeds `MAX_DEPTH` (990), and returns `Malformed` with `at: None` when an integer exceeds `MAX_DIGITS` (4300); duplicate object keys keep the last inserted value, `-0` is normalised to `"0"`, and `NaN`/`Infinity`/`-Infinity` parse as `Loaded::Float`. `dumps_line` renders `Loaded` on one line with `", "` and `": "` separators and formats floats via the internal `float` function, including `NaN` and signed `Infinity`. In `rust/gsd/src/pyregex.rs`, `Pattern::new` returns `None` for patterns containing surrogates, unclosed or unsupported constructs, repeats above `MAX_REPEAT` (1000), descending ranges, or a `$` not at top-level end/alternation, and `search` returns `None` when the text contained surrogates and the pattern names `U+FFFD` or a range covering surrogates. In `rust/gsd/src/pytext.rs`, `decode` maps each undecodable byte to `0xDC00 + byte` and `encode` returns `None` for any point that is neither a `0xDC80..=0xDCFF` surrogate nor a valid `char`. In `rust/gsd/src/pyread.rs`, `read_text` returns `Err(Text)` for OS and UTF-8 decode failures, and `read_json` wraps readable-file failures as `Ok(Err(Text))` while propagating `LoadError::TooDeep` as `Err`. In `rust/gsd/src/roadmap.rs`, `parse` returns `None` if any phase number conversion fails. In `rust/gsd/src/workbook_select.rs`, routing uses `THRESHOLD` 2, `NAMED` 5 for an entry's own name, and only the first `MAX_CUE_CHARS` (4096) characters for cues, dropping a word cut by that bound. In `rust/gsd/src/workflow_forensics.rs`, a sequence gap wider than `TOO_WIDE` (`4294967296`) aborts with a failure rather than enumerating missing sequences.

## Connections

All shown files depend on the Rust standard library. `rust/gsd/src/pyregex.rs`, `rust/gsd/src/pyread.rs` and `rust/gsd/src/pytext.rs` depend on the `regex` crate; `rust/gsd/src/workbook_select.rs` uses `regex::bytes`. Internally, `pyread.rs` depends on `pyjson.rs` and `pytext.rs`; `roadmap.rs` depends on `files`, `pyint` and `pytext`; `thread_store.rs` depends on `argparse`, `args`, `files`, `pyjson`, `pyread` and `pytext`; `verification_map_check.rs` depends on `args`, `files`, `pyjson` and `pytext`; `workbook_select.rs` depends on `args`, `pytext` and `workbook_table`; `workflow_forensics.rs` depends on `args`, `files`, `pyint`, `pyjson`, `pyread` and `pytext`.

## Review notes

Check surrogate handling end to end across `pytext::decode`/`encode`, `pyjson` code-point strings and `pyregex::search` returning `None`, since valid `char` conversion silently drops surrogate points in `dumps`. Check that changes to `pyjson` escaping, float formatting, `MAX_DEPTH` or `MAX_DIGITS` keep error messages, positions from `explain`, and `TooDeep` versus `Malformed` distinct. Check `pyregex` translation for constructs newly accepted or rejected, especially `$`, groups, lazy repeats and character-class ranges, and whether `names_replacement` is set. Check ordering assumptions: `BTreeMap` key order in `pyjson`, stable sorts in `thread_store.rs`, `verification_map_check.rs` and `workbook_select.rs`, and `PRIORITY` tie-breaking against `ENTRIES` in `workbook_table.rs`. Check exit-code paths in each `run`: help, usage refusal, unreadable input, findings present and print failure. Check `pytext` case functions against `NEWER_CASE` and the final-sigma handling in `lower`, and `roadmap`/`workflow_forensics` phase-number parsing against non-ASCII decimal digits and over-long numbers.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/pyjson.rs`
- `rust/gsd/src/pyread.rs`
- `rust/gsd/src/pyregex.rs`
- `rust/gsd/src/pytext.rs`
- `rust/gsd/src/roadmap.rs`
- `rust/gsd/src/thread_store.rs`
- `rust/gsd/src/verification_map_check.rs`
- `rust/gsd/src/workbook_select.rs`
- `rust/gsd/src/workbook_table.rs`
- `rust/gsd/src/workflow_forensics.rs`
