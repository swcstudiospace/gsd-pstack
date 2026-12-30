//! `workflow-forensics`: anomalies in a `.planning/` tree and an events file, with stable codes and no
//! diagnosis, as `workflow_forensics.py` reports them. It only reads.

use std::cmp::Ordering;
use std::collections::{BTreeMap, BTreeSet};
use std::ffi::OsStr;
use std::fs;
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::sync::LazyLock;

use regex::Regex;

use crate::args;
use crate::files::{is_dir, is_file, join, pure, sorted_names};
use crate::pyint::{self, Number};
use crate::pyjson::{self, Loaded, Value};
use crate::pyread;
use crate::pytext::{self, is_decimal, is_space, is_word, universal_newlines};

const COMMAND: &str = "gsd workflow-forensics";

const HELP: &str = "usage: gsd workflow-forensics [-h] [--root ROOT] [--events-file FILE]

Anomalies in ROOT/.planning/ and in an optional JSON events file, as JSON.
Exit code 0 for none, 1 when anomalies are listed, 2 for a usage error or a malformed events file.";

const SPEC: args::Spec = args::Spec {
    values: &["--root", "--events-file"],
    flags: &[],
    python_only: &["--self-test"],
    operand: None,
};

/// The artifacts that answer for a plan, and the plan itself.
const KINDS: [&str; 5] = ["SUMMARY", "VALIDATION", "VERIFICATION", "UAT", "PLAN"];
const KNOWN: [&str; 9] = [
    "PLAN.MD",
    "SUMMARY.MD",
    "VALIDATION.MD",
    "VERIFICATION.MD",
    "CONTEXT.MD",
    "REQUIREMENTS.MD",
    "UAT.MD",
    "AUDIT.MD",
    "AUDIT-EVIDENCE.MD",
];
/// A gap that no machine has the memory to list, one anomaly a number. The script uses all it has
/// and ends in `MemoryError`; this ends the same way at once.
const TOO_WIDE: &str = "4294967296"; // 2^32

/// A phase that a ROADMAP heading or checkbox names. `\s` is written out as Python takes it.
static ROADMAP_PHASE: LazyLock<Regex> = LazyLock::new(|| {
    let space = r"[\s\x1c-\x1f]+";
    Regex::new(&format!(
        r"(?:###{space}Phase{space}|[-*]{space}\[[ xX]\]{space}Phase{space})(\d+)"
    ))
    .expect("the pattern is fixed")
});

type Text = Vec<u32>;

enum Stop {
    /// Exit 2, as the script's usage errors.
    Unusable(String),
    /// Exit 1, where the script ends in a traceback.
    Failed(String),
}

fn cannot_see(path: PathBuf) -> Stop {
    Stop::Failed(format!("cannot read {}", path.display()))
}

fn points(text: &str) -> Text {
    text.chars().map(u32::from).collect()
}

/// One anomaly. They are listed in the order of these fields.
#[derive(PartialEq, Eq, PartialOrd, Ord)]
struct Anomaly {
    code: &'static str,
    path: Text,
    detail: Text,
}

fn anomaly(code: &'static str, path: Text, detail: &str) -> Anomaly {
    Anomaly {
        code,
        path,
        detail: points(detail),
    }
}

/// `read_text(errors="replace")`, with nothing for a file that can't be read.
fn read(path: &Path) -> String {
    fs::read(path).map_or_else(
        |_| String::new(),
        |data| universal_newlines(&String::from_utf8_lossy(&data)),
    )
}

/// The digits at the start of the text, and what follows them.
fn digits(text: &str) -> Option<(&str, &str)> {
    let end = text.find(|c: char| !is_decimal(c)).unwrap_or(text.len());
    (end > 0).then(|| text.split_at(end))
}

/// `int()` of digits, which Python refuses above 4300 of them.
fn number(digits: &str) -> Result<Number, Stop> {
    pyint::number(digits).ok_or_else(|| Stop::Failed("a phase number is too long".to_owned()))
}

