//! `progress-report`: the port of `omp-plugin/scripts/progress_report.py`. From a `.planning/` tree it
//! says which phases are done, which are under way, what comes next and what blocks. It only reads.

use std::collections::{BTreeMap, BTreeSet};
use std::ffi::OsString;
use std::fs;
use std::io;
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use crate::args;
use crate::files::{self, join, pure};
use crate::pyjson::{self, Value};
use crate::pytext::{self, digit, is_decimal, is_space, is_word, strip, universal_newlines};

const COMMAND: &str = "gsd progress-report";

const SPEC: args::Spec = args::Spec {
    values: &["--root"],
    flags: &[],
    python_only: &["--self-test"],
    operand: None,
};

const HELP: &str = "usage: gsd progress-report [-h] --root DIR

Read-only progress report for a .planning/ tree; prints JSON to stdout.

  --root DIR  repo root containing .planning/

Exit codes: 0 = report emitted, no blockers, 1 = blockers present, 2 = usage
error.";

/// The most digits Python's `int` reads from a string.
const MOST_DIGITS: usize = 4300;

/// Why there is no report.
enum Stop {
    /// Exit 2, as the script's usage errors.
    Unusable(String),
    /// Exit 1, where the script ends in a traceback.
    Failed(String),
}

/// A phase number of any size: its count of digits, then the digits without leading zeros, so that
/// numbers order as integers do.
type Number = (usize, String);

fn number(digits: &str) -> Result<Number, Stop> {
    if digits.chars().count() > MOST_DIGITS {
        return Err(Stop::Failed("a phase number is too long".to_owned()));
    }
    let written: String = digits
        .chars()
        .map(|c| char::from(b'0' + u8::try_from(digit(c)).unwrap_or(0)))
        .collect();
    let written = match written.trim_start_matches('0') {
        "" => "0",
        rest => rest,
    };
    Ok((written.len(), written.to_owned()))
}

fn printed(phase: &Number) -> Value {
    phase
        .1
        .parse()
        .map_or_else(|_| Value::Digits(phase.1.clone()), Value::Int)
}

/// The digits that `text` starts with, and what follows them.
fn digit_run(text: &str) -> Option<(&str, &str)> {
    let end = text.find(|c| !is_decimal(c)).unwrap_or(text.len());
    (end > 0).then(|| text.split_at(end))
}

/// `Phase\s+(\d+)\b` at the start of `text`: the digits.
fn phase(text: &str) -> Option<&str> {
    let rest = text.strip_prefix("Phase")?;
    if !rest.starts_with(is_space) {
        return None;
    }
    let (digits, after) = digit_run(rest.trim_start_matches(is_space))?;
    (!after.starts_with(is_word)).then_some(digits)
}

/// `(#{1,6})\s+` at the start of `text`: how deep, and what follows the white space.
fn heading(text: &str) -> Option<(usize, &str)> {
    let rest = text.trim_start_matches('#');
    let depth = text.len() - rest.len();
    ((1..=6).contains(&depth) && rest.starts_with(is_space))
        .then(|| (depth, rest.trim_start_matches(is_space)))
}

/// The digits of a phase heading, which may be set in by three characters of white space.
fn heading_phase(line: &str) -> Option<&str> {
    let marks = line.trim_start_matches(is_space);
    let set_in = line[..line.len() - marks.len()].chars().count();
    (set_in <= 3)
        .then(|| heading(marks))
        .flatten()
        .and_then(|(_, title)| phase(title))
}

/// What follows a list marker.
fn item(line: &str) -> Option<&str> {
    line.trim_start_matches(is_space)
        .strip_prefix(['-', '*', '+'])
}

/// A checkbox at the start of `text`: whether it is checked, and what follows it.
fn checkbox(text: &str) -> Option<(bool, &str)> {
    let mut rest = text.strip_prefix('[')?.chars();
    let checked = match rest.next()? {
        ' ' => false,
        'x' | 'X' => true,
        _ => return None,
    };
    let rest = rest.as_str().strip_prefix(']')?;
    Some((checked, rest.trim_start_matches(is_space)))
}

