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
