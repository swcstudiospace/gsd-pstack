//! `sync-ledger`, ported from `omp-plugin/scripts/sync_ledger.py`: what the tracker-sync ledger under
//! `.gsd/_sync/` holds, and what a list of items would do to the tracker. It only reads. The one
//! thing that writes, a live apply, runs a client written in Python, so it stays with the script.

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::io;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use sha2::{Digest, Sha256};

use crate::argparse::{Argument, Parser, Stop};
use crate::args;
use crate::files;
use crate::pyjson::{self, LoadError, Loaded};
use crate::pyread;
use crate::pytext;

const COMMAND: &str = "gsd sync-ledger";

const HELP: &str = "usage: gsd sync-ledger --root DIR {status [--items FILE] | plan --items FILE |
                       apply --items FILE [--confirm-live [--client FILE.py]]}

Reads the sync ledger and prints what applying the items would do; it writes nothing.
A live apply with a client runs only in the Python script.
Exit codes: 0 ok, 1 refused or something pending, 2 usage or input error, 3 no client.";

const fn command(arguments: &'static [Argument]) -> Parser {
    Parser {
        abbreviates: false,
        arguments,
        exclusive: &[],
        one_required: false,
        commands: &[],
    }
}

static PARSER: Parser = Parser {
    abbreviates: false,
    arguments: &[Argument::option("--root"), Argument::flag("--self-test")],
    exclusive: &[],
    one_required: false,
    commands: &[
        ("status", command(&[Argument::option("--items")])),
        ("plan", command(&[Argument::option("--items").required()])),
        (
            "apply",
            command(&[
                Argument::option("--items").required(),
                Argument::flag("--confirm-live"),
                Argument::option("--client"),
            ]),
        ),
    ],
};

const MAX_ITEMS_BYTES: u64 = 4 * 1024 * 1024;
const STATE_DIR: [&str; 2] = [".gsd", "_sync"];
/// `EBADF` and `ELOOP` on Linux, which `pathlib` reads as nothing being there.
const MISSING_ERRORS: [i32; 2] = [9, 40];

/// How the script ends without its report.
#[derive(Debug, PartialEq, Eq)]
enum Failed {
    /// A `SyncError`: exit 2.
    Usage(&'static str),
    /// A traceback: exit 1.
    Broken(String),
}

impl From<PathBuf> for Failed {
    fn from(path: PathBuf) -> Self {
        Self::Broken(format!("{} can't be looked at", shown(&path)))
    }
}

fn shown(path: &Path) -> String {
    args::printable(path.as_os_str().as_encoded_bytes())
}

fn too_deep() -> Failed {
    Failed::Broken("a JSON document is nested too deeply".to_owned())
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
    let root = given.last("--root").filter(|root| !root.is_empty());
    let (Some(command), Some(root)) = (given.command, root) else {
        return args::usage_error(COMMAND, "are required", b"--root and a subcommand");
    };
    let request = Request {
        command,
        items: given.last("--items").filter(|items| !items.is_empty()),
        live: given.has("--confirm-live"),
        client: given.last("--client").filter(|client| !client.is_empty()),
    };
    match request.report(&files::pure(root)) {
        Ok((report, code)) => {
            let printed = args::print(&pyjson::dumps_line(&report));
            if printed == ExitCode::SUCCESS {
                ExitCode::from(code)
            } else {
                printed
            }
        }
        Err(failed) => {
            let (why, code) = match failed {
                Failed::Usage(why) => (why.to_owned(), args::USAGE),
                Failed::Broken(why) => (why, args::FAILED),
            };
            args::warn(&format!("{COMMAND}: error: {why}"));
            ExitCode::from(code)
        }
    }
}

/// What the command line asks for, past the root.
struct Request<'a> {
    command: &'static str,
    items: Option<&'a [u8]>,
    live: bool,
    client: Option<&'a [u8]>,
}