/// The phases the roadmap names, and those it has checked off.
fn parse_roadmap(text: &str) -> Result<(BTreeSet<Number>, BTreeSet<Number>), Stop> {
    let mut total = BTreeSet::new();
    let mut complete = BTreeSet::new();
    for line in pytext::lines(text) {
        let listed = item(line).map(|rest| rest.trim_start_matches(is_space));
        let boxed = listed.and_then(checkbox);
        let named = heading_phase(line).or_else(|| phase(boxed.map(|(_, rest)| rest).or(listed)?));
        if let Some(digits) = named {
            total.insert(number(digits)?);
        }
        if let Some((checked, rest)) = boxed
            && let Some(digits) = phase(rest)
        {
            let done = number(digits)?;
            total.insert(done.clone());
            if checked {
                complete.insert(done);
            }
        }
    }
    Ok((total, complete))
}

fn state_phases(text: &str) -> Result<BTreeSet<Number>, Stop> {
    pytext::lines(text)
        .into_iter()
        .filter_map(heading_phase)
        .map(number)
        .collect()
}

/// The text of a list item, without its checkbox.
fn bullet(line: &str) -> Option<&str> {
    let rest = item(line).filter(|rest| rest.starts_with(is_space))?;
    let rest = strip(rest);
    let text = match checkbox(rest) {
        Some((_, after)) if !after.is_empty() => after,
        _ => rest,
    };
    (!text.is_empty()).then_some(text)
}

/// The list items under the headings of `STATE.md` that speak of a block.
fn blocker_bullets(text: &str) -> Vec<&str> {
    let mut bullets = Vec::new();
    let mut level = None;
    for line in pytext::lines(text) {
        let titled = heading(line)
            .map(|(depth, title)| (depth, strip(title)))
            .filter(|(_, title)| !title.is_empty());
        if let Some((depth, title)) = titled {
            let title = title.to_lowercase();
            if level.is_some_and(|level| depth <= level) {
                level = None;
            }
            if level.is_none() && (title.contains("block") || title.contains("unresolved")) {
                level = Some(depth);
            }
        } else if level.is_some() {
            bullets.extend(bullet(line));
        }
    }
    bullets
}

/// A file as UTF-8 text, or `None` where it can't be read as that.
fn read(path: &Path) -> Option<String> {
    let text = String::from_utf8(fs::read(path).ok()?).ok()?;
    Some(universal_newlines(&text))
}

fn cannot(path: PathBuf) -> Stop {
    let shown = args::printable(path.as_os_str().as_bytes());
    Stop::Failed(format!("cannot look at {shown}"))
}

/// The names in a directory, in the order of Python's strings.
fn names(directory: &Path) -> io::Result<Vec<(Vec<u32>, Vec<u8>)>> {
    let listed: io::Result<Vec<OsString>> = fs::read_dir(directory)?
        .map(|entry| Ok(entry?.file_name()))
        .collect();
    let mut names: Vec<(Vec<u32>, Vec<u8>)> = listed?
        .into_iter()
        .map(|name| {
            let name = name.into_vec();
            (pytext::decode(&name), name)
        })
        .collect();
    names.sort();
    Ok(names)
}

/// `^(\d+)(?:[-_].*)?$`: the digits a phase directory's name starts with. `.` takes no line end, and
/// `$` also stands before a last one.
fn directory_digits(name: &str) -> Option<&str> {
    let name = name.strip_suffix('\n').unwrap_or(name);
    let (digits, rest) = digit_run(name)?;
    (rest.is_empty() || (rest.starts_with(['-', '_']) && !rest.contains('\n'))).then_some(digits)
}

