//! `planning-stats`: the port of `omp-plugin/scripts/planning_stats.py`. It counts the phases, plans
//! and requirements of a `.planning/` tree, with the dates of its files and of the commits it is given.
//! It only reads.

use std::collections::BTreeSet;
use std::fs;
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::MetadataExt;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use crate::args;
use crate::files::{self, join, pure};
use crate::pyjson::{self, LoadError, Loaded, Value};
use crate::pytext::{is_space, strip_points, universal_newlines};
use crate::roadmap;

const COMMAND: &str = "gsd planning-stats";

const SPEC: args::Spec = args::Spec {
    values: &["--root", "--commits-file"],
    flags: &[],
    python_only: &["--self-test"],
    operand: None,
};

const HELP: &str = "usage: gsd planning-stats [-h] --root DIR [--commits-file FILE]

Read-only statistics for a .planning/ tree; prints JSON counts to stdout.

  --root DIR           repo root containing .planning/
  --commits-file FILE  optional JSON file with commit-shaped entries; the git
                       span is null when absent

Exit codes: 0 = counts emitted, 1 = findings, 2 = usage error or malformed
--commits-file.";

const DATE_KEYS: [&str; 6] = [
    "date",
    "datetime",
    "committed_at",
    "commit_date",
    "timestamp",
    "time",
];

/// Why there is no report.
enum Stop {
    /// Exit 2, as the script's usage errors and what it rejects with a `ValueError`.
    Unusable(String),
    /// Exit 1, where the script ends in a traceback.
    Failed(String),
}

fn cannot(path: PathBuf) -> Stop {
    let shown = args::printable(path.as_os_str().as_bytes());
    Stop::Failed(format!("cannot look at {shown}"))
}

fn malformed(what: &str) -> Stop {
    Stop::Unusable(format!("malformed commits file: {what}"))
}

fn points(text: &str) -> Vec<u32> {
    text.chars().map(u32::from).collect()
}

/// The year, month and day of a day counted from 1 January 1970.
fn civil(days: i64) -> (i64, i64, i64) {
    // Count from 1 March of the year 0, so that a leap day ends its year.
    let days = days + 719_468;
    let era = days.div_euclid(146_097);
    let of_era = days.rem_euclid(146_097);
    let year_of_era = (of_era - of_era / 1460 + of_era / 36_524 - of_era / 146_096) / 365;
    let of_year = of_era - (365 * year_of_era + year_of_era / 4 - year_of_era / 100);
    let shifted = (5 * of_year + 2) / 153;
    let day = of_year - (153 * shifted + 2) / 5 + 1;
    let month = if shifted < 10 {
        shifted + 3
    } else {
        shifted - 9
    };
    let year = year_of_era + era * 400 + i64::from(month <= 2);
    (year, month, day)
}

/// The UTC date of a whole timestamp, as `datetime.fromtimestamp` writes it.
fn date_of(seconds: i64) -> Result<String, Stop> {
    let (year, month, day) = civil(seconds.div_euclid(86_400));
    // `gmtime` fails with `OSError` where the year doesn't fit its `int`, before Python sees it.
    if i32::try_from(year - 1900).is_err() {
        return Err(Stop::Failed("a timestamp is out of range".to_owned()));
    }
    if !(1..=9999).contains(&year) {
        return Err(malformed("year is out of range"));
    }
    Ok(format!("{year:04}-{month:02}-{day:02}"))
}

/// The same for a timestamp with a fraction, rounded to microseconds as Python rounds it.
fn date_of_float(timestamp: f64) -> Result<String, Stop> {
    if timestamp.is_nan() {
        return Err(malformed("Invalid value NaN (not a number)"));
    }
    let mut whole = timestamp.trunc();
    let micros = ((timestamp - whole) * 1e6).round_ties_even();
    if micros >= 1e6 {
        whole += 1.0;
    } else if micros < 0.0 {
        whole -= 1.0;
    }
    // An infinity and what lies past `time_t` are an `OverflowError`.
    const PAST: f64 = 9_223_372_036_854_775_808.0;
    if !(-PAST..PAST).contains(&whole) {
        return Err(Stop::Failed("a timestamp is out of range".to_owned()));
    }
    #[allow(clippy::cast_possible_truncation, reason = "a whole number within i64")]
    date_of(whole as i64)
}

