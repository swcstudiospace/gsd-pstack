//! A Python `re` pattern that isn't fixed in the code, as a `schema` file can hold one. It covers the
//! part of the syntax that the `regex` crate can be made to match exactly as `re.search` does, and
//! turns everything else away: a wrong answer is worse than none.

use regex::Regex;

pub(crate) struct Pattern {
    regex: Regex,
    /// Whether the pattern tells U+FFFD, which stands in for a surrogate in the text searched, from
    /// a surrogate: it names that character, or has a range over the surrogates.
    names_replacement: bool,
}

const REPLACEMENT: u32 = 0xFFFD;

/// The most times `{m,n}` may repeat here.
const MAX_REPEAT: u32 = 1000;

// Python's classes. `\s` is `str.isspace`, `\w` is `str.isalnum` and `_`.
const DIGIT: &str = r"\p{Nd}";
const NOT_DIGIT: &str = r"\P{Nd}";
const WORD: &str = r"[\p{L}\p{N}_]";
const NOT_WORD: &str = r"[^\p{L}\p{N}_]";
const SPACE: &str =
    r"[\t-\r\x1c-\x20\x85\xa0\x{1680}\x{2000}-\x{200a}\x{2028}\x{2029}\x{202f}\x{205f}\x{3000}]";
const NOT_SPACE: &str =
    r"[^\t-\r\x1c-\x20\x85\xa0\x{1680}\x{2000}-\x{200a}\x{2028}\x{2029}\x{202f}\x{205f}\x{3000}]";

enum Atom {
    One(u32),
    Class(&'static str),
    /// `\b` and the like, which match no character and can't be repeated.
    Anchor,
}

/// Whether `re.compile` takes the pattern, or `None` where that can't be told. Nothing is matched, so
/// it may also hold what is only matched differently here, as `\b` is.
pub(crate) fn compiles(pattern: &[u32]) -> Option<()> {
    let pattern: Vec<char> = pattern
        .iter()
        .map(|&point| char::from_u32(point))
        .collect::<Option<_>>()?;
    Reader {
        pattern: &pattern,
        at: 0,
        written: String::new(),
        names_replacement: false,
        syntax_only: true,
    }
    .read()
}

impl Pattern {
    /// The pattern, or `None` if it can't be matched as Python would.
    pub(crate) fn new(pattern: &[u32]) -> Option<Self> {
        let pattern: Vec<char> = pattern
            .iter()
            .map(|&point| char::from_u32(point))
            .collect::<Option<_>>()?;
        let mut reader = Reader {
            pattern: &pattern,
            at: 0,
            written: String::new(),
            names_replacement: false,
            syntax_only: false,
        };
        reader.read()?;
        Some(Self {
            regex: Regex::new(&reader.written).ok()?,
            names_replacement: reader.names_replacement,
        })
    }

    /// Whether `re.search` finds it in the text, or `None` where that can't be told.
    pub(crate) fn search(&self, text: &[u32]) -> Option<bool> {
        let mut surrogates = false;
        let text: String = text
            .iter()
            .map(|&point| {
                char::from_u32(point).unwrap_or_else(|| {
                    surrogates = true;
                    char::REPLACEMENT_CHARACTER
                })
            })
            .collect();
        if surrogates && self.names_replacement {
            return None;
        }
        Some(self.regex.is_match(&text))
    }
}

struct Reader<'a> {
    pattern: &'a [char],
    at: usize,
    written: String,
    names_replacement: bool,
    /// Only asked whether the pattern compiles.
    syntax_only: bool,
}

