//! `planning-health`: the port of the read-only check in `omp-plugin/scripts/planning_health.py`. It
//! reports where ROADMAP.md, the phase directories and STATE.md of a `.planning` tree disagree.
//! Writing the consolidation map stays with the script.

use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::fs;
use std::io;
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use crate::args;
use crate::files::{is_dir, is_file, join, name, parent, pure, resolve, sorted_names, stat};
use crate::pyint::{self, Number};
use crate::pyjson::{self, Loaded, Value};
use crate::pyread;
use crate::pytext::{self, is_decimal, is_space, is_word};

const COMMAND: &str = "gsd planning-health";

const SPEC: args::Spec = args::Spec {
    values: &["--root", "--repo", "--planning"],
    flags: &[],
    python_only: &["--write-consolidation-map", "--self-test"],
    operand: Some("path"),
};

const HELP: &str =
    "usage: gsd planning-health [-h] [--root DIR] [--repo DIR] [--planning DIR] [path]

Read-only health check for a .planning/ tree; prints JSON {root, issues, summary}
to stdout.

  path            repo root (or a .planning directory itself)
  --root DIR      repo root containing .planning/ (default: cwd)
  --repo DIR      alias for --root
  --planning DIR  explicit planning directory itself, any basename

Exit codes: 0 = no issues, 1 = issues found, 2 = usage error or unreadable
explicit input path.";

/// Python's `str`, which may hold surrogates from file names.
type Text = Vec<u32>;

/// Why there is no report.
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

fn decoded(path: &Path) -> Text {
    pytext::decode(path.as_os_str().as_bytes())
}

/// Texts put together, as an f-string does.
fn glued<const N: usize>(parts: [&[u32]; N]) -> Text {
    parts.concat()
}

/// `OSError.strerror`
fn reason(error: &io::Error) -> Text {
    let said = error.to_string();
    points(said.split(" (os error ").next().unwrap_or_default())
}

fn after_space(text: &str) -> &str {
    text.trim_start_matches(is_space)
}

/// What follows `\s+`, or nothing where no space leads.
fn spaced(text: &str) -> Option<&str> {
    Some(after_space(text)).filter(|rest| rest.len() < text.len())
}

/// The digits of `Phase\s+(\d+)\b` at the start of the text.
fn after_phase(text: &str) -> Option<&str> {
    let text = spaced(text.strip_prefix("Phase")?)?;
    let end = text.find(|c| !is_decimal(c)).unwrap_or(text.len());
    let (digits, rest) = text.split_at(end);
    (!digits.is_empty() && !rest.chars().next().is_some_and(is_word)).then_some(digits)
}

/// The digits of the phase that a roadmap heading or list line names.
fn named_phase(line: &str) -> Option<&str> {
    let text = after_space(line);
    let indent = line[..line.len() - text.len()].chars().count();
    let level = text.len() - text.trim_start_matches('#').len();
    if (1..=6).contains(&level) {
        return after_phase(spaced(&text[level..]).filter(|_| indent <= 3)?);
    }
    let item = after_space(text.strip_prefix(['-', '*', '+'])?);
    let boxed = ["[ ]", "[x]", "[X]"]
        .iter()
        .find_map(|mark| item.strip_prefix(mark));
    after_phase(boxed.map_or(item, after_space))
}

fn roadmap_phases(text: &str) -> Result<BTreeSet<Number>, Stop> {
    pytext::lines(text)
        .into_iter()
        .filter_map(named_phase)
        .map(|digits| {
            pyint::number(digits)
                .ok_or_else(|| Stop::Failed("a phase number is too long".to_owned()))
        })
        .collect()
}

/// The number that starts a name: `^(\d+)(?:[<separators>].*)?$`
fn leading_number(name: &[u32], separators: &str) -> Option<Number> {
    // `$` also matches before a final newline, which `.` does not take.
    let name = name.strip_suffix(&[u32::from('\n')]).unwrap_or(name);
    let is = |point: u32, wanted: fn(char) -> bool| char::from_u32(point).is_some_and(wanted);
    let end = name
        .iter()
        .position(|&point| !is(point, is_decimal))
        .unwrap_or(name.len());
    let (digits, rest) = name.split_at(end);
    let follows = match rest.split_first() {
        None => true,
        Some((&first, rest)) => {
            char::from_u32(first).is_some_and(|c| separators.contains(c))
                && !rest.contains(&u32::from('\n'))
        }
    };
    if digits.is_empty() || !follows {
        return None;
    }
    let digits: String = digits.iter().filter_map(|&c| char::from_u32(c)).collect();
    pyint::number(&digits)
}