/// The stem and suffix of a name, as `pathlib` splits it.
fn split_name(name: &[u8]) -> (&[u8], &[u8]) {
    match name.iter().rposition(|&byte| byte == b'.') {
        Some(at) if at > 0 && at + 1 < name.len() => name.split_at(at),
        _ => (name, &[]),
    }
}

fn is_plan(name: &[u8]) -> bool {
    let (stem, suffix) = split_name(name);
    suffix.eq_ignore_ascii_case(b".md")
        && String::from_utf8_lossy(stem)
            .to_uppercase()
            .split(['-', '_'])
            .any(|token| token == "PLAN")
}

/// The name with every `PLAN` of its stem, in any case, turned into `SUMMARY`.
fn summary_name(plan: &[u8]) -> Vec<u8> {
    let (stem, suffix) = split_name(plan);
    let mut name = Vec::with_capacity(plan.len() + 8);
    let mut rest = stem;
    while let Some((&first, tail)) = rest.split_first() {
        if rest.len() >= 4 && rest[..4].eq_ignore_ascii_case(b"PLAN") {
            name.extend_from_slice(b"SUMMARY");
            rest = &rest[4..];
        } else {
            name.push(first);
            rest = tail;
        }
    }
    name.extend_from_slice(suffix);
    name
}

/// Whether a phase directory has plans, and whether each has its summary.
fn plans(directory: &Path) -> Result<(bool, bool), Stop> {
    if !files::is_dir(directory).map_err(cannot)? {
        return Ok((false, false));
    }
    let listed = names(directory).map_err(|_| cannot(directory.to_path_buf()))?;
    let mut plans = Vec::new();
    for (_, name) in listed {
        if files::is_file(&join(directory, &name)).map_err(cannot)? && is_plan(&name) {
            plans.push(name);
        }
    }
    for plan in &plans {
        // The first plan without a summary ends the look, as `all` does.
        if !files::is_file(&join(directory, &summary_name(plan))).map_err(cannot)? {
            return Ok((true, false));
        }
    }
    Ok((!plans.is_empty(), !plans.is_empty()))
}

/// The phase directories, by name, and the first one of each number.
type Directories = (Vec<(Number, Vec<u32>)>, BTreeMap<Number, PathBuf>);

fn phase_directories(root: &Path) -> Result<Directories, Stop> {
    let mut all = Vec::new();
    let mut first = BTreeMap::new();
    if !files::is_dir(root).map_err(cannot)? {
        return Ok((all, first));
    }
    for (shown, name) in names(root).unwrap_or_default() {
        // A surrogate is no digit and no line end, so the replacement character stands for it.
        let text: String = shown
            .iter()
            .map(|&point| char::from_u32(point).unwrap_or(char::REPLACEMENT_CHARACTER))
            .collect();
        let Some(digits) = directory_digits(&text) else {
            continue;
        };
        let path = join(root, &name);
        if files::is_dir(&path).map_err(cannot)? {
            let phase = number(digits)?;
            first.entry(phase.clone()).or_insert(path);
            all.push((phase, shown));
        }
    }
    Ok((all, first))
}

struct Report {
    value: Value,
    blocked: bool,
}

