<!-- openwiki:v1 {"module":"rust/gsd/src (6/6)","sourcesHash":"d2f9ae6a237381fcecf85ff40f2a35ab8aac88f7fc3a0aea94d81207091fd675","sourceSha":"3272e97df103c9e6509f45168f1078a2166f213a","sources":["rust/gsd/src/workbook_select.rs","rust/gsd/src/workbook_sync.rs","rust/gsd/src/workbook_table.rs","rust/gsd/src/workflow_forensics.rs","rust/gsd/src/workflow_stack.rs"]} -->
# rust/gsd/src (6/6)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part routes task text to suite entries, writes the selected workbook into a phase `CONTEXT.md`, and reports anomalies in planning trees, event sequences, and workflow-stack circuit breakers.

## Interface

- `rust/gsd/src/workbook_table.rs` exports crate-locally `Entry`, `ENTRIES`, and `PRIORITY`. Each entry has `name`, `workbook`, `done_check`, and weighted `(pattern, weight)` cues; `fallback` has no patterns.
- `rust/gsd/src/workbook_select.rs` exports `run(arguments)` and crate-locally `select(text) -> Selection`, with `entry`, `mode`, `scores`, and `candidates`. `rust/gsd/src/workbook_sync.rs` calls `select` when routing.
- `rust/gsd/src/workbook_sync.rs`, `rust/gsd/src/workflow_forensics.rs`, and `rust/gsd/src/workflow_stack.rs` each export `run(arguments) -> ExitCode`. `workflow_stack` dispatches `validate`, `list`, `plan`, `check`, `record`, and `state`.

## Contracts

- In `rust/gsd/src/workbook_select.rs`, an explicit bare entry name anywhere in the text wins (`explicit`). Otherwise scores sum cue weights over the cue head plus `5` for a present own-name; score `<​2` yields `fallback`, a top tie at or above `2` yields `entry: None` and `mode: ambiguous`, else `autonomous`. Ranking is stable, so ties retain `PRIORITY` order. `cue_head` truncates at `4096` chars without splitting a word, except that a cue equal to the name pattern and all name searches use the full text. Mutually exclusive `task`/`--shape`/`--explain` inputs and any `--log` are usage errors; `--shape` must name an entry. Exit is failure when the picked entry is `fallback` or `--explain` picks none/`fallback`.
- In `rust/gsd/src/workbook_sync.rs`, phase must be 1–6 ASCII digits, workbook must be `none` or match the slug check in code, and root must be a directory. It refuses symlinked planning/phase/`CONTEXT.md` paths, non-regular or over-`8 MiB` `CONTEXT.md`, ambiguous phase directories, and missing phase directories. It replaces only a trailing well-formed marked block or appends one, writes atomically preserving mode, and returns code `3` when the choice is degraded, otherwise `0` after successful printing.
- In `rust/gsd/src/workflow_forensics.rs`, output anomalies are sorted by `(code, path, detail)` and `diagnosis` is always empty. Codes emitted are `stale_state`, `plan_without_summary`, `orphan_artifact`, and `event_gap`. Malformed event payloads map to usage failure; unreadable paths, overlong phase numbers, excessive JSON depth, and gaps wider than `2^32` map to the failure exit.
- In `rust/gsd/src/workflow_stack.rs`, stack and breaker-state schemas reject unknown keys and out-of-range fields. `record` is the only writing subcommand shown; it refuses non-kebab or overlong stack ids, breaker paths escaping the state directory, and symlinked breaker files, revalidates state before writing, and returns `3` when the breaker does not admit the run.

## Connections

- `rust/gsd/src/workbook_select.rs` depends on `crate::args`, `crate::pytext`, `crate::workbook_table`, and `regex::bytes`.
- `rust/gsd/src/workbook_sync.rs` depends on `crate::argparse`, `args`, `files`, `pyjson`, `pyread`, `pytext`, `roadmap`, and `workbook_select`.
- `rust/gsd/src/workflow_forensics.rs` depends on `crate::args`, `files`, `pyint`, `pyjson`, `pyread`, and `pytext`.
- `rust/gsd/src/workflow_stack.rs` depends on `crate::argparse`, `args`, `files`, `pyint`, `pyjson`, `pyread`, `pytext`, `pytime`, `superpowers`, and `tool_registry`.

## Review notes

- Check changes to `ENTRIES`, pattern weights, or `PRIORITY` against routing outcomes for explicit names, ties, fallback, and truncated text; embedded tests assert `ENTRIES.len() == PRIORITY.len()`, ASCII patterns without `_`, and lookahead stripping in `plain`.
- Check `stand_in` changes against non-ASCII letters, spaces, and word characters, since it defines the byte text both cue and name matching see.
- For `rust/gsd/src/workbook_sync.rs`, verify block replacement stays idempotent for trailing whitespace variants, markers inside body text are not treated as the trailing block, and symlink, size, phase-ambiguity, registry-degraded, and unknown-workbook paths still produce the recorded issue or refusal rather than a write.
- For `rust/gsd/src/workflow_forensics.rs`, test phase-directory names with trailing newlines, `STATE.md` references in any-script digits, duplicate and missing event sequences including negative and very large integers.
- For `rust/gsd/src/workflow_stack.rs`, test timestamp shape versus validity, cooldown overflow past year 9999, breaker transitions on pass, fail, probe, and threshold, and that state is written only under the lock taken in `record`.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/workbook_select.rs`
- `rust/gsd/src/workbook_sync.rs`
- `rust/gsd/src/workbook_table.rs`
- `rust/gsd/src/workflow_forensics.rs`
- `rust/gsd/src/workflow_stack.rs`
