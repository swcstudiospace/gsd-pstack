//! `handoff-packet`, ported from `omp-plugin/scripts/handoff_packet.py`: the goal, the work done and
//! left, the decisions and the blockers that `STATE.md` and the phase folders name. It only reads.

use std::collections::BTreeSet;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::sync::LazyLock;

use regex::Regex;

use crate::argparse::{Argument, Parser, Stop, Takes};
use crate::args;
use crate::files;
use crate::pyint::{self, Number};
use crate::pyjson::{self, Value};
use crate::pyread;
use crate::pytext::{self, space};
use crate::roadmap;

const COMMAND: &str = "gsd handoff-packet";

const HELP: &str =
    "usage: gsd handoff-packet [REPO | --root DIR | --repo DIR] [--phase N] [--json] [--dry-run]

Prints the handoff packet that STATE.md and the phase folders give.
Exit codes: 0 complete packet, 1 something is missing, 2 usage error.";

static PARSER: Parser = Parser {
    abbreviates: false,
    arguments: &[
        Argument::positional("path", Takes::Optional),
        Argument::option("--root"),
        Argument::option("--repo"),
        Argument::option("--phase").typed(|value| pyint::parse(value).is_some()),
        Argument::flag("--json"),
        Argument::flag("--dry-run"),
        Argument::flag("--self-test"),
    ],
    exclusive: &["path", "--root", "--repo"],
    one_required: false,
    commands: &[],
};

static HEADING: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(concat!("^#{1,6}", space!(), "+(.*)$")).expect("the pattern is fixed")
});

static CHECKBOX: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(concat!(r"^\[[ xX]\]", space!(), "+")).expect("the pattern is fixed")
});

/// A string as Python holds it.
type Text = Vec<u32>;

/// The sections that hold lists, in the order of [`Sections::lists`].
const LISTS: [&str; 4] = ["completed", "remaining", "decisions", "blockers"];
const BLOCKERS: usize = 3;

/// The section a heading feeds.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Section {
    Goal,
    List(usize),
}

/// What one markdown file, or all of them, holds.
#[derive(Default)]
struct Sections {
    goal: Vec<String>,
    lists: [Vec<String>; 4],
}

/// How the script ends without a packet, with what it says.
enum Failed {
    Unusable(String),
    /// A traceback and exit code 1.
    Broken(String),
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
    let phase = match given.last("--phase").and_then(pyint::parse) {
        Some((negative, number)) if negative || number.1 == "0" => {
            return args::usage_error(COMMAND, "must be a positive integer", b"--phase");
        }
        phase => phase.map(|(_, number)| number),
    };
    let chosen = ["path", "--root", "--repo"]
        .into_iter()
        .filter_map(|name| given.last(name))
        .find(|value| !value.is_empty())
        .unwrap_or(b".");
    match packet(&files::pure(chosen), phase.as_ref()) {
        Ok((packet, complete)) => {
            let printed = args::print(&pyjson::dumps(&packet));
            if printed != ExitCode::SUCCESS || !complete {
                ExitCode::from(args::FAILED)
            } else {
                ExitCode::SUCCESS
            }
        }
        Err(failed) => {
            let (why, code) = match failed {
                Failed::Unusable(why) => (why, args::USAGE),
                Failed::Broken(why) => (why, args::FAILED),
            };
            args::warn(&format!("{COMMAND}: error: {why}"));
            ExitCode::from(code)
        }
    }
}

fn shown(path: &Path) -> String {
    args::printable(path.as_os_str().as_encoded_bytes())
}

fn broken(path: PathBuf) -> Failed {
    Failed::Broken(format!("{} can't be looked at", shown(&path)))
}

fn points(text: &str) -> Text {
    text.chars().map(u32::from).collect()
}

/// The path from the root, both with their links followed, or the path as it is where it leads outside.
fn relative(path: &Path, root: &Path) -> Text {
    let from_root = files::resolve(path).ok().zip(files::resolve(root).ok());
    let inside = from_root
        .as_ref()
        .and_then(|(path, root)| path.strip_prefix(root).ok());
    let written = match inside {
        Some(inside) if inside.as_os_str().is_empty() => Path::new("."),
        Some(inside) => inside,
        None => path,
    };
    pytext::decode(written.as_os_str().as_encoded_bytes())
}

