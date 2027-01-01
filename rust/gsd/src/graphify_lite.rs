//! `graphify-lite`: the port of `omp-plugin/scripts/graphify_lite.py`. It builds a deterministic
//! import graph over a Python tree with `build`, reads a graph back with `query` (alias `status`)
//! and compares two graphs with `diff`. Imports are read from the source by a small scanner that
//! understands Python's tokens well enough to find the `import` statements and to refuse the
//! sources it can't tokenise; a file it can't read or parse keeps its module node but no edges,
//! as in the script.

use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::fs;
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use crate::argparse::{Argument, Parser, Stop, Takes};
use crate::args;
use crate::files;
use crate::pyjson::{self, Loaded};
use crate::pyread;
use crate::pytext;

const COMMAND: &str = "gsd graphify-lite";

const HELP: &str = "usage: gsd graphify-lite [-h] [--self-test] COMMAND ...

Deterministic ast import graph over a Python tree.

  build [ROOT] [--out FILE]  build the import graph for a Python tree and write JSON
  query GRAPH [--id ID]      read a graph JSON file back (alias: status)
  diff OLD NEW               compare two graph files by node/edge id sets

Exit codes: 0 ok (diff: graphs identical), 1 diff found differences, 2 usage or error.";

const DEFAULT_OUT_REL: &str = ".planning/graphs/graph.json";

const fn command(arguments: &'static [Argument]) -> Parser {
    Parser {
        abbreviates: true,
        arguments,
        exclusive: &[],
        one_required: false,
        commands: &[],
    }
}

static PARSER: Parser = Parser {
    abbreviates: false,
    arguments: &[Argument::flag("--self-test")],
    exclusive: &[],
    one_required: false,
    commands: &[
        (
            "build",
            command(&[
                Argument::positional("root", Takes::Optional),
                Argument::option("--out"),
            ]),
        ),
        (
            "query",
            command(&[
                Argument::positional("graph", Takes::One),
                Argument::option("--id"),
            ]),
        ),
        (
            "status",
            command(&[
                Argument::positional("graph", Takes::One),
                Argument::option("--id"),
            ]),
        ),
        (
            "diff",
            command(&[
                Argument::positional("old", Takes::One),
                Argument::positional("new", Takes::One),
            ]),
        ),
    ],
};

/// A string as Python holds it, code points, so that it orders as Python orders it and may hold
/// the surrogates of an undecodable file name.
type Text = Vec<u32>;

fn points(text: &str) -> Text {
    text.chars().map(u32::from).collect()
}

/// A JSON value in the order the script writes it: `json.dumps(payload, indent=2)` keeps the
/// order a `dict` was built in, which [`Loaded`] doesn't.
#[derive(Clone, PartialEq)]
enum Json {
    Null,
    Bool(bool),
    /// An integer as its decimal digits, of any size.
    Int(String),
    Float(f64),
    Str(Text),
    Array(Vec<Json>),
    Object(Vec<(Text, Json)>),
}

impl Json {
    fn text(text: &str) -> Self {
        Self::Str(points(text))
    }

    fn count(count: usize) -> Self {
        Self::Int(count.to_string())
    }

    fn field(&self, name: &str) -> Option<&Json> {
        match self {
            Self::Object(entries) => entries
                .iter()
                .find(|(key, _)| *key == points(name))
                .map(|(_, value)| value),
            _ => None,
        }
    }
}

/// `json.dumps(value, indent=2)` with `ensure_ascii`, as the script's `_dump` writes it (without
/// the newline `_dump` adds, which the printer adds instead).
fn dump(value: &Json) -> String {
    let mut out = Vec::new();
    write_value(&mut out, value, 0);
    out.into_iter().filter_map(char::from_u32).collect()
}

fn write_value(out: &mut Vec<u32>, value: &Json, depth: usize) {
    match value {
        Json::Null => push(out, "null"),
        Json::Bool(true) => push(out, "true"),
        Json::Bool(false) => push(out, "false"),
        Json::Int(digits) => push(out, digits),
        Json::Float(number) => push(out, &pyjson::float(*number)),
        Json::Str(text) => write_string(out, text),
        Json::Array(items) if items.is_empty() => push(out, "[]"),
        Json::Object(entries) if entries.is_empty() => push(out, "{}"),
        Json::Array(items) => {
            out.push(u32::from('['));
            for (index, item) in items.iter().enumerate() {
                separate(out, index, depth + 1);
                write_value(out, item, depth + 1);
            }
            new_line(out, depth);
            out.push(u32::from(']'));
        }
        Json::Object(entries) => {
            out.push(u32::from('{'));
            for (index, (key, item)) in entries.iter().enumerate() {
                separate(out, index, depth + 1);
                write_string(out, key);
                push(out, ": ");
                write_value(out, item, depth + 1);
            }
            new_line(out, depth);
            out.push(u32::from('}'));
        }
    }
}

fn push(out: &mut Vec<u32>, text: &str) {
    out.extend(text.chars().map(u32::from));
}

fn separate(out: &mut Vec<u32>, index: usize, depth: usize) {
    if index > 0 {
        out.push(u32::from(','));
    }
    new_line(out, depth);
}

fn new_line(out: &mut Vec<u32>, depth: usize) {
    out.push(u32::from('\n'));
    for _ in 0..depth {
        push(out, "  ");
    }
}

/// A string as `json.dumps` writes it with `ensure_ascii`, as in [`crate::pyjson`].
fn write_string(out: &mut Vec<u32>, text: &[u32]) {
    out.push(u32::from('"'));
    for &point in text {
        match point {
            0x22 => push(out, "\\\""),
            0x5C => push(out, "\\\\"),
            0x08 => push(out, "\\b"),
            0x09 => push(out, "\\t"),
            0x0A => push(out, "\\n"),
            0x0C => push(out, "\\f"),
            0x0D => push(out, "\\r"),
            0x20..=0x7E => out.push(point),
            0..0x20 => escape(out, point),
            0x7F..=0xFFFF => escape(out, point),
            _ => {
                let offset = point - 0x10000;
                escape(out, 0xD800 + (offset >> 10));
                escape(out, 0xDC00 + (offset & 0x3FF));
            }
        }
    }
    out.push(u32::from('"'));
}