/// A commit's date as the script reads it from a value: text, or a timestamp.
fn date_text(value: &Loaded) -> Result<Option<Vec<u32>>, Stop> {
    let date = match value {
        Loaded::Str(text) => strip_points(text).to_vec(),
        Loaded::Int(written) => {
            let seconds = written
                .parse()
                .map_err(|_| Stop::Failed("a timestamp is out of range".to_owned()))?;
            points(&date_of(seconds)?)
        }
        Loaded::Float(timestamp) => points(&date_of_float(*timestamp)?),
        _ => Vec::new(),
    };
    Ok((!date.is_empty()).then_some(date))
}

/// Python's truth of a parsed value.
fn truthy(value: &Loaded) -> bool {
    match value {
        Loaded::Null => false,
        Loaded::Bool(truth) => *truth,
        Loaded::Int(written) => written != "0",
        Loaded::Float(number) => *number != 0.0,
        Loaded::Str(text) => !text.is_empty(),
        Loaded::Array(items) => !items.is_empty(),
        Loaded::Object(entries) => !entries.is_empty(),
    }
}

/// The `git` object of the report, from the parsed commits file.
fn commits(raw: &Loaded) -> Result<Value, Stop> {
    let text = |date: Option<Vec<u32>>| date.map_or(Value::Null, Value::Str);
    let object = |commits: Value, first, last| {
        Value::object([
            ("commits", commits),
            ("first", text(first)),
            ("last", text(last)),
        ])
    };
    let entries = match raw {
        Loaded::Object(mapping) => match mapping.get(&points("commits")) {
            Some(Loaded::Array(entries)) => entries,
            Some(Loaded::Int(count)) => {
                let either = |one: &str, other: &str| {
                    let value = mapping
                        .get(&points(one))
                        .filter(|value| truthy(value))
                        .or_else(|| mapping.get(&points(other)));
                    value.map_or(Ok(None), date_text)
                };
                let first = either("first", "first_commit_date")?;
                let last = either("last", "last_commit_date")?;
                let count = count
                    .parse()
                    .map_or_else(|_| Value::Digits(count.clone()), Value::Int);
                return Ok(object(count, first, last));
            }
            _ => return Err(malformed("commits mapping needs a commits list or count")),
        },
        Loaded::Array(entries) => entries,
        _ => return Err(malformed("commits file must be a list or a mapping")),
    };
    let mut dates = Vec::new();
    for entry in entries {
        match entry {
            // Text counts as a date even when nothing is left of it.
            Loaded::Str(date) => dates.push(strip_points(date).to_vec()),
            Loaded::Object(fields) => {
                let named = DATE_KEYS.iter().find_map(|key| fields.get(&points(key)));
                if let Some(value) = named {
                    dates.extend(date_text(value)?);
                }
            }
            _ => return Err(malformed("commit entries must be objects or strings")),
        }
    }
    dates.sort();
    let count = Value::count(entries.len());
    Ok(object(count, dates.first().cloned(), dates.last().cloned()))
}

/// The parsed commits file.
fn load(path: &[u8]) -> Result<Loaded, Stop> {
    let unreadable = |why: &str| Stop::Unusable(format!("cannot read commits file: {why}"));
    let data = fs::read(pure(path)).map_err(|error| unreadable(&error.to_string()))?;
    let text = String::from_utf8(data).map_err(|_| unreadable("it is not UTF-8"))?;
    let text = points(&universal_newlines(&text));
    match pyjson::loads(&text) {
        Ok(value) => Ok(value),
        Err(LoadError::Malformed { message, at }) => {
            Err(unreadable(&pyjson::explain(&text, &message, at)))
        }
        Err(LoadError::TooDeep) => Err(Stop::Failed("the JSON is nested too deeply".to_owned())),
    }
}

