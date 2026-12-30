<!-- openwiki:v1 {"module":"rust/gsd/src (4/4)","sourcesHash":"87e45384f85af42ebbe6ac66ae24e90eb64a0c2c794f6825839788e4e9e7feb3","sourceSha":"0d2a173184b5f978ac36da8f7adce6b7cbb4f5f4","sources":["rust/gsd/src/pyread.rs","rust/gsd/src/pyregex.rs","rust/gsd/src/pytext.rs","rust/gsd/src/roadmap.rs","rust/gsd/src/verification_map_check.rs","rust/gsd/src/workbook_select.rs","rust/gsd/src/workbook_table.rs","rust/gsd/src/workflow_forensics.rs"]} -->
# rust/gsd/src (4/4)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `rust/gsd/src` reimplements Python text, file-reading, regex, planning-file, and routing semantics in Rust for several read-only `gsd` subcommands.

## Interface

- `rust/gsd/src/pytext.rs` exports `decode`, `encode`, `strip_points`, `is_word`, `is_decimal`, `is_space`, `digit`, `newer_case`, `upper`, `lower`, `lines`, `strip`, `from_stdin`, `forgiving_locale`, `universal_newlines`, and the `space!`, `start!`, and `end!` macros; `roadmap.rs`, `workflow_forensics.rs`, `verification_map_check.rs`, and `workbook_select.rs` call them.
- `rust/gsd/src/pyread.rs` exports `quote`, `read_text`, and `read_json`; `workflow_forensics.rs` calls `read_json`.
- `rust/gsd/src/pyregex.rs` exports `Pattern::new` and `Pattern::search`; no caller is shown in the given source.
- `rust/gsd/src/roadmap.rs` re-exports `Number`, `number`, and `printed` from `pyint`, and exports `phase`, `heading`, `heading_phase`, `item`, `checkbox`, `named_phase`, `directory_digits`, `planning`, `parse`, `phase_directories`, `Directory`, `plan_names`, and `summary_name`; no caller is shown in the given source.
- `rust/gsd/src/workbook_table.rs` exports `Entry`, `ENTRIES`, and `PRIORITY`; `workbook_select.rs` reads them via `entry`, `ENTRIES`, and `PRIORITY`.
- `rust/gsd/src/verification_map_check.rs`, `rust/gsd/src/workbook_select.rs`, and `rust/gsd/src/workflow_forensics.rs` each export `run(arguments: &[&[u8]]) -> ExitCode`; their callers are not shown in the given source.

## Contracts

- `pytext::decode` maps each invalid UTF-8 byte to `0xDC00 + byte`; `encode` returns `None` for a surrogate outside `0xDC80..=0xDCFF` or any point with no `char`. `universal_newlines` replaces `\r\n` then lone `\r` with `\n`. `from_stdin` returns `None` when the locale is not forgiving and the input is not valid UTF-8.
- `pyread::read_text` returns the decoded text on success, or a `Vec<​u32>` rendering of the OS error or UTF-8 decode error on failure. `read_json` returns `Ok(Err(_))` for read or malformed-JSON failures, and propagates only `LoadError::TooDeep` as the outer `Err`.
- `pyregex::Pattern::new` returns `None` for surrogates in the pattern, unsupported escapes or constructs, unbalanced groups/classes, out-of-order ranges, repeats above `1000`, and `$` not at top-level end or before `|`. `search` returns `None` when the text contains a surrogate and the pattern names `U+FFFD` or a range covering the surrogates; otherwise surrogates are substituted with `U+FFFD` before matching.
- `roadmap::parse` returns `None` if any phase number fails `number`; `phase_directories` and `plan_names` return `Err(PathBuf)` when directory checks fail that way in the shown code. `directory_digits` strips one trailing `\n` and rejects a remaining `\n` after a `-`/`_` separator.
- `verification_map_check` treats an unreadable or non-UTF-8 `SKILL.md` as empty text; a tree with no `SKILL.md` entries, a missing root, or a non-directory root is `Stop::Unusable`. Its first `description:` line decides `has_description`.
- `workbook_select` scores entries from `ENTRIES` in `PRIORITY` order; a bare entry name adds `5` and wins outright, a best score below `2` picks `fallback`, a tied top score at or above `2` yields no pick, and `--log` is always a usage error. Only the first `4096` characters are cue-searched, with a word cut at the bound dropped whole.
- `workflow_forensics` emits anomalies sorted by `(code, path, detail)`, always with an empty `diagnosis` array; an event gap wider than `4294967296` is `Stop::Failed` rather than enumerated. Event payloads must be a list or `{events: [...]}`, each event an object with integer `seq` or `id`, else `Stop::Unusable`.

## Connections

All files depend on `std` filesystem, path, and process types. `pyread.rs` depends on `pyjson::loads`, `pyjson::explain`, and `pytext`; `pyregex.rs` and `pytext.rs` depend on the `regex` crate and `LazyLock` statics; `roadmap.rs` depends on `crate::files`, `crate::pyint`, and `pytext`; `verification_map_check.rs` depends on `crate::args`, `crate::files`, `crate::pyjson`, and `pytext`; `workbook_select.rs` depends on `crate::args`, `pytext`, `workbook_table`, and `regex::bytes`; `workflow_forensics.rs` depends on `crate::args`, `crate::files`, `crate::pyint`, `crate::pyjson`, `pyread`, `pytext`, and `regex`.

## Review notes

Check parity-sensitive constants and tables when they change: `UNPRINTABLE`, `NEWER_CASE`, `SPACE`/`NOT_SPACE`, `DIGIT`/`WORD`, `TRIGGER_PHRASES`, `EVIDENCE_PHRASES`, `DONE_PHRASES`, `KINDS`, `KNOWN`, `ENTRIES`, and `PRIORITY`. Verify sort keys and stability where output order is observable: decoded relative paths in `verification_map_check`, `skill` ordering, `BTreeMap`/`BTreeSet` use and descending `latest` lookups in `workflow_forensics`, and score-tie priority order in `workbook_select`. Recheck exit-code mapping in each `run`: `Stop::Unusable` maps to `args::USAGE`, `Stop::Failed` to `args::FAILED`, and a successful print with gaps or no match maps to `args::FAILED`.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/pyread.rs`
- `rust/gsd/src/pyregex.rs`
- `rust/gsd/src/pytext.rs`
- `rust/gsd/src/roadmap.rs`
- `rust/gsd/src/verification_map_check.rs`
- `rust/gsd/src/workbook_select.rs`
- `rust/gsd/src/workbook_table.rs`
- `rust/gsd/src/workflow_forensics.rs`