fn escape(out: &mut Vec<u32>, unit: u32) {
    push(out, &format!("\\u{unit:04x}"));
}

/// A JSON document read in the order its object members were written, as a Python `dict`
/// holds them: [`pyjson::loads`] validates the text first (its error text and depth limit are
/// the script's), and this reader then walks the same text keeping member order, which
/// `Loaded`'s sorted maps lose. A member named twice keeps its first place and its last
/// value, as a `dict` does.
fn parse_ordered(text: &[u32]) -> Option<Json> {
    let mut reader = Ordered { text, at: 0 };
    let value = reader.value()?;
    reader.space();
    (reader.at == text.len()).then_some(value)
}

struct Ordered<'a> {
    text: &'a [u32],
    at: usize,
}

impl Ordered<'_> {
    fn peek(&self) -> Option<u32> {
        self.text.get(self.at).copied()
    }

    fn space(&mut self) {
        while matches!(self.peek(), Some(0x20 | 0x09 | 0x0A | 0x0D)) {
            self.at += 1;
        }
    }

    fn take(&mut self, word: &str) -> bool {
        let word: Vec<u32> = word.chars().map(u32::from).collect();
        if self.text.get(self.at..self.at + word.len()) == Some(&word[..]) {
            self.at += word.len();
            true
        } else {
            false
        }
    }

    fn value(&mut self) -> Option<Json> {
        self.space();
        match self.peek()? {
            0x22 => self.string().map(Json::Str),
            0x5B => {
                self.at += 1;
                let mut items = Vec::new();
                self.space();
                if self.peek() == Some(0x5D) {
                    self.at += 1;
                    return Some(Json::Array(items));
                }
                loop {
                    items.push(self.value()?);
                    self.space();
                    match self.peek()? {
                        0x5D => {
                            self.at += 1;
                            return Some(Json::Array(items));
                        }
                        0x2C => self.at += 1,
                        _ => return None,
                    }
                }
            }
            0x7B => {
                self.at += 1;
                let mut entries: Vec<(Text, Json)> = Vec::new();
                self.space();
                if self.peek() == Some(0x7D) {
                    self.at += 1;
                    return Some(Json::Object(entries));
                }
                loop {
                    self.space();
                    let key = self.string()?;
                    self.space();
                    if self.peek() != Some(0x3A) {
                        return None;
                    }
                    self.at += 1;
                    let value = self.value()?;
                    match entries.iter_mut().find(|(held, _)| *held == key) {
                        Some(held) => held.1 = value,
                        None => entries.push((key, value)),
                    }
                    self.space();
                    match self.peek()? {
                        0x7D => {
                            self.at += 1;
                            return Some(Json::Object(entries));
                        }
                        0x2C => self.at += 1,
                        _ => return None,
                    }
                }
            }
            _ if self.take("true") => Some(Json::Bool(true)),
            _ if self.take("false") => Some(Json::Bool(false)),
            _ if self.take("null") => Some(Json::Null),
            _ if self.take("NaN") => Some(Json::Float(f64::NAN)),
            _ if self.take("-Infinity") => Some(Json::Float(f64::NEG_INFINITY)),
            _ if self.take("Infinity") => Some(Json::Float(f64::INFINITY)),
            _ => self.number(),
        }
    }

    fn number(&mut self) -> Option<Json> {
        let start = self.at;
        while self
            .peek()
            .is_some_and(|point| matches!(point, 0x2D | 0x2B | 0x2E | 0x65 | 0x45 | 0x30..=0x39))
        {
            self.at += 1;
        }
        if self.at == start {
            return None;
        }
        let raw: String = self.text[start..self.at]
            .iter()
            .filter_map(|&point| char::from_u32(point))
            .collect();
        if raw.contains(['.', 'e', 'E']) {
            raw.parse().ok().map(Json::Float)
        } else if raw == "-0" {
            Some(Json::Int("0".to_owned()))
        } else {
            Some(Json::Int(raw))
        }
    }

    /// A string as [`pyjson::loads`] reads it, surrogate pairs included.
    fn string(&mut self) -> Option<Text> {
        if self.peek() != Some(0x22) {
            return None;
        }
        self.at += 1;
        let mut points = Vec::new();
        loop {
            let point = self.peek()?;
            self.at += 1;
            match point {
                0x22 => return Some(points),
                0x5C => {}
                _ => {
                    points.push(point);
                    continue;
                }
            }
            let escape = self.peek()?;
            self.at += 1;
            points.push(match escape {
                0x22 => 0x22,
                0x5C => 0x5C,
                0x2F => 0x2F,
                0x62 => 0x08,
                0x66 => 0x0C,
                0x6E => 0x0A,
                0x72 => 0x0D,
                0x74 => 0x09,
                0x75 => {
                    let mut unit = self.unit()?;
                    if (0xD800..0xDC00).contains(&unit) {
                        let after = self.at;
                        if self.take("\\u") {
                            match self.unit() {
                                Some(low @ 0xDC00..0xE000) => {
                                    unit = 0x10000 + ((unit - 0xD800) << 10) + (low - 0xDC00);
                                }
                                _ => self.at = after,
                            }
                        }
                    }
                    unit
                }
                _ => return None,
            });
        }
    }

    /// Four hexadecimal digits, as one `\\uXXXX` unit.
    fn unit(&mut self) -> Option<u32> {
        let hex = self.text.get(self.at..self.at + 4)?;
        let mut unit = 0u32;
        for &point in hex {
            unit = unit * 16 + char::from_u32(point)?.to_digit(16)?;
        }
        self.at += 4;
        Some(unit)
    }
}

/// What a command reports instead of its output: the `_fail` message, printed as JSON on stderr
/// with exit code 2.
type Failed = Text;

fn fail(message: &str) -> Failed {
    points(message)
}

fn fail_with(prefix: &str, text: &[u32]) -> Failed {
    let mut out = points(prefix);
    out.extend_from_slice(text);
    out
}

// The graph the script loads: `_canonical`, `load_graph`, `query_graph`, `diff_graphs`.

