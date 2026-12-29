//! `marketplace-inventory`: the port of `omp-plugin/scripts/marketplace_inventory.py`. It checks a
//! plugins tree against its marketplace manifest, with the same part of JSON Schema as the script, and
//! writes nothing.

use std::cmp::Ordering;
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::ffi::OsString;
use std::fs;
use std::io;
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::sync::LazyLock;

use regex::Regex;

use crate::args;
use crate::files::{self, join, normpath, parent, pure};
use crate::pyjson::{self, LoadError, Loaded, Value};
use crate::pyregex::Pattern;
use crate::pytext::{self, strip_points, universal_newlines};

const COMMAND: &str = "gsd marketplace-inventory";

const SPEC: args::Spec = args::Spec {
    values: &["--root"],
    flags: &[],
    python_only: &["--self-test"],
    operand: None,
};

const HELP: &str = "usage: gsd marketplace-inventory [-h] --root DIR

Read-only inventory of a plugins tree against its .cursor-plugin/marketplace.json;
prints sorted JSON to stdout.

  --root DIR  plugins root holding .cursor-plugin/ (required)

Exit codes: 0 = all manifests present and valid, 1 = missing/invalid manifest
findings, 2 = usage error.";

const MARKETPLACE: &str = ".cursor-plugin/marketplace.json";
const MANIFEST_CANDIDATES: [&str; 3] = [
    ".cursor-plugin/plugin.json",
    ".claude-plugin/plugin.json",
    "plugin.json",
];
const REMOTE_PREFIXES: [&str; 4] = ["http://", "https://", "git@", "ssh://"];

/// How deep a schema may follow a value or itself, about where Python runs out of stack.
const MAX_DEPTH: usize = 990;

// The schemas used where the tree has none, as the script embeds them.
macro_rules! semver {
    () => {
        r#""^(0|[1-9]\\d*)\\.(0|[1-9]\\d*)\\.(0|[1-9]\\d*)(?:-((?:0|[1-9]\\d*|\\d*[a-zA-Z-][0-9a-zA-Z-]*)(?:\\.(?:0|[1-9]\\d*|\\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?$""#
    };
}
macro_rules! name {
    () => {
        r#"{"type": "string", "minLength": 1, "pattern": "^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$"}"#
    };
}
macro_rules! min_client_versions {
    () => {
        concat!(
            r#"{"type": "object", "minProperties": 1, "additionalProperties": {"oneOf": [{"type": "string", "pattern": "#,
            semver!(),
            r#"}, {"const": "never"}]}}"#
        )
    };
}
macro_rules! author {
    () => {
        r#"{"type": "object", "required": ["name"], "additionalProperties": false, "properties": {"name": {"type": "string", "minLength": 1}, "email": {"type": "string", "format": "email"}}}"#
    };
}
macro_rules! strings {
    () => {
        r#"{"oneOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}}]}"#
    };
}

const MARKETPLACE_SCHEMA: &str = concat!(
    r#"{"type": "object", "required": ["name", "plugins"], "additionalProperties": false, "properties": {
    "name": {"type": "string", "minLength": 1},
    "owner": "#,
    author!(),
    r#",
    "metadata": {"type": "object"},
    "plugins": {"type": "array", "items": {"type": "object", "required": ["name", "source"],
        "additionalProperties": false, "properties": {
            "name": "#,
    name!(),
    r#",
            "source": {"type": "string", "minLength": 1},
            "description": {"type": "string"},
            "minClientVersions": "#,
    min_client_versions!(),
    "}}}}}"
);

const PLUGIN_SCHEMA: &str = concat!(
    r#"{"type": "object", "required": ["name"], "additionalProperties": false, "properties": {
    "name": "#,
    name!(),
    r#",
    "displayName": {"type": "string"},
    "description": {"type": "string"},
    "version": {"type": "string"},
    "minClientVersions": "#,
    min_client_versions!(),
    r#",
    "author": "#,
    author!(),
    r#",
    "publisher": {"type": "string", "minLength": 1},
    "homepage": {"type": "string", "format": "uri"},
    "repository": {"type": "string", "format": "uri"},
    "license": {"type": "string"},
    "logo": {"type": "string"},
    "keywords": {"type": "array", "items": {"type": "string"}},
    "category": {"type": "string"},
    "tags": {"type": "array", "items": {"type": "string"}},
    "commands": "#,
    strings!(),
    r#",
    "agents": "#,
    strings!(),
    r#",
    "skills": "#,
    strings!(),
    r#",
    "rules": "#,
    strings!(),
    r#",
    "hooks": {"oneOf": [{"type": "string"}, {"type": "object"}]},
    "variables": {"type": "object", "required": ["type"], "properties": {
        "type": {"const": "object"},
        "properties": {"type": "object"},
        "required": {"type": "array", "items": {"type": "string"}, "uniqueItems": true}}},
    "mcpServers": {"oneOf": [{"type": "string"}, {"type": "object"},
        {"type": "array", "items": {"oneOf": [{"type": "string"}, {"type": "object"}]}}]}}}"#
);

/// A string as Python holds it: a manifest can write lone surrogates, and a file name can hold them.
type Text = Vec<u32>;
type Object = BTreeMap<Text, Loaded>;

/// Why there is no report.
enum Stop {
    /// Exit 2: a schema asks for something that can't be done here as the script does it.
    Unsupported(String),
    /// Exit 1, where the script ends in a traceback.
    Failed(String),
}

/// What a message is put together from.
trait Written {
    fn write(&self, message: &mut Text);
}

impl Written for &str {
    fn write(&self, message: &mut Text) {
        message.extend(self.chars().map(u32::from));
    }
}

impl Written for String {
    fn write(&self, message: &mut Text) {
        self.as_str().write(message);
    }
}

impl Written for Text {
    fn write(&self, message: &mut Text) {
        message.extend_from_slice(self);
    }
}

impl Written for &[u32] {
    fn write(&self, message: &mut Text) {
        message.extend_from_slice(self);
    }
}

fn joined(parts: &[&dyn Written]) -> Text {
    let mut message = Vec::new();
    for part in parts {
        part.write(&mut message);
    }
    message
}

fn text(value: &str) -> Text {
    value.chars().map(u32::from).collect()
}

fn member<'a>(table: &'a Object, key: &str) -> Option<&'a Loaded> {
    table.get(&text(key))
}

