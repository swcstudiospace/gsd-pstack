//! `core_contract.scrub(text, "[REDACTED]")` without a regex engine: the same patterns as
//! `core_contract.SECRET_PATTERNS`, applied in the same order until nothing changes.

use serde_json::Value;

const MARKER: &str = "[REDACTED]";

/// Replaces text that never settles, as `core_contract._WITHHELD` does.
const WITHHELD: &str = "[redacted:unstable]";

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
    let mut text = text.to_string();
    // A replacement can expose a match that an earlier pattern passed over.
    for _ in 0..10 {
        let mut changed = false;
        for matcher in PATTERNS {
            if let Some(masked) = sweep(&text, matcher) {
                text = masked;
                changed = true;
            }
        }
        if !changed {
            return text;
        }
    }
    WITHHELD.to_string()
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
/// so a match never starts or ends inside a character. `None` when nothing matches.
fn sweep(text: &str, matcher: Matcher) -> Option<String> {
    let mut out = String::new();
    let mut copied = 0;
    let mut at = 0;
    while at < text.len() {
        match text
            .is_char_boundary(at)
            .then(|| matcher(text, at))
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
        return None;
    }
    out.push_str(&text[copied..]);
    Some(out)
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

/// The end of a `-----BEGIN ... PRIVATE KEY-----` (PGP: `... PRIVATE KEY BLOCK`) or `END` line at `at`.
fn key_line(text: &[u8], at: usize, opening: &[u8]) -> Option<usize> {
    if !text[at..].starts_with(opening) {
        return None;
    }
    let start = at + opening.len();
    let end = start + run(text, start, |b| upper_digit(b) || b == b' ');
    let label = &text[start..end];
    ((label.ends_with(b"PRIVATE KEY") || label.ends_with(b"PRIVATE KEY BLOCK"))
        && text[end..].starts_with(b"-----"))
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
    let header = prefixed(b, at, b"eyJ", token, 5)?;
    let payload = prefixed(b, header, b".", token, 3)?;
    // One or more further segments, possibly empty: a signature, or the rest of a JWE.
    let mut end = prefixed(b, payload, b".", token, 0)?;
    while let Some(next) = prefixed(b, end, b".", token, 0) {
        end = next;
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
    if preceded_by(b, at, word) {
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
    // Python's `(?i)` makes `[A-Za-z]` also match these four letters, and counts characters.
    let (count, length) = text[start..]
        .chars()
        .take_while(|&c| {
            c.is_ascii_alphanumeric() || "._~+/-\u{130}\u{131}\u{17f}\u{212a}".contains(c)
        })
        .fold((0, 0), |(count, length), c| {
            (count + 1, length + c.len_utf8())
        });
    let end = start + length;
    (count >= 20).then(|| end + run(b, end, |b| b == b'='))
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

    #[test]
    fn redacts_short_and_many_part_jwts() {
        let short = format!("eyJ{}.abc.", "k".repeat(5));
        let jwe = format!("eyJ{}.abc.d..e", "k".repeat(5));
        assert_eq!(
            scrub(&format!("{short} {jwe} end")),
            "[REDACTED] [REDACTED] end"
        );
    }

    #[test]
    fn redacts_bearer_tokens_with_case_folded_letters() {
        let token = format!("{}\u{130}\u{131}\u{17f}\u{212a}", "a".repeat(16));
        assert_eq!(scrub(&format!("Bearer {token} end")), "[REDACTED] end");
    }

    #[test]
    fn keeps_the_python_boundaries() {
        let token = format!("bearer {}", "d".repeat(24));
        assert_eq!(
            scrub(&format!("é{token} x_{token}")),
            format!("é[REDACTED] x_{token}")
        );
        // An access key id is 20 characters; what follows it stays.
        assert_eq!(
            scrub(&format!("AKIA{}TAIL", "D".repeat(16))),
            "[REDACTED]TAIL"
        );
        let begin = format!("{0}BEGIN RSA PRIVATE KEY{0}", "-".repeat(5));
        let end = format!("{0}END RSA PRIVATE KEY{0}", "-".repeat(5));
        assert_eq!(scrub(&format!("a {begin}\nMII\n{end} z")), "a [REDACTED] z");
        assert_eq!(scrub(&format!("a {begin}\nMII z")), "a [REDACTED]");
        let begin = format!("{0}BEGIN PGP PRIVATE KEY BLOCK{0}", "-".repeat(5));
        let end = format!("{0}END PGP PRIVATE KEY BLOCK{0}", "-".repeat(5));
        assert_eq!(scrub(&format!("a {begin}\nMII\n{end} z")), "a [REDACTED] z");
    }

    #[test]
    fn repeats_until_no_match_is_left() {
        let glued = format!("AKIA{}ghp_{}", "D4".repeat(8), "j".repeat(20));
        assert_eq!(scrub(&glued), "[REDACTED][REDACTED]");
    }
}
