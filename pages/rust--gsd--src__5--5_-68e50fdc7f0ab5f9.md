<!-- openwiki:v1 {"module":"rust/gsd/src (5/5)","sourcesHash":"5a4a3fd506e41c3e5067900584bac9b50fca9d249d0830d71bc94bb767ee7f14","sourceSha":"b96794cfda7427e828b719e2ffd002e8a4e0b4a1","sources":["rust/gsd/src/workbook_sync.rs","rust/gsd/src/workbook_table.rs","rust/gsd/src/workflow_forensics.rs"]} -->
# rust/gsd/src (5/5)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements the `gsd workbook-sync` and `gsd workflow-forensics` commands and the static suite-routing table used to choose workbooks.

## Interface

- `rust/gsd/src/workbook_sync.rs` exports `pub fn run(arguments: &[&[u8]]) -> ExitCode`, implementing `gsd workbook-sync --root DIR --phase N [--workbook NAME] [--prompt TEXT] [--registry FILE]`; `--self-test` is rejected as a usage error, and on success it prints a JSON report with `chosen`, `stage_reached`, `reason`, `eliminated`, `issues`, `context`, `degraded`, `phase`, and `written`.
- `rust/gsd/src/workflow_forensics.rs` exports the same `run` signature, implementing `gsd workflow-forensics [--root ROOT] [--events-file FILE]` with `--root` defaulting to `.`, and prints `{"anomalies": [...], "diagnosis": []}` where each anomaly has `code`, `detail`, and `path`.
- `rust/gsd/src/workbook_table.rs` exports nothing publicly; it provides `pub(crate)` `Entry { name, workbook, done_check, patterns }`, the ordered `ENTRIES` table of regex cue patterns with `u32` weights, and the `PRIORITY` name list described in code as the tie-breaking order.
- No caller of either `run` function is visible in the given source.

## Contracts

- In `rust/gsd/src/workbook_sync.rs`, `--phase` must be 1–6 ASCII digits (one trailing `\n` stripped) and `--workbook` must be `none` or match the slug check, otherwise exit code `args::USAGE`; a missing phase directory yields `args::FAILED`, a degraded `Choice` yields exit 3, and success or unchanged yields 0. `locate` refuses symlinked `.planning`, `phases`, phase directory, or `CONTEXT.md`, refuses a non-regular `CONTEXT.md`, errors when more than one directory matches the phase number, and matches directory digits via `roadmap::directory_digits` plus a checked multi-script digit conversion. `read_context` rejects files over `MAX_CONTEXT_BYTES` (8 MiB) and treats a missing file as empty. `write_atomic` returns `written: false` when bytes are identical and otherwise writes via `files::atomic_write`, preserving the existing mode masked to `0o7777` or defaulting to `0o644`. `apply_block` replaces only a trailing block found by `find_block` — text ending with the end marker after Python-style trailing-whitespace trimming, with the last begin marker at a line start and no end marker inside — otherwise it appends the block with blank-line separation, making re-runs idempotent. Report and block text pass through `clean`, which collapses whitespace and rewrites `` so values cannot open or close a comment.
- Routing in `rust/gsd/src/workbook_sync.rs` caps router input at `ROUTE_TEXT_LIMIT` (20,000 chars, invalid UTF-8 becoming replacement characters), excludes the existing block from the routed text when no `--prompt` is given, and maps registry failures to degraded choices (exit 3) except a too-deep registry, which is a hard failure; ambiguous or fallback selections produce `chosen: "none"` at stage `fallback` without the degraded flag. Named workbooks must appear in `known_workbooks`, built from registry playbook path stems and `playbooks/<​slug>.md` matches in `docs/workbook-routing.md`.
- In `rust/gsd/src/workflow_forensics.rs`, anomaly codes are `stale_state`, `orphan_artifact`, `plan_without_summary`, and `event_gap`; output is sorted by `(code, path, detail)` and the exit code is 0 with no anomalies, 1 when any are listed, and 2 (`args::USAGE`) for usage errors or malformed events payloads, while unreadable paths, over-long phase numbers, too-deep JSON, and gaps wider than 2^32 missing events are `args::FAILED`. Events must be a list or `{events: [...]}`, each an object carrying an integer `seq` or `id`; sequence arithmetic is string-based so integers of any size are handled.

## Connections

- `rust/gsd/src/workbook_sync.rs` depends on `crate::argparse`, `crate::args`, `crate::files`, `crate::pyjson`, `crate::pyread`, `crate::pytext`, `crate::roadmap`, and `crate::workbook_select`, plus `regex`; it reads `<​root>/.planning/phases/<​dir>/CONTEXT.md`, a registry defaulting to `registry/tools.json` under `files::plugin_dir()`, and `docs/workbook-routing.md` under the same plugin directory.
- `rust/gsd/src/workflow_forensics.rs` depends on `crate::args`, `crate::files`, `crate::pyint`, `crate::pyjson`, `crate::pyread`, and `crate::pytext`, plus `regex`; it reads `<​root>/.planning/` (`STATE.md`, `ROADMAP.md`, phase directories) and the optional events file, and writes nothing.
- `rust/gsd/src/workbook_table.rs` depends on nothing; within the given source, `workbook_select::select` is called by `rust/gsd/src/workbook_sync.rs` but its use of `ENTRIES` is not shown.

## Review notes

- Check exit-code mapping on any new failure path, since `Failed`, degraded choices, and print failures select codes differently in `rust/gsd/src/workbook_sync.rs`, and `Stop::Unusable` versus `Stop::Failed` do so in `rust/gsd/src/workflow_forensics.rs`.
- Check that block edits preserve all bytes outside the trailing block and stay idempotent, including whitespace variants covered by the embedded tests in `rust/gsd/src/workbook_sync.rs` (`apply_block`, `find_block`, `trimmed_length`, `stem`, `is_number`).
- Check symlink and ambiguity refusals in `locate` when touching path handling, and mode preservation in `write_atomic`.
- Check that `PRIORITY` in `rust/gsd/src/workbook_table.rs` stays consistent with `ENTRIES` names and that pattern spelling, weight, and table order are changed only deliberately.
- Check big-integer and sign handling in `Seq::next`, `Seq::cmp`, and `too_wide`, and phase-name parsing in `phase_of`, `mentioned`, and `referenced`, against the embedded tests in `rust/gsd/src/workflow_forensics.rs`.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/workbook_sync.rs`
- `rust/gsd/src/workbook_table.rs`
- `rust/gsd/src/workflow_forensics.rs`