/// `_canonical`: the graph with sorted, de-duplicated nodes and edges and the members the
/// script keeps, in the order it writes them.
fn canonical(graph: &Json) -> Result<Json, Failed> {
    let Json::Object(_) = graph else {
        return Err(fail("graph must be a JSON object"));
    };
    let raw_nodes = graph
        .field("nodes")
        .cloned()
        .unwrap_or(Json::Array(Vec::new()));
    let raw_edges = graph
        .field("edges")
        .cloned()
        .unwrap_or(Json::Array(Vec::new()));
    let (Json::Array(raw_nodes), Json::Array(raw_edges)) = (raw_nodes, raw_edges) else {
        return Err(fail("graph nodes and edges must be arrays"));
    };
    let mut nodes_by_id: BTreeMap<Text, Json> = BTreeMap::new();
    for raw in &raw_nodes {
        let Json::Object(_) = raw else {
            return Err(fail("each node must be an object with a string id"));
        };
        let Some(Json::Str(id)) = raw.field("id") else {
            return Err(fail("each node must be an object with a string id"));
        };
        let id = id.clone();
        let member = |name: &str, default: Json| raw.field(name).cloned().unwrap_or(default);
        let mut entries = vec![
            (points("id"), Json::Str(id.clone())),
            (points("kind"), member("kind", Json::text("module"))),
            (points("path"), member("path", Json::Null)),
        ];
        if matches!(raw.field("external"), Some(Json::Bool(true))) {
            entries.push((points("external"), Json::Bool(true)));
        }
        nodes_by_id.entry(id).or_insert(Json::Object(entries));
    }
    let mut edge_set: BTreeSet<(Text, Text, Text)> = BTreeSet::new();
    for raw in &raw_edges {
        let Json::Object(_) = raw else {
            return Err(fail("each edge must be an object with string from/to/kind"));
        };
        let kind = match raw.field("kind") {
            None => points("imports"),
            Some(Json::Str(kind)) => kind.clone(),
            Some(_) => {
                return Err(fail("each edge must be an object with string from/to/kind"));
            }
        };
        let (Some(Json::Str(from)), Some(Json::Str(to))) = (raw.field("from"), raw.field("to"))
        else {
            return Err(fail("each edge must be an object with string from/to/kind"));
        };
        edge_set.insert((from.clone(), to.clone(), kind));
    }
    let generated = match graph.field("generated_from") {
        Some(generated @ Json::Object(_)) => Json::Object(vec![
            (
                points("root"),
                generated.field("root").cloned().unwrap_or(Json::text("")),
            ),
            (
                points("file_count"),
                generated
                    .field("file_count")
                    .cloned()
                    .unwrap_or(Json::Int("0".to_owned())),
            ),
        ]),
        _ => Json::Object(vec![
            (points("root"), Json::text("")),
            (points("file_count"), Json::Int("0".to_owned())),
        ]),
    };
    Ok(Json::Object(vec![
        (
            points("nodes"),
            Json::Array(nodes_by_id.into_values().collect()),
        ),
        (
            points("edges"),
            Json::Array(
                edge_set
                    .into_iter()
                    .map(|(from, to, kind)| edge_json(&from, &to, &kind))
                    .collect(),
            ),
        ),
        (points("generated_from"), generated),
    ]))
}

fn edge_json(from: &[u32], to: &[u32], kind: &[u32]) -> Json {
    Json::Object(vec![
        (points("from"), Json::Str(from.to_vec())),
        (points("to"), Json::Str(to.to_vec())),
        (points("kind"), Json::Str(kind.to_vec())),
    ])
}

/// `query_graph`: the whole canonical graph, or one node with its touching edges.
fn query_graph(graph: &Json, node_id: Option<&[u32]>) -> Result<Json, Failed> {
    let graph = canonical(graph)?;
    let Some(node_id) = node_id else {
        return Ok(graph);
    };
    let (Some(Json::Array(nodes)), Some(Json::Array(edges))) =
        (graph.field("nodes"), graph.field("edges"))
    else {
        return Err(fail("graph nodes and edges must be arrays"));
    };
    let Some(node) = nodes
        .iter()
        .find(|node| node.field("id") == Some(&Json::Str(node_id.to_vec())))
        .cloned()
    else {
        return Err(fail_with("unknown node id: ", node_id));
    };
    let touching = |name: &str| {
        edges
            .iter()
            .filter(|edge| edge.field(name) == Some(&Json::Str(node_id.to_vec())))
            .cloned()
            .collect()
    };
    Ok(Json::Object(vec![
        (points("node"), node),
        (points("outgoing"), Json::Array(touching("from"))),
        (points("incoming"), Json::Array(touching("to"))),
    ]))
}

fn json_edges(graph: &Json) -> Result<BTreeSet<(Text, Text, Text)>, Failed> {
    let graph = canonical(graph)?;
    let mut out = BTreeSet::new();
    if let Some(Json::Array(edges)) = graph.field("edges") {
        for edge in edges {
            if let (Some(Json::Str(from)), Some(Json::Str(to)), Some(Json::Str(kind))) =
                (edge.field("from"), edge.field("to"), edge.field("kind"))
            {
                out.insert((from.clone(), to.clone(), kind.clone()));
            }
        }
    }
    Ok(out)
}

fn json_node_ids(graph: &Json) -> Result<BTreeSet<Text>, Failed> {
    let graph = canonical(graph)?;
    let mut out = BTreeSet::new();
    if let Some(Json::Array(nodes)) = graph.field("nodes") {
        for node in nodes {
            if let Some(Json::Str(id)) = node.field("id") {
                out.insert(id.clone());
            }
        }
    }
    Ok(out)
}

/// `diff_graphs`: the node and edge id sets that are only in `new`, and only in `old`.
fn diff_graphs(old: &Json, new: &Json) -> Result<Json, Failed> {
    let old_nodes = json_node_ids(old)?;
    let new_nodes = json_node_ids(new)?;
    let old_edges = json_edges(old)?;
    let new_edges = json_edges(new)?;
    let ids =
        |set: &BTreeSet<Text>| Json::Array(set.iter().map(|id| Json::Str(id.clone())).collect());
    let edges = |set: &BTreeSet<(Text, Text, Text)>| {
        Json::Array(
            set.iter()
                .map(|(from, to, kind)| edge_json(from, to, kind))
                .collect(),
        )
    };
    Ok(Json::Object(vec![
        (points("added_nodes"), ids(&(&new_nodes - &old_nodes))),
        (points("removed_nodes"), ids(&(&old_nodes - &new_nodes))),
        (points("added_edges"), edges(&(&new_edges - &old_edges))),
        (points("removed_edges"), edges(&(&old_edges - &new_edges))),
    ]))
}

