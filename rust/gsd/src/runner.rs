//! `runner`: the subcommand dispatch and enforcement core, as `runner.py` runs it.
//!
//! The runner is the single writer of its run records under `<repo>/.gsd/`: it resolves a
//! prompt (or an explicit `--tool`) to a registry tool, records the run before any work
//! happens, and gates the run lifecycle. Record files, claim files and the selection log
//! are written byte for byte as the script writes them (insertion key order kept, never
//! sorted), and a record written by one implementation is read and transitioned by the
//! other. The continuum mirror is not carried: on a host without a continuum plane the
//! script does not mirror either, and its output then matches this engine's (see the
//! changelog). The Substrate receipt is likewise inert unless `SUBSTRATE_CAPTURE_TOOLS`
//! enables it in the script; this port never sends one.

use std::collections::HashSet;
use std::fs::{self, File, OpenOptions};
use std::io::{Read, Write};
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::os::unix::fs::{FileExt, OpenOptionsExt};
use std::path::{Component, Path, PathBuf};
use std::process::ExitCode;
use std::time::{SystemTime, UNIX_EPOCH};

use crate::core_contract;
use crate::files;
use crate::fsio;
use crate::poteto_explain;
use crate::pyjson::{self, Loaded};
use crate::pyread;
use crate::pytext;
use crate::pytime;
use crate::superpowers;
use crate::tool_registry;

pub const EXIT_OK: u8 = 0;
pub const EXIT_FALLBACK: u8 = 1;
pub const EXIT_USAGE: u8 = 2;
pub const EXIT_BLOCKED: u8 = 3;
pub const EXIT_COMPLETE: u8 = 4;

const STATE_ROOT: &str = ".gsd";
const DISPATCH_DIR: &str = "_dispatch";
const ACTIVE_CLAIM_NAME: &str = "active.json";
const FALLBACK_TOOL: &str = "workbook-select";
const REDACTED: &str = "[REDACTED]";

pub const TERMINAL: &[&str] = &["done", "blocked", "failed"];
const TRANSITIONS: &[(&str, &[&str])] = &[
    ("selected", &["running", "blocked", "failed", "parked-hitl"]),
    (
        "running",
        &["verifying", "blocked", "failed", "parked-hitl"],
    ),
    ("verifying", &["done", "running", "blocked", "failed"]),
    ("parked-hitl", &["running", "blocked", "failed"]),
    ("done", &[]),
    ("blocked", &[]),
    ("failed", &[]),
];

/// A string as Python holds it: code points, surrogates included.
type Text = Vec<u32>;

fn points(text: &str) -> Text {
    text.chars().map(u32::from).collect()
}

fn string(points: &[u32]) -> String {
    points
        .iter()
        .map(|&point| char::from_u32(point).unwrap_or('\u{fffd}'))
        .collect()
}

/// `repr` of a string, as the runner's messages write one.
fn repr_str(value: &str) -> String {
    let mut quoted = Vec::new();
    pyread::quote(&points(value), &mut quoted);
    string(&quoted)
}

/// A command-line word as the runner sees it (the `poteto_explain` reading): each
/// surrogate the shell's decoding left becomes `?`, as `str.encode("utf-8", "replace")`
/// writes it.
fn word(bytes: &[u8]) -> String {
    poteto_explain::word(bytes)
}

// ---------------------------------------------------------------------------
// Failures: the script's `RunnerError`, `GateRefused`, and the `ValueError` /
// `OSError` texts its `main` reports the same way.
// ---------------------------------------------------------------------------

#[derive(Debug)]
pub enum Fail {
    /// `RunnerError`: a usage-level failure (bad run id, unknown tool, corrupt record).
    Runner(String),
    /// `GateRefused`: the enforcement core refused the requested write or transition.
    Gate(String),
    /// A `ValueError` or `OSError` whose text is already what Python would print.
    Said(String),
}

type Outcome<T> = Result<T, Fail>;

fn runner_error(message: String) -> Fail {
    Fail::Runner(message)
}

fn os_fail(error: &std::io::Error, path: &Path) -> Fail {
    Fail::Said(string(&pyread::os_error(error, path)))
}

// ---------------------------------------------------------------------------
// Ordered JSON: `json` values that keep the order their keys were written in,
// as a Python `dict` does. `pyjson::Loaded` sorts, which the record contract
// forbids, so records, payloads and verdicts live in this form.
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq)]
pub enum J {
    Null,
    Bool(bool),
    /// An integer as `str` writes it, of any size.
    Int(String),
    Float(f64),
    Str(Text),
    Array(Vec<J>),
    Object(Vec<(Text, J)>),
}

impl J {
    pub fn text(value: &str) -> J {
        J::Str(points(value))
    }

    pub fn int(value: i64) -> J {
        J::Int(value.to_string())
    }

    pub fn object(entries: Vec<(&str, J)>) -> J {
        J::Object(
            entries
                .into_iter()
                .map(|(key, value)| (points(key), value))
                .collect(),
        )
    }

    pub fn get(&self, key: &str) -> Option<&J> {
        match self {
            J::Object(entries) => entries
                .iter()
                .rev()
                .find(|(name, _)| *name == points(key))
                .map(|(_, value)| value),
            _ => None,
        }
    }

    pub fn get_mut(&mut self, key: &str) -> Option<&mut J> {
        match self {
            J::Object(entries) => entries
                .iter_mut()
                .rev()
                .find(|(name, _)| *name == points(key))
                .map(|(_, value)| value),
            _ => None,
        }
    }

    /// `dict[key] = value`: an existing key keeps its place, a new one goes last.
    pub fn set(&mut self, key: &str, value: J) {
        if let J::Object(entries) = self {
            let key = points(key);
            if let Some(found) = entries.iter_mut().find(|(name, _)| *name == key) {
                found.1 = value;
                return;
            }
            entries.push((key, value));
        }
    }

    pub fn as_str(&self) -> Option<String> {
        match self {
            J::Str(found) => Some(string(found)),
            _ => None,
        }
    }

    pub fn as_array(&self) -> Option<&[J]> {
        match self {
            J::Array(items) => Some(items),
            _ => None,
        }
    }

    /// Python truthiness, for the shapes a verdict or registry can hold.
    pub fn truthy(&self) -> bool {
        match self {
            J::Null => false,
            J::Bool(found) => *found,
            J::Int(digits) => digits != "0",
            J::Float(number) => *number != 0.0,
            J::Str(found) => !found.is_empty(),
            J::Array(items) => !items.is_empty(),
            J::Object(entries) => !entries.is_empty(),
        }
    }
}

/// Parse JSON text into the ordered form. The text is first read by
/// [`pyjson::loads`], whose errors are the ones reported; this reader only
/// runs on text that reader accepted, and keeps the key order it discarded.
pub fn parse(text: &[u32]) -> Result<J, Fail> {
    if let Err(error) = pyjson::loads(text) {
        return Err(match error {
            pyjson::LoadError::Malformed { message, at } => {
                Fail::Said(pyjson::explain(text, &message, at))
            }
            pyjson::LoadError::TooDeep => Fail::Said("maximum recursion depth exceeded".into()),
        });
    }
    let mut reader = Reader { text, at: 0 };
    Ok(reader.value())
}

struct Reader<'a> {
    text: &'a [u32],
    at: usize,
}

impl Reader<'_> {
    fn space(&mut self) {
        while self
            .text
            .get(self.at)
            .is_some_and(|&point| matches!(point, 0x20 | 0x09 | 0x0A | 0x0D))
        {
            self.at += 1;
        }
    }

    fn value(&mut self) -> J {
        self.space();
        match self.text.get(self.at) {
            Some(0x7B) => {
                self.at += 1;
                let mut entries: Vec<(Text, J)> = Vec::new();
                self.space();
                if self.text.get(self.at) == Some(&0x7D) {
                    self.at += 1;
                    return J::Object(entries);
                }
                loop {
                    self.space();
                    let key = match self.value() {
                        J::Str(found) => found,
                        _ => Vec::new(),
                    };
                    self.space();
                    self.at += 1; // ':'
                    let value = self.value();
                    // A key given twice keeps its first place and its last value.
                    if let Some(found) = entries.iter_mut().find(|(name, _)| *name == key) {
                        found.1 = value;
                    } else {
                        entries.push((key, value));
                    }
                    self.space();
                    match self.text.get(self.at) {
                        Some(0x2C) => self.at += 1,
                        _ => {
                            self.at += 1; // '}'
                            break;
                        }
                    }
                }
                J::Object(entries)
            }
            Some(0x5B) => {
                self.at += 1;
                let mut items = Vec::new();
                self.space();
                if self.text.get(self.at) == Some(&0x5D) {
                    self.at += 1;
                    return J::Array(items);
                }
                loop {
                    items.push(self.value());
                    self.space();
                    match self.text.get(self.at) {
                        Some(0x2C) => self.at += 1,
                        _ => {
                            self.at += 1; // ']'
                            break;
                        }
                    }
                }
                J::Array(items)
            }
            Some(0x22) => J::Str(self.string()),
            Some(_) => {
                let start = self.at;
                while self.text.get(self.at).is_some_and(|&point| {
                    !matches!(point, 0x2C | 0x5D | 0x7D | 0x20 | 0x09 | 0x0A | 0x0D)
                }) {
                    self.at += 1;
                }
                let token: String = string(&self.text[start..self.at]);
                match token.as_str() {
                    "true" => J::Bool(true),
                    "false" => J::Bool(false),
                    "null" => J::Null,
                    "NaN" => J::Float(f64::NAN),
                    "Infinity" => J::Float(f64::INFINITY),
                    "-Infinity" => J::Float(f64::NEG_INFINITY),
                    _ if token.contains(['.', 'e', 'E']) => J::Float(token.parse().unwrap_or(0.0)),
                    _ => J::Int(normalise_int(&token)),
                }
            }
            None => J::Null,
        }
    }

    fn string(&mut self) -> Text {
        self.at += 1; // opening quote
        let mut out: Text = Vec::new();
        while let Some(&point) = self.text.get(self.at) {
            self.at += 1;
            match point {
                0x22 => break,
                0x5C => {
                    let Some(&escaped) = self.text.get(self.at) else {
                        break;
                    };
                    self.at += 1;
                    match escaped {
                        0x22 => out.push(0x22),
                        0x5C => out.push(0x5C),
                        0x2F => out.push(0x2F),
                        0x62 => out.push(0x08),
                        0x66 => out.push(0x0C),
                        0x6E => out.push(0x0A),
                        0x72 => out.push(0x0D),
                        0x74 => out.push(0x09),
                        0x75 => {
                            let unit = self.hex4();
                            if (0xD800..0xDC00).contains(&unit)
                                && self.text.get(self.at) == Some(&0x5C)
                                && self.text.get(self.at + 1) == Some(&0x75)
                            {
                                let save = self.at;
                                self.at += 2;
                                let low = self.hex4();
                                if (0xDC00..0xE000).contains(&low) {
                                    out.push(0x10000 + ((unit - 0xD800) << 10) + (low - 0xDC00));
                                } else {
                                    out.push(unit);
                                    self.at = save;
                                }
                            } else {
                                out.push(unit);
                            }
                        }
                        _ => out.push(escaped),
                    }
                }
                _ => out.push(point),
            }
        }
        out
    }

    fn hex4(&mut self) -> u32 {
        let mut value: u32 = 0;
        for _ in 0..4 {
            let point = self.text.get(self.at).copied().unwrap_or(0);
            self.at += 1;
            value = value * 16 + char::from_u32(point).map_or(0, |c| c.to_digit(16).unwrap_or(0));
        }
        value
    }
}

fn normalise_int(token: &str) -> String {
    let (sign, digits) = match token.strip_prefix('-') {
        Some(rest) => ("-", rest),
        None => ("", token),
    };
    let digits = digits.trim_start_matches('0');
    if digits.is_empty() {
        return "0".to_owned();
    }
    format!("{sign}{digits}")
}

/// A `Loaded` value in ordered form, for the values the selection builds
/// (rivals and near-miss reports, whose key order the script fixes).
fn from_loaded(value: &Loaded) -> J {
    match value {
        Loaded::Null => J::Null,
        Loaded::Bool(found) => J::Bool(*found),
        Loaded::Int(digits) => J::Int(digits.clone()),
        Loaded::Float(number) => J::Float(*number),
        Loaded::Str(found) => J::Str(found.clone()),
        Loaded::Array(items) => J::Array(items.iter().map(from_loaded).collect()),
        Loaded::Object(entries) => J::Object(
            entries
                .iter()
                .map(|(key, value)| (key.clone(), from_loaded(value)))
                .collect(),
        ),
    }
}

/// A value in `Loaded` form, for the registry readers that take one.
fn to_loaded(value: &J) -> Loaded {
    match value {
        J::Null => Loaded::Null,
        J::Bool(found) => Loaded::Bool(*found),
        J::Int(digits) => Loaded::Int(digits.clone()),
        J::Float(number) => Loaded::Float(*number),
        J::Str(found) => Loaded::Str(found.clone()),
        J::Array(items) => Loaded::Array(items.iter().map(to_loaded).collect()),
        J::Object(entries) => Loaded::Object(
            entries
                .iter()
                .map(|(key, value)| (key.clone(), to_loaded(value)))
                .collect(),
        ),
    }
}

// ---------------------------------------------------------------------------
// Writing JSON as Python writes it: `json.dumps(..., indent=2)` unless a
// one-line form is asked for, `ensure_ascii` unless the selection log asks
// otherwise. Floats go through `pyjson::float`, which is `repr`.
// ---------------------------------------------------------------------------

struct Out {
    points: Text,
    ensure_ascii: bool,
}

