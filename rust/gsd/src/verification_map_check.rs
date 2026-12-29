//! `verification-map-check`: the port of `omp-plugin/scripts/verification_map_check.py`. It says of
//! each `SKILL.md` in a tree whether it has a trigger, an evidence rule and a done check. It only
//! reads.

use std::fs;
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use crate::args;
use crate::files::{self, pure};
use crate::pyjson::{self, Value};
use crate::pytext::{self, is_space, strip, universal_newlines};

const COMMAND: &str = "gsd verification-map-check";

const SPEC: args::Spec = args::Spec {
    values: &["--root"],
    flags: &[],
    python_only: &["--self-test"],
    operand: None,
};

const HELP: &str = "usage: gsd verification-map-check [-h] --root DIR

Read-only check that every skill in a tree has a trigger, an evidence rule and a
done check; prints JSON to stdout.

  --root DIR  skills tree to scan

Exit codes: 0 = every entry complete, 1 = gaps listed, 2 = usage error or
malformed input (no SKILL.md entries under --root).";

const TRIGGER_PHRASES: [&str; 6] = [
    "trigger",
    "when to use",
    "use when",
    "use for",
    "when to reach for",
    "reach for it",
];
const EVIDENCE_PHRASES: [&str; 7] = [
    "evidence rule",
    "capture evidence",
    "capture the evidence",
    "proof standard",
    "proof standards",
    "what to capture",
    "observable end state",
];
const DONE_PHRASES: [&str; 10] = [
    "done check",
    "done-check",
    "definition of done",
    "done when",
    "end state proves",
    "observable end state",
    "exit criteria",
    "completion check",
    "proves it works",
    "end state that proves",
];
const DONE_HEADING_WORDS: [&str; 4] = ["done", "completion", "prove", "proof"];

/// Why there is no report.
enum Stop {
    /// Exit 2, as the script's usage errors.
    Unusable(String),
    /// Exit 1, where the script ends in a traceback.
    Failed(String),
}

/// The rest of `text` if it starts with `word` in any case, as `re.IGNORECASE` reads it.
fn after<'a>(text: &'a str, word: &str) -> Option<&'a str> {
    let mut rest = text.chars();
    for wanted in word.chars() {
        let found = rest.next()?;
        let same = found.eq_ignore_ascii_case(&wanted)
            || matches!((wanted, found), ('i', 'İ' | 'ı') | ('s', 'ſ'));
        if !same {
            return None;
        }
    }
    Some(rest.as_str())
}

/// Whether the front matter gives a `description` with something in it.
fn has_description(text: &str) -> bool {
    let lines = pytext::lines(text);
    let Some((first, rest)) = lines.split_first() else {
        return false;
    };
    if strip(first) != "---" {
        return false;
    }
    for line in rest {
        if strip(line) == "---" {
            return false;
        }
        let value = after(line.trim_start_matches(is_space), "description")
            .and_then(|rest| rest.trim_start_matches(is_space).strip_prefix(':'));
        if let Some(value) = value {
            // The first such line decides.
            return !strip(value).trim_matches(['\'', '"']).is_empty();
        }
    }
    false
}

/// The text of each match of the script's heading pattern. Its `\s+` crosses lines, so the heading of
/// a bare `#` is the next line that holds something.
fn headings(text: &str) -> Vec<&str> {
    let mut found = Vec::new();
    // Always the start of a line.
    let mut at = 0;
    loop {
        let line = &text[at..];
        let marked = line.trim_start_matches('#');
        let hashes = line.len() - marked.len();
        let mut end = at;
        if (1..=6).contains(&hashes) && marked.starts_with(is_space) {
            let title = marked.trim_start_matches(is_space);
            let length = title.find('\n').unwrap_or(title.len());
            found.push(&title[..length]);
            end = text.len() - title.len() + length;
        }
        match text[end..].find('\n') {
            Some(next) => at = end + next + 1,
            None => return found,
        }
    }
}

/// The script's label pattern: a line that starts, after white space and perhaps `**`, with
/// `evidence`, then perhaps `**`, then `:` or `-`. White space may hold line ends.
fn has_evidence_label(text: &str) -> bool {
    text.char_indices().any(|(at, _)| {
        let Some(rest) = after(&text[at..], "evidence") else {
            return false;
        };
        let rest = rest.trim_start_matches(is_space);
        let rest = rest.strip_prefix("**").unwrap_or(rest);
        if !rest.trim_start_matches(is_space).starts_with([':', '-']) {
            return false;
        }
        let before = &text[..at];
        let before = before.strip_suffix("**").unwrap_or(before);
        let lead = before.trim_end_matches(is_space);
        lead.is_empty() || before[lead.len()..].contains('\n')
    })
}

fn holds(text: &str, phrases: &[&str]) -> bool {
    phrases.iter().any(|phrase| text.contains(phrase))
}

struct Entry {
    skill: Vec<u32>,
    trigger: bool,
    evidence: bool,
    done: bool,
}