/// The `.planning/...` words of STATE.md, sorted, without placeholders and trailing punctuation.
fn state_refs(text: &str) -> BTreeSet<&str> {
    const START: &str = ".planning/";
    let ends = |c: char| is_space(c) || "\"'`)]},;>:#".contains(c);
    let mut refs = BTreeSet::new();
    let mut rest = text;
    while let Some(at) = rest.find(START) {
        let token = &rest[at..];
        let end = token[START.len()..]
            .find(ends)
            .map_or(token.len(), |end| START.len() + end);
        if end == START.len() {
            rest = &token[1..];
            continue;
        }
        let word = token[..end].trim_end_matches(['.', ',', ';', ':', '>', '!', '?', '/']);
        if !word.is_empty() && !word.contains(['*', '<']) {
            refs.insert(word);
        }
        rest = &token[end..];
    }
    refs
}

/// Python's truth of a parsed JSON value.
fn truthy(value: &Loaded) -> bool {
    match value {
        Loaded::Null => false,
        Loaded::Bool(value) => *value,
        Loaded::Int(written) => written.bytes().any(|b| matches!(b, b'1'..=b'9')),
        Loaded::Float(value) => *value != 0.0,
        Loaded::Str(text) => !text.is_empty(),
        Loaded::Array(items) => !items.is_empty(),
        Loaded::Object(entries) => !entries.is_empty(),
    }
}

/// `object.get(a) or object.get(b) or ...`
fn first_true<'a>(object: &'a BTreeMap<Text, Loaded>, keys: &[&str]) -> Option<&'a Loaded> {
    let mut last = None;
    for key in keys {
        last = object.get(&points(key));
        if last.is_some_and(truthy) {
            break;
        }
    }
    last
}

/// An integer as the number it is, or `None` below zero, where no phase is.
fn counted(written: &str) -> Option<Number> {
    let digits = written.trim_start_matches('-');
    let number = pyint::number(digits)?;
    (digits.len() == written.len() || number.1 == "0").then_some(number)
}

/// The phases that the consolidation map puts in a directory that is there.
fn consolidated(planning: &Path, phases: &[Phase]) -> Result<BTreeSet<Number>, Stop> {
    let path = join(planning, b"run-ledger/consolidation-map.json");
    let mut found = BTreeSet::new();
    if !is_file(&path).map_err(cannot_see)? {
        return Ok(found);
    }
    let data = match pyread::read_json(&path) {
        Ok(Ok(data)) => data,
        Ok(Err(_)) => return Ok(found),
        Err(_) => return Err(Stop::Failed("the JSON is nested too deeply".to_owned())),
    };
    let Loaded::Object(data) = data else {
        return Ok(found);
    };
    let Some(Loaded::Object(entries)) = data.get(&points("phases")) else {
        return Ok(found);
    };
    let by_name: HashMap<&[u32], &Number> = phases
        .iter()
        .map(|phase| (&phase.name[..], &phase.number))
        .collect();
    let numbers: BTreeSet<&Number> = phases.iter().map(|phase| &phase.number).collect();
    for (key, value) in entries {
        let written: Option<String> = key.iter().map(|&c| char::from_u32(c)).collect();
        let Some((false, key)) = written.and_then(|key| pyint::parse(key.as_bytes())) else {
            continue;
        };
        let (directory, owner) = match value {
            Loaded::Str(_) => (Some(value), None),
            Loaded::Int(_) => (None, Some(value)),
            Loaded::Object(entry) => (
                first_true(entry, &["planning_dir", "dir"]),
                first_true(
                    entry,
                    &[
                        "consolidated_into_phase",
                        "consolidated_into",
                        "owner_phase",
                    ],
                ),
            ),
            _ => (None, None),
        };
        // The owner's number, where the entry gives one as an integer.
        let owner = match owner {
            Some(Loaded::Int(written)) => Some(counted(written)),
            _ => None,
        };
        let fits = match directory {
            Some(Loaded::Str(directory)) => {
                // `Path(directory).name`
                let base = directory
                    .split(|&c| c == u32::from('/'))
                    .rfind(|part| !part.is_empty() && *part != [u32::from('.')])
                    .unwrap_or_default();
                by_name.get(base).is_some_and(|&number| match &owner {
                    None => true,
                    Some(owner) => owner.as_ref() == Some(number),
                })
            }
            _ => matches!(&owner, Some(Some(owner)) if numbers.contains(owner)),
        };
        if fits {
            found.insert(key);
        }
    }
    Ok(found)
}

