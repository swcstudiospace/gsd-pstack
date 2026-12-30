<!-- openwiki:v1 {"module":"rust/gsd/src (4/4)","sourcesHash":"3f39be959e3d4bc32971a91e7825b695813ee51723cb54568c0ce67abe4dc212","sourceSha":"444b02c5e92b8c2e642261da3feceec1e0856e70","sources":["rust/gsd/src/workbook_select.rs","rust/gsd/src/workbook_table.rs","rust/gsd/src/workflow_forensics.rs"]} -->
# rust/gsd/src (4/4)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase routes task text to a suite workbook entry and reports structural anomalies in workflow planning and event data.

## Interface

`rust/gsd/src/workbook_select.rs` exports `run(arguments: &[&[u8]]) -> ExitCode`, invoked as `gsd workbook-select`. It accepts positional task words, `--shape KEY`, or `--explain TEXT`, plus `--json`; `--log` takes a value but is always rejected in `run`, and `--self-test` is listed in `SPEC.python_only`. Without `--explain`/`--shape` it prints `entry=`, `workbook=`, and `done_check=` lines, or a JSON object with `entry`, `workbook`, `done_check`, `score`, and `matched`. With `--explain` it prints one JSON line with `entry`, `mode`, `rationale`, `scores` (top three), and `candidates`.

`rust/gsd/src/workbook_table.rs` exports crate-internal `Entry` (`name`, `workbook`, `done_check`, `patterns` of `(pattern, weight)` pairs), the `ENTRIES` table of 34 entries including `fallback` (empty `patterns`), and `PRIORITY`, the tie-break order.

`rust/gsd/src/workflow_forensics.rs` exports `run(arguments: &[&[u8]]) -> ExitCode`, invoked as `gsd workflow-forensics`, accepting `--root` (default `.`) and `--events-file`. It prints a JSON object with `anomalies` (each `code`, `detail`, `path`, sorted) and an always-empty `diagnosis` array. Its only public entry point in the shown code is `run`; all other items in both command files are private.

## Contracts

In `rust/gsd/src/workbook_select.rs`, scoring sums `NAMED` (5) when an entry's `\bname\b` pattern (hyphens escaped) matches anywhere in the text, plus each matching pattern's weight. Patterns see only the first `MAX_CUE_CHARS` (4096) characters, with a word cut at the bound dropped whole via `cue_head`; a pattern textually equal to the entry's own name pattern instead reuses the whole-text name match. `stand_in` maps each character to one byte before matching: `\u{130}`/`\u{131}` to `i`, `\u{17f}` to `s`, `\u{212a}` to `k`, non-ASCII spaces to tab, other word characters to `_`, and anything else to byte 1. `plain` strips `(?=(` wrappers and `))\1`–`))\9` closers from patterns. `selection` picks, in order: an explicit name if any name pattern matches (earliest occurrence wins), `fallback` if the best score is below `THRESHOLD` (2), an ambiguous result (`entry: null`, `candidates` set) when the top score is tied, otherwise the single best entry. Ranking is a stable sort by descending score over `PRIORITY` order excluding `fallback`. `--explain` with task words or `--shape`, `--shape` with task words, and empty task text are usage errors; an unrecognised `--shape` value is passed to the argument parser's validity callback, which checks it against `ENTRIES` names. `shown` returns the print result, or `args::FAILED` when printing succeeded but there was no non-`fallback` match. `entry`, `cue_set`, and the per-name regex construction panic via `expect` on a missing entry or an uncompilable pattern; `selection` indexes `scored[0]` and `scored[1]` unconditionally. Non-UTF-8 argument bytes become `?` in `text_of`.

In `rust/gsd/src/workflow_forensics.rs`, `check` returns `Stop::Unusable` for a non-directory root, a missing events file, or a malformed events payload (not a list or `{events: [...]}`, a non-object event, or a missing/non-integer `seq`/`id`), and `Stop::Failed` for unreadable paths, over-long phase numbers, deeply nested JSON, and event gaps wider than `4294967296` (`too_wide`), each mapped in `run` to `args::USAGE` or `args::FAILED` with a warning. It emits `stale_state` for a missing `.planning`, missing `STATE.md`, dangling phase references, or `STATE.md` behind the tree/`ROADMAP.md` phase; `orphan_artifact` for files matching no known suffix or lacking a matching `PLAN`; `plan_without_summary` for a `PLAN` without `SUMMARY`; and `event_gap` for duplicate or missing sequence numbers, using arbitrary-size `Seq` arithmetic. An unreadable file inside the tree reads as empty in `read`; an empty `--events-file` value is treated as absent.

## Connections

`rust/gsd/src/workbook_select.rs` depends on `crate::args` (parsing, help, usage errors, printing, exit-code constants), `crate::pytext` (`is_space`, `is_word`), `crate::workbook_table`, and `regex::bytes` with ASCII, case-insensitive, multi-line sets. `rust/gsd/src/workflow_forensics.rs` depends on `crate::args`, `crate::files` (`is_dir`, `is_file`, `join`, `pure`, `sorted_names`), `crate::pyint`, `crate::pyjson`, `crate::pyread`, `crate::pytext`, `regex::Regex`, and Unix-specific `OsStrExt`. `rust/gsd/src/workbook_table.rs` has no imports; its consumers in the shown code are `workbook_select.rs` only.

## Review notes

Check that any change to `ENTRIES` or `PRIORITY` keeps their lengths equal and every `PRIORITY` name present in `ENTRIES`, as the test `the_table_is_one_the_matching_can_trust` asserts. Check that new patterns remain ASCII, contain no `_`, and leave no `(?=` after `plain`, per the same test, and that `plain` still handles group numbers up to 9. Verify changes to `stand_in`, `cue_head`, or `MAX_CUE_CHARS` against the boundary behaviours in the existing tests, especially a name cue beyond the cue head and a word straddling the bound. Keep the flat `next` index in `read` aligned with the flattened pattern order, or scores will be attributed to the wrong entries. In `rust/gsd/src/workflow_forensics.rs`, verify `Seq::next`, ordering, and `too_wide` at sign and magnitude boundaries, `phase_of`/`stem_kind`/`upper` against names with trailing newlines and non-ASCII characters, and that `Anomaly` ordering (`code`, then `path`, then `detail` as code-point vectors) is unchanged, since output order depends on it.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/workbook_select.rs`
- `rust/gsd/src/workbook_table.rs`
- `rust/gsd/src/workflow_forensics.rs`