impl Entry {
    fn read(skill: Vec<u32>, text: &str) -> Self {
        let lower = text.to_lowercase();
        let headings: Vec<String> = headings(text).iter().map(|h| h.to_lowercase()).collect();
        let headed = |words: &[&str]| headings.iter().any(|heading| holds(heading, words));
        Self {
            skill,
            trigger: has_description(text) || holds(&lower, &TRIGGER_PHRASES),
            evidence: has_evidence_label(text)
                || headed(&["evidence"])
                || holds(&lower, &EVIDENCE_PHRASES),
            done: holds(&lower, &DONE_PHRASES) || headed(&DONE_HEADING_WORDS),
        }
    }

    fn missing(&self) -> Vec<&'static str> {
        [
            ("trigger", self.trigger),
            ("evidence_rule", self.evidence),
            ("done_check", self.done),
        ]
        .into_iter()
        .filter_map(|(name, present)| (!present).then_some(name))
        .collect()
    }
}

fn cannot(path: PathBuf) -> Stop {
    let shown = args::printable(path.as_os_str().as_bytes());
    Stop::Failed(format!("cannot look at {shown}"))
}

/// The `SKILL.md` files of the tree, in the order of their paths as Python's strings.
fn skill_files(root: &Path) -> Result<Vec<PathBuf>, Stop> {
    let mut found = Vec::new();
    for relative in files::walk(root).map_err(cannot)? {
        if !files::is_file(&root.join(&relative)).map_err(cannot)? {
            continue;
        }
        let name = files::name(&relative);
        if String::from_utf8_lossy(name).to_lowercase() == "skill.md" {
            found.push(relative);
        }
    }
    found.sort_by_cached_key(|relative| pytext::decode(relative.as_os_str().as_bytes()));
    Ok(found)
}

/// A file that can't be read, or isn't UTF-8, is empty.
fn read(path: &Path) -> String {
    fs::read(path)
        .ok()
        .and_then(|data| String::from_utf8(data).ok())
        .map(|text| universal_newlines(&text))
        .unwrap_or_default()
}

fn check(root: &Path) -> Result<Vec<Entry>, Stop> {
    let mut entries = Vec::new();
    for relative in skill_files(root)? {
        let directory = files::parent(&relative);
        let skill = if directory == Path::new(".") {
            files::name(root)
        } else {
            directory.as_os_str().as_bytes()
        };
        let skill = pytext::decode(skill);
        entries.push(Entry::read(skill, &read(&root.join(&relative))));
    }
    // Stable, so two files of one directory stay in the order of their names.
    entries.sort_by(|one, other| one.skill.cmp(&other.skill));
    Ok(entries)
}

fn value(entries: &[Entry]) -> Value {
    let text = |value: &str| Value::Str(value.chars().map(u32::from).collect());
    let mut listed = Vec::new();
    let mut gaps = Vec::new();
    for entry in entries {
        listed.push(Value::object([
            ("has_done_check", Value::Bool(entry.done)),
            ("has_evidence_rule", Value::Bool(entry.evidence)),
            ("has_trigger", Value::Bool(entry.trigger)),
            ("skill", Value::Str(entry.skill.clone())),
        ]));
        let missing = entry.missing();
        if !missing.is_empty() {
            gaps.push(Value::object([
                (
                    "missing",
                    Value::Array(missing.into_iter().map(text).collect()),
                ),
                ("skill", Value::Str(entry.skill.clone())),
            ]));
        }
    }
    Value::object([
        ("entries", Value::Array(listed)),
        ("gaps", Value::Array(gaps)),
    ])
}

fn report(root: Option<&[u8]>) -> Result<Vec<Entry>, Stop> {
    let given = root
        .filter(|given| !given.is_empty())
        .ok_or_else(|| Stop::Unusable("--root is required".to_owned()))?;
    let root = pure(given);
    let shown = args::printable(root.as_os_str().as_bytes());
    if !files::is_dir(&root).map_err(cannot)? {
        return Err(Stop::Unusable(format!(
            "root '{shown}' does not exist or is not a directory"
        )));
    }
    let entries = check(&root)?;
    if entries.is_empty() {
        return Err(Stop::Unusable(format!(
            "no SKILL.md entries found under root '{shown}'"
        )));
    }
    Ok(entries)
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
        Ok(entries) => {
            let printed = args::print(&pyjson::dumps(&value(&entries)));
            let complete = entries.iter().all(|entry| entry.missing().is_empty());
            return if printed == ExitCode::SUCCESS && !complete {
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
    fn headings_cross_bare_marks() {
        assert_eq!(headings("# A\n##B\n####### C\n## D"), ["A", "D"]);
        assert_eq!(headings("#\n\n## Done\n# E"), ["## Done", "E"]);
        assert_eq!(headings("x # F\n#\n"), [""]);
    }

    #[test]
    fn labels_start_a_line() {
        for text in [
            "evidence:",
            "a\n  **Evidence** - x",
            "a\n**\n\nEVİDENCE\n\n:",
        ] {
            assert!(has_evidence_label(text), "{text:?}");
        }
        for text in [
            "the evidence: x",
            "***evidence:",
            "a **evidence**:",
            "evidence.",
        ] {
            assert!(!has_evidence_label(text), "{text:?}");
        }
    }

    #[test]
    fn the_first_description_decides() {
        assert!(has_description("---\n DESCRIPTION : 'x'\n---"));
        assert!(!has_description("---\ndescription: ''\ndescription: x\n"));
        assert!(!has_description("---\n---\ndescription: x"));
        assert!(!has_description("\n---\ndescription: x"));
    }
}