/// A file as UTF-8 text, or `None` where it can't be read as that.
fn read(path: &Path) -> Option<String> {
    let text = String::from_utf8(fs::read(path).ok()?).ok()?;
    Some(universal_newlines(&text))
}

/// The checkboxes of `REQUIREMENTS.md`: all of them, and the checked ones. White space around the
/// list marker may hold line ends.
fn requirements(text: &str) -> (usize, usize) {
    let mut total = 0;
    let mut checked = 0;
    for (at, marker) in text.match_indices(['-', '*', '+']) {
        let before = &text[..at];
        let lead = before.trim_end_matches(is_space);
        if !lead.is_empty() && !before[lead.len()..].contains('\n') {
            continue;
        }
        let rest = text[at + marker.len()..].trim_start_matches(is_space);
        if let Some((ticked, _)) = roadmap::checkbox(rest) {
            total += 1;
            checked += usize::from(ticked);
        }
    }
    (total, checked)
}

/// The dates of the oldest and newest file below the planning directory, or `null`.
fn timeline(planning: &Path) -> Result<Value, Stop> {
    if !files::is_dir(planning).map_err(cannot)? {
        return Ok(Value::Null);
    }
    let Ok(found) = files::walk(planning) else {
        return Ok(Value::Null);
    };
    // `st_mtime` as CPython makes it.
    let stamps = found.iter().filter_map(|relative| {
        let found = fs::metadata(planning.join(relative)).ok()?;
        #[allow(
            clippy::cast_precision_loss,
            reason = "Python holds the time as this float"
        )]
        let stamp = found.mtime() as f64 + 1e-9 * found.mtime_nsec() as f64;
        found.is_file().then_some(stamp)
    });
    let mut ends: Option<(f64, f64)> = None;
    for stamp in stamps {
        let (first, last) = ends.unwrap_or((stamp, stamp));
        ends = Some((first.min(stamp), last.max(stamp)));
    }
    let Some((first, last)) = ends else {
        return Ok(Value::Null);
    };
    let date = |stamp| date_of_float(stamp).map(|date| Value::Str(points(&date)));
    Ok(Value::object([
        ("first", date(first)?),
        ("last", date(last)?),
    ]))
}

struct Report {
    value: Value,
    found: bool,
}

