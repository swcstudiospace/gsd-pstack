//! `json.dumps(value, indent=2, sort_keys=True)` with `ensure_ascii`, for values whose strings may hold
//! the lone surrogates of undecodable file names, which `serde_json` can't represent.

use std::collections::BTreeMap;
use std::fmt::Write;

pub enum Value {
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

#[cfg(test)]
mod tests {
    use super::*;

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
