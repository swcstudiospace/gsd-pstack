//! `nyquist-gap-audit`: the port of `omp-plugin/scripts/nyquist_gap_audit.py`. It lists the
//! requirement ids a phase directory's plans name and says which of them its validation and
//! execution artifacts attest. It reads only the files of that directory and writes nothing.

use std::collections::BTreeSet;
use std::ffi::OsString;
use std::fs;
use std::io;
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use crate::args;
use crate::files::{self, join, pure};
use crate::pyjson::{self, Value};
use crate::pytext::{self, is_decimal, is_word, universal_newlines};

const COMMAND: &str = "gsd nyquist-gap-audit";

const SPEC: args::Spec = args::Spec {
    values: &["--phase-dir"],
    flags: &[],
    python_only: &["--self-test"],
    operand: None,
};

const HELP: &str = "usage: gsd nyquist-gap-audit [-h] --phase-dir DIR

Read-only Nyquist gap audit for one phase directory; prints JSON
{phase, checks, gaps} to stdout.

  --phase-dir DIR  phase directory holding PLAN/SUMMARY/VALIDATION/UAT artifacts

Exit codes: 0 = all covered, 1 = gaps/unproven (or no checks), 2 = usage error
or missing phase directory.";

// The script upper-cases the name before it compares, so these are in capitals.
const SOURCES: [&str; 2] = ["PLAN.MD", "REQUIREMENTS.MD"];
const VALIDATIONS: [&str; 2] = ["VALIDATION.MD", "VERIFICATION.MD"];
const EXECUTIONS: [&str; 2] = ["SUMMARY.MD", "UAT.MD"];

#[derive(Clone, Copy, PartialEq, Eq)]
enum Kind {
    Source,
    Validation,
    Execution,
}

/// A name as Python holds it: the bytes that aren't UTF-8 are surrogates.
type Name = Vec<u32>;

/// Why there is no report.
enum Stop {
    /// Exit 2, as the script's usage errors.
    Unusable(String),
    /// Exit 1, where the script ends in a traceback.
    Failed(String),
}

fn kind(name: &[u32]) -> Option<Kind> {
    // Both `str.upper` and `to_uppercase` take the full mapping, so `ſ` counts as `S`.
    let upper = name
        .iter()
        .map(|&point| char::from_u32(point).unwrap_or(char::REPLACEMENT_CHARACTER))
        .collect::<String>()
        .to_uppercase();
    let ends = |suffixes: [&str; 2]| suffixes.iter().any(|suffix| upper.ends_with(suffix));
    if ends(SOURCES) {
        Some(Kind::Source)
    } else if ends(VALIDATIONS) {
        Some(Kind::Validation)
    } else if ends(EXECUTIONS) {
        Some(Kind::Execution)
    } else {
        None
    }
}

/// Whether a match may end at `at`, after a letter or a digit, or start there before one: Python's
/// `\b` then only asks about the other side.
fn word_at(text: &str, at: usize) -> bool {
    text[at..].chars().next().is_some_and(is_word)
}

fn word_before(text: &str, at: usize) -> bool {
    text[..at].chars().next_back().is_some_and(is_word)
}

/// Where the run of characters that `wanted` takes ends.
fn run_end(text: &str, at: usize, wanted: impl Fn(char) -> bool) -> usize {
    let rest = &text[at..];
    at + rest.find(|c| !wanted(c)).unwrap_or(rest.len())
}

/// `(?:\.\d+)?\b` after a letter or a digit at `at`: the end of the match, if there is one. A
/// shorter run of digits never helps, as a digit would follow it.
fn closing(text: &str, at: usize) -> Option<usize> {
    if text[at..].starts_with('.') {
        let end = run_end(text, at + 1, is_decimal);
        if end > at + 1 && !word_at(text, end) {
            return Some(end);
        }
    }
    (!word_at(text, at)).then_some(at)
}

/// `[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+(?:\.\d+)?\b`, after the first letter.
fn hyphenated(text: &str, after: usize) -> Option<usize> {
    let part = |c: char| c.is_ascii_uppercase() || c.is_ascii_digit();
    let mut at = run_end(text, after, part);
    let mut ends = Vec::new();
    while text[at..].starts_with('-') {
        let end = run_end(text, at + 1, part);
        if end == at + 1 {
            break;
        }
        ends.push(end);
        at = end;
    }
    // Giving up the last groups one by one is all the backtracking that can find an end: before a
    // `-` there is always a boundary.
    let last = ends.pop()?;
    closing(text, last).or_else(|| ends.pop())
}

/// `[A-Z]\d+(?:\.\d+)?\b`, after the letter.
fn numbered(text: &str, after: usize) -> Option<usize> {
    let end = run_end(text, after, is_decimal);
    if end == after {
        return None;
    }
    closing(text, end)
}

/// The requirement ids in a text, as `findall` of the script's pattern gives them.
fn requirement_ids<'a>(text: &'a str, found: &mut BTreeSet<&'a str>) {
    let mut at = 0;
    while let Some(first) = text[at..].find(|c: char| c.is_ascii_uppercase()) {
        let start = at + first;
        at = start + 1;
        if word_before(text, start) {
            continue;
        }
        if let Some(end) = hyphenated(text, at).or_else(|| numbered(text, at)) {
            found.insert(&text[start..end]);
            at = end;
        }
    }
}

/// `\b<id>\b` anywhere in the text. An id starts with a letter and ends with a letter or a digit.
fn mentions(text: &str, id: &str) -> bool {
    let mut from = 0;
    while let Some(found) = text[from..].find(id) {
        let start = from + found;
        if !word_before(text, start) && !word_at(text, start + id.len()) {
            return true;
        }
        // An id starts with an ASCII letter.
        from = start + 1;
    }
    false
}