/// `unreadable artifact: PATH (WHY)`
fn unreadable(relative: &[u32], why: &[u32]) -> Text {
    let mut said = points("unreadable artifact: ");
    said.extend_from_slice(relative);
    said.extend(points(" ("));
    said.extend_from_slice(why);
    said.push(u32::from(')'));
    said
}

/// The numbered folders under `phases`, in phase order, or only those of one phase.
fn phase_folders(phases: &Path, phase: Option<&Number>) -> Result<Vec<PathBuf>, Failed> {
    if !files::is_dir(phases).map_err(broken)? {
        return Ok(Vec::new());
    }
    let Ok(entries) = files::sorted_names(phases) else {
        return Ok(Vec::new());
    };
    let mut numbered = Vec::new();
    for (points, name) in entries {
        let folder = files::join(phases, &name);
        if !files::is_dir(&folder).map_err(broken)? {
            continue;
        }
        if let Some(digits) = roadmap::directory_digits(&points) {
            let number = pyint::number(&digits)
                .ok_or_else(|| Failed::Broken("a phase number has too many digits".to_owned()))?;
            numbered.push((number, points, folder));
        }
    }
    numbered.sort();
    Ok(numbered
        .into_iter()
        .filter(|(number, _, _)| phase.is_none_or(|phase| number == phase))
        .map(|(_, _, folder)| folder)
        .collect())
}

/// Whether `Path.suffix` of a name is `.md` in either case. `.md` alone has no suffix.
fn is_markdown(name: &[u8]) -> bool {
    name.iter()
        .rposition(|&byte| byte == b'.')
        .is_some_and(|dot| dot > 0 && name[dot..].eq_ignore_ascii_case(b".md"))
}

fn classify(heading: &str) -> Option<Section> {
    let heading = pytext::lower(pytext::strip(heading));
    let has = |word: &str| heading.contains(word);
    if has("goal") || has("objective") {
        Some(Section::Goal)
    } else if has("decision") {
        Some(Section::List(2))
    } else if has("blocker") || has("blocked") {
        Some(Section::List(BLOCKERS))
    } else if has("remaining") || has("next") || has("todo") || has("to do") {
        Some(Section::List(1))
    } else if has("complet") {
        Some(Section::List(0))
    } else {
        None
    }
}

/// The title of a heading line: `^#{1,6}\s+(.*?)\s*#*\s*$` of a line that is already stripped.
fn title(line: &str) -> Option<&str> {
    let rest = HEADING.captures(line)?.get(1)?.as_str();
    Some(pytext::strip(rest.trim_end_matches('#')))
}

/// What follows a list marker and its space: `^(?:[-*+]\s+|\d+[.)]\s+)(.*)$`.
fn bulleted(line: &str) -> Option<&str> {
    let marked = match line.strip_prefix(['-', '*', '+']) {
        Some(rest) => rest,
        None => {
            let rest = line.trim_start_matches(pytext::is_decimal);
            if rest.len() == line.len() {
                return None;
            }
            rest.strip_prefix(['.', ')'])?
        }
    };
    let text = marked.trim_start_matches(pytext::is_space);
    (text.len() < marked.len()).then_some(text)
}

/// The item a line of a section gives, if it gives one.
fn item(line: &str) -> Option<String> {
    let line = pytext::strip(line);
    if line.is_empty() || line.starts_with(['|', '#']) {
        return None;
    }
    let text = bulleted(line).map_or(line, pytext::strip);
    let text = CHECKBOX.replace(text, "");
    let text = pytext::strip(&text);
    (!text.is_empty()).then(|| text.to_owned())
}

fn sections(text: &str) -> Sections {
    let mut held = Sections::default();
    let mut current = None;
    for line in pytext::lines(text) {
        if let Some(title) = title(pytext::strip(line)) {
            current = classify(title);
            continue;
        }
        let Some(section) = current else {
            continue;
        };
        if let Some(item) = item(line) {
            match section {
                Section::Goal => held.goal.push(item),
                Section::List(at) => held.lists[at].push(item),
            }
        }
    }
    held
}