// Building a graph: `_discover`, `module_id_for`, `_package_parts` and `build_graph`.

/// `module_id_for`: the dotted module id of a root-relative `.py` path.
fn module_id_for(rel: &[u32]) -> Text {
    let stem = if rel.len() >= 3 && rel[rel.len() - 3..] == points(".py") {
        &rel[..rel.len() - 3]
    } else {
        rel
    };
    let mut parts: Vec<&[u32]> = stem.split(|&point| point == u32::from('/')).collect();
    if parts.len() > 1 && parts.last() == Some(&points("__init__").as_slice()) {
        parts.pop();
    }
    join_dotted(&parts)
}

fn join_dotted(parts: &[&[u32]]) -> Text {
    let mut out = Vec::new();
    for (index, part) in parts.iter().enumerate() {
        if index > 0 {
            out.push(u32::from('.'));
        }
        out.extend_from_slice(part);
    }
    out
}

fn split_dotted(dotted: &[u32]) -> Vec<Text> {
    dotted
        .split(|&point| point == u32::from('.'))
        .map(<[u32]>::to_vec)
        .collect()
}

/// `_package_parts`: the package a relative import in this file is resolved against.
fn package_parts(rel: &[u32]) -> Vec<Text> {
    let mut parts: Vec<Text> = match rel.iter().rposition(|&point| point == u32::from('/')) {
        Some(at) => rel[..at]
            .split(|&point| point == u32::from('/'))
            .map(<[u32]>::to_vec)
            .collect(),
        None => Vec::new(),
    };
    if rel.rsplit(|&point| point == u32::from('/')).next() == Some(points("__init__.py").as_slice())
    {
        // An __init__ module *is* its package.
        parts = split_dotted(&module_id_for(rel));
    }
    parts
}

/// One `.py` file below the root: its root-relative POSIX path as code points and as a path.
struct Found {
    rel: Text,
    path: PathBuf,
}

/// `_discover`: every `.py` file under `root`, sorted by its relative POSIX path. A directory
/// that can't be opened is passed over, as `rglob` passes over it; a link to a directory is
/// listed but not entered.
fn discover(root: &Path) -> Vec<Found> {
    let mut found = Vec::new();
    let mut pending: Vec<(PathBuf, Vec<Vec<u8>>)> = vec![(root.to_path_buf(), Vec::new())];
    while let Some((directory, parts)) = pending.pop() {
        let Ok(entries) = fs::read_dir(&directory) else {
            continue;
        };
        for entry in entries.flatten() {
            let name = entry.file_name().as_bytes().to_vec();
            let is_dir = entry.file_type().is_ok_and(|kind| kind.is_dir());
            if is_dir {
                let mut below = parts.clone();
                below.push(name);
                pending.push((entry.path(), below));
                continue;
            }
            if !name.ends_with(b".py") {
                continue;
            }
            if !fs::metadata(entry.path()).is_ok_and(|found| found.is_file()) {
                continue;
            }
            let mut rel_parts = parts.clone();
            rel_parts.push(name);
            let skipped = rel_parts.iter().any(|part| {
                let part = pytext::decode(part);
                part == points("__pycache__") || part.first() == Some(&u32::from('.'))
            });
            if skipped {
                continue;
            }
            let rel: Vec<Text> = rel_parts.iter().map(|part| pytext::decode(part)).collect();
            found.push(Found {
                rel: join_dotted_slash(&rel),
                path: entry.path(),
            });
        }
    }
    found.sort_by(|a, b| a.rel.cmp(&b.rel));
    found
}

fn join_dotted_slash(parts: &[Text]) -> Text {
    let mut out = Vec::new();
    for (index, part) in parts.iter().enumerate() {
        if index > 0 {
            out.push(u32::from('/'));
        }
        out.extend_from_slice(part);
    }
    out
}

/// `_longest_internal`: the longest dotted prefix of `dotted` that names a module in the tree.
fn longest_internal(dotted: &[u32], modules: &HashMap<Text, Text>) -> Option<Text> {
    let parts = split_dotted(dotted);
    (1..=parts.len()).rev().find_map(|end| {
        let candidate = join_dotted(&parts[..end].iter().map(Vec::as_slice).collect::<Vec<_>>());
        modules.contains_key(&candidate).then_some(candidate)
    })
}

/// `_resolve_import`: an `import dotted` resolved to (target id, is external).
fn resolve_import(dotted: &[u32], modules: &HashMap<Text, Text>) -> (Text, bool) {
    match longest_internal(dotted, modules) {
        Some(internal) => (internal, false),
        None => (dotted.to_vec(), true),
    }
}

/// `_resolve_from`: one `from ... import name` resolved to (target id, is external), or nothing.
fn resolve_from(
    level: usize,
    base: &[u32],
    alias: &[u32],
    package: &[Text],
    modules: &HashMap<Text, Text>,
) -> Option<(Text, bool)> {
    let mut base = base.to_vec();
    let mut underflow = false;
    if level > 0 {
        let depth = level - 1;
        if depth >= package.len() {
            underflow = true;
        } else {
            let anchor = &package[..package.len() - depth];
            base = if base.is_empty() {
                join_dotted(&anchor.iter().map(Vec::as_slice).collect::<Vec<_>>())
            } else {
                let mut parts: Vec<Text> = anchor.to_vec();
                parts.extend(split_dotted(&base));
                join_dotted(&parts.iter().map(Vec::as_slice).collect::<Vec<_>>())
            };
        }
    }
    let candidate = if alias == points("*") {
        base.clone()
    } else if base.is_empty() {
        alias.to_vec()
    } else {
        join_dotted(&[base.as_slice(), alias])
    };
    if underflow {
        return (!candidate.is_empty()).then_some((candidate, true));
    }
    if modules.contains_key(&candidate) {
        return Some((candidate, false));
    }
    if !base.is_empty() && modules.contains_key(&base) {
        return Some((base, false));
    }
    if let Some(internal) = longest_internal(&candidate, modules) {
        return Some((internal, false));
    }
    // External: depend on the module named in the `from` clause, not on the imported attribute.
    let target = if base.is_empty() { candidate } else { base };
    (!target.is_empty()).then_some((target, true))
}