/// `if value:` in Python.
fn truthy(value: &Loaded) -> bool {
    match value {
        Loaded::Null => false,
        Loaded::Bool(value) => *value,
        Loaded::Int(number) => number != "0",
        Loaded::Float(number) => *number != 0.0,
        Loaded::Str(points) => !points.is_empty(),
        Loaded::Array(items) => !items.is_empty(),
        Loaded::Object(entries) => !entries.is_empty(),
    }
}

#[derive(Clone, Copy)]
enum Number<'a> {
    Int(&'a str),
    Float(f64),
}

/// The value as a number. `True` and `False` are integers to Python.
fn number(value: &Loaded) -> Option<Number<'_>> {
    match value {
        Loaded::Bool(value) => Some(Number::Int(if *value { "1" } else { "0" })),
        Loaded::Int(number) => Some(Number::Int(number)),
        Loaded::Float(number) => Some(Number::Float(*number)),
        _ => None,
    }
}

/// Two integers as `str` writes them.
fn compare_integers(left: &str, right: &str) -> Ordering {
    let split = |number: &str| match number.strip_prefix('-') {
        Some(digits) => (true, digits.to_owned()),
        None => (false, number.to_owned()),
    };
    let ((left_down, left), (right_down, right)) = (split(left), split(right));
    let size = left.len().cmp(&right.len()).then_with(|| left.cmp(&right));
    match (left_down, right_down) {
        (false, false) => size,
        (true, true) => size.reverse(),
        (false, true) => Ordering::Greater,
        (true, false) => Ordering::Less,
    }
}

/// An integer against a float, exactly, as Python compares them. `None` for `nan`.
fn compare_mixed(integer: &str, float: f64) -> Option<Ordering> {
    if float.is_nan() {
        return None;
    }
    if float.is_infinite() {
        return Some(if float > 0.0 {
            Ordering::Less
        } else {
            Ordering::Greater
        });
    }
    let whole = format!("{:.0}", float.trunc());
    let whole = if whole == "-0" { "0" } else { &whole };
    let rest = float - float.trunc();
    Some(compare_integers(integer, whole).then(if rest > 0.0 {
        Ordering::Less
    } else if rest < 0.0 {
        Ordering::Greater
    } else {
        Ordering::Equal
    }))
}

fn compare(left: Number<'_>, right: Number<'_>) -> Option<Ordering> {
    match (left, right) {
        (Number::Int(left), Number::Int(right)) => Some(compare_integers(left, right)),
        (Number::Int(left), Number::Float(right)) => compare_mixed(left, right),
        (Number::Float(left), Number::Int(right)) => {
            compare_mixed(right, left).map(Ordering::reverse)
        }
        (Number::Float(left), Number::Float(right)) => left.partial_cmp(&right),
    }
}

/// `==` in Python. Every `NaN` that `json` reads is one object, which a list or a `dict` takes as
/// equal to itself and `!=` does not.
fn equal(left: &Loaded, right: &Loaded, same_nan: bool) -> bool {
    if let (Some(left), Some(right)) = (number(left), number(right)) {
        return match compare(left, right) {
            Some(order) => order == Ordering::Equal,
            None => {
                same_nan
                    && matches!((left, right), (Number::Float(a), Number::Float(b))
                        if a.is_nan() && b.is_nan())
            }
        };
    }
    match (left, right) {
        (Loaded::Null, Loaded::Null) => true,
        (Loaded::Str(left), Loaded::Str(right)) => left == right,
        (Loaded::Array(left), Loaded::Array(right)) => {
            left.len() == right.len() && left.iter().zip(right).all(|(a, b)| equal(a, b, true))
        }
        (Loaded::Object(left), Loaded::Object(right)) => {
            left.len() == right.len()
                && left
                    .iter()
                    .zip(right)
                    .all(|((a, x), (b, y))| a == b && equal(x, y, true))
        }
        _ => false,
    }
}

/// Characters that `repr` writes as escapes: the `C` and `Z` categories, but for the space.
static UNPRINTABLE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"^[\p{C}\p{Z}]$").expect("the pattern is fixed"));

