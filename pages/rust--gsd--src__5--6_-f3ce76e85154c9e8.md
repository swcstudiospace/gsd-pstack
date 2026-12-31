<!-- openwiki:v1 {"module":"rust/gsd/src (5/6)","sourcesHash":"b4343f34531fc6beedc869471593d349bec86d68ed7080b5e03b5f88389b7f0d","sourceSha":"68d0913474160b075acb7ca403db83e50436c810","sources":["rust/gsd/src/tool_registry.rs","rust/gsd/src/verification_map_check.rs","rust/gsd/src/work_digest.rs","rust/gsd/src/workbook_select.rs","rust/gsd/src/workbook_sync.rs","rust/gsd/src/workbook_table.rs","rust/gsd/src/workflow_forensics.rs"]} -->
# rust/gsd/src (5/6)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module ports Python registry validation and several `gsd` subcommands that route, sync, digest, and audit planning and skill artefacts.

## Interface

- `rust/gsd/src/tool_registry.rs`: `pub(crate) load(path) -> Result<​BTreeMap<​Text,Tool>, Refusal>`, where `Text = Vec<​u32>` and `Tool` exposes `workflow`, `state_dir`, `playbooks`, `artefacts`, `ww_task`; also `pub(crate)` helpers `is_kebab`, `field`, `text`, `list`, `integer`. `Refusal` is `Said(Text)` or `Broken(String)`.
- `rust/gsd/src/verification_map_check.rs`, `rust/gsd/src/work_digest.rs`, `rust/gsd/src/workflow_forensics.rs`: each exports `pub fn run(arguments: &[&[u8]]) -> ExitCode`.
- `rust/gsd/src/workbook_select.rs`: `pub fn run(...) -> ExitCode` and `pub(crate) select(text) -> Selection` with `entry: Option<​&'static str>`, `mode`, `scores`, `candidates`.
- `rust/gsd/src/workbook_sync.rs`: `pub fn run(...) -> ExitCode`; no other public items.
- `rust/gsd/src/workbook_table.rs`: `pub(crate)` `Entry { name, workbook, done_check, patterns }`, `ENTRIES`, and tie-breaking `PRIORITY`. Within the shown sources, `workbook_sync.rs` calls `workbook_select::select`, and `workbook_select.rs` reads `ENTRIES`/`PRIORITY`; callers of `run` and `load` are not shown except tests.

## Contracts

- `tool_registry.rs`: `load` maps unreadable files and decode/JSON errors to `Refusal::Said`, excessive nesting to `Refusal::Broken`, and aggregates all `validate` errors into one `Said` message. Validation enforces the `REGISTRY`/`TOOL` schemas (required keys, type kinds, `kind` in `gsd|swarm|task`, `coverage` and `entry_point.type` choices, filled strings, kebab names allowing one trailing `\n`, positive integers, cue triples `[FILLED, COUNT, NAMED]`, `tools` length ≥1), plus duplicate tool names, unique `suite_entry`, no duplicate playbooks, at least one verification leg, `ww_task`/`coverage` cross-rules, `state_dir == .gsd/<​name>`, `entry_point.ref` not starting with `#`, and cue-namespace rules: version 1, non-empty `governed_by`, non-empty families with only `description`/`weights`, description length 1–200 after stripping, weights unique integers in `2..=5`, every cue family governed and used, weights allowed, and patterns accepted by `pyregex::compiles` or the whole load returns `Broken`.
- `verification_map_check.rs`: requires `--root` naming an existing directory with at least one file whose name lowercases to `skill.md`, otherwise exit 2; unreadable/non-UTF-8 files contribute empty text. Each entry reports `has_trigger` (front-matter `description` or trigger phrases), `has_evidence_rule` (evidence label, heading, or phrases), `has_done_check`; exit 1 if any gap, else 0.
- `work_digest.rs`: with `--events-file` git is not run; events must be objects with non-empty `sha`/`subject` and a parseable date (`YYYY-MM-DD` string checked against month length, or epoch seconds), duplicate `sha` keeps the first, `files` must be strings and `./` prefixes are stripped. Without a file it runs `git log` with a 60s capture; failure yields source `unavailable` and an `empty_range`/`git_log_unavailable` finding. Empty range exits 1, malformed input exits 2, `--self-test` exits 2.
- `workbook_select.rs`: scores only the first 4096 characters for cues (a cut word is excluded whole), entry-name matches search the whole text and add 5; explicit earliest name wins, top score below `THRESHOLD = 2` yields `fallback`, a tied top score at/above threshold yields `entry: None` and `mode: ambiguous`.
- `workbook_sync.rs`: `--phase` must be 1–6 ASCII digits, `--workbook` a slug or `none`. It refuses symlinked planning/phase directories and `CONTEXT.md`, non-regular or >8 MiB `CONTEXT.md`, ambiguous or (exit 1) missing phase directories, and replaces only the trailing ``…`end` block via atomic write preserving mode; exit 3 when degraded (`chosen: none` with an issue), 0 when written or unchanged.
- `workflow_forensics.rs`: emits sorted anomalies with codes `stale_state`, `plan_without_summary`, `orphan_artifact`, `event_gap` (duplicate and each missing `seq`/`id`), always with empty `diagnosis`; exit 1 if any anomaly, 2 for missing root/events file or malformed events payload, and fails at exit 1 when a gap exceeds 2^32 or a phase number exceeds Python's digit limit.

## Connections

All files depend on sibling helpers not shown in full: `args`/`argparse` for parsing and exit codes, `pyjson` (`Loaded`/`Value`, `loads`/`dumps`), `pytext` (decoding, stripping, case and digit rules), `pyread`, `files`, plus `pyint`/`pytime` in `work_digest.rs` and `workflow_forensics.rs`, `pyregex` in `tool_registry.rs`, `process::capture` in `work_digest.rs`, `roadmap` in `workbook_sync.rs`, and the external `regex` crate in `workbook_select.rs`, `workbook_sync.rs`, and `workflow_forensics.rs`. `workbook_table.rs` is data only; its header names `suite_route.py` as the source of spelling and order.

## Review notes

- Check any schema change in `tool_registry.rs` against both the `Rule` tables and the imperative checks in `validate`/`families`; error text is built from quoted registry strings, so ordering and `BTreeMap`/`BTreeSet` iteration affect output.
- In `workbook_select.rs`/`workbook_table.rs`, verify `ENTRIES.len() == PRIORITY.len()`, pattern ASCII/no `_`, `plain()` stripping of lookahead chains, `stand_in` mappings, and that stable sorting preserves `PRIORITY` on ties.
- In `workbook_sync.rs`, re-check `find_block`/`apply_block` idempotence, `clean` comment escaping, symlink and size guards before `write_atomic`, and degraded-versus-refused exit codes.
- In `work_digest.rs` and `workflow_forensics.rs`, test boundary dates, huge integers/`Seq::next`, and Unicode digits/spaces, since several rules intentionally accept non-ASCII digits and whitespace.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/tool_registry.rs`
- `rust/gsd/src/verification_map_check.rs`
- `rust/gsd/src/work_digest.rs`
- `rust/gsd/src/workbook_select.rs`
- `rust/gsd/src/workbook_sync.rs`
- `rust/gsd/src/workbook_table.rs`
- `rust/gsd/src/workflow_forensics.rs`