/// One import statement the scanner found in a file.
enum Import {
    /// `import a.b, c as d`: the dotted names, in order.
    Plain(Vec<Text>),
    /// `from ... import a, b`: the level, the module named (empty for none) and the names.
    From {
        level: usize,
        base: Text,
        names: Vec<Text>,
    },
}

/// `build_graph`: the import graph of the tree at `root`.
fn build_graph(root: &Path) -> Result<Json, Failed> {
    if !fs::metadata(root).is_ok_and(|found| found.is_dir()) {
        let mut message = points("root is not a directory: ");
        message.extend(pytext::decode(root.as_os_str().as_bytes()));
        return Err(message);
    }
    let files = discover(root);
    let mut modules: HashMap<Text, Text> = HashMap::new();
    for file in &files {
        modules
            .entry(module_id_for(&file.rel))
            .or_insert_with(|| file.rel.clone());
    }
    let mut edge_set: BTreeSet<(Text, Text, Text)> = BTreeSet::new();
    let mut external_ids: BTreeSet<Text> = BTreeSet::new();
    for file in &files {
        let source_id = module_id_for(&file.rel);
        let package = package_parts(&file.rel);
        let Ok(data) = fs::read(&file.path) else {
            continue;
        };
        let Some(imports) = extract_imports(&data) else {
            continue;
        };
        let mut targets: Vec<(Text, bool)> = Vec::new();
        for import in &imports {
            match import {
                Import::Plain(names) => {
                    targets.extend(names.iter().map(|name| resolve_import(name, &modules)));
                }
                Import::From { level, base, names } => {
                    targets.extend(
                        names.iter().filter_map(|name| {
                            resolve_from(*level, base, name, &package, &modules)
                        }),
                    );
                }
            }
        }
        for (target, is_external) in targets {
            if target.is_empty() {
                continue;
            }
            if is_external && modules.contains_key(&target) {
                // An external resolution whose id collides with a real module (a beyond-top-level
                // relative import) cannot share that module's node id, so no edge is emitted.
                continue;
            }
            edge_set.insert((source_id.clone(), target.clone(), points("imports")));
            if is_external {
                external_ids.insert(target);
            }
        }
    }
    let mut nodes: Vec<(Text, Json)> = modules
        .iter()
        .map(|(id, rel)| {
            (
                id.clone(),
                Json::Object(vec![
                    (points("id"), Json::Str(id.clone())),
                    (points("kind"), Json::text("module")),
                    (points("path"), Json::Str(rel.clone())),
                ]),
            )
        })
        .collect();
    nodes.extend(external_ids.iter().map(|id| {
        (
            id.clone(),
            Json::Object(vec![
                (points("id"), Json::Str(id.clone())),
                (points("kind"), Json::text("module")),
                (points("path"), Json::Null),
                (points("external"), Json::Bool(true)),
            ]),
        )
    }));
    nodes.sort_by(|a, b| a.0.cmp(&b.0));
    Ok(Json::Object(vec![
        (
            points("nodes"),
            Json::Array(nodes.into_iter().map(|(_, node)| node).collect()),
        ),
        (
            points("edges"),
            Json::Array(
                edge_set
                    .into_iter()
                    .map(|(from, to, kind)| edge_json(&from, &to, &kind))
                    .collect(),
            ),
        ),
        (
            points("generated_from"),
            Json::Object(vec![
                (
                    points("root"),
                    Json::Str(pytext::decode(root.as_os_str().as_bytes())),
                ),
                (points("file_count"), Json::count(files.len())),
            ]),
        ),
    ]))
}

// Reading the imports of one Python source: the token scanner behind `extract_imports`.

#[derive(Debug, PartialEq)]
enum Tok {
    Name(String),
    Op(char),
    /// A string, a number or any other atom: its text never matters.
    Atom,
    Newline,
}

/// The coding cookie of the first two lines, as `tokenize.detect_encoding` reads it.
fn coding_cookie(source: &[u8]) -> Option<String> {
    let mut lines = source.split(|&byte| byte == b'\n');
    for _ in 0..2 {
        let Some(line) = lines.next() else { break };
        let line = String::from_utf8_lossy(line).into_owned();
        let trimmed = line.trim_start_matches([' ', '\t', '\x0c']);
        let Some(comment) = trimmed.strip_prefix('#') else {
            continue;
        };
        let Some(at) = comment.find("coding") else {
            continue;
        };
        let rest = &comment[at + "coding".len()..];
        let rest = rest.strip_prefix(':').or_else(|| rest.strip_prefix('='))?;
        let name: String = rest
            .trim_start_matches([' ', '\t'])
            .chars()
            .take_while(|c| c.is_ascii_alphanumeric() || matches!(c, '-' | '_' | '.'))
            .collect();
        if !name.is_empty() {
            return Some(name.to_ascii_lowercase());
        }
    }
    None
}

/// `ast.parse` of the file's bytes: the source decoded as its coding cookie (or UTF-8) says,
/// or nothing where Python raises before any statement is read.
fn decode_source(source: &[u8]) -> Option<Vec<char>> {
    let (body, cookie_default) = match source {
        [0xEF, 0xBB, 0xBF, rest @ ..] => (rest, Some("utf-8")),
        [0xFF, 0xFE, ..] | [0xFE, 0xFF, ..] => return None,
        _ => (source, None),
    };
    let encoding = coding_cookie(body)
        .or_else(|| cookie_default.map(str::to_owned))
        .unwrap_or_else(|| "utf-8".to_owned());
    let chars: Vec<char> = match encoding.as_str() {
        "utf-8" | "utf8" | "utf-8-sig" => String::from_utf8(body.to_vec()).ok()?.chars().collect(),
        "latin-1" | "latin1" | "iso-8859-1" | "iso8859-1" | "iso8859" => {
            body.iter().map(|&byte| char::from(byte)).collect()
        }
        "ascii" | "us-ascii" => {
            if body.iter().any(|&byte| byte >= 0x80) {
                return None;
            }
            body.iter().map(|&byte| char::from(byte)).collect()
        }
        _ => return None,
    };
    (!chars.contains(&'\0')).then_some(chars)
}

