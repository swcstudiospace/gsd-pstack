//! Python's `json`: `dumps(value, indent=2, sort_keys=True)` with `ensure_ascii`, and `loads`. Strings
//! may hold lone surrogates, from undecodable file names or `\ud800` escapes, which `serde_json` can't
//! represent.

use std::collections::{BTreeMap, BTreeSet};

pub enum Value {
    Null,
    Bool(bool),
    Int(u64),
    /// An integer too large for [`Value::Int`], as its decimal digits.
    Digits(String),
    Str(Vec<u32>),
    Array(Vec<Value>),
    /// Keys are code points too, so that they sort as Python sorts them.
    Object(BTreeMap<Vec<u32>, Value>),
    /// An object written in the order given, as `dumps` does without `sort_keys`.
    Ordered(Vec<(&'static str, Value)>),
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
    let mut out = Out::new(true);
    out.value(value, 0);
    // With `ensure_ascii` every code point written is ASCII.
    out.points.into_iter().filter_map(char::from_u32).collect()
}

/// `dumps` with `ensure_ascii=False`, as code points: only `"`, `\` and controls are escaped, so a
/// lone surrogate stays in the text for the caller to encode, or to fail on as Python would.
pub fn dumps_unicode(value: &Value) -> Vec<u32> {
    let mut out = Out::new(false);
    out.value(value, 0);
    out.points
}

/// JSON being written.
struct Out {
    points: Vec<u32>,
    ensure_ascii: bool,
}

impl Out {
    fn new(ensure_ascii: bool) -> Self {
        Self {
            points: Vec::new(),
            ensure_ascii,
        }
    }

    fn push(&mut self, c: char) {
        self.points.push(u32::from(c));
    }

    fn push_str(&mut self, text: &str) {
        self.points.extend(text.chars().map(u32::from));
    }

    fn value(&mut self, value: &Value, depth: usize) {
        match value {
            Value::Int(number) => self.push_str(&number.to_string()),
            Value::Digits(number) => self.push_str(number),
            Value::Null => self.push_str("null"),
            Value::Bool(true) => self.push_str("true"),
            Value::Bool(false) => self.push_str("false"),
            Value::Str(points) => self.string(points),
            Value::Array(items) if items.is_empty() => self.push_str("[]"),
            Value::Object(entries) if entries.is_empty() => self.push_str("{}"),
            Value::Ordered(entries) if entries.is_empty() => self.push_str("{}"),
            Value::Ordered(entries) => {
                self.push('{');
                for (index, (key, item)) in entries.iter().enumerate() {
                    self.separate(index, depth + 1);
                    self.string(&key.chars().map(u32::from).collect::<Vec<_>>());
                    self.push_str(": ");
                    self.value(item, depth + 1);
                }
                self.new_line(depth);
                self.push('}');
            }
            Value::Array(items) => {
                self.push('[');
                for (index, item) in items.iter().enumerate() {
                    self.separate(index, depth + 1);
                    self.value(item, depth + 1);
                }
                self.new_line(depth);
                self.push(']');
            }
            Value::Object(entries) => {
                self.push('{');
                for (index, (key, item)) in entries.iter().enumerate() {
                    self.separate(index, depth + 1);
                    self.string(key);
                    self.push_str(": ");
                    self.value(item, depth + 1);
                }
                self.new_line(depth);
                self.push('}');
            }
        }
    }

    fn separate(&mut self, index: usize, depth: usize) {
        if index > 0 {
            self.push(',');
        }
        self.new_line(depth);
    }

    fn new_line(&mut self, depth: usize) {
        self.push('\n');
        for _ in 0..depth {
            self.push_str("  ");
        }
    }

    fn string(&mut self, points: &[u32]) {
        self.push('"');
        for &point in points {
            match point {
                0x22 => self.push_str("\\\""),
                0x5C => self.push_str("\\\\"),
                0x08 => self.push_str("\\b"),
                0x09 => self.push_str("\\t"),
                0x0A => self.push_str("\\n"),
                0x0C => self.push_str("\\f"),
                0x0D => self.push_str("\\r"),
                0x20..=0x7E => self.points.push(point),
                0..0x20 => self.escape(point),
                _ if !self.ensure_ascii => self.points.push(point),
                0x7F..=0xFFFF => self.escape(point),
                _ => {
                    let offset = point - 0x10000;
                    self.escape(0xD800 + (offset >> 10));
                    self.escape(0xDC00 + (offset & 0x3FF));
                }
            }
        }
        self.push('"');
    }

    fn escape(&mut self, unit: u32) {
        self.push_str(&format!("\\u{unit:04x}"));
    }
}

/// What `json.loads` reads.
#[derive(Clone)]
pub enum Loaded {
    Null,
    Bool(bool),
    /// An integer as `str` writes it, of any size.
    Int(String),
    Float(f64),
    Str(Vec<u32>),
    Array(Vec<Loaded>),
    /// A key given twice keeps its last value, as in a `dict`.
    Object(BTreeMap<Vec<u32>, Loaded>),
}

#[derive(Debug, PartialEq, Eq)]
pub enum LoadError {
    /// What `json.loads` rejects with a `ValueError`: what it says, and the code point it points at.
    /// An integer with too many digits has no place.
    Malformed { message: String, at: Option<usize> },
    /// Nested so deeply that Python raises `RecursionError`. Where that starts depends on the Python
    /// version; this is where 3.11 does.
    TooDeep,
}

const MAX_DEPTH: usize = 990;

/// The most digits Python 3.11 and later turn into an integer.
const MAX_DIGITS: usize = 4300;

/// `json.loads` of decoded text, with its additions to JSON: `NaN`, `Infinity` and lone surrogates.
/// The text is code points, because what Python is given can hold surrogates of its own.
pub fn loads(text: &[u32]) -> Result<Loaded, LoadError> {
    if text.first() == Some(&0xFEFF) {
        return fail("Unexpected UTF-8 BOM (decode using utf-8-sig)", 0);
    }
    let mut reader = Reader { text, at: 0 };
    let value = reader.value(0)?;
    reader.space();
    if reader.at == text.len() {
        Ok(value)
    } else {
        fail("Extra data", reader.at)
    }
}

/// The keys of the object under `name` in a document that [`loads`] has read as an object, in the
/// order that a `dict` lists them: where each was first written. [`Loaded`] doesn't keep that order.
pub fn member_keys(text: &[u32], name: &str) -> Vec<Vec<u32>> {
    keys_at(text, &[name])
}

/// The same for an object deeper down, named by the members that lead to it.
pub fn keys_at(text: &[u32], path: &[&str]) -> Vec<Vec<u32>> {
    let path: Vec<Vec<u32>> = path
        .iter()
        .map(|name| name.chars().map(u32::from).collect())
        .collect();
    let mut reader = Reader { text, at: 0 };
    keys_below(&mut reader, &path, 0).unwrap_or_default()
}

/// Reads the value at the reader and gives the keys of the object that `path` leads to within it, or
/// nothing where the value can't be read on.
fn keys_below(reader: &mut Reader<'_>, path: &[Vec<u32>], depth: usize) -> Option<Vec<Vec<u32>>> {
    let mut keys = Vec::new();
    if !reader.next_is("{") {
        reader.value(depth).ok()?;
        return Some(keys);
    }
    let mut seen = BTreeSet::new();
    while let Some(member) = reader.key() {
        match path.split_first() {
            None => {
                if seen.insert(member.clone()) {
                    keys.push(member);
                }
                reader.value(depth + 1).ok()?;
            }
            // A member given twice keeps its last value, so every one of them is looked at.
            Some((name, rest)) if *name == member => {
                keys = keys_below(reader, rest, depth + 1)?;
            }
            Some(_) => {
                reader.value(depth + 1).ok()?;
            }
        }
        if !reader.next_is(",") {
            break;
        }
    }
    reader.next_is("}");
    Some(keys)
}

fn fail<T>(message: &str, at: usize) -> Result<T, LoadError> {
    Err(LoadError::Malformed {
        message: message.to_owned(),
        at: Some(at),
    })
}

/// A `ValueError` of [`loads`] as `str` writes it.
pub fn explain(text: &[u32], message: &str, at: Option<usize>) -> String {
    let Some(at) = at else {
        return message.to_owned();
    };
    let before = &text[..at.min(text.len())];
    let newline = u32::from(b'\n');
    let line = 1 + before.iter().filter(|&&point| point == newline).count();
    let column = 1 + before
        .iter()
        .rev()
        .take_while(|&&point| point != newline)
        .count();
    format!("{message}: line {line} column {column} (char {at})")
}

struct Reader<'a> {
    text: &'a [u32],
    at: usize,
}

impl Reader<'_> {
    /// The next character if it is ASCII, which is all that JSON's own syntax is made of.
    fn peek(&self) -> Option<u8> {
        let point = *self.text.get(self.at)?;
        u8::try_from(point).ok().filter(u8::is_ascii)
    }

