//! Files read as the scripts read them, with what Python says where one can't be read.

use std::fs;
use std::io;
use std::os::unix::ffi::OsStrExt;
use std::path::Path;
use std::sync::LazyLock;

use regex::Regex;

use crate::pyjson::{self, LoadError, Loaded};
use crate::pytext::{self, universal_newlines};

/// Python's `str`, which may hold surrogates.
type Text = Vec<u32>;

fn text(value: &str) -> Text {
    value.chars().map(u32::from).collect()
}

/// Characters that `repr` writes as escapes: the `C` and `Z` categories, but for the space.
static UNPRINTABLE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"^[\p{C}\p{Z}]$").expect("the pattern is fixed"));

/// `repr` of a string.
pub(crate) fn quote(points: &[u32], out: &mut Text) {
    let (single, double) = (u32::from('\''), u32::from('"'));
    let mark = if points.contains(&single) && !points.contains(&double) {
        double
    } else {
        single
    };
    out.push(mark);
    for &point in points {
        let shown = char::from_u32(point);
        let escape = match shown {
            Some('\\') => r"\\".to_owned(),
            Some('\t') => r"\t".to_owned(),
            Some('\n') => r"\n".to_owned(),
            Some('\r') => r"\r".to_owned(),
            _ if point == mark => format!("\\{}", char::from(u8::try_from(mark).unwrap_or(b'\''))),
            Some(c) if c == ' ' || !UNPRINTABLE.is_match(c.encode_utf8(&mut [0; 4])) => {
                out.push(point);
                continue;
            }
            _ if point < 0x100 => format!("\\x{point:02x}"),
            _ if point < 0x1_0000 => format!("\\u{point:04x}"),
            _ => format!("\\U{point:08x}"),
        };
        out.extend(escape.chars().map(u32::from));
    }
    out.push(mark);
}

/// A path as `str` shows it, with the bytes that aren't UTF-8 as surrogates.
fn decoded(path: &Path) -> Text {
    pytext::decode(path.as_os_str().as_bytes())
}

/// An `OSError` as `str` writes it.
pub(crate) fn os_error(error: &io::Error, path: &Path) -> Text {
    let said = error.to_string();
    let said = said.split(" (os error ").next().unwrap_or_default();
    let number = error.raw_os_error().unwrap_or_default();
    let mut out = text(&format!("[Errno {number}] {said}: "));
    quote(&decoded(path), &mut out);
    out
}

/// A `UnicodeDecodeError` of UTF-8 as `str` writes it.
fn decode_error(data: &[u8], error: std::str::Utf8Error) -> Text {
    let start = error.valid_up_to();
    let byte = data.get(start).copied().unwrap_or_default();
    let (length, why) = match error.error_len() {
        None => (data.len() - start, "unexpected end of data"),
        Some(1) if matches!(byte, 0x80..=0xC1 | 0xF5..=0xFF) => (1, "invalid start byte"),
        Some(length) => (length, "invalid continuation byte"),
    };
    let place = if length == 1 {
        format!("byte 0x{byte:02x} in position {start}")
    } else {
        format!("bytes in position {start}-{}", start + length - 1)
    };
    text(&format!("'utf-8' codec can't decode {place}: {why}"))
}

/// `path.read_text(encoding="utf-8")`, or what its exception says.
pub(crate) fn read_text(path: &Path) -> Result<String, Text> {
    let data = fs::read(path).map_err(|error| os_error(&error, path))?;
    decode(&data)
}

/// The bytes of a file as `read_text` decodes them, or what its `UnicodeDecodeError` says.
pub(crate) fn decode(data: &[u8]) -> Result<String, Text> {
    match std::str::from_utf8(data) {
        Ok(decoded) => Ok(universal_newlines(decoded)),
        Err(error) => Err(decode_error(data, error)),
    }
}

/// `json.loads` of [`read_text`], or what its `ValueError` or `OSError` says. The error is a document
/// nested so deeply that Python raises `RecursionError`, which no script here catches.
pub(crate) fn read_json(path: &Path) -> Result<Result<Loaded, Text>, LoadError> {
    let points = match read_text(path) {
        Ok(read) => text(&read),
        Err(said) => return Ok(Err(said)),
    };
    match pyjson::loads(&points) {
        Ok(value) => Ok(Ok(value)),
        Err(LoadError::Malformed { message, at }) => {
            Ok(Err(text(&pyjson::explain(&points, &message, at))))
        }
        Err(too_deep @ LoadError::TooDeep) => Err(too_deep),
    }
}
