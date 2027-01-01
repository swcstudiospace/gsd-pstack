//! The part of `omp-plugin/scripts/core_contract.py` that the ports use: `scrub`, which masks every
//! value that is shaped like a secret.

use std::sync::LazyLock;

use regex::Regex;

/// What Python's `_mask_until_stable` gives for text that never settles.
const WITHHELD: &str = "[redacted:unstable]";

/// A pattern of `SECRET_PATTERNS`. A look-behind, which the `regex` crate lacks, is the characters
/// that may not stand before a match.
struct Secret {
    pattern: Regex,
    behind: fn(char) -> bool,
}

static SECRETS: LazyLock<[Secret; 7]> = LazyLock::new(|| {
    let secret = |pattern: &str, behind: fn(char) -> bool| Secret {
        pattern: Regex::new(pattern).expect("the patterns are fixed and tested"),
        behind,
    };
    let anything: fn(char) -> bool = |_| false;
    let alphanumeric: fn(char) -> bool = |c| c.is_ascii_alphanumeric();
    [
        // GitHub token and fine-grained token.
        secret(r"gh[pousr]_[A-Za-z0-9_]{20,}", alphanumeric),
        secret(r"github_pat_[A-Za-z0-9_]{20,}", alphanumeric),
        secret(r"sk-[A-Za-z0-9_\-]{16,}", |c| {
            c.is_ascii_alphanumeric() || c == '_' || c == '-'
        }),
        secret(r"(?:AKIA|ASIA)[A-Z0-9]{16}", |c| {
            c.is_ascii_uppercase() || c.is_ascii_digit()
        }),
        secret(r"xox[a-z]-[A-Za-z0-9\-]{10,}", |c| {
            c.is_ascii_alphanumeric() || c == '-'
        }),
        // A private key; without its END line, everything that follows.
        secret(
            concat!(
                r"(?s)-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----.*?-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----",
                r"|-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----.*"
            ),
            anything,
        ),
        secret(
            r"eyJ[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]{3,}(?:\.[A-Za-z0-9_\-]*)+",
            anything,
        ),
    ]
});

/// A bearer token. Python's case-blind `[A-Za-z]` also takes the dotted and dotless `i`.
static BEARER: LazyLock<Secret> = LazyLock::new(|| Secret {
    pattern: Regex::new(r"(?i:bearer[\s\x1c-\x1f]+[A-Za-z0-9._~+/\-İı]{20,}=*)")
        .expect("the pattern is fixed and tested"),
    behind: |c| c.is_ascii_alphanumeric() || c == '_',
});

/// Whether any pattern of `SECRET_PATTERNS` matches.
pub(crate) fn has_secret(text: &str) -> bool {
    SECRETS.iter().chain([&*BEARER]).any(|secret| {
        let mut found = false;
        substitute(
            text,
            &secret.pattern,
            |before, _| before.is_some_and(secret.behind),
            |_| {
                found = true;
                String::new()
            },
        );
        found
    })
}

/// `private_key`, which `cursor-brief` also applies across lines.
pub(crate) fn private_key() -> &'static Regex {
    &SECRETS[5].pattern
}

/// Every match of `pattern` that `behind` doesn't turn down for the character before it, replaced
/// by what `with` makes of it, as `re.sub` walks the text.
pub(crate) fn substitute(
    text: &str,
    pattern: &Regex,
    behind: impl Fn(Option<char>, &str) -> bool,
    mut with: impl FnMut(&regex::Captures<'_>) -> String,
) -> String {
    let mut out = String::with_capacity(text.len());
    let (mut copied, mut from) = (0, 0);
    while let Some(found) = pattern.captures_at(text, from) {
        let whole = found.get(0).map_or(0..0, |m| m.range());
        let before = text[..whole.start].chars().next_back();
        if behind(before, &text[whole.clone()]) {
            // Not here: Python tries again from the next character.
            from = whole.start + text[whole.start..].chars().next().map_or(1, char::len_utf8);
            continue;
        }
        out.push_str(&text[copied..whole.start]);
        out.push_str(&with(&found));
        (copied, from) = (whole.end, whole.end);
    }
    out.push_str(&text[copied..]);
    out
}

/// `scrub`: every match of every secret pattern replaced by `marker`, until nothing changes.
pub(crate) fn scrub(text: &str, marker: &str) -> String {
    let mut text = text.to_owned();
    for _ in 0..10 {
        let new = SECRETS
            .iter()
            .chain([&*BEARER])
            .fold(text.clone(), |text, secret| {
                substitute(
                    &text,
                    &secret.pattern,
                    |before, _| before.is_some_and(secret.behind),
                    |_| marker.to_owned(),
                )
            });
        if new == text {
            return text;
        }
        text = new;
    }
    WITHHELD.to_owned()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn masks_each_shape_of_secret() {
        let key = "a".repeat(20);
        for (text, masked) in [
            (format!("x ghp_{key} y"), "x # y".to_owned()),
            (format!("xghp_{key}"), format!("xghp_{key}")),
            (format!("sk-{key}"), "#".to_owned()),
            (format!("-sk-{key}"), format!("-sk-{key}")),
            (format!("BEARER  {key}=="), "#".to_owned()),
            (
                concat!(
                    "a -----BEGIN ",
                    "PRIVATE KEY-----\nx\n-----END PRIVATE KEY----- b"
                )
                .to_owned(),
                "a # b".to_owned(),
            ),
        ] {
            assert_eq!(scrub(&text, "#"), masked, "{text}");
        }
    }
}