    fn space(&mut self) {
        while matches!(self.peek(), Some(b' ' | b'\t' | b'\n' | b'\r')) {
            self.at += 1;
        }
    }

    fn take(&mut self, expected: &str) -> bool {
        let end = self.at + expected.len();
        let found = self
            .text
            .get(self.at..end)
            .is_some_and(|next| next.iter().copied().eq(expected.bytes().map(u32::from)));
        if found {
            self.at = end;
        }
        found
    }

    /// Past white space, the next character if it is `expected`.
    fn next_is(&mut self, expected: &str) -> bool {
        self.space();
        self.take(expected)
    }

    /// The next member's name, past its colon, or nothing where no member stands.
    fn key(&mut self) -> Option<Vec<u32>> {
        self.space();
        if self.peek() != Some(b'"') {
            return None;
        }
        let key = self.string().ok()?;
        self.next_is(":").then_some(key)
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
                        return fail("Expecting ',' delimiter", self.at);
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
                        return fail("Expecting property name enclosed in double quotes", self.at);
                    }
                    let key = self.string()?;
                    if !self.next_is(":") {
                        return fail("Expecting ':' delimiter", self.at);
                    }
                    entries.insert(key, self.value(depth + 1)?);
                    if self.next_is("}") {
                        return Ok(Loaded::Object(entries));
                    }
                    if !self.take(",") {
                        return fail("Expecting ',' delimiter", self.at);
                    }
                }
            }
            _ if self.take("null") => Ok(Loaded::Null),
            _ if self.take("true") => Ok(Loaded::Bool(true)),
            _ if self.take("false") => Ok(Loaded::Bool(false)),
            _ if self.take("NaN") => Ok(Loaded::Float(f64::NAN)),
            _ if self.take("Infinity") => Ok(Loaded::Float(f64::INFINITY)),
            _ if self.take("-Infinity") => Ok(Loaded::Float(f64::NEG_INFINITY)),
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
        let start = self.at;
        self.take("-");
        let digits = if self.take("0") { 1 } else { self.digits() };
        if digits == 0 {
            return fail("Expecting value", start);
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
        let written: String = self.text[start..self.at]
            .iter()
            .filter_map(|&point| char::from_u32(point))
            .collect();
        if !whole {
            let Ok(number) = written.parse() else {
                return fail("Expecting value", start);
            };
            return Ok(Loaded::Float(number));
        }
        if digits > MAX_DIGITS {
            return Err(LoadError::Malformed {
                message: format!(
                    "Exceeds the limit ({MAX_DIGITS} digits) for integer string conversion: value \
                     has {digits} digits; use sys.set_int_max_str_digits() to increase the limit"
                ),
                at: None,
            });
        }
        let written = if written == "-0" {
            "0".to_owned()
        } else {
            written
        };
        Ok(Loaded::Int(written))
    }

    /// Four hexadecimal digits. `escape` is where their `u` stands.
    fn unit(&mut self, escape: usize) -> Result<u32, LoadError> {
        let unit = self.text.get(self.at..self.at + 4).and_then(|hex| {
            hex.iter().try_fold(0, |unit, &point| {
                Some(unit * 16 + char::from_u32(point)?.to_digit(16)?)
            })
        });
        self.at += 4;
        // CPython wants a character after the four digits, so it says this and not "unterminated".
        match unit {
            Some(unit) if self.at < self.text.len() => Ok(unit),
            _ => fail("Invalid \\uXXXX escape", escape),
        }
    }

    fn string(&mut self) -> Result<Vec<u32>, LoadError> {
        let begin = self.at;
        let unterminated = || fail("Unterminated string starting at", begin);
        self.at += 1;
        let mut points = Vec::new();
        loop {
            let Some(&point) = self.text.get(self.at) else {
                return unterminated();
            };
            self.at += 1;
            match point {
                0x22 => return Ok(points),
                0..0x20 => return fail("Invalid control character at", self.at - 1),
                0x5C => {}
                _ => {
                    points.push(point);
                    continue;
                }
            }
            if self.at == self.text.len() {
                return unterminated();
            }
            let backslash = self.at - 1;
            let escape = self.peek();
            self.at += 1;
            points.push(u32::from(match escape {
                Some(b'"') => '"',
                Some(b'\\') => '\\',
                Some(b'/') => '/',
                Some(b'b') => '\x08',
                Some(b'f') => '\x0c',
                Some(b'n') => '\n',
                Some(b'r') => '\r',
                Some(b't') => '\t',
                Some(b'u') => {
                    let mut point = self.unit(self.at - 1)?;
                    // A high surrogate and a low one written after it are one character.
                    let after = self.at;
                    if (0xD800..0xDC00).contains(&point)
                        && after + 6 < self.text.len()
                        && self.take("\\u")
                    {
                        match self.unit(after + 1)? {
                            low @ 0xDC00..0xE000 => {
                                point = 0x10000 + ((point - 0xD800) << 10) + (low - 0xDC00);
                            }
                            _ => self.at = after,
                        }
                    }
                    points.push(point);
                    continue;
                }
                _ => return fail("Invalid \\escape", backslash),
            }));
        }
    }
}

