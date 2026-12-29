<!-- openwiki:v1 {"module":"rust/gsd/src (3/3)","sourcesHash":"3cb3ded46f2cd3f603ba652951287c2c828df21c127a6d65bef0e74836cf5172","sourceSha":"ec117dc7001645a4ee0d07b914ed0c0f910e5425","sources":["rust/gsd/src/pyjson.rs","rust/gsd/src/pyregex.rs","rust/gsd/src/pytext.rs","rust/gsd/src/roadmap.rs","rust/gsd/src/verification_map_check.rs"]} -->
# rust/gsd/src (3/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `rust/gsd/src` reimplements selected Python text, JSON, and regex behaviour in Rust and applies it to planning files and a skill-tree check.

## Interface

- `rust/gsd/src/pyjson.rs`: exports `Value` with constructors `text`, `count`, and `object`; `dumps` and `dumps_unicode` for pretty-printed output; `loads`, `Loaded`, `LoadError`, and `explain` for parsing and error formatting; and `dumps_line` for one-line output from `Loaded`. `rust/gsd/src/roadmap.rs` uses `Value` in `printed`, and `rust/gsd/src/verification_map_check.rs` builds `Value` objects and calls `dumps`.
- `rust/gsd/src/pyregex.rs`: exports crate-internal `Pattern::new(pattern: &[u32]) -> Option<​Self>` and `Pattern::search(&​self, text: &[u32]) -> Option<​bool>`. No caller is shown in the given sources.
- `rust/gsd/src/pytext.rs`: exports `decode`; crate-internal helpers include `is_word`, `is_decimal`, `digit`, `is_space`, `strip_points`, `encode`, `lines`, `strip`, `from_stdin`, `forgiving_locale`, and `universal_newlines`, plus macros `space`, `start`, and `end`. `rust/gsd/src/roadmap.rs` and `rust/gsd/src/verification_map_check.rs` call several of these.
- `rust/gsd/src/roadmap.rs`: exports crate-internal `Number`, `number`, `printed`, `phase`, `heading`, `heading_phase`, `item`, `checkbox`, `named_phase`, `directory_digits`, `planning`, `parse`, `Directory`, `phase_directories`, `plan_names`, and `summary_name`. No caller outside that file is shown.
- `rust/gsd/src/verification_map_check.rs`: exports `run(arguments: &[&[u8]]) -> ExitCode`, which parses `--root` through the shared argument spec.

## Contracts

- `rust/gsd/src/pyjson.rs` stores strings and object keys as `Vec<​u32>` code points and objects in `BTreeMap`, so key order follows code-point order. `dumps` escapes quotes, backslashes, and controls; with ASCII output it emits `\uXXXX` for `0x7F..=0xFFFF` and surrogate pairs above that. `loads` rejects a leading BOM and trailing data as `LoadError::Malformed`, returns `TooDeep` above depth 990, rejects whole integers over 4300 digits, keeps the last duplicate object key, combines a high-surrogate escape only with an immediately following low-surrogate escape, and normalizes `-0` to `0`. Incomplete fractions or exponents are rewound and then rejected by later checks. `dumps_line` formats floats through the local `float` function, including `NaN` and infinities.
- `rust/gsd/src/pyregex.rs` returns `None` from `Pattern::new` for non-scalar pattern points, unsupported constructs, unbalanced or non-`(?:` groups, repeats without a repeatable atom, repeats above 1000, reversed ranges, and failed `regex::Regex` construction. During `search`, surrogates are replaced by U+FFFD; if any surrogate was replaced and the pattern names U+FFFD or covers the surrogate range, it returns `None`.
- `rust/gsd/src/pytext.rs` maps each invalid UTF-8 byte in `decode` to `0xDC00 + byte`; `encode` maps `0xDC80..=0xDCFF` back to bytes and returns `None` for points that are not valid `char`s otherwise. `from_stdin` returns `None` when the locale is not forgiving and the bytes are not valid UTF-8.
- `rust/gsd/src/roadmap.rs` returns `None` from `number` and `parse` when a digit string exceeds 4300 digits. `phase_directories` propagates directory-test errors as `Err(PathBuf)`, while `plan_names` also maps listing failure to the directory path.
- `rust/gsd/src/verification_map_check.rs` treats missing or empty `--root`, a non-directory root, and an empty skill set as `Stop::Unusable`; filesystem inspection failures become `Stop::Failed`. An unreadable or non-UTF-8 `SKILL.md` is read as empty text.

## Connections

- `rust/gsd/src/pyjson.rs` depends only on `std::collections::BTreeMap` from outside the module.
- `rust/gsd/src/pyregex.rs` and `rust/gsd/src/pytext.rs` depend on the `regex` crate; `rust/gsd/src/pytext.rs` also uses `std::sync::LazyLock` for fixed patterns.
- `rust/gsd/src/roadmap.rs` depends on `crate::files`, `crate::pyjson::Value`, and `crate::pytext`.
- `rust/gsd/src/verification_map_check.rs` depends on `crate::args`, `crate::files`, `crate::pyjson`, `crate::pytext`, `std::fs`, and Unix `OsStrExt`.

## Review notes

- Check changes to code-point handling, sorting, surrogate pairing, depth and digit limits, and float formatting in `rust/gsd/src/pyjson.rs` against the embedded tests.
- Check any widened pattern support in `rust/gsd/src/pyregex.rs` for constructs that should still return `None` rather than approximate a match.
- Check locale, whitespace, and digit definitions in `rust/gsd/src/pytext.rs`, since `rust/gsd/src/roadmap.rs` derives phase ordering and parsing from them.
- Check heading, checkbox, directory-name, plan-name, and summary-name edge cases in `rust/gsd/src/roadmap.rs` when patterns change.
- Check phrase lists, heading extraction, evidence-label matching, entry sorting, and gap reporting in `rust/gsd/src/verification_map_check.rs` when detection rules change.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/pyjson.rs`
- `rust/gsd/src/pyregex.rs`
- `rust/gsd/src/pytext.rs`
- `rust/gsd/src/roadmap.rs`
- `rust/gsd/src/verification_map_check.rs`