impl Out {
    fn new(ensure_ascii: bool) -> Self {
        Out {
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

    fn escape(&mut self, unit: u32) {
        self.push_str(&format!("\\u{unit:04x}"));
    }

    fn string(&mut self, found: &[u32]) {
        self.push('"');
        for &point in found {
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

    fn separate(&mut self, index: usize, depth: usize) {
        if index > 0 {
            self.push(',');
        }
        self.push('\n');
        for _ in 0..depth {
            self.push_str("  ");
        }
    }

    fn indented(&mut self, value: &J, depth: usize) {
        match value {
            J::Array(items) if !items.is_empty() => {
                self.push('[');
                for (index, item) in items.iter().enumerate() {
                    self.separate(index, depth + 1);
                    self.indented(item, depth + 1);
                }
                self.push('\n');
                for _ in 0..depth {
                    self.push_str("  ");
                }
                self.push(']');
            }
            J::Object(entries) if !entries.is_empty() => {
                self.push('{');
                for (index, (key, item)) in entries.iter().enumerate() {
                    self.separate(index, depth + 1);
                    self.string(key);
                    self.push_str(": ");
                    self.indented(item, depth + 1);
                }
                self.push('\n');
                for _ in 0..depth {
                    self.push_str("  ");
                }
                self.push('}');
            }
            other => self.line(other, ",", ": "),
        }
    }

    fn line(&mut self, value: &J, comma: &str, colon: &str) {
        match value {
            J::Null => self.push_str("null"),
            J::Bool(true) => self.push_str("true"),
            J::Bool(false) => self.push_str("false"),
            J::Int(digits) => self.push_str(digits),
            J::Float(number) => self.push_str(&pyjson::float(*number)),
            J::Str(found) => self.string(found),
            J::Array(items) => {
                self.push('[');
                for (index, item) in items.iter().enumerate() {
                    if index > 0 {
                        self.push_str(comma);
                    }
                    self.line(item, comma, colon);
                }
                self.push(']');
            }
            J::Object(entries) => {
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

    fn finish(self) -> String {
        string(&self.points)
    }
}

/// `json.dumps(value, indent=2)`.
pub fn dumps_indented(value: &J) -> String {
    let mut out = Out::new(true);
    out.indented(value, 0);
    out.finish()
}

/// `json.dumps(value, ensure_ascii=False)`: the selection log's line.
fn dumps_line_unicode(value: &J) -> String {
    let mut out = Out::new(false);
    out.line(value, ", ", ": ");
    out.finish()
}

/// `repr` of a value, as `str` of a container writes it (the plain print of a
/// resume report, and the verdict gate's messages).
fn repr_j(value: &J) -> String {
    let mut out = Vec::new();
    repr_into(value, &mut out);
    string(&out)
}

fn repr_into(value: &J, out: &mut Text) {
    match value {
        J::Str(found) => pyread::quote(found, out),
        J::Null => out.extend(points("None")),
        J::Bool(true) => out.extend(points("True")),
        J::Bool(false) => out.extend(points("False")),
        J::Int(digits) => out.extend(points(digits)),
        J::Float(number) => out.extend(points(&pyjson::float(*number))),
        J::Array(items) => {
            out.push(u32::from('['));
            for (index, item) in items.iter().enumerate() {
                if index > 0 {
                    out.extend(points(", "));
                }
                repr_into(item, out);
            }
            out.push(u32::from(']'));
        }
        J::Object(entries) => {
            out.push(u32::from('{'));
            for (index, (key, item)) in entries.iter().enumerate() {
                if index > 0 {
                    out.extend(points(", "));
                }
                pyread::quote(key, out);
                out.extend(points(": "));
                repr_into(item, out);
            }
            out.push(u32::from('}'));
        }
    }
}

/// `str` of a value: a string itself, anything else its `repr`.
fn str_j(value: &J) -> String {
    match value {
        J::Str(found) => string(found),
        other => repr_j(other),
    }
}

// ---------------------------------------------------------------------------
// Text hygiene: `clean_text` and its recursive forms.
// ---------------------------------------------------------------------------

/// Text safe to persist: valid UTF-8 with secret-shaped values redacted.
/// The encode with `replace` turns every surrogate into `?` first.
pub fn clean_text(text: &str) -> String {
    let valid: String = text
        .chars()
        .map(|c| {
            if (0xD800..0xE000).contains(&(u32::from(c))) {
                '?'
            } else {
                c
            }
        })
        .collect();
    core_contract::scrub(&valid, REDACTED)
}

fn clean_points(found: &[u32]) -> Text {
    let text: String = found
        .iter()
        .map(|&point| {
            if (0xD800..0xE000).contains(&point) {
                '?'
            } else {
                char::from_u32(point).unwrap_or('?')
            }
        })
        .collect();
    points(&core_contract::scrub(&text, REDACTED))
}

/// `clean_text` applied to every string `json.dumps` would write, keys included.
pub fn cleaned(value: &J) -> J {
    match value {
        J::Str(found) => J::Str(clean_points(found)),
        J::Object(entries) => J::Object(
            entries
                .iter()
                .map(|(key, item)| (clean_points(key), cleaned(item)))
                .collect(),
        ),
        J::Array(items) => J::Array(items.iter().map(cleaned).collect()),
        other => other.clone(),
    }
}

/// `cleaned` for a validated verdict, leaving artefact paths unredacted so
/// they still resolve (each is put back through the encode-with-replace only).
fn cleaned_verdict(verdict: &J) -> J {
    let mut kept = cleaned(verdict);
    if let (Some(checks), Some(J::Array(kept_checks))) = (
        verdict.get("checks").and_then(J::as_array),
        kept.get_mut("checks"),
    ) {
        for (check, kept_check) in checks.iter().zip(kept_checks.iter_mut()) {
            if let Some(artefact) = check
                .get("evidence")
                .and_then(|evidence| evidence.get("artefact"))
                .and_then(J::as_str)
                && let Some(evidence) = kept_check.get_mut("evidence")
            {
                {
                    evidence.set(
                        "artefact",
                        J::Str(
                            artefact
                                .chars()
                                .map(|c| {
                                    if (0xD800..0xE000).contains(&(u32::from(c))) {
                                        '?'
                                    } else {
                                        c
                                    }
                                })
                                .map(u32::from)
                                .collect(),
                        ),
                    );
                }
            }
        }
    }
    kept
}

// ---------------------------------------------------------------------------
// Paths, as `pathlib` resolves them.
// ---------------------------------------------------------------------------

/// `Path.resolve()`: absolute, with every symlink and `..` settled, for a
/// path that need not exist.
fn py_resolve(path: &Path) -> PathBuf {
    let absolute = if path.is_absolute() {
        path.to_path_buf()
    } else {
        std::env::current_dir()
            .unwrap_or_else(|_| PathBuf::from("/"))
            .join(path)
    };
    let mut resolved = PathBuf::from("/");
    for component in absolute.components() {
        match component {
            Component::RootDir => {}
            Component::CurDir => {}
            Component::ParentDir => {
                resolved.pop();
            }
            Component::Normal(part) => {
                resolved.push(part);
                if let Ok(target) = fs::read_link(&resolved) {
                    let target = if target.is_absolute() {
                        target
                    } else {
                        files::parent(&resolved).join(target)
                    };
                    resolved = py_resolve(&target);
                }
            }
            Component::Prefix(_) => {}
        }
    }
    resolved
}

/// A path as `str` shows it.
fn path_text(path: &Path) -> String {
    string(&pytext::decode(path.as_os_str().as_bytes()))
}

/// Join as `repo / path` does: an absolute right side replaces.
fn join_py(base: &Path, rel: &Path) -> PathBuf {
    if rel.is_absolute() {
        rel.to_path_buf()
    } else {
        base.join(rel)
    }
}

// ---------------------------------------------------------------------------
// Single-writer state (SPE-47136)
// ---------------------------------------------------------------------------

/// Resolve `path` and refuse anything outside `<repo>/.gsd/`. `shown` is the
/// path as the caller wrote it, which the refusal names.
pub fn assert_state_path(repo: &Path, path: &Path, shown: &str) -> Outcome<PathBuf> {
    let root = py_resolve(&repo.join(STATE_ROOT));
    let resolved = py_resolve(&join_py(repo, path));
    if resolved != root && !resolved.starts_with(&root) {
        return Err(Fail::Gate(format!(
            "state write refused: {shown} resolves outside {STATE_ROOT}/ \
             (run state is Core-owned under .gsd/ only; .planning/ is \
             written by GSD-Core's own writers)"
        )));
    }
    Ok(resolved)
}

/// Atomic replace; record order is kept (gsd-run writes the same bytes).
pub fn atomic_write_json(path: &Path, data: &J) -> Outcome<()> {
    let text = format!("{}\n", dumps_indented(data));
    fsio::atomic_write(path, text.as_bytes(), Some(0o600), false)
        .map_err(|error| os_fail(&error, path))
}

pub fn run_record_path(repo: &Path, tool_name: &str, run_id: &str) -> Outcome<PathBuf> {
    let rel = PathBuf::from(format!("{STATE_ROOT}/{tool_name}/runs/{run_id}.json"));
    assert_state_path(repo, &rel, &path_text(&rel))
}

/// Why a parsed file is not a run record (gsd-run words it the same).
fn record_problem(record: &J) -> Option<String> {
    let J::Object(_) = record else {
        return Some("not an object".to_owned());
    };
    let known = record
        .get("status")
        .and_then(J::as_str)
        .is_some_and(|status| TRANSITIONS.iter().any(|(state, _)| *state == status));
    if !known {
        return Some("no known status".to_owned());
    }
    let transitions_ok = matches!(record.get("transitions"), Some(J::Array(items))
        if items.iter().all(|item| matches!(item, J::Object(_))));
    if !transitions_ok {
        return Some("no transitions".to_owned());
    }
    for key in ["tool", "run_id"] {
        if record.get(key).and_then(J::as_str).is_none() {
            return Some(format!("no {key}"));
        }
    }
    None
}

/// The files under a resolved directory, sorted as `sorted(Path.glob(...))`
/// sorts them: by their whole path string.
fn sorted_files(base: &Path, mid: &str, leaf: &str) -> Vec<PathBuf> {
    let mut found = Vec::new();
    let Ok(entries) = fs::read_dir(base) else {
        return found;
    };
    let mut dirs: Vec<PathBuf> = entries.flatten().map(|entry| entry.path()).collect();
    dirs.sort_by(|a, b| a.as_os_str().as_bytes().cmp(b.as_os_str().as_bytes()));
    for dir in dirs {
        let runs = dir.join(mid);
        let Ok(files) = fs::read_dir(&runs) else {
            continue;
        };
        let mut paths: Vec<PathBuf> = files
            .flatten()
            .map(|entry| entry.path())
            .filter(|path| {
                path.file_name()
                    .is_some_and(|name| name.as_bytes().ends_with(leaf.as_bytes()))
            })
            .collect();
        paths.sort_by(|a, b| a.as_os_str().as_bytes().cmp(b.as_os_str().as_bytes()));
        found.extend(paths);
    }
    found.sort_by(|a, b| a.as_os_str().as_bytes().cmp(b.as_os_str().as_bytes()));
    found
}

/// Read a file as `Path.read_text(encoding="utf-8")` reads it, or what its
/// exception says.
fn read_text(path: &Path) -> Result<String, Fail> {
    pyread::read_text(path).map_err(|said| Fail::Said(string(&said)))
}

pub fn find_run(repo: &Path, run_id: &str) -> Outcome<(J, PathBuf)> {
    if !valid_run_id(run_id) {
        return Err(runner_error(format!("invalid run id {}", repr_str(run_id))));
    }
    let base = assert_state_path(repo, Path::new(STATE_ROOT), STATE_ROOT)?;
    let wanted = format!("{run_id}.json");
    let matches: Vec<PathBuf> = sorted_files(&base, "runs", ".json")
        .into_iter()
        .filter(|path| {
            path.file_name()
                .is_some_and(|name| name.as_bytes() == wanted.as_bytes())
        })
        .collect();
    if matches.is_empty() {
        return Err(runner_error(format!(
            "no run record for {} under {STATE_ROOT}/",
            repr_str(run_id)
        )));
    }
    if matches.len() > 1 {
        return Err(runner_error(format!(
            "run id {} is ambiguous: {} records",
            repr_str(run_id),
            matches.len()
        )));
    }
    let path = matches.into_iter().next().unwrap_or_default();
    let text = read_text(&path)?;
    let record = parse(&points(&text)).map_err(|fail| match fail {
        Fail::Said(message) => runner_error(format!(
            "run record {} is corrupt: {message}",
            path_text(&path)
        )),
        other => other,
    })?;
    let mut problem = record_problem(&record);
    if problem.is_none() {
        let tool_dir = path
            .parent()
            .and_then(|runs| runs.parent())
            .and_then(|dir| dir.file_name())
            .map(|name| string(&pytext::decode(name.as_bytes())))
            .unwrap_or_default();
        let named = (
            record.get("run_id").and_then(J::as_str),
            record.get("tool").and_then(J::as_str),
        );
        if named != (Some(run_id.to_owned()), Some(tool_dir)) {
            problem = Some("run_id or tool does not match its path".to_owned());
        }
    }
    if let Some(problem) = problem {
        return Err(runner_error(format!(
            "run record {} is corrupt: {problem}",
            path_text(&path)
        )));
    }
    Ok((record, path))
}

/// `RUN_ID_RE.fullmatch`: `[A-Za-z0-9][A-Za-z0-9._-]*` over the whole id.
fn valid_run_id(run_id: &str) -> bool {
    let mut chars = run_id.chars();
    let first_ok = chars.next().is_some_and(|c| c.is_ascii_alphanumeric());
    first_ok && chars.all(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '_' | '-'))
}

fn persist(repo: &Path, record: &J) -> Outcome<PathBuf> {
    let tool = record.get("tool").and_then(J::as_str).unwrap_or_default();
    let run_id = record.get("run_id").and_then(J::as_str).unwrap_or_default();
    let path = run_record_path(repo, &tool, &run_id)?;
    atomic_write_json(&path, record)?;
    Ok(path)
}

/// Initial run-record creation via O_EXCL: never overwrites an existing
/// record file (later transitions use atomic replace).
fn create_record(repo: &Path, record: &J) -> Outcome<PathBuf> {
    let tool = record.get("tool").and_then(J::as_str).unwrap_or_default();
    let run_id = record.get("run_id").and_then(J::as_str).unwrap_or_default();
    let path = run_record_path(repo, &tool, &run_id)?;
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|error| os_fail(&error, parent))?;
    }
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(&path)
        .map_err(|error| os_fail(&error, &path))?;
    let written = file
        .write_all(format!("{}\n", dumps_indented(record)).as_bytes())
        .and_then(|()| file.sync_all());
    if let Err(error) = written {
        let _ = fs::remove_file(&path);
        return Err(os_fail(&error, &path));
    }
    Ok(path)
}

fn active_claim_path(repo: &Path, tool_name: &str) -> Outcome<PathBuf> {
    let rel = PathBuf::from(format!("{STATE_ROOT}/{tool_name}/{ACTIVE_CLAIM_NAME}"));
    assert_state_path(repo, &rel, &path_text(&rel))
}

/// The holder a claim names, read under its flock: the holder run's info
/// while its record exists in a non-terminal state, else nothing (a stale
/// claim).
fn claim_holder_locked(repo: &Path, file: &File) -> Option<J> {
    let mut raw = vec![0u8; 65536];
    let read = file.read_at(&mut raw, 0).unwrap_or(0);
    raw.truncate(read);
    let text = String::from_utf8(raw).ok()?;
    let claim = parse(&points(&text)).ok()?;
    let holder_id = claim.get("run_id")?.as_str()?;
    if holder_id.is_empty() {
        return None;
    }
    let (record, _) = find_run(repo, &holder_id).ok()?;
    let status = record.get("status").and_then(J::as_str)?;
    if TERMINAL.contains(&status.as_str()) {
        return None;
    }
    Some(holder_info(&record))
}

fn write_claim_locked(file: &File, payload: &J) -> Outcome<()> {
    let data = format!("{}\n", dumps_indented(payload));
    file.write_at(data.as_bytes(), 0)
        .and_then(|_| file.set_len(data.len() as u64))
        .and_then(|()| file.sync_all())
        .map_err(|error| os_fail(&error, Path::new(ACTIVE_CLAIM_NAME)))
}

/// Claim the tool's active slot for `run_id` under flock: nothing when
/// claimed, the live holder's info when a live holder owns the slot.
fn claim_active(repo: &Path, tool_name: &str, run_id: &str) -> Outcome<Option<J>> {
    let path = active_claim_path(repo, tool_name)?;
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|error| os_fail(&error, parent))?;
    }
    let file = OpenOptions::new()
        .read(true)
        .write(true)
        .create(true)
        .truncate(false)
        .mode(0o644)
        .open(&path)
        .map_err(|error| os_fail(&error, &path))?;
    file.lock().map_err(|error| os_fail(&error, &path))?;
    let holder = claim_holder_locked(repo, &file);
    if holder.is_some() {
        return Ok(holder);
    }
    write_claim_locked(
        &file,
        &J::object(vec![
            ("run_id", J::text(run_id)),
            ("tool", J::text(tool_name)),
            ("status", J::text("selected")),
        ]),
    )?;
    Ok(None)
}

/// Best-effort release of the active claim owned by this run.
fn release_active(repo: &Path, record: &J) {
    let tool = record.get("tool").and_then(J::as_str).unwrap_or_default();
    let Ok(path) = active_claim_path(repo, &tool) else {
        return;
    };
    let Ok(file) = OpenOptions::new().read(true).write(true).open(&path) else {
        return;
    };
    if file.lock().is_err() {
        return;
    }
    let mut raw = vec![0u8; 65536];
    let read = file.read_at(&mut raw, 0).unwrap_or(0);
    raw.truncate(read);
    let Ok(text) = String::from_utf8(raw) else {
        return;
    };
    let Ok(claim) = parse(&points(&text)) else {
        return;
    };
    if claim.get("run_id") == record.get("run_id") {
        let _ = write_claim_locked(
            &file,
            &J::object(vec![
                ("run_id", J::Null),
                ("tool", J::text(&tool)),
                ("status", J::text("terminal")),
            ]),
        );
    }
}

/// `runner._holder_info`: a record read unchecked, for the holder scan.
pub fn holder_info(record: &J) -> J {
    let transitions = record.get("transitions");
    let last = match transitions {
        Some(J::Array(items)) => items.last().cloned().unwrap_or(J::Null),
        _ => J::Null,
    };
    let status = record.get("status").cloned().unwrap_or(J::Null);
    let next: Vec<J> = match &status {
        J::Str(found) => {
            let name = string(found);
            TRANSITIONS
                .iter()
                .find(|(state, _)| *state == name)
                .map_or_else(Vec::new, |(_, allowed)| {
                    allowed.iter().map(|state| J::text(state)).collect()
                })
        }
        _ => Vec::new(),
    };
    J::object(vec![
        ("run_id", record.get("run_id").cloned().unwrap_or(J::Null)),
        ("tool", record.get("tool").cloned().unwrap_or(J::Null)),
        ("status", status),
        ("last_transition", last),
        ("next_allowed", J::Array(next)),
    ])
}

/// Scan: non-terminal records for the given tools (holder info).
pub fn lock_holders(repo: &Path, tool_names: &HashSet<String>) -> Vec<J> {
    let mut holders = Vec::new();
    let Ok(base) = assert_state_path(repo, Path::new(STATE_ROOT), STATE_ROOT) else {
        return holders;
    };
    if !base.exists() {
        return holders;
    }
    for path in sorted_files(&base, "runs", ".json") {
        let Ok(text) = read_text(&path) else {
            continue;
        };
        let Ok(record) = parse(&points(&text)) else {
            continue;
        };
        if !matches!(record, J::Object(_)) {
            continue;
        }
        let Some(tool) = record.get("tool").and_then(J::as_str) else {
            continue;
        };
        let status = record.get("status").and_then(J::as_str);
        if tool_names.contains(&tool) && !status.as_deref().is_some_and(|s| TERMINAL.contains(&s)) {
            holders.push(holder_info(&record));
        }
    }
    holders
}

/// Append a selection record via the sole writer, `suite_route`'s
/// `append_selection_log`: the canonical v2 shape in SELECTION_LOG_KEYS
/// order, one JSON line, `ensure_ascii=False`.
fn log_selection(repo: &Path, record: &J) -> Outcome<()> {
    let rel = PathBuf::from(format!("{STATE_ROOT}/{DISPATCH_DIR}/selections.jsonl"));
    let path = assert_state_path(repo, &rel, &path_text(&rel))?;
    let entry = record.get("entry").cloned().unwrap_or(J::Null);
    let tool = match record.get("tool") {
        Some(J::Null) | None => entry.clone(),
        Some(other) => other.clone(),
    };
    let workbook = record.get("workbook").cloned().unwrap_or(J::Null);
    let rivals: Vec<J> = record
        .get("rivals")
        .and_then(J::as_array)
        .map(|items| {
            items
                .iter()
                .map(|item| {
                    J::object(vec![
                        ("tool", item.get("tool").cloned().unwrap_or(J::Null)),
                        ("score", item.get("score").cloned().unwrap_or(J::Null)),
                        (
                            "cues_matched",
                            item.get("cues_matched")
                                .cloned()
                                .unwrap_or(J::Array(vec![])),
                        ),
                    ])
                })
                .collect()
        })
        .unwrap_or_default();
    let now = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default();
    let ts = now.as_secs() as f64 + f64::from(now.subsec_nanos()) / 1_000_000_000.0;
    let line_record = J::object(vec![
        ("schema_version", J::int(2)),
        ("ts", J::Float(ts)),
        ("at", J::text(&at_from_ts(ts))),
        ("tool", tool),
        ("entry", entry),
        ("workbook", workbook),
        ("mode", record.get("mode").cloned().unwrap_or(J::Null)),
        (
            "prompt",
            record.get("prompt").cloned().unwrap_or(J::text("")),
        ),
        (
            "effective_prompt",
            record.get("effective_prompt").cloned().unwrap_or(J::Null),
        ),
        ("score", record.get("score").cloned().unwrap_or(J::Null)),
        (
            "cues_matched",
            record
                .get("cues_matched")
                .cloned()
                .unwrap_or(J::Array(vec![])),
        ),
        ("rivals", J::Array(rivals)),
        ("scores", J::Array(vec![])),
        (
            "rationale",
            record.get("rationale").cloned().unwrap_or(J::text("")),
        ),
        ("run_id", record.get("run_id").cloned().unwrap_or(J::Null)),
    ]);
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|error| os_fail(&error, parent))?;
    }
    let mut file = OpenOptions::new()
        .create(true)
        .append(true)
        .truncate(false)
        .open(&path)
        .map_err(|error| os_fail(&error, &path))?;
    file.write_all(format!("{}\n", dumps_line_unicode(&line_record)).as_bytes())
        .map_err(|error| os_fail(&error, &path))
}