/// `json.dumps(value, sort_keys=True)`: one line, with a space after each `,` and `:`.
pub fn dumps_line(value: &Loaded) -> String {
    let mut out = Out::new(true);
    out.line(value, ", ", ": ");
    out.points.into_iter().filter_map(char::from_u32).collect()
}

/// `json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)`, or nothing for a
/// value that holds `NaN` or an infinity, which Python then refuses.
pub fn dumps_canonical(value: &Loaded) -> Option<String> {
    fn finite(value: &Loaded) -> bool {
        match value {
            Loaded::Float(number) => number.is_finite(),
            Loaded::Array(items) => items.iter().all(finite),
            Loaded::Object(entries) => entries.values().all(finite),
            _ => true,
        }
    }
    finite(value).then(|| {
        let mut out = Out::new(true);
        out.line(value, ",", ":");
        out.points.into_iter().filter_map(char::from_u32).collect()
    })
}

/// `json.dumps(value, indent=2, sort_keys=True)` of a value that was read.
pub fn dumps_indented(value: &Loaded) -> String {
    let mut out = Out::new(true);
    out.indented(value, 0);
    out.points.into_iter().filter_map(char::from_u32).collect()
}

impl Out {
    fn indented(&mut self, value: &Loaded, depth: usize) {
        match value {
            Loaded::Array(items) if !items.is_empty() => {
                self.push('[');
                for (index, item) in items.iter().enumerate() {
                    self.separate(index, depth + 1);
                    self.indented(item, depth + 1);
                }
                self.new_line(depth);
                self.push(']');
            }
            Loaded::Object(entries) if !entries.is_empty() => {
                self.push('{');
                for (index, (key, item)) in entries.iter().enumerate() {
                    self.separate(index, depth + 1);
                    self.string(key);
                    self.push_str(": ");
                    self.indented(item, depth + 1);
                }
                self.new_line(depth);
                self.push('}');
            }
            // Anything else is written the same on one line.
            other => self.line(other, ",", ": "),
        }
    }