/// The phase numbers that STATE.md mentions: `Phase N` as a word, and `phases/N` before `-`, `_`,
/// `/` or the end.
fn mentioned(state: &str) -> Result<BTreeSet<Number>, Stop> {
    let mut found = BTreeSet::new();
    for (at, word) in state.match_indices("Phase") {
        if state[..at].chars().next_back().is_some_and(is_word) {
            continue;
        }
        let after = &state[at + word.len()..];
        let rest = after.trim_start_matches(is_space);
        if rest.len() == after.len() {
            continue;
        }
        if let Some((phase, rest)) = digits(rest)
            && !rest.chars().next().is_some_and(is_word)
        {
            found.insert(number(phase)?);
        }
    }
    for (at, word) in state.match_indices("phases/") {
        if let Some((phase, rest)) = digits(&state[at + word.len()..])
            && (matches!(rest, "" | "\n") || rest.starts_with(['-', '_', '/']))
        {
            found.insert(number(phase)?);
        }
    }
    Ok(found)
}

/// The phase numbers of the phase directories that STATE.md names. A name runs to a space or a mark,
/// and takes any `phases/` within it along.
fn referenced(state: &str) -> Result<BTreeSet<Number>, Stop> {
    let ends = |c: char| is_space(c) || "\"'`)]},;>:#".contains(c);
    let mut found = BTreeSet::new();
    let mut from = 0;
    while let Some(at) = state[from..].find("phases/").map(|at| from + at) {
        let start = at + "phases/".len();
        from = start;
        if let Some((phase, rest)) = digits(&state[start..])
            && let Some(rest) = rest.strip_prefix(['-', '_'])
        {
            found.insert(number(phase)?);
            from = state.len() - rest.len() + rest.find(ends).unwrap_or(rest.len());
        }
    }
    Ok(found)
}

/// The digits of a phase directory's name: `^(\d+)(?:[-_].*)?$`, where `$` also stands before one
/// last newline.
fn phase_of(name: &[u32]) -> Option<String> {
    let name = name.strip_suffix(&[u32::from('\n')]).unwrap_or(name);
    let phase: String = name
        .iter()
        .map_while(|&point| char::from_u32(point).filter(|&c| is_decimal(c)))
        .collect();
    let rest = &name[phase.chars().count()..];
    let ends = match rest.first() {
        None => true,
        Some(&first) => {
            (first == u32::from('-') || first == u32::from('_')) && !rest.contains(&u32::from('\n'))
        }
    };
    (!phase.is_empty() && ends).then_some(phase)
}

/// `str.upper()` of a decoded name.
fn upper(name: &[u32]) -> Text {
    let mut out = Vec::with_capacity(name.len());
    for &point in name {
        match char::from_u32(point) {
            Some(c) => out.extend(
                pytext::upper(c.encode_utf8(&mut [0; 4]))
                    .chars()
                    .map(u32::from),
            ),
            None => out.push(point),
        }
    }
    out
}

/// `15-01-PLAN.md` as its stem and kind; a bare `PLAN.md` has an empty stem.
fn stem_kind(name: &[u32]) -> Option<(Text, &'static str)> {
    let upper = upper(name);
    for kind in KINDS {
        let suffix = points(&format!("{kind}.MD"));
        if upper == suffix {
            return Some((Vec::new(), kind));
        }
        if upper
            .strip_suffix(&suffix[..])
            .is_some_and(|stem| stem.ends_with(&[u32::from('-')]))
        {
            // Cut from the name as it was, by the suffix's length, as the script cuts it.
            let stem = name.len().saturating_sub(suffix.len() + 1);
            return Some((name[..stem].to_vec(), kind));
        }
    }
    None
}

fn known(name: &[u32]) -> bool {
    let upper = upper(name);
    KNOWN.iter().any(|suffix| upper.ends_with(&points(suffix)))
}

fn names(directory: &Path) -> Result<Vec<(Text, Vec<u8>)>, Stop> {
    sorted_names(directory).map_err(|_| cannot_see(directory.to_path_buf()))
}

fn printed(number: &Number) -> &str {
    &number.1
}