fn compute(root: &Path, given: Option<&Loaded>) -> Result<Report, Stop> {
    let planning = roadmap::planning(root);
    // Each finding sorts by its code, then its path, then its detail.
    let mut findings: Vec<(&str, Vec<u32>, String)> = Vec::new();
    let mut find = |code, path: &str, detail: String| findings.push((code, points(path), detail));

    let (total, complete) = match read(&join(&planning, b"ROADMAP.md")) {
        // The script's `int` raises `ValueError` here, which it reports as a malformed commits file.
        Some(text) => {
            roadmap::parse(&text).ok_or_else(|| malformed("a phase number is too long"))?
        }
        None => {
            find(
                "missing_roadmap",
                ".planning/ROADMAP.md",
                "ROADMAP.md is missing or unreadable".to_owned(),
            );
            (BTreeSet::new(), BTreeSet::new())
        }
    };
    if read(&join(&planning, b"STATE.md")).is_none() {
        find(
            "missing_state",
            ".planning/STATE.md",
            "STATE.md is missing or unreadable".to_owned(),
        );
    }

    let directories = roadmap::phase_directories(&join(&planning, b"phases")).map_err(cannot)?;
    let numbered: BTreeSet<_> = directories.iter().map(|(phase, ..)| phase).collect();
    for phase in total.iter().filter(|phase| !numbered.contains(phase)) {
        find(
            "roadmap_phase_without_dir",
            ".planning/ROADMAP.md",
            format!("ROADMAP phase {} has no phase directory", phase.1),
        );
    }
    for (phase, name, _) in &directories {
        if !total.contains(phase) {
            let mut path = points(".planning/phases/");
            path.extend_from_slice(name);
            let detail = format!(
                "phase directory number {} is absent from ROADMAP.md",
                phase.1
            );
            findings.push(("phase_dir_without_roadmap_entry", path, detail));
        }
    }

    let mut plans = 0;
    let mut done = 0;
    for (_, _, directory) in &directories {
        for plan in roadmap::plan_names(directory).map_err(cannot)? {
            plans += 1;
            let summary = join(directory, &roadmap::summary_name(&plan));
            done += usize::from(files::is_file(&summary).map_err(cannot)?);
        }
    }

    let (wanted, met) =
        read(&join(&planning, b"REQUIREMENTS.md")).map_or((0, 0), |text| requirements(&text));

    findings.sort();
    let found = !findings.is_empty();
    let findings = findings
        .into_iter()
        .map(|(code, path, detail)| {
            Value::object([
                ("code", Value::Str(points(code))),
                ("detail", Value::Str(points(&detail))),
                ("path", Value::Str(path)),
            ])
        })
        .collect();
    let git = given.map_or(Ok(Value::Null), commits)?;
    let value = Value::object([
        ("findings", Value::Array(findings)),
        ("git", git),
        (
            "phases",
            Value::object([
                ("complete", Value::count(complete.len())),
                ("pending", Value::count(total.len() - complete.len())),
                ("total", Value::count(total.len())),
            ]),
        ),
        (
            "plans",
            Value::object([("done", Value::count(done)), ("total", Value::count(plans))]),
        ),
        (
            "requirements",
            Value::object([
                ("checked", Value::count(met)),
                ("total", Value::count(wanted)),
            ]),
        ),
        ("timeline", timeline(&planning)?),
    ]);
    Ok(Report { value, found })
}

fn report(root: Option<&[u8]>, commits_file: Option<&[u8]>) -> Result<Report, Stop> {
    let given = root
        .filter(|given| !given.is_empty())
        .ok_or_else(|| Stop::Unusable("--root is required".to_owned()))?;
    let root = pure(given);
    if !files::is_dir(&root).map_err(cannot)? {
        let shown = args::printable(root.as_os_str().as_bytes());
        return Err(Stop::Unusable(format!(
            "root '{shown}' does not exist or is not a directory"
        )));
    }
    let loaded = commits_file
        .filter(|path| !path.is_empty())
        .map(load)
        .transpose()?;
    compute(&root, loaded.as_ref())
}

pub fn run(arguments: &[&[u8]]) -> ExitCode {
    let given = match args::parse(arguments, &SPEC) {
        Ok(args::Parsed::Help) => return args::help(HELP),
        Ok(args::Parsed::Values(given)) => given,
        Err((message, argument)) => return args::usage_error(COMMAND, message, argument),
    };
    let last = |wanted: &str| {
        given
            .iter()
            .rev()
            .find(|(name, _)| *name == wanted)
            .map(|&(_, value)| value)
    };
    let (message, code) = match report(last("--root"), last("--commits-file")) {
        Ok(report) => {
            let printed = args::print(&pyjson::dumps(&report.value));
            return if printed == ExitCode::SUCCESS && report.found {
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

    #[test]
    fn dates_as_gmtime_gives_them() {
        for (seconds, date) in [
            (0, "1970-01-01"),
            (-1, "1969-12-31"),
            (951_782_400, "2000-02-29"),
            (253_402_300_799, "9999-12-31"),
            (-62_135_596_800, "0001-01-01"),
        ] {
            assert!(
                matches!(date_of(seconds), Ok(found) if found == date),
                "{seconds}"
            );
        }
        assert!(matches!(date_of(253_402_300_800), Err(Stop::Unusable(_))));
        assert!(matches!(date_of(i64::MAX), Err(Stop::Failed(_))));
    }

    #[test]
    fn counts_checkboxes_across_line_ends() {
        assert_eq!(
            requirements("- [x] a\n  * [ ] b\n+\n\n[X] c\nd - [x]"),
            (3, 2)
        );
    }
}