/// The `...Z` string of a `time.time()` value at second precision.
fn at_from_ts(ts: f64) -> String {
    let secs = ts.floor() as i64;
    let days = secs.div_euclid(86_400);
    let rest = secs.rem_euclid(86_400);
    let (year, month, day) = pytime::civil(days);
    format!(
        "{year:04}-{month:02}-{day:02}T{:02}:{:02}:{:02}Z",
        rest / 3600,
        (rest % 3600) / 60,
        rest % 60
    )
}

/// `_now()`: the UTC time now, as the records stamp it.
fn now_stamp() -> String {
    let now = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default();
    at_from_ts(now.as_secs() as f64)
}

/// `_run_id()`: `run-<stamp>-<8 hex>`.
fn new_run_id() -> String {
    let now = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default();
    let secs = now.as_secs() as i64;
    let days = secs.div_euclid(86_400);
    let rest = secs.rem_euclid(86_400);
    let (year, month, day) = pytime::civil(days);
    let mut random = [0u8; 4];
    if let Ok(mut file) = File::open("/dev/urandom") {
        let _ = file.read_exact(&mut random);
    }
    let hex: String = random.iter().map(|byte| format!("{byte:02x}")).collect();
    format!(
        "run-{year:04}{month:02}{day:02}T{:02}{:02}{:02}Z-{hex}",
        rest / 3600,
        (rest % 3600) / 60,
        rest % 60
    )
}

// ---------------------------------------------------------------------------
// The registry, as `tool_registry.load_registry` reads it: the same
// validation (through `tool_registry::load`, whose refusal texts are the
// script's `ValueError` texts), then the document itself in both forms.
// ---------------------------------------------------------------------------

pub struct Registry {
    /// The document as `pyjson` reads it, for the selection readers.
    loaded: Loaded,
    /// The document in file order, for the values a work order carries.
    doc: J,
}

pub(crate) fn load_registry(path: &Path) -> Outcome<Registry> {
    match tool_registry::load(path) {
        Ok(_) => {}
        Err(tool_registry::Refusal::Said(message)) => {
            return Err(Fail::Said(string(&message)));
        }
        Err(tool_registry::Refusal::Broken(message)) => {
            return Err(Fail::Said(message));
        }
    }
    let text = read_text(path)?;
    let doc = parse(&points(&text))?;
    Ok(Registry {
        loaded: to_loaded(&doc),
        doc,
    })
}

impl Registry {
    /// A registry built from a document already in hand, without the file
    /// validation [`load_registry`] runs: the fan-out self-test's fixture
    /// registry, which the script holds as an in-memory dict.
    pub(crate) fn from_doc(doc: &J) -> Registry {
        Registry {
            loaded: to_loaded(doc),
            doc: doc.clone(),
        }
    }

    pub(crate) fn tools_j(&self) -> &[J] {
        self.doc.get("tools").and_then(J::as_array).unwrap_or(&[])
    }

    pub(crate) fn tool_j(&self, name: &str) -> Option<&J> {
        self.tools_j()
            .iter()
            .find(|tool| tool.get("name").and_then(J::as_str).as_deref() == Some(name))
    }

    fn names_sorted(&self) -> Vec<String> {
        let mut names: Vec<String> = self
            .tools_j()
            .iter()
            .filter_map(|tool| tool.get("name").and_then(J::as_str))
            .collect();
        names.sort();
        names
    }
}

/// `runner._tool_workbook` over the ordered form.
fn tool_workbook_j(tool: &J) -> J {
    let playbooks = tool
        .get("verification")
        .and_then(|verification| verification.get("playbooks"))
        .and_then(J::as_array)
        .unwrap_or(&[]);
    if playbooks.len() == 1 {
        playbooks[0].clone()
    } else {
        J::Null
    }
}

fn tool_entry_j(tool: &J) -> J {
    tool.get("suite_entry").cloned().unwrap_or(J::Null)
}

// ---------------------------------------------------------------------------
// Selection with recorded rationale (SPE-47137). The scoring, first-token,
// near-miss and programme-marker readers are `poteto_explain`'s ports of the
// same functions; the selection is built here so its key order is the
// script's.
// ---------------------------------------------------------------------------

pub struct Selection {
    mode: String,
    tool: Option<String>,
    score: Option<i64>,
    cues_matched: Vec<String>,
    rivals: Vec<J>,
    rationale: String,
    effective_prompt: Option<String>,
    entry: J,
    workbook: J,
    candidates: Option<Vec<J>>,
    reason: Option<String>,
    question: Option<String>,
    warnings: Option<Vec<String>>,
    near_miss: Option<J>,
}

impl Selection {
    /// The selection's mode, as `selection["mode"]`.
    pub(crate) fn mode(&self) -> &str {
        &self.mode
    }

    /// The selected tool's name, as `selection["tool"]`.
    pub(crate) fn tool_name(&self) -> Option<&str> {
        self.tool.as_deref()
    }

    /// The selection's rationale, as `selection["rationale"]`.
    pub(crate) fn rationale(&self) -> &str {
        &self.rationale
    }

    /// The parked selection's candidates, as `selection["candidates"]`.
    pub(crate) fn candidates(&self) -> Option<&[J]> {
        self.candidates.as_deref()
    }

    fn to_j(&self) -> J {
        let mut entries: Vec<(&str, J)> = vec![
            ("mode", J::text(&self.mode)),
            ("tool", self.tool.as_deref().map_or(J::Null, J::text)),
            ("score", self.score.map_or(J::Null, J::int)),
            (
                "cues_matched",
                J::Array(self.cues_matched.iter().map(|cue| J::text(cue)).collect()),
            ),
            ("rivals", J::Array(self.rivals.clone())),
        ];
        if let Some(candidates) = &self.candidates {
            entries.push(("candidates", J::Array(candidates.clone())));
        }
        if let Some(reason) = &self.reason {
            entries.push(("reason", J::text(reason)));
        }
        if let Some(question) = &self.question {
            entries.push(("question", J::text(question)));
        }
        entries.push(("rationale", J::text(&self.rationale)));
        if (self.mode != "parked" || self.effective_prompt.is_some())
            && let Some(effective) = &self.effective_prompt
        {
            entries.push(("effective_prompt", J::text(effective)));
            entries.push(("entry", self.entry.clone()));
            entries.push(("workbook", self.workbook.clone()));
        }
        if let Some(warnings) = &self.warnings {
            entries.push((
                "warnings",
                J::Array(warnings.iter().map(|item| J::text(item)).collect()),
            ));
        }
        if let Some(near) = &self.near_miss {
            entries.push(("near_miss", near.clone()));
        }
        J::Object(
            entries
                .into_iter()
                .map(|(key, value)| (points(key), value))
                .collect(),
        )
    }