/// Scans one string literal from `at` (which may carry a prefix) and returns where it ends.
/// A line end inside a single-line string, or the end of the source inside any string, is an
/// error, as the tokenizer reports it. In an f-string the braces must balance too: `{{` and
/// `}}` are literal text, a lone `}` or an unclosed `{` is an error, and a string inside a
/// replacement field is scanned as a string of its own.
fn scan_string(chars: &[char], mut at: usize) -> Option<usize> {
    let mut prefixed = 0;
    let mut fstring = false;
    while at < chars.len() && prefixed < 2 && "rRbBfFuU".contains(chars[at]) {
        fstring |= chars[at] == 'f' || chars[at] == 'F';
        prefixed += 1;
        at += 1;
    }
    let quote = *chars.get(at)?;
    if quote != '\'' && quote != '"' {
        return None;
    }
    let triple = chars.get(at + 1) == Some(&quote) && chars.get(at + 2) == Some(&quote);
    at += if triple { 3 } else { 1 };
    // The depth of `{` replacement fields, for an f-string; always 0 for any other string.
    let mut depth = 0usize;
    while at < chars.len() {
        let c = chars[at];
        if depth > 0 {
            // Inside a replacement field: braces nest, and a string is scanned whole.
            if c == '\\' && matches!(chars.get(at + 1), Some(&'\n' | &'\r')) {
                at += 2 + usize::from(
                    chars.get(at + 1) == Some(&'\r') && chars.get(at + 2) == Some(&'\n'),
                );
                continue;
            }
            match c {
                '{' => depth += 1,
                '}' => depth -= 1,
                '\n' if !triple => return None,
                '#' if triple => {
                    while at < chars.len() && chars[at] != '\n' {
                        at += 1;
                    }
                    continue;
                }
                _ if string_starts(chars, at) => {
                    at = scan_string(chars, at)?;
                    continue;
                }
                _ => {}
            }
            at += 1;
            continue;
        }
        match c {
            // A backslash-newline is a continuation in any string, raw ones included, so it
            // never ends a single-line string. Any other backslash only ever hides a quote
            // (or another backslash) from the scan: in an f-string it does not hide a brace,
            // as the raw f-strings in the tree show.
            '\\' => {
                let next = chars.get(at + 1);
                if next == Some(&'\n') {
                    at += 2;
                } else if next == Some(&'\r') {
                    at += 2 + usize::from(chars.get(at + 2) == Some(&'\n'));
                } else {
                    at += 1 + usize::from(
                        matches!(next, Some(&next) if next == quote || next == '\\'),
                    );
                }
            }
            '{' if fstring && chars.get(at + 1) == Some(&'{') => at += 2,
            '{' if fstring => {
                depth = 1;
                at += 1;
            }
            '}' if fstring && chars.get(at + 1) == Some(&'}') => at += 2,
            '}' if fstring => return None,
            c if c == quote && triple => {
                if chars.get(at + 1) == Some(&quote) && chars.get(at + 2) == Some(&quote) {
                    return Some(at + 3);
                }
                at += 1;
            }
            c if c == quote => return Some(at + 1),
            '\n' if !triple => return None,
            _ => at += 1,
        }
    }
    None
}

/// Whether a string literal starts at `at`: up to two prefix letters and then a quote. A name
/// that merely starts with a prefix letter is not one.
fn string_starts(chars: &[char], at: usize) -> bool {
    let mut at = at;
    let mut prefixed = 0;
    while at < chars.len() && prefixed < 2 && "rRbBfFuU".contains(chars[at]) {
        prefixed += 1;
        at += 1;
    }
    matches!(chars.get(at), Some('\'' | '"'))
}

/// The tokens of the source, or nothing where the tokenizer itself fails: an unterminated
/// string, a bracket closed by the wrong kind or never closed, a stray backslash or a byte
/// that can't start a token. Newlines inside brackets and after a backslash are not tokens.
fn tokenise(chars: &[char]) -> Option<Vec<Tok>> {
    let mut tokens = Vec::new();
    let mut brackets: Vec<char> = Vec::new();
    let mut at = 0;
    while at < chars.len() {
        let c = chars[at];
        match c {
            ' ' | '\t' | '\x0b' | '\x0c' => at += 1,
            '#' => {
                while at < chars.len() && chars[at] != '\n' {
                    at += 1;
                }
            }
            '\\' => {
                // A line continuation, or nothing the tokenizer accepts.
                let next = chars.get(at + 1);
                if next == Some(&'\n') {
                    at += 2;
                } else if next == Some(&'\r') {
                    at += 2 + usize::from(chars.get(at + 2) == Some(&'\n'));
                } else {
                    return None;
                }
            }
            '\n' | '\r' => {
                at += 1 + usize::from(c == '\r' && chars.get(at + 1) == Some(&'\n'));
                if brackets.is_empty() {
                    tokens.push(Tok::Newline);
                }
            }
            '(' | '[' | '{' => {
                brackets.push(c);
                tokens.push(Tok::Op(c));
                at += 1;
            }
            ')' | ']' | '}' => {
                let open = match c {
                    ')' => '(',
                    ']' => '[',
                    _ => '{',
                };
                if brackets.pop() != Some(open) {
                    return None;
                }
                tokens.push(Tok::Op(c));
                at += 1;
            }
            '\'' | '"' | 'r' | 'R' | 'b' | 'B' | 'f' | 'F' | 'u' | 'U' => {
                if string_starts(chars, at) {
                    // A string is here, so a scan that fails is the tokenizer's error, never
                    // a name that happens to start with a prefix letter.
                    at = scan_string(chars, at)?;
                    tokens.push(Tok::Atom);
                } else {
                    // A name that merely starts with a prefix letter.
                    let start = at;
                    while at < chars.len() && (chars[at].is_alphanumeric() || chars[at] == '_') {
                        at += 1;
                    }
                    tokens.push(Tok::Name(chars[start..at].iter().collect()));
                }
            }
            _ if c.is_alphabetic() || c == '_' => {
                let start = at;
                while at < chars.len() && (chars[at].is_alphanumeric() || chars[at] == '_') {
                    at += 1;
                }
                tokens.push(Tok::Name(chars[start..at].iter().collect()));
            }
            _ if c.is_ascii_digit()
                || (c == '.' && chars.get(at + 1).is_some_and(char::is_ascii_digit)) =>
            {
                while at < chars.len()
                    && (chars[at].is_alphanumeric() || chars[at] == '.' || chars[at] == '_')
                {
                    at += 1;
                }
                tokens.push(Tok::Atom);
            }
            '`' | '$' | '?' => return None,
            _ if c.is_control() => return None,
            _ => {
                tokens.push(Tok::Op(c));
                at += 1;
            }
        }
    }
    if brackets.is_empty() {
        Some(tokens)
    } else {
        None
    }
}

