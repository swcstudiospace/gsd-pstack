<!-- openwiki:v1 {"module":"rust/gsd/src (3/3)","sourcesHash":"6304611abf795181df61fe5e7dca4f893f1955118eabb87cea02a2b3bb86e056","sourceSha":"47a3241bad92e16870de71e2c29418e04deda9a0","sources":["rust/gsd/src/pyregex.rs","rust/gsd/src/pytext.rs","rust/gsd/src/verification_map_check.rs"]} -->
# rust/gsd/src (3/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase ports Python text, filename, and pattern semantics to Rust, and provides the read-only `verification-map-check` command built on them.

## Interface

- `rust/gsd/src/pyregex.rs`: `pub(crate) Pattern::new(pattern: &[u32]) -> Option<​Self>` compiles a pattern, and `pub(crate) Pattern::search(&​self, text: &[u32]) -> Option<​bool>` reports a match. No caller outside its tests appears in the supplied sources.
- `rust/gsd/src/pytext.rs`: `pub fn decode(bytes: &[u8]) -> Vec<​u32>`; `pub(crate)` helpers `is_word`, `is_decimal`, `digit`, `is_space`, `strip_points`, `encode`, `lines`, `strip`, `from_stdin`, `forgiving_locale`, `universal_newlines`, and macros `space!`, `start!`, `end!`.
- `rust/gsd/src/verification_map_check.rs`: `pub fn run(arguments: &[&[u8]]) -> ExitCode` is the command entry point. No caller is shown in the supplied sources.
- Within the supplied sources, `rust/gsd/src/verification_map_check.rs` calls `pytext::lines`, `strip`, `is_space`, `decode`, and `universal_newlines`. `pytext::from_stdin` calls `decode` and `forgiving_locale`; `digit` calls `is_decimal`.

## Contracts

- `Pattern::new` returns `None` if any pattern code point is not a valid `char`, if parsing rejects the construct, or if `regex::Regex::new` rejects the translation. Rejected constructs include unbalanced or non-`(?:...)` groups, `(*`, unrepeatable or stacked repeat targets, `{,n}`, reversed or over-`1000` repeats, unsupported escapes such as `\b`, `\1`, `\x41`, and class ranges whose endpoints are class escapes or reversed.
- Translation maps `\d` to `\p{Nd}`, `\w` to `[\p{L}\p{N}_]`, and `\s` to an explicit space list. `^` becomes `\A`. `$` is accepted only at depth 0 followed by end or `|`, and becomes `(?:\n?\z)`. Single characters are emitted as `\x{...}`.
- `Pattern::search` replaces each invalid text code point with U+FFFD before matching. It returns `None` exactly when replacement occurred and the pattern names U+FFFD directly or via a range covering U+FFFD or any of U+D800–U+DFFF.
- `pytext::decode` maps each byte of an invalid UTF-8 chunk to `0xDC00 + byte`. `encode` maps `0xDC80..=0xDCFF` back to a byte, encodes other valid `char`s, and returns `None` for any other point. `strip_points` only strips points that convert to a `char` satisfying `is_space` (`char::is_whitespace` or U+001C–U+001F).
- `pytext::lines` splits on `\n`, `\r`, `\x0b`, `\x0c`, `\x1c`–`\x1e`, U+0085, U+2028, U+2029, treats `\r\n` as one break, and omits a trailing empty piece. `from_stdin` returns `None` unless `forgiving_locale()` holds or the input is valid UTF-8.
- `verification_map_check::run` returns a usage error when `--root` is missing/empty, not a directory, or yields no `SKILL.md` entries. Filesystem walk/stat failures become failures, while an unreadable or non-UTF-8 `SKILL.md` is treated as empty text. If printing succeeds but any entry lacks trigger, evidence, or done, the result is failure; JSON lists `entries` and `gaps`.

## Connections

- `rust/gsd/src/pyregex.rs` depends only on the `regex` crate.
- `rust/gsd/src/pytext.rs` depends on `std::sync::LazyLock` and `regex::Regex` for the `WORD` and `DECIMAL` statics.
- `rust/gsd/src/verification_map_check.rs` depends on `crate::args`, `crate::files` (including `pure`), `crate::pyjson::Value`, and `crate::pytext`, plus `std::fs`, Unix `OsStrExt`, paths, and `ExitCode`. `rust/gsd/src/pyregex.rs` is not used by the other two files.

## Review notes

- Check surrogate boundaries in both files: `decode` produces `0xDC00..=0xDCFF`, `encode` only round-trips `0xDC80..=0xDCFF`, and `Pattern` distinguishes U+FFFD from surrogates only via `names_replacement`.
- When changing `pyregex.rs`, test repeat normalization, range handling with `]`/`-` in classes, `$` placement, and lazy markers, since unsupported forms must return `None` rather than approximate.
- When changing `pytext.rs`, test digit runs across scripts, the locale precedence (`LC_ALL`, then `LC_CTYPE`, then `LANG`), and `lines` on `\r\n` and lone `\r`.
- When changing `verification_map_check.rs`, preserve the quirks encoded in `headings`, `has_evidence_label`, and `has_description` (first `description:` line decides), and the two-stage ordering: files sorted by decoded relative path, entries stably sorted by decoded skill name.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/pyregex.rs`
- `rust/gsd/src/pytext.rs`
- `rust/gsd/src/verification_map_check.rs`
