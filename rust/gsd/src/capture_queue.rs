//! `capture-queue`, ported from `omp-plugin/scripts/capture_queue.py`: an append-only JSONL queue of
//! notes, backlog items and seeds. Both write the same lines and take the same `flock` on
//! `<store>.lock`, so either can write a store while the other does.

use std::collections::BTreeMap;
use std::ffi::OsString;
use std::fs::{self, File, OpenOptions};
use std::io::Write;
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::os::unix::fs::{OpenOptionsExt, PermissionsExt};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use crate::argparse::{Argument, Given, Parser, Stop, Takes};
use crate::args;
use crate::files;
use crate::pyint::{self, Number};
use crate::pyjson::{self, LoadError, Loaded};
use crate::pytext::{self, is_decimal, is_space};

const COMMAND: &str = "gsd capture-queue";

const HELP: &str = "usage: gsd capture-queue [--repo DIR] [--file PATH] [--json] <command>

An append-only queue of notes, backlog items and seeds.

commands:
  add TEXT... [--kind note|backlog|seed] [--created-phase PHASE] [--dest DEST]
  list [--status open|promoted|built|dropped] [--kind note|backlog|seed]
  promote ID (REF | --promoted REF)
  close ID (--promoted REF | --built PHASE | --dropped WHY)";

const DEFAULT_REL: &str = ".gsd/capture-queue/seeds.jsonl";

const KINDS: &[&str] = &["note", "backlog", "seed"];

static PARSER: Parser = Parser {
    abbreviates: false,
    arguments: &[
        Argument::option("--repo"),
        Argument::option("--file"),
        Argument::flag("--json"),
        Argument::flag("--self-test"),
    ],
    exclusive: &[],
    one_required: false,
    commands: &[
        (
            "add",
            Parser {
                abbreviates: true,
                arguments: &[
                    Argument::positional("text", Takes::Many),
                    Argument::option("--kind").choices(KINDS),
                    Argument::option("--created-phase"),
                    Argument::option("--dest"),
                ],
                exclusive: &[],
                one_required: false,
                commands: &[],
            },
        ),
        (
            "list",
            Parser {
                abbreviates: true,
                arguments: &[
                    Argument::option("--status").choices(&["open", "promoted", "built", "dropped"]),
                    Argument::option("--kind").choices(KINDS),
                ],
                exclusive: &[],
                one_required: false,
                commands: &[],
            },
        ),
        (
            "promote",
            Parser {
                abbreviates: true,
                arguments: &[
                    Argument::positional("id", Takes::One),
                    Argument::positional("ref", Takes::Optional),
                    Argument::option("--promoted"),
                ],
                exclusive: &[],
                one_required: false,
                commands: &[],
            },
        ),
        (
            "close",
            Parser {
                abbreviates: true,
                arguments: &[
                    Argument::positional("id", Takes::One),
                    Argument::option("--promoted"),
                    Argument::option("--built"),
                    Argument::option("--dropped"),
                ],
                exclusive: &["--promoted", "--built", "--dropped"],
                one_required: true,
                commands: &[],
            },
        ),
    ],
};

/// A string as Python holds it.
type Text = Vec<u32>;

/// One version of a record.
type Record = BTreeMap<Text, Loaded>;

/// How a command fails, with what it says.
enum Failed {
    /// What the script refuses with exit code 2.
    Refused(String),
    /// What ends the script with a traceback and exit code 1.
    Broken(String),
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
    match answer(command, &given) {
        Ok(line) => args::print(&line),
        Err(Failed::Refused(why)) => {
            args::warn(&format!("error: {why}"));
            ExitCode::from(args::USAGE)
        }
        Err(Failed::Broken(why)) => {
            args::warn(&format!("error: {why}"));
            ExitCode::from(args::FAILED)
        }
    }
}

fn answer(command: &str, given: &Given<'_>) -> Result<String, Failed> {
    let store = store(given)?;
    let option = |name| given.last(name).map(pytext::decode);
    let id = || option("id").unwrap_or_default();
    match command {
        "add" => {
            let words: Vec<Text> = given.all("text").map(pytext::decode).collect();
            add(
                &store,
                words.join(&u32::from(' ')),
                option("--kind").unwrap_or_else(|| points("seed")),
                option("--created-phase").unwrap_or_default(),
                option("--dest").unwrap_or_default(),
            )
        }
        "list" => list(&store, option("--status"), option("--kind")),
        "promote" => {
            let reference = option("--promoted")
                .filter(|reference| !reference.is_empty())
                .or_else(|| option("ref"))
                .filter(|reference| !reference.is_empty())
                .ok_or_else(|| Failed::Refused("promote needs REF or --promoted REF".to_owned()))?;
            if is_blank(&reference) {
                return Err(Failed::Refused("promoted ref must not be empty".to_owned()));
            }
            change(&store, &id(), "promoted", "promoted_ref", reference)
        }
        _ => {
            let (outcome, field, value) = if let Some(value) = option("--promoted") {
                ("promoted", "promoted_ref", value)
            } else if let Some(value) = option("--built") {
                ("built", "built_phase", value)
            } else {
                let value = option("--dropped").unwrap_or_default();
                ("dropped", "dropped_reason", value)
            };
            if is_blank(&value) {
                return Err(Failed::Refused("close value must not be empty".to_owned()));
            }
            change(&store, &id(), outcome, field, value)
        }
    }
}

