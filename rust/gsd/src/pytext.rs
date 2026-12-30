//! File names as Python sees them: UTF-8, where each byte that isn't part of a valid sequence becomes
//! the surrogate `U+DC00 + byte` (`errors="surrogateescape"`). Rust strings can't hold a surrogate, so a
//! decoded name is a list of code points, which also orders two names as Python orders them.

use std::sync::LazyLock;

use regex::Regex;

pub fn decode(bytes: &[u8]) -> Vec<u32> {
    let mut points = Vec::with_capacity(bytes.len());
    for chunk in bytes.utf8_chunks() {
        points.extend(chunk.valid().chars().map(u32::from));
        points.extend(chunk.invalid().iter().map(|&byte| 0xDC00 + u32::from(byte)));
    }
    points
}

/// Python's `\s` as a `regex` class: Unicode white space and the four information separators.
macro_rules! space {
    () => {
        r"[\s\x1c-\x1f]"
    };
}
pub(crate) use space;

/// Python's `\b`, written out: its word characters are letters, numbers and `_`, fewer than the
/// `regex` crate's.
macro_rules! start {
    () => {
        r"(?:^|(?-i:[^\p{L}\p{N}_]))"
    };
}
pub(crate) use start;
macro_rules! end {
    () => {
        r"(?:$|(?-i:[^\p{L}\p{N}_]))"
    };
}
pub(crate) use end;

static WORD: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"^[\p{L}\p{N}_]$").expect("the pattern is fixed"));
static DECIMAL: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"^\d$").expect("the pattern is fixed"));

/// Whether Python's `\w` takes the character: a letter, a number or `_`.
pub(crate) fn is_word(c: char) -> bool {
    WORD.is_match(c.encode_utf8(&mut [0; 4]))
}

/// Whether Python's `\d` takes the character: a decimal digit of any script.
pub(crate) fn is_decimal(c: char) -> bool {
    DECIMAL.is_match(c.encode_utf8(&mut [0; 4]))
}

/// The code points that Rust's Unicode tables give a case and that Python 3.11 and 3.12, on older
/// ones, leave as they are.
const NEWER_CASE: [(u32, u32); 22] = [
    (0x19B, 0x19B),
    (0x264, 0x264),
    (0x277, 0x277),
    (0x27C, 0x27C),
    (0x1C89, 0x1C8A),
    (0xA7CB, 0xA7CF),
    (0xA7D2, 0xA7D5),
    (0xA7DA, 0xA7DD),
    (0xA7E2, 0xA7E2),
    (0xAB4B, 0xAB4C),
    (0xAB6C, 0xAB6D),
    (0x10D50, 0x10D65),
    (0x10D70, 0x10D85),
    (0x16EA0, 0x16EB8),
    (0x16EBB, 0x16ED3),
    (0x1DF40, 0x1DF41),
    (0x1DF48, 0x1DF4B),
    (0x1DF4D, 0x1DF4E),
    (0x1DF51, 0x1DF52),
    (0x1DF68, 0x1DF6F),
    (0x1DF72, 0x1DF7F),
    (0x1DF95, 0x1DF95),
];

/// Whether Python 3.11 and 3.12 have no case for a character that Rust has one for.
pub(crate) fn newer_case(c: char) -> bool {
    let point = u32::from(c);
    NEWER_CASE
        .iter()
        .any(|&(from, to)| (from..=to).contains(&point))
}

/// `str.upper`
pub(crate) fn upper(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    for c in text.chars() {
        if newer_case(c) {
            out.push(c);
        } else {
            out.extend(c.to_uppercase());
        }
    }
    out
}

/// `str.lower`
pub(crate) fn lower(text: &str) -> String {
    let lowered = text.to_lowercase();
    if !text.chars().any(newer_case) {
        return lowered;
    }
    // The whole text is lowered first, for the final sigma, then the newer letters are put back.
    let mut lowered = lowered.chars();
    let mut out = String::with_capacity(text.len());
    for c in text.chars() {
        let taken = lowered.by_ref().take(c.to_lowercase().count());
        if newer_case(c) {
            taken.for_each(drop);
            out.push(c);
        } else {
            out.extend(taken);
        }
    }
    out
}

/// The value of one decimal digit of any script. The digits of a script are ten in a row, from zero.
pub(crate) fn digit(c: char) -> u64 {
    let is_digit = |point: u32| char::from_u32(point).is_some_and(is_decimal);
    let point = u32::from(c);
    let mut first = point;
    while first > 0 && is_digit(first - 1) {
        first -= 1;
    }
    u64::from((point - first) % 10)
}

