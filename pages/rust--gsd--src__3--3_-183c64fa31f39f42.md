<!-- openwiki:v1 {"module":"rust/gsd/src (3/3)","sourcesHash":"dd986d9d8788cd36ceea02ca12d9ca7a5248b9fd5f80b6a1bb7fbb2a614283e8","sourceSha":"ab6a9efa50f92fa2843184cd184aee300a6d26d6","sources":["rust/gsd/src/pyjson.rs","rust/gsd/src/pyread.rs","rust/gsd/src/pyregex.rs","rust/gsd/src/pytext.rs","rust/gsd/src/roadmap.rs","rust/gsd/src/verification_map_check.rs"]} -->
# rust/gsd/src (3/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase reimplements Python text, JSON, and regex behaviour in Rust and uses it to parse planning files and check skill documents.

## Interface

- `rust/gsd/src/pyjson.rs` exports `Value` (`Null`, `Bool`, `Int`, `Digits`, `Str(Vec<​u32>)`, `Array`, `Object`), `Value::text`, `Value::count`, `Value::object`, `dumps`, `dumps_unicode`, `Loaded`, `LoadError`, `loads`, `explain`, and `dumps_line`; shown callers are `rust/gsd/src/pyread.rs` (`loads`, `explain`), `rust/gsd/src/roadmap.rs` (`Value` from `printed`), and `rust/gsd/src/verification_map_check.rs` (`Value`, `dumps`).
- `rust/gsd/src/pyread.rs` exports crate-locally `quote`, `read_text`, and `read_json`; no caller is shown in the given sources.
- `rust/gsd/src/pyregex.rs` exports crate-locally `Pattern::new` and `Pattern::search`; no caller is shown.
- `rust/gsd/src/pytext.rs` exports `decode` and crate-locally `space`, `start`, `end`, `is_word`, `is_decimal`, `digit`, `is_space`, `strip_points`, `encode`, `lines`, `strip`, `from_stdin`, `forgiving_locale`, and `universal_newlines`; shown callers are `rust/gsd/src/pyread.rs`, `rust/gsd/src/roadmap.rs`, and `rust/gsd/src/verification_map_check.rs`.
- `rust/gsd/src/roadmap.rs` exports crate-locally `Number`, `number`, `printed`, `phase`, `heading`, `heading_phase`, `item`, `checkbox`, `named_phase`, `directory_digits`, `planning`, `parse`, `Directory`, `phase_directories`, `plan_names`, and `summary_name`; no caller beyond its tests is shown.
- `rust/gsd/src/verification_map_check.rs` exports `run(arguments: &[&[u8]]) -> ExitCode`; no caller is shown.

## Contracts

- In `rust/gsd/src/pyjson.rs`, strings and object keys are `Vec<​u32>` code points and objects are `BTreeMap`, so output ordering is code-point order; `dumps` produces two-space-indented JSON and drops non-`char` points after ASCII-escaping, while `dumps_unicode` returns code points and leaves lone surrogates unescaped. `loads` rejects a leading `0xFEFF`, trailing data, malformed numbers/strings/escapes, integers over 4300 digits, and nesting past depth 990 (`LoadError::TooDeep`); duplicate keys keep the last value, `-0` becomes `"0"`, and `NaN`/`Infinity`/`-Infinity` parse as floats. `dumps_line` renders `Loaded` on one line, including special float formatting in `float`.
- In `rust/gsd/src/pyread.rs`, `read_text` returns `Err(Vec<​u32>)` formatted errors for OS and UTF-8 failures and normalises newlines on success; `read_json` wraps malformed JSON as `Ok(Err(...))` but propagates `TooDeep` as `Err`.
- In `rust/gsd/src/pyregex.rs`, `Pattern::new` returns `None` for patterns containing non-`char` points or unsupported constructs (for example non-`(?:...)` groups, `$` not at top-level end or before `|`, repeats over 1000, invalid ranges); `search` returns `None` when the text contains surrogates and the pattern names `U+FFFD` or a range covering surrogates, otherwise it substitutes `U+FFFD` before matching.
- In `rust/gsd/src/pytext.rs`, `decode` maps each invalid UTF-8 byte to `0xDC00 + byte`; `encode` returns `None` for a point that is neither `0xDC80..=0xDCFF` nor a valid `char`. `from_stdin` returns `None` for invalid UTF-8 unless `forgiving_locale` holds.
- In `rust/gsd/src/roadmap.rs`, `number` returns `None` above 4300 digits, and `parse` propagates that as `None`; `Number` is `(digit count, digits without leading zeros)`. `phase_directories` and `plan_names` return an empty vector for a non-directory and propagate `files::is_dir` errors.
- In `rust/gsd/src/verification_map_check.rs`, `run` returns usage exit code for a missing/empty `--root`, a non-directory root, or no `SKILL.md` files; an unreadable or non-UTF-8 `SKILL.md` is treated as empty text.

## Connections

- `rust/gsd/src/pyjson.rs`, `rust/gsd/src/pyregex.rs`, and `rust/gsd/src/pytext.rs` depend only on the standard library plus the `regex` crate where shown.
- `rust/gsd/src/pyread.rs` depends on `crate::pyjson`, `crate::pytext`, `regex`, and Unix `OsStrExt`; `rust/gsd/src/verification_map_check.rs` depends on `crate::args`, `crate::files`, `crate::pyjson`, `crate::pytext`, and Unix `OsStrExt`.
- `rust/gsd/src/roadmap.rs` depends on `crate::files`, `crate::pyjson`, and `crate::pytext`.

## Review notes

- Check surrogate handling end-to-end (decode/encode in `rust/gsd/src/pytext.rs`, escaping in `rust/gsd/src/pyjson.rs`, substitution and the `None` case in `rust/gsd/src/pyregex.rs`) so a new escape or range cannot silently change meaning.
- Check `BTreeMap` key ordering, the 4300-digit and 990-depth limits, `-0` normalisation, and the tie-rounding path in `float` when touching number parsing or printing.
- Check repeatability tracking, `$` placement, and character-class ranges in `rust/gsd/src/pyregex.rs` against the rejection tests.
- Check heading, checkbox, and directory-name edge cases (indentation limits, trailing newline, non-ASCII digits) in `rust/gsd/src/roadmap.rs`, and phrase/heading/label matching plus the stable skill sort in `rust/gsd/src/verification_map_check.rs`.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/pyjson.rs`
- `rust/gsd/src/pyread.rs`
- `rust/gsd/src/pyregex.rs`
- `rust/gsd/src/pytext.rs`
- `rust/gsd/src/roadmap.rs`
- `rust/gsd/src/verification_map_check.rs`
