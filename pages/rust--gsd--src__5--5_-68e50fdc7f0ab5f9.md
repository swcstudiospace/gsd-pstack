<!-- openwiki:v1 {"module":"rust/gsd/src (5/5)","sourcesHash":"b517a66f35fab3d01045a00958fe78e89c5e8f25b58dec2b1e772b8f6fa09786","sourceSha":"50071fc3b9edf30fb6bec81f3d586d70155f96e7","sources":["rust/gsd/src/workbook_table.rs","rust/gsd/src/workflow_forensics.rs"]} -->
# rust/gsd/src (5/5)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `rust/gsd/src` provides a static workbook-routing table and the `workflow-forensics` command that reports anomalies in a planning tree and an optional events file.

## Interface

- `rust/gsd/src/workbook_table.rs` exports `Entry` as `pub(crate)`, with fields `name`, `workbook`, `done_check`, and `patterns`, where each pattern is a `(&'static str, u32)` pair.
- The same file exports `ENTRIES` as `pub(crate)`, an ordered slice of 34 `Entry` values, and `PRIORITY` as `pub(crate)`, an ordered slice of 34 names used as the tie-breaking order stated by its field position in the source.
- `rust/gsd/src/workflow_forensics.rs` exports `run(arguments: &[&[u8]]) -> ExitCode` as `pub`. Its argument spec accepts values for `--root` and `--events-file`, defines no flags and no operand, and marks `--self-test` as `python_only`.
- No caller of `Entry`, `ENTRIES`, `PRIORITY`, or `run` is shown in the supplied source.

## Contracts

- In `rust/gsd/src/workbook_table.rs`, every `ENTRIES` item supplies a name, workbook string, done-check string, and pattern list, except `fallback`, whose pattern list is empty. `PRIORITY` contains the same 34 names as `ENTRIES`, in a different order.
- In `rust/gsd/src/workflow_forensics.rs`, anomalies are represented by `code`, `path`, and `detail`, ordered first by code, then by path, then by detail, where path and detail are stored as `Vec<​u32>` code points.
- `check_artifacts` emits `plan_without_summary` for a `PLAN` artifact whose stem lacks a matching `SUMMARY`, emits `orphan_artifact` for a non-`PLAN` artifact whose stem lacks a matching `PLAN`, and emits `orphan_artifact` for a file matching none of the nine known suffixes.
- `check_phases` emits `stale_state` when `.planning` is missing, when `STATE.md` is missing while a tree or `ROADMAP.md` phase exists, when `STATE.md` references missing phase directories, and when the latest phase mentioned in `STATE.md` is behind the latest tree or roadmap phase.
- `check_events` requires the events payload to be a JSON array or an object containing an `events` array, and requires each event to be an object carrying an integer `seq` or `id`; violations return `Stop::Unusable`. Duplicate sequence numbers and each missing sequence number produce an `event_gap` anomaly. A gap wider than `TOO_WIDE` (`4294967296`) returns `Stop::Failed` instead of listing each missing number.
- `run` returns the help exit path for parsed help, a usage-error path for parse failures, `args::USAGE` for `Stop::Unusable`, and `args::FAILED` for `Stop::Failed`. When anomalies exist and printing succeeds, it returns `args::FAILED`; the printed report always contains an `anomalies` array and an empty `diagnosis` array.
- The sequence type `Seq` stores a sign flag and decimal digits without leading zeros, and compares negative numbers below non-negative numbers, by digit length and then lexicographically within each sign class. Its `next` implementation increments non-negative values and moves negative values toward zero.

## Connections

- `rust/gsd/src/workbook_table.rs` depends only on the data it declares; it imports nothing.
- `rust/gsd/src/workflow_forensics.rs` depends on `std` collections, filesystem, path, process, and synchronization types, on `regex::Regex`, and on crate modules `args`, `files`, `pyint`, `pyjson`, `pyread`, and `pytext`.
- Filesystem access in the shown code goes through `files::{is_dir, is_file, join, pure, sorted_names}` and `std::fs::read`; JSON handling goes through `pyread::read_json` and `pyjson::{dumps, Loaded, Value}`; number handling goes through `pyint::{number, add, Number}`.

## Review notes

- When changing `rust/gsd/src/workbook_table.rs`, check that any added or renamed entry also appears exactly once in `PRIORITY`, that pattern order and weights within each entry are deliberate, and that `fallback` remains patternless unless its role changes.
- When changing pattern spellings or weights, check overlapping entries such as `ci-ship` and `watch-pr`, whose patterns can match similar wording, against the intended priority order.
- When changing `rust/gsd/src/workflow_forensics.rs`, check the boundary between `Stop::Unusable` and `Stop::Failed`, especially for missing roots, missing events files, unreadable paths, malformed event payloads, overlong phase numbers, and excessively wide event gaps.
- Check Unicode and ordering behaviour after any change to `points`, `upper`, `stem_kind`, or `Anomaly`, because anomaly sort order and artifact matching are defined over code-point vectors and uppercased names.
- Check phase-name parsing after any change to `phase_of`, `mentioned`, or `referenced`, including names with trailing newlines, `Phase N` mentions, and `phases/N` references terminated by `-`, `_`, `/`, newline, or end of text.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/workbook_table.rs`
- `rust/gsd/src/workflow_forensics.rs`
