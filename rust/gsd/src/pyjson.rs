//! Python's `json`: `dumps(value, indent=2, sort_keys=True)` with `ensure_ascii`, and `loads`. Strings
//! may hold lone surrogates, from undecodable file names or `\ud800` escapes, which `serde_json` can't
//! represent.

use std::collections::BTreeMap;
use std::fmt::Write;

pub enum Value {
    Null,
    Bool(bool),
    Int(u64),
    Str(Vec<u32>),
    Array(Vec<Value>),
    /// Keys are code points too, so that they sort as Python sorts them.
    Object(BTreeMap<Vec<u32>, Value>),
}

impl Value {
    pub fn text(text: &str) -> Self {
        Self::Str(text.chars().map(u32::from).collect())
    }

    pub fn count(count: usize) -> Self {
        Self::Int(count as u64)
    }

    pub fn object<const N: usize>(entries: [(&str, Value); N]) -> Self {
        Self::Object(
            entries
                .into_iter()
                .map(|(key, value)| (key.chars().map(u32::from).collect(), value))
                .collect(),
        )
    }
}

pub fn dumps(value: &Value) -> String {
    let mut out = String::new();
    write_value(&mut out, value, 0);
    out
}

fn write_value(out: &mut String, value: &Value, depth: usize) {
    match value {
        Value::Int(number) => {
            let _ = write!(out, "{number}");
        }
        Value::Null => out.push_str("null"),
        Value::Bool(true) => out.push_str("true"),
        Value::Bool(false) => out.push_str("false"),
        Value::Str(points) => write_string(out, points.iter().copied()),
        Value::Array(items) if items.is_empty() => out.push_str("[]"),
        Value::Object(entries) if entries.is_empty() => out.push_str("{}"),
        Value::Array(items) => {
            out.push('[');
            for (index, item) in items.iter().enumerate() {
                separate(out, index, depth + 1);
                write_value(out, item, depth + 1);
            }
            new_line(out, depth);
            out.push(']');
        }
        Value::Object(entries) => {
            out.push('{');
            for (index, (key, item)) in entries.iter().enumerate() {
                separate(out, index, depth + 1);
                write_string(out, key.iter().copied());
                out.push_str(": ");
                write_value(out, item, depth + 1);
            }
            new_line(out, depth);
            out.push('}');
        }
    }
}

fn separate(out: &mut String, index: usize, depth: usize) {
    if index > 0 {
        out.push(',');
    }
    new_line(out, depth);
}

fn new_line(out: &mut String, depth: usize) {
    out.push('\n');
    for _ in 0..depth {
        out.push_str("  ");
    }
}

fn write_string(out: &mut String, points: impl Iterator<Item = u32>) {
    out.push('"');
    for point in points {
        match point {
            0x22 => out.push_str("\\\""),
            0x5C => out.push_str("\\\\"),
            0x08 => out.push_str("\\b"),
            0x09 => out.push_str("\\t"),
            0x0A => out.push_str("\\n"),
            0x0C => out.push_str("\\f"),
            0x0D => out.push_str("\\r"),
            0x20..=0x7E => out.extend(char::from_u32(point)),
            0..=0xFFFF => escape(out, point),
            _ => {
                let offset = point - 0x10000;
                escape(out, 0xD800 + (offset >> 10));
                escape(out, 0xDC00 + (offset & 0x3FF));
            }
        }
    }
    out.push('"');
}

fn escape(out: &mut String, unit: u32) {
    let _ = write!(out, "\\u{unit:04x}");
}

/// What `json.loads` reads. A number's value is not kept: nothing ported so far looks at one.
pub enum Loaded {
    Null,
    Bool(bool),
    Number,
    Str(Vec<u32>),
    Array(Vec<Loaded>),
    /// A key given twice keeps its last value, as in a `dict`.
    Object(BTreeMap<Vec<u32>, Loaded>),
}

