<!-- openwiki:v1 {"module":"rust/gsd/src (5/6)","sourcesHash":"30a2cc04d1e32bed51a0c233e9168cf508694fa31a336b51d16bf7767904aaa9","sourceSha":"3272e97df103c9e6509f45168f1078a2166f213a","sources":["rust/gsd/src/pytext.rs","rust/gsd/src/pytime.rs","rust/gsd/src/ralph_milestone.rs","rust/gsd/src/roadmap.rs","rust/gsd/src/superpowers.rs","rust/gsd/src/sync_ledger.rs","rust/gsd/src/thread_store.rs","rust/gsd/src/tool_registry.rs","rust/gsd/src/verification_map_check.rs","rust/gsd/src/work_digest.rs"]} -->
# rust/gsd/src (5/6)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase emulates Python text, date, and JSON semantics in Rust and implements several `gsd` subcommands that inspect or advance planning state.

## Interface

- `rust/gsd/src/pytext.rs` exports `decode` publicly and `space`, `start`, `end`, `is_word`, `is_decimal`, `newer_case`, `upper`, `lower`, `digit`, `is_space`, `strip_points`, `encode`, `lines`, `strip`, `from_stdin`, `forgiving_locale`, `universal_newlines`, and `is_slug` as `pub(crate)`. It is called by `rust/gsd/src/ralph_milestone.rs`, `rust/gsd/src/roadmap.rs`, `rust/gsd/src/superpowers.rs`, `rust/gsd/src/sync_ledger.rs`, `rust/gsd/src/thread_store.rs`, `rust/gsd/src/verification_map_check.rs`, and `rust/gsd/src/work_digest.rs`.
- `rust/gsd/src/pytime.rs` provides `pub(crate)` `civil`, `days`, and `month_length`, called by `rust/gsd/src/work_digest.rs`.
- `rust/gsd/src/roadmap.rs` provides `pub(crate)` `phase`, `heading`, `heading_phase`, `item`, `checkbox`, `named_phase`, `directory_digits`, `planning`, `parse`, `phase_directories`, `split_name`, `plan_names`, and `summary_name`, plus re-exported `Number`, `number`, and `printed`.
- `rust/gsd/src/ralph_milestone.rs`, `rust/gsd/src/sync_ledger.rs`, `rust/gsd/src/thread_store.rs`, `rust/gsd/src/verification_map_check.rs`, and `rust/gsd/src/work_digest.rs` each export `pub fn run(arguments: &[&[u8]]) -> ExitCode`.
- `rust/gsd/src/superpowers.rs` provides `pub(crate)` `Overlay` with `skills_for` and `pub(crate) fn load`. `rust/gsd/src/tool_registry.rs` provides `pub(crate)` `Tool`, `Refusal`, `is_kebab`, `field`, `text`, `list`, `integer`, and `load`, used by `rust/gsd/src/superpowers.rs`.

## Contracts

- `decode` in `rust/gsd/src/pytext.rs` maps each invalid UTF-8 byte to `0xDC00 + byte`; `encode` returns `None` for a surrogate outside `0xDC80..=0xDCFF` or any invalid code point. `is_slug` accepts at most 41 characters matching its stated shape after removing one trailing `'\n'`.
- `civil` and `days` in `rust/gsd/src/pytime.rs` are arithmetic inverses over the tested range; `month_length` returns 28 or 29 for February according to its leap-year expression.
- `load` in `rust/gsd/src/ralph_milestone.rs` returns `Failed::State` for a missing file, unreadable or non-object JSON, or a missing required key, and `Failed::Broken` for excessive nesting. `run` maps `State` to exit 2, `Broken` to exit 1, blocked reports to 3, and completed reports to 4. `init` rejects blank milestone or goal and limits below 1.
- `rust/gsd/src/sync_ledger.rs` rejects items files over 4 MiB, non-list payloads, duplicate keys, and malformed keys or payloads with exit 2. Its `status` returns exit 1 when pending intents or non-`noop` actions exist.
- `rust/gsd/src/thread_store.rs` returns exit 2 when the root or threads directory is not a readable directory, and exit 1 when any finding is produced.
- `rust/gsd/src/verification_map_check.rs` returns exit 2 when `--root` is missing, not a directory, or contains no `SKILL.md` entries, and exit 1 when any entry lacks a trigger, evidence rule, or done check.
- `rust/gsd/src/work_digest.rs` returns exit 2 for a refused request, exit 1 for an empty range, unavailable `git log`, or a broken failure, and exit 0 only for a clean non-empty digest.
- `validate` in `rust/gsd/src/tool_registry.rs` and `rust/gsd/src/superpowers.rs` collects shape errors as `Vec<​Text>` and returns them together rather than stopping at the first.

## Connections

- These files depend on sibling modules `crate::argparse`, `crate::args`, `crate::files`, `crate::pyint`, `crate::pyjson`, `crate::pyread`, `crate::pyregex`, and `crate::process`.
- External crates used in the shown code are `regex` in `rust/gsd/src/pytext.rs` and `rust/gsd/src/thread_store.rs`, and `sha2` in `rust/gsd/src/ralph_milestone.rs` and `rust/gsd/src/sync_ledger.rs`.
- `rust/gsd/src/work_digest.rs` invokes `git log` through `crate::process::capture` with a 60-second timeout when no events file is given.
- `rust/gsd/src/superpowers.rs` reads `omp-plugin/registry/superpowers.json` relative to a repository path and checks for `SKILL.md` files under the named pack.

## Review notes

- Check any change to `rust/gsd/src/pytext.rs` against ordering, surrogate handling, and case conversion, since file names are compared as `Vec<​u32>` code points in several callers.
- Check changes to digit, date, and slug helpers in `rust/gsd/src/pytext.rs`, `rust/gsd/src/pytime.rs`, and `rust/gsd/src/work_digest.rs` at boundary values, including non-ASCII decimal digits and February dates.
- Check exit-code mapping in each `run` function separately; the same numeric code carries different meanings across these commands.
- Check `rust/gsd/src/ralph_milestone.rs` and `rust/gsd/src/sync_ledger.rs` for state mutation: the former writes state via `files::atomic_write`, while the latter's shown paths construct reports without writing.
- Check key handling in `rust/gsd/src/tool_registry.rs` and `rust/gsd/src/superpowers.rs`, where iteration uses `pyjson::keys_at` on the original document rather than map order.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/pytext.rs`
- `rust/gsd/src/pytime.rs`
- `rust/gsd/src/ralph_milestone.rs`
- `rust/gsd/src/roadmap.rs`
- `rust/gsd/src/superpowers.rs`
- `rust/gsd/src/sync_ledger.rs`
- `rust/gsd/src/thread_store.rs`
- `rust/gsd/src/tool_registry.rs`
- `rust/gsd/src/verification_map_check.rs`
- `rust/gsd/src/work_digest.rs`
