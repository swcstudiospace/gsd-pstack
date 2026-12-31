//! `work-digest`: the port of `omp-plugin/scripts/work_digest.py`. It digests commit-shaped events,
//! from a JSON file or from `git log`, by day and by file. It writes nothing.

use std::collections::{BTreeMap, BTreeSet};
use std::os::unix::ffi::OsStrExt;
use std::path::Path;
use std::process::{Command, ExitCode};
use std::time::Duration;

use crate::argparse::{Argument, Parser, Stop};
use crate::args;
use crate::files;
use crate::process::capture;
use crate::pyjson::{self, Loaded, Value};
use crate::pyread;
use crate::pytext::{self, digit, is_decimal, strip_points, universal_newlines};

const COMMAND: &str = "gsd work-digest";

const HELP: &str = "usage: gsd work-digest [-h] [--events-file FILE] [--root ROOT]

Read-only work digest over commit-shaped events, as sorted JSON.

  --events-file FILE  JSON events {sha, date, subject, files}; git is then not run
  --root ROOT         repository for git log (default: current directory)

Exit codes: 0 = digest over a non-empty range, 1 = findings (empty range, or
git log unavailable), 2 = usage error or a malformed events file.";

static PARSER: Parser = Parser {
    abbreviates: false,
    arguments: &[
        Argument::option("--events-file"),
        Argument::option("--root"),
        Argument::flag("--self-test"),
    ],
    exclusive: &[],
    one_required: false,
    commands: &[],
};

const GIT_TIMEOUT: Duration = Duration::from_secs(60);

/// A string as Python holds it: JSON can write lone surrogates, and a path can hold them.
type Text = Vec<u32>;

/// How a digest fails, with what it says.
enum Failed {
    /// Exit 2, with the message as JSON.
    Refused(Text),
    /// Exit 1, where the script ends in a traceback.
    Broken(String),
}

struct Event {
    date: Text,
    sha: Text,
    subject: Text,
    files: Vec<Text>,
}

struct Digest {
    report: Value,
    /// Whether there is nothing to report as a finding.
    clean: bool,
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
    // As the script reads them, an empty value is no value.
    let value = |name| given.last(name).filter(|value| !value.is_empty());
    match digest(value("--root"), value("--events-file")) {
        Ok(Digest { report, clean }) => {
            let printed = args::print(&pyjson::dumps(&report));
            if clean {
                printed
            } else {
                ExitCode::from(args::FAILED)
            }
        }
        Err(Failed::Refused(message)) => {
            let error = BTreeMap::from([(points("error"), Loaded::Str(message))]);
            args::warn(&pyjson::dumps_line(&Loaded::Object(error)));
            ExitCode::from(args::USAGE)
        }
        Err(Failed::Broken(why)) => {
            args::warn(&format!("{COMMAND}: error: {why}"));
            ExitCode::from(args::FAILED)
        }
    }
}

fn points(text: &str) -> Text {
    text.chars().map(u32::from).collect()
}

fn said(start: &str, rest: &[u32]) -> Text {
    let mut message = points(start);
    message.extend_from_slice(rest);
    message
}

fn digest(root: Option<&[u8]>, events_file: Option<&[u8]>) -> Result<Digest, Failed> {
    let folder = files::pure(root.unwrap_or(b"."));
    let shown = pytext::decode(folder.as_os_str().as_bytes());
    // The default folder is taken as it is.
    if root.is_some()
        && !files::is_dir(&folder).map_err(|path| {
            let path = args::printable(path.as_os_str().as_bytes());
            Failed::Broken(format!("cannot look at {path}"))
        })?
    {
        let mut message = said("root '", &shown);
        message.extend(points("' does not exist or is not a directory"));
        return Err(Failed::Refused(message));
    }
    let Some(file) = events_file else {
        return Ok(match git_events(&folder) {
            Some(events) => build(events, "git-log", None),
            None => build(Vec::new(), "unavailable", Some(unavailable(shown))),
        });
    };
    let raw = pyread::read_json(&files::pure(file))
        .map_err(|_| Failed::Broken("the events file is nested too deeply".to_owned()))?
        .map_err(|why| Failed::Refused(said("cannot read events file: ", &why)))?;
    let events =
        parse_events(raw).map_err(|why| Failed::Refused(said("malformed events file: ", &why)))?;
    Ok(build(events, "events-file", None))
}