/// A dotted name at `at`: `a`, `a.b`, ... Returns the name and where it ends.
fn dotted(tokens: &[Tok], mut at: usize) -> Option<(Text, usize)> {
    let Tok::Name(first) = tokens.get(at)? else {
        return None;
    };
    let mut parts = vec![points(first)];
    at += 1;
    while tokens.get(at) == Some(&Tok::Op('.')) {
        let Tok::Name(part) = tokens.get(at + 1)? else {
            return None;
        };
        parts.push(points(part));
        at += 2;
    }
    Some((
        join_dotted(&parts.iter().map(Vec::as_slice).collect::<Vec<_>>()),
        at,
    ))
}

/// Whether the token at `at` ends a statement the scanner is reading.
fn at_end(tokens: &[Tok], at: usize) -> bool {
    matches!(tokens.get(at), None | Some(Tok::Newline | Tok::Op(';')))
}

/// `import a.b, c as d` from just after `import`: the names, and where the statement ends.
fn plain_import(tokens: &[Tok], mut at: usize) -> Option<(Vec<Text>, usize)> {
    let mut names = Vec::new();
    loop {
        let (name, next) = dotted(tokens, at)?;
        names.push(name);
        at = next;
        if tokens.get(at) == Some(&Tok::Name("as".to_owned())) {
            if !matches!(tokens.get(at + 1), Some(Tok::Name(_))) {
                return None;
            }
            at += 2;
        }
        if tokens.get(at) == Some(&Tok::Op(',')) {
            at += 1;
            continue;
        }
        break;
    }
    at_end(tokens, at).then_some((names, at))
}

/// `from ... import a, b as c` (or `*`, or a parenthesised list) from just after `from`.
fn from_import(tokens: &[Tok], mut at: usize) -> Option<(Import, usize)> {
    let mut level = 0;
    while tokens.get(at) == Some(&Tok::Op('.')) {
        level += 1;
        at += 1;
    }
    let mut base = Vec::new();
    if matches!(tokens.get(at), Some(Tok::Name(name)) if name != "import") {
        let (name, next) = dotted(tokens, at)?;
        base = name;
        at = next;
    }
    if level == 0 && base.is_empty() {
        // `from import x`: the word in front of `import` can only be the keyword itself.
        return None;
    }
    if tokens.get(at) != Some(&Tok::Name("import".to_owned())) {
        return None;
    }
    at += 1;
    let mut names = Vec::new();
    if tokens.get(at) == Some(&Tok::Op('*')) {
        names.push(points("*"));
        at += 1;
    } else if tokens.get(at) == Some(&Tok::Op('(')) {
        at += 1;
        loop {
            if tokens.get(at) == Some(&Tok::Op(')')) {
                at += 1;
                break;
            }
            let Tok::Name(name) = tokens.get(at)? else {
                return None;
            };
            names.push(points(name));
            at += 1;
            if tokens.get(at) == Some(&Tok::Name("as".to_owned())) {
                if !matches!(tokens.get(at + 1), Some(Tok::Name(_))) {
                    return None;
                }
                at += 2;
            }
            if tokens.get(at) == Some(&Tok::Op(',')) {
                at += 1;
            } else if tokens.get(at) != Some(&Tok::Op(')')) {
                return None;
            }
        }
        if names.is_empty() {
            return None;
        }
    } else {
        loop {
            let Tok::Name(name) = tokens.get(at)? else {
                return None;
            };
            names.push(points(name));
            at += 1;
            if tokens.get(at) == Some(&Tok::Name("as".to_owned())) {
                if !matches!(tokens.get(at + 1), Some(Tok::Name(_))) {
                    return None;
                }
                at += 2;
            }
            if tokens.get(at) == Some(&Tok::Op(',')) {
                at += 1;
                continue;
            }
            break;
        }
    }
    at_end(tokens, at).then_some((Import::From { level, base, names }, at))
}

/// The import statements of one source, in the order they stand, or nothing where the source
/// doesn't tokenise or an import statement is malformed: the script's `ast.parse` then raises
/// and the file contributes no edges. Only a statement's first word can start an import, and
/// a statement starts after a newline, a `;` or a `:` (a one-line suite) outside brackets.
fn extract_imports(source: &[u8]) -> Option<Vec<Import>> {
    let chars = decode_source(source)?;
    let tokens = tokenise(&chars)?;
    let mut imports = Vec::new();
    let mut at_start = true;
    let mut depth = 0usize;
    let mut at = 0;
    while at < tokens.len() {
        match &tokens[at] {
            // A `:` or `;` inside brackets is a dict, slice or lambda colon, never the colon
            // of a one-line suite, so it can't start a statement.
            Tok::Newline | Tok::Op(';' | ':') if depth == 0 => {
                at_start = true;
                at += 1;
            }
            Tok::Op('(' | '[' | '{') => {
                depth += 1;
                at_start = false;
                at += 1;
            }
            Tok::Op(')' | ']' | '}') => {
                depth = depth.saturating_sub(1);
                at_start = false;
                at += 1;
            }
            Tok::Name(name) if at_start && name == "import" => {
                let (names, next) = plain_import(&tokens, at + 1)?;
                imports.push(Import::Plain(names));
                at = next;
                at_start = false;
            }
            Tok::Name(name) if at_start && name == "from" => {
                let (import, next) = from_import(&tokens, at + 1)?;
                imports.push(import);
                at = next;
                at_start = false;
            }
            _ => {
                at_start = false;
                at += 1;
            }
        }
    }
    Some(imports)
}