/// A numbered directory under `phases/`.
struct Phase {
    number: Number,
    name: Text,
    path: PathBuf,
}

/// An issue, ordered as the report lists them.
#[derive(PartialEq, Eq, PartialOrd, Ord)]
struct Issue {
    code: &'static str,
    path: Text,
    detail: Text,
}

struct Check {
    planning: PathBuf,
    /// What issue paths are relative to.
    base: PathBuf,
    issues: Vec<Issue>,
    dangling: usize,
}

impl Check {
    fn relative(&self, path: &Path) -> Text {
        match path.strip_prefix(&self.base) {
            _ if self.base == Path::new(".") => decoded(path),
            Ok(rest) if rest.as_os_str().is_empty() => points("."),
            Ok(rest) => decoded(rest),
            Err(_) => decoded(path),
        }
    }

    fn issue(&mut self, code: &'static str, path: Text, detail: Text) {
        self.issues.push(Issue { code, path, detail });
    }

    fn dangle(&mut self, path: Text, detail: Text) {
        self.dangling += 1;
        self.issue("missing_state_ref", path, detail);
    }

    /// The target of a symbolic link that leads nowhere, or `None` for any other entry.
    fn broken_link(&self, path: &Path) -> Result<Option<Text>, Stop> {
        let link = match fs::symlink_metadata(path) {
            Ok(found) => found.is_symlink(),
            Err(error)
                if matches!(
                    error.kind(),
                    io::ErrorKind::NotFound | io::ErrorKind::NotADirectory
                ) =>
            {
                false
            }
            Err(_) => return Err(cannot_see(path.to_path_buf())),
        };
        if !link || stat(path).map_err(|(path, _)| cannot_see(path))?.is_some() {
            return Ok(None);
        }
        Ok(Some(fs::read_link(path).map_or_else(
            |_| points("<unreadable target>"),
            |target| decoded(&pure(target.as_os_str().as_bytes())),
        )))
    }

    /// The phases that the roadmap names, whether it could be read, and whether it can be trusted.
    fn roadmap(&mut self) -> Result<(BTreeSet<Number>, bool, bool), Stop> {
        let path = join(&self.planning, b"ROADMAP.md");
        if !is_file(&path).map_err(cannot_see)? {
            let at = self.relative(&self.planning);
            let detail = points("ROADMAP.md is missing under the planning directory");
            self.issue("unparseable_roadmap", at, detail);
            return Ok((BTreeSet::new(), false, false));
        }
        let at = self.relative(&path);
        match pyread::read_text(&path) {
            Err(said) => {
                let detail = glued([&points("ROADMAP.md cannot be read as UTF-8: "), &said]);
                self.issue("unparseable_roadmap", at, detail);
                Ok((BTreeSet::new(), false, false))
            }
            Ok(text) => {
                let phases = roadmap_phases(&text)?;
                if phases.is_empty() {
                    let detail = points(
                        "ROADMAP.md yields no phase entries (expected 'Phase N:' headings or checklist lines)",
                    );
                    self.issue("unparseable_roadmap", at, detail);
                }
                let trusted = !phases.is_empty();
                Ok((phases, true, trusted))
            }
        }
    }

