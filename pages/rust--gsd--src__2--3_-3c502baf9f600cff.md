<!-- openwiki:v1 {"module":"rust/gsd/src (2/3)","sourcesHash":"f71366ce9bf2e424a2b777af7dee153ee2ac83893fa90a820c7c3d3f5ff50227","sourceSha":"61a904c9bea2de2529853046436dd7ebd2d40ecd","sources":["rust/gsd/src/marketplace_inventory.rs","rust/gsd/src/new_plugin_pr_check.rs","rust/gsd/src/nyquist_gap_audit.rs","rust/gsd/src/pstack_docs_check.rs","rust/gsd/src/pyjson.rs","rust/gsd/src/pyregex.rs","rust/gsd/src/pytext.rs"]} -->
# rust/gsd/src (2/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase ports four read-only Python check scripts to Rust and provides shared helpers for reproducing Python JSON, regex, and text behaviour exactly.

## Interface

- `rust/gsd/src/marketplace_inventory.rs`, `rust/gsd/src/new_plugin_pr_check.rs`, `rust/gsd/src/nyquist_gap_audit.rs`, and `rust/gsd/src/pstack_docs_check.rs` each export `pub fn run(arguments: &[&[u8]]) -> ExitCode`, parsing arguments via `args::Spec`/`args::parse` and printing JSON via `args::print(&​pyjson::dumps(..))`.
- `rust/gsd/src/pyjson.rs` exports `Value` (with `text`, `count`, `object`), `Loaded`, `LoadError`, `loads`, `explain`, `dumps`, `dumps_unicode`, and `dumps_line`; all four commands call `loads`/`dumps`, and `marketplace_inventory.rs` also uses `dumps_line` for `uniqueItems` and float formatting.
- `rust/gsd/src/pyregex.rs` exposes crate-only `Pattern::new(pattern: &[u32]) -> Option<​Self>` and `Pattern::search(&​self, text: &[u32]) -> Option<​bool>`, called only by the `Validator` in `marketplace_inventory.rs`.
- `rust/gsd/src/pytext.rs` exposes `decode`, plus crate-only `encode`, `strip_points`, `universal_newlines`, `lines`, `strip`, `is_word`, `is_decimal`, `digit`, `from_stdin`, `forgiving_locale`, and the `space`/`start`/`end` macros; the commands call these for filenames, stdin, and word-boundary logic.

## Contracts

- Exit codes follow the code: successful printing returns `ExitCode::SUCCESS` only when the report is clean — `marketplace_inventory.rs` returns `args::FAILED` when any row has errors, `new_plugin_pr_check.rs` when reasons are non-empty, `nyquist_gap_audit.rs` when `proven` is false (no checks or gaps present), and `pstack_docs_check.rs` when findings are non-empty. Missing/invalid roots, fixtures, or mutually exclusive fixture sources map to `args::USAGE`; internal `Stop::Failed`/`Failed` map to `args::FAILED`.
- Strings are held as `Vec<​u32>` code points in `marketplace_inventory.rs`, `new_plugin_pr_check.rs`, and `pstack_docs_check.rs`, and `pytext::decode` maps each undecodable byte to `0xDC00 + byte`; `pytext::encode` returns `None` for surrogates outside `0xDC80..=0xDCFF`.
- `pyjson::loads` rejects a UTF-8 BOM, extra data, malformed escapes/control characters, and integers over 4300 digits, returns `LoadError::TooDeep` beyond depth 990, accepts `NaN`/`Infinity`, and combines a valid surrogate pair into one code point while leaving lone surrogates intact. `Loaded::Object` is a `BTreeMap`, so duplicate keys keep the last value and keys iterate in code-point order.
- `marketplace_inventory.rs` validates with a hand-rolled `Validator` capped at `MAX_DEPTH = 990` (`Stop::Failed` beyond it), sorts and deduplicates each row's errors in `Row::new`, treats schemas that are missing, non-object, or unreadable by falling back to the embedded `MARKETPLACE_SCHEMA`/`PLUGIN_SCHEMA`, and returns `Stop::Unsupported` for multi-key objects in `repr` or unmatchable schema patterns.
- `pyregex::Pattern::new` returns `None` for unsupported syntax (lookahead, backreferences, `\b`, `\x`, non-`(?:` groups, `$` not at top level/end, repeats over 1000, malformed ranges/classes), and `search` returns `None` when the text contains surrogates and the pattern names U+FFFD or a range covering surrogates.

## Connections

- All four commands depend on `crate::args` for parsing/help/printing, `crate::files` (`join`, `normpath`, `pure`, `parent`, `is_file`, `is_dir`, `resolve`, `stat`) for filesystem access, and `std::fs`/`std::io` for reading.
- `marketplace_inventory.rs` depends on `pyjson`, `pyregex`, and `pytext`; `new_plugin_pr_check.rs` on `pyjson` and `pytext`; `nyquist_gap_audit.rs` on `pyjson` and `pytext`; `pstack_docs_check.rs` on `pyjson`, `pytext`, and the `regex` crate directly with `LazyLock` patterns.

## Review notes

- Check Python-parity edge cases when touching helpers: integer/float comparison in `compare_integers`/`compare_mixed`, `equal` with `same_nan`, `quote`/`repr` escaping, and `pyjson::float` shortest-form rounding affect error messages and equality across commands.
- Verify surrogate handling end-to-end (decode → validate → `dumps`/`args::print`) whenever `pytext` or `pyjson::Out::string` changes, since valid Rust `String` conversion silently drops lone surrogates via `filter_map(char::from_u32)`.
- When changing `pyregex` translation, confirm rejected patterns still return `None` rather than matching approximately, and that `$`, `^`, and class-range rewrites preserve `re.search` semantics.
- Confirm sorting/dedup invariants (`Row::new`, `BTreeSet`/`BTreeMap` ordering, `report` sorting in `pstack_docs_check.rs`) still hold, as output is compared as sorted JSON.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/marketplace_inventory.rs`
- `rust/gsd/src/new_plugin_pr_check.rs`
- `rust/gsd/src/nyquist_gap_audit.rs`
- `rust/gsd/src/pstack_docs_check.rs`
- `rust/gsd/src/pyjson.rs`
- `rust/gsd/src/pyregex.rs`
- `rust/gsd/src/pytext.rs`
