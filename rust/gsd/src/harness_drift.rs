//! `harness-drift`: the port of `omp-plugin/scripts/harness_drift.py`. It reports how the inventory of
//! `plugins/pstack` differs from its harness mirror. It only reads, and drift is not a failure.

use std::collections::BTreeMap;
use std::ffi::OsStr;
use std::fs::File;
use std::io;
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use sha2::{Digest, Sha256};

use crate::args;
use crate::files;
use crate::pyjson::{self, Value};
use crate::pytext;

const COMMAND: &str = "gsd harness-drift";
const DEFAULT_SOURCE: &str = "plugins/pstack";
const DEFAULT_MIRROR: &str = "plugins/harness/pstack/claude-code";

const SPEC: args::Spec = args::Spec {
    values: &[
        "--repo",
        "--source-root",
        "--source",
        "--mirror-root",
        "--mirror",
    ],
    flags: &["--json"],
    python_only: &["--self-test"],
    operand: None,
};

const HELP: &str = "usage: gsd harness-drift [-h] [--repo ROOT] [--source-root DIR] [--mirror-root DIR] [--json]

Report-only inventory diff of pstack SKILL.md/agent files between the source tree and the harness mirror.

  --repo ROOT                 repository root for the default paths (default: the current directory)
  --source-root, --source DIR source plugin root (default: <repo>/plugins/pstack)
  --mirror-root, --mirror DIR mirror plugin root (default: <repo>/plugins/harness/pstack/claude-code)
  --json                      output JSON (the only output format)";

/// A relative path, as code points so that the order is Python's, and the file it names.
type Inventory = BTreeMap<Vec<u32>, PathBuf>;

#[derive(Default)]
struct Options<'a> {
    repo: &'a [u8],
    source: &'a [u8],
    mirror: &'a [u8],
}

pub fn run(arguments: &[&[u8]]) -> ExitCode {
    match args::parse(arguments, &SPEC) {
        Ok(args::Parsed::Help) => args::help(HELP),
        Ok(args::Parsed::Values(given)) => {
            let mut options = Options::default();
            for (name, value) in given {
                match name {
                    "--repo" => options.repo = value,
                    "--source-root" | "--source" => options.source = value,
                    _ => options.mirror = value,
                }
            }
            report(&options)
        }
        Err((message, argument)) => args::usage_error(COMMAND, message, argument),
    }
}

fn report(options: &Options) -> ExitCode {
    match build(options) {
        Ok(value) => args::print(&pyjson::dumps(&value)),
        Err(path) => {
            let path = args::printable(path.as_os_str().as_bytes());
            args::warn(&format!("{COMMAND}: error: cannot read {path}"));
            ExitCode::from(args::FAILED)
        }
    }
}

/// The report, or the path that couldn't be read. An empty root is an unset one, as in Python.
fn build(options: &Options) -> Result<Value, PathBuf> {
    let resolve = |path: &[u8]| {
        let path = Path::new(OsStr::from_bytes(path));
        files::resolve(path)
    };
    let repo = resolve(if options.repo.is_empty() {
        b"."
    } else {
        options.repo
    })?;
    let root = |given: &[u8], default: &str| {
        if given.is_empty() {
            Ok(repo.join(default))
        } else {
            resolve(given)
        }
    };
    let source = inventory(&root(options.source, DEFAULT_SOURCE)?)?;
    let mirror = inventory(&root(options.mirror, DEFAULT_MIRROR)?)?;
    difference(&source, &mirror)
}

/// `<root>/<name>`, or `root` itself if it is that directory.
fn subtree(root: &Path, name: &str) -> Result<Option<PathBuf>, PathBuf> {
    let nested = root.join(name);
    if files::is_dir(&nested)? {
        return Ok(Some(nested));
    }
    let is_root = files::is_dir(root)? && root.file_name() == Some(OsStr::new(name));
    Ok(is_root.then(|| root.to_path_buf()))
}

/// Every `SKILL.md` below `skills/` and every file below `agents/`.
fn inventory(root: &Path) -> Result<Inventory, PathBuf> {
    let mut found = Inventory::new();
    for (tree, only) in [("skills", Some("SKILL.md")), ("agents", None)] {
        let Some(directory) = subtree(root, tree)? else {
            continue;
        };
        for relative in files::walk(&directory)? {
            if only.is_some_and(|wanted| relative.file_name() != Some(OsStr::new(wanted))) {
                continue;
            }
            let path = directory.join(&relative);
            if files::is_file(&path)? {
                let key = Path::new(tree).join(&relative);
                found.insert(pytext::decode(key.as_os_str().as_bytes()), path);
            }
        }
    }
    Ok(found)
}

/// The hexadecimal SHA-256 of a file, or the path if it can't be read.
fn digest(path: &Path) -> Result<String, PathBuf> {
    let mut hash = Sha256::new();
    File::open(path)
        .and_then(|mut file| io::copy(&mut file, &mut hash))
        .map_err(|_| path.to_path_buf())?;
    Ok(format!("{:x}", hash.finalize()))
}

fn difference(source: &Inventory, mirror: &Inventory) -> Result<Value, PathBuf> {
    let mut only_in_source = Vec::new();
    let mut changed = Vec::new();
    let mut unchanged = 0;
    for (relative, path) in source {
        let Some(other) = mirror.get(relative) else {
            only_in_source.push(Value::Str(relative.clone()));
            continue;
        };
        let (source_digest, mirror_digest) = (digest(path)?, digest(other)?);
        if source_digest == mirror_digest {
            unchanged += 1;
        } else {
            changed.push(Value::object([
                ("path", Value::Str(relative.clone())),
                ("source_sha256", Value::text(&source_digest)),
                ("mirror_sha256", Value::text(&mirror_digest)),
            ]));
        }
    }
    let only_in_mirror: Vec<Value> = mirror
        .keys()
        .filter(|relative| !source.contains_key(*relative))
        .map(|relative| Value::Str(relative.clone()))
        .collect();
    let counts = Value::object([
        ("source", Value::count(source.len())),
        ("mirror", Value::count(mirror.len())),
        ("only_in_source", Value::count(only_in_source.len())),
        ("only_in_mirror", Value::count(only_in_mirror.len())),
        ("changed", Value::count(changed.len())),
        ("unchanged", Value::count(unchanged)),
    ]);
    Ok(Value::object([
        ("only_in_source", Value::Array(only_in_source)),
        ("only_in_mirror", Value::Array(only_in_mirror)),
        ("changed", Value::Array(changed)),
        ("counts", counts),
    ]))
}