    /// The record's selection subset, in the script's comprehension order.
    fn record_subset(&self) -> J {
        J::object(vec![
            ("mode", J::text(&self.mode)),
            ("tool", self.tool.as_deref().map_or(J::Null, J::text)),
            ("score", self.score.map_or(J::Null, J::int)),
            (
                "cues_matched",
                J::Array(self.cues_matched.iter().map(|cue| J::text(cue)).collect()),
            ),
            ("rivals", J::Array(self.rivals.clone())),
            ("rationale", J::text(&self.rationale)),
            (
                "effective_prompt",
                self.effective_prompt.as_deref().map_or(J::Null, J::text),
            ),
            ("entry", self.entry.clone()),
            ("workbook", self.workbook.clone()),
        ])
    }
}

fn base_selection(mode: &str) -> Selection {
    Selection {
        mode: mode.to_owned(),
        tool: None,
        score: None,
        cues_matched: Vec::new(),
        rivals: Vec::new(),
        rationale: String::new(),
        effective_prompt: None,
        entry: J::Null,
        workbook: J::Null,
        candidates: None,
        reason: None,
        question: None,
        warnings: None,
        near_miss: None,
    }
}

/// `runner._select_tool`.
fn select_tool_inner(
    registry: &Registry,
    prompt: &str,
    explicit: Option<&str>,
) -> Outcome<Selection> {
    let loaded = &registry.loaded;
    let by_name = poteto_explain::by_name(loaded);
    if let Some(explicit) = explicit {
        let Some(tool) = by_name.get(explicit) else {
            return Err(runner_error(format!(
                "unknown tool {}; registry has: {}",
                repr_str(explicit),
                registry.names_sorted().join(", ")
            )));
        };
        let name = poteto_explain::field_text(tool, "name").unwrap_or_default();
        let tool_j = registry.tool_j(&name).cloned().unwrap_or(J::Null);
        let mut selection = base_selection("explicit");
        selection.tool = Some(name.clone());
        selection.cues_matched = vec![format!("name:{name}")];
        selection.rationale = format!(
            "explicitly named subcommand {} always wins over autonomous selection",
            repr_str(&name)
        );
        selection.effective_prompt = Some(prompt.to_owned());
        selection.entry = tool_entry_j(&tool_j);
        selection.workbook = tool_workbook_j(&tool_j);
        return Ok(selection);
    }
    if let Some((tool, remainder)) = poteto_explain::first_token_hit(&by_name, prompt) {
        let name = poteto_explain::field_text(tool, "name").unwrap_or_default();
        let tool_j = registry.tool_j(&name).cloned().unwrap_or(J::Null);
        let mut selection = base_selection("explicit_first_token");
        selection.tool = Some(name.clone());
        selection.cues_matched = vec![format!("first_token:{name}")];
        selection.rationale = format!(
            "first token names subcommand {}; explicit first token always wins",
            repr_str(&name)
        );
        selection.effective_prompt = Some(remainder);
        selection.entry = tool_entry_j(&tool_j);
        selection.workbook = tool_workbook_j(&tool_j);
        return Ok(selection);
    }
    let markers = poteto_explain::programme_markers(prompt);
    if !markers.is_empty() {
        let mut selection = base_selection("parked");
        selection.cues_matched = markers
            .iter()
            .map(|pattern| format!("programme:{pattern}"))
            .collect();
        selection.candidates = Some(Vec::new());
        selection.reason = Some("programme-shaped-prompt".to_owned());
        selection.question = Some(
            "This prompt commissions a programme of work (tracked phases, catalogue scope, \
             multi-step mechanics), not a single tool run. How should it be handled -- as a \
             programme, or narrowed to one named tool?"
                .to_owned(),
        );
        selection.rationale = format!(
            "programme-shaped prompt: {} distinct commissioning markers at or above the \
             threshold 3 with a programme-scope marker; parking for a human decision instead \
             of letting task vocabulary pick a single tool",
            markers.len()
        );
        return Ok(selection);
    }
    let tools = poteto_explain::tools(loaded);
    let mut scored: Vec<(i64, usize, &Loaded, Vec<String>)> = Vec::new();
    for (index, tool) in tools.iter().enumerate() {
        if poteto_explain::field_text(tool, "name").as_deref() == Some(FALLBACK_TOOL) {
            continue;
        }
        let (score, matched) = poteto_explain::score_tool(prompt, tool);
        scored.push((score, index, tool, matched));
    }
    scored.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| a.1.cmp(&b.1)));
    let threshold = poteto_explain::CONFIDENCE_THRESHOLD;
    if scored.is_empty() || scored[0].0 < threshold {
        let best = scored.first().map_or(0, |top| top.0);
        let fallback_j = registry.tool_j(FALLBACK_TOOL).cloned();
        let mut selection = base_selection("fallback");
        selection.tool = Some(FALLBACK_TOOL.to_owned());
        selection.score = Some(best);
        selection.cues_matched = scored.first().map_or_else(Vec::new, |top| top.3.clone());
        selection.rationale = format!(
            "best autonomous score {best} is below the router confidence threshold \
             {threshold}; falling back to {FALLBACK_TOOL} (workbook selection), as the \
             suite router does"
        );
        selection.effective_prompt = Some(prompt.to_owned());
        selection.entry = fallback_j.as_ref().map_or(J::Null, tool_entry_j);
        selection.workbook = fallback_j.as_ref().map_or(J::Null, tool_workbook_j);
        return Ok(selection);
    }
    let best_score = scored[0].0;
    let best_tool = scored[0].2;
    let best_matched = scored[0].3.clone();
    let best_name = poteto_explain::field_text(best_tool, "name").unwrap_or_default();
    let mut rivals: Vec<J> = Vec::new();
    for (score, _, tool, matched) in &scored[1..] {
        if *score >= threshold
            && best_score - score <= poteto_explain::AMBIGUITY_MARGIN
            && poteto_explain::materially_different(best_tool, tool)
        {
            rivals.push(J::object(vec![
                (
                    "tool",
                    J::text(&poteto_explain::field_text(tool, "name").unwrap_or_default()),
                ),
                ("score", J::int(*score)),
                (
                    "cues_matched",
                    J::Array(matched.iter().map(|cue| J::text(cue)).collect()),
                ),
            ]));
        }
    }
    if !rivals.is_empty() {
        let mut candidates = vec![J::object(vec![
            ("tool", J::text(&best_name)),
            ("score", J::int(best_score)),
            (
                "cues_matched",
                J::Array(best_matched.iter().map(|cue| J::text(cue)).collect()),
            ),
        ])];
        candidates.extend(rivals.iter().cloned());
        let mut selection = base_selection("parked");
        selection.score = Some(best_score);
        selection.cues_matched = best_matched;
        selection.rivals = rivals;
        selection.candidates = Some(candidates);
        selection.reason = Some("ambiguous-selection".to_owned());
        selection.question = Some(format!(
            "Which tool should run? Candidates scored within {} of each other and differ \
             materially.",
            poteto_explain::AMBIGUITY_MARGIN
        ));
        selection.rationale = format!(
            "materially different tools scored within {} of each other; parking for a human \
             decision instead of guessing",
            poteto_explain::AMBIGUITY_MARGIN
        );
        selection.effective_prompt = Some(prompt.to_owned());
        selection.entry = J::Null;
        selection.workbook = J::Null;
        return Ok(selection);
    }
    let best_tool_j = registry.tool_j(&best_name).cloned().unwrap_or(J::Null);
    let mut selection = base_selection("autonomous");
    selection.tool = Some(best_name);
    selection.score = Some(best_score);
    selection.cues_matched = best_matched;
    selection.rivals = rivals;
    selection.rationale = format!(
        "highest router/cue score {best_score} at or above threshold {threshold}, with no \
         materially different rival within {}",
        poteto_explain::AMBIGUITY_MARGIN
    );
    selection.effective_prompt = Some(prompt.to_owned());
    selection.entry = tool_entry_j(&best_tool_j);
    selection.workbook = tool_workbook_j(&best_tool_j);
    Ok(selection)
}

/// `runner.select_tool`: the near-miss warning (or, under
/// `strict_first_token`, the refusal) rides on the inner selection.
pub(crate) fn select_tool(
    registry: &Registry,
    prompt: &str,
    explicit: Option<&str>,
    strict_first_token: bool,
) -> Outcome<Selection> {
    let mut selection = select_tool_inner(registry, prompt, explicit)?;
    if explicit.is_some() || selection.mode == "explicit_first_token" {
        return Ok(selection);
    }
    let by_name = poteto_explain::by_name(&registry.loaded);
    let Some(near) = poteto_explain::near_miss(&by_name, prompt) else {
        return Ok(selection);
    };
    let near_j = near_miss_j(&near);
    let token = near_j.get("token").and_then(J::as_str).unwrap_or_default();
    let suggestions: Vec<String> = near_j
        .get("suggestions")
        .and_then(J::as_array)
        .map(|items| items.iter().filter_map(J::as_str).collect())
        .unwrap_or_default();
    let head = format!(
        "first token '{token}' is not a registered subcommand; did you mean {}? ",
        suggestions.join(", ")
    );
    if strict_first_token {
        return Err(runner_error(format!(
            "{head}Nothing was recorded; use the exact name, or pass --tool NAME to be explicit."
        )));
    }
    selection.warnings = Some(vec![format!(
        "{head}Routing continued autonomously (mode {}); pass --tool NAME to be explicit, \
         or --strict-first-token to make this an error.",
        selection.mode
    )]);
    selection.near_miss = Some(near_j);
    Ok(selection)
}

/// A near-miss report in the script's key order.
fn near_miss_j(near: &Loaded) -> J {
    let get = |key: &str| {
        tool_registry::field(near, key)
            .cloned()
            .map_or(J::Null, |value| from_loaded(&value))
    };
    J::object(vec![
        ("token", get("token")),
        ("reason", get("reason")),
        ("suggestions", get("suggestions")),
    ])
}

// ---------------------------------------------------------------------------
// Verdict gate (SPE-47136)
// ---------------------------------------------------------------------------

/// An artefact is evidence only if it names something inside the repository.
fn artefact_in_repo(repo: &Path, artefact: &J) -> bool {
    let Some(artefact) = artefact.as_str() else {
        return false;
    };
    let path = join_py(repo, Path::new(&artefact));
    if !path.exists() {
        return false;
    }
    let root = py_resolve(repo);
    let resolved = py_resolve(&path);
    resolved != root && resolved.starts_with(&root)
}

/// Evidence rules for a completion verdict ([] = verdict stands).
pub fn validate_verdict(repo: &Path, tool: &J, verdict: &J) -> Vec<String> {
    let mut errors: Vec<String> = Vec::new();
    if !matches!(verdict, J::Object(_)) {
        return vec![
            "verdict must be a JSON object produced by the tool's verification leg".to_owned(),
        ];
    }
    let verification = tool.get("verification").cloned().unwrap_or(J::Null);
    let mut legs: Vec<J> = Vec::new();
    for key in ["playbooks", "artefacts"] {
        if let Some(items) = verification.get(key).and_then(J::as_array) {
            legs.extend(items.iter().cloned());
        }
    }
    if let Some(task) = verification.get("ww_task")
        && task.truthy()
    {
        legs.push(task.clone());
    }
    let leg = verdict.get("leg").cloned().unwrap_or(J::Null);
    if !legs.contains(&leg) {
        let declared = if legs.is_empty() {
            "none".to_owned()
        } else {
            format!(
                "[{}]",
                legs.iter().map(repr_j).collect::<Vec<_>>().join(", ")
            )
        };
        errors.push(format!(
            "verdict leg {} is not a leg this tool declares (declared: {declared}); a run \
             may only be completed by its own workbook/artefact leg",
            repr_j(&leg)
        ));
    }
    let result = verdict.get("result").cloned().unwrap_or(J::Null);
    if result != J::text("pass") {
        errors.push(format!(
            "verdict result must be 'pass' (got {})",
            repr_j(&result)
        ));
    }
    let checks: &[J] = match verdict.get("checks") {
        Some(J::Array(items)) if !items.is_empty() => items,
        _ => {
            errors.push("verdict must carry at least one check".to_owned());
            &[]
        }
    };
    for (index, check) in checks.iter().enumerate() {
        if !matches!(check, J::Object(_)) || !check.get("name").is_some_and(J::truthy) {
            errors.push(format!("check {index}: missing name"));
            continue;
        }
        let name = check.get("name").cloned().unwrap_or(J::Null);
        let Some(evidence) = check.get("evidence") else {
            errors.push(format!("check {}: no evidence object", repr_j(&name)));
            continue;
        };
        if !matches!(evidence, J::Object(_)) {
            errors.push(format!("check {}: no evidence object", repr_j(&name)));
            continue;
        }
        let has_command = evidence.get("command").is_some();
        let has_artefact = evidence.get("artefact").is_some();
        if has_command == has_artefact {
            errors.push(format!(
                "check {}: evidence must be exactly one of {{command, exit_code}} or {{artefact}}",
                repr_j(&name)
            ));
            continue;
        }
        if has_command {
            let exit_code = evidence.get("exit_code").cloned().unwrap_or(J::Null);
            if !matches!(&exit_code, J::Int(digits) if digits == "0") {
                errors.push(format!(
                    "check {}: command evidence exit_code must be 0 (got {})",
                    repr_j(&name),
                    repr_j(&exit_code)
                ));
            }
        } else {
            let artefact = evidence.get("artefact").cloned().unwrap_or(J::Null);
            if !artefact_in_repo(repo, &artefact) {
                errors.push(format!(
                    "check {}: artefact evidence {} does not exist under the repo",
                    repr_j(&name),
                    repr_j(&artefact)
                ));
            }
        }
    }
    errors
}

// ---------------------------------------------------------------------------
// Work orders and the Superpowers overlay.
// ---------------------------------------------------------------------------