// The command line.

/// An `OSError` of the file at `path`, as `_fail` reports it.
fn os_failed(error: &std::io::Error, path: &Path) -> Failed {
    pyread::os_error(error, path)
}

fn report(message: &Failed) -> ExitCode {
    let error = Loaded::Object(BTreeMap::from([(
        points("error"),
        Loaded::Str(message.clone()),
    )]));
    args::warn(&pyjson::dumps_line(&error));
    ExitCode::from(args::USAGE)
}

fn print(payload: &Json, code: u8) -> ExitCode {
    let printed = args::print(&dump(payload));
    if printed == ExitCode::SUCCESS {
        ExitCode::from(code)
    } else {
        printed
    }
}

/// A graph file read as the script reads it: [`pyread::read_text`] and [`pyjson::loads`]
/// give the script's own errors, and [`parse_ordered`] then reads the same text in the order
/// it was written. A document nested too deeply raises `RecursionError` in the script, which
/// nothing catches; it is reported here as an error instead of a traceback.
fn read_graph(path: &Path) -> Result<Json, Failed> {
    let text = pyread::read_text(path)?;
    let text: Vec<u32> = text.chars().map(u32::from).collect();
    match pyjson::loads(&text) {
        Ok(_) => parse_ordered(&text).ok_or_else(|| fail("graph could not be read back")),
        Err(pyjson::LoadError::Malformed { message, at }) => {
            Err(points(&pyjson::explain(&text, &message, at)))
        }
        Err(pyjson::LoadError::TooDeep) => Err(fail(
            "maximum recursion depth exceeded while decoding a graph",
        )),
    }
}

fn build(given: &crate::argparse::Given<'_>) -> Result<Json, Failed> {
    let root = files::pure(given.last("root").unwrap_or(b"."));
    let graph = build_graph(&root)?;
    let out = match given.last("--out").filter(|out| !out.is_empty()) {
        Some(out) => files::pure(out),
        None => files::join(&root, DEFAULT_OUT_REL.as_bytes()),
    };
    let parent = files::parent(&out);
    if parent != Path::new(".") {
        files::make_dirs(&parent).map_err(|(path, error)| os_failed(&error, &path))?;
    }
    let mut text = dump(&graph);
    text.push('\n');
    fs::write(&out, text).map_err(|error| os_failed(&error, &out))?;
    Ok(graph)
}

pub fn run(arguments: &[&[u8]]) -> ExitCode {
    let given = match PARSER.parse(arguments) {
        Ok(given) => given,
        Err(Stop::Help) => return args::help(HELP),
        Err(Stop::Refused(message, argument)) => {
            return args::usage_error(COMMAND, message, argument);
        }
    };
    if given.has("--self-test") {
        return args::usage_error(COMMAND, "only the Python script runs", b"--self-test");
    }
    let Some(command) = given.command else {
        args::warn(HELP);
        return ExitCode::from(args::USAGE);
    };
    let done: Result<(Json, u8), Failed> = match command {
        "build" => build(&given).map(|graph| (graph, 0)),
        "query" | "status" => {
            let path = files::pure(given.last("graph").unwrap_or_default());
            let id = given.last("--id").map(pytext::decode);
            read_graph(&path)
                .and_then(|loaded| query_graph(&loaded, id.as_deref()))
                .map(|viewed| (viewed, 0))
        }
        _ => {
            let old = files::pure(given.last("old").unwrap_or_default());
            let new = files::pure(given.last("new").unwrap_or_default());
            read_graph(&old)
                .and_then(|old| read_graph(&new).map(|new| (old, new)))
                .and_then(|(old, new)| diff_graphs(&old, &new))
                .map(|delta| {
                    let differs = ["added_nodes", "removed_nodes", "added_edges", "removed_edges"]
                        .iter()
                        .any(|name| {
                            matches!(delta.field(name), Some(Json::Array(items)) if !items.is_empty())
                        });
                    (delta, u8::from(differs))
                })
        }
    };
    match done {
        Ok((payload, code)) => print(&payload, code),
        Err(message) => report(&message),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn text(value: &str) -> Text {
        points(value)
    }

    #[test]
    fn module_ids_as_the_script_derives_them() {
        for (rel, id) in [
            ("a.py", "a"),
            ("pkg/b.py", "pkg.b"),
            ("pkg/__init__.py", "pkg"),
            ("__init__.py", "__init__"),
            ("a.py.py", "a.py"),
        ] {
            assert_eq!(module_id_for(&text(rel)), text(id), "{rel}");
        }
        assert_eq!(package_parts(&text("pkg/__init__.py")), vec![text("pkg")]);
        assert_eq!(package_parts(&text("pkg/c.py")), vec![text("pkg")]);
        assert_eq!(package_parts(&text("a.py")), Vec::<Text>::new());
    }

    #[test]
    fn imports_are_found_where_statements_start() {
        let source = b"import a.b as c, d\nfrom . import e\nfrom ..pkg import *\n\
                       if True: import os\nx = 'import nope'\n# import nope\n\
                       def f():\n    from f import (g,\n        h as i)\n";
        let imports = extract_imports(source).expect("the source tokenises");
        assert_eq!(imports.len(), 5);
        let bad = b"import a..b\n";
        assert!(extract_imports(bad).is_none());
        let unterminated = b"x = 'abc\nimport os\n";
        assert!(extract_imports(unterminated).is_none());
    }

    #[test]
    fn dumps_keeps_the_scripts_key_order() {
        let graph = Json::Object(vec![
            (text("nodes"), Json::Array(Vec::new())),
            (text("edges"), Json::Array(Vec::new())),
        ]);
        assert_eq!(dump(&graph), "{\n  \"nodes\": [],\n  \"edges\": []\n}");
    }
}