/// `str.isspace` of one character, which is also what `str.strip` takes off.
pub(crate) fn is_space(c: char) -> bool {
    c.is_whitespace() || ('\x1c'..='\x1f').contains(&c)
}

/// `str.strip()` of a decoded name or a string from `json.loads`.
pub(crate) fn strip_points(mut points: &[u32]) -> &[u32] {
    let space = |point: &u32| char::from_u32(*point).is_some_and(is_space);
    while let Some((_, rest)) = points.split_first().filter(|(first, _)| space(first)) {
        points = rest;
    }
    while let Some((_, rest)) = points.split_last().filter(|(last, _)| space(last)) {
        points = rest;
    }
    points
}

/// The bytes a file name of these code points stands for, or `None` where Python can't encode it: a
/// surrogate that doesn't stand for a byte.
pub(crate) fn encode(points: &[u32]) -> Option<Vec<u8>> {
    let mut bytes = Vec::with_capacity(points.len());
    for &point in points {
        match point {
            0xDC80..=0xDCFF => bytes.push(u8::try_from(point - 0xDC00).ok()?),
            _ => {
                bytes.extend_from_slice(char::from_u32(point)?.encode_utf8(&mut [0; 4]).as_bytes())
            }
        }
    }
    Some(bytes)
}

/// `str.splitlines()`.
pub(crate) fn lines(text: &str) -> Vec<&str> {
    let breaks = |c: char| {
        matches!(
            c,
            '\n' | '\r'
                | '\x0b'
                | '\x0c'
                | '\x1c'
                | '\x1d'
                | '\x1e'
                | '\u{85}'
                | '\u{2028}'
                | '\u{2029}'
        )
    };
    let mut lines = Vec::new();
    let mut rest = text;
    while let Some(at) = rest.find(breaks) {
        lines.push(&rest[..at]);
        let mut after = at + rest[at..].chars().next().map_or(1, char::len_utf8);
        if rest[at..].starts_with("\r\n") {
            after += 1;
        }
        rest = &rest[after..];
    }
    if !rest.is_empty() {
        lines.push(rest);
    }
    lines
}

/// `str.strip()`.
pub(crate) fn strip(text: &str) -> &str {
    text.trim_matches(is_space)
}

/// Standard input as Python decodes it. Under the C and POSIX locales and `C.UTF-8`, which CI and
/// many agent shells have, a byte that isn't UTF-8 becomes a surrogate; under any other locale it
/// can't be read, which is `None`. Newlines are left as they are.
pub(crate) fn from_stdin(data: &[u8]) -> Option<Vec<u32>> {
    if forgiving_locale() || std::str::from_utf8(data).is_ok() {
        Some(decode(data))
    } else {
        None
    }
}

/// Whether Python's standard streams let undecodable bytes through (`surrogateescape`).
pub(crate) fn forgiving_locale() -> bool {
    let locale = ["LC_ALL", "LC_CTYPE", "LANG"]
        .iter()
        .find_map(|name| std::env::var_os(name).filter(|value| !value.is_empty()));
    locale.is_none_or(|locale| {
        ["C", "POSIX", "C.UTF-8", "C.utf8", "UTF-8"]
            .iter()
            .any(|name| locale == *name)
    })
}

/// Text as Python reads it from a file: `\r\n` and a lone `\r` are `\n`.
pub(crate) fn universal_newlines(text: &str) -> String {
    text.replace("\r\n", "\n").replace('\r', "\n")
}

/// `^[a-z0-9][a-z0-9_-]{0,40}$`, where `$` also stands before a last line end.
pub(crate) fn is_slug(text: &str) -> bool {
    let text = text.strip_suffix('\n').unwrap_or(text);
    let small = |c: char| c.is_ascii_lowercase() || c.is_ascii_digit();
    let mut chars = text.chars();
    chars.next().is_some_and(small)
        && chars.clone().count() <= 40
        && chars.all(|c| small(c) || c == '_' || c == '-')
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn each_undecodable_byte_is_one_surrogate() {
        assert_eq!(decode(b"a\xe2\x82A"), [0x61, 0xDCE2, 0xDC82, 0x41]);
        assert_eq!(decode(b"\xed\xa0\x80"), [0xDCED, 0xDCA0, 0xDC80]);
        assert_eq!(decode("é😀".as_bytes()), [0xE9, 0x1F600]);
    }
}