fn work_order(tool: &J, record: &J, superpowers: &[String]) -> J {
    let get = |key: &str| tool.get(key).cloned().unwrap_or(J::Null);
    J::object(vec![
        ("run_id", record.get("run_id").cloned().unwrap_or(J::Null)),
        ("tool", get("name")),
        ("workbook", tool_workbook_j(tool)),
        ("kind", get("kind")),
        ("workflow", get("workflow")),
        ("subagent", get("subagent")),
        ("skills", get("skills")),
        (
            "superpowers",
            J::Array(superpowers.iter().map(|skill| J::text(skill)).collect()),
        ),
        ("entry_point", get("entry_point")),
        ("verification", get("verification")),
        ("termination", get("termination")),
        ("failure", get("failure")),
        ("state_dir", get("state_dir")),
        (
            "record_path",
            record.get("record_path").cloned().unwrap_or(J::Null),
        ),
    ])
}

fn work_order_preview(tool: &J, superpowers: &[String]) -> J {
    let blank = J::object(vec![("run_id", J::Null), ("record_path", J::Null)]);
    let order = work_order(tool, &blank, superpowers);
    let J::Object(entries) = order else {
        return order;
    };
    J::Object(
        entries
            .into_iter()
            .filter(|(key, _)| *key != points("run_id") && *key != points("record_path"))
            .collect(),
    )
}

/// Worker Superpowers skills a subcommand's brief carries (overlay).
fn superpowers_skills(repo: &Path, tool: &J) -> Vec<String> {
    let Ok((Some(overlay), _)) = superpowers::load(repo) else {
        return Vec::new();
    };
    let Some(name) = tool.get("name").and_then(J::as_str) else {
        return Vec::new();
    };
    overlay
        .skills_for(&points(&name))
        .into_iter()
        .map(string)
        .collect()
}

fn concurrency_refusal(selection: &Selection, holders: Vec<J>) -> (u8, J) {
    let first = holders.first().cloned().unwrap_or(J::Null);
    let get = |key: &str| first.get(key).cloned().unwrap_or(J::Null);
    (
        EXIT_BLOCKED,
        J::object(vec![
            ("selection", selection.to_j()),
            ("lock_holders", J::Array(holders)),
            ("existing_run", first.clone()),
            (
                "refusal",
                J::object(vec![
                    ("reason", J::text("same-tool-non-terminal-run")),
                    ("existing_run_id", get("run_id")),
                    ("tool", get("tool")),
                    ("status", get("status")),
                    ("last_transition", get("last_transition")),
                    ("next_allowed", get("next_allowed")),
                ]),
            ),
        ]),
    )
}

// ---------------------------------------------------------------------------
// Dispatch, transitions, resume (SPE-47137 / SPE-47138)
// ---------------------------------------------------------------------------

/// Resolve a tool and record the run BEFORE any work is described. With
/// `dry_run` nothing is persisted or logged and the exit codes mirror real
/// dispatch. Returns the exit code and the payload.
pub(crate) fn dispatch(
    repo: &Path,
    registry: &Registry,
    prompt: &str,
    explicit: Option<&str>,
    dry_run: bool,
    strict_first_token: bool,
) -> Outcome<(u8, J)> {
    let selection = select_tool(registry, prompt, explicit, strict_first_token)?;
    let effective_for_log = if selection.mode == "explicit_first_token" {
        selection
            .effective_prompt
            .as_deref()
            .map_or(J::Null, J::text)
    } else {
        J::Null
    };
    let log_record = J::object(vec![
        ("prompt", J::text(prompt)),
        ("effective_prompt", effective_for_log),
        ("mode", J::text(&selection.mode)),
        ("tool", selection.tool.as_deref().map_or(J::Null, J::text)),
        ("entry", selection.entry.clone()),
        ("workbook", selection.workbook.clone()),
        ("score", selection.score.map_or(J::Null, J::int)),
        (
            "cues_matched",
            J::Array(
                selection
                    .cues_matched
                    .iter()
                    .map(|cue| J::text(cue))
                    .collect(),
            ),
        ),
        ("rivals", J::Array(selection.rivals.clone())),
        ("rationale", J::text(&selection.rationale)),
    ]);
    if selection.mode == "parked" {
        let reason = selection
            .reason
            .clone()
            .unwrap_or_else(|| "ambiguous-selection".to_owned());
        let question = selection.question.clone().unwrap_or_else(|| {
            format!(
                "Which tool should run? Candidates scored within {} of each other and \
                 differ materially.",
                poteto_explain::AMBIGUITY_MARGIN
            )
        });
        let candidates = selection.candidates.clone().unwrap_or_default();
        let hitl = J::object(vec![
            ("action", J::text("yield")),
            ("needs", J::text("human-decision")),
            ("reason", J::text(&reason)),
            ("prompt", J::text(prompt)),
            ("candidates", J::Array(candidates.clone())),
            ("question", J::text(&question)),
        ]);
        if dry_run {
            let names: HashSet<String> = candidates
                .iter()
                .filter_map(|candidate| candidate.get("tool").and_then(J::as_str))
                .collect();
            let holders = lock_holders(repo, &names);
            return Ok((
                EXIT_BLOCKED,
                J::object(vec![
                    ("selection", selection.to_j()),
                    ("hitl", hitl),
                    ("would_persist", J::Bool(false)),
                    ("lock_holders", J::Array(holders)),
                ]),
            ));
        }
        let mut logged = log_record.clone();
        logged.set("run_id", J::Null);
        log_selection(repo, &cleaned(&logged))?;
        return Ok((
            EXIT_BLOCKED,
            J::object(vec![("selection", selection.to_j()), ("hitl", hitl)]),
        ));
    }
    let tool_name = selection.tool.clone().unwrap_or_default();
    let tool = registry.tool_j(&tool_name).cloned().unwrap_or(J::Null);
    let sp_skills = superpowers_skills(repo, &tool);
    if dry_run {
        let code = if selection.mode == "fallback" {
            EXIT_FALLBACK
        } else {
            EXIT_OK
        };
        let holders = lock_holders(repo, &HashSet::from([tool_name.clone()]));
        return Ok((
            code,
            J::object(vec![
                ("selection", selection.to_j()),
                ("work_order_preview", work_order_preview(&tool, &sp_skills)),
                ("would_persist", J::Bool(false)),
                ("lock_holders", J::Array(holders)),
            ]),
        ));
    }
    let holders = lock_holders(repo, &HashSet::from([tool_name.clone()]));
    if !holders.is_empty() {
        return Ok(concurrency_refusal(&selection, holders));
    }
    let root = py_resolve(repo);
    let mut created: Option<(J, PathBuf)> = None;
    for _attempt in 0..5 {
        let mut record = cleaned(&J::object(vec![
            ("run_id", J::text(&new_run_id())),
            ("tool", J::text(&tool_name)),
            ("status", J::text("selected")),
            (
                "prompt",
                selection
                    .effective_prompt
                    .as_deref()
                    .map_or(J::Null, J::text),
            ),
            ("selection", selection.record_subset()),
            ("verdict", J::Null),
            (
                "transitions",
                J::Array(vec![J::object(vec![
                    ("seq", J::int(1)),
                    ("from", J::Null),
                    ("to", J::text("selected")),
                    ("at", J::text(&now_stamp())),
                    (
                        "note",
                        J::text("record created before work; selection rationale attached"),
                    ),
                ])]),
            ),
        ]));
        let run_id = record.get("run_id").and_then(J::as_str).unwrap_or_default();
        let path = run_record_path(repo, &tool_name, &run_id)?;
        let shown = if path.starts_with(&root) {
            path.strip_prefix(&root)
                .map(path_text)
                .unwrap_or_else(|_| path_text(&path))
        } else {
            path_text(&path)
        };
        record.set("record_path", J::text(&shown));
        match create_record(repo, &record) {
            Ok(path) => {
                created = Some((record, path));
                break;
            }
            Err(Fail::Said(message)) if message.contains("File exists") => {
                continue;
            }
            Err(other) => return Err(other),
        }
    }
    let Some((record, path)) = created else {
        return Err(runner_error("could not mint a unique run id".to_owned()));
    };
    let run_id = record.get("run_id").and_then(J::as_str).unwrap_or_default();
    // Only a killed process leaves a selected record behind (it stays resumable).
    let outcome = (|| -> Outcome<(u8, J)> {
        let holder = claim_active(repo, &tool_name, &run_id)?;
        if let Some(holder) = holder {
            let _ = fs::remove_file(&path);
            return Ok(concurrency_refusal(&selection, vec![holder]));
        }
        let mut logged = log_record.clone();
        logged.set("run_id", J::text(&run_id));
        log_selection(repo, &cleaned(&logged))?;
        let code = if selection.mode == "fallback" {
            EXIT_FALLBACK
        } else {
            EXIT_OK
        };
        Ok((
            code,
            J::object(vec![
                ("selection", selection.to_j()),
                ("work_order", work_order(&tool, &record, &sp_skills)),
            ]),
        ))
    })();
    match outcome {
        Ok(done) => Ok(done),
        Err(fail) => {
            // Best effort: a failure to close the run must not replace the
            // original error.
            let _ = transition(
                repo,
                registry,
                &run_id,
                "failed",
                None,
                "dispatch raised before returning the work order",
            );
            Err(fail)
        }
    }
}

/// Move a run to a new state, persisting the transition first.
pub(crate) fn transition(
    repo: &Path,
    registry: &Registry,
    run_id: &str,
    to: &str,
    verdict: Option<&J>,
    note: &str,
) -> Outcome<(u8, J)> {
    let (_, path) = find_run(repo, run_id)?;
    let lock_path = lock_sidecar(&path);
    let _lock = fsio::locked(&lock_path, true).map_err(|error| match error {
        fsio::LockError::Busy(busy) => Fail::Said(busy.message().to_owned()),
        fsio::LockError::Failed(path, error) => os_fail(&error, &path),
    })?;
    let (mut record, _) = find_run(repo, run_id)?;
    let current = record.get("status").and_then(J::as_str).unwrap_or_default();
    if !TRANSITIONS.iter().any(|(state, _)| *state == to) {
        let states = TRANSITIONS
            .iter()
            .map(|(state, _)| *state)
            .collect::<Vec<_>>()
            .join(", ");
        return Err(runner_error(format!(
            "unknown state {}; states: {states}",
            repr_str(to)
        )));
    }
    let allowed = TRANSITIONS
        .iter()
        .find(|(state, _)| *state == current)
        .map_or(&[][..], |(_, allowed)| *allowed);
    if !allowed.contains(&to) {
        let from = if allowed.is_empty() {
            "terminal".to_owned()
        } else {
            allowed.join(", ")
        };
        return Err(Fail::Gate(format!(
            "transition {current} -> {to} is not allowed (from {current}: {from})"
        )));
    }
    if to == "done" {
        let tool_name = record.get("tool").and_then(J::as_str).unwrap_or_default();
        let Some(tool) = registry.tool_j(&tool_name) else {
            return Err(runner_error(format!(
                "run record {} is corrupt: unknown tool",
                path_text(&path)
            )));
        };
        let verdict = verdict.cloned().unwrap_or(J::Null);
        let errors = validate_verdict(repo, tool, &verdict);
        if !errors.is_empty() {
            return Err(Fail::Gate(format!(
                "completion refused: {}",
                errors.join("; ")
            )));
        }
        record.set("verdict", cleaned_verdict(&verdict));
    }
    record.set("status", J::text(to));
    let cleaned_note = clean_text(note);
    let note_text = if cleaned_note.is_empty() {
        format!("{current} -> {to}")
    } else {
        cleaned_note
    };
    let count = record
        .get("transitions")
        .and_then(J::as_array)
        .map_or(0, |items| items.len());
    if let Some(J::Array(items)) = record.get_mut("transitions") {
        items.push(J::object(vec![
            ("seq", J::int((count + 1) as i64)),
            ("from", J::text(&current)),
            ("to", J::text(to)),
            ("at", J::text(&now_stamp())),
            ("note", J::text(&note_text)),
        ]));
    }
    persist(repo, &record)?;
    if TERMINAL.contains(&to) {
        release_active(repo, &record);
    }
    // The Substrate receipt rides here in the script: off unless
    // SUBSTRATE_CAPTURE_TOOLS enables it, and never allowed to change the
    // run. This port sends none.
    let code = if to == "done" {
        EXIT_COMPLETE
    } else if to == "blocked" || to == "parked-hitl" {
        EXIT_BLOCKED
    } else {
        EXIT_OK
    };
    let total = record
        .get("transitions")
        .and_then(J::as_array)
        .map_or(0, |items| items.len());
    Ok((
        code,
        J::object(vec![
            ("run_id", J::text(run_id)),
            ("tool", record.get("tool").cloned().unwrap_or(J::Null)),
            ("status", J::text(to)),
            ("transitions", J::int(total as i64)),
        ]),
    ))
}

/// The record's `<run_id>.lock` sidecar: `with_suffix(".lock")` swaps only
/// the trailing `.json`.
fn lock_sidecar(path: &Path) -> PathBuf {
    let name = path
        .file_name()
        .map(|name| string(&pytext::decode(name.as_bytes())))
        .unwrap_or_default();
    let stem = name.strip_suffix(".json").unwrap_or(&name);
    path.with_file_name(format!("{stem}.lock"))
}

/// Honest read of a run record: what state it stopped in, what is owed.
pub fn resume(repo: &Path, run_id: &str) -> Outcome<J> {
    let (record, path) = find_run(repo, run_id)?;
    let status = record.get("status").and_then(J::as_str).unwrap_or_default();
    let transitions: Vec<J> = record
        .get("transitions")
        .and_then(J::as_array)
        .map(<[J]>::to_vec)
        .unwrap_or_default();
    let last = transitions.last().cloned().unwrap_or(J::Null);
    let owed = match status.as_str() {
        "selected" => {
            "dispatch was recorded but the run never started; start it (selected -> running) or mark it failed"
        }
        "running" => {
            "work was in progress when the record stopped; verify the work's real state before transitioning to verifying"
        }
        "verifying" => {
            "verification was in progress; re-run the tool's declared leg and submit its verdict"
        }
        "parked-hitl" => {
            "a human decision is owed (see the selection rationale) before the run can proceed"
        }
        "done" => "nothing; the run completed with a recorded verdict",
        "blocked" => "nothing automatic; the blocking reason is in the transition notes",
        _ => "nothing; the run failed and the record is its report",
    };
    let next: Vec<J> = TRANSITIONS
        .iter()
        .find(|(state, _)| *state == status)
        .map_or_else(Vec::new, |(_, allowed)| {
            allowed.iter().map(|state| J::text(state)).collect()
        });
    Ok(J::object(vec![
        ("run_id", J::text(run_id)),
        ("tool", record.get("tool").cloned().unwrap_or(J::Null)),
        ("status", J::text(&status)),
        ("terminal", J::Bool(TERMINAL.contains(&status.as_str()))),
        ("interrupted", J::Bool(!TERMINAL.contains(&status.as_str()))),
        ("last_transition", last),
        ("transitions_recorded", J::int(transitions.len() as i64)),
        (
            "verdict_recorded",
            J::Bool(!matches!(record.get("verdict"), None | Some(J::Null))),
        ),
        ("owed", J::text(owed)),
        ("next_allowed", J::Array(next)),
        ("record_path", J::text(&path_text(&path))),
    ]))
}