fn finding(code: &str, path: Text, detail: &str) -> Value {
    Value::object([
        ("code", Value::text(code)),
        ("detail", Value::text(detail)),
        ("path", Value::Str(path)),
    ])
}

fn unavailable(root: Text) -> Value {
    finding(
        "git_log_unavailable",
        root,
        "live git log leg unavailable: no git executable or root is not a git repository",
    )
}

/// The digest of the events. `instead` is the one finding of a leg that couldn't run.
fn build(mut events: Vec<Event>, source: &str, instead: Option<Value>) -> Digest {
    events.sort_by(|a, b| (&a.date, &a.sha, &a.subject).cmp(&(&b.date, &b.sha, &b.subject)));
    let finding = instead.or_else(|| {
        events
            .is_empty()
            .then(|| finding("empty_range", Vec::new(), "no events in range to digest"))
    });
    let mut completed = Vec::with_capacity(events.len());
    let mut by_day: BTreeMap<Text, Vec<Value>> = BTreeMap::new();
    let mut changed = BTreeSet::new();
    for event in events {
        let touched: BTreeSet<Text> = event.files.into_iter().collect();
        changed.extend(touched.iter().cloned());
        by_day
            .entry(event.date.clone())
            .or_default()
            .push(Value::Str(event.subject.clone()));
        completed.push(Value::object([
            ("date", Value::Str(event.date)),
            (
                "files",
                Value::Array(touched.into_iter().map(Value::Str).collect()),
            ),
            ("sha", Value::Str(event.sha)),
            ("subject", Value::Str(event.subject)),
        ]));
    }
    let by_day = by_day
        .into_iter()
        .map(|(day, subjects)| (day, Value::Array(subjects)))
        .collect();
    let clean = finding.is_none();
    let report = Value::object([
        ("by_day", Value::Object(by_day)),
        (
            "changed_files",
            Value::Array(changed.into_iter().map(Value::Str).collect()),
        ),
        ("completed", Value::Array(completed)),
        ("findings", Value::Array(finding.into_iter().collect())),
        ("source", Value::text(source)),
    ]);
    Digest { report, clean }
}

/// The events of a parsed events file, each sha once, or what is wrong with them.
fn parse_events(raw: Loaded) -> Result<Vec<Event>, Text> {
    let list = match raw {
        Loaded::Object(mut mapping) => mapping
            .remove(&points("events"))
            .or_else(|| mapping.remove(&points("commits")))
            .ok_or_else(|| {
                points(
                    "events payload must be a list of events or a mapping with an \
                     'events'/'commits' list",
                )
            })?,
        other => other,
    };
    let Loaded::Array(items) = list else {
        return Err(points("events payload must be a list of events"));
    };
    let mut events = Vec::new();
    let mut seen = BTreeSet::new();
    for (index, item) in items.into_iter().enumerate() {
        let wrong = |what: &str| points(&format!("event {index} {what}"));
        let Loaded::Object(item) = item else {
            return Err(wrong("is not an object"));
        };
        let written = |name: &str| match item.get(&points(name)) {
            Some(Loaded::Str(text)) => Some(strip_points(text)).filter(|text| !text.is_empty()),
            _ => None,
        };
        let sha = written("sha").ok_or_else(|| wrong("is missing a sha"))?;
        let subject = written("subject").ok_or_else(|| wrong("is missing a subject"))?;
        let date = day(item.get(&points("date"))).map_err(|why| {
            let mut message = wrong("has a bad date: ");
            message.extend(why);
            message
        })?;
        let mut touched = Vec::new();
        match item.get(&points("files")) {
            None => {}
            Some(Loaded::Array(entries)) => {
                for entry in entries {
                    let Loaded::Str(entry) = entry else {
                        return Err(wrong("files must be strings"));
                    };
                    let mut entry = strip_points(entry);
                    while let Some(rest) =
                        entry.strip_prefix(&[u32::from(b'.'), u32::from(b'/')][..])
                    {
                        entry = rest;
                    }
                    if !entry.is_empty() {
                        touched.push(entry.to_vec());
                    }
                }
            }
            Some(_) => return Err(wrong("files must be a list")),
        }
        if seen.insert(sha.to_vec()) {
            events.push(Event {
                date,
                sha: sha.to_vec(),
                subject: subject.to_vec(),
                files: touched,
            });
        }
    }
    Ok(events)
}