    /// The entries of `phases/`, the numbered directories among them, and whether they can be
    /// trusted to be all there are.
    fn phases(&mut self, roadmap_hides: bool) -> Result<(Vec<PathBuf>, Vec<Phase>, bool), Stop> {
        let folder = join(&self.planning, b"phases");
        let mut entries = Vec::new();
        let mut phases = Vec::new();
        if is_dir(&folder).map_err(cannot_see)? {
            let names = match sorted_names(&folder) {
                Ok(names) => names,
                Err(error) => {
                    let at = self.relative(&folder);
                    self.issue("unreadable_dir", at, reason(&error));
                    return Ok((entries, phases, false));
                }
            };
            for (name, bytes) in names {
                let path = join(&folder, &bytes);
                entries.push(path.clone());
                if !is_dir(&path).map_err(cannot_see)? {
                    continue;
                }
                if let Some(number) = leading_number(&name, "-_") {
                    phases.push(Phase { number, name, path });
                }
            }
            return Ok((entries, phases, true));
        }
        let broken = self.broken_link(&folder)?;
        let there = stat(&folder)
            .map_err(|(path, _)| cannot_see(path))?
            .is_some();
        if let Some(target) = broken {
            let at = self.relative(&self.planning);
            let detail = glued([
                &points("expected a directory but 'phases' -> '"),
                &target,
                &points("' is a broken symlink"),
            ]);
            self.issue("phases_not_a_directory", at, detail);
        } else if there {
            let at = self.relative(&folder);
            let detail = points("expected a directory but 'phases' exists and is not a directory");
            self.issue("phases_not_a_directory", at, detail);
        } else if roadmap_hides {
            let at = self.relative(&self.planning);
            let detail = points(
                "expected a 'phases' directory under the planning directory but 'phases' is absent",
            );
            self.issue("missing_phases_dir", at, detail);
        } else {
            return Ok((entries, phases, true));
        }
        Ok((entries, phases, false))
    }

    fn duplicates(&mut self, phases: &[Phase]) {
        let folder = self.relative(&join(&self.planning, b"phases"));
        let mut by_number: BTreeMap<&Number, Vec<&Text>> = BTreeMap::new();
        for phase in phases {
            by_number
                .entry(&phase.number)
                .or_default()
                .push(&phase.name);
        }
        for (number, names) in by_number {
            if names.len() < 2 {
                continue;
            }
            let names: Vec<&[u32]> = names.into_iter().map(|name| &name[..]).collect();
            let detail = glued([
                &points(&format!(
                    "phase number {} is used by multiple phase directories: ",
                    number.1
                )),
                &names.join(&points(", ")[..]),
            ]);
            self.issue("duplicate_phase_number", folder.clone(), detail);
        }
    }

    fn cross_check(&mut self, roadmap: &BTreeSet<Number>, phases: &[Phase]) -> Result<(), Stop> {
        let elsewhere = consolidated(&self.planning, phases)?;
        let numbers: BTreeSet<&Number> = phases.iter().map(|phase| &phase.number).collect();
        let at = self.relative(&join(&self.planning, b"ROADMAP.md"));
        let planning = self.relative(&self.planning);
        for number in roadmap {
            if numbers.contains(number) || elsewhere.contains(number) {
                continue;
            }
            let detail = glued([
                &points(&format!(
                    "ROADMAP phase {} has no matching directory under ",
                    number.1
                )),
                &planning,
                &points("/phases/"),
            ]);
            self.issue("roadmap_phase_without_dir", at.clone(), detail);
        }
        for phase in phases
            .iter()
            .filter(|phase| !roadmap.contains(&phase.number))
        {
            let at = self.relative(&phase.path);
            let detail = glued([
                &points("phase directory '"),
                &phase.name,
                &points(&format!(
                    "' (phase {}) has no entry in ROADMAP.md",
                    phase.number.1
                )),
            ]);
            self.issue("phase_dir_without_roadmap_entry", at, detail);
        }
        Ok(())
    }

