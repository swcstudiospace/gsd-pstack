<!-- openwiki:v1 {"module":"rust/gsd/src (5/5)","sourcesHash":"faa5f21676c0c79465bfd4ebaf8738e149e6e246be331cf169805210bdbaa6ea","sourceSha":"afd99a9a55ed0d0627a7d34eb204c112d888ac72","sources":["rust/gsd/src/work_digest.rs","rust/gsd/src/workbook_select.rs","rust/gsd/src/workbook_sync.rs","rust/gsd/src/workbook_table.rs","rust/gsd/src/workflow_forensics.rs"]} -->
# rust/gsd/src (5/5)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `rust/gsd/src` ports Python work-digest, suite-routing, workbook-sync, and workflow-forensics behaviour, plus the static routing table they share.

## Interface

- `rust/gsd/src/work_digest.rs`: `pub fn run(arguments: &[&[u8]]) -> ExitCode` implements `gsd work-digest [--events-file FILE] [--root ROOT]`; `--self-test` is rejected as a usage error. No caller is shown in the given source.
- `rust/gsd/src/workbook_select.rs`: `pub fn run` implements `gsd workbook-select (TASK... | --shape KEY | --explain TEXT) [--json]`; `pub(crate) fn select(text: &​str) -> Selection` and `pub(crate) struct Selection` (`entry`, `mode`, `scores`, `candidates`) are called by `rust/gsd/src/workbook_sync.rs`.
- `rust/gsd/src/workbook_table.rs`: `pub(crate) const ENTRIES: &[Entry]`, `pub(crate) const PRIORITY: &[&​str]`, and `pub(crate) struct Entry` with `name`, `workbook`, `done_check`, and weighted `patterns`; consumed by `rust/gsd/src/workbook_select.rs`.
- `rust/gsd/src/workbook_sync.rs`: `pub fn run` implements `gsd workbook-sync --root DIR --phase N [--workbook NAME] [--prompt TEXT] [--registry FILE]`; `--self-test` is rejected.
- `rust/gsd/src/workflow_forensics.rs`: `pub fn run` implements `gsd workflow-forensics [--root ROOT] [--events-file FILE]`.

## Contracts

- `rust/gsd/src/work_digest.rs` prints sorted JSON with `by_day`, `changed_files`, `completed`, `findings`, and `source`. Events are sorted by `(date, sha, subject)`, de-duplicated by `sha` in `parse_events`, files are de-duplicated per event, and `./`-prefixed or empty file entries are dropped. Dates accept `YYYY-MM-DD` strings (optionally followed by `T` or space), integer epoch seconds, or float epoch seconds; invalid shapes, months, days, leap years, year `0`, years outside `1..=9999`, NaN, and out-of-`time_t` values are errors. Exit `0` only for a clean non-empty digest; empty range or unavailable `git log` yields a finding and exit `1`; malformed events or a bad `--root` yields exit `2`; unreadable or too-deep events yield exit `1`.
- `rust/gsd/src/workbook_select.rs` scores entries from `rust/gsd/src/workbook_table.rs`: a bare entry name in the text adds `5` and wins as `explicit`; otherwise cues are read from at most the first `4096` characters (a cut word is excluded whole), top score below `2` routes to `fallback`, a tied top score at or above `2` is `ambiguous` with `entry: None`, and a unique winner is `autonomous`. `--shape`, `--explain`, and positional task text are mutually exclusive; one is required; `--log` is a usage error. Exit is `0` only when the printed entry is not `fallback`.
- `rust/gsd/src/workbook_sync.rs` requires `--root` and `--phase`; phase must be 1–6 ASCII digits parsing to `u64`, and `--workbook` must be `none` or match the slug check. It refuses symlinked `.planning`, `phases`, phase directory, or `CONTEXT.md`, a non-regular or over-`8 MiB` `CONTEXT.md`, ambiguous or missing phase directories, and registry or routing failures degrade to `chosen: none` with exit `3` rather than failing. Only the trailing `` … `` block is replaced, or appended; writes are atomic and preserve mode, and unchanged content reports `written: false`. Exit `1` is a missing phase directory, `2` usage or refused path, `3` degraded.
- `rust/gsd/src/workflow_forensics.rs` emits `{anomalies, diagnosis: []}` sorted by `(code, path, detail)`. Codes are `stale_state`, `plan_without_summary`, `orphan_artifact`, and `event_gap`. Exit `0` when no anomalies, `1` when any are listed or on traceback-class failures (unreadable tree entries, over-long phase numbers, too-deep JSON, a gap wider than `4294967296`), and `2` for usage errors, a missing root or events file, or a malformed events payload. Event `seq`/`id` must be an integer JSON value; duplicates and each missing integer in range become separate `event_gap` anomalies.

## Connections

- Shared crate internals: `crate::args` and `crate::argparse` for parsing and exit codes, `crate::files` for path handling and atomic write, `crate::pyjson`/`crate::pyread`/`crate::pytext`/`crate::pyint` for Python-compatible JSON, text, and integer behaviour, `crate::process::capture` for the timed `git log` call in `rust/gsd/src/work_digest.rs`, and `crate::roadmap` for phase-directory digits in `rust/gsd/src/workbook_sync.rs`.
- `rust/gsd/src/workbook_select.rs` depends on the `regex` bytes engine and on `rust/gsd/src/workbook_table.rs`; `rust/gsd/src/workbook_sync.rs` depends on `regex`, `crate::workbook_select::select`, the plugin directory (`registry/tools.json`, `docs/workbook-routing.md`), and the `.planning/phases/*/CONTEXT.md` tree.
- `rust/gsd/src/workflow_forensics.rs` reads `ROOT/.planning/ROADMAP.md`, `STATE.md`, and phase directories, plus an optional JSON events file; it writes nothing.

## Review notes

- Check changes to `rust/gsd/src/workbook_table.rs` against `ENTRIES`/`PRIORITY` length and name equality, no control characters in `name`/`workbook`/`done_check`, and patterns remaining ASCII without `_` or leftover `(?=` after `plain()` in `rust/gsd/src/workbook_select.rs`.
- Check date and epoch edge cases in `rust/gsd/src/work_digest.rs` (leap day, year bounds, float rounding, non-ASCII digits) and sequence arithmetic in `rust/gsd/src/workflow_forensics.rs` (negative, huge, duplicate, and too-wide gaps).
- Check any change to block detection, symlink refusal, or registry parsing in `rust/gsd/src/workbook_sync.rs` for writes outside the marked block or silent success on degraded choices.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/work_digest.rs`
- `rust/gsd/src/workbook_select.rs`
- `rust/gsd/src/workbook_sync.rs`
- `rust/gsd/src/workbook_table.rs`
- `rust/gsd/src/workflow_forensics.rs`
