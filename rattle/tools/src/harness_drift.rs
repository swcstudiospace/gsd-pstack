// SPDX-License-Identifier: AGPL-3.0-or-later

//! `harness-drift`: the port of `omp-plugin/scripts/harness_drift.py`. It reports how the inventory of
//! `plugins/pstack` differs from its harness mirror. It only reads, and drift is not a failure.

use std::collections::BTreeMap;

use crate::cli::{self, Argument};
use crate::files;
use crate::json::{self, Value};
use crate::sha256::Sha256;
use crate::text;

const COMMAND: &str = "harness-drift";
const DEFAULT_SOURCE: &[u8] = b"plugins/pstack";
const DEFAULT_MIRROR: &[u8] = b"plugins/harness/pstack/claude-code";

const HELP: &str = "usage: gsd harness-drift [-h] [--repo ROOT] [--source-root DIR] [--mirror-root DIR] [--json]

Report-only inventory diff of pstack SKILL.md/agent files between the source tree and the harness mirror.

  --repo ROOT                 repository root for the default paths (default: the current directory)
  --source-root, --source DIR source plugin root (default: <repo>/plugins/pstack)
  --mirror-root, --mirror DIR mirror plugin root (default: <repo>/plugins/harness/pstack/claude-code)
  --json                      output JSON (the only output format)";

/// Every option of the Python parser, `--self-test` among them although the port leaves it to Python: an
/// argument that names one of them is never another option's value.
const OPTIONS: [&[u8]; 9] = [
    b"-h",
    b"--help",
    b"--repo",
    b"--source-root",
    b"--source",
    b"--mirror-root",
    b"--mirror",
    b"--json",
    b"--self-test",
];

/// A relative path, as code points so that the order is Python's, and the file it names.
type Inventory = BTreeMap<Vec<u32>, Vec<u8>>;

#[derive(Default)]
struct Options {
    repo: Vec<u8>,
    source: Vec<u8>,
    mirror: Vec<u8>,
}

pub fn run(arguments: &[&[u8]]) -> i32 {
    let mut options = Options::default();
    let mut index = 0;
    // As in `argparse`, what it doesn't know is reported at the end, so a later `--help` still wins.
    let mut unknown: Option<&[u8]> = None;
    while index < arguments.len() {
        let argument = arguments[index];
        index += 1;
        // There are no operands, so `--` and all that follows it is unrecognized.
        if argument == b"--" {
            unknown = unknown.or(Some(argument));
            break;
        }
        // `-h` with more letters attached still asks for help.
        if argument == b"-h" || (argument.starts_with(b"-h") && argument.get(2) != Some(&b'=')) {
            return help();
        }
        let (name, attached) = match cli::read(argument) {
            Argument::Operand(operand) => {
                unknown = unknown.or(Some(operand));
                continue;
            }
            Argument::Option { name, value } => (name, value),
        };
        let slot = match name {
            b"--repo" => &mut options.repo,
            b"--source-root" | b"--source" => &mut options.source,
            b"--mirror-root" | b"--mirror" => &mut options.mirror,
            b"--json" | b"--help" | b"-h" if attached.is_some() => {
                return cli::usage_error(COMMAND, "takes no value", name);
            }
            b"--json" => continue,
            b"--help" => return help(),
            _ => {
                unknown = unknown.or(Some(argument));
                continue;
            }
        };
        let value = match attached {
            Some(value) => value,
            None => match arguments.get(index) {
                Some(&next) if cli::is_value(next, &OPTIONS) => {
                    index += 1;
                    next
                }
                _ => return cli::usage_error(COMMAND, "expected one argument", name),
            },
        };
        *slot = value.to_vec();
    }
    match unknown {
        Some(argument) => cli::usage_error(COMMAND, "unrecognized argument", argument),
        None => report(&options),
    }
}

fn help() -> i32 {
    cli::print(cli::STDOUT, HELP.as_bytes());
    cli::OK
}