impl Reader<'_> {
    fn next(&mut self) -> Option<char> {
        let c = self.pattern.get(self.at).copied();
        self.at += usize::from(c.is_some());
        c
    }

    fn peek(&self) -> Option<char> {
        self.pattern.get(self.at).copied()
    }

    fn take(&mut self, expected: char) -> bool {
        let found = self.peek() == Some(expected);
        self.at += usize::from(found);
        found
    }

    fn read(&mut self) -> Option<()> {
        let mut depth = 0usize;
        // Whether what was just read can be repeated.
        let mut repeatable = false;
        while let Some(c) = self.next() {
            repeatable = match c {
                '\\' => {
                    let atom = self.escape(false)?;
                    self.atom(&atom);
                    !matches!(atom, Atom::Anchor)
                }
                '.' => {
                    self.written.push('.');
                    true
                }
                '^' => {
                    self.written.push_str(r"\A");
                    false
                }
                // Python's `$` also matches before a newline that ends the text. It is only taken
                // where nothing follows it, so that the newline can be matched in its place.
                '$' => {
                    if !self.syntax_only && (depth > 0 || !matches!(self.peek(), None | Some('|')))
                    {
                        return None;
                    }
                    self.written.push_str(r"(?:\n?\z)");
                    false
                }
                '|' => {
                    self.written.push('|');
                    false
                }
                '(' => {
                    if self.take('?') && !self.take(':') {
                        return None;
                    }
                    if self.peek() == Some('*') {
                        return None;
                    }
                    depth += 1;
                    self.written.push_str("(?:");
                    false
                }
                ')' => {
                    depth = depth.checked_sub(1)?;
                    self.written.push(')');
                    true
                }
                '*' | '+' | '?' => {
                    if !repeatable {
                        return None;
                    }
                    self.written.push(c);
                    self.lazy();
                    false
                }
                '{' => {
                    if !repeatable {
                        return None;
                    }
                    self.repeat()?;
                    self.lazy();
                    false
                }
                '[' => {
                    self.class()?;
                    true
                }
                _ => {
                    self.atom(&Atom::One(u32::from(c)));
                    true
                }
            };
        }
        (depth == 0).then_some(())
    }

    /// A `?` after a repeat changes what is captured, never whether there is a match.
    fn lazy(&mut self) {
        if self.take('?') {
            self.written.push('?');
        }
    }

    fn count(&mut self) -> Option<u32> {
        let mut count = None;
        while let Some(digit) = self.peek().and_then(|c| c.to_digit(10)) {
            let so_far = count.unwrap_or(0) * 10 + digit;
            if so_far > MAX_REPEAT {
                return None;
            }
            count = Some(so_far);
            self.at += 1;
        }
        count
    }

    /// `{m}`, `{m,}` or `{m,n}`, after the brace. Python reads other braces as text, or as `{,n}`.
    fn repeat(&mut self) -> Option<()> {
        let least = self.count()?;
        let most = if self.take(',') {
            if self.peek() == Some('}') {
                None
            } else {
                Some(self.count()?)
            }
        } else {
            Some(least)
        };
        if !self.take('}') || most.is_some_and(|most| most < least) {
            return None;
        }
        let most = most.map_or_else(String::new, |most| most.to_string());
        self.written.push_str(&format!("{{{least},{most}}}"));
        Some(())
    }

    fn atom(&mut self, atom: &Atom) {
        match atom {
            // Written by number, so that nothing means more to the crate than it did to Python.
            Atom::One(point) => {
                self.names_replacement |= *point == REPLACEMENT;
                self.written.push_str(&format!(r"\x{{{point:x}}}"));
            }
            Atom::Class(class) => self.written.push_str(class),
            Atom::Anchor => {}
        }
    }

    fn escape(&mut self, in_class: bool) -> Option<Atom> {
        Some(match self.next()? {
            // In a class `\b` is a backspace.
            'b' if self.syntax_only && in_class => Atom::One(0x08),
            'b' | 'B' | 'A' | 'Z' if self.syntax_only && !in_class => Atom::Anchor,
            'd' => Atom::Class(DIGIT),
            'D' => Atom::Class(NOT_DIGIT),
            'w' => Atom::Class(WORD),
            'W' => Atom::Class(NOT_WORD),
            's' => Atom::Class(SPACE),
            'S' => Atom::Class(NOT_SPACE),
            'a' => Atom::One(0x07),
            'f' => Atom::One(0x0C),
            'n' => Atom::One(0x0A),
            'r' => Atom::One(0x0D),
            't' => Atom::One(0x09),
            'v' => Atom::One(0x0B),
            c if c.is_ascii() && !c.is_ascii_alphanumeric() => Atom::One(u32::from(c)),
            _ => return None,
        })
    }

    /// The rest of `[...]`, where `[`, `&&` and the like are only text.
    fn class(&mut self) -> Option<()> {
        self.written.push('[');
        if self.take('^') {
            self.written.push('^');
        }
        let mut first = true;
        loop {
            let c = self.next()?;
            if c == ']' && !first {
                break;
            }
            first = false;
            let atom = match c {
                '\\' => self.escape(true)?,
                _ => Atom::One(u32::from(c)),
            };
            if self.peek() != Some('-') || self.pattern.get(self.at + 1) == Some(&']') {
                self.atom(&atom);
                continue;
            }
            self.at += 1;
            let last = match self.next()? {
                '\\' => self.escape(true)?,
                c => Atom::One(u32::from(c)),
            };
            let (Atom::One(from), Atom::One(to)) = (atom, last) else {
                return None;
            };
            if from > to {
                return None;
            }
            let over_surrogates = from <= 0xDFFF && to >= 0xD800;
            self.names_replacement |= over_surrogates || (from..=to).contains(&REPLACEMENT);
            self.written
                .push_str(&format!(r"\x{{{from:x}}}-\x{{{to:x}}}"));
        }
        self.written.push(']');
        Some(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn points(text: &str) -> Vec<u32> {
        text.chars().map(u32::from).collect()
    }

    fn search(pattern: &str, text: &str) -> Option<bool> {
        Pattern::new(&points(pattern))?.search(&points(text))
    }

    #[test]
    fn matches_as_python_searches() {
        for (pattern, text, found) in [
            (r"^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$", "a.b\n", true),
            (r"^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$", "a\n\n", false),
            (r"a$|b", "xa\n", true),
            (r"^\d{2,}$", "1\u{664}", true),
            (r"\s", "\u{1c}", true),
            (r"^\w$", "\u{301}", false),
            (r"[[a&&b]", "&", true),
            (r"^[]x-]+$", "]-x", true),
            (r"a}", "a}", true),
        ] {
            assert_eq!(search(pattern, text), Some(found), "{pattern} {text:?}");
        }
    }

    #[test]
    fn compiling_takes_anchors_but_no_repeat_of_one() {
        for pattern in [r"\bfsm\b", r"(a$)b", r"[\b]", r"\Aa\Z", r"x.*\.y"] {
            assert!(compiles(&points(pattern)).is_some(), "{pattern}");
        }
        for pattern in [r"\b*", "(", r"[\B]", r"\q", "a**"] {
            assert!(compiles(&points(pattern)).is_none(), "{pattern}");
        }
    }

    #[test]
    fn turns_away_what_it_cant_match_exactly() {
        for pattern in [
            "(", "a)", "a**", "a*+", "*a", "^*", "a{,2}", "a{", "a{2,1}", "a$b", "(a$)", r"\b",
            r"\1", r"\x41", "(?=a)", "(?i)a", "(*a)", "[a", r"[\d-z]", "[z-a]", "a{1001}",
        ] {
            assert!(Pattern::new(&points(pattern)).is_none(), "{pattern}");
        }
        let replacement = Pattern::new(&points("\u{fffd}")).map(|found| found.search(&[0xD800]));
        assert_eq!(replacement, Some(None));
        let range =
            Pattern::new(&points("[^\u{d7ff}-\u{e000}]")).map(|found| found.search(&[0xD800]));
        assert_eq!(range, Some(None));
    }
}
