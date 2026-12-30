//! `plan-import-check`: the port of `omp-plugin/scripts/plan_import_check.py`. It compares an
//! imported plan's entries with the decisions locked in STATE.md and CONTEXT.md. It writes nothing.

use std::collections::{BTreeMap, BTreeSet, HashSet};
use std::fs;
use std::io::ErrorKind;
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use crate::args;
use crate::codebase_inventory::extension;
use crate::files::{is_dir, is_file, join, name, pure, resolve, sorted_names, stat};
use crate::pyjson::{self, LoadError, Loaded, Value};
use crate::pyread;
use crate::pytext::{self, is_decimal, is_space, is_word, strip_points};

const COMMAND: &str = "gsd plan-import-check";

const SPEC: args::Spec = args::Spec {
    values: &["--plan", "--root"],
    flags: &[],
    python_only: &["--self-test"],
    operand: None,
};

const HELP: &str = "usage: gsd plan-import-check [-h] --plan FILE [--root DIR]

Read-only conflict check of an external plan against locked STATE.md/CONTEXT.md
decisions; prints JSON {accepted, conflicts} to stdout. Writes nothing.

  --plan FILE  external plan file (.md headings/ids or JSON entries)
  --root DIR   repo root holding STATE.md/CONTEXT.md decisions (default: cwd)

Exit codes: 0 = no conflicts, 1 = conflicts listed, 2 = usage error or malformed
plan/root.";

/// Python's `str`, which may hold surrogates from a JSON plan.
type Text = Vec<u32>;

const JSON_TEXT_KEYS: [&str; 6] = [
    "text",
    "title",
    "statement",
    "description",
    "decision",
    "summary",
];
const JSON_LIST_KEYS: [&str; 6] = ["items", "plan", "decisions", "tasks", "steps", "entries"];

/// The letters that `re.IGNORECASE` takes as one, beside those with the same lower case.
const SAME_LETTERS: [&[u32]; 24] = [
    &[0x69, 0x131],
    &[0x73, 0x17F],
    &[0xB5, 0x3BC],
    &[0x345, 0x3B9, 0x1FBE],
    &[0x390, 0x1FD3],
    &[0x3B0, 0x1FE3],
    &[0x3B2, 0x3D0],
    &[0x3B5, 0x3F5],
    &[0x3B8, 0x3D1],
    &[0x3BA, 0x3F0],
    &[0x3C0, 0x3D6],
    &[0x3C1, 0x3F1],
    &[0x3C2, 0x3C3],
    &[0x3C6, 0x3D5],
    &[0x432, 0x1C80],
    &[0x434, 0x1C81],
    &[0x43E, 0x1C82],
    &[0x441, 0x1C83],
    &[0x442, 0x1C84, 0x1C85],
    &[0x44A, 0x1C86],
    &[0x463, 0x1C87],
    &[0x1C88, 0xA64B],
    &[0x1E61, 0x1E9B],
    &[0xFB05, 0xFB06],
];

/// Why there is no report.
enum Stop {
    /// Exit 2: the script catches it and says what is wrong.
    Unusable(String),
    /// Exit 1, where the script ends in a traceback.
    Failed(String),
}

fn unusable(message: impl Into<String>) -> Stop {
    Stop::Unusable(message.into())
}

fn points(text: &str) -> Text {
    text.chars().map(u32::from).collect()
}

/// `str.lower`, or `str.upper`, with surrogates left as they are.
fn cased(text: &[u32], change: fn(&str) -> String) -> Text {
    let mut out = Vec::new();
    for run in text.split_inclusive(|&point| char::from_u32(point).is_none()) {
        let valid: String = run
            .iter()
            .filter_map(|&point| char::from_u32(point))
            .collect();
        out.extend(change(&valid).chars().map(u32::from));
        out.extend(run.last().filter(|&&point| char::from_u32(point).is_none()));
    }
    out
}

/// Whether `re.IGNORECASE` lets a pattern's character stand for another.
fn same_letter(pattern: u32, found: u32) -> bool {
    let lower = |point: u32| {
        char::from_u32(point)
            .filter(|&c| !pytext::newer_case(c))
            .and_then(|c| c.to_lowercase().next())
            .map_or(point, u32::from)
    };
    let (pattern, found) = (lower(pattern), lower(found));
    pattern == found
        || SAME_LETTERS
            .iter()
            .any(|same| same.contains(&pattern) && same.contains(&found))
}