    fn orphans(&mut self, entries: &[PathBuf], phases: &[Phase]) -> Result<(), Stop> {
        let folder = self.relative(&join(&self.planning, b"phases"));
        for path in entries {
            if let Some(target) = self.broken_link(path)? {
                let detail = glued([
                    &points("broken symlink '"),
                    &pytext::decode(name(path)),
                    &points("' -> '"),
                    &target,
                    &points("' directly under phases/ is not inside a numbered phase directory"),
                ]);
                self.issue("orphan_artifact", folder.clone(), detail);
            } else if is_file(path).map_err(cannot_see)? {
                let at = self.relative(path);
                let detail = points(
                    "loose file directly under phases/ is not inside a numbered phase directory",
                );
                self.issue("orphan_artifact", at, detail);
            }
        }
        for phase in phases {
            let folder = self.relative(&phase.path);
            let names = match sorted_names(&phase.path) {
                Ok(names) => names,
                Err(error) => {
                    self.issue("unreadable_dir", folder, reason(&error));
                    continue;
                }
            };
            let number = &phase.number.1;
            for (name, bytes) in names {
                let path = join(&phase.path, &bytes);
                if let Some(target) = self.broken_link(&path)? {
                    let detail = glued([
                        &points("broken symlink '"),
                        &name,
                        &points("' -> '"),
                        &target,
                        &points("' inside phase dir '"),
                        &phase.name,
                        &points(&format!("' (phase {number})")),
                    ]);
                    self.issue("orphan_artifact", folder.clone(), detail);
                    continue;
                }
                if !is_file(&path).map_err(cannot_see)? {
                    continue;
                }
                let Some(other) =
                    leading_number(&name, "-_.").filter(|other| *other != phase.number)
                else {
                    continue;
                };
                let at = self.relative(&path);
                let detail = glued([
                    &points("artifact '"),
                    &name,
                    &points(&format!(
                        "' is numbered for phase {} but sits in phase dir '",
                        other.1
                    )),
                    &phase.name,
                    &points(&format!("' (phase {number})")),
                ]);
                self.issue("orphan_artifact", at, detail);
            }
        }
        Ok(())
    }

    /// STATE.md's references, each of which must lead to something under `containment`.
    fn state(&mut self, containment: &Path) -> Result<(), Stop> {
        let path = join(&self.planning, b"STATE.md");
        if !is_file(&path).map_err(cannot_see)? {
            let at = self.relative(&self.planning);
            let detail = points("STATE.md is missing; state references cannot be verified");
            self.dangle(at, detail);
            return Ok(());
        }
        let at = self.relative(&path);
        let text = match fs::read(&path) {
            Ok(data) => String::from_utf8_lossy(&data).into_owned(),
            Err(error) => {
                self.issue("unreadable_dir", at, reason(&error));
                return Ok(());
            }
        };
        let containment = resolve(containment).ok();
        for word in state_refs(&text) {
            let rest = word.strip_prefix(".planning/").unwrap_or(word);
            let rest = rest.trim_start_matches('/');
            let rest = if word == ".planning" || rest.is_empty() {
                "."
            } else {
                rest
            };
            let says = |how: &str| points(&format!("STATE.md references '{word}' which {how}"));
            let Some(containment) = &containment else {
                self.dangle(at.clone(), says("does not exist"));
                continue;
            };
            // `Path.resolve` refuses a NUL byte, which the script does not catch.
            if rest.contains('\0') {
                return Err(Stop::Failed("a reference holds a NUL byte".to_owned()));
            }
            let Ok(target) = resolve(&join(&self.planning, rest.as_bytes())) else {
                self.dangle(at.clone(), says("does not exist"));
                continue;
            };
            if !target.starts_with(containment) {
                self.dangle(at.clone(), says("escapes the containment root"));
            } else if stat(&target)
                .map_err(|(path, _)| cannot_see(path))?
                .is_none()
            {
                self.dangle(at.clone(), says("does not exist"));
            }
        }
        Ok(())
    }
}