/// `repr` of a string.
fn quote(points: &[u32], out: &mut Text) {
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
        escape.write(out);
    }
    out.push(mark);
}

/// `str` of a float.
fn float_text(value: f64) -> String {
    if value.is_nan() {
        "nan".to_owned()
    } else if value.is_infinite() {
        let sign = if value < 0.0 { "-" } else { "" };
        format!("{sign}inf")
    } else {
        pyjson::dumps_line(&Loaded::Float(value))
    }
}

/// `repr` of what `json.loads` made.
fn repr(value: &Loaded, out: &mut Text) -> Result<(), Stop> {
    match value {
        Loaded::Null => "None".write(out),
        Loaded::Bool(true) => "True".write(out),
        Loaded::Bool(false) => "False".write(out),
        Loaded::Int(number) => number.write(out),
        Loaded::Float(number) => float_text(*number).write(out),
        Loaded::Str(points) => quote(points, out),
        Loaded::Array(items) => {
            "[".write(out);
            for (index, item) in items.iter().enumerate() {
                if index > 0 {
                    ", ".write(out);
                }
                repr(item, out)?;
            }
            "]".write(out);
        }
        Loaded::Object(entries) => {
            // The order the keys were written in is not kept here.
            if entries.len() > 1 {
                return Err(Stop::Unsupported(
                    "a schema shows an object of several keys in a message".to_owned(),
                ));
            }
            "{".write(out);
            for (key, item) in entries {
                quote(key, out);
                ": ".write(out);
                repr(item, out)?;
            }
            "}".write(out);
        }
    }
    Ok(())
}

fn shown(value: &Loaded) -> Result<Text, Stop> {
    let mut out = Vec::new();
    repr(value, &mut out)?;
    Ok(out)
}

/// `str` of what `json.loads` made.
fn string(value: &Loaded) -> Result<Text, Stop> {
    match value {
        Loaded::Str(points) => Ok(points.clone()),
        _ => shown(value),
    }
}

fn type_name(value: &Loaded) -> &'static str {
    match value {
        Loaded::Null => "null",
        Loaded::Bool(_) => "boolean",
        Loaded::Object(_) => "object",
        Loaded::Array(_) => "array",
        Loaded::Str(_) => "string",
        Loaded::Int(_) => "integer",
        Loaded::Float(_) => "number",
    }
}

fn type_fits(value: &Loaded, wanted: &Loaded) -> bool {
    let Loaded::Str(wanted) = wanted else {
        return true;
    };
    // A name with a surrogate in it is none of these.
    let Some(wanted) = wanted
        .iter()
        .map(|&point| char::from_u32(point))
        .collect::<Option<String>>()
    else {
        return true;
    };
    match wanted.as_str() {
        "object" => type_name(value) == "object",
        "array" => type_name(value) == "array",
        "string" => type_name(value) == "string",
        "boolean" => type_name(value) == "boolean",
        "null" => type_name(value) == "null",
        "integer" => type_name(value) == "integer",
        "number" => matches!(value, Loaded::Int(_) | Loaded::Float(_)),
        _ => true,
    }
}

fn resolve_ref<'a>(reference: &Loaded, root: &'a Loaded) -> Option<&'a Object> {
    let Loaded::Str(reference) = reference else {
        return None;
    };
    let mut current = root;
    if reference.as_slice() != text("#") {
        let rest = reference.strip_prefix(text("#/").as_slice())?;
        for part in rest.split(|&point| point == u32::from('/')) {
            let part = replaced(&replaced(part, "~1", "/"), "~0", "~");
            let Loaded::Object(table) = current else {
                return None;
            };
            current = table.get(&part)?;
        }
    }
    match current {
        Loaded::Object(table) => Some(table),
        _ => None,
    }
}

/// `str.replace` of a two-character `from`.
fn replaced(points: &[u32], from: &str, to: &str) -> Text {
    let (from, to) = (text(from), text(to));
    let mut out = Vec::with_capacity(points.len());
    let mut rest = points;
    while let Some(&point) = rest.first() {
        if let Some(after) = rest.strip_prefix(from.as_slice()) {
            out.extend_from_slice(&to);
            rest = after;
        } else {
            out.push(point);
            rest = &rest[1..];
        }
    }
    out
}

fn length(count: usize) -> String {
    count.to_string()
}

/// The script's `validate_instance`. The order of its errors doesn't matter: each list is sorted and
/// made unique before it is printed.
struct Validator<'a> {
    root: &'a Loaded,
    patterns: &'a mut HashMap<Text, Option<Pattern>>,
    errors: Vec<Text>,
}