impl Request<'_> {
    fn report(&self, root: &Path) -> Result<(Loaded, u8), Failed> {
        let root = resolve_root(root)?;
        let items = self
            .items
            .map(|items| load_items(&files::pure(items)))
            .transpose()?;
        let records = read_ledger(&root)?;
        let state = fold(&records);
        if self.command == "status" {
            return Ok(status(records.len(), &state, items.as_deref()));
        }
        let Some(items) = items else {
            return Err(Failed::Broken("there are no items to plan".to_owned()));
        };
        let actions: Vec<Action> = items.iter().map(|item| plan(item, &state)).collect();
        if self.command == "plan" {
            let listed = Loaded::Array(actions.iter().map(Action::public).collect());
            return Ok((object([("actions", listed)]), 0));
        }
        if !self.live {
            let listed = Loaded::Array(actions.iter().map(Action::public).collect());
            let report = object([
                ("mode", text("dry-run")),
                ("status", text("ok")),
                ("exit_code", number(0)),
                ("reason", Loaded::Null),
                ("results", planned(&actions)),
                ("actions", listed),
            ]);
            return Ok((report, 0));
        }
        if let Some(detail) = live_gate(&root)? {
            let report = object([
                ("mode", text("refused")),
                ("status", text("refused")),
                ("exit_code", number(1)),
                ("reason", text("projection_only")),
                ("detail", text(detail)),
                ("results", planned(&actions)),
            ]);
            return Ok((report, 1));
        }
        match self.client {
            None => {
                let report = object([
                    ("mode", text("live")),
                    ("status", text("degraded")),
                    ("exit_code", number(3)),
                    ("reason", text("client_unavailable")),
                ]);
                Ok((report, 3))
            }
            Some(client) if files::is_file(&files::pure(client))? => {
                Err(Failed::Usage("only the Python script loads a --client"))
            }
            Some(_) => Err(Failed::Usage("client_file_missing")),
        }
    }
}

fn text(value: &str) -> Loaded {
    Loaded::Str(value.chars().map(u32::from).collect())
}

fn number(value: usize) -> Loaded {
    Loaded::Int(value.to_string())
}

fn object<const N: usize>(entries: [(&str, Loaded); N]) -> Loaded {
    Loaded::Object(
        entries
            .into_iter()
            .map(|(key, value)| (key.chars().map(u32::from).collect(), value))
            .collect(),
    )
}

fn field<'a>(entries: &'a BTreeMap<Vec<u32>, Loaded>, key: &str) -> &'a Loaded {
    let key: Vec<u32> = key.chars().map(u32::from).collect();
    entries.get(&key).unwrap_or(&Loaded::Null)
}

fn has_keys(entries: &BTreeMap<Vec<u32>, Loaded>, keys: &[&str]) -> bool {
    let wanted: BTreeSet<Vec<u32>> = keys
        .iter()
        .map(|key| key.chars().map(u32::from).collect())
        .collect();
    entries.keys().eq(wanted.iter())
}

/// A string as Rust holds it; one with a lone surrogate matches none of the patterns here.
fn string(value: &Loaded) -> Option<String> {
    match value {
        Loaded::Str(points) => points.iter().map(|&point| char::from_u32(point)).collect(),
        _ => None,
    }
}

/// The text a `$` that ends a pattern looks at: it also stands before a last line end.
fn before_end(text: &str) -> &str {
    text.strip_suffix('\n').unwrap_or(text)
}

/// One character of `first`, then at most `more` of `rest`.
fn shaped(text: &str, first: fn(char) -> bool, rest: fn(char) -> bool, more: usize) -> bool {
    let mut chars = before_end(text).chars();
    chars.next().is_some_and(first) && chars.clone().count() <= more && chars.all(rest)
}

fn small(c: char) -> bool {
    c.is_ascii_lowercase() || c.is_ascii_digit()
}

/// `^[a-z0-9][a-z0-9_-]{0,40}$`, for a part of a key and for a reason.
fn is_part(text: &str) -> bool {
    shaped(text, small, |c| small(c) || c == '_' || c == '-', 40)
}

/// `^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$`
fn is_remote_id(text: &str) -> bool {
    shaped(
        text,
        |c| c.is_ascii_alphanumeric(),
        |c| c.is_ascii_alphanumeric() || "_.:-".contains(c),
        127,
    )
}

fn is_hex(text: &str) -> bool {
    !text.is_empty() && text.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
}

fn is_digits(text: &str) -> bool {
    !text.is_empty() && text.chars().all(pytext::is_decimal)
}

