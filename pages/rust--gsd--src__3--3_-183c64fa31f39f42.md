<!-- openwiki:v1 {"module":"rust/gsd/src (3/3)","sourcesHash":"0b9bdcdc9b8d30a85fb49bbaf3a8afc6fcbb9752ecfe42030ec4a3f6f3293598","sourceSha":"cec03814a2151ab30457b6ecf853f163bb169e61","sources":["rust/gsd/src/pyregex.rs","rust/gsd/src/pytext.rs","rust/gsd/src/roadmap.rs","rust/gsd/src/verification_map_check.rs"]} -->
# rust/gsd/src (3/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `rust/gsd/src` emulates Python filename, text, regex, and planning-file semantics in Rust and implements the `verification-map-check` command.

## Interface

- `rust/gsd/src/pyregex.rs`: `Pattern` is `pub(crate)`, with `Pattern::new(pattern: &[u32]) -> Option<​Self>` and `Pattern::search(&​self, text: &[u32]) -> Option<​bool>`; in the provided sources only its own tests call them.
- `rust/gsd/src/pytext.rs`: `decode(bytes: &[u8]) -> Vec<​u32>` is `pub`. `pub(crate)` exports are `is_word`, `is_decimal`, `digit`, `is_space`, `strip_points`, `encode`, `lines`, `strip`, `from_stdin`, `forgiving_locale`, `universal_newlines`, and macros `space!`, `start!`, `end!`. `rust/gsd/src/roadmap.rs` calls `digit`, `is_decimal`, `is_space`, `is_word`; `rust/gsd/src/verification_map_check.rs` calls `decode`, `lines`, `strip`, `is_space`, `universal_newlines`.
- `rust/gsd/src/roadmap.rs`: `pub(crate)` exports are type `Number = (usize, String)`, `number`, `printed`, `phase`, `heading`, `heading_phase`, `item`, `checkbox`, `named_phase`, `directory_digits`, and `planning`; in the provided sources only its own tests call most of them.
- `rust/gsd/src/verification_map_check.rs`: `pub fn run(arguments: &[&[u8]]) -> ExitCode` parses `--root`, builds entries, prints JSON via `pyjson::dumps`, and returns exit codes from `crate::args`.

## Contracts

- `Pattern::new` returns `None` if any code point is not a `char`, if parsing rejects the pattern, or if `Regex::new` rejects the translated pattern. It accepts only listed escapes, `(?:...)` groups, `.`, `^` translated to `\A`, `|` , character classes, and quantifiers applied after a repeatable atom. `$` is accepted only at depth 0 when followed by end or `|` and is translated to `(?:\n?\z)`. `{m}`, `{m,}`, `{m,n}` require `m <​= n` when both present and each count parsed by `count` must not exceed `1000`. Class ranges require single-code-point endpoints with `from <​= to`.
- `Pattern::search` replaces each invalid code point in text with U+FFFD and records that a surrogate occurred. If a surrogate occurred and the pattern names U+FFFD directly or via a range covering U+FFFD or spanning `0xD800..=0xDFFF`, it returns `None`; otherwise it returns `Some(regex.is_match(...))`.
- `rust/gsd/src/pytext.rs` `decode` emits valid UTF-8 chars as code points and each invalid byte as `0xDC00 + byte`. `encode` maps `0xDC80..=0xDCFF` back to a byte and requires every other point to be a valid `char`, else returns `None`. `digit` walks backwards over consecutive decimal digits and returns `(point - first) % 10`. `from_stdin` returns `decode(data)` when `forgiving_locale()` is true or data is valid UTF-8, else `None`; `forgiving_locale` checks the first non-empty of `LC_ALL`, `LC_CTYPE`, `LANG` against `C`, `POSIX`, `C.UTF-8`, `C.utf8`, `UTF-8`, and is true when none is set.
- `rust/gsd/src/roadmap.rs` `number` returns `None` above 4300 digit chars, maps digits via `digit(c)`, strips leading zeros, and returns `(len, digits)` with `"0"` for all-zero input. `phase` requires literal `Phase`, whitespace, a decimal digit run, and a following non-word char or end. `heading` requires 1–6 `#` then whitespace. `heading_phase` allows at most three leading whitespace chars counted in chars. `directory_digits` replaces invalid points with U+FFFD, strips one trailing `\n`, then requires a digit run followed by end or by `-`/`_` plus a rest containing no `\n`.
- `rust/gsd/src/verification_map_check.rs` treats missing/empty `--root`, a non-directory root, and zero `SKILL.md` entries as `Stop::Unusable`; walk or file-type errors become `Stop::Failed`. An unreadable or non-UTF-8 `SKILL.md` is read as empty text. Entry flags are computed from lowercased full text, lowercased headings, `has_description`, and `has_evidence_label`; `missing()` reports `trigger`, `evidence_rule`, `done_check` in that order.

## Connections

- `rust/gsd/src/pyregex.rs` and `rust/gsd/src/pytext.rs` depend on the `regex` crate; `pytext.rs` also uses `std::sync::LazyLock` for fixed patterns.
- `rust/gsd/src/roadmap.rs` depends on `crate::files::{self, join}` and `crate::pyjson::Value`.
- `rust/gsd/src/verification_map_check.rs` depends on `std::fs`, Unix `OsStrExt`, `crate::args`, `crate::files::{self, pure}`, `crate::pyjson`, and `crate::pytext`.

## Review notes

- Check any change to `rust/gsd/src/pyregex.rs` against rejection cases: unsupported escapes, non-`(?:` groups, misplaced `$`, unrepeatable quantifiers, `{,n}`, reversed ranges, counts over `1000`, and surrogate/U+FFFD ambiguity must still yield `None`, not an approximation.
- Check `rust/gsd/src/pytext.rs` changes for invalid-byte round-trips, non-ASCII decimal digits, U+001C–U+001F whitespace, `\r\n` handling in `lines`, and locale precedence.
- Check `rust/gsd/src/roadmap.rs` changes for leading-zero normalization, large phase numbers, non-ASCII digits, heading indentation, and checkbox parsing.
- Check `rust/gsd/src/verification_map_check.rs` changes for case handling in `after` (including `İ`, `ı`, `ſ`), first-`description` precedence, heading/label edge cases, sort order by decoded path then stable sort by skill, and the distinction between unusable input, failed traversal, incomplete entries, and print failure.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/pyregex.rs`
- `rust/gsd/src/pytext.rs`
- `rust/gsd/src/roadmap.rs`
- `rust/gsd/src/verification_map_check.rs`