impl Validator<'_> {
    fn search(&mut self, pattern: &[u32], instance: &[u32]) -> Result<bool, Stop> {
        let found = self
            .patterns
            .entry(pattern.to_vec())
            .or_insert_with(|| Pattern::new(pattern));
        found
            .as_ref()
            .and_then(|found| found.search(instance))
            .ok_or_else(|| {
                let pattern: String = pattern
                    .iter()
                    .map(|&point| char::from_u32(point).unwrap_or(char::REPLACEMENT_CHARACTER))
                    .collect();
                let pattern = args::printable(pattern.as_bytes());
                Stop::Unsupported(format!(
                    "schema pattern '{pattern}' can't be matched as Python would"
                ))
            })
    }

    fn say(&mut self, path: &[u32], parts: &[&dyn Written]) {
        let mut message = path.to_vec();
        ": ".write(&mut message);
        message.extend(joined(parts));
        self.errors.push(message);
    }

    /// Whether the instance passes, with the errors of the attempt thrown away.
    fn passes(
        &mut self,
        instance: &Loaded,
        schema: &Loaded,
        path: &[u32],
        depth: usize,
    ) -> Result<bool, Stop> {
        let before = self.errors.len();
        self.check(instance, schema, path, depth)?;
        let passed = self.errors.len() == before;
        self.errors.truncate(before);
        Ok(passed)
    }

    fn check(
        &mut self,
        instance: &Loaded,
        schema: &Loaded,
        path: &[u32],
        depth: usize,
    ) -> Result<(), Stop> {
        if depth > MAX_DEPTH {
            return Err(Stop::Failed("the schema recurses too deeply".to_owned()));
        }
        match schema {
            Loaded::Object(schema) => self.keywords(instance, schema, path, depth),
            _ => Ok(()),
        }
    }

    fn keywords(
        &mut self,
        instance: &Loaded,
        schema: &Object,
        path: &[u32],
        depth: usize,
    ) -> Result<(), Stop> {
        if depth > MAX_DEPTH {
            return Err(Stop::Failed("the schema recurses too deeply".to_owned()));
        }
        let get = |key: &str| member(schema, key);
        if let Some(reference) = get("$ref") {
            let Some(target) = resolve_ref(reference, self.root) else {
                let reference = string(reference)?;
                self.say(path, &[&"unresolvable $ref '", &reference, &"'"]);
                return Ok(());
            };
            self.keywords(instance, target, path, depth + 1)?;
        }
        if let Some(wanted) = get("const")
            && !equal(instance, wanted, false)
        {
            let wanted = shown(wanted)?;
            self.say(path, &[&"must equal ", &wanted]);
        }
        if let Some(choices @ Loaded::Array(items)) = get("enum")
            && !items.iter().any(|item| equal(instance, item, true))
        {
            let choices = shown(choices)?;
            self.say(path, &[&"must be one of ", &choices]);
        }
        if let Some(Loaded::Array(choices)) = get("oneOf")
            && !choices.is_empty()
        {
            let mut matched = 0;
            for choice in choices {
                matched += usize::from(self.passes(instance, choice, path, depth + 2)?);
            }
            if matched != 1 {
                let matched = length(matched);
                self.say(
                    path,
                    &[
                        &"must match exactly one schema in oneOf (matched ",
                        &matched,
                        &")",
                    ],
                );
            }
        }
        if let Some(wanted) = get("type").filter(|wanted| !matches!(wanted, Loaded::Null)) {
            let wanted = match wanted {
                Loaded::Array(names) => names.iter().collect(),
                _ => vec![wanted],
            };
            if !wanted.iter().any(|name| type_fits(instance, name)) {
                let mut label = Vec::new();
                for (index, name) in wanted.iter().enumerate() {
                    if index > 0 {
                        "|".write(&mut label);
                    }
                    label.extend(string(name)?);
                }
                let got = type_name(instance);
                self.say(path, &[&"expected type ", &label, &" but got ", &got]);
                return Ok(());
            }
        }
        match instance {
            Loaded::Object(entries) => self.object(entries, schema, path, depth),
            Loaded::Array(items) => self.array(items, schema, path, depth),
            Loaded::Str(points) => self.text(points, schema, path),
            Loaded::Int(_) | Loaded::Float(_) => self.bounds(instance, schema, path),
            _ => Ok(()),
        }
    }

    /// `minProperties`, `minItems` and the other limits on a count: only an integer counts.
    fn limit(
        &mut self,
        schema: &Object,
        key: &str,
        count: usize,
        below: bool,
        path: &[u32],
        said: &str,
    ) -> Result<(), Stop> {
        let Some(limit) = member(schema, key) else {
            return Ok(());
        };
        if !matches!(limit, Loaded::Int(_) | Loaded::Bool(_)) {
            return Ok(());
        }
        let count = length(count);
        let wanted = if below {
            Ordering::Greater
        } else {
            Ordering::Less
        };
        let order = number(limit).and_then(|limit| compare(limit, Number::Int(&count)));
        if order == Some(wanted) {
            let limit = string(limit)?;
            self.say(path, &[&said, &" ", &limit]);
        }
        Ok(())
    }

    /// `required`, which the script sorts and then looks up one by one.
    fn required(&mut self, instance: &Object, schema: &Object, path: &[u32]) -> Result<(), Stop> {
        let Some(required) = member(schema, "required").filter(|value| truthy(value)) else {
            return Ok(());
        };
        let unsortable = || Stop::Failed("`required` can't be sorted or looked up".to_owned());
        let fields: Vec<Loaded> = match required {
            Loaded::Array(items) => {
                let held = |item: &Loaded| matches!(item, Loaded::Array(_) | Loaded::Object(_));
                let alike = items.len() < 2
                    || items.iter().all(|item| matches!(item, Loaded::Str(_)))
                    || items.iter().all(|item| number(item).is_some());
                if items.iter().any(held) || !alike {
                    return Err(unsortable());
                }
                items.clone()
            }
            Loaded::Str(points) => points
                .iter()
                .map(|&point| Loaded::Str(vec![point]))
                .collect(),
            Loaded::Object(entries) => entries.keys().cloned().map(Loaded::Str).collect(),
            _ => return Err(unsortable()),
        };
        for field in &fields {
            if !matches!(field, Loaded::Str(name) if instance.contains_key(name)) {
                let field = string(field)?;
                self.say(path, &[&"missing required field '", &field, &"'"]);
            }
        }
        Ok(())
    }

    fn object(
        &mut self,
        instance: &Object,
        schema: &Object,
        path: &[u32],
        depth: usize,
    ) -> Result<(), Stop> {
        self.required(instance, schema, path)?;
        let count = instance.len();
        self.limit(
            schema,
            "minProperties",
            count,
            true,
            path,
            "fewer than minProperties",
        )?;
        self.limit(
            schema,
            "maxProperties",
            count,
            false,
            path,
            "more than maxProperties",
        )?;
        let properties = member(schema, "properties").filter(|value| truthy(value));
        let additional = member(schema, "additionalProperties");
        for (key, value) in instance {
            let child = joined(&[&path, &".", key]);
            let unusable = || Stop::Failed("`properties` can't be looked up".to_owned());
            let property = match properties {
                None => None,
                Some(Loaded::Object(properties)) => properties.get(key),
                Some(Loaded::Array(names)) => {
                    let named = |name: &Loaded| matches!(name, Loaded::Str(name) if name == key);
                    if names.iter().any(named) {
                        return Err(unusable());
                    }
                    None
                }
                Some(Loaded::Str(names)) => {
                    if key.is_empty() || names.windows(key.len()).any(|part| part == key) {
                        return Err(unusable());
                    }
                    None
                }
                Some(_) => return Err(unusable()),
            };
            match (property, additional) {
                (Some(property), _) => self.check(value, property, &child, depth + 1)?,
                (None, Some(Loaded::Bool(false))) => {
                    self.say(&child, &[&"additional property not allowed"]);
                }
                (None, Some(additional @ Loaded::Object(_))) => {
                    self.check(value, additional, &child, depth + 1)?;
                }
                _ => {}
            }
        }
        Ok(())
    }

    fn array(
        &mut self,
        instance: &[Loaded],
        schema: &Object,
        path: &[u32],
        depth: usize,
    ) -> Result<(), Stop> {
        if let Some(items @ Loaded::Object(_)) = member(schema, "items") {
            for (index, item) in instance.iter().enumerate() {
                let child = joined(&[&path, &"[", &length(index), &"]"]);
                self.check(item, items, &child, depth + 1)?;
            }
        }
        if member(schema, "uniqueItems").is_some_and(truthy) {
            let mut seen = BTreeSet::new();
            let mut duplicate = false;
            for item in instance {
                duplicate |= !seen.insert(pyjson::dumps_line(item));
            }
            if duplicate {
                self.say(path, &[&"items must be unique"]);
            }
        }
        self.limit(
            schema,
            "minItems",
            instance.len(),
            true,
            path,
            "fewer than minItems",
        )
    }

    fn text(&mut self, instance: &[u32], schema: &Object, path: &[u32]) -> Result<(), Stop> {
        let count = instance.len();
        self.limit(
            schema,
            "minLength",
            count,
            true,
            path,
            "shorter than minLength",
        )?;
        self.limit(
            schema,
            "maxLength",
            count,
            false,
            path,
            "longer than maxLength",
        )?;
        if let Some(Loaded::Str(pattern)) = member(schema, "pattern")
            && !self.search(pattern, instance)?
        {
            self.say(path, &[&"does not match pattern '", pattern, &"'"]);
        }
        let Some(Loaded::Str(format)) = member(schema, "format") else {
            return Ok(());
        };
        if *format == text("email") {
            if !self.search(&text(r"^[^@\s]+@[^@\s]+\.[^@\s]+$"), instance)? {
                self.say(path, &[&"not a valid email"]);
            }
        } else if *format == text("uri")
            && !self.search(&text(r"^[a-zA-Z][a-zA-Z0-9+.-]*:\S+$"), instance)?
        {
            self.say(path, &[&"not a valid uri"]);
        }
        Ok(())
    }

    fn bounds(&mut self, instance: &Loaded, schema: &Object, path: &[u32]) -> Result<(), Stop> {
        let Some(instance) = number(instance) else {
            return Ok(());
        };
        for (key, wanted, said) in [
            ("minimum", Ordering::Greater, "less than minimum "),
            ("maximum", Ordering::Less, "greater than maximum "),
        ] {
            let Some(limit) = member(schema, key) else {
                continue;
            };
            let order = number(limit).and_then(|limit| compare(limit, instance));
            if order == Some(wanted) {
                let limit = string(limit)?;
                self.say(path, &[&said, &limit]);
            }
        }
        Ok(())
    }
}

