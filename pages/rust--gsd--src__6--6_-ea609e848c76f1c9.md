<!-- openwiki:v1 {"module":"rust/gsd/src (6/6)","sourcesHash":"b49f3e0ef604de46fb4282ee48ad3c8d2f56c90733e5a1ec3ac80bde30c8f9ed","sourceSha":"a8fc9968a66b37bdb8dbf825ac3a51d3e9d06652","sources":["rust/gsd/src/workbook_table.rs","rust/gsd/src/workflow_forensics.rs","rust/gsd/src/workflow_stack.rs"]} -->
# rust/gsd/src (6/6)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `rust/gsd/src` holds the static routing table for suite workbooks and implements the read-only `workflow-forensics` checker and the `workflow-stack` validator and circuit-breaker commands.

## Interface

- `rust/gsd/src/workbook_table.rs` exports crate-internal `Entry` (`name`, `workbook`, `done_check`, `patterns` as `(&​str, u32)` pairs), the `ENTRIES` table, and `PRIORITY`, a tie-break order of entry names ending in `fallback`.
- `rust/gsd/src/workflow_forensics.rs` exports `run(arguments: &[&[u8]]) -> ExitCode`, accepting `--root` and `--events-file` with `--self-test` listed as Python-only in its argument spec.
- `rust/gsd/src/workflow_stack.rs` exports `run(arguments: &[&[u8]]) -> ExitCode`, dispatching `--repo` plus subcommands `validate`, `list`, `plan`, `check`, `record`, and `state`, each with `--stacks`, `--registry`, `--stack`, `--now`, `--state-dir`, or `--results` as applicable. No callers of these names are shown in the given sources.

## Contracts

- In `rust/gsd/src/workbook_table.rs`, `ENTRIES` preserves a fixed spell order of names; `fallback` has an empty `patterns` slice, and every other entry has at least one weighted pattern.
- In `rust/gsd/src/workflow_forensics.rs`, `run` returns success only when no anomaly is printed, exit 1 when anomalies are listed or a `Stop::Failed` path occurs, and the usage code for `Stop::Unusable` such as a missing root, missing events file, or malformed events payload. Anomalies are sorted by `code`, `path`, then `detail` via derived ordering on `Anomaly`, and emitted as JSON with an always-empty `diagnosis` array. Sequence gaps enumerate every missing `seq`, duplicates are reported once per duplicate, and a gap wider than `4294967296` aborts as `Failed` instead of enumerating.
- In `rust/gsd/src/workflow_stack.rs`, `check` returns exit 3 and `allowed: false` while a breaker is open before its retry time, and `record` returns the same code without writing when admission is refused. `record` rejects results whose steps are out of order, name the wrong tool, have a false `ok` before the last step, or end all-true but incomplete.

## Connections

- `rust/gsd/src/workflow_forensics.rs` depends on `crate::args`, `crate::files`, `crate::pyint`, `crate::pyjson`, `crate::pyread`, and `crate::pytext`, plus `regex` for the `ROADMAP_PHASE` pattern.
- `rust/gsd/src/workflow_stack.rs` depends on `crate::argparse`, `crate::args`, `crate::files`, `crate::pyint`, `crate::pyjson`, `crate::pyread`, `crate::pytext`, `crate::pytime`, `crate::superpowers`, and `crate::tool_registry`.
- `rust/gsd/src/workbook_table.rs` depends on nothing outside its own constants as shown.

## Review notes

- When editing `rust/gsd/src/workbook_table.rs`, check pattern weights and `PRIORITY` together, since a pattern change without a matching priority change alters routing silently; confirm `fallback` stays patternless.
- When editing `rust/gsd/src/workflow_forensics.rs`, check `phase_of`, `mentioned`, and `referenced` against names with trailing newlines and word boundaries, and check `Seq::next` and `too_wide` at sign changes and at the `4294967296` boundary.
- When editing `rust/gsd/src/workflow_stack.rs`, check `breaker_path` symlink and escape handling, `state_errors` before the atomic write in `record`, and `parse_time` against month lengths, hour and second bounds, and the trailing-newline case tested in its unit tests.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/workbook_table.rs`
- `rust/gsd/src/workflow_forensics.rs`
- `rust/gsd/src/workflow_stack.rs`