/// `value.strip(" .:;,-—–·|")`
fn trimmed(mut text: &[u32]) -> &[u32] {
    let edge = |point: &u32| char::from_u32(*point).is_some_and(|c| " .:;,-—–·|".contains(c));
    while let Some((_, rest)) = text.split_first().filter(|(first, _)| edge(first)) {
        text = rest;
    }
    while let Some((_, rest)) = text.split_last().filter(|(last, _)| edge(last)) {
        text = rest;
    }
    text
}

/// An entry's text without its id and markdown emphasis, with one space between words.
fn display_text(body: &[u32], id: &[u32]) -> Text {
    let mut left = Vec::with_capacity(body.len());
    let mut at = 0;
    while at < body.len() {
        let named = !id.is_empty()
            && body
                .get(at..at + id.len())
                .is_some_and(|here| id.iter().zip(here).all(|(&p, &c)| same_letter(p, c)));
        if named {
            left.push(u32::from(' '));
            at += id.len();
        } else {
            left.push(body[at]);
            at += 1;
        }
    }
    let gap =
        |point: &u32| char::from_u32(*point).is_some_and(|c| c == '`' || c == '*' || is_space(c));
    let words: Vec<&[u32]> = left.split(gap).filter(|word| !word.is_empty()).collect();
    trimmed(&words.join(&u32::from(' '))).to_vec()
}

/// The form in which two statements are compared.
fn norm_text(body: &[u32], id: &[u32]) -> Text {
    trimmed(&cased(&display_text(body, id), pytext::lower)).to_vec()
}

/// `[A-Za-z0-9_-]`, which may not stand right before or after an id.
fn id_char(c: char) -> bool {
    c.is_ascii_alphanumeric() || matches!(c, '_' | '-')
}

fn run_of(chars: &[char], from: usize, wanted: impl Fn(char) -> bool) -> usize {
    from + chars[from..].iter().take_while(|&&c| wanted(c)).count()
}

/// Where the id that starts at `start` ends: `name-12` with any number of `-word` or `_word` parts,
/// or `AC-WORD-word`. `letter` and `word` are the classes `[A-Za-z]` and `[A-Za-z0-9]`, and `ends`
/// says whether an id may stop before a given position.
fn id_end(
    chars: &[char],
    start: usize,
    letter: fn(char) -> bool,
    word: fn(char) -> bool,
    ignore_case: bool,
    ends: impl Fn(usize) -> bool,
) -> Option<usize> {
    let at = |i: usize| chars.get(i).copied();
    if !at(start).is_some_and(letter) {
        return None;
    }
    let separator = |c: char| matches!(c, '-' | '_');
    let mut best = None;
    let mut i = start + 1;
    // Each separator that follows a part can be the one before the number.
    while let Some(c) = at(i) {
        if word(c) {
            i += 1;
            continue;
        }
        if !separator(c) {
            break;
        }
        let digits = run_of(chars, i + 1, is_decimal);
        best = (i + 2..=digits).rev().find(|&end| ends(end)).or(best);
        if !at(i + 1).is_some_and(word) {
            break;
        }
        i += 1;
    }
    if best.is_some() {
        return best;
    }
    let is = |i: usize, wanted: char| {
        at(i).is_some_and(|c| c == wanted || (ignore_case && c.eq_ignore_ascii_case(&wanted)))
    };
    if !(is(start, 'A') && is(start + 1, 'C') && is(start + 2, '-')) {
        return None;
    }
    let head = |c: char| c.is_ascii_uppercase() || c.is_ascii_digit();
    let mut end = run_of(chars, start + 3, if ignore_case { word } else { head });
    if end == start + 3 {
        return None;
    }
    let mut best = ends(end).then_some(end);
    while at(end) == Some('-') && at(end + 1).is_some_and(word) {
        end = run_of(chars, end + 1, word);
        best = ends(end).then_some(end).or(best);
    }
    best
}