/// The packet, and whether nothing is missing from it.
fn packet(root: &Path, phase: Option<&Number>) -> Result<(Value, bool), Failed> {
    if !files::is_dir(root).map_err(broken)? {
        return Err(Failed::Unusable(format!(
            "root '{}' does not exist or is not a readable directory",
            shown(root)
        )));
    }
    let planning = if files::name(root) == b".planning" {
        root.to_path_buf()
    } else {
        files::join(root, b".planning")
    };
    let mut sources = Vec::new();
    let mut structural: Vec<Text> = Vec::new();

    let state = files::join(&planning, b"STATE.md");
    if files::is_file(&state).map_err(broken)? {
        sources.push(state);
    }
    let folders = phase_folders(&files::join(&planning, b"phases"), phase)?;
    if let Some((_, digits)) = phase
        && folders.is_empty()
    {
        structural.push(points(&format!("missing phase directory: phase {digits}")));
    }
    for folder in folders {
        let names = match files::sorted_names(&folder) {
            Ok(names) => names,
            Err(error) => {
                structural.push(unreadable(
                    &relative(&folder, root),
                    &pyread::os_error(&error, &folder),
                ));
                continue;
            }
        };
        for (_, name) in names {
            let file = files::join(&folder, &name);
            if files::is_file(&file).map_err(broken)? && is_markdown(&name) {
                sources.push(file);
            }
        }
    }

    let mut goal = String::new();
    let mut lists: [Vec<String>; 4] = Default::default();
    let mut seen: [BTreeSet<String>; 4] = Default::default();
    let mut artifacts: Vec<Text> = Vec::new();
    for source in sources {
        let relative = relative(&source, root);
        let text = match pyread::read_text(&source) {
            Ok(text) => text,
            Err(why) => {
                structural.push(unreadable(&relative, &why));
                continue;
            }
        };
        artifacts.push(relative);
        let found = sections(&text);
        if goal.is_empty() {
            goal = found.goal.join(" ");
        }
        for (at, items) in found.lists.into_iter().enumerate() {
            for item in items {
                if seen[at].insert(item.clone()) {
                    lists[at].push(item);
                }
            }
        }
    }

    let mut missing = Vec::new();
    if goal.is_empty() {
        missing.push("goal");
    }
    for (at, name) in LISTS.iter().enumerate().take(BLOCKERS) {
        if lists[at].is_empty() {
            missing.push(name);
        }
    }
    if artifacts.is_empty() {
        missing.push("artifacts");
    }
    let complete = structural.is_empty() && missing.is_empty();

    let [completed, remaining, decisions, blockers] = lists.map(|list| {
        list.iter()
            .map(|item| Value::text(item))
            .collect::<Vec<_>>()
    });
    let blockers = blockers
        .into_iter()
        .chain(structural.into_iter().map(Value::Str))
        .chain(
            missing
                .into_iter()
                .map(|name| Value::text(&format!("missing section: {name}"))),
        )
        .collect();
    let packet = Value::object([
        ("goal", Value::text(&goal)),
        ("completed", Value::Array(completed)),
        ("remaining", Value::Array(remaining)),
        ("decisions", Value::Array(decisions)),
        (
            "artifacts",
            Value::Array(artifacts.into_iter().map(Value::Str).collect()),
        ),
        ("blockers", Value::Array(blockers)),
    ]);
    Ok((packet, complete))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn headings_and_items_as_the_patterns_read_them() {
        for (line, read) in [
            ("# Goal", Some("Goal")),
            ("## Goal ##", Some("Goal")),
            ("### C# ###", Some("C#")),
            ("### C#", Some("C")),
            ("# ##", Some("")),
            ("#Goal", None),
            ("####### Goal", None),
            ("#", None),
        ] {
            assert_eq!(title(line), read, "{line}");
        }
        for (line, read) in [
            ("- a", Some("a")),
            ("  12)  [x] done", Some("done")),
            ("[ ] plain", Some("plain")),
            ("[x]", Some("[x]")),
            ("-", Some("-")),
            ("-a", Some("-a")),
            ("| row |", None),
            ("", None),
        ] {
            assert_eq!(item(line).as_deref(), read, "{line}");
        }
    }

    #[test]
    fn a_heading_names_its_section() {
        for (heading, section) in [
            ("Goals", Some(Section::Goal)),
            ("Next decision", Some(Section::List(2))),
            ("BLOCKED on next", Some(Section::List(BLOCKERS))),
            ("To Do", Some(Section::List(1))),
            ("Completion", Some(Section::List(0))),
            ("Notes", None),
        ] {
            assert_eq!(classify(heading), section, "{heading}");
        }
    }
}
