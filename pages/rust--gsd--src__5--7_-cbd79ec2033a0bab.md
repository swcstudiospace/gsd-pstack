<!-- openwiki:v1 {"module":"rust/gsd/src (5/7)","sourcesHash":"97911712d4cce806d9c01eba1a4eaaf137c032a2652fdb892635798251413a06","sourceSha":"f43d942d9bfc840e8ab3a35be7521d3c420f9fed","sources":["rust/gsd/src/pytext.rs","rust/gsd/src/pytime.rs","rust/gsd/src/ralph_milestone.rs","rust/gsd/src/review_gate.rs","rust/gsd/src/roadmap.rs","rust/gsd/src/superpowers.rs","rust/gsd/src/sync_ledger.rs","rust/gsd/src/thread_store.rs","rust/gsd/src/tool_registry.rs","rust/gsd/src/verification_map_check.rs"]} -->
# rust/gsd/src (5/7)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides Python-compatible text, date, and planning-data primitives plus Rust ports of `gsd` subcommands that read or advance on-disk planning state.

## Interface

- `rust/gsd/src/pytext.rs`: `decode` is `pub`; `upper`, `lower`, `digit`, `is_word`, `is_decimal`, `newer_case`, `is_space`, `strip`, `strip_points`, `encode`, `lines`, `from_stdin`, `forgiving_locale`, `universal_newlines`, `is_slug`, and the `space!`/`start!`/`end!` macros are `pub(crate)`.
- `rust/gsd/src/pytime.rs`: `pub(crate)` `civil`, `days`, and `month_length`.
- `rust/gsd/src/roadmap.rs`: `pub(crate)` `phase`, `heading`, `heading_phase`, `item`, `checkbox`, `named_phase`, `directory_digits`, `planning`, `parse`, `phase_directories`, `split_name`, `plan_names`, `summary_name`, and re-exported `Number`/`number`/`printed` from `pyint`.
- `rust/gsd/src/tool_registry.rs`: `pub(crate)` `Tool`, `Refusal`, `load`, `is_kebab`, `field`, `text`, `list`, and `integer`; `rust/gsd/src/superpowers.rs` uses its `field`, `list`, `text`, and `is_kebab`, and exposes `pub(crate)` `Overlay`, `Overlay::skills_for`, and `load`.
- `rust/gsd/src/ralph_milestone.rs`, `rust/gsd/src/review_gate.rs`, `rust/gsd/src/sync_ledger.rs`, `rust/gsd/src/thread_store.rs`, and `rust/gsd/src/verification_map_check.rs` each expose `pub fn run(arguments: &[&[u8]]) -> ExitCode`; no caller of `run` is shown in the given sources. Within them, `review_gate` calls `pytext` helpers and `core_contract`, `ralph_milestone` calls `pyjson`, `pyint`, `pyread`, `files`, and `pytext`, and the other commands call `files`, `pyjson`, and `pyread`.

## Contracts

- `pytext::decode` maps each invalid UTF-8 byte to `0xDC00 + byte`; `encode` returns `None` for a surrogate outside `0xDC80..=0xDCFF` and for any point that is not a `char`. `pytime::civil` and `days` are inverses in the tests over sampled days.
- `ralph_milestone` requires state keys `milestone_id`, `goal`, `plan_hash`, `units`, `pointer`, and `iteration`; missing or unreadable state yields exit 2, `BLOCKED` yields 3, and `COMPLETE` yields 4. `init` rejects blank `milestone_id`/`goal` and limits below 1, and rejects integers longer than the `pyint` digit limit via `within_limit`.
- `review_gate` scores 10 checklist items; any unticked named item, missing item, or non-green/non-single-head check evidence caps the score at 4. A `--live-pr` failure still prints the offline result and returns 3; `GSD_SUBSTRATE_DIFF_RISK` with `--live-pr` is refused.
- `sync_ledger` validates item keys as three colon-separated slugs, rejects duplicate keys and payloads that are not objects, and treats a ledger not ending in `\n`, an undecodable line, or a malformed record as corrupt. `status` returns 1 when pending intents or non-`noop` actions exist; live apply without a client returns 3.
- `thread_store` reports findings for unreadable records, bad frontmatter, missing or mismatched `slug`, invalid `status`, and dangling `.planning/threads/*.md` references; a missing or unreadable threads folder is a usage failure.
- `verification_map_check` returns a usage failure when `--root` is absent, not a directory, or contains no `SKILL.md`; gaps in trigger, evidence, or done-check phrases make the exit failure.
- `tool_registry::load` and `superpowers::load` return `Refusal::Said` for validation errors and `Refusal::Broken` for excessive JSON nesting; `superpowers` returns no overlay when the file is absent, disabled, or the pack directory is absent.

## Connections

All files depend on the Rust standard library; `pytext.rs` and `review_gate.rs` depend on `regex`, `ralph_milestone.rs` and `sync_ledger.rs` on `sha2`, and the command modules on sibling `crate` modules `argparse`, `args`, `files`, `pyint`, `pyjson`, `pyread`, and `pytext`. `review_gate` additionally depends on `core_contract` and `process::capture` and shells out to `gh` with a 30-second timeout. `tool_registry` depends on `pyregex`; `superpowers` depends on `tool_registry`.

## Review notes

Check changes to `pytext` against Python semantics for surrogateescape, Unicode case mappings beyond Python 3.11/3.12 in `NEWER_CASE`, locale handling in `forgiving_locale`, and ordering of `Vec<​u32>` code points. Check `directory_digits`, `is_slug`, `is_kebab`, and `valid_key` for the trailing-newline and surrogate cases their code handles explicitly. In `ralph_milestone`, verify pointer, iteration, stall, and cap transitions together, since `step` increments `stall` before testing the limit and `complete` resets it. In `review_gate` and `sync_ledger`, verify redaction, `headSha` handling, and degraded/refused paths still print the offline report.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/pytext.rs`
- `rust/gsd/src/pytime.rs`
- `rust/gsd/src/ralph_milestone.rs`
- `rust/gsd/src/review_gate.rs`
- `rust/gsd/src/roadmap.rs`
- `rust/gsd/src/superpowers.rs`
- `rust/gsd/src/sync_ledger.rs`
- `rust/gsd/src/thread_store.rs`
- `rust/gsd/src/tool_registry.rs`
- `rust/gsd/src/verification_map_check.rs`