#[derive(Default)]
struct Checker {
    patterns: HashMap<Text, Option<Pattern>>,
}

impl Checker {
    fn validate(&mut self, instance: &Loaded, schema: &Loaded) -> Result<Vec<Text>, Stop> {
        let mut validator = Validator {
            root: schema,
            patterns: &mut self.patterns,
            errors: Vec::new(),
        };
        validator.check(instance, schema, &text("$"), 0)?;
        Ok(validator.errors)
    }
}

/// A path as `str` shows it, with the bytes that aren't UTF-8 as surrogates.
fn decoded(path: &Path) -> Text {
    pytext::decode(path.as_os_str().as_bytes())
}

/// An `OSError` as `str` writes it.
fn os_error(error: &io::Error, path: &Path) -> Text {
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

/// `json.loads(path.read_text(encoding="utf-8"))`, or what its exception says.
fn read_json(path: &Path) -> Result<Result<Loaded, Text>, Stop> {
    let data = match fs::read(path) {
        Ok(data) => data,
        Err(error) => return Ok(Err(os_error(&error, path))),
    };
    let decoded = match std::str::from_utf8(&data) {
        Ok(decoded) => universal_newlines(decoded),
        Err(error) => return Ok(Err(decode_error(&data, error))),
    };
    let points = text(&decoded);
    match pyjson::loads(&points) {
        Ok(value) => Ok(Ok(value)),
        Err(LoadError::Malformed { message, at }) => {
            Ok(Err(text(&pyjson::explain(&points, &message, at))))
        }
        Err(LoadError::TooDeep) => Err(Stop::Failed("the JSON is nested too deeply".to_owned())),
    }
}

fn cannot(path: PathBuf) -> Stop {
    let shown = args::printable(path.as_os_str().as_bytes());
    Stop::Failed(format!("cannot look at {shown}"))
}

fn is_file(path: &Path) -> Result<bool, Stop> {
    files::is_file(path).map_err(cannot)
}

fn is_dir(path: &Path) -> Result<bool, Stop> {
    files::is_dir(path).map_err(cannot)
}

/// `base / rest`, as `pathlib` joins them.
fn below(base: &Path, rest: &[u8]) -> PathBuf {
    pure(join(base, rest).as_os_str().as_bytes())
}

/// The schema of that name in the tree, or the embedded one, and a note on why the file wasn't used.
fn load_schema(base: &Path, name: &str, fallback: &str) -> Result<(Loaded, Option<Text>), Stop> {
    let fallback = || {
        pyjson::loads(&text(fallback))
            .map_err(|_| Stop::Failed("an embedded schema can't be read".to_owned()))
    };
    let path = below(base, format!("schemas/{name}").as_bytes());
    if !is_file(&path)? {
        return Ok((fallback()?, None));
    }
    let note = match read_json(&path)? {
        Ok(schema @ Loaded::Object(_)) => return Ok((schema, None)),
        Ok(_) => joined(&[&"schema ", &name, &" is not a JSON object; fallback used"]),
        Err(why) => joined(&[
            &"schema ",
            &name,
            &" unreadable (",
            &why,
            &"); fallback used",
        ]),
    };
    Ok((fallback()?, Some(note)))
}

/// The script's `_norm_source`.
fn normalized(source: &[u32]) -> Text {
    let (slash, dot) = (u32::from('/'), u32::from('.'));
    let written: Text = strip_points(source)
        .iter()
        .map(|&point| {
            if point == u32::from('\\') {
                slash
            } else {
                point
            }
        })
        .collect();
    let mut rest = written.as_slice();
    while let Some(after) = rest.strip_prefix(&[dot, slash]) {
        rest = after;
    }
    while let Some(before) = rest.strip_suffix(&[slash]) {
        rest = before;
    }
    if rest.is_empty() || rest == [dot] {
        return Vec::new();
    }
    let normal = normpath(rest);
    if normal == [dot] { Vec::new() } else { normal }
}

fn is_remote(source: &[u32]) -> bool {
    let source = strip_points(source);
    REMOTE_PREFIXES
        .iter()
        .any(|prefix| source.starts_with(&text(prefix)))
}

/// Whether the path, links followed, is under the base. A name the system can't take is not.
fn inside(base: &Path, target: &Path) -> bool {
    if target.as_os_str().as_bytes().contains(&0) {
        return false;
    }
    match (files::resolve(target), files::resolve(base)) {
        (Ok(target), Ok(base)) => target.starts_with(base),
        _ => false,
    }
}

struct Row {
    path: Text,
    errors: Vec<Text>,
}

impl Row {
    fn new(path: Text, mut errors: Vec<Text>) -> Self {
        errors.sort();
        errors.dedup();
        Self { path, errors }
    }
}

struct Report {
    value: Value,
    invalid: bool,
}

/// The entries of the manifest and what is wrong with the manifest itself.
fn marketplace(
    checker: &mut Checker,
    base: &Path,
    schema: &Loaded,
    notes: Vec<Text>,
) -> Result<(Row, Vec<Loaded>), Stop> {
    let path = below(base, MARKETPLACE.as_bytes());
    let mut errors = notes;
    let mut entries = Vec::new();
    if !is_file(&path)? {
        errors.push(joined(&[&"missing marketplace manifest: ", &MARKETPLACE]));
    } else {
        match read_json(&path)? {
            Err(why) => errors.push(joined(&[&"malformed JSON in ", &MARKETPLACE, &": ", &why])),
            Ok(data) => {
                errors.extend(checker.validate(&data, schema)?);
                if let Loaded::Object(mut data) = data
                    && let Some(Loaded::Array(plugins)) = data.remove(&text("plugins"))
                {
                    entries = plugins;
                }
            }
        }
    }
    Ok((Row::new(text(MARKETPLACE), errors), entries))
}

/// The row for a local plugin entry. The flag says whether its manifest was missing.
fn plugin(
    checker: &mut Checker,
    base: &Path,
    schema: &Loaded,
    name: Option<&Text>,
    source: &Text,
    mut errors: Vec<Text>,
) -> Result<(Row, bool), Stop> {
    let normal = normalized(source);
    let directory = pytext::encode(source).map(|bytes| below(base, &bytes));
    let Some(directory) = directory.filter(|directory| inside(base, directory)) else {
        errors.push(joined(&[
            &"source '",
            source,
            &"' escapes the marketplace root",
        ]));
        return Ok((Row::new(normal, errors), false));
    };
    if !is_dir(&directory)? {
        errors.push(joined(&[
            &"source directory '",
            source,
            &"' does not exist",
        ]));
        return Ok((Row::new(normal, errors), true));
    }
    let relative = joined(&[&normal, &"/.cursor-plugin/plugin.json"]);
    let manifest = below(&directory, b".cursor-plugin/plugin.json");
    if !is_file(&manifest)? {
        errors.push(joined(&[&"missing plugin manifest: ", &relative]));
        return Ok((Row::new(relative, errors), true));
    }
    match read_json(&manifest)? {
        Err(why) => errors.push(joined(&[&"malformed JSON in ", &relative, &": ", &why])),
        Ok(data) => {
            errors.extend(checker.validate(&data, schema)?);
            if let (Loaded::Object(data), Some(name)) = (&data, name)
                && let Some(Loaded::Str(declared)) = member(data, "name")
                && declared != name
            {
                errors.push(joined(&[
                    &"$.name: plugin.json name '",
                    declared,
                    &"' does not match marketplace entry name '",
                    name,
                    &"'",
                ]));
            }
        }
    }
    Ok((Row::new(relative, errors), false))
}

/// The directories under the base that hold a plugin, each with the manifest found, by name.
fn on_disk(base: &Path) -> Result<Vec<(Text, Text)>, Stop> {
    // As the script, a base that can't be listed has no directories.
    let names: io::Result<Vec<OsString>> = fs::read_dir(base)
        .and_then(|entries| entries.map(|entry| Ok(entry?.file_name())).collect());
    let mut names: Vec<(Text, Vec<u8>)> = names
        .unwrap_or_default()
        .into_iter()
        .map(|name| {
            let name = name.into_vec();
            (pytext::decode(&name), name)
        })
        .collect();
    names.sort();
    let mut found = Vec::new();
    for (shown, name) in names {
        let child = below(base, &name);
        if !is_dir(&child)? || name.starts_with(b".") {
            continue;
        }
        for candidate in MANIFEST_CANDIDATES {
            if is_file(&below(&child, candidate.as_bytes()))? {
                let manifest = joined(&[&shown, &"/", &candidate]);
                found.push((shown, manifest));
                break;
            }
        }
    }
    Ok(found)
}

fn optional(value: Option<&Text>) -> Value {
    value.map_or(Value::Null, |value| Value::Str(value.clone()))
}

fn inventory(root: &Path) -> Result<Report, Stop> {
    let named = root.file_name().map(OsStrExt::as_bytes);
    let base = if named == Some(b".cursor-plugin") {
        parent(root)
    } else {
        root.to_path_buf()
    };
    let mut checker = Checker::default();
    let (market_schema, market_note) =
        load_schema(&base, "marketplace.schema.json", MARKETPLACE_SCHEMA)?;
    let (plugin_schema, plugin_note) = load_schema(&base, "plugin.schema.json", PLUGIN_SCHEMA)?;
    let notes = market_note.into_iter().chain(plugin_note).collect();
    let (mut manifest, entries) = marketplace(&mut checker, &base, &market_schema, notes)?;

    let mut rows = Vec::new();
    let mut listed = Vec::new();
    let mut seen_names = BTreeSet::new();
    let mut seen_sources = BTreeSet::new();
    let (mut duplicates, mut missing, mut checked, mut remote) = (0, 0, 0, 0);
    let mut unsourced = Vec::new();
    for entry in &entries {
        let Loaded::Object(entry) = entry else {
            listed.push(Value::object([
                ("name", Value::Null),
                ("source", Value::Null),
            ]));
            continue;
        };
        let of = |key: &str| match member(entry, key) {
            Some(Loaded::Str(value)) => Some(value),
            _ => None,
        };
        let (name, source) = (of("name"), of("source"));
        listed.push(Value::object([
            ("name", optional(name)),
            ("source", optional(source)),
        ]));
        let mut errors = Vec::new();
        if let Some(name) = name
            && !seen_names.insert(name.clone())
        {
            duplicates += 1;
            errors.push(joined(&[&"duplicate plugin name '", name, &"'"]));
        }
        let Some(source) = source else {
            unsourced.extend(errors);
            continue;
        };
        if is_remote(source) {
            remote += 1;
            rows.push(Row::new(source.clone(), errors));
            continue;
        }
        if !seen_sources.insert(normalized(source)) {
            duplicates += 1;
            errors.push(joined(&[&"duplicate plugin source '", source, &"'"]));
        }
        checked += 1;
        let (row, gone) = plugin(&mut checker, &base, &plugin_schema, name, source, errors)?;
        missing += usize::from(gone);
        rows.push(row);
    }
    unsourced.append(&mut manifest.errors);
    rows.insert(0, Row::new(manifest.path, unsourced));

    let slash = u32::from('/');
    let tops: BTreeSet<&[u32]> = seen_sources
        .iter()
        .filter(|item| !item.is_empty() && item.as_slice() != text(".."))
        .filter_map(|item| item.split(|&point| point == slash).next())
        .collect();
    let (mut found, mut orphans) = (0, 0);
    for (name, path) in on_disk(&base)? {
        found += 1;
        if !tops.contains(name.as_slice()) {
            orphans += 1;
            let error = joined(&[
                &"orphan plugin directory '",
                &name,
                &"' is not listed in the marketplace",
            ]);
            rows.push(Row::new(path, vec![error]));
        }
    }

    let valid = rows.iter().filter(|row| row.errors.is_empty()).count();
    let invalid = rows.len() - valid;
    let counts = [
        ("duplicates", duplicates),
        ("entries", entries.len()),
        ("invalid", invalid),
        ("manifests_checked", checked),
        ("missing_manifests", missing),
        ("on_disk_plugins", found),
        ("orphans", orphans),
        ("remote", remote),
        ("valid", valid),
    ];
    let rows = rows.into_iter().map(|row| {
        let valid = Value::Bool(row.errors.is_empty());
        Value::object([
            (
                "errors",
                Value::Array(row.errors.into_iter().map(Value::Str).collect()),
            ),
            ("path", Value::Str(row.path)),
            ("valid", valid),
        ])
    });
    let value = Value::object([
        (
            "counts",
            Value::object(counts.map(|(key, count)| (key, Value::count(count)))),
        ),
        (
            "marketplace",
            Value::object([("plugins", Value::Array(listed))]),
        ),
        ("results", Value::Array(rows.collect())),
    ]);
    Ok(Report {
        value,
        invalid: invalid > 0,
    })
}

pub fn run(arguments: &[&[u8]]) -> ExitCode {
    let given = match args::parse(arguments, &SPEC) {
        Ok(args::Parsed::Help) => return args::help(HELP),
        Ok(args::Parsed::Values(given)) => given,
        Err((message, argument)) => return args::usage_error(COMMAND, message, argument),
    };
    let root = given
        .iter()
        .rev()
        .find(|(name, _)| *name == "--root")
        .map(|&(_, value)| value);
    let Some(root) = root.filter(|root| !root.is_empty()) else {
        args::warn(&format!("{COMMAND}: error: --root is required"));
        return ExitCode::from(args::USAGE);
    };
    let root = pure(root);
    let result = is_dir(&root).and_then(|found| {
        if found {
            inventory(&root).map(Some)
        } else {
            Ok(None)
        }
    });
    let (message, code) = match result {
        Ok(Some(report)) => {
            let printed = args::print(&pyjson::dumps(&report.value));
            return if printed == ExitCode::SUCCESS && report.invalid {
                ExitCode::from(args::FAILED)
            } else {
                printed
            };
        }
        Ok(None) => {
            let shown = args::printable(root.as_os_str().as_bytes());
            (
                format!("root '{shown}' does not exist or is not a directory"),
                args::USAGE,
            )
        }
        Err(Stop::Unsupported(message)) => (message, args::USAGE),
        Err(Stop::Failed(message)) => (message, args::FAILED),
    };
    args::warn(&format!("{COMMAND}: error: {message}"));
    ExitCode::from(code)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_embedded_schemas_read() {
        for schema in [MARKETPLACE_SCHEMA, PLUGIN_SCHEMA] {
            assert!(matches!(
                pyjson::loads(&text(schema)),
                Ok(Loaded::Object(_))
            ));
        }
    }

    #[test]
    fn numbers_compare_as_python() {
        let order = |left, right| compare(left, right);
        assert_eq!(
            order(
                Number::Int("9007199254740993"),
                Number::Float(9_007_199_254_740_992.0)
            ),
            Some(Ordering::Greater)
        );
        assert_eq!(
            order(Number::Float(-0.5), Number::Int("0")),
            Some(Ordering::Less)
        );
        assert_eq!(
            order(Number::Int("-2"), Number::Int("-10")),
            Some(Ordering::Greater)
        );
        assert_eq!(order(Number::Int("1"), Number::Float(f64::NAN)), None);
    }

    #[test]
    fn strings_are_shown_as_repr_shows_them() {
        let mut out = Vec::new();
        quote(
            &[0x27, 0x0A, 0x7F, 0xA0, 0xE9, 0xD800, 0xE0001, 0x20],
            &mut out,
        );
        assert_eq!(out, text("\"'\\n\\x7f\\xa0é\\ud800\\U000e0001 \""));
    }
}