/// The first id in a text, as `ID_RE.search` finds it.
fn find_id(chars: &[char]) -> Option<(usize, usize)> {
    let ends = |end: usize| !chars.get(end).is_some_and(|&c| id_char(c));
    (0..chars.len())
        .filter(|&start| start == 0 || !id_char(chars[start - 1]))
        .find_map(|start| {
            id_end(
                chars,
                start,
                |c| c.is_ascii_alphabetic(),
                |c| c.is_ascii_alphanumeric(),
                false,
                ends,
            )
            .map(|end| (start, end))
        })
}

/// The letters that `[A-Za-z]` matches under `re.IGNORECASE`.
fn any_letter(c: char) -> bool {
    c.is_ascii_alphabetic() || matches!(c, 'İ' | 'ı' | 'ſ' | '\u{212A}')
}

/// `(?i)\bdecision\s+(ID)\b\s*[:\-—]?\s*(.*)$`: the id's place, and where the statement starts.
fn decision_line(chars: &[char]) -> Option<(usize, usize, usize)> {
    let word = |i: usize| chars.get(i).is_some_and(|&c| is_word(c));
    let space = |i: usize| run_of(chars, i, is_space);
    (0..chars.len()).find_map(|from| {
        let keyword = chars.get(from..from + 8)?;
        let same = keyword
            .iter()
            .zip("decision".chars())
            .all(|(&found, wanted)| same_letter(u32::from(wanted), u32::from(found)));
        if !same || (from > 0 && word(from - 1)) {
            return None;
        }
        // Only now, so that a long run of spaces is walked once and not from each place in it.
        let start = space(from + 8);
        if start == from + 8 {
            return None;
        }
        let end = id_end(
            chars,
            start,
            any_letter,
            |c| any_letter(c) || c.is_ascii_digit(),
            true,
            |end| !word(end),
        )?;
        let mut rest = space(end);
        if matches!(chars.get(rest), Some(':' | '-' | '—')) {
            rest = space(rest + 1);
        }
        Some((start, end, rest))
    })
}

/// The body of a heading: `^\s{0,3}(#{1,6})\s+(.*?)\s*$`, with its level.
fn heading(chars: &[char]) -> Option<(usize, &[char])> {
    let hashes = run_of(chars, 0, is_space);
    let after = run_of(chars, hashes, |c| c == '#');
    let level = after - hashes;
    let start = run_of(chars, after, is_space);
    if hashes > 3 || !(1..=6).contains(&level) || start == after {
        return None;
    }
    let body = &chars[start..];
    let end = body
        .iter()
        .rposition(|&c| !is_space(c))
        .map_or(0, |last| last + 1);
    Some((level, &body[..end]))
}

/// Where the text of a list item starts, and its number if it has one:
/// `^\s*(?:[-*+]|\d+[.)])\s+(.*)$`
fn list_item(chars: &[char]) -> Option<(Option<&[char]>, &[char])> {
    let marker = run_of(chars, 0, is_space);
    let (number, after) = if matches!(chars.get(marker), Some('-' | '*' | '+')) {
        (None, marker + 1)
    } else {
        let digits = run_of(chars, marker, is_decimal);
        if digits == marker || !matches!(chars.get(digits), Some('.' | ')')) {
            return None;
        }
        (Some(&chars[marker..digits]), digits + 1)
    };
    let start = run_of(chars, after, is_space);
    (start > after).then(|| (number, &chars[start..]))
}

struct Entry {
    id: Text,
    text: Text,
    /// The source line, or the index in a JSON plan.
    line: usize,
}

fn entry(id: &[char], body: &[char], line: usize) -> Entry {
    let upper: Text = id.iter().map(|&c| u32::from(c)).collect();
    let id = cased(&upper, pytext::upper);
    let body: Text = body.iter().map(|&c| u32::from(c)).collect();
    Entry {
        text: display_text(&body, &id),
        id,
        line,
    }
}

