<!-- openwiki:v1 {"module":"rust/gsd/src (4/4)","sourcesHash":"ad74fc6ebc49de4b4d64fa969b7850f94d13eef18ddc04fe6b2049d6c2e32820","sourceSha":"919ee10b1affb7fb622ec0cd8b0fb1bb1221ff3c","sources":["rust/gsd/src/workbook_select.rs","rust/gsd/src/workbook_table.rs"]} -->
# rust/gsd/src (4/4)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module routes a task text to one suite entry from a fixed table, or to `fallback`, and reports that entry's workbook and done-check.

## Interface

`rust/gsd/src/workbook_select.rs` exports `run(arguments: &[&[u8]]) -> ExitCode`; no caller of `run` is shown in the given files. It accepts positional task words, `--shape KEY`, or `--explain TEXT`, plus `--json`; `--shape` values must byte-match an entry name in `ENTRIES`. `--log` is parsed as a value but always rejected with a usage error in `run`, and `--self-test` is listed in the spec as `python_only`.

`rust/gsd/src/workbook_table.rs` exports crate-locally `Entry { name, workbook, done_check, patterns }`, the constant `ENTRIES` (34 entries, ending with `fallback`, whose `patterns` is empty), and `PRIORITY`, the tie-break order beginning with `ralph-milestone` and ending with `fallback`. Within `workbook_select.rs`, `read` scores entries, `selection` builds the `--explain` result, and `entry` looks an entry up by name.

In normal mode the output is either `entry=`/`workbook=`/`done_check=` lines or, with `--json`, a single JSON object with `entry`, `workbook`, `done_check`, `score`, and `matched`; `score` is `null` on the `--shape` path. `--explain` prints a JSON object with `entry` (possibly `null`), `mode`, `rationale`, the top three `scores`, and `candidates`.

## Contracts

Scoring in `read` sums pattern weights from `Entry::patterns`, adds 5 (`NAMED`) when the entry's own name appears anywhere in the text, and keeps only the first three matched cues per entry in table order. Non-name cues are matched only within `cue_head`: at most 4096 characters, shortened to the last space or newline at or before that bound so a cut word is excluded whole. A pattern exactly equal to the entry's name pattern is instead checked against the whole text. Entries are considered in `PRIORITY` order excluding `fallback`, and a stable descending sort by score keeps that order on ties.

`selection` applies precedence in this order: an explicit bare entry name anywhere in the text wins (`explicit`); otherwise a best score below 2 (`THRESHOLD`) yields `fallback`; otherwise a tied top score yields `ambiguous` with `entry: null` and the tied names as `candidates`; otherwise the single best entry wins (`autonomous`). The plain task path in `run` does not apply the `ambiguous` rule: below threshold it picks `fallback`, otherwise it picks `scored[0]`. Via `shown`, a non-matching result (including `fallback` and `ambiguous`) returns `args::FAILED` when printing succeeded. `run` rejects, in order, `--explain` with task text, `--explain` with `--shape`, `--shape` with task text, and the absence of all three inputs, before it checks `--log`; repeated options take their last occurrence. Non-UTF-8 argument bytes become `?` per byte in `text_of`.

Matching runs on a transformed byte string from `stand_in`, which maps each character to one byte: four specified non-ASCII characters map to `i`, `s`, or `k`, other Unicode spaces map to a tab byte, other word characters map to `_`, and remaining characters map to byte 1. `plain` rewrites a pattern by deleting `(?=(` and the closing `))\N` for groups 1–9; `name_pattern` wraps the name in `\b…\b` escaping only `-`.

Failures are partly panics: `entry` panics on an unknown name, `cue_set` panics if its `RegexSet` fails to build, and the named-entry lookup panics if a set match is not found by the per-name search.

## Connections

`rust/gsd/src/workbook_select.rs` depends on `crate::args` (`Spec`, `parse_words`, `Parsed`, `help`, `usage_error`, `warn`, `print`, `FAILED`, `USAGE`), on `crate::pytext::{is_space, is_word}` for character classification and the empty-task check, on `crate::workbook_table::{ENTRIES, Entry, PRIORITY}` for all routing data, and on `regex::bytes` (`RegexBuilder`, `RegexSet`, `RegexSetBuilder`) configured with `unicode(false)`, case-insensitive, multi-line, and a 64 MiB size limit. `rust/gsd/src/workbook_table.rs` itself depends on nothing in the given source.

## Review notes

Check any change to `workbook_table.rs` against the invariants asserted by the tests in `workbook_select.rs`: `ENTRIES` and `PRIORITY` have equal length and every priority name resolves, no name/workbook/done-check contains a control character, and every pattern is ASCII, contains no `_`, and contains no `(?=` after `plain`. Check changes to `stand_in` or `cue_head` against the tests for other-script letters and for a word cut at the 4096-character bound, including the test that a name-equal cue beyond the bound still scores. Check that reordering `PRIORITY` or `patterns` is understood to change tie outcomes, candidate order, and which three cues are reported. Check `--explain` and plain-task changes separately, since only `--explain` surfaces ties as `ambiguous`.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/workbook_select.rs`
- `rust/gsd/src/workbook_table.rs`
