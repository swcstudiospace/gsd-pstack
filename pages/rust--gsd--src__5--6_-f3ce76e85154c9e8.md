<!-- openwiki:v1 {"module":"rust/gsd/src (5/6)","sourcesHash":"edfce43d7db96d9dd6bbf05371a2afeef4417991794d76089646821d63bccbe0","sourceSha":"a8fc9968a66b37bdb8dbf825ac3a51d3e9d06652","sources":["rust/gsd/src/superpowers.rs","rust/gsd/src/sync_ledger.rs","rust/gsd/src/thread_store.rs","rust/gsd/src/tool_registry.rs","rust/gsd/src/verification_map_check.rs","rust/gsd/src/work_digest.rs","rust/gsd/src/workbook_select.rs","rust/gsd/src/workbook_sync.rs"]} -->
# rust/gsd/src (5/6)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements several `gsd` subcommands and shared loaders for overlays, registries, ledgers, thread records, skill files, work events, and workbook routing.

## Interface

- `rust/gsd/src/superpowers.rs` exports `Overlay::skills_for` and `load(repo)`, returning an optional overlay plus warnings or a `tool_registry::Refusal`. `skills_for` returns attached skills followed by `always` skills, filtered to skills retained by `load` and deduplicated in that order.
- `rust/gsd/src/tool_registry.rs` exports `Tool`, `Refusal`, `load(path)`, and helpers `is_kebab`, `field`, `text`, `list`, and `integer` used by `rust/gsd/src/superpowers.rs`.
- `rust/gsd/src/sync_ledger.rs`, `rust/gsd/src/thread_store.rs`, `rust/gsd/src/verification_map_check.rs`, `rust/gsd/src/work_digest.rs`, `rust/gsd/src/workbook_select.rs`, and `rust/gsd/src/workbook_sync.rs` each export `run(arguments) -> ExitCode`.
- `rust/gsd/src/workbook_select.rs` also exports `select(text) -> Selection`. `rust/gsd/src/workbook_sync.rs` calls it when routing a workbook, and reads registry JSON itself rather than calling `tool_registry::load`.

## Contracts

- `rust/gsd/src/superpowers.rs` validates the overlay at `omp-plugin/registry/superpowers.json`: `schema_version` must equal integer `1` or float `1.0` within tolerance, `enabled` must be boolean, `pack` must be kebab-case, `precedence` and `flow` must be non-empty, `excluded` must map to non-empty reasons, `skills` must be a non-empty object, skill names must be kebab-case and not excluded, `audience` must be `worker` or `orchestrator`, `iron_law` must be null or one line, `directives` must be 1–6 one-line strings of at most 300 chars, and skill references in `always`, `attach`, and `flow.skills` must be known, non-empty, and duplicate-free, with `always`/`attach` restricted to worker skills. Missing overlay file, disabled state, or disabled-by-environment (`GSD_POTETO_SUPERPOWERS` in `0/off/false/no`, case-insensitive after stripping) yields no overlay; a missing pack directory yields no overlay with one warning; missing `SKILL.md` files drop those skills with warnings.
- `rust/gsd/src/tool_registry.rs` validates registry shape through its `Rule` schema, then checks duplicate tool names, duplicate `suite_entry` claims, duplicate playbooks, verification-leg presence, coverage/`ww_task` consistency, `state_dir == .gsd/<​name>`, cue pattern allocation and family/weight membership, unused cue families, and `entry_point.ref` not starting with `#`. Validation failures are collected and returned as `Refusal::Said`; an uncompilable cue pattern or excessive JSON depth returns `Refusal::Broken`.
- `rust/gsd/src/sync_ledger.rs` requires `--root` and a subcommand; `plan` and `apply` require `--items`. Items must be a list or an object with `items`, each exactly `{key, payload}`, with a three-part colon-separated slug key, object payload, and no duplicate keys; payload hash is SHA-256 of canonical JSON. Ledger lines under `.gsd/_sync/ledger.jsonl` must end with newline if non-empty and parse as `intent`, `confirm`, or `abandon` records, otherwise the command reports `ledger_corrupt`. Folding sets pending on intent, confirms hash and remote id on confirm, and clears pending on abandon. `plan` classifies each item as `create`, `reconcile`, `noop`, or `update`. Non-live `apply` returns a dry-run report; live `apply` returns refused/degraded reports or a usage error, and never performs the live write in this code.
- `rust/gsd/src/thread_store.rs` scans `.planning/threads` for `.md` files case-insensitively, parses leading `---` frontmatter, requires `slug` equal to the filename stem and `status` in `open`, `in_progress`, or `resolved`, and reports dangling `.planning/threads/*.md` references found in bodies. Records with any finding are excluded from the sound list.
- `rust/gsd/src/verification_map_check.rs` finds files named `skill.md` case-insensitively under `--root`, treats unreadable or non-UTF-8 files as empty, and marks each entry for trigger, evidence rule, and done check using frontmatter `description`, phrase lists, heading text, and an evidence-label pattern.
- `rust/gsd/src/work_digest.rs` accepts an events file or runs `git log --no-merges` with a 60s capture timeout. Events require non-empty `sha` and `subject`, a valid date as `YYYY-MM-DD`-shaped string or epoch seconds, string `files` if present, and duplicate shas are dropped. Empty ranges and unavailable git produce findings rather than an empty success report.
- `rust/gsd/src/workbook_select.rs` scores entries from `workbook_table` over the first 4096 characters for cues, with entry names searched in the whole text. An explicit entry name wins; otherwise top score below 2 selects `fallback`, a tie at or above 2 yields no entry with mode `ambiguous`, and a unique winner yields mode `autonomous`.
- `rust/gsd/src/workbook_sync.rs` validates phase as 1–6 ASCII digits, workbook name as slug or `none`, refuses symlinked planning/phase/`CONTEXT.md` paths, rejects ambiguous phase directories and oversized `CONTEXT.md`, and replaces or appends only the marked workbook block via atomic write, preserving file mode.

## Connections

These files depend on sibling crate modules `argparse`, `args`, `files`, `pyjson`, `pyread`, `pytext`, and, where shown, `pyint`, `pyregex`, `pytime`, `process`, `roadmap`, and `workbook_table`. External crates shown are `regex`, `sha2`, and Unix-specific `std::os::unix` APIs. Most string handling represents Python-style text as `Vec<​u32>` code points.

## Review notes

Check changes for preservation of Python-compatible string, number, date, JSON-decoding, and sorting behaviour, especially `Vec<​u32>` text, lone-surrogate handling, stable sorts, and BTree ordering. Verify exit-code mapping separately for usage, refused, broken, degraded, and findings paths. Check validation order and early returns in `rust/gsd/src/tool_registry.rs` and `rust/gsd/src/superpowers.rs`, since some checks stop before later ones run. For filesystem changes, compare symlink, missing-path, and unreadable-path handling per file, because the modules differ. For `rust/gsd/src/workbook_sync.rs`, confirm writes remain limited to the target `CONTEXT.md` block replacement shown in the source.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/superpowers.rs`
- `rust/gsd/src/sync_ledger.rs`
- `rust/gsd/src/thread_store.rs`
- `rust/gsd/src/tool_registry.rs`
- `rust/gsd/src/verification_map_check.rs`
- `rust/gsd/src/work_digest.rs`
- `rust/gsd/src/workbook_select.rs`
- `rust/gsd/src/workbook_sync.rs`