/// The `YYYY-MM-DD` day of an event's date: a date, a date and time, or epoch seconds.
fn day(value: Option<&Loaded>) -> Result<Text, Text> {
    let out_of_range = || points("timestamp out of range for platform time_t");
    match value {
        Some(Loaded::Int(seconds)) => utc_day(seconds.parse().map_err(|_| out_of_range())?),
        Some(&Loaded::Float(seconds)) => {
            if seconds.is_nan() {
                return Err(points("Invalid value NaN (not a number)"));
            }
            // As `datetime.fromtimestamp`: to the nearest microsecond, then the second it is in.
            let mut whole = seconds.trunc();
            let micro = ((seconds - whole) * 1e6).round_ties_even();
            if micro >= 1e6 {
                whole += 1.0;
            } else if micro < 0.0 {
                whole -= 1.0;
            }
            // 2 to the 63rd, the first value past `time_t`.
            let past = 9_223_372_036_854_775_808.0;
            if !(-past..past).contains(&whole) {
                return Err(out_of_range());
            }
            #[expect(clippy::cast_possible_truncation, reason = "a whole number in range")]
            utc_day(whole as i64)
        }
        Some(Loaded::Str(text)) => written_day(text),
        _ => Err(points("date must be a string or epoch seconds")),
    }
}

/// The day of epoch seconds in UTC, with what glibc and `datetime` say past their years.
fn utc_day(seconds: i64) -> Result<Text, Text> {
    let (year, month, day) = civil(seconds.div_euclid(86_400));
    let since = i32::try_from(year - 1900)
        .map_err(|_| points("[Errno 75] Value too large for defined data type"))?;
    // Python adds the 1900 back in an `int`, which wraps at the very top.
    let year = since.wrapping_add(1900);
    if !(1..=9999).contains(&year) {
        return Err(points(&format!("year {year} is out of range")));
    }
    Ok(points(&format!("{year:04}-{month:02}-{day:02}")))
}

/// The year, month and day of a day counted from 1 January 1970, in the Gregorian calendar.
fn civil(days: i64) -> (i64, i64, i64) {
    // Counted from 1 March of year 0, in eras of 400 years.
    let days = days + 719_468;
    let era = days.div_euclid(146_097);
    let of_era = days.rem_euclid(146_097);
    let year_of_era = (of_era - of_era / 1460 + of_era / 36_524 - of_era / 146_096) / 365;
    let of_year = of_era - (365 * year_of_era + year_of_era / 4 - year_of_era / 100);
    let from_march = (5 * of_year + 2) / 153;
    let day = of_year - (153 * from_march + 2) / 5 + 1;
    let month = if from_march < 10 {
        from_march + 3
    } else {
        from_march - 9
    };
    let year = year_of_era + era * 400 + i64::from(month <= 2);
    (year, month, day)
}

/// The day that a written date starts with, checked as `strptime` checks `%Y-%m-%d`. Its digits
/// can be of any script.
fn written_day(value: &[u32]) -> Result<Text, Text> {
    let text = strip_points(value);
    let day = &text[..text.len().min(10)];
    let is = |point: u32, ascii: u8| point == u32::from(ascii);
    let within =
        |point: u32, low: u8, high: u8| (u32::from(low)..=u32::from(high)).contains(&point);
    let number = |point: u32| char::from_u32(point).filter(|&c| is_decimal(c));
    let shaped = day.len() == 10
        && day.iter().enumerate().all(|(at, &point)| match at {
            4 | 7 => is(point, b'-'),
            _ => number(point).is_some(),
        });
    let after = text.get(10);
    if !shaped || after.is_some_and(|&point| !is(point, b'T') && !is(point, b' ')) {
        let mut message = points("date ");
        pyread::quote(value, &mut message);
        message.extend(points(" is not YYYY-MM-DD shaped"));
        return Err(message);
    }
    let mismatch = || {
        let mut message = points("time data ");
        pyread::quote(day, &mut message);
        message.extend(points(" does not match format '%Y-%m-%d'"));
        message
    };
    let (month, tens, ones) = ((day[5], day[6]), day[8], day[9]);
    if !(is(month.0, b'1') && within(month.1, b'0', b'2')
        || is(month.0, b'0') && within(month.1, b'1', b'9'))
    {
        return Err(mismatch());
    }
    let both = is(tens, b'3') && within(ones, b'0', b'1')
        || within(tens, b'1', b'2')
        || is(tens, b'0') && within(ones, b'1', b'9');
    if !both {
        // `strptime` takes the first digit for the day and finds the second left over.
        if within(tens, b'1', b'9') {
            let mut message = points("unconverted data remains: ");
            message.push(ones);
            return Err(message);
        }
        return Err(mismatch());
    }
    let read = |part: &[u32]| {
        part.iter()
            .filter_map(|&point| number(point))
            .fold(0, |sum, c| sum * 10 + digit(c))
    };
    let (year, month, of_month) = (read(&day[..4]), read(&day[5..7]), read(&day[8..]));
    if year == 0 {
        return Err(points("year 0 is out of range"));
    }
    let leap = year % 4 == 0 && (year % 100 != 0 || year % 400 == 0);
    let longest = match month {
        2 => 28 + u64::from(leap),
        4 | 6 | 9 | 11 => 30,
        _ => 31,
    };
    if of_month > longest {
        return Err(points("day is out of range for month"));
    }
    Ok(day.to_vec())
}

