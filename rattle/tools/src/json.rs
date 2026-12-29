// SPDX-License-Identifier: AGPL-3.0-or-later

//! Writes JSON as Python's `json.dumps(value, indent=2, sort_keys=True)` does, with `ensure_ascii`.

use std::collections::BTreeMap;

pub enum Value {
    /// The code points of a string. A lone surrogate is written as its own escape, as Python does.
    String(Vec<u32>),
    Integer(u64),
    Array(Vec<Value>),
    /// A `BTreeMap` keeps the keys in order.
    Object(BTreeMap<&'static str, Value>),
}

impl Value {
    pub fn ascii(text: &str) -> Value {
        Value::String(crate::text::decode(text.as_bytes()))
    }

    pub fn object<const N: usize>(entries: [(&'static str, Value); N]) -> Value {
        let mut map = BTreeMap::new();
        for (key, value) in entries {
            map.insert(key, value);
        }
        Value::Object(map)
    }
}

/// The text of `value`, without a final newline.
pub fn dumps(value: &Value) -> Vec<u8> {
    let mut out = Vec::new();
    write(&mut out, value, 0);
    out
}

fn write(out: &mut Vec<u8>, value: &Value, depth: usize) {
    match value {
        Value::String(points) => string(out, points),
        Value::Integer(number) => integer(out, *number),
        Value::Array(items) => {
            if items.is_empty() {
                out.extend_from_slice(b"[]");
                return;
            }
            out.push(b'[');
            let mut first = true;
            for item in items.iter() {
                separate(out, &mut first, depth + 1);
                write(out, item, depth + 1);
            }
            line(out, depth);
            out.push(b']');
        }
        Value::Object(entries) => {
            if entries.is_empty() {
                out.extend_from_slice(b"{}");
                return;
            }
            out.push(b'{');
            let mut first = true;
            for (key, item) in entries.iter() {
                separate(out, &mut first, depth + 1);
                string(out, &crate::text::decode(key.as_bytes()));
                out.extend_from_slice(b": ");
                write(out, item, depth + 1);
            }
            line(out, depth);
            out.push(b'}');
        }
    }
}

fn separate(out: &mut Vec<u8>, first: &mut bool, depth: usize) {
    if !*first {
        out.push(b',');
    }
    *first = false;
    line(out, depth);
}

fn line(out: &mut Vec<u8>, depth: usize) {
    out.push(b'\n');
    for _ in 0..depth {
        out.extend_from_slice(b"  ");
    }
}

fn integer(out: &mut Vec<u8>, mut number: u64) {
    let mut digits = [0u8; 20];
    let mut start = digits.len();
    loop {
        start -= 1;
        digits[start] = b'0' + (number % 10) as u8;
        number /= 10;
        if number == 0 {
            break;
        }
    }
    out.extend_from_slice(&digits[start..]);
}

fn string(out: &mut Vec<u8>, points: &[u32]) {
    out.push(b'"');
    for &point in points.iter() {
        match point {
            0x22 => out.extend_from_slice(b"\\\""),
            0x5C => out.extend_from_slice(b"\\\\"),
            0x08 => out.extend_from_slice(b"\\b"),
            0x09 => out.extend_from_slice(b"\\t"),
            0x0A => out.extend_from_slice(b"\\n"),
            0x0C => out.extend_from_slice(b"\\f"),
            0x0D => out.extend_from_slice(b"\\r"),
            0x20..=0x7E => out.push(point as u8),
            0..=0xFFFF => escape(out, point),
            _ => {
                let offset = point - 0x10000;
                escape(out, 0xD800 + (offset >> 10));
                escape(out, 0xDC00 + (offset & 0x3FF));
            }
        }
    }
    out.push(b'"');
}

fn escape(out: &mut Vec<u8>, unit: u32) {
    out.extend_from_slice(b"\\u");
    for shift in [12u32, 8, 4, 0] {
        out.push(crate::text::hex(((unit >> shift) & 0xF) as u8));
    }
}
