//! `milestone-close-check`: the port of `omp-plugin/scripts/milestone_close_check.py`. It says whether
//! every phase the roadmap names has a directory with a summary. It only reads.

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::io;
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use crate::args;
use crate::files::{self, join, pure};
use crate::pyjson::{self, Value};
use crate::pytext::{self, universal_newlines};
use crate::roadmap::{self, Number, directory_digits, named_phase, printed};

const COMMAND: &str = "gsd milestone-close-check";

const SPEC: args::Spec = args::Spec {
    values: &["--root"],
    flags: &[],
    python_only: &["--self-test"],
    operand: None,
};

const HELP: &str = "usage: gsd milestone-close-check [-h] --root DIR

Read-only milestone-close readiness check; prints sorted JSON {phases, ready,
blockers} to stdout.

  --root DIR  repository root containing .planning/ (or that directory itself)

Exit codes: 0 = ready (every phase has a SUMMARY artifact), 1 = not ready
(blockers listed), 2 = usage or malformed input.";

/// Why there is no report.
enum Stop {
    /// Exit 2, as the script's usage errors and malformed input.
    Unusable(String),
    /// Exit 1, where the script ends in a traceback.
    Failed(String),
}

fn cannot(path: PathBuf) -> Stop {
    let shown = args::printable(path.as_os_str().as_bytes());
    Stop::Failed(format!("cannot look at {shown}"))
}

/// The phase numbers the roadmap names, in order.
fn phases(text: &str) -> Result<BTreeSet<Number>, Stop> {
    pytext::lines(text)
        .into_iter()
        .filter_map(named_phase)
        .map(|digits| {
            // The script's `int` raises `ValueError` here, which it reports as malformed input.
            roadmap::number(digits)
                .ok_or_else(|| Stop::Unusable("a phase number is too long".to_owned()))
        })
        .collect()
}

fn is_summary(name: &[u8]) -> bool {
    let upper = String::from_utf8_lossy(name).to_uppercase();
    upper == "SUMMARY.MD" || upper.ends_with("-SUMMARY.MD")
}

/// Whether a phase directory holds a summary. One that can't be listed holds none.
fn has_summary(directory: &Path) -> Result<bool, Stop> {
    let listed: io::Result<Vec<_>> = fs::read_dir(directory).and_then(|entries| {
        entries
            .map(|entry| Ok(entry?.file_name().into_vec()))
            .collect()
    });
    // In the directory's own order, as the script looks: the first summary ends the look.
    for name in listed.unwrap_or_default() {
        if files::is_file(&join(directory, &name)).map_err(cannot)? && is_summary(&name) {
            return Ok(true);
        }
    }
    Ok(false)
}

/// The phase directories of each number, and whether `phases/` could be listed.
fn phase_directories(root: &Path) -> Result<(BTreeMap<Number, Vec<PathBuf>>, bool), Stop> {
    let mut found: BTreeMap<Number, Vec<PathBuf>> = BTreeMap::new();
    if !files::is_dir(root).map_err(cannot)? {
        return Ok((found, true));
    }
    let Ok(entries) = files::sorted_names(root) else {
        return Ok((found, false));
    };
    for (shown, name) in entries {
        let path = join(root, &name);
        if !files::is_dir(&path).map_err(cannot)? {
            continue;
        }
        if let Some(phase) = directory_digits(&shown).and_then(|digits| roadmap::number(&digits)) {
            found.entry(phase).or_default().push(path);
        }
    }
    Ok((found, true))
}

struct Report {
    value: Value,
    ready: bool,
}

fn check(root: &Path) -> Result<Report, Stop> {
    let planning = roadmap::planning(root);
    let document = join(&planning, b"ROADMAP.md");
    let shown = args::printable(document.as_os_str().as_bytes());
    let text = fs::read(&document)
        .ok()
        .and_then(|data| String::from_utf8(data).ok())
        .ok_or_else(|| Stop::Unusable(format!("cannot read '{shown}' as UTF-8 text")))?;
    let named = phases(&universal_newlines(&text))?;
    if named.is_empty() {
        return Err(Stop::Unusable(format!("'{shown}' names no phases")));
    }

    let points = |text: &str| Value::Str(text.chars().map(u32::from).collect());
    let mut blockers = Vec::new();
    if !files::is_file(&join(&planning, b"STATE.md")).map_err(cannot)? {
        blockers.push("missing .planning/STATE.md".to_owned());
    }
    let (directories, listed) = phase_directories(&join(&planning, b"phases"))?;
    if !listed {
        blockers.push("unreadable .planning/phases/ directory".to_owned());
    }

    let mut rows = Vec::new();
    for phase in &named {
        let (status, missing): (&str, &[&str]) = match directories.get(phase) {
            None => {
                blockers.push(format!("phase {}: missing phase directory", phase.1));
                ("missing_dir", &["phase_dir", "SUMMARY.md"])
            }
            Some(of_phase) => {
                let mut complete = false;
                for directory in of_phase {
                    if has_summary(directory)? {
                        complete = true;
                        break;
                    }
                }
                if complete {
                    ("complete", &[])
                } else {
                    blockers.push(format!("phase {}: missing SUMMARY.md", phase.1));
                    ("missing_summary", &["SUMMARY.md"])
                }
            }
        };
        rows.push(Value::object([
            (
                "missing_artifacts",
                Value::Array(missing.iter().map(|name| points(name)).collect()),
            ),
            ("num", printed(phase)),
            ("status", points(status)),
        ]));
    }

    let ready = blockers.is_empty();
    let value = Value::object([
        (
            "blockers",
            Value::Array(blockers.iter().map(|blocker| points(blocker)).collect()),
        ),
        ("phases", Value::Array(rows)),
        ("ready", Value::Bool(ready)),
    ]);
    Ok(Report { value, ready })
}

fn report(root: Option<&[u8]>) -> Result<Report, Stop> {
    let given = root
        .filter(|given| !given.is_empty())
        .ok_or_else(|| Stop::Unusable("--root is required".to_owned()))?;
    let root = pure(given);
    if !files::is_dir(&root).map_err(cannot)? {
        let shown = args::printable(given);
        return Err(Stop::Unusable(format!(
            "root '{shown}' does not exist or is not a directory"
        )));
    }
    check(&root)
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
    let (message, code) = match report(root) {
        Ok(report) => {
            let printed = args::print(&pyjson::dumps(&report.value));
            return if printed == ExitCode::SUCCESS && !report.ready {
                ExitCode::from(args::FAILED)
            } else {
                printed
            };
        }
        Err(Stop::Unusable(message)) => (message, args::USAGE),
        Err(Stop::Failed(message)) => (message, args::FAILED),
    };
    args::warn(&format!("{COMMAND}: error: {message}"));
    ExitCode::from(code)
}