/// What the files of one phase directory lack or don't belong to.
fn check_artifacts(
    directory: &Path,
    label: &[u32],
    anomalies: &mut Vec<Anomaly>,
) -> Result<(), Stop> {
    let within = |name: &[u32]| {
        let mut path = points(".planning/phases/");
        path.extend_from_slice(label);
        path.push(u32::from('/'));
        path.extend_from_slice(name);
        path
    };
    let mut kinds: BTreeMap<(Text, &str), Text> = BTreeMap::new();
    for (name, bytes) in names(directory)? {
        if !is_file(&join(directory, &bytes)).map_err(cannot_see)? {
            continue;
        }
        if let Some(split) = stem_kind(&name) {
            kinds.entry(split).or_insert_with(|| name.clone());
        }
        if !known(&name) {
            anomalies.push(anomaly(
                "orphan_artifact",
                within(&name),
                "file matches no known phase artifact suffix",
            ));
        }
    }
    for ((stem, kind), name) in &kinds {
        let has = |other| kinds.contains_key(&(stem.clone(), other));
        if *kind == "PLAN" && !has("SUMMARY") {
            anomalies.push(anomaly(
                "plan_without_summary",
                within(name),
                "PLAN artifact has no matching SUMMARY artifact",
            ));
        } else if *kind != "PLAN" && !has("PLAN") {
            anomalies.push(anomaly(
                "orphan_artifact",
                within(name),
                &format!("{kind} artifact has no matching PLAN artifact"),
            ));
        }
    }
    Ok(())
}

fn check_phases(root: &Path, anomalies: &mut Vec<Anomaly>) -> Result<(), Stop> {
    let planning = join(root, b".planning");
    let state_label = || points(".planning/STATE.md");
    if !is_dir(&planning).map_err(cannot_see)? {
        anomalies.push(anomaly(
            "stale_state",
            state_label(),
            "planning directory is missing",
        ));
        return Ok(());
    }
    let phases = join(&planning, b"phases");
    let mut directories: BTreeMap<Number, (Text, PathBuf)> = BTreeMap::new();
    if is_dir(&phases).map_err(cannot_see)? {
        for (name, bytes) in names(&phases)? {
            let Some(phase) = phase_of(&name) else {
                continue;
            };
            let path = join(&phases, &bytes);
            if is_dir(&path).map_err(cannot_see)? {
                directories.insert(number(&phase)?, (name, path));
            }
        }
    }

    let roadmap = read(&join(&planning, b"ROADMAP.md"));
    let mut latest = directories.keys().next_back().cloned();
    for found in ROADMAP_PHASE.captures_iter(&roadmap) {
        latest = latest.max(Some(number(&found[1])?));
    }
    let state = join(&planning, b"STATE.md");
    let has_state = is_file(&state).map_err(cannot_see)?;
    if let Some(latest) = &latest
        && !has_state
    {
        anomalies.push(anomaly(
            "stale_state",
            state_label(),
            &format!(
                "STATE.md missing while phase {} exists in the tree",
                printed(latest)
            ),
        ));
    } else if has_state {
        let text = read(&state);
        let mentioned = mentioned(&text)?;
        let dangling: Vec<String> = referenced(&text)?
            .iter()
            .filter(|phase| !directories.contains_key(phase))
            .map(|phase| printed(phase).to_owned())
            .collect();
        if !dangling.is_empty() {
            anomalies.push(anomaly(
                "stale_state",
                state_label(),
                &format!(
                    "STATE.md references missing phase directories: {}",
                    dangling.join(", ")
                ),
            ));
        }
        let reached = mentioned.iter().next_back();
        if let Some(latest) = &latest
            && reached.is_none_or(|reached| reached < latest)
        {
            anomalies.push(anomaly(
                "stale_state",
                state_label(),
                &format!(
                    "STATE.md latest phase {} is behind tree phase {}",
                    reached.map_or("None", printed),
                    printed(latest)
                ),
            ));
        }
    }

    for (name, path) in directories.values() {
        check_artifacts(path, name, anomalies)?;
    }
    Ok(())
}

/// An event's sequence number: an integer of any size.
#[derive(PartialEq, Eq)]
struct Seq {
    negative: bool,
    /// Its digits, with no leading zero. Zero is not negative.
    digits: String,
}

impl Seq {
    /// From an integer as JSON writes one.
    fn new(written: &str) -> Self {
        let digits = written.trim_start_matches('-');
        Self {
            negative: digits.len() < written.len() && digits != "0",
            digits: digits.to_owned(),
        }
    }