// ---------------------------------------------------------------------------
// The command line, as the script's `argparse` reads it.
// ---------------------------------------------------------------------------

const TOP_USAGE: &str = "usage: runner.py [-h] [--repo REPO] [--registry REGISTRY] [--self-test]\n                 {dispatch,transition,resume,status} ...";
const DISPATCH_USAGE: &str = "usage: runner.py dispatch [-h] [--tool TOOL] [--prompt PROMPT] [--dry-run]\n                          [--strict-first-token] [--json]";
const TRANSITION_USAGE: &str = "usage: runner.py transition [-h] --run RUN --to TO [--verdict VERDICT]\n                            [--note NOTE] [--json]";
const RESUME_USAGE: &str = "usage: runner.py resume [-h] --run RUN [--json]";
const STATUS_USAGE: &str = "usage: runner.py status [-h] --run RUN [--json]";

const TOP_OPTIONS: &[&str] = &["-h", "--help", "--repo", "--registry", "--self-test"];
const DISPATCH_OPTIONS: &[&str] = &[
    "-h",
    "--help",
    "--tool",
    "--prompt",
    "--dry-run",
    "--strict-first-token",
    "--json",
];
const TRANSITION_OPTIONS: &[&str] = &[
    "-h",
    "--help",
    "--run",
    "--to",
    "--verdict",
    "--note",
    "--json",
];
const RUN_OPTIONS: &[&str] = &["-h", "--help", "--run", "--json"];
const COMMANDS: &[&str] = &["dispatch", "transition", "resume", "status"];

/// An argparse error at the top parser: usage, then the error line, both to
/// stderr, exit 2.
fn top_error(message: &str) -> ExitCode {
    eprintln!("{TOP_USAGE}");
    eprintln!("runner.py: error: {message}");
    ExitCode::from(EXIT_USAGE)
}

/// An argparse error at a subcommand's parser.
fn sub_error(command: &str, usage: &str, message: &str) -> ExitCode {
    eprintln!("{usage}");
    eprintln!("runner.py {command}: error: {message}");
    ExitCode::from(EXIT_USAGE)
}

fn print_stdout(text: &str) {
    use std::io::Write as _;
    let _ = writeln!(std::io::stdout(), "{text}");
}

/// The long option a word names, allowing the unambiguous abbreviations
/// `argparse` allows: the option itself, or nothing where the word is no
/// prefix of one, or several.
fn named_option<'a>(word: &str, options: &[&'a str]) -> Option<Option<&'a str>> {
    let long: Vec<&str> = options
        .iter()
        .filter(|option| option.starts_with("--"))
        .copied()
        .collect();
    if let Some(exact) = long.iter().find(|option| **option == word) {
        return Some(Some(exact));
    }
    let matches: Vec<&str> = long
        .iter()
        .filter(|option| option.starts_with(word))
        .copied()
        .collect();
    match matches.as_slice() {
        [one] => Some(Some(one)),
        [] => None,
        _ => Some(None),
    }
}

fn is_option_like(word: &[u8]) -> bool {
    word.len() > 1 && word[0] == b'-' && word != b"--"
}

struct Top {
    repo: Vec<u8>,
    registry: Option<Vec<u8>>,
    self_test: bool,
    command: Option<(String, Vec<Vec<u8>>)>,
    extras: Vec<Vec<u8>>,
}

/// The top-level parse. An `Err` is the exit the parser already reported.
fn parse_top(arguments: &[&[u8]]) -> Result<Top, ExitCode> {
    let mut top = Top {
        repo: b".".to_vec(),
        registry: None,
        self_test: false,
        command: None,
        extras: Vec::new(),
    };
    let mut at = 0;
    let mut literal = false;
    while at < arguments.len() {
        let raw = arguments[at];
        at += 1;
        if !literal && raw == b"--" {
            literal = true;
            continue;
        }
        if !literal && (raw == b"-h" || raw == b"--help") {
            print_stdout(TOP_HELP);
            return Err(ExitCode::SUCCESS);
        }
        if !literal && is_option_like(raw) {
            let (head, attached) = crate::args::split_attached(raw);
            let head_text = word(head);
            match named_option(&head_text, TOP_OPTIONS) {
                Some(Some(name @ ("--repo" | "--registry"))) => {
                    let value = match attached {
                        Some(value) => value.to_vec(),
                        None => {
                            let next = arguments.get(at).copied();
                            match next.filter(|next| crate::args::is_value(next, TOP_OPTIONS)) {
                                Some(next) => {
                                    at += 1;
                                    next.to_vec()
                                }
                                None => {
                                    return Err(top_error(&format!(
                                        "argument {name}: expected one argument"
                                    )));
                                }
                            }
                        }
                    };
                    if name == "--repo" {
                        top.repo = value;
                    } else {
                        top.registry = Some(value);
                    }
                    continue;
                }
                Some(Some("--self-test")) => {
                    if let Some(value) = attached {
                        return Err(top_error(&format!(
                            "argument --self-test: ignored explicit argument {}",
                            repr_str(&word(value))
                        )));
                    }
                    top.self_test = true;
                    continue;
                }
                _ => {
                    top.extras.push(raw.to_vec());
                    continue;
                }
            }
        }
        // The first word nothing else takes is the subcommand.
        let name = word(raw);
        if COMMANDS.contains(&name.as_str()) {
            let rest: Vec<Vec<u8>> = arguments[at..].iter().map(|word| word.to_vec()).collect();
            top.command = Some((name, rest));
            return Ok(top);
        }
        return Err(top_error(&format!(
            "argument command: invalid choice: {} (choose from dispatch, transition, resume, status)",
            repr_str(&name)
        )));
    }
    Ok(top)
}

type SubSpec = (
    &'static str,
    &'static str,
    &'static [&'static str],
    &'static [&'static str],
    &'static [&'static str],
);

struct SubGiven {
    values: Vec<(String, Vec<u8>)>,
    flags: HashSet<String>,
    extras: Vec<Vec<u8>>,
}

impl SubGiven {
    fn last(&self, name: &str) -> Option<String> {
        self.values
            .iter()
            .rev()
            .find(|(given, _)| given == name)
            .map(|(_, value)| word(value))
    }

    fn last_raw(&self, name: &str) -> Option<Vec<u8>> {
        self.values
            .iter()
            .rev()
            .find(|(given, _)| given == name)
            .map(|(_, value)| value.clone())
    }
}

/// One subcommand's parse: its options, with unrecognized words collected
/// for the top parser to report, as `argparse` reports them.
fn parse_sub(
    command: &str,
    usage: &str,
    help: &str,
    options: &[&str],
    value_options: &[&str],
    flag_options: &[&str],
    words: &[Vec<u8>],
) -> Result<SubGiven, ExitCode> {
    let mut given = SubGiven {
        values: Vec::new(),
        flags: HashSet::new(),
        extras: Vec::new(),
    };
    let mut at = 0;
    let mut literal = false;
    while at < words.len() {
        let raw = &words[at];
        at += 1;
        if !literal && raw == b"--" {
            literal = true;
            continue;
        }
        if !literal && (raw == b"-h" || raw == b"--help") {
            print_stdout(help);
            return Err(ExitCode::SUCCESS);
        }
        if !literal && is_option_like(raw) {
            let (head, attached) = crate::args::split_attached(raw);
            let head_text = word(head);
            match named_option(&head_text, options) {
                Some(Some(name)) if value_options.contains(&name) => {
                    let value = match attached {
                        Some(value) => value.to_vec(),
                        None => {
                            let next = words.get(at);
                            match next.filter(|next| crate::args::is_value(next, options)) {
                                Some(next) => {
                                    at += 1;
                                    next.clone()
                                }
                                None => {
                                    return Err(sub_error(
                                        command,
                                        usage,
                                        &format!("argument {name}: expected one argument"),
                                    ));
                                }
                            }
                        }
                    };
                    given.values.push((name.to_owned(), value));
                    continue;
                }
                Some(Some(name)) if flag_options.contains(&name) => {
                    if let Some(value) = attached {
                        return Err(sub_error(
                            command,
                            usage,
                            &format!(
                                "argument {name}: ignored explicit argument {}",
                                repr_str(&word(value))
                            ),
                        ));
                    }
                    given.flags.insert(name.to_owned());
                    continue;
                }
                _ => {
                    given.extras.push(raw.clone());
                    continue;
                }
            }
        }
        given.extras.push(raw.clone());
    }
    Ok(given)
}

fn unrecognized(extras: &[Vec<u8>]) -> ExitCode {
    let joined = extras
        .iter()
        .map(|extra| word(extra))
        .collect::<Vec<_>>()
        .join(" ");
    top_error(&format!("unrecognized arguments: {joined}"))
}

/// `runner._print`: the plain rendering of a payload (the `--json` form is
/// `json.dumps(payload, indent=2)`).
fn print_payload(payload: &J, as_json: bool) {
    if as_json {
        print_stdout(&dumps_indented(payload));
        return;
    }
    let join = |value: Option<&J>| -> String {
        value
            .and_then(J::as_array)
            .map(|items| {
                items
                    .iter()
                    .filter_map(J::as_str)
                    .collect::<Vec<_>>()
                    .join(", ")
            })
            .unwrap_or_default()
    };
    if let Some(order) = payload.get("work_order") {
        let selection = payload.get("selection").cloned().unwrap_or(J::Null);
        let get = |key: &str| order.get(key).map_or("null".to_owned(), str_j);
        print_stdout(&format!(
            "selected: {} (run {})",
            get("tool"),
            get("run_id")
        ));
        print_stdout(&format!(
            "  mode: {}  rationale: {}",
            selection.get("mode").map_or("null".to_owned(), str_j),
            selection.get("rationale").map_or("null".to_owned(), str_j)
        ));
        let entry_point = order.get("entry_point").cloned().unwrap_or(J::Null);
        print_stdout(&format!(
            "  entry point: {}: {}",
            entry_point.get("type").map_or("null".to_owned(), str_j),
            entry_point.get("ref").map_or("null".to_owned(), str_j)
        ));
        let skills = join(order.get("skills"));
        print_stdout(&format!(
            "  subagent: {}  skills: {}",
            get("subagent"),
            if skills.is_empty() {
                "-".to_owned()
            } else {
                skills
            }
        ));
        let powers = join(order.get("superpowers"));
        print_stdout(&format!(
            "  superpowers: {}",
            if powers.is_empty() {
                "-".to_owned()
            } else {
                powers
            }
        ));
        print_stdout(&format!("  record: {}", get("record_path")));
        return;
    }
    if let Some(order) = payload.get("work_order_preview") {
        let selection = payload.get("selection").cloned().unwrap_or(J::Null);
        let get = |key: &str| order.get(key).map_or("null".to_owned(), str_j);
        print_stdout(&format!("selected (dry-run): {}", get("tool")));
        print_stdout(&format!(
            "  mode: {}  rationale: {}",
            selection.get("mode").map_or("null".to_owned(), str_j),
            selection.get("rationale").map_or("null".to_owned(), str_j)
        ));
        let entry_point = order.get("entry_point").cloned().unwrap_or(J::Null);
        print_stdout(&format!(
            "  entry point: {}: {}",
            entry_point.get("type").map_or("null".to_owned(), str_j),
            entry_point.get("ref").map_or("null".to_owned(), str_j)
        ));
        let skills = join(order.get("skills"));
        print_stdout(&format!(
            "  subagent: {}  skills: {}",
            get("subagent"),
            if skills.is_empty() {
                "-".to_owned()
            } else {
                skills
            }
        ));
        let powers = join(order.get("superpowers"));
        print_stdout(&format!(
            "  superpowers: {}",
            if powers.is_empty() {
                "-".to_owned()
            } else {
                powers
            }
        ));
        print_stdout(&format!(
            "  would_persist: {}",
            payload
                .get("would_persist")
                .map_or("null".to_owned(), str_j)
        ));
        return;
    }
    if let Some(hitl) = payload.get("hitl") {
        print_stdout(&format!(
            "PARKED for HITL: {}",
            hitl.get("reason").map_or("null".to_owned(), str_j)
        ));
        if let Some(candidates) = hitl.get("candidates").and_then(J::as_array) {
            for candidate in candidates {
                print_stdout(&format!(
                    "  candidate: {} score={} cues={}",
                    candidate.get("tool").map_or("null".to_owned(), str_j),
                    candidate.get("score").map_or("null".to_owned(), str_j),
                    candidate
                        .get("cues_matched")
                        .map_or("null".to_owned(), repr_j)
                ));
            }
        }
        print_stdout(&format!(
            "  question: {}",
            hitl.get("question").map_or("null".to_owned(), str_j)
        ));
        return;
    }
    if let Some(refusal) = payload.get("refusal") {
        print_stdout(&format!(
            "REFUSED: tool {} already has live run {} ({})",
            refusal.get("tool").map_or("null".to_owned(), str_j),
            refusal
                .get("existing_run_id")
                .map_or("null".to_owned(), str_j),
            refusal.get("status").map_or("null".to_owned(), str_j)
        ));
        let next = join(refusal.get("next_allowed"));
        print_stdout(&format!(
            "  next_allowed: {}",
            if next.is_empty() {
                "none".to_owned()
            } else {
                next
            }
        ));
        return;
    }
    if let J::Object(entries) = payload {
        for (key, value) in entries {
            print_stdout(&format!("{}: {}", string(key), str_j(value)));
        }
    }
}