#[derive(Debug, PartialEq, Eq)]
pub enum LoadError {
    /// What `json.loads` rejects with a `ValueError`.
    Malformed,
    /// Nested so deeply that Python raises `RecursionError`. Where that starts depends on the Python
    /// version; this is where 3.11 does.
    TooDeep,
}

const MAX_DEPTH: usize = 990;

/// The most digits Python 3.11 and later turn into an integer.
const MAX_DIGITS: usize = 4300;

/// `json.loads` of decoded text, with its additions to JSON: `NaN`, `Infinity` and lone surrogates.
pub fn loads(text: &str) -> Result<Loaded, LoadError> {
    let mut reader = Reader { text, at: 0 };
    let value = reader.value(0)?;
    reader.space();
    if reader.at == text.len() {
        Ok(value)
    } else {
        Err(LoadError::Malformed)
    }
}

struct Reader<'a> {
    text: &'a str,
    at: usize,
}

impl Reader<'_> {
    fn peek(&self) -> Option<u8> {
        self.text.as_bytes().get(self.at).copied()
    }

    fn space(&mut self) {
        while matches!(self.peek(), Some(b' ' | b'\t' | b'\n' | b'\r')) {
            self.at += 1;
        }
    }

    fn take(&mut self, expected: &str) -> bool {
        let found = self.text.as_bytes()[self.at..].starts_with(expected.as_bytes());
        if found {
            self.at += expected.len();
        }
        found
    }

    /// Past white space, the next character if it is `expected`.
    fn next_is(&mut self, expected: &str) -> bool {
        self.space();
        self.take(expected)
    }

    fn value(&mut self, depth: usize) -> Result<Loaded, LoadError> {
        if depth > MAX_DEPTH {
            return Err(LoadError::TooDeep);
        }
        self.space();
        match self.peek() {
            Some(b'"') => Ok(Loaded::Str(self.string()?)),
            Some(b'[') => {
                self.at += 1;
                let mut items = Vec::new();
                if self.next_is("]") {
                    return Ok(Loaded::Array(items));
                }
                loop {
                    items.push(self.value(depth + 1)?);
                    if self.next_is("]") {
                        return Ok(Loaded::Array(items));
                    }
                    if !self.take(",") {
                        return Err(LoadError::Malformed);
                    }
                }
            }
            Some(b'{') => {
                self.at += 1;
                let mut entries = BTreeMap::new();
                if self.next_is("}") {
                    return Ok(Loaded::Object(entries));
                }
                loop {
                    self.space();
                    if self.peek() != Some(b'"') {
                        return Err(LoadError::Malformed);
                    }
                    let key = self.string()?;
                    if !self.next_is(":") {
                        return Err(LoadError::Malformed);
                    }
                    entries.insert(key, self.value(depth + 1)?);
                    if self.next_is("}") {
                        return Ok(Loaded::Object(entries));
                    }
                    if !self.take(",") {
                        return Err(LoadError::Malformed);
                    }
                }
            }
            _ if self.take("null") => Ok(Loaded::Null),
            _ if self.take("true") => Ok(Loaded::Bool(true)),
            _ if self.take("false") => Ok(Loaded::Bool(false)),
            _ if self.take("NaN") || self.take("Infinity") || self.take("-Infinity") => {
                Ok(Loaded::Number)
            }
            _ => self.number(),
        }
    }

    fn digits(&mut self) -> usize {
        let start = self.at;
        while self.peek().is_some_and(|byte| byte.is_ascii_digit()) {
            self.at += 1;
        }
        self.at - start
    }

    fn number(&mut self) -> Result<Loaded, LoadError> {
        self.take("-");
        let digits = if self.take("0") { 1 } else { self.digits() };
        if digits == 0 {
            return Err(LoadError::Malformed);
        }
        let mut whole = true;
        // A fraction or an exponent counts only when complete; otherwise it is left to be rejected.
        let before = self.at;
        if self.take(".") {
            if self.digits() == 0 {
                self.at = before;
            } else {
                whole = false;
            }
        }
        let before = self.at;
        if self.take("e") || self.take("E") {
            if !self.take("+") {
                self.take("-");
            }
            if self.digits() == 0 {
                self.at = before;
            } else {
                whole = false;
            }
        }
        if whole && digits > MAX_DIGITS {
            return Err(LoadError::Malformed);
        }
        Ok(Loaded::Number)
    }

    /// Four hexadecimal digits.
    fn unit(&mut self) -> Result<u32, LoadError> {
        let hex = self.text.as_bytes().get(self.at..self.at + 4);
        let unit = hex.and_then(|hex| {
            hex.iter().try_fold(0, |unit, &byte| {
                Some(unit * 16 + char::from(byte).to_digit(16)?)
            })
        });
        self.at += 4;
        unit.ok_or(LoadError::Malformed)
    }

    fn string(&mut self) -> Result<Vec<u32>, LoadError> {
        self.at += 1;
        let mut points = Vec::new();
        loop {
            let character = self.text[self.at..]
                .chars()
                .next()
                .ok_or(LoadError::Malformed)?;
            self.at += character.len_utf8();
            match character {
                '"' => return Ok(points),
                '\0'..='\x1f' => return Err(LoadError::Malformed),
                '\\' => {}
                _ => {
                    points.push(u32::from(character));
                    continue;
                }
            }
            let escape = self.peek().ok_or(LoadError::Malformed)?;
            self.at += 1;
            points.push(u32::from(match escape {
                b'"' => '"',
                b'\\' => '\\',
                b'/' => '/',
                b'b' => '\x08',
                b'f' => '\x0c',
                b'n' => '\n',
                b'r' => '\r',
                b't' => '\t',
                b'u' => {
                    let mut point = self.unit()?;
                    // A high surrogate and a low one written after it are one character.
                    let after = self.at;
                    if (0xD800..0xDC00).contains(&point) && self.take("\\u") {
                        match self.unit()? {
                            low @ 0xDC00..0xE000 => {
                                point = 0x10000 + ((point - 0xD800) << 10) + (low - 0xDC00);
                            }
                            _ => self.at = after,
                        }
                    }
                    points.push(point);
                    continue;
                }
                _ => return Err(LoadError::Malformed),
            }));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn string(text: &str) -> Option<Vec<u32>> {
        match loads(text) {
            Ok(Loaded::Str(points)) => Some(points),
            _ => None,
        }
    }

    #[test]
    fn loads_as_python() {
        assert_eq!(string(r#""\ud83d\ude00""#), Some(vec![0x1F600]));
        assert_eq!(
            string(r#""\ud800\ud800x""#),
            Some(vec![0xD800, 0xD800, 0x78])
        );
        for good in [
            " [1, -0.5e+3, NaN, -Infinity, {\"a\": null}] ",
            &"9".repeat(4300),
        ] {
            assert!(loads(good).is_ok(), "{good}");
        }
        for bad in [
            "",
            "[1,]",
            "{\"a\":1,}",
            "01",
            "1.",
            "-",
            "\"\t\"",
            "\u{feff}1",
            &"9".repeat(4301),
        ] {
            assert_eq!(loads(bad).err(), Some(LoadError::Malformed), "{bad}");
        }
        assert_eq!(loads(&"[".repeat(5000)).err(), Some(LoadError::TooDeep));
    }

    #[test]
    fn matches_python() {
        let value = Value::object([
            ("b", Value::Array(Vec::new())),
            (
                "a",
                Value::Array(vec![Value::Int(1), Value::Str(vec![0x7F, 0x1F600, 0xDCFF])]),
            ),
        ]);
        assert_eq!(
            dumps(&value),
            "{\n  \"a\": [\n    1,\n    \"\\u007f\\ud83d\\ude00\\udcff\"\n  ],\n  \"b\": []\n}"
        );
    }
}