/// The entries of a Markdown text that carry an id, and the numbered items of its decision lists.
fn extract(text: &str) -> Vec<Entry> {
    let mut entries = Vec::new();
    let (mut deciding, mut decision_level) = (false, 99);
    for (at, line) in pytext::lines(text).iter().enumerate() {
        let number = at + 1;
        let chars: Vec<char> = line.chars().collect();
        if let Some((level, body)) = heading(&chars) {
            let title: String = body.iter().collect();
            if title.to_lowercase().contains("decision") {
                (deciding, decision_level) = (true, level);
            } else if level <= decision_level {
                deciding = false;
            }
            if let Some((start, end)) = find_id(body) {
                entries.push(entry(&body[start..end], body, number));
            }
        } else if let Some((ordinal, body)) = list_item(&chars) {
            if let Some((start, end)) = find_id(&body[..body.len().min(80)]) {
                entries.push(entry(&body[start..end], body, number));
            } else if let Some(ordinal) = ordinal.filter(|_| deciding) {
                let id: Vec<char> = "D-".chars().chain(ordinal.iter().copied()).collect();
                entries.push(entry(&id, body, number));
            }
        } else if let Some((start, end, rest)) = decision_line(&chars) {
            entries.push(entry(&chars[start..end], &chars[rest..], number));
        }
    }
    entries
}

fn json_entries(data: &Loaded) -> Result<Vec<Entry>, Stop> {
    let items = match data {
        Loaded::Object(object) => JSON_LIST_KEYS
            .iter()
            .find_map(|key| match object.get(&points(key)) {
                Some(Loaded::Array(items)) => Some(items),
                _ => None,
            })
            .ok_or_else(|| unusable("plan JSON object holds no list of entries"))?,
        Loaded::Array(items) => items,
        _ => {
            return Err(unusable(
                "plan JSON must be a list of entries or an object holding one",
            ));
        }
    };
    if items.is_empty() {
        return Err(unusable("plan JSON has no entries"));
    }
    let filled = |value: Option<&Loaded>| match value {
        Some(Loaded::Str(text)) if !strip_points(text).is_empty() => Some(text.clone()),
        _ => None,
    };
    items
        .iter()
        .enumerate()
        .map(|(index, item)| {
            let Loaded::Object(item) = item else {
                return Err(unusable(format!("items[{index}] is not an object")));
            };
            let id = filled(item.get(&points("id")))
                .ok_or_else(|| unusable(format!("items[{index}] has no id")))?;
            let text = JSON_TEXT_KEYS
                .iter()
                .find_map(|key| filled(item.get(&points(key))))
                .ok_or_else(|| unusable(format!("items[{index}] has no text")))?;
            let id = cased(strip_points(&id), pytext::upper);
            Ok(Entry {
                text: display_text(&text, &id),
                id,
                line: index,
            })
        })
        .collect()
}

/// A plan entry with the place it came from.
struct Planned {
    id: Text,
    text: Text,
    place: Text,
}

fn load_plan(path: &Path) -> Result<Vec<Planned>, Stop> {
    let data =
        fs::read(path).map_err(|error| unusable(format!("cannot read the plan: {error}")))?;
    let text = std::str::from_utf8(&data).map_err(|_| unusable("the plan is not UTF-8"))?;
    let json = extension(name(path)) == points(".json")
        || matches!(
            text.trim_start_matches(is_space).chars().next(),
            None | Some('[' | '{')
        );
    let (entries, mark) = if json {
        let data = match pyjson::loads(&points(text)) {
            Ok(data) => data,
            Err(LoadError::Malformed { .. }) => return Err(unusable("malformed JSON plan")),
            Err(LoadError::TooDeep) => {
                return Err(Stop::Failed("the JSON is nested too deeply".to_owned()));
            }
        };
        (json_entries(&data)?, ":items[")
    } else {
        let entries = extract(text);
        if entries.is_empty() {
            return Err(unusable("no plan entries found"));
        }
        (entries, ":")
    };
    let source = pytext::decode(path.as_os_str().as_bytes());
    Ok(entries
        .into_iter()
        .map(|entry| {
            let mut place = source.clone();
            place.extend(points(mark));
            place.extend(points(&entry.line.to_string()));
            if json {
                place.push(u32::from(']'));
            }
            Planned {
                id: entry.id,
                text: entry.text,
                place,
            }
        })
        .collect())
}

fn cannot_see(path: PathBuf) -> Stop {
    unusable(format!("cannot read {}", path.display()))
}