/// Report a failure as `main` reports it, with its exit code.
fn report_fail(fail: &Fail) -> ExitCode {
    match fail {
        Fail::Gate(message) => {
            print_stdout(&format!("REFUSED: {message}"));
            ExitCode::from(EXIT_BLOCKED)
        }
        Fail::Runner(message) | Fail::Said(message) => {
            print_stdout(&format!("ERROR: {message}"));
            ExitCode::from(EXIT_USAGE)
        }
    }
}

pub fn run(arguments: &[&[u8]]) -> ExitCode {
    let top = match parse_top(arguments) {
        Ok(top) => top,
        Err(code) => return code,
    };
    if top.self_test {
        return self_test();
    }
    let Some((command, words)) = &top.command else {
        eprintln!("{TOP_USAGE}");
        return ExitCode::from(EXIT_USAGE);
    };
    let words: Vec<Vec<u8>> = words.clone();
    let (usage, help, options, value_options, flag_options): SubSpec = match command.as_str() {
        "dispatch" => (
            DISPATCH_USAGE,
            DISPATCH_HELP,
            DISPATCH_OPTIONS,
            &["--tool", "--prompt"],
            &["--dry-run", "--strict-first-token", "--json"],
        ),
        "transition" => (
            TRANSITION_USAGE,
            TRANSITION_HELP,
            TRANSITION_OPTIONS,
            &["--run", "--to", "--verdict", "--note"],
            &["--json"],
        ),
        "resume" => (
            RESUME_USAGE,
            RESUME_HELP,
            RUN_OPTIONS,
            &["--run"],
            &["--json"],
        ),
        _ => (
            STATUS_USAGE,
            STATUS_HELP,
            RUN_OPTIONS,
            &["--run"],
            &["--json"],
        ),
    };
    let given = match parse_sub(
        command,
        usage,
        help,
        options,
        value_options,
        flag_options,
        &words,
    ) {
        Ok(given) => given,
        Err(code) => return code,
    };
    // Required arguments are the subcommand parser's own check, ahead of the
    // top parser's unrecognized-arguments report.
    if command == "transition" {
        let mut missing: Vec<&str> = Vec::new();
        for required in ["--run", "--to"] {
            if given.last(required).is_none() {
                missing.push(required);
            }
        }
        if !missing.is_empty() {
            return sub_error(
                command,
                usage,
                &format!(
                    "the following arguments are required: {}",
                    missing.join(", ")
                ),
            );
        }
    }
    if (command == "resume" || command == "status") && given.last("--run").is_none() {
        return sub_error(
            command,
            usage,
            "the following arguments are required: --run",
        );
    }
    let mut extras = top.extras.clone();
    extras.extend(given.extras.iter().cloned());
    if !extras.is_empty() {
        return unrecognized(&extras);
    }
    let repo = py_resolve(&PathBuf::from(std::ffi::OsString::from_vec(
        top.repo.clone(),
    )));
    let registry_path = match &top.registry {
        Some(path) => PathBuf::from(std::ffi::OsString::from_vec(path.clone())),
        None => files::plugin_dir()
            .map(|dir| dir.join("registry/tools.json"))
            .unwrap_or_else(|| PathBuf::from("omp-plugin/registry/tools.json")),
    };
    let registry = match load_registry(&registry_path) {
        Ok(registry) => registry,
        Err(fail) => return report_fail(&fail),
    };
    let as_json = given.flags.contains("--json");
    match command.as_str() {
        "dispatch" => {
            let outcome = dispatch(
                &repo,
                &registry,
                &given.last("--prompt").unwrap_or_default(),
                given.last("--tool").as_deref(),
                given.flags.contains("--dry-run"),
                given.flags.contains("--strict-first-token"),
            );
            match outcome {
                Ok((code, payload)) => {
                    print_payload(&payload, as_json);
                    if let Some(warnings) = payload
                        .get("selection")
                        .and_then(|selection| selection.get("warnings"))
                        .and_then(J::as_array)
                    {
                        for warning in warnings {
                            eprintln!("WARNING: {}", warning.as_str().unwrap_or_default());
                        }
                    }
                    ExitCode::from(code)
                }
                Err(fail) => report_fail(&fail),
            }
        }
        "transition" => {
            let verdict = match given.last_raw("--verdict") {
                Some(raw) => {
                    let path = PathBuf::from(std::ffi::OsString::from_vec(raw));
                    match read_text(&path).and_then(|text| parse(&points(&text))) {
                        Ok(value) => Some(value),
                        Err(fail) => return report_fail(&fail),
                    }
                }
                None => None,
            };
            let outcome = transition(
                &repo,
                &registry,
                &given.last("--run").unwrap_or_default(),
                &given.last("--to").unwrap_or_default(),
                verdict.as_ref(),
                &given.last("--note").unwrap_or_default(),
            );
            match outcome {
                Ok((code, payload)) => {
                    print_payload(&payload, as_json);
                    ExitCode::from(code)
                }
                Err(fail) => report_fail(&fail),
            }
        }
        _ => {
            // resume and status are the same read.
            match resume(&repo, &given.last("--run").unwrap_or_default()) {
                Ok(payload) => {
                    print_payload(&payload, as_json);
                    ExitCode::from(EXIT_OK)
                }
                Err(fail) => report_fail(&fail),
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Self-test (conformance fixtures; the unittest suite mirrors these)
// ---------------------------------------------------------------------------

const FIXTURE_REGISTRY: &str = r#"{
  "registry_version": 1,
  "cue_namespace": {
    "version": 1,
    "governed_by": "fixture",
    "families": {
      "capability": {
        "description": "fixture capability cues",
        "weights": [2, 3, 4, 5]
      }
    }
  },
  "tools": [
    {
      "name": "alpha-fix",
      "kind": "task",
      "suite_entry": null,
      "workflow": "alpha-fix workflow",
      "subagent": "single worker",
      "skills": [],
      "cues": [["\\balpha fix\\b", 5, "capability"]],
      "verification": {
        "playbooks": ["plugins/pstack/skills/poteto-mode/playbooks/fix.md"],
        "artefacts": [],
        "done_check": "alpha-fix done-check",
        "ww_task": null
      },
      "termination": "alpha-fix terminates",
      "failure": "alpha-fix parks",
      "coverage": "covered",
      "entry_point": {"type": "contract", "ref": "omp-plugin/docs/command-suite.md#fixture"},
      "state_dir": ".gsd/alpha-fix"
    },
    {
      "name": "beta-build",
      "kind": "swarm",
      "suite_entry": null,
      "workflow": "beta-build workflow",
      "subagent": "workpool",
      "skills": [],
      "cues": [["\\bbeta build\\b", 5, "capability"]],
      "verification": {
        "playbooks": ["plugins/pstack/skills/poteto-mode/playbooks/build.md"],
        "artefacts": [],
        "done_check": "beta-build done-check",
        "ww_task": null
      },
      "termination": "beta-build terminates",
      "failure": "beta-build parks",
      "coverage": "covered",
      "entry_point": {"type": "contract", "ref": "omp-plugin/docs/command-suite.md#fixture"},
      "state_dir": ".gsd/beta-build"
    },
    {
      "name": "workbook-select",
      "kind": "task",
      "suite_entry": null,
      "workflow": "workbook-select workflow",
      "subagent": "single worker",
      "skills": [],
      "cues": [],
      "verification": {
        "playbooks": ["plugins/pstack/skills/poteto-mode/playbooks/quick.md"],
        "artefacts": [],
        "done_check": "workbook-select done-check",
        "ww_task": null
      },
      "termination": "workbook-select terminates",
      "failure": "workbook-select parks",
      "coverage": "covered",
      "entry_point": {"type": "contract", "ref": "omp-plugin/docs/command-suite.md#fixture"},
      "state_dir": ".gsd/workbook-select"
    }
  ]
}"#;

type Check<'a> = dyn FnMut(bool, &str, &mut usize, &mut Vec<String>) + 'a;

fn self_test() -> ExitCode {
    let mut checks: usize = 0;
    let mut failures: Vec<String> = Vec::new();
    let mut check = |cond: bool, label: &str, checks: &mut usize, failures: &mut Vec<String>| {
        *checks += 1;
        if !cond {
            failures.push(label.to_owned());
        }
    };
    let root = std::env::temp_dir().join(format!("gsd-runner-self-test-{}", std::process::id()));
    let _ = fs::remove_dir_all(&root);
    let code = self_test_inner(&root, &mut check, &mut checks, &mut failures);
    let _ = fs::remove_dir_all(&root);
    let _ = code;
    if failures.is_empty() {
        print_stdout(&format!("SELF-TEST OK ({checks} checks)"));
        ExitCode::from(EXIT_OK)
    } else {
        print_stdout("SELF-TEST FAIL");
        for failure in &failures {
            print_stdout(&format!("  {failure}"));
        }
        ExitCode::from(EXIT_FALLBACK)
    }
}

fn self_test_inner(
    root: &Path,
    check: &mut Check<'_>,
    checks: &mut usize,
    failures: &mut Vec<String>,
) -> Option<()> {
    let repo = root.join("repo");
    let registry_path = root.join("registry.json");
    fs::create_dir_all(&repo).ok()?;
    fs::write(&registry_path, FIXTURE_REGISTRY).ok()?;
    let registry = load_registry(&registry_path).ok()?;
    check(true, "fixture registry validates", checks, failures);
    let playbooks = repo.join("plugins/pstack/skills/poteto-mode/playbooks");
    fs::create_dir_all(&playbooks).ok()?;
    fs::write(playbooks.join("fix.md"), "# fix\n").ok()?;

    // explicit cue selection + record-before-work + rationale recorded
    let (code, out) = dispatch(
        &repo,
        &registry,
        "please alpha fix this",
        None,
        false,
        false,
    )
    .ok()?;
    let first_order = out.get("work_order").cloned().unwrap_or(J::Null);
    check(
        code == EXIT_OK
            && first_order.get("tool").and_then(J::as_str).as_deref() == Some("alpha-fix"),
        "autonomous cue selection",
        checks,
        failures,
    );
    let first_run = first_order
        .get("run_id")
        .and_then(J::as_str)
        .unwrap_or_default();
    let (record, _) = find_run(&repo, &first_run).ok()?;
    check(
        record.get("status").and_then(J::as_str).as_deref() == Some("selected")
            && record
                .get("transitions")
                .and_then(J::as_array)
                .and_then(|items| items.first())
                .and_then(|first| first.get("to"))
                .and_then(J::as_str)
                .as_deref()
                == Some("selected"),
        "record exists before work, first transition is the selection",
        checks,
        failures,
    );
    check(
        record
            .get("selection")
            .and_then(|selection| selection.get("mode"))
            .and_then(J::as_str)
            .as_deref()
            == Some("autonomous")
            && record
                .get("selection")
                .and_then(|selection| selection.get("cues_matched"))
                .and_then(J::as_array)
                .is_some_and(|items| !items.is_empty()),
        "selection rationale + cues recorded",
        checks,
        failures,
    );
    let (code2, out2) = dispatch(
        &repo,
        &registry,
        "please alpha fix this again",
        None,
        false,
        false,
    )
    .ok()?;
    check(
        code2 == EXIT_BLOCKED
            && out2
                .get("refusal")
                .and_then(|refusal| refusal.get("existing_run_id"))
                .and_then(J::as_str)
                .as_deref()
                == Some(first_run.as_str())
            && out2
                .get("refusal")
                .and_then(|refusal| refusal.get("next_allowed"))
                .and_then(J::as_array)
                .is_some_and(|items| {
                    items
                        .iter()
                        .any(|item| item.as_str().as_deref() == Some("running"))
                }),
        "live same-tool dispatch refused naming holder + next_allowed",
        checks,
        failures,
    );
    transition(&repo, &registry, &first_run, "blocked", None, "").ok()?;

    // explicit naming always wins
    let (code, out) = dispatch(
        &repo,
        &registry,
        "beta build everything",
        Some("alpha-fix"),
        false,
        false,
    )
    .ok()?;
    check(
        code == EXIT_OK
            && out
                .get("work_order")
                .and_then(|order| order.get("tool"))
                .and_then(J::as_str)
                .as_deref()
                == Some("alpha-fix")
            && out
                .get("selection")
                .and_then(|selection| selection.get("mode"))
                .and_then(J::as_str)
                .as_deref()
                == Some("explicit"),
        "explicit name wins over cues",
        checks,
        failures,
    );
    let run = out
        .get("work_order")
        .and_then(|order| order.get("run_id"))
        .and_then(J::as_str)
        .unwrap_or_default();
    transition(&repo, &registry, &run, "blocked", None, "").ok()?;

    // first-token naming wins without the flag; remainder is the prompt
    let (code, out) = dispatch(
        &repo,
        &registry,
        "alpha-fix do the thing",
        None,
        false,
        false,
    )
    .ok()?;
    let selection = out.get("selection").cloned().unwrap_or(J::Null);
    check(
        code == EXIT_OK
            && selection.get("mode").and_then(J::as_str).as_deref() == Some("explicit_first_token")
            && selection
                .get("effective_prompt")
                .and_then(J::as_str)
                .as_deref()
                == Some("do the thing")
            && selection.get("workbook").and_then(J::as_str).as_deref()
                == Some("plugins/pstack/skills/poteto-mode/playbooks/fix.md")
            && out
                .get("work_order")
                .and_then(|order| order.get("workbook"))
                == selection.get("workbook"),
        "first-token explicit selection",
        checks,
        failures,
    );
    let run = out
        .get("work_order")
        .and_then(|order| order.get("run_id"))
        .and_then(J::as_str)
        .unwrap_or_default();
    let (record, _) = find_run(&repo, &run).ok()?;
    check(
        record.get("prompt").and_then(J::as_str).as_deref() == Some("do the thing"),
        "run record prompt is the effective prompt",
        checks,
        failures,
    );
    transition(&repo, &registry, &run, "blocked", None, "").ok()?;

    // single +5 bare-name bonus (space form, name-literal cue suppressed)
    let alpha = registry.loaded.clone();
    let alpha_tool = poteto_explain::tools(&alpha)
        .first()
        .cloned()
        .unwrap_or(Loaded::Null);
    check(
        poteto_explain::score_tool("alpha fix", &alpha_tool).0 == 5,
        "bare name contributes exactly +5",
        checks,
        failures,
    );

    // near-miss first token: warn (never reroute); strict mode errors unrecorded
    let by_name = poteto_explain::by_name(&registry.loaded);
    let near_check = |prompt: &str, reason: &str, suggestion: &str| -> bool {
        poteto_explain::near_miss(&by_name, prompt).is_some_and(|near| {
            let near = near_miss_j(&near);
            near.get("reason").and_then(J::as_str).as_deref() == Some(reason)
                && near
                    .get("suggestions")
                    .and_then(J::as_array)
                    .and_then(|items| items.first())
                    .and_then(J::as_str)
                    .as_deref()
                    == Some(suggestion)
                && near
                    .get("suggestions")
                    .and_then(J::as_array)
                    .is_some_and(|items| items.len() == 1)
        })
    };
    check(
        near_check("alpha_fix do it", "separator", "alpha-fix"),
        "near-miss separator variant",
        checks,
        failures,
    );
    check(
        near_check("alpha-f", "prefix", "alpha-fix"),
        "near-miss prefix",
        checks,
        failures,
    );
    check(
        near_check("alpha-fx", "typo", "alpha-fix"),
        "near-miss typo",
        checks,
        failures,
    );
    check(
        poteto_explain::near_miss(&by_name, "alpha-fix do it").is_none(),
        "exact first token is not a near miss",
        checks,
        failures,
    );
    check(
        poteto_explain::near_miss(&by_name, "please alpha fix this").is_none(),
        "plain word is not a near miss",
        checks,
        failures,
    );
    let warned = select_tool(&registry, "alpha_fix do it", None, false).ok()?;
    let inner = select_tool_inner(&registry, "alpha_fix do it", None).ok()?;
    check(
        warned
            .warnings
            .as_ref()
            .is_some_and(|items| !items.is_empty())
            && warned
                .near_miss
                .as_ref()
                .and_then(|near| near.get("suggestions"))
                .and_then(J::as_array)
                .and_then(|items| items.first())
                .and_then(J::as_str)
                .as_deref()
                == Some("alpha-fix")
            && warned.mode == inner.mode,
        "near miss warns without changing the selection",
        checks,
        failures,
    );
    check(
        dispatch(&repo, &registry, "alpha_fix do it", None, false, true).is_err(),
        "strict first token refused",
        checks,
        failures,
    );

    // materially ambiguous selection parks for HITL
    let (code, out) = dispatch(
        &repo,
        &registry,
        "alpha fix and beta build together",
        None,
        false,
        false,
    )
    .ok()?;
    check(
        code == EXIT_BLOCKED
            && out
                .get("hitl")
                .and_then(|hitl| hitl.get("reason"))
                .and_then(J::as_str)
                .as_deref()
                == Some("ambiguous-selection"),
        "ambiguous selection parks for HITL",
        checks,
        failures,
    );
    let log_path = repo.join(".gsd/_dispatch/selections.jsonl");
    let log = fs::read_to_string(&log_path).unwrap_or_default();
    check(
        log.contains("parked"),
        "parked selection is logged",
        checks,
        failures,
    );

    // dry-run: zero persist/log on every path, exits mirror dispatch
    let base = py_resolve(&repo.join(".gsd"));
    let records_before = sorted_files(&base, "runs", ".json");
    let (code, out) = dispatch(
        &repo,
        &registry,
        "alpha fix and beta build together",
        None,
        true,
        false,
    )
    .ok()?;
    check(
        code == EXIT_BLOCKED
            && out
                .get("selection")
                .and_then(|selection| selection.get("mode"))
                .and_then(J::as_str)
                .as_deref()
                == Some("parked")
            && out.get("would_persist") == Some(&J::Bool(false)),
        "dry-run parked mirrors exit 3",
        checks,
        failures,
    );
    let (code, out) =
        dispatch(&repo, &registry, "please alpha fix this", None, true, false).ok()?;
    let preview = out.get("work_order_preview").cloned().unwrap_or(J::Null);
    check(
        code == EXIT_OK
            && preview.get("tool").and_then(J::as_str).as_deref() == Some("alpha-fix")
            && preview.get("run_id").is_none()
            && preview.get("record_path").is_none(),
        "dry-run preview mints no run",
        checks,
        failures,
    );
    let (code, out) = dispatch(
        &repo,
        &registry,
        "write a haiku about autumn rain",
        None,
        true,
        false,
    )
    .ok()?;
    check(
        code == EXIT_FALLBACK
            && out
                .get("work_order_preview")
                .and_then(|preview| preview.get("tool"))
                .and_then(J::as_str)
                .as_deref()
                == Some("workbook-select"),
        "dry-run fallback mirrors exit 1",
        checks,
        failures,
    );
    check(
        sorted_files(&base, "runs", ".json") == records_before
            && fs::read_to_string(&log_path).unwrap_or_default() == log,
        "dry-run mutates nothing",
        checks,
        failures,
    );

    // verdict gate: no done without an evidenced pass verdict
    let (_, out) = dispatch(&repo, &registry, "alpha fix the thing", None, false, false).ok()?;
    let run_id = out
        .get("work_order")
        .and_then(|order| order.get("run_id"))
        .and_then(J::as_str)
        .unwrap_or_default();
    transition(&repo, &registry, &run_id, "running", None, "").ok()?;
    transition(&repo, &registry, &run_id, "verifying", None, "").ok()?;
    check(
        matches!(
            transition(&repo, &registry, &run_id, "done", None, ""),
            Err(Fail::Gate(_))
        ),
        "done without verdict refused",
        checks,
        failures,
    );
    let (record, _) = find_run(&repo, &run_id).ok()?;
    check(
        record.get("status").and_then(J::as_str).as_deref() == Some("verifying"),
        "refused completion leaves the record unchanged",
        checks,
        failures,
    );
    let bad_verdict = J::object(vec![
        (
            "leg",
            J::text("plugins/pstack/skills/poteto-mode/playbooks/fix.md"),
        ),
        ("result", J::text("pass")),
        (
            "checks",
            J::Array(vec![J::object(vec![
                ("name", J::text("tests")),
                ("evidence", J::object(vec![])),
            ])]),
        ),
    ]);
    check(
        matches!(
            transition(&repo, &registry, &run_id, "done", Some(&bad_verdict), ""),
            Err(Fail::Gate(_))
        ),
        "evidence-free verdict refused",
        checks,
        failures,
    );
    let good_verdict = J::object(vec![
        (
            "leg",
            J::text("plugins/pstack/skills/poteto-mode/playbooks/fix.md"),
        ),
        ("result", J::text("pass")),
        (
            "checks",
            J::Array(vec![J::object(vec![
                ("name", J::text("tests")),
                (
                    "evidence",
                    J::object(vec![
                        ("command", J::text("pytest -q")),
                        ("exit_code", J::int(0)),
                    ]),
                ),
            ])]),
        ),
    ]);
    let completed = transition(&repo, &registry, &run_id, "done", Some(&good_verdict), "").ok()?;
    check(
        completed.0 == EXIT_COMPLETE
            && completed.1.get("status").and_then(J::as_str).as_deref() == Some("done"),
        "evidenced pass verdict completes the run",
        checks,
        failures,
    );

    // killed run: record supports an honest resume/report
    let (_, out) = dispatch(&repo, &registry, "alpha fix again", None, false, false).ok()?;
    let run_id = out
        .get("work_order")
        .and_then(|order| order.get("run_id"))
        .and_then(J::as_str)
        .unwrap_or_default();
    transition(&repo, &registry, &run_id, "running", None, "").ok()?;
    let report = resume(&repo, &run_id).ok()?;
    check(
        report.get("interrupted") == Some(&J::Bool(true))
            && report.get("status").and_then(J::as_str).as_deref() == Some("running")
            && report
                .get("next_allowed")
                .and_then(J::as_array)
                .is_some_and(|items| {
                    items
                        .iter()
                        .any(|item| item.as_str().as_deref() == Some("verifying"))
                }),
        "killed run resumes honestly",
        checks,
        failures,
    );

    // single-writer: a state write outside .gsd/ is refused
    check(
        matches!(
            assert_state_path(&repo, Path::new(".planning/STATE.md"), ".planning/STATE.md"),
            Err(Fail::Gate(_))
        ),
        ".planning write refused",
        checks,
        failures,
    );
    check(
        matches!(
            run_record_path(&repo, "../evil", "run-x"),
            Err(Fail::Gate(_))
        ),
        "path escape refused",
        checks,
        failures,
    );
    Some(())
}
const TOP_HELP: &str = "usage: runner.py [-h] [--repo REPO] [--registry REGISTRY] [--self-test]\n                 {dispatch,transition,resume,status} ...\n\nSubcommand dispatch and enforcement core for /gsd-poteto tools. Phase 4 of the\ngsd-poteto Core upgrade programme (P-SPE-19, SPE-47136 to SPE-47138). The\nPhase 1 forensic found the orchestration layer absent: /gsd-poteto took flags\nonly and the suite entries were prose contracts for a host LLM. This runner is\nthe enforcement core the Phase 5 primitives and the Phase 6/7 tool\nimplementations plug into. It does not execute tools itself; it resolves a\nsubcommand (explicitly named or autonomously selected), records the run, gates\nits state transitions, and hands the caller a work order describing the tool's\ncontract (entry point, subagent, skills, verification leg). Four mechanisms,\neach with conformance coverage in the self-test and in tests/test_runner.py:\n1. Selection with recorded rationale (SPE-47137). An explicit tool name always\nwins. Autonomous selection scores the prompt with the suite router's own\npatterns (suite_route.score_entry) for suite-linked tools and with the\nregistry's declared cues for the estate-derived tools. Below the router's\nconfidence threshold the run falls back to workbook-select, exactly like the\nrouter. When two materially different tools (different kind or different\ndeclared subagent) score within AMBIGUITY_MARGIN of each other, the runner\nrefuses to guess: it parks the selection for HITL (exit 3, a yield object, and\na line in .gsd/_dispatch/selections.jsonl). Every selection — explicit,\nautonomous, fallback, parked — records mode, score, cues matched and\nrationale. 2. Single-writer state (SPE-47136). The runner (with its gsd-run\nport) is the only writer of its run records, .gsd/<tool>/runs/<id>.json\n(run_record.py's .gsd/runs/ is a separate domain). It writes only under\n<repo>/.gsd/ — the Core-owned run-record area the Phase 3 boundary map assigns\nto Core. Any state path outside .gsd/ (a tool attempting its own state file, a\nwrite aimed at .planning/, a submodule path) is refused. Lifecycle truth in\n.planning/ continues to be written by GSD-Core's own workflows and CLI\nwriters; the runner never writes there, and a tool's done verdict must cite\nGSD-produced artefacts or workbook checks — the runner mints neither. 3.\nVerdict-gated completion (SPE-47136). A run reaches `done` only through the\nverifying state and only with a verdict: the leg must be one the tool's\nregistry record declares (a Workbook playbook, a declared artefact, or the\nnamed WW task covering the leg), the result must be \"pass\", and every check\nmust carry evidence — either a command with exit_code 0, or an artefact path\nthat exists under the target repo. A completion attempt without a verdict,\nwith a failing result, or with evidence-free checks is refused and the record\nis left unchanged. Run ids match ``[A-Za-z0-9][A-Za-z0-9._-]*``, a transition\nholds the record's ``<run_id>.lock`` flock (shared with gsd-run) from re-read\nto claim release, and secret-shaped values in the prompt, notes and verdict\nare replaced with ``[REDACTED]`` before they are persisted. A check's artefact\npath is kept as given: it names a validated path in the repository. 4. Run\nrecords and resumability (SPE-47138). Every transition is persisted (atomic\nwrite, the ralph_milestone.py pattern) BEFORE the work order for that state is\nreturned, so a killed run leaves a record whose last transition is the last\nthing that was actually authorised. `resume` reads the record and reports\nhonestly what state the run stopped in and what is owed; it never invents\nprogress. Run states: selected -> running -> verifying -> done, with blocked,\nfailed and parked-hitl reachable as the contract specifies. Terminal: done,\nblocked, failed. Usage: runner.py [--repo ROOT] dispatch [--tool NAME]\n[--prompt TEXT] [--dry-run] [--json] runner.py [--repo ROOT] transition --run\nID --to STATE [--verdict FILE] [--note TEXT] [--json] runner.py [--repo ROOT]\nresume --run ID [--json] runner.py [--repo ROOT] status --run ID [--json]\nrunner.py --self-test Exit codes: 0 ok, 1 fallback selection, 2 usage error, 3\nblocked / parked for HITL / gate refusal, 4 run complete. A crash exits 2,\nnever the fallback code. Standard library only, like the rest of the Core\ntooling.\n\npositional arguments:\n  {dispatch,transition,resume,status}\n    dispatch            resolve a tool and record the run\n    transition          move a run to a new state (recorded first)\n    resume              report a run's recorded state and what is owed\n    status              same read as resume\n\noptions:\n  -h, --help            show this help message and exit\n  --repo REPO           target repo root (holds .gsd/ and .planning/)\n  --registry REGISTRY   registry file (default: this repo's omp-\n                        plugin/registry/tools.json)\n  --self-test";

const DISPATCH_HELP: &str = "usage: runner.py dispatch [-h] [--tool TOOL] [--prompt PROMPT] [--dry-run]\n                          [--strict-first-token] [--json]\n\noptions:\n  -h, --help            show this help message and exit\n  --tool TOOL           explicit subcommand name (always wins)\n  --prompt PROMPT       free-text task for autonomous selection\n  --dry-run             select only; persist and log nothing\n  --strict-first-token  error (exit 2, nothing recorded) when the first token\n                        nearly names a subcommand\n  --json";

const TRANSITION_HELP: &str = "usage: runner.py transition [-h] --run RUN --to TO [--verdict VERDICT]\n                            [--note NOTE] [--json]\n\noptions:\n  -h, --help         show this help message and exit\n  --run RUN\n  --to TO\n  --verdict VERDICT  verdict JSON file (required for --to done)\n  --note NOTE\n  --json";

const RESUME_HELP: &str = "usage: runner.py resume [-h] --run RUN [--json]\n\noptions:\n  -h, --help  show this help message and exit\n  --run RUN\n  --json";

const STATUS_HELP: &str = "usage: runner.py status [-h] --run RUN [--json]\n\noptions:\n  -h, --help  show this help message and exit\n  --run RUN\n  --json";