    fn line(&mut self, value: &Loaded, comma: &str, colon: &str) {
        match value {
            Loaded::Null => self.push_str("null"),
            Loaded::Bool(true) => self.push_str("true"),
            Loaded::Bool(false) => self.push_str("false"),
            Loaded::Int(number) => self.push_str(number),
            Loaded::Float(number) => self.push_str(&float(*number)),
            Loaded::Str(points) => self.string(points),
            Loaded::Array(items) => {
                self.push('[');
                for (index, item) in items.iter().enumerate() {
                    if index > 0 {
                        self.push_str(comma);
                    }
                    self.line(item, comma, colon);
                }
                self.push(']');
            }
            Loaded::Object(entries) => {
                self.push('{');
                for (index, (key, item)) in entries.iter().enumerate() {
                    if index > 0 {
                        self.push_str(comma);
                    }
                    self.string(key);
                    self.push_str(colon);
                    self.line(item, comma, colon);
                }
                self.push('}');
            }
        }
    }
}

/// A float as `json.dumps` writes it: `float.__repr__`, the shortest digits that read back, with an
/// exponent below `1e-4` and from `1e16` on.
pub(crate) fn float(number: f64) -> String {
    if number.is_nan() {
        return "NaN".to_owned();
    }
    if number.is_infinite() {
        let sign = if number < 0.0 { "-" } else { "" };
        return format!("{sign}Infinity");
    }
    let shortest = format!("{number:e}");
    // Where two shortest forms are equally near, Python takes the even one and `{:e}` need not.
    // Rounding the exact value to as many digits takes the even one too.
    let digits = shortest.split('e').next().unwrap_or_default();
    let precision = digits.chars().filter(char::is_ascii_digit).count() - 1;
    let even = format!("{number:.precision$e}");
    let shortest = if even.parse() == Ok(number) {
        even
    } else {
        shortest
    };
    let (mantissa, exponent) = shortest.split_once('e').unwrap_or((&shortest, "0"));
    let exponent: i32 = exponent.parse().unwrap_or_default();
    if !(-4..16).contains(&exponent) {
        let sign = if exponent < 0 { '-' } else { '+' };
        return format!("{mantissa}e{sign}{:02}", exponent.unsigned_abs());
    }
    let (sign, mantissa) = match mantissa.strip_prefix('-') {
        Some(mantissa) => ("-", mantissa),
        None => ("", mantissa),
    };
    let digits: String = mantissa.chars().filter(|&c| c != '.').collect();
    match usize::try_from(exponent) {
        Ok(exponent) if exponent + 1 < digits.len() => {
            let (whole, fraction) = digits.split_at(exponent + 1);
            format!("{sign}{whole}.{fraction}")
        }
        Ok(exponent) => format!("{sign}{digits:0<width$}.0", width = exponent + 1),
        Err(_) => {
            let zeros = "0".repeat(exponent.unsigned_abs() as usize - 1);
            format!("{sign}0.{zeros}{digits}")
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn read(text: &str) -> Result<Loaded, LoadError> {
        loads(&text.chars().map(u32::from).collect::<Vec<_>>())
    }

    fn string(text: &str) -> Option<Vec<u32>> {
        match read(text) {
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
            assert!(read(good).is_ok(), "{good}");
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
            assert!(
                matches!(read(bad), Err(LoadError::Malformed { .. })),
                "{bad}"
            );
        }
        assert_eq!(read(&"[".repeat(5000)).err(), Some(LoadError::TooDeep));
    }

    #[test]
    fn says_what_python_says() {
        for (given, said) in [
            ("", "Expecting value: line 1 column 1 (char 0)"),
            ("[1,]", "Expecting value: line 1 column 4 (char 3)"),
            (
                "{\"a\":1,\n}",
                "Expecting property name enclosed in double quotes: line 2 column 1 (char 8)",
            ),
            (
                "{\"a\" 1}",
                "Expecting ':' delimiter: line 1 column 6 (char 5)",
            ),
            ("[1 2]", "Expecting ',' delimiter: line 1 column 4 (char 3)"),
            ("01", "Extra data: line 1 column 2 (char 1)"),
            (
                "\"ab",
                "Unterminated string starting at: line 1 column 1 (char 0)",
            ),
            (
                "\"\\",
                "Unterminated string starting at: line 1 column 1 (char 0)",
            ),
            ("\"\\q\"", "Invalid \\escape: line 1 column 2 (char 1)"),
            (
                "\"\\u0041",
                "Invalid \\uXXXX escape: line 1 column 3 (char 2)",
            ),
            (
                "\"\t\"",
                "Invalid control character at: line 1 column 2 (char 1)",
            ),
        ] {
            let points: Vec<u32> = given.chars().map(u32::from).collect();
            let Err(LoadError::Malformed { message, at }) = loads(&points) else {
                panic!("{given}");
            };
            assert_eq!(explain(&points, &message, at), said, "{given}");
        }
    }

    #[test]
    fn dumps_one_line_as_python() {
        let line = |text: &str| read(text).map(|value| dumps_line(&value)).ok();
        for (given, written) in [
            (r#"{"b":[],"a":{}}"#, r#"{"a": {}, "b": []}"#),
            (
                "[-0, 12345678901234567890123, true, null]",
                "[0, 12345678901234567890123, true, null]",
            ),
            (
                "[1.0, -0.0, 1e16, 1.5e-05, 0.0001, 123.456, 1e15]",
                "[1.0, -0.0, 1e+16, 1.5e-05, 0.0001, 123.456, 1000000000000000.0]",
            ),
            ("[NaN, -Infinity, 1e999]", "[NaN, -Infinity, Infinity]"),
            // Exactly halfway between two forms of the same length.
            (
                "[-2076194495335598.25, 19657848128154.8125]",
                "[-2076194495335598.2, 19657848128154.812]",
            ),
        ] {
            assert_eq!(line(given).as_deref(), Some(written), "{given}");
        }
    }

    #[test]
    fn keeps_non_ascii_when_asked() {
        let value = Value::Array(vec![Value::Str(vec![
            0x22, 0x7F, 0xE9, 0x1F600, 0xDCFF, 0x01,
        ])]);
        let expected: Vec<u32> = [
            0x5B, 0x0A, 0x20, 0x20, 0x22, 0x5C, 0x22, 0x7F, 0xE9, 0x1F600, 0xDCFF,
        ]
        .into_iter()
        .chain("\\u0001\"\n]".chars().map(u32::from))
        .collect();
        assert_eq!(dumps_unicode(&value), expected);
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