/// The report, and whether it lists an issue.
fn report(planning: PathBuf, containment: &Path) -> Result<(Value, bool), Stop> {
    let mut check = Check {
        base: parent(&planning),
        planning,
        issues: Vec::new(),
        dangling: 0,
    };
    let (mut phase_count, mut roadmap_count) = (0, 0);
    if is_dir(&check.planning).map_err(cannot_see)? {
        let (roadmap, readable, trusted) = check.roadmap()?;
        let (entries, phases, complete) = check.phases(!readable || !roadmap.is_empty())?;
        check.duplicates(&phases);
        if trusted && complete {
            check.cross_check(&roadmap, &phases)?;
        }
        check.orphans(&entries, &phases)?;
        check.state(containment)?;
        (phase_count, roadmap_count) = (phases.len(), roadmap.len());
    } else {
        let detail = glued([
            &points("planning directory '"),
            &decoded(&check.planning),
            &points("' does not exist"),
        ]);
        check.issue("unparseable_roadmap", points("."), detail);
    }
    check.issues.sort();
    let found = !check.issues.is_empty();
    let issues = check
        .issues
        .into_iter()
        .map(|issue| {
            Value::object([
                ("code", Value::text(issue.code)),
                ("path", Value::Str(issue.path)),
                ("detail", Value::Str(issue.detail)),
            ])
        })
        .collect();
    let summary = Value::object([
        ("phase_dirs", Value::count(phase_count)),
        ("roadmap_phases", Value::count(roadmap_count)),
        ("dangling_refs", Value::count(check.dangling)),
    ]);
    let value = Value::object([
        ("root", Value::Str(decoded(&check.planning))),
        ("issues", Value::Array(issues)),
        ("summary", summary),
    ]);
    Ok((value, found))
}

/// The planning directory and the directory that references must stay in.
fn target(given: &[(&str, &[u8])]) -> Result<(PathBuf, PathBuf), Stop> {
    let last = |wanted: &str| {
        given
            .iter()
            .rev()
            .find(|(name, _)| *name == wanted)
            .map(|&(_, value)| value)
            .filter(|value| !value.is_empty())
    };
    let explicit = last("--planning");
    let chosen = last("path").or(last("--root")).or(last("--repo"));
    let (planning, containment) = match explicit {
        Some(planning) => (pure(planning), pure(planning)),
        None => {
            let root = pure(chosen.unwrap_or(b"."));
            if name(&root) == b".planning" {
                (root.clone(), root)
            } else {
                (join(&root, b".planning"), root)
            }
        }
    };
    if (explicit.is_some() || chosen.is_some()) && !is_dir(&planning).map_err(cannot_see)? {
        return Err(Stop::Unusable(format!(
            "explicit planning directory '{}' does not exist or is not a readable directory",
            planning.display()
        )));
    }
    Ok((planning, containment))
}

pub fn run(arguments: &[&[u8]]) -> ExitCode {
    let given = match args::parse(arguments, &SPEC) {
        Ok(args::Parsed::Help) => return args::help(HELP),
        Ok(args::Parsed::Values(given)) => given,
        Err((message, argument)) => return args::usage_error(COMMAND, message, argument),
    };
    let found = target(&given).and_then(|(planning, containment)| report(planning, &containment));
    let (message, code) = match found {
        Ok((value, issues)) => {
            let printed = args::print(&pyjson::dumps(&value));
            return if printed == ExitCode::SUCCESS && issues {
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

    #[test]
    fn lines_and_names_as_the_patterns_read_them() {
        for (line, phase) in [
            ("### Phase 12: x", Some("12")),
            ("   # Phase 3", Some("3")),
            ("    # Phase 3", None),
            ("    - [x] Phase 4.", Some("4")),
            ("-[ ]Phase 5", Some("5")),
            ("* Phase 6a", None),
            ("####### Phase 1", None),
            ("#Phase 1", None),
            ("Phase 1", None),
        ] {
            assert_eq!(named_phase(line), phase, "{line:?}");
        }
        let number = |name: &str| leading_number(&points(name), "-_").map(|number| number.1);
        assert_eq!(number("007-a").as_deref(), Some("7"));
        assert_eq!(number("1\n").as_deref(), Some("1"));
        assert_eq!(number("1-a\nb"), None);
        assert_eq!(number("1.a"), None);
    }

    #[test]
    fn state_references_as_the_pattern_finds_them() {
        let text =
            "see `.planning/a.md:12`, <.planning/b/> .planning/*.md .planning/. .planning/ x";
        let found: Vec<&str> = state_refs(text).into_iter().collect();
        assert_eq!(found, [".planning", ".planning/a.md", ".planning/b"]);
    }
}