/// `--file`, seen from the repository, or the default store below it.
fn store(given: &Given<'_>) -> Result<PathBuf, Failed> {
    let repo = files::pure(given.last("--repo").unwrap_or(b"."));
    let repo = files::resolve(&repo).map_err(|path| broken(&path, "symlink loop"))?;
    let file = given
        .last("--file")
        .filter(|file| !file.is_empty())
        .unwrap_or(DEFAULT_REL.as_bytes());
    Ok(files::join(&repo, file))
}

fn broken(path: &Path, why: impl std::fmt::Display) -> Failed {
    Failed::Broken(format!(
        "{}: {why}",
        args::printable(path.as_os_str().as_bytes())
    ))
}

fn points(text: &str) -> Text {
    text.chars().map(u32::from).collect()
}

/// Whether `text.strip()` is empty.
fn is_blank(text: &[u32]) -> bool {
    text.iter()
        .all(|&point| char::from_u32(point).is_some_and(is_space))
}

/// Every version in the store, in file order. A store that isn't there is empty.
fn load(store: &Path) -> Result<Vec<Record>, Failed> {
    if !files::is_file(store).map_err(|path| broken(&path, "can't be looked at"))? {
        return Ok(Vec::new());
    }
    let data = fs::read(store).map_err(|error| broken(store, error))?;
    let text = std::str::from_utf8(&data)
        .map_err(|error| Failed::Refused(format!("the store isn't UTF-8: {error}")))?;
    let text = pytext::universal_newlines(text);
    let mut records = Vec::new();
    for (index, line) in pytext::lines(&text).into_iter().enumerate() {
        if pytext::strip(line).is_empty() {
            continue;
        }
        let at = |why: &str| {
            format!(
                "{}:{}: {why}",
                args::printable(store.as_os_str().as_bytes()),
                index + 1
            )
        };
        let record = match pyjson::loads(&points(line)) {
            Ok(Loaded::Object(record)) => record,
            Ok(_) => {
                return Err(Failed::Refused(at(
                    "record must be an object with string id",
                )));
            }
            Err(LoadError::Malformed { message, .. }) => {
                return Err(Failed::Refused(at(&format!("invalid JSON: {message}"))));
            }
            Err(LoadError::TooDeep) => return Err(Failed::Broken(at("nested too deeply"))),
        };
        if !matches!(record.get(&points("id")), Some(Loaded::Str(_))) {
            return Err(Failed::Refused(at(
                "record must be an object with string id",
            )));
        }
        records.push(record);
    }
    Ok(records)
}

/// The last version of each id.
fn latest(records: Vec<Record>) -> BTreeMap<Text, Record> {
    records
        .into_iter()
        .filter_map(|record| match record.get(&points("id")) {
            Some(Loaded::Str(id)) => Some((id.clone(), record)),
            _ => None,
        })
        .collect()
}

/// The digits that `\d+$` matches at the end of `text`, and where they start. `$` also stands before a
/// last newline.
fn last_digits(text: &[u32]) -> Option<(usize, String)> {
    let text = text.strip_suffix(&[u32::from('\n')]).unwrap_or(text);
    let digits: String = text
        .iter()
        .rev()
        .map_while(|&point| char::from_u32(point).filter(|&c| is_decimal(c)))
        .collect();
    let start = text.len() - digits.chars().count();
    (!digits.is_empty()).then(|| (start, digits.chars().rev().collect()))
}

fn number(digits: &str) -> Result<Number, Failed> {
    pyint::number(digits).ok_or_else(|| Failed::Refused("an id has too many digits".to_owned()))
}

/// Orders ids by their text, then by the number at their end, so that `S-10000` follows `S-9999`.
fn order(id: &[u32]) -> Result<(Text, Option<Number>, Text), Failed> {
    if let Some((start, digits)) = last_digits(id)
        && !id[..start].contains(&u32::from('\n'))
    {
        return Ok((id[..start].to_vec(), Some(number(&digits)?), id.to_vec()));
    }
    Ok((id.to_vec(), None, id.to_vec()))
}

/// The last version of each id, in the order of the ids.
fn folded(store: &Path) -> Result<Vec<Record>, Failed> {
    let mut records = Vec::new();
    for (id, record) in latest(load(store)?) {
        records.push((order(&id)?, record));
    }
    records.sort_by(|one, other| one.0.cmp(&other.0));
    Ok(records.into_iter().map(|(_, record)| record).collect())
}