/// `str(value)` of a value that a pattern of letters, digits and dashes could match.
fn written(value: &Loaded) -> Option<String> {
    match value {
        Loaded::Str(_) => string(value),
        Loaded::Int(digits) => Some(digits.clone()),
        Loaded::Float(number) if number.is_nan() => Some("nan".to_owned()),
        Loaded::Float(number) if number.is_infinite() => {
            Some(if *number < 0.0 { "-inf" } else { "inf" }.to_owned())
        }
        Loaded::Float(number) => Some(pyjson::float(*number)),
        _ => None,
    }
}

fn valid_key(value: &Loaded) -> Option<String> {
    let key = string(value)?;
    let parts: Vec<&str> = key.split(':').collect();
    (!key.contains('\0') && parts.len() == 3 && parts.iter().all(|part| is_part(part)))
        .then_some(key)
}

/// An item that is wanted on the tracker: its key and the hash of its payload.
struct Item {
    key: String,
    hash: String,
}

fn load_items(path: &Path) -> Result<Vec<Item>, Failed> {
    if !files::is_file(path)? {
        return Err(Failed::Usage("items_file_missing"));
    }
    let size = fs::metadata(path)
        .map_err(|_| Failed::from(path.to_path_buf()))?
        .len();
    if size > MAX_ITEMS_BYTES {
        return Err(Failed::Usage("items_file_too_large"));
    }
    let raw = pyread::read_json(path)
        .map_err(|error| match error {
            LoadError::TooDeep => too_deep(),
            LoadError::Malformed { .. } => Failed::Usage("items_file_invalid"),
        })?
        .map_err(|_| Failed::Usage("items_file_invalid"))?;
    normalize(&raw)
}

fn normalize(raw: &Loaded) -> Result<Vec<Item>, Failed> {
    let raw = match raw {
        Loaded::Object(entries) => field(entries, "items"),
        other => other,
    };
    let Loaded::Array(entries) = raw else {
        return Err(Failed::Usage("items_not_a_list"));
    };
    let mut items = Vec::new();
    let mut seen = BTreeSet::new();
    for entry in entries {
        let Loaded::Object(entry) = entry else {
            return Err(Failed::Usage("malformed_item"));
        };
        if !has_keys(entry, &["key", "payload"]) {
            return Err(Failed::Usage("malformed_item"));
        }
        let key = valid_key(field(entry, "key")).ok_or(Failed::Usage("invalid_key"))?;
        let payload = field(entry, "payload");
        if !matches!(payload, Loaded::Object(_)) {
            return Err(Failed::Usage("malformed_item"));
        }
        let canonical =
            pyjson::dumps_canonical(payload).ok_or(Failed::Usage("payload_not_json"))?;
        if !seen.insert(key.clone()) {
            return Err(Failed::Usage("duplicate_key"));
        }
        let hash = format!("{:x}", Sha256::digest(canonical.as_bytes()));
        items.push(Item { key, hash });
    }
    Ok(items)
}

