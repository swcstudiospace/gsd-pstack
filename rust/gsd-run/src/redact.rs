//! `core_contract.scrub(text, "[REDACTED]")` without a regex engine: the same patterns as
//! `core_contract.SECRET_PATTERNS`, applied in the same order.

use serde_json::Value;

const MARKER: &str = "[REDACTED]";

/// The end of a secret that starts at byte `at`, if one does.
type Matcher = fn(&str, usize) -> Option<usize>;

const PATTERNS: [Matcher; 8] = [
    github_token,
    github_pat,
    api_key_sk,
    aws_access_key,
    slack_token,
    private_key,
    jwt,
    bearer_token,
];

pub fn scrub(text: &str) -> String {
    PATTERNS
        .iter()
        .fold(text.to_string(), |text, &matcher| sweep(text, matcher))
}

/// `scrub` applied to every string in a JSON value, keys included.
pub fn scrub_value(value: Value) -> Value {
    match value {
        Value::String(s) => Value::String(scrub(&s)),
        Value::Array(items) => Value::Array(items.into_iter().map(scrub_value).collect()),
        Value::Object(map) => Value::Object(
            map.into_iter()
                .map(|(key, item)| (scrub(&key), scrub_value(item)))
                .collect(),
        ),
        other => other,
    }
}

/// Replaces each non-overlapping match, leftmost first. Every pattern starts with an ASCII byte,
/// so a match never starts or ends inside a character.
fn sweep(text: String, matcher: Matcher) -> String {
    let mut out = String::new();
    let mut copied = 0;
    let mut at = 0;
    while at < text.len() {
        match text
            .is_char_boundary(at)
            .then(|| matcher(&text, at))
            .flatten()
        {
            Some(end) => {
                out.push_str(&text[copied..at]);
                out.push_str(MARKER);
                copied = end;
                at = end;
            }
            None => at += 1,
        }
    }
    if copied == 0 {
        return text;
    }
    out.push_str(&text[copied..]);
    out
}

/// How many bytes from `from` on belong to `class`.
fn run(text: &[u8], from: usize, class: fn(u8) -> bool) -> usize {
    text.get(from..)
        .map_or(0, |rest| rest.iter().take_while(|&&b| class(b)).count())
}

fn preceded_by(text: &[u8], at: usize, class: fn(u8) -> bool) -> bool {
    at > 0 && class(text[at - 1])
}

/// `prefix` followed by at least `min` bytes of `class`.
fn prefixed(
    text: &[u8],
    at: usize,
    prefix: &[u8],
    class: fn(u8) -> bool,
    min: usize,
) -> Option<usize> {
    if !text[at..].starts_with(prefix) {
        return None;
    }
    let start = at + prefix.len();
    let length = run(text, start, class);
    (length >= min).then_some(start + length)
}

fn alnum(b: u8) -> bool {
    b.is_ascii_alphanumeric()
}

fn word(b: u8) -> bool {
    b.is_ascii_alphanumeric() || b == b'_'
}

fn token(b: u8) -> bool {
    b.is_ascii_alphanumeric() || b == b'_' || b == b'-'
}

fn upper_digit(b: u8) -> bool {
    b.is_ascii_uppercase() || b.is_ascii_digit()
}

fn slack(b: u8) -> bool {
    b.is_ascii_alphanumeric() || b == b'-'
}

fn github_token(text: &str, at: usize) -> Option<usize> {
    let b = text.as_bytes();
    match b[at..] {
        [b'g', b'h', b'p' | b'o' | b'u' | b's' | b'r', b'_', ..] if !preceded_by(b, at, alnum) => {
            prefixed(b, at, &b[at..at + 4], word, 20)
        }
        _ => None,
    }
}

fn github_pat(text: &str, at: usize) -> Option<usize> {
    let b = text.as_bytes();
    if preceded_by(b, at, alnum) {
        return None;
    }
    prefixed(b, at, b"github_pat_", word, 20)
}

fn api_key_sk(text: &str, at: usize) -> Option<usize> {
    let b = text.as_bytes();
    if preceded_by(b, at, token) {
        return None;
    }
    prefixed(b, at, b"sk-", token, 16)
}

fn aws_access_key(text: &str, at: usize) -> Option<usize> {
    let b = text.as_bytes();
    if preceded_by(b, at, upper_digit) {
        return None;
    }
    let found = prefixed(b, at, b"AKIA", upper_digit, 16)
        .or_else(|| prefixed(b, at, b"ASIA", upper_digit, 16));
    found.map(|_| at + 20)
}

fn slack_token(text: &str, at: usize) -> Option<usize> {
    let b = text.as_bytes();
    match b[at..] {
        [b'x', b'o', b'x', b'a'..=b'z', b'-', ..] if !preceded_by(b, at, slack) => {
            prefixed(b, at, &b[at..at + 5], slack, 10)
        }
        _ => None,
    }
}

/// The end of a `-----BEGIN ... PRIVATE KEY-----` (or `END`) line starting at `at`.
fn key_line(text: &[u8], at: usize, opening: &[u8]) -> Option<usize> {
    if !text[at..].starts_with(opening) {
        return None;
    }
    let start = at + opening.len();
    let end = start + run(text, start, |b| upper_digit(b) || b == b' ');
    (text[start..end].ends_with(b"PRIVATE KEY") && text[end..].starts_with(b"-----"))
        .then_some(end + 5)
}

/// Through the closing line, or to the end of the text when there is none.
fn private_key(text: &str, at: usize) -> Option<usize> {
    let b = text.as_bytes();
    let body = key_line(b, at, b"-----BEGIN ")?;
    Some(
        (body..b.len())
            .find_map(|i| key_line(b, i, b"-----END "))
            .unwrap_or(b.len()),
    )
}

fn jwt(text: &str, at: usize) -> Option<usize> {
    let b = text.as_bytes();
    let mut end = prefixed(b, at, b"eyJ", token, 8)?;
    for _ in 0..2 {
        end = prefixed(b, end, b".", token, 8)?;
    }
    Some(end)
}

fn bearer_token(text: &str, at: usize) -> Option<usize> {
    let b = text.as_bytes();
    if !b
        .get(at..at + 6)
        .is_some_and(|w| w.eq_ignore_ascii_case(b"bearer"))
    {
        return None;
    }
    if text[..at]
        .chars()
        .next_back()
        .is_some_and(|c| c.is_alphanumeric() || c == '_')
    {
        return None;
    }
    let space: usize = text[at + 6..]
        .chars()
        .take_while(|&c| c.is_whitespace() || ('\x1c'..='\x1f').contains(&c))
        .map(char::len_utf8)
        .sum();
    if space == 0 {
        return None;
    }
    let start = at + 6 + space;
    let length = run(b, start, |b| alnum(b) || b"._~+/-".contains(&b));
    let end = start + length;
    (length >= 20).then(|| end + run(b, end, |b| b == b'='))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn redacts_like_the_python_patterns() {
        let gh = format!("ghp_{}", "a".repeat(30));
        let text = format!("é token={gh} task-{} end", "b".repeat(20));
        assert_eq!(
            scrub(&text),
            format!("é token=[REDACTED] task-{} end", "b".repeat(20))
        );
    }
}