fn compute(root: &Path) -> Result<Report, Stop> {
    let planning = if files::name(root) == b".planning" {
        root.to_path_buf()
    } else {
        join(root, b".planning")
    };
    let points = |text: &str| text.chars().map(u32::from).collect::<Vec<u32>>();
    let mut blockers = Vec::new();

    let roadmap = read(&join(&planning, b"ROADMAP.md"));
    let (total, complete) = match &roadmap {
        Some(text) => parse_roadmap(text)?,
        None => {
            blockers.push(points("missing-roadmap: .planning/ROADMAP.md"));
            (BTreeSet::new(), BTreeSet::new())
        }
    };
    let state = read(&join(&planning, b"STATE.md"));
    let named = match &state {
        Some(text) => {
            let named = state_phases(text)?;
            blockers.extend(blocker_bullets(text).into_iter().map(points));
            named
        }
        None => {
            blockers.push(points("missing-state: .planning/STATE.md"));
            BTreeSet::new()
        }
    };

    let (all, directories) = phase_directories(&join(&planning, b"phases"))?;
    for (phase, name) in &all {
        if !total.contains(phase) {
            let mut blocker = points("phase-dir-without-roadmap-entry: .planning/phases/");
            blocker.extend_from_slice(name);
            blockers.push(blocker);
        }
    }
    for phase in &complete {
        if !directories.contains_key(phase) {
            let blocker = format!("completed-phase-missing-dir: phase {}", phase.1);
            blockers.push(points(&blocker));
        }
    }

    let mut in_progress = Vec::new();
    let mut next = None;
    for phase in &total {
        let (planned, summarized) = match directories.get(phase) {
            Some(directory) => plans(directory)?,
            None => (false, false),
        };
        if complete.contains(phase) {
            continue;
        }
        if next.is_none() {
            let action = match (planned, summarized) {
                (true, true) => "complete-phase",
                (true, false) => "execute-plan",
                _ => "plan-phase",
            };
            next = Some(Value::object([
                ("action", Value::Str(points(action))),
                ("phase", printed(phase)),
            ]));
        }
        if planned && summarized {
            let blocker = format!(
                "stale-roadmap: phase {} artifacts complete but ROADMAP entry is unchecked",
                phase.1
            );
            blockers.push(points(&blocker));
            in_progress.push(printed(phase));
        } else if planned || named.contains(phase) {
            in_progress.push(printed(phase));
        }
    }

    blockers.sort();
    let blocked = !blockers.is_empty();
    let value = Value::object([
        (
            "blockers",
            Value::Array(blockers.into_iter().map(Value::Str).collect()),
        ),
        (
            "completed",
            Value::Array(complete.iter().map(printed).collect()),
        ),
        ("in_progress", Value::Array(in_progress)),
        ("next", next.unwrap_or(Value::Null)),
    ]);
    Ok(Report { value, blocked })
}

fn report(root: Option<&[u8]>) -> Result<Report, Stop> {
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
    compute(&root)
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
            return if printed == ExitCode::SUCCESS && report.blocked {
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

    fn phases(text: &str) -> (Vec<String>, Vec<String>) {
        let Ok((total, complete)) = parse_roadmap(text) else {
            panic!("{text:?}");
        };
        let digits = |set: BTreeSet<Number>| set.into_iter().map(|number| number.1).collect();
        (digits(total), digits(complete))
    }

    #[test]
    fn reads_phases_as_the_patterns_do() {
        let text = "## Phase 007: a\n   - [X] Phase 10\n* Phase\u{a0}\u{663}.\n+[ ]Phase 2b\n    # Phase 4\n- [x]Phase 5_\n- [y] Phase 6";
        let (total, complete) = phases(text);
        assert_eq!(total, ["3", "7", "10"]);
        assert_eq!(complete, ["10"]);
    }

    #[test]
    fn blocker_bullets_end_at_a_heading_as_high() {
        let text =
            "## Blockers\n- a\n### More\n- [ ] b \n- [x]\n-c\n## Done\n- d\n# UNRESOLVED\n* e";
        assert_eq!(blocker_bullets(text), ["a", "b", "[x]", "e"]);
    }

    #[test]
    fn names_the_summary_of_a_plan() {
        assert_eq!(
            summary_name(b"01-pLaN-PLANPLAN.md"),
            b"01-SUMMARY-SUMMARYSUMMARY.md"
        );
        assert!(is_plan(b"a_plan.MD") && !is_plan(b"plans.md") && !is_plan(b".md"));
        assert_eq!(directory_digits("12-x\n"), Some("12"));
        assert_eq!(directory_digits("12-x\ny"), None);
        assert_eq!(directory_digits("12x"), None);
    }
}