/// One ledger line.
enum Record {
    Intent { op: &'static str, hash: Loaded },
    Confirm { remote_id: String },
    Abandon,
}

fn record(value: &Loaded) -> Option<(String, Record)> {
    let Loaded::Object(entries) = value else {
        return None;
    };
    let kind = string(field(entries, "kind"))?;
    if !matches!(field(entries, "seq"), Loaded::Int(_)) {
        return None;
    }
    let key = valid_key(field(entries, "key"))?;
    let record = match kind.as_str() {
        "intent" => {
            let op = match string(field(entries, "op"))?.as_str() {
                "create" => "create",
                "update" => "update",
                _ => return None,
            };
            let hash = field(entries, "payload_hash");
            let shown = written(hash)?;
            if before_end(&shown).len() != 64 || !is_hex(before_end(&shown)) {
                return None;
            }
            Record::Intent {
                op,
                hash: hash.clone(),
            }
        }
        "confirm" => {
            let remote_id = string(field(entries, "remote_id")).filter(|id| is_remote_id(id))?;
            Record::Confirm { remote_id }
        }
        "abandon" => {
            written(field(entries, "reason")).filter(|reason| is_part(reason))?;
            Record::Abandon
        }
        _ => return None,
    };
    Some((key, record))
}

/// `json.detect_encoding` and the decoding that follows, with lone surrogates let through.
fn decode(line: &[u8]) -> Option<Vec<u32>> {
    let wide = |data: &[u8], width: usize, big: bool| -> Option<Vec<u32>> {
        if !data.len().is_multiple_of(width) {
            return None;
        }
        let units = data.chunks(width).map(|unit| {
            let join = |value: u32, &byte: &u8| (value << 8) | u32::from(byte);
            if big {
                unit.iter().fold(0, join)
            } else {
                unit.iter().rev().fold(0, join)
            }
        });
        if width == 4 {
            return units
                .map(|point| (point <= 0x10FFFF).then_some(point))
                .collect();
        }
        let mut points: Vec<u32> = Vec::new();
        let mut high: Option<u32> = None;
        for unit in units {
            match (high.take(), unit) {
                (Some(first), 0xDC00..0xE000) => {
                    points.push(0x10000 + ((first - 0xD800) << 10) + (unit - 0xDC00));
                    continue;
                }
                (Some(first), _) => points.push(first),
                (None, _) => {}
            }
            if (0xD800..0xDC00).contains(&unit) {
                high = Some(unit);
            } else {
                points.push(unit);
            }
        }
        points.extend(high);
        Some(points)
    };
    match line {
        [0, 0, 0xFE, 0xFF, rest @ ..] => wide(rest, 4, true),
        [0xFF, 0xFE, 0, 0, rest @ ..] => wide(rest, 4, false),
        [0xFE, 0xFF, rest @ ..] => wide(rest, 2, true),
        [0xFF, 0xFE, rest @ ..] => wide(rest, 2, false),
        [0xEF, 0xBB, 0xBF, rest @ ..] => utf8(rest),
        [0, second, _, _, ..] => wide(line, if *second == 0 { 4 } else { 2 }, true),
        [_, 0, third, fourth, ..] => {
            wide(line, if *third == 0 && *fourth == 0 { 4 } else { 2 }, false)
        }
        [0, _] => wide(line, 2, true),
        [_, 0] => wide(line, 2, false),
        _ => utf8(line),
    }
}

/// `bytes.decode("utf-8", "surrogatepass")`
fn utf8(mut data: &[u8]) -> Option<Vec<u32>> {
    let mut points = Vec::new();
    loop {
        match std::str::from_utf8(data) {
            Ok(valid) => {
                points.extend(valid.chars().map(u32::from));
                return Some(points);
            }
            Err(error) => {
                let (valid, rest) = data.split_at(error.valid_up_to());
                points.extend(std::str::from_utf8(valid).ok()?.chars().map(u32::from));
                match rest {
                    [0xED, second @ 0xA0..=0xBF, third @ 0x80..=0xBF, after @ ..] => {
                        points.push(
                            0xD000 | (u32::from(second & 0x3F) << 6) | u32::from(third & 0x3F),
                        );
                        data = after;
                    }
                    _ => return None,
                }
            }
        }
    }
}

/// `bytes.splitlines()` of data that ends with a line feed.
fn byte_lines(data: &[u8]) -> Vec<&[u8]> {
    let mut lines = Vec::new();
    let mut start = 0;
    let mut at = 0;
    while at < data.len() {
        if data[at] == b'\n' || data[at] == b'\r' {
            lines.push(&data[start..at]);
            if data[at] == b'\r' && data.get(at + 1) == Some(&b'\n') {
                at += 1;
            }
            start = at + 1;
        }
        at += 1;
    }
    lines
}

/// What is at the path without following a last link, or nothing where `pathlib` finds nothing.
fn looked(found: io::Result<fs::Metadata>, path: &Path) -> Result<Option<fs::Metadata>, Failed> {
    match found {
        Ok(found) => Ok(Some(found)),
        Err(error)
            if matches!(
                error.kind(),
                io::ErrorKind::NotFound | io::ErrorKind::NotADirectory
            ) || error
                .raw_os_error()
                .is_some_and(|code| MISSING_ERRORS.contains(&code)) =>
        {
            Ok(None)
        }
        Err(_) => Err(path.to_path_buf().into()),
    }
}

/// Whether the path is there, refusing one that is a link.
fn is_there(path: &Path) -> Result<bool, Failed> {
    let found = looked(fs::symlink_metadata(path), path)?;
    if found.is_some_and(|found| found.is_symlink()) {
        return Err(Failed::Usage("state_path_symlink"));
    }
    Ok(looked(fs::metadata(path), path)?.is_some())
}

fn resolve_root(root: &Path) -> Result<PathBuf, Failed> {
    if !files::is_dir(root)? {
        return Err(Failed::Usage("root_not_a_directory"));
    }
    Ok(files::resolve(root)?)
}

/// The ledger's records, none where there is no ledger yet.
fn read_ledger(root: &Path) -> Result<Vec<(String, Record)>, Failed> {
    let mut path = root.to_path_buf();
    for part in STATE_DIR {
        path = files::join(&path, part.as_bytes());
        if !is_there(&path)? {
            return Ok(Vec::new());
        }
    }
    let path = files::join(&path, b"ledger.jsonl");
    if !is_there(&path)? {
        return Ok(Vec::new());
    }
    let data = fs::read(&path).map_err(|_| Failed::Usage("ledger_unreadable"))?;
    let corrupt = Failed::Usage("ledger_corrupt");
    if !data.is_empty() && !data.ends_with(b"\n") {
        return Err(corrupt);
    }
    let mut records = Vec::new();
    for line in byte_lines(&data) {
        let value = match decode(line).map(|points| pyjson::loads(&points)) {
            Some(Ok(value)) => value,
            Some(Err(LoadError::TooDeep)) => return Err(too_deep()),
            _ => return Err(Failed::Usage("ledger_corrupt")),
        };
        records.push(record(&value).ok_or(Failed::Usage("ledger_corrupt"))?);
    }
    Ok(records)
}

/// What the records say of one key.
#[derive(Default)]
struct State {
    remote_id: Option<String>,
    confirmed_hash: Option<Loaded>,
    pending: Option<(&'static str, Loaded)>,
    touched: bool,
}

fn fold(records: &[(String, Record)]) -> BTreeMap<&str, State> {
    let mut states: BTreeMap<&str, State> = BTreeMap::new();
    for (key, record) in records {
        let state = states.entry(key).or_default();
        match record {
            Record::Intent { op, hash } => {
                state.pending = Some((op, hash.clone()));
                state.touched = true;
            }
            Record::Confirm { remote_id } => {
                if let Some((_, hash)) = state.pending.take() {
                    state.confirmed_hash = Some(hash);
                }
                state.remote_id = Some(remote_id.clone());
            }
            Record::Abandon => state.pending = None,
        }
    }
    states
}

/// What applying would do for one item.
struct Action {
    key: String,
    hash: String,
    remote_id: Option<String>,
    op: Option<&'static str>,
    action: &'static str,
    /// The hash of the intent that waits, on a `reconcile`.
    pending_hash: Option<Loaded>,
}

impl Action {
    /// The action as it may be printed: it holds no payload.
    fn public(&self) -> Loaded {
        let remote_id = self.remote_id.as_deref().map_or(Loaded::Null, text);
        let mut entries = [
            ("key", text(&self.key)),
            ("payload_hash", text(&self.hash)),
            ("remote_id", remote_id),
            ("op", self.op.map_or(Loaded::Null, text)),
            ("action", text(self.action)),
        ]
        .into_iter()
        .map(|(key, value)| (key.chars().map(u32::from).collect(), value))
        .collect::<BTreeMap<Vec<u32>, Loaded>>();
        if let Some(hash) = &self.pending_hash {
            let key = "pending_hash".chars().map(u32::from).collect();
            entries.insert(key, hash.clone());
        }
        Loaded::Object(entries)
    }
}

fn plan(item: &Item, states: &BTreeMap<&str, State>) -> Action {
    let mut action = Action {
        key: item.key.clone(),
        hash: item.hash.clone(),
        remote_id: None,
        op: None,
        action: "create",
        pending_hash: None,
    };
    match states.get(item.key.as_str()).filter(|state| state.touched) {
        None => action.op = Some("create"),
        Some(state) if state.pending.is_some() || state.remote_id.is_none() => {
            action.action = "reconcile";
            action.op = Some(state.pending.as_ref().map_or("create", |(op, _)| op));
            action.remote_id.clone_from(&state.remote_id);
            let hash = state.pending.as_ref().map(|(_, hash)| hash.clone());
            action.pending_hash = Some(hash.unwrap_or(Loaded::Null));
        }
        Some(state) => {
            action.remote_id.clone_from(&state.remote_id);
            let confirmed = state.confirmed_hash.as_ref().and_then(string);
            if confirmed.as_deref() == Some(item.hash.as_str()) {
                action.action = "noop";
            } else {
                action.action = "update";
                action.op = Some("update");
            }
        }
    }
    action
}

fn planned(actions: &[Action]) -> Loaded {
    Loaded::Array(
        actions
            .iter()
            .map(|action| {
                object([
                    ("key", text(&action.key)),
                    ("action", text(action.action)),
                    ("status", text("planned")),
                ])
            })
            .collect(),
    )
}

fn status(records: usize, states: &BTreeMap<&str, State>, items: Option<&[Item]>) -> (Loaded, u8) {
    let keys = |wanted: fn(&State) -> bool| {
        states
            .iter()
            .filter(|(_, state)| wanted(state))
            .map(|(key, _)| text(key))
            .collect::<Vec<_>>()
    };
    let pending = keys(|state| state.pending.is_some());
    let confirmed = keys(|state| state.remote_id.is_some() && state.pending.is_none());
    let mut needs = !pending.is_empty();
    let actions = items.map_or(Loaded::Null, |items| {
        let waiting: Vec<Loaded> = items
            .iter()
            .map(|item| plan(item, states))
            .filter(|action| action.action != "noop")
            .map(|action| action.public())
            .collect();
        needs |= !waiting.is_empty();
        Loaded::Array(waiting)
    });
    let report = object([
        ("records", number(records)),
        ("confirmed", Loaded::Array(confirmed)),
        ("pending_intents", Loaded::Array(pending)),
        ("actions", actions),
    ]);
    (report, u8::from(needs))
}

/// Why a live apply is refused, or nothing when `sync-map.json` records a confirmed live read.
fn live_gate(root: &Path) -> Result<Option<&'static str>, Failed> {
    let path = files::join(&resolve_root(root)?, b".planning/run-ledger/sync-map.json");
    if fs::metadata(&path).is_err_and(|error| error.kind() == io::ErrorKind::NotFound) {
        return Ok(Some("sync_map_missing"));
    }
    let document = match pyread::read_json(&path) {
        Ok(Ok(document)) => document,
        Err(LoadError::TooDeep) => return Err(too_deep()),
        Ok(Err(_)) | Err(LoadError::Malformed { .. }) => return Ok(Some("sync_map_unreadable")),
    };
    let Loaded::Object(entries) = &document else {
        return Ok(Some("sync_map_invalid"));
    };
    Ok(if !valid_sync_map(entries) {
        Some("sync_map_invalid")
    } else if matches!(field(entries, "h4_resume"), Loaded::Null) {
        Some("h4_resume_null")
    } else {
        None
    })
}

fn is_blank(value: &Loaded) -> bool {
    !matches!(value, Loaded::Str(points) if !pytext::strip_points(points).is_empty())
}

/// `None`, or a string that the pattern takes.
fn absent_or(value: &Loaded, pattern: fn(&str) -> bool) -> bool {
    matches!(value, Loaded::Null) || string(value).is_some_and(|text| pattern(before_end(&text)))
}

fn absent_or_string(value: &Loaded) -> bool {
    matches!(value, Loaded::Null | Loaded::Str(_))
}

/// `^ut-[0-9a-f]+-[0-9a-f]+$`
fn is_graph_id(text: &str) -> bool {
    text.strip_prefix("ut-")
        .and_then(|rest| rest.split_once('-'))
        .is_some_and(|(first, second)| is_hex(first) && is_hex(second))
}

/// `^SPE-\d+$`
fn is_linear_id(text: &str) -> bool {
    text.strip_prefix("SPE-").is_some_and(is_digits)
}

/// `^#\d+$`
fn is_pr_ref(text: &str) -> bool {
    text.strip_prefix('#').is_some_and(is_digits)
}

/// `integration_gate.validate_sync_map`, as whether it finds nothing wrong.
fn valid_sync_map(map: &BTreeMap<Vec<u32>, Loaded>) -> bool {
    const TOP: [&str; 6] = [
        "schema_version",
        "h4_resume",
        "graph_id",
        "notion",
        "linear_status_map",
        "entities",
    ];
    let version = match field(map, "schema_version") {
        Loaded::Int(digits) => digits == "1",
        #[allow(clippy::float_cmp)] // `1.0 != 1` is false in Python.
        Loaded::Float(number) => *number == 1.0,
        Loaded::Bool(value) => *value,
        _ => false,
    };
    let resume = match field(map, "h4_resume") {
        Loaded::Null => true,
        Loaded::Object(resume) => {
            has_keys(resume, &["recorded_by", "recorded_at", "note"])
                && !resume.values().any(is_blank)
        }
        _ => false,
    };
    let notion = match field(map, "notion") {
        Loaded::Object(notion) => {
            has_keys(notion, &["data_source", "fields"])
                && absent_or_string(field(notion, "data_source"))
                && matches!(field(notion, "fields"), Loaded::Object(fields)
                    if has_keys(fields, &["title", "status", "pr"])
                        && fields.values().all(absent_or_string))
        }
        _ => false,
    };
    let statuses = matches!(field(map, "linear_status_map"), Loaded::Object(statuses)
        if has_keys(statuses, &["not-started", "in-progress", "blocked", "done"])
            && statuses.values().all(absent_or_string));
    let Loaded::Array(entities) = field(map, "entities") else {
        return false;
    };
    let mut seen = BTreeSet::new();
    has_keys(map, &TOP)
        && version
        && resume
        && absent_or(field(map, "graph_id"), is_graph_id)
        && notion
        && statuses
        && entities
            .iter()
            .all(|entity| valid_entity(entity, &mut seen))
}

fn valid_entity<'a>(entity: &'a Loaded, seen: &mut BTreeSet<&'a [u32]>) -> bool {
    const KEYS: [&str; 7] = [
        "planning_key",
        "kind",
        "linear_id",
        "parent_linear_id",
        "notion",
        "planning_dir",
        "pr_ref",
    ];
    let Loaded::Object(entity) = entity else {
        return false;
    };
    if !has_keys(entity, &KEYS) {
        return false;
    }
    let planning_key = field(entity, "planning_key");
    let new_key = match planning_key {
        Loaded::Str(points) => !is_blank(planning_key) && seen.insert(points),
        _ => false,
    };
    let notion = match field(entity, "notion") {
        Loaded::Null => true,
        Loaded::Object(notion) if has_keys(notion, &["level", "step"]) => {
            let step = field(notion, "step");
            match string(field(notion, "level")).as_deref() {
                Some("Task") => matches!(step, Loaded::Null),
                Some("Sub-Issue") => match step {
                    Loaded::Int(digits) => !digits.starts_with('-') && digits != "0",
                    _ => false,
                },
                _ => false,
            }
        }
        _ => false,
    };
    new_key
        && matches!(field(entity, "kind"), Loaded::Str(points) if !points.is_empty())
        && absent_or(field(entity, "linear_id"), is_linear_id)
        && absent_or(field(entity, "parent_linear_id"), is_linear_id)
        && absent_or(field(entity, "pr_ref"), is_pr_ref)
        && absent_or_string(field(entity, "planning_dir"))
        && notion
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keys_and_ids_as_the_patterns_read_them() {
        for (key, valid) in [
            ("m1:p2:s3", true),
            ("m1:p2:s3\n", true),
            ("m1\n:p:s", true),
            ("m1:p2", false),
            ("M1:p2:s3", false),
            ("m1::s3", false),
            ("-m:p:s", false),
        ] {
            assert_eq!(valid_key(&text(key)).is_some(), valid, "{key:?}");
        }
        assert!(is_part(&"a".repeat(41)));
        assert!(!is_part(&"a".repeat(42)));
        assert!(is_remote_id("SPE-1:a.b"));
        assert!(!is_remote_id(".a"));
    }

    #[test]
    fn a_line_is_decoded_as_json_loads_decodes_bytes() {
        let brace = Some(vec![u32::from(b'{'), u32::from(b'}')]);
        for line in [
            &b"{}"[..],
            b"\xEF\xBB\xBF{}",
            b"{\0}\0",
            b"\0{\0}",
            b"\xFF\xFE{\0}\0",
            b"{\0\0\0}\0\0\0",
            b"\0\0\0{\0\0\0}",
        ] {
            assert_eq!(decode(line), brace, "{line:?}");
        }
        assert_eq!(decode(b"\xED\xA0\x80"), Some(vec![0xD800]));
        assert_eq!(decode(b"\xFF"), None);
    }
}