/// The STATE.md and CONTEXT.md files under `root` in the order that decides which one wins, each as
/// its path under `root` and its full path.
fn decision_sources(root: &Path) -> Result<Vec<(Vec<u8>, PathBuf)>, Stop> {
    let mut candidates: Vec<Vec<u8>> = [
        "STATE.md",
        "CONTEXT.md",
        ".planning/STATE.md",
        ".planning/CONTEXT.md",
    ]
    .map(|path| path.as_bytes().to_vec())
    .to_vec();
    let phases = join(root, b".planning/phases");
    if is_dir(&phases).map_err(cannot_see)? {
        let names = match sorted_names(&phases) {
            Ok(names) => names,
            Err(error) if error.kind() == ErrorKind::PermissionDenied => Vec::new(),
            Err(_) => return Err(cannot_see(phases)),
        };
        for file in ["CONTEXT.md", "STATE.md"] {
            for (_, phase) in &names {
                let folder = join(&phases, phase);
                if !is_dir(&folder).map_err(cannot_see)? {
                    continue;
                }
                // As `glob`, which passes over a folder that it may not look into.
                match stat(&join(&folder, file.as_bytes())) {
                    Ok(Some(_)) => {
                        let path = [b".planning/phases/", &phase[..], b"/", file.as_bytes()];
                        candidates.push(path.concat());
                    }
                    Ok(None) => {}
                    Err((_, error)) if error.kind() == ErrorKind::PermissionDenied => {}
                    Err((path, _)) => return Err(cannot_see(path)),
                }
            }
        }
    }
    let mut seen = HashSet::new();
    let mut sources = Vec::new();
    for relative in candidates {
        let path = join(root, &relative);
        if !is_file(&path).map_err(cannot_see)? {
            continue;
        }
        if seen.insert(resolve(&path).unwrap_or_else(|unresolved| unresolved)) {
            sources.push((relative, path));
        }
    }
    Ok(sources)
}

struct Decision {
    text: Text,
    norm: Text,
    place: Text,
}

fn load_decisions(root: &Path) -> Result<BTreeMap<Text, Decision>, Stop> {
    let sources = decision_sources(root)?;
    if sources.is_empty() {
        return Err(unusable("no STATE.md/CONTEXT.md decision source found"));
    }
    let mut decisions = BTreeMap::new();
    for (relative, path) in sources {
        let text = pyread::read_text(&path).map_err(|said| {
            let said: String = said
                .iter()
                .filter_map(|&point| char::from_u32(point))
                .collect();
            unusable(said)
        })?;
        for entry in extract(&text) {
            decisions.entry(entry.id).or_insert_with_key(|id| {
                let mut place = pytext::decode(&relative);
                place.extend(points(&format!(":{}", entry.line)));
                Decision {
                    norm: norm_text(&entry.text, id),
                    text: entry.text,
                    place,
                }
            });
        }
    }
    if decisions.is_empty() {
        return Err(unusable("the decision sources yield no decision ids"));
    }
    Ok(decisions)
}

/// Ordered as the report lists them.
#[derive(PartialEq, Eq, PartialOrd, Ord)]
struct Conflict {
    id: Text,
    plan_ref: Text,
    decision_ref: Text,
    detail: Text,
}

fn check(plan: &[Planned], decisions: &BTreeMap<Text, Decision>) -> (Vec<Conflict>, Vec<Text>) {
    let mut conflicts = Vec::new();
    let mut conflicted = HashSet::new();
    let mut accepted = BTreeSet::new();
    let mut seen: BTreeMap<&Text, (Text, &Text)> = BTreeMap::new();
    for entry in plan {
        let norm = norm_text(&entry.text, &entry.id);
        let first = seen.get(&entry.id);
        let is_first = first.is_none();
        if let Some(&(_, place)) = first.filter(|(before, _)| *before != norm) {
            let mut detail = points("duplicate plan entry ");
            detail.extend(&entry.id);
            detail.extend(points(" with differing text (first occurrence at "));
            detail.extend(place);
            detail.push(u32::from(')'));
            conflicts.push(Conflict {
                id: entry.id.clone(),
                plan_ref: entry.place.clone(),
                decision_ref: place.clone(),
                detail,
            });
            conflicted.insert(&entry.id);
            continue;
        }
        let decision = decisions.get(&entry.id);
        let differs = decision.filter(|decision| decision.norm != norm);
        if is_first {
            seen.insert(&entry.id, (norm, &entry.place));
        }
        if let Some(decision) = differs {
            let mut detail = points("plan entry ");
            detail.extend(&entry.id);
            detail.extend(points(" differs from locked decision: plan="));
            pyread::quote(&entry.text, &mut detail);
            detail.extend(points(" decision="));
            pyread::quote(&decision.text, &mut detail);
            conflicts.push(Conflict {
                id: entry.id.clone(),
                plan_ref: entry.place.clone(),
                decision_ref: decision.place.clone(),
                detail,
            });
            conflicted.insert(&entry.id);
        } else {
            accepted.insert(&entry.id);
        }
    }
    conflicts.sort();
    let accepted = accepted
        .into_iter()
        .filter(|id| !conflicted.contains(id))
        .cloned()
        .collect();
    (conflicts, accepted)
}

