<!-- openwiki:v1 {"module":"rust/gsd/src (4/6)","sourcesHash":"2bb9946553c467566e1c3669c6deb0e6c462d1be79a89fb7a9cbf78f976646f4","sourceSha":"68d0913474160b075acb7ca403db83e50436c810","sources":["rust/gsd/src/pyint.rs","rust/gsd/src/pyjson.rs","rust/gsd/src/pyread.rs","rust/gsd/src/pyregex.rs","rust/gsd/src/pytext.rs","rust/gsd/src/pytime.rs","rust/gsd/src/ralph_milestone.rs","rust/gsd/src/roadmap.rs","rust/gsd/src/superpowers.rs","rust/gsd/src/sync_ledger.rs","rust/gsd/src/thread_store.rs"]} -->
# rust/gsd/src (4/6)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module reimplements Python `int`, JSON, text, regex, calendar, and file-reading semantics in Rust, plus planning-file parsers and the `ralph-milestone`, `sync-ledger`, and `thread-store` commands.

## Interface

- `rust/gsd/src/pyint.rs`: `pub(crate)` `MOST_DIGITS`, `Number=(usize,String)`, `number`, `parse`, `add`, `printed`, and `Int::{read,negated,add}` with `Ord`, `Display`, `From<​u64>`; used by `rust/gsd/src/ralph_milestone.rs` and re-exported partly by `rust/gsd/src/roadmap.rs`.
- `rust/gsd/src/pyjson.rs`: `pub` `Value`, `Loaded`, `LoadError::{Malformed,TooDeep}`, `dumps`, `dumps_unicode`, `loads`, `member_keys`, `keys_at`, `explain`, `dumps_line`, `dumps_canonical`, `dumps_indented`, and `pub(crate)` `float`; used by `pyint.rs`, `pyread.rs`, `ralph_milestone.rs`, `superpowers.rs`, `sync_ledger.rs`, and `thread_store.rs` in the shown sources.
- `rust/gsd/src/pytext.rs`: `pub` `decode`; `pub(crate)` macros `space`, `start`, `end` and functions `is_word`, `is_decimal`, `newer_case`, `upper`, `lower`, `digit`, `is_space`, `strip_points`, `encode`, `lines`, `strip`, `from_stdin`, `forgiving_locale`, `universal_newlines`, `is_slug`.
- `rust/gsd/src/pyread.rs`: `pub(crate)` `quote`, `os_error`, `read_text`, `decode`, `read_json`. `rust/gsd/src/pyregex.rs`: `pub(crate)` `Pattern::{new,search}` and `compiles`. `rust/gsd/src/pytime.rs`: `pub(crate)` `civil`, `days`, `month_length`; no caller is shown.
- `rust/gsd/src/roadmap.rs`: `pub(crate)` `phase`, `heading`, `heading_phase`, `item`, `checkbox`, `named_phase`, `directory_digits`, `planning`, `parse`, `Directory`, `phase_directories`, `plan_names`, `summary_name`. `rust/gsd/src/superpowers.rs`: `pub(crate)` `Overlay::skills_for` and `load`; no caller is shown.
- `rust/gsd/src/ralph_milestone.rs`, `rust/gsd/src/sync_ledger.rs`, and `rust/gsd/src/thread_store.rs` each expose `pub fn run(arguments: &[&[u8]]) -> ExitCode`.

## Contracts

- `pyint.rs` strips leading zeros, normalizes negative zero to non-negative, rejects digit counts above 4300 in `number`, and rejects empty underscore groups, non-decimal digits, and interior sign/space forms in `parse`; `printed` falls back to `Value::Digits` when parsing to `u64` fails.
- `pyjson.rs` `loads` rejects a leading U+FEFF, trailing data, malformed numbers/strings/escapes, integers over 4300 digits, and depth over 990 via `TooDeep`; duplicate object keys keep the last value in `Loaded::Object`. `dumps_canonical` returns `None` if any nested float is non-finite.
- `pytext.rs` `decode` maps each invalid UTF-8 byte to `0xDC00+byte`; `encode` returns `None` for surrogates outside `0xDC80..=0xDCFF` and for invalid code points. `pyregex.rs` returns `None` for unsupported syntax, repeats over 1000, malformed classes/ranges, and surrogate-sensitive matches against surrogate-containing text.
- `ralph_milestone.rs` requires the six listed state keys, writes state only through `save` after `within_limit`, returns exit 3 for blocked and 4 for complete reports, and maps missing/incomplete state to its state-error path. `sync_ledger.rs` rejects items files over 4 MiB, duplicate keys, non-object payloads, and non-canonical payloads; corrupt or unterminated ledger lines are usage errors. `thread_store.rs` emits findings for unreadable records, bad frontmatter, missing/mismatched slug, invalid status, and dangling thread references, and reports unsound when findings exist.

## Connections

- Internal: `pyint.rs` depends on `pyjson::Value` and `pytext`; `pyread.rs` depends on `pyjson` and `pytext`; commands depend on `crate::argparse`, `crate::args`, and `crate::files`, with `ralph_milestone.rs` and `sync_ledger.rs` also using `sha2`; `superpowers.rs` depends on `crate::tool_registry`; `roadmap.rs` depends on `crate::files`, `pyint`, and `pytext`.
- External crates shown: `regex` in `pyread.rs`, `pyregex.rs`, `pytext.rs`, and `thread_store.rs`; `sha2` in `ralph_milestone.rs` and `sync_ledger.rs`.

## Review notes

- Check the duplicated 4300-digit limits in `pyint.rs` and `pyjson.rs`, and `Int` ordering through the `(len,digits)` representation after any change to normalization.
- Check surrogate handling end-to-end across `pytext::decode`/`encode`, `pyjson` string escaping, `pyread::quote`, and `pyregex::Pattern::search`, especially ranges crossing `0xD800..=0xDFFF`.
- Check `pyjson::float` exponent thresholds and tie handling, `loads` depth counting, and duplicate-key order exposure via `member_keys`/`keys_at`.
- For the commands, check exit-code mapping, whether state is saved before blocked/complete reports are returned, symlink and missing-path handling, and that `sync_ledger.rs` live paths do not write.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/pyint.rs`
- `rust/gsd/src/pyjson.rs`
- `rust/gsd/src/pyread.rs`
- `rust/gsd/src/pyregex.rs`
- `rust/gsd/src/pytext.rs`
- `rust/gsd/src/pytime.rs`
- `rust/gsd/src/ralph_milestone.rs`
- `rust/gsd/src/roadmap.rs`
- `rust/gsd/src/superpowers.rs`
- `rust/gsd/src/sync_ledger.rs`
- `rust/gsd/src/thread_store.rs`
