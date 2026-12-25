//! Python-compatible text: `json.dumps(indent=2)` (ASCII-escaped) and `repr`/`str`, so records and
//! messages match runner.py byte for byte. Numbers keep the text they were read with.

use std::io::{self, Write};

use serde_json::Value;
use serde_json::ser::{Formatter, PrettyFormatter};

struct AsciiPretty<'a>(PrettyFormatter<'a>);

macro_rules! forward {
    ($($name:ident($($arg:ident: $ty:ty),*);)*) => {$(
        fn $name<W: ?Sized + Write>(&mut self, w: &mut W $(, $arg: $ty)*) -> io::Result<()> {
            self.0.$name(w $(, $arg)*)
        }
    )*};
}

impl Formatter for AsciiPretty<'_> {
    forward! {
        begin_array();
        end_array();
        begin_array_value(first: bool);
        end_array_value();
        begin_object();
        end_object();
        begin_object_key(first: bool);
        begin_object_value();
        end_object_value();
    }

    fn write_string_fragment<W: ?Sized + Write>(
        &mut self,
        w: &mut W,
        fragment: &str,
    ) -> io::Result<()> {
        let mut units = [0u16; 2];
        let mut rest = fragment;
        // Python's `ensure_ascii` escapes DEL as well as everything above it.
        while let Some(at) = rest.find(|c: char| c >= '\u{7f}') {
            w.write_all(&rest.as_bytes()[..at])?;
            let c = rest[at..].chars().next().expect("found above");
            for unit in c.encode_utf16(&mut units) {
                write!(w, "\\u{unit:04x}")?;
            }
            rest = &rest[at + c.len_utf8()..];
        }
        w.write_all(rest.as_bytes())
    }
}

/// `json.dumps(value, indent=2)`.
pub fn dumps(value: &Value) -> String {
    let mut out = Vec::new();
    let mut serializer =
        serde_json::Serializer::with_formatter(&mut out, AsciiPretty(PrettyFormatter::new()));
    serde::Serialize::serialize(value, &mut serializer)
        .expect("a JSON value serialises into memory");
    String::from_utf8(out).expect("the formatter writes ASCII")
}

/// `repr()` of the value Python reads from this JSON.
pub fn repr(value: &Value) -> String {
    match value {
        Value::Null => "None".into(),
        Value::Bool(true) => "True".into(),
        Value::Bool(false) => "False".into(),
        Value::Number(n) => n.to_string(),
        Value::String(s) => repr_str(s),
        Value::Array(items) => format!(
            "[{}]",
            items.iter().map(repr).collect::<Vec<_>>().join(", ")
        ),
        Value::Object(map) => format!(
            "{{{}}}",
            map.iter()
                .map(|(k, v)| format!("{}: {}", repr_str(k), repr(v)))
                .collect::<Vec<_>>()
                .join(", ")
        ),
    }
}

pub fn repr_str(s: &str) -> String {
    repr_bytes(s.as_bytes())
}

/// `repr()` of the string Python decodes these bytes to with `surrogateescape`, as it does argv.
pub fn repr_bytes(bytes: &[u8]) -> String {
    let quote = if bytes.contains(&b'\'') && !bytes.contains(&b'"') {
        '"'
    } else {
        '\''
    };
    let mut out = String::from(quote);
    for chunk in bytes.utf8_chunks() {
        for c in chunk.valid().chars() {
            match c {
                '\\' => out.push_str("\\\\"),
                '\n' => out.push_str("\\n"),
                '\r' => out.push_str("\\r"),
                '\t' => out.push_str("\\t"),
                c if c == quote => {
                    out.push('\\');
                    out.push(c);
                }
                c if printable(c) => out.push(c),
                c => {
                    let code = u32::from(c);
                    out.push_str(&match code {
                        ..=0xff => format!("\\x{code:02x}"),
                        0x100..=0xffff => format!("\\u{code:04x}"),
                        _ => format!("\\U{code:08x}"),
                    });
                }
            }
        }
        for byte in chunk.invalid() {
            out.push_str(&format!("\\udc{byte:02x}"));
        }
    }
    out.push(quote);
    out
}

/// `str.isprintable()` for one character: controls, separators other than the space, format,
/// private-use characters and noncharacters are not. Other unassigned code points count as
/// printable: which those are depends on the Unicode version of the Python being matched.
fn printable(c: char) -> bool {
    c == ' '
        || !(c.is_control()
            || c.is_whitespace()
            // The last two code points of every plane are never assigned.
            || u32::from(c) & 0xfffe == 0xfffe
            || matches!(u32::from(c),
                0xad | 0x600..=0x605 | 0x61c | 0x6dd | 0x70f | 0x890..=0x891 | 0x8e2 | 0x180e
                | 0x200b..=0x200f | 0x202a..=0x202e | 0x2060..=0x2064 | 0x2066..=0x206f
                | 0xe000..=0xf8ff | 0xfdd0..=0xfdef | 0xfeff | 0xfff9..=0xfffb
                | 0x110bd | 0x110cd | 0x13430..=0x1343f | 0x1bca0..=0x1bca3 | 0x1d173..=0x1d17a
                | 0xe0001 | 0xe0020..=0xe007f | 0xf0000..=0x10ffff))
}

/// `str()` of the value: a string as it is, anything else as its `repr`.
pub fn str_of(value: &Value) -> String {
    match value {
        Value::String(s) => s.clone(),
        other => repr(other),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn dumps_matches_python() {
        let value = json!({"a": [1, {}, []], "é😀": "line\n\u{7f}"});
        let expected = "{\n  \"a\": [\n    1,\n    {},\n    []\n  ],\n  \"\\u00e9\\ud83d\\ude00\": \"line\\n\\u007f\"\n}";
        assert_eq!(dumps(&value), expected);
    }

    #[test]
    fn repr_matches_python() {
        assert_eq!(
            repr(&json!(["a", null, true, {"k": "it's"}])),
            "['a', None, True, {'k': \"it's\"}]"
        );
        assert_eq!(repr_str("\u{1fffe}\u{2ffff}"), "'\\U0001fffe\\U0002ffff'");
        assert_eq!(repr_bytes(b"caf\xe9'"), "\"caf\\udce9'\"");
    }
}