/// `Path.read_text` with `errors="replace"`; a file that can't be read is empty.
fn read(path: &Path) -> String {
    fs::read(path)
        .map(|data| universal_newlines(&String::from_utf8_lossy(&data)))
        .unwrap_or_default()
}

fn cannot(path: PathBuf) -> Stop {
    let shown = args::printable(path.as_os_str().as_bytes());
    Stop::Failed(format!("cannot look at {shown}"))
}

/// The names in the directory, in the order of Python's strings.
fn names(directory: &Path) -> Result<Vec<(Name, Vec<u8>)>, Stop> {
    let listed: io::Result<Vec<OsString>> = fs::read_dir(directory)
        .and_then(|entries| entries.map(|entry| Ok(entry?.file_name())).collect());
    let mut names: Vec<(Name, Vec<u8>)> = listed
        .map_err(|_| cannot(directory.to_path_buf()))?
        .into_iter()
        .map(|name| {
            let name = name.into_vec();
            (pytext::decode(&name), name)
        })
        .collect();
    names.sort();
    Ok(names)
}

/// `Path(directory).name`.
fn own_name(directory: &Path) -> &[u8] {
    let bytes = directory.as_os_str().as_bytes();
    if bytes == b"." {
        return b"";
    }
    bytes
        .rsplit(|&byte| byte == b'/')
        .next()
        .unwrap_or_default()
}

struct Report {
    value: Value,
    proven: bool,
}

fn audit(directory: &Path) -> Result<Report, Stop> {
    let mut sources = Vec::new();
    let mut evidence: Vec<(Name, bool, String)> = Vec::new();
    for (shown, name) in names(directory)? {
        let path = join(directory, &name);
        if !files::is_file(&path).map_err(cannot)? {
            continue;
        }
        match kind(&shown) {
            Some(Kind::Source) => sources.push(read(&path)),
            Some(kind) => evidence.push((shown, kind == Kind::Validation, read(&path))),
            None => {}
        }
    }

    let mut wanted = BTreeSet::new();
    for text in &sources {
        requirement_ids(text, &mut wanted);
    }

    let text = |value: &str| Value::Str(value.chars().map(u32::from).collect());
    let mut checks = Vec::new();
    let mut gaps = Vec::new();
    for id in wanted {
        let hits: Vec<&(Name, bool, String)> = evidence
            .iter()
            .filter(|(_, _, body)| mentions(body, id))
            .collect();
        let state = if hits.iter().any(|(_, validation, _)| *validation) {
            "covered"
        } else if hits.is_empty() {
            "gap"
        } else {
            "unproven"
        };
        if state != "covered" {
            gaps.push(text(id));
        }
        let hits = hits.into_iter().map(|(name, ..)| Value::Str(name.clone()));
        checks.push(Value::object([
            ("evidence", Value::Array(hits.collect())),
            ("id", text(id)),
            ("state", text(state)),
        ]));
    }

    let proven = !checks.is_empty() && gaps.is_empty();
    let value = Value::object([
        ("checks", Value::Array(checks)),
        ("gaps", Value::Array(gaps)),
        ("phase", Value::Str(pytext::decode(own_name(directory)))),
    ]);
    Ok(Report { value, proven })
}

fn report(directory: Option<&[u8]>) -> Result<Report, Stop> {
    let given = directory
        .filter(|given| !given.is_empty())
        .ok_or_else(|| Stop::Unusable("--phase-dir is required".to_owned()))?;
    let directory = pure(given);
    if !files::is_dir(&directory).map_err(cannot)? {
        let shown = args::printable(given);
        return Err(Stop::Unusable(format!(
            "phase directory '{shown}' does not exist or is not a readable directory"
        )));
    }
    audit(&directory)
}

pub fn run(arguments: &[&[u8]]) -> ExitCode {
    let given = match args::parse(arguments, &SPEC) {
        Ok(args::Parsed::Help) => return args::help(HELP),
        Ok(args::Parsed::Values(given)) => given,
        Err((message, argument)) => return args::usage_error(COMMAND, message, argument),
    };
    let directory = given
        .iter()
        .rev()
        .find(|(name, _)| *name == "--phase-dir")
        .map(|&(_, value)| value);
    let (message, code) = match report(directory) {
        Ok(report) => {
            let printed = args::print(&pyjson::dumps(&report.value));
            return if printed == ExitCode::SUCCESS && !report.proven {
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

#[cfg(test)]
mod tests {
    use super::*;

    fn ids(text: &str) -> Vec<&str> {
        let mut found = BTreeSet::new();
        requirement_ids(text, &mut found);
        found.into_iter().collect()
    }

    #[test]
    fn finds_ids_as_the_pattern_does() {
        for (text, found) in [
            ("AC-GATE-1 E-L1 P12.1.", vec!["AC-GATE-1", "E-L1", "P12.1"]),
            ("AC-GATE-1a REQ-1a REQ-10", vec!["AC-GATE", "REQ-10"]),
            (
                "P1.2x R-1.2x AB-1.\u{664}",
                vec!["AB-1.\u{664}", "P1", "R-1"],
            ),
            ("xREQ-1 _P1 éP2 A- A-b P3é Q4\u{301}", vec!["Q4"]),
            ("X-REQ-1-", vec!["X-REQ-1"]),
        ] {
            assert_eq!(ids(text), found, "{text}");
        }
    }

    #[test]
    fn a_mention_stands_alone() {
        assert!(mentions("see REQ-1.", "REQ-1"));
        assert!(!mentions("REQ-10 xREQ-1 REQ-1é", "REQ-1"));
        assert!(mentions("REQ-10 REQ-1-b", "REQ-1"));
    }
}