    fn next(&self) -> Self {
        let mut digits = self.digits.clone().into_bytes();
        // Away from zero above it and towards zero below it.
        let (from, to, step): (u8, u8, i8) = if self.negative {
            (b'0', b'9', -1)
        } else {
            (b'9', b'0', 1)
        };
        let mut at = digits.len();
        loop {
            if at == 0 {
                digits.insert(0, b'1');
                break;
            }
            at -= 1;
            if digits[at] == from {
                digits[at] = to;
            } else {
                digits[at] = digits[at].wrapping_add_signed(step);
                break;
            }
        }
        let digits = String::from_utf8_lossy(&digits);
        let digits = match digits.trim_start_matches('0') {
            "" => "0",
            digits => digits,
        };
        Self {
            negative: self.negative && digits != "0",
            digits: digits.to_owned(),
        }
    }

    fn written(&self) -> String {
        format!("{}{}", if self.negative { "-" } else { "" }, self.digits)
    }
}

impl Ord for Seq {
    fn cmp(&self, other: &Self) -> Ordering {
        let size = |seq: &Self| (seq.digits.len(), seq.digits.clone());
        match (self.negative, other.negative) {
            (false, false) => size(self).cmp(&size(other)),
            (true, true) => size(other).cmp(&size(self)),
            (false, true) => Ordering::Greater,
            (true, false) => Ordering::Less,
        }
    }
}