/// The events of `git log`, or nothing where git is missing, fails, runs too long or writes what
/// can't be read as events.
fn git_events(root: &Path) -> Option<Vec<Event>> {
    let mut command = Command::new("git");
    command.arg("-C").arg(root).args([
        "log",
        "--no-merges",
        "--pretty=format:%x1e%H%x1f%cs%x1f%s",
        "--name-only",
    ]);
    let output = capture(&mut command, GIT_TIMEOUT).ok().flatten()?;
    if !output.status.success() {
        return None;
    }
    let text = universal_newlines(&String::from_utf8_lossy(&output.stdout));
    let written = |text: &str| Loaded::Str(points(text));
    let mut events = Vec::new();
    for record in text.split('\x1e') {
        let lines: Vec<&str> = pytext::lines(record)
            .into_iter()
            .filter(|line| !pytext::strip(line).is_empty())
            .collect();
        let Some((header, touched)) = lines.split_first() else {
            continue;
        };
        let fields: Vec<&str> = header.split('\x1f').collect();
        let &[sha, date, subject] = fields.as_slice() else {
            return None;
        };
        let touched = touched.iter().map(|file| written(file)).collect();
        events.push(Loaded::Object(BTreeMap::from([
            (points("sha"), written(sha)),
            (points("date"), written(date)),
            (points("subject"), written(subject)),
            (points("files"), Loaded::Array(touched)),
        ])));
    }
    parse_events(Loaded::Array(events)).ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn read(value: &Loaded) -> Result<String, String> {
        let shown = |text: Text| {
            text.into_iter()
                .filter_map(char::from_u32)
                .collect::<String>()
        };
        day(Some(value)).map(shown).map_err(shown)
    }

    #[test]
    fn written_days_as_strptime_checks_them() {
        for (given, said) in [
            (" 2026-01-02T03:04 ", Ok("2026-01-02")),
            ("2024-02-29", Ok("2024-02-29")),
            ("2025-02-29", Err("day is out of range for month")),
            ("0000-02-30", Err("year 0 is out of range")),
            (
                "2026-13-01",
                Err("time data '2026-13-01' does not match format '%Y-%m-%d'"),
            ),
            ("2026-01-32", Err("unconverted data remains: 2")),
            (
                "2026-01-02x",
                Err("date '2026-01-02x' is not YYYY-MM-DD shaped"),
            ),
        ] {
            let said = said.map(str::to_owned).map_err(str::to_owned);
            assert_eq!(read(&Loaded::Str(points(given))), said, "{given}");
        }
    }

    #[test]
    fn epoch_seconds_as_fromtimestamp_reads_them() {
        for (seconds, said) in [
            (-0.5, Ok("1969-12-31")),
            (253_402_300_799.0, Ok("9999-12-31")),
            (253_402_300_800.0, Err("year 10000 is out of range")),
            (-62_135_596_801.0, Err("year 0 is out of range")),
            (
                67_768_036_191_676_799.0,
                Err("[Errno 75] Value too large for defined data type"),
            ),
            (
                f64::INFINITY,
                Err("timestamp out of range for platform time_t"),
            ),
        ] {
            let said = said.map(str::to_owned).map_err(str::to_owned);
            assert_eq!(read(&Loaded::Float(seconds)), said, "{seconds}");
        }
        // As a whole number this is the last second glibc can break down, and the year wraps.
        assert_eq!(
            read(&Loaded::Int("67768036191676799".to_owned())),
            Err("year -2147481749 is out of range".to_owned())
        );
    }
}