/// The report, and whether it lists a conflict.
fn report(plan: &[u8], root: &[u8]) -> Result<(Value, bool), Stop> {
    let (plan, root) = (pure(plan), pure(root));
    if !is_file(&plan).map_err(cannot_see)? {
        return Err(unusable("the plan file does not exist or is not a file"));
    }
    if !is_dir(&root).map_err(cannot_see)? {
        return Err(unusable("the root does not exist or is not a directory"));
    }
    let plan = load_plan(&plan)?;
    let decisions = load_decisions(&root)?;
    let (conflicts, accepted) = check(&plan, &decisions);
    let found = !conflicts.is_empty();
    let conflicts = conflicts
        .into_iter()
        .map(|conflict| {
            Value::object([
                ("id", Value::Str(conflict.id)),
                ("plan_ref", Value::Str(conflict.plan_ref)),
                ("decision_ref", Value::Str(conflict.decision_ref)),
                ("detail", Value::Str(conflict.detail)),
            ])
        })
        .collect();
    let value = Value::object([
        (
            "accepted",
            Value::Array(accepted.into_iter().map(Value::Str).collect()),
        ),
        ("conflicts", Value::Array(conflicts)),
    ]);
    Ok((value, found))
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
    let found = last("--plan")
        .filter(|plan| !plan.is_empty())
        .ok_or_else(|| unusable("--plan is required"))
        .and_then(|plan| report(plan, last("--root").unwrap_or(b".")));
    let (message, code) = match found {
        Ok((value, conflicts)) => {
            let printed = args::print(&pyjson::dumps(&value));
            return if printed == ExitCode::SUCCESS && conflicts {
                ExitCode::from(args::FAILED)
            } else {
                printed
            };
        }
        Err(Stop::Unusable(message)) => (message, args::USAGE),
        Err(Stop::Failed(message)) => (message, args::FAILED),
    };
    args::warn(&format!(
        "{COMMAND}: error: {}",
        args::printable(message.as_bytes())
    ));
    ExitCode::from(code)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn id_in(text: &str) -> Option<String> {
        let chars: Vec<char> = text.chars().collect();
        find_id(&chars).map(|(start, end)| chars[start..end].iter().collect())
    }

    #[test]
    fn ids_as_the_pattern_finds_them() {
        for (text, id) in [
            ("see DEC-12: x", Some("DEC-12")),
            ("a_b-c_3.", Some("a_b-c_3")),
            ("A-1-x", None),
            ("AC-X-ab rest", Some("AC-X-ab")),
            ("AC-1-b", Some("AC-1-b")),
            ("A--1", None),
            ("A-1x", None),
            ("-A-1", None),
            ("A-1\u{663}x", Some("A-1")),
            ("x.DEC-1-2", Some("DEC-1-2")),
        ] {
            assert_eq!(id_in(text).as_deref(), id, "{text:?}");
        }
    }

    #[test]
    fn decision_lines_and_text() {
        let line: Vec<char> = "the DECISION  AC-a-b — keep".chars().collect();
        let (start, end, rest) = decision_line(&line).expect("a decision");
        assert_eq!(line[start..end].iter().collect::<String>(), "AC-a-b");
        assert_eq!(line[rest..].iter().collect::<String>(), "keep");
        let shown = display_text(&points("**dec-1** — Use `uv`. |"), &points("DEC-1"));
        assert_eq!(shown, points("Use uv"));
    }
}