impl PartialOrd for Seq {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

fn sequence(data: &Loaded) -> Result<Vec<Seq>, Stop> {
    let unusable = |message: &str| Stop::Unusable(message.to_owned());
    let events = match data {
        Loaded::Object(entries) => entries.get(&points("events")),
        other => Some(other),
    };
    let Some(Loaded::Array(events)) = events else {
        return Err(unusable("events payload must be a list or {events: [...]}"));
    };
    events
        .iter()
        .map(|event| {
            let Loaded::Object(event) = event else {
                return Err(unusable("each event must be a JSON object"));
            };
            let seq = event
                .get(&points("seq"))
                .or_else(|| event.get(&points("id")));
            match seq {
                Some(Loaded::Int(written)) => Ok(Seq::new(written)),
                _ => Err(unusable("each event must carry an integer seq")),
            }
        })
        .collect()
}

/// Whether `after`, which is above `before`, is more than [`TOO_WIDE`] above it, whatever their size.
/// Only addition is needed: which side a sum goes on follows from the signs.
fn too_wide(before: &Seq, after: &Seq) -> bool {
    let size = |seq: &Seq| (seq.digits.len(), seq.digits.clone());
    let limit = (TOO_WIDE.len(), TOO_WIDE.to_owned());
    match (before.negative, after.negative) {
        (false, _) => size(after) > pyint::add(&size(before), &limit),
        (true, true) => size(before) > pyint::add(&size(after), &limit),
        (true, false) => pyint::add(&size(after), &size(before)) > limit,
    }
}

fn check_events(path: &Path, label: &[u32], anomalies: &mut Vec<Anomaly>) -> Result<(), Stop> {
    let data = match pyread::read_json(path) {
        Ok(Ok(data)) => data,
        Ok(Err(_)) => return Err(Stop::Unusable("unreadable events file".to_owned())),
        Err(_) => return Err(Stop::Failed("the JSON is nested too deeply".to_owned())),
    };
    let mut seqs = sequence(&data)?;
    seqs.sort();
    let mut gap = |detail: String| {
        anomalies.push(anomaly("event_gap", label.to_vec(), &detail));
    };
    for (at, seq) in seqs.iter().enumerate().skip(1) {
        let before = &seqs[at - 1];
        if seq == before {
            gap(format!("duplicate event seq {}", seq.written()));
            continue;
        }
        if too_wide(before, seq) {
            return Err(Stop::Failed(
                "too many events are missing to list".to_owned(),
            ));
        }
        let mut absent = before.next();
        while absent != *seq {
            gap(format!("missing event seq {}", absent.written()));
            absent = absent.next();
        }
    }
    Ok(())
}

fn check(root: &Path, events: Option<&[u8]>) -> Result<Vec<Anomaly>, Stop> {
    if !is_dir(root).map_err(cannot_see)? {
        return Err(Stop::Unusable(
            "root does not exist or is not a readable directory".to_owned(),
        ));
    }
    let events = match events {
        Some(written) => {
            let path = pure(written);
            if !is_file(&path).map_err(cannot_see)? {
                return Err(Stop::Unusable("events file does not exist".to_owned()));
            }
            Some((path, pytext::decode(written)))
        }
        None => None,
    };
    let mut anomalies = Vec::new();
    check_phases(root, &mut anomalies)?;
    if let Some((path, label)) = events {
        check_events(&path, &label, &mut anomalies)?;
    }
    anomalies.sort();
    Ok(anomalies)
}

pub fn run(arguments: &[&[u8]]) -> ExitCode {
    let given = match args::parse(arguments, &SPEC) {
        Ok(args::Parsed::Help) => return args::help(HELP),
        Ok(args::Parsed::Values(given)) => given,
        Err((message, argument)) => return args::usage_error(COMMAND, message, argument),
    };
    let last = |name: &str| {
        given
            .iter()
            .rev()
            .find(|(option, _)| *option == name)
            .map(|&(_, value)| value)
    };
    let root = pure(last("--root").unwrap_or(b"."));
    // An empty name is no events file, as the script takes it.
    let events = last("--events-file").filter(|written| !written.is_empty());
    let anomalies = match check(&root, events) {
        Ok(anomalies) => anomalies,
        Err(stop) => {
            let (message, code) = match stop {
                Stop::Unusable(message) => (message, args::USAGE),
                Stop::Failed(message) => (message, args::FAILED),
            };
            args::warn(&format!(
                "{COMMAND}: error: {}",
                args::printable(OsStr::new(&message).as_bytes())
            ));
            return ExitCode::from(code);
        }
    };
    let found = !anomalies.is_empty();
    let listed = anomalies
        .into_iter()
        .map(|anomaly| {
            Value::object([
                ("code", Value::text(anomaly.code)),
                ("detail", Value::Str(anomaly.detail)),
                ("path", Value::Str(anomaly.path)),
            ])
        })
        .collect();
    let report = Value::object([
        ("anomalies", Value::Array(listed)),
        ("diagnosis", Value::Array(Vec::new())),
    ]);
    let printed = args::print(&pyjson::dumps(&report));
    if printed != ExitCode::SUCCESS || !found {
        printed
    } else {
        ExitCode::from(args::FAILED)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn listed(found: Result<BTreeSet<Number>, Stop>) -> String {
        found.map_or_else(
            |_| "stop".to_owned(),
            |found| found.iter().map(printed).collect::<Vec<_>>().join(" "),
        )
    }

    #[test]
    fn phases_that_state_mentions_and_names() {
        let state = "Phase 3, Phase 4b, xPhase 5, phases/06_x/phases/7-y phases/8. phases/9\n";
        assert_eq!(listed(mentioned(state)), "3 6 7 9");
        assert_eq!(listed(referenced(state)), "6");
    }

    #[test]
    fn directory_names_as_the_pattern_finds_them() {
        for (name, phase) in [
            ("12-a", Some("12")),
            ("3", Some("3")),
            ("3\n", Some("3")),
            ("3_b\n", Some("3")),
            ("3-b\n\n", None),
            ("3a", None),
            ("a3", None),
        ] {
            assert_eq!(phase_of(&points(name)).as_deref(), phase, "{name:?}");
        }
    }

    #[test]
    fn sequence_numbers_of_any_size_count_on() {
        for (before, after) in [
            ("0", "1"),
            ("-1", "0"),
            ("-0", "1"),
            ("9", "10"),
            ("199", "200"),
            ("-10", "-9"),
            ("-100", "-99"),
            (
                "99999999999999999999999999999999999999999",
                "100000000000000000000000000000000000000000",
            ),
        ] {
            assert_eq!(Seq::new(before).next().written(), after, "{before}");
        }
        fn wide(before: &str, after: &str) -> bool {
            too_wide(&Seq::new(before), &Seq::new(after))
        }
        assert!(!wide("0", "20000000"));
        assert!(!wide("-1", "4294967295"));
        assert!(wide("0", "4294967297"));
        assert!(wide("-1000000000000000000", "1000000000000000000"));
        let big = format!("1{}", "0".repeat(60));
        assert!(wide("0", &big));
        assert!(wide(&format!("-{big}"), "0"));
        assert!(!wide(&big, &format!("1{}5", "0".repeat(59))));
        assert!(!wide(&format!("-1{}5", "0".repeat(59)), &format!("-{big}")));
        let mut seqs: Vec<Seq> = ["10", "-2", "9", "-10", "0"].map(Seq::new).into();
        seqs.sort();
        let written: Vec<String> = seqs.iter().map(Seq::written).collect();
        assert_eq!(written, ["-10", "-2", "0", "9", "10"]);
    }
}