/// `S-` and one more than the largest number after `S-` in the store.
fn next_id(records: &[Record]) -> Result<Text, Failed> {
    let mut highest = number("0")?;
    for record in records {
        let Some(Loaded::Str(id)) = record.get(&points("id")) else {
            continue;
        };
        let Some((2, digits)) = last_digits(id) else {
            continue;
        };
        if id.starts_with(&points("S-")) {
            highest = highest.max(number(&digits)?);
        }
    }
    let (length, digits) = pyint::add(&highest, &number("1")?);
    if length > pyint::MOST_DIGITS {
        return Err(Failed::Refused("an id has too many digits".to_owned()));
    }
    Ok(points(&format!("S-{digits:0>4}")))
}

/// Holds an exclusive `flock` on `<store>.lock` for as long as the file returned is open.
fn lock(store: &Path) -> Result<File, Failed> {
    let mut path = store.as_os_str().as_bytes().to_vec();
    path.extend_from_slice(b".lock");
    let path = PathBuf::from(OsString::from_vec(path));
    let folder = files::parent(&path);
    fs::create_dir_all(&folder).map_err(|error| broken(&folder, error))?;
    let file = OpenOptions::new()
        .read(true)
        .write(true)
        .create(true)
        .truncate(false)
        .mode(0o600)
        .open(&path)
        .map_err(|error| broken(&path, error))?;
    // As the script: a mode that can't be set doesn't stop the write.
    let _ = file.set_permissions(fs::Permissions::from_mode(0o600));
    file.lock().map_err(|error| broken(&path, error))?;
    Ok(file)
}

/// Appends one version and returns its line.
fn append(store: &Path, record: Record) -> Result<String, Failed> {
    let folder = files::parent(store);
    fs::create_dir_all(&folder).map_err(|error| broken(&folder, error))?;
    let line = pyjson::dumps_line(&Loaded::Object(record));
    OpenOptions::new()
        .append(true)
        .create(true)
        .open(store)
        .and_then(|mut file| file.write_all(format!("{line}\n").as_bytes()))
        .map_err(|error| broken(store, error))?;
    Ok(line)
}

fn add(
    store: &Path,
    text: Text,
    kind: Text,
    created_phase: Text,
    dest: Text,
) -> Result<String, Failed> {
    if is_blank(&text) {
        return Err(Failed::Refused("text must not be empty".to_owned()));
    }
    let _held = lock(store)?;
    let id = next_id(&load(store)?)?;
    let record = [
        ("id", id),
        ("text", text),
        ("kind", kind),
        ("created_phase", created_phase),
        ("dest", dest),
        ("status", points("open")),
    ]
    .map(|(key, value)| (points(key), Loaded::Str(value)));
    append(store, record.into())
}

/// Appends a new version of an open record with its status changed and the reason noted.
fn change(
    store: &Path,
    id: &[u32],
    status: &str,
    field: &str,
    value: Text,
) -> Result<String, Failed> {
    let _held = lock(store)?;
    let records = folded(store)?;
    let shown =
        || pytext::encode(id).map_or_else(|| "?".to_owned(), |bytes| args::printable(&bytes));
    let found = records
        .into_iter()
        .find(|record| matches!(record.get(&points("id")), Some(Loaded::Str(held)) if held == id));
    let Some(mut record) = found else {
        return Err(Failed::Refused(format!("unknown id {}", shown())));
    };
    if !matches!(record.get(&points("status")), Some(Loaded::Str(open)) if *open == points("open"))
    {
        return Err(Failed::Refused(format!("{} already closed", shown())));
    }
    record.insert(points("status"), Loaded::Str(points(status)));
    record.insert(points(field), Loaded::Str(value));
    append(store, record)
}

fn list(store: &Path, status: Option<Text>, kind: Option<Text>) -> Result<String, Failed> {
    let is = |record: &Record, key: &str, wanted: &Option<Text>| {
        wanted.as_ref().is_none_or(
            |wanted| matches!(record.get(&points(key)), Some(Loaded::Str(held)) if held == wanted),
        )
    };
    let records = folded(store)?
        .into_iter()
        .filter(|record| is(record, "status", &status) && is(record, "kind", &kind))
        .map(Loaded::Object)
        .collect();
    Ok(pyjson::dumps_line(&Loaded::Array(records)))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ids_order_as_the_script_orders_them() {
        let ids = ["S-x", "S-10000", "S-9999", "S-9999\n", "A", "S-"];
        let mut sorted: Vec<&str> = ids.to_vec();
        sorted.sort_by_key(|id| order(&points(id)).ok());
        assert_eq!(sorted, ["A", "S-", "S-9999", "S-9999\n", "S-10000", "S-x"]);
    }

    #[test]
    fn the_next_id_follows_the_largest() {
        let record = |id: &str| Record::from([(points("id"), Loaded::Str(points(id)))]);
        for (ids, next) in [
            (&[] as &[&str], "S-0001"),
            (&["S-0007", "S-0002", "T-0100", "xS-0200", "S-1x"], "S-0008"),
            (&["S-9999\n"], "S-10000"),
        ] {
            let records: Vec<Record> = ids.iter().map(|id| record(id)).collect();
            assert_eq!(next_id(&records).ok(), Some(points(next)), "{ids:?}");
        }
    }
}