fn report(options: &Options) -> i32 {
    let repo = files::resolve(if options.repo.is_empty() { b"." } else { &options.repo });
    let root = |given: &[u8], default: &[u8]| {
        if given.is_empty() {
            files::join(&repo, default)
        } else {
            files::resolve(given)
        }
    };
    let inventories = inventory(&root(&options.source, DEFAULT_SOURCE))
        .and_then(|source| Ok((source, inventory(&root(&options.mirror, DEFAULT_MIRROR))?)));
    match inventories.and_then(|(source, mirror)| difference(&source, &mirror)) {
        Ok(value) => {
            if cli::print(cli::STDOUT, &json::dumps(&value)) {
                cli::OK
            } else {
                cli::FAILED
            }
        }
        Err(path) => {
            let mut line = b"gsd harness-drift: error: cannot read ".to_vec();
            line.extend_from_slice(&cli::printable(&path));
            cli::print(cli::STDERR, &line);
            cli::FAILED
        }
    }
}

/// `<root>/<name>`, or `root` itself if it is that directory.
fn subtree(root: &[u8], name: &[u8]) -> Option<Vec<u8>> {
    let nested = files::join(root, name);
    if files::is_dir(&nested) {
        return Some(nested);
    }
    if files::is_dir(root) && files::name(root) == name {
        return Some(root.to_vec());
    }
    None
}

/// Every `SKILL.md` below `skills/` and every file below `agents/`.
fn inventory(root: &[u8]) -> Result<Inventory, Vec<u8>> {
    let mut found = Inventory::new();
    add(&mut found, root, b"skills", Some(b"SKILL.md"))?;
    add(&mut found, root, b"agents", None)?;
    Ok(found)
}

fn add(found: &mut Inventory, root: &[u8], tree: &[u8], only: Option<&[u8]>) -> Result<(), Vec<u8>> {
    let Some(directory) = subtree(root, tree) else {
        return Ok(());
    };
    for relative in files::walk(&directory)? {
        if let Some(wanted) = only {
            if files::name(&relative) != wanted {
                continue;
            }
        }
        let path = files::join(&directory, &relative);
        if files::is_file(&path) {
            found.insert(text::decode(&files::join(tree, &relative)), path);
        }
    }
    Ok(())
}

/// The hexadecimal SHA-256 of a file, or the path if it can't be read.
fn digest(path: &[u8]) -> Result<Vec<u8>, Vec<u8>> {
    let mut hash = Sha256::new();
    match files::read_in_pieces(path, |piece| hash.update(piece)) {
        Ok(()) => Ok(hash.finish()),
        Err(_) => Err(path.to_vec()),
    }
}

fn difference(source: &Inventory, mirror: &Inventory) -> Result<Value, Vec<u8>> {
    let mut only_in_source = Vec::new();
    let mut changed = Vec::new();
    let mut unchanged: u64 = 0;
    for (relative, path) in source.iter() {
        let Some(other) = mirror.get(relative) else {
            only_in_source.push(Value::String(relative.clone()));
            continue;
        };
        let source_digest = digest(path)?;
        let mirror_digest = digest(other)?;
        if source_digest == mirror_digest {
            unchanged += 1;
        } else {
            changed.push(Value::object([
                ("path", Value::String(relative.clone())),
                ("source_sha256", Value::String(text::decode(&source_digest))),
                ("mirror_sha256", Value::String(text::decode(&mirror_digest))),
            ]));
        }
    }
    let mut only_in_mirror = Vec::new();
    for (relative, _) in mirror.iter() {
        if !source.contains_key(relative) {
            only_in_mirror.push(Value::String(relative.clone()));
        }
    }
    let counts = Value::object([
        ("source", Value::Integer(source.len() as u64)),
        ("mirror", Value::Integer(mirror.len() as u64)),
        ("only_in_source", Value::Integer(only_in_source.len() as u64)),
        ("only_in_mirror", Value::Integer(only_in_mirror.len() as u64)),
        ("changed", Value::Integer(changed.len() as u64)),
        ("unchanged", Value::Integer(unchanged)),
    ]);
    Ok(Value::object([
        ("only_in_source", Value::Array(only_in_source)),
        ("only_in_mirror", Value::Array(only_in_mirror)),
        ("changed", Value::Array(changed)),
        ("counts", counts),
    ]))
}
