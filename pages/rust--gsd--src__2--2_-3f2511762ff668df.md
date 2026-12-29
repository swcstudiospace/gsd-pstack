<!-- openwiki:v1 {"module":"rust/gsd/src (2/2)","sourcesHash":"01e95b6afd0a018f4bcddee3b9eb6e00c2d52cd4a564b0683ecdce378e97ef87","sourceSha":"6689eeeb9be138f393139b733c3c9737fb5aef9b","sources":["rust/gsd/src/pyjson.rs","rust/gsd/src/pytext.rs"]} -->
# rust/gsd/src (2/2)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase reproduces Python's JSON and text handling in Rust, using code-point vectors where Rust strings cannot represent Python's surrogate-containing strings.

## Interface

In `rust/gsd/src/pyjson.rs`:

- `Value` is the value type for serialisation, with variants `Null`, `Bool(bool)`, `Int(u64)`, `Str(Vec<​u32>)`, `Array(Vec<​Value>)`, and `Object(BTreeMap<​Vec<​u32>, Value>)`. Its constructors are `Value::text(&​str)`, `Value::count(usize)` (cast to `u64`), and `Value::object` from `(&​str, Value)` pairs.
- `dumps(&​Value) -> String` serialises with two-space indentation per depth level.
- `Loaded` is the parsed value type, differing from `Value` in having `Int(String)` and `Float(f64)`. `LoadError` has variants `Malformed` and `TooDeep` and derives `Debug, PartialEq, Eq`.
- `loads(&[u32]) -> Result<​Loaded, LoadError>` parses decoded text given as code points.
- `dumps_line(&​Loaded) -> String` serialises on one line with `", "` and `": "` separators.
- No callers outside the module's own tests are visible in the given source; the tests call `loads`, `dumps`, and `dumps_line`.

In `rust/gsd/src/pytext.rs`:

- `decode(&[u8]) -> Vec<​u32>` is the only `pub` function.
- Crate-visible items are the macros `space!`, `start!`, and `end!` (each expanding to a regex pattern string) and the functions `strip_points`, `encode`, `lines`, `strip`, `from_stdin`, and `universal_newlines`. `encode` is called by nothing in the given source; `from_stdin` calls `decode` internally.

## Contracts

In `rust/gsd/src/pyjson.rs`:

- Object keys sort by `Vec<​u32>` ordering through `BTreeMap`, in both `dumps` and `dumps_line`. Parsing into `Loaded::Object` inserts into a `BTreeMap`, so a repeated key keeps its last value.
- `write_string` escapes `"` and `\`, uses `\b \t \n \f \r`, emits `0x20..=0x7E` directly, emits other BMP points as `\uXXXX` with four lowercase hex digits, and splits points above `0xFFFF` into a surrogate pair of `\u` escapes. Empty arrays and objects render as `[]` and `{}` in `dumps`; non-empty containers are multi-line in `dumps` and single-line in `dumps_line`.
- `loads` accepts leading and trailing space, tab, newline, and carriage return, and returns `Malformed` if anything remains after the value. Nesting deeper than `MAX_DEPTH` (990) returns `TooDeep`. Unescaped string points below `0x20`, unknown escapes, and truncated input return `Malformed`.
- In `string`, a `\uXXXX` high surrogate followed by `\uXXXX` in the low-surrogate range is combined into one point above `0xFFFF`; otherwise the read position is restored and surrogates are kept as individual points.
- In `number`, a fraction or exponent with no digits is rewound and then rejected. Integer parts longer than `MAX_DIGITS` (4300 digits) return `Malformed`. `-0` is normalised to `"0"`; other integers keep their written form as `String`. `NaN`, `Infinity`, and `-Infinity` parse as floats.
- `float` writes `NaN` and signed `Infinity` literally, picks between two shortest forms by re-formatting at reduced precision when that parses back to the same value, uses exponent notation outside the exponent range `-4..16`, and otherwise writes fixed notation with a trailing `.0` when there is no fraction.

In `rust/gsd/src/pytext.rs`:

- `decode` maps each valid UTF-8 chunk to its characters and each invalid byte to `0xDC00 + byte`.
- `encode` maps `0xDC80..=0xDCFF` back to a byte and encodes other points as UTF-8, returning `None` if any point is not a valid `char` (which includes surrogates outside that range).
- `strip` and `strip_points` remove characters that are whitespace or in `\x1c..=\x1f`; points that are not valid `char`s are never stripped by `strip_points`.
- `lines` splits on `\n`, `\r`, `\x0b`, `\x0c`, `\x1c`–`\x1e`, `U+0085`, `U+2028`, and `U+2029`, treats `\r\n` as one break, and produces no trailing empty line for a final break or for empty input.
- `from_stdin` reads the first non-empty of `LC_ALL`, `LC_CTYPE`, `LANG`; with no such variable, or an exact value of `C`, `POSIX`, `C.UTF-8`, `C.utf8`, or `UTF-8`, it always returns `decode(data)`. Otherwise it returns `decode(data)` only if the data is valid UTF-8, else `None`.
- `universal_newlines` replaces `\r\n` with `\n` first, then remaining `\r` with `\n`.

## Connections

Both files depend only on the standard library in the given source: `rust/gsd/src/pyjson.rs` uses `std::collections::BTreeMap` and `std::fmt::Write`; `rust/gsd/src/pytext.rs` uses `std::env` and `str::utf8_chunks`. Neither file imports the other in the given source; the connection is the shared representation of text as `Vec<​u32>` code points, used by `decode`, `encode`, and `strip_points` in `rust/gsd/src/pytext.rs` and by `Value::Str`, object keys, `Loaded::Str`, and the `loads` input in `rust/gsd/src/pyjson.rs`.

## Review notes

- Check surrogate handling on both sides: lone surrogates preserved by `loads` and emitted by `write_string`, combined pairs in `string`, and `0xDC80..=0xDCFF`-only reversibility in `encode` against wider surrogate ranges elsewhere.
- Check boundary values against the visible tests in `rust/gsd/src/pyjson.rs`: 4300 versus 4301 integer digits, depth via 5000 `[`, `-0`, exponents at `1e16` and `1e-4`, and float halfway cases. `MAX_DEPTH` and `MAX_DIGITS` are bare constants whose change alters which inputs fail.
- Check float formatting changes carefully: `float` depends on Rust's `{:e}` and `{:.precision$e}` output and on string manipulation of the mantissa, so digit counts and sign handling are load-bearing.
- In `rust/gsd/src/pytext.rs`, only `decode` has a visible test; `encode`, `lines`, `strip`, `strip_points`, `from_stdin`, and `universal_newlines` have no test coverage in the given source. Changes to locale matching in `from_stdin` (exact string equality, first non-empty variable wins) or to the break set in `lines` are unverified by the shown tests.
- The macros in `rust/gsd/src/pytext.rs` expand to pattern text consumed elsewhere; their consumers are not in the given source, so changing the patterns cannot be checked from these files alone.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/pyjson.rs`
- `rust/gsd/src/pytext.rs`
