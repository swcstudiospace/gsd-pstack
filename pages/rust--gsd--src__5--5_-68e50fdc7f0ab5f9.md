<!-- openwiki:v1 {"module":"rust/gsd/src (5/5)","sourcesHash":"cd38d422d1023e05e3679cf2d296c92b004a0a9cef4aabca04b2792169bb76ac","sourceSha":"d9fe7ce56eb42c0ecfdd675c67bd7fc89fae4559","sources":["rust/gsd/src/workbook_select.rs","rust/gsd/src/workbook_sync.rs","rust/gsd/src/workbook_table.rs","rust/gsd/src/workflow_forensics.rs"]} -->
# rust/gsd/src (5/5)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `rust/gsd/src` routes task text to suite workbooks, writes the chosen workbook into a phase file, and reports anomalies in planning trees and event files.

## Interface

`rust/gsd/src/workbook_table.rs` exports `Entry`, `ENTRIES`, and `PRIORITY` as `pub(crate)`; each `Entry` holds `name`, `workbook`, `done_check`, and weighted `patterns`.

`rust/gsd/src/workbook_select.rs` exports `run(arguments: &[&[u8]]) -> ExitCode` for `gsd workbook-select`, and `pub(crate) select(text) -> Selection` with `entry`, `mode`, `scores`, and `candidates`. `rust/gsd/src/workbook_sync.rs` calls `select` from its internal `route`; no other given file calls `run`.

`rust/gsd/src/workbook_sync.rs` exports only `run` for `gsd workbook-sync --root DIR --phase N [--workbook NAME] [--prompt TEXT] [--registry FILE]`, printing a JSON report object.

`rust/gsd/src/workflow_forensics.rs` exports only `run` for `gsd workflow-forensics [--root ROOT] [--events-file FILE]`, printing `{"anomalies": [...], "diagnosis": []}`.

## Contracts

In `rust/gsd/src/workbook_select.rs`, `read` scores every `PRIORITY` entry except `fallback`: `NAMED = 5` if the entry's own `\b<​name>\b` pattern matches anywhere, plus each matching pattern's weight. Cue patterns see only `cue_head` — at most `MAX_CUE_CHARS = 4096` characters, dropping a word cut by the bound — except a cue equal to the name pattern, which is checked against the whole text. Sorting is stable by descending score, so ties keep `PRIORITY` order. `select` returns mode `explicit` when any bare entry name appears (earliest occurrence wins), `fallback` with entry `fallback` when the best score is below `THRESHOLD = 2`, `ambiguous` with `entry: None` and tied names in `candidates` when the top score ties at or above threshold, otherwise `autonomous`. `Selection.scores` holds the top three. `run` rejects mutually exclusive task/`--shape`/`--explain` combinations and any `--log` with `args::USAGE`; exit is success only when printing succeeds and an entry other than `fallback` was picked, otherwise `args::FAILED`. Invalid UTF-8 bytes in arguments become `?` via `text_of`.

In `rust/gsd/src/workbook_sync.rs`, `--phase` must be 1–6 ASCII digits after an optional trailing newline; `--workbook` must satisfy `pytext::is_slug` or be `none`. `locate` refuses symlinked `.planning`, `phases`, phase directories, or `CONTEXT.md`, a non-regular `CONTEXT.md`, and ambiguous or missing phase directories. `read_context` refuses files over `MAX_CONTEXT_BYTES` (8 MiB). `apply_block` replaces only a trailing `BEGIN`/`END` block found by `find_block`, or appends it after ensuring a blank line; `write_atomic` preserves mode bits `& 0o7777`, defaults to `0o644`, and reports `written: false` when bytes are unchanged. `clean` collapses whitespace-split tokens and rewrites `` inside block lines. Exit codes are 0 when written or unchanged, 1 for a missing phase directory, 2 for usage or refused paths, and 3 when `Choice.degraded` is set — including an unreadable or malformed registry and an unverified `--workbook` name. A named workbook is accepted only if its stem appears among registry `verification.playbooks` paths or `playbooks/<​slug>.md` captures in `docs/workbook-routing.md`. Routing text is the `--prompt` if non-empty, else the context before its block, truncated to `ROUTE_TEXT_LIMIT = 20000` characters with replacement characters for invalid bytes; modes `explicit` and others map to stages `T1` and `T2`, and an entry with no `/playbooks/` leg falls back.

In `rust/gsd/src/workflow_forensics.rs`, anomaly codes are `stale_state`, `plan_without_summary`, `orphan_artifact`, and `event_gap`, sorted by `(code, path, detail)`. Events must be a list or `{events: [...]}`, each an object with an integer `seq` or `id`; duplicates and each missing sequence number produce one `event_gap`, and a gap wider than `TOO_WIDE = 4294967296` returns `Stop::Failed` instead. `Stop::Unusable` maps to `args::USAGE`; `Stop::Failed` maps to `args::FAILED`. Exit is 0 with no anomalies, 1 when anomalies are listed or a `Failed` stop occurs, and 2 on usage errors.

## Connections

`rust/gsd/src/workbook_select.rs` depends on `regex::bytes`, `crate::args`, `crate::pytext::{is_space, is_word}`, and `crate::workbook_table`. `rust/gsd/src/workbook_sync.rs` depends on `crate::argparse`, `crate::args`, `crate::files`, `crate::pyjson`, `crate::pyread`, `crate::pytext`, `crate::roadmap`, and `crate::workbook_select`, plus `regex` for the routing-doc pattern. `rust/gsd/src/workflow_forensics.rs` depends on `crate::args`, `crate::files`, `crate::pyint`, `crate::pyjson`, `crate::pyread`, and `crate::pytext`. `rust/gsd/src/workbook_table.rs` has no imports.

## Review notes

Check pattern edits in `rust/gsd/src/workbook_table.rs` against the embedded tests: patterns must be ASCII, contain no `_`, and leave no `(?=` after `plain`. Check `PRIORITY` and `ENTRIES` stay the same length and order, since tie-breaking and `--shape` validation rely on both. In `rust/gsd/src/workbook_select.rs`, verify changes to `stand_in`, `cue_head`, `plain`, `THRESHOLD`, or `NAMED` against non-ASCII, cut-word, and far-name cases. In `rust/gsd/src/workbook_sync.rs`, verify symlink refusal, block idempotence, degraded exit 3, and that no file other than the phase `CONTEXT.md` is written. In `rust/gsd/src/workflow_forensics.rs`, verify sequence arithmetic on negative, zero, and very large values, and that anomaly ordering stays stable.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/workbook_select.rs`
- `rust/gsd/src/workbook_sync.rs`
- `rust/gsd/src/workbook_table.rs`
- `rust/gsd/src/workflow_forensics.rs`
