//! `workbook-sync`, ported from `omp-plugin/scripts/workbook_sync.py`: it picks one workbook for a
//! phase and writes it as a marked block at the end of the phase's `CONTEXT.md`. No other byte of the
//! file changes, and no other file is written.

use std::collections::BTreeSet;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Write};
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::os::unix::fs::{OpenOptionsExt, PermissionsExt};
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::sync::LazyLock;

use regex::Regex;

use crate::argparse::{Argument, Parser, Stop};
use crate::args;
use crate::files;
use crate::pyjson::{self, LoadError, Loaded, Value};
use crate::pyread;
use crate::pytext;
use crate::roadmap;
use crate::workbook_select;

const COMMAND: &str = "gsd workbook-sync";

const HELP: &str = "usage: gsd workbook-sync --root DIR --phase N [--workbook NAME] [--prompt TEXT]
                         [--registry FILE]

Writes or replaces the workbook block in the phase's CONTEXT.md and prints JSON.
Exit codes: 0 written or unchanged, 1 no phase directory, 2 usage error or refused path,
3 degraded (chosen none, with the reason recorded).";

static PARSER: Parser = Parser {
    abbreviates: false,
    arguments: &[
        Argument::option("--root"),
        Argument::option("--phase"),
        Argument::option("--workbook"),
        Argument::option("--prompt"),
        Argument::option("--registry"),
        Argument::flag("--self-test"),
    ],
    exclusive: &[],
    one_required: false,
    commands: &[],
};

const BEGIN: &str = "<!-- gsd:workbook:begin -->";
const END: &str = "<!-- gsd:workbook:end -->";
/// How many characters of a text the router sees.
const ROUTE_TEXT_LIMIT: usize = 20000;
const MAX_CONTEXT_BYTES: u64 = 8 * 1024 * 1024;

static DOC_PLAYBOOK: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"playbooks/([a-z0-9][a-z0-9_-]{0,40})\.md").expect("the pattern is fixed")
});

/// How the script ends without its report: what it says on standard error, and its exit code.
struct Failed {
    why: String,
    code: u8,
}

impl Failed {
    fn refused(why: impl Into<String>) -> Self {
        Self {
            why: why.into(),
            code: args::USAGE,
        }
    }

    fn missing(phase: u64) -> Self {
        Self {
            why: format!("phase {phase} directory missing"),
            code: args::FAILED,
        }
    }

    /// A traceback in the script: a registry nested too deeply for Python to read.
    fn too_deep() -> Self {
        Self {
            why: "the registry is nested too deeply".to_owned(),
            code: args::FAILED,
        }
    }
}

impl From<io::Error> for Failed {
    fn from(error: io::Error) -> Self {
        Self::refused(format!("I/O error: {error}"))
    }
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
    let root = given.last("--root").filter(|root| !root.is_empty());
    let (Some(root), Some(phase)) = (root, given.last("--phase")) else {
        return args::usage_error(COMMAND, "are required", b"--root and --phase");
    };
    let report = request(
        root,
        phase,
        given.last("--workbook"),
        given.last("--prompt"),
        given.last("--registry"),
    );
    match report {
        Ok((report, code)) => {
            let printed = args::print(&pyjson::dumps(&report));
            if printed == ExitCode::SUCCESS {
                ExitCode::from(code)
            } else {
                printed
            }
        }
        Err(Failed { why, code }) => {
            args::warn(&format!("{COMMAND}: error: {why}"));
            ExitCode::from(code)
        }
    }
}

/// The workbook the command line asks for.
#[derive(Clone, Copy)]
enum Wanted<'a> {
    Routed,
    None,
    Named(&'a str),
}

fn request(
    root: &[u8],
    phase: &[u8],
    workbook: Option<&[u8]>,
    prompt: Option<&[u8]>,
    registry: Option<&[u8]>,
) -> Result<(Value, u8), Failed> {
    let digits = phase.strip_suffix(b"\n").unwrap_or(phase);
    let phase: u64 = std::str::from_utf8(digits)
        .ok()
        .filter(|text| (1..=6).contains(&text.len()) && text.bytes().all(|b| b.is_ascii_digit()))
        .and_then(|text| text.parse().ok())
        .ok_or_else(|| Failed::refused("phase must be a non-negative integer"))?;
    let wanted = match workbook {
        None => Wanted::Routed,
        Some(b"none") => Wanted::None,
        Some(name) => std::str::from_utf8(name)
            .ok()
            .filter(|name| pytext::is_slug(name))
            .map(Wanted::Named)
            .ok_or_else(|| {
                Failed::refused("workbook name must match ^[a-z0-9][a-z0-9_-]{0,40}$ or be 'none'")
            })?,
    };
    let root = files::pure(root);
    if !matches!(files::is_dir(&root), Ok(true)) {
        return Err(Failed::refused("root does not exist or is not a directory"));
    }
    sync(&root, phase, wanted, prompt, registry)
}

fn sync(
    root: &Path,
    phase: u64,
    wanted: Wanted<'_>,
    prompt: Option<&[u8]>,
    registry: Option<&[u8]>,
) -> Result<(Value, u8), Failed> {
    let (name, context) = locate(root, phase)?;
    let text = read_context(&context)?;
    let choice = match wanted {
        Wanted::None => Choice::new("explicit-none", "explicit --workbook none"),
        _ => resolve(wanted, prompt, &text, registry)?,
    };
    let written = write_atomic(&context, &apply_block(&text, &choice.block()))?;

    let strings = |all: &[String]| Value::Array(all.iter().map(|one| Value::text(one)).collect());
    let mut shown = pytext::decode(b".planning/phases/");
    shown.extend(pytext::decode(&name));
    shown.extend(pytext::decode(b"/CONTEXT.md"));
    let report = Value::object([
        ("chosen", Value::text(&choice.chosen)),
        ("stage_reached", Value::text(choice.stage)),
        ("reason", Value::text(&choice.reason)),
        ("eliminated", strings(&choice.eliminated)),
        ("issues", strings(&choice.issues)),
        ("context", Value::Str(shown)),
        ("degraded", Value::Bool(choice.degraded)),
        ("phase", Value::Int(phase)),
        ("written", Value::Bool(written)),
    ]);
    Ok((report, if choice.degraded { 3 } else { 0 }))
}

/// What the block and the report say.
struct Choice {
    chosen: String,
    stage: &'static str,
    reason: String,
    eliminated: Vec<String>,
    issues: Vec<String>,
    degraded: bool,
}

impl Choice {
    fn new(stage: &'static str, reason: impl Into<String>) -> Self {
        Self {
            chosen: "none".to_owned(),
            stage,
            reason: reason.into(),
            eliminated: Vec::new(),
            issues: Vec::new(),
            degraded: false,
        }
    }

    fn degraded(issue: String, reason: &str) -> Self {
        Self {
            issues: vec![issue],
            degraded: true,
            ..Self::new("degraded", reason)
        }
    }

    fn block(&self) -> String {
        let listed = |all: &[String]| {
            if all.is_empty() {
                "none".to_owned()
            } else {
                all.iter()
                    .map(|one| clean(one))
                    .collect::<Vec<_>>()
                    .join(", ")
            }
        };
        format!(
            "{BEGIN}\n## Workbook\n- chosen: {}\n- stage_reached: {}\n- reason: {}\n- eliminated: {}\n- issues: {}\n{END}",
            clean(&self.chosen),
            clean(self.stage),
            clean(&self.reason),
            listed(&self.eliminated),
            listed(&self.issues),
        )
    }
}

/// One line that can't open or close a comment.
fn clean(value: &str) -> String {
    let words: Vec<&str> = value
        .split(pytext::is_space)
        .filter(|word| !word.is_empty())
        .collect();
    words.join(" ").replace("<!--", "<!-").replace("-->", "->")
}

fn resolve(
    wanted: Wanted<'_>,
    prompt: Option<&[u8]>,
    context: &[u8],
    registry: Option<&[u8]>,
) -> Result<Choice, Failed> {
    let plugin = files::plugin_dir();
    let registry = match registry {
        Some(registry) => Some(files::pure(registry)),
        None => plugin.as_ref().map(|dir| dir.join("registry/tools.json")),
    };
    let tools = match registry {
        Some(registry) => load_registry(&registry)?,
        None => Err("registry-unreadable"),
    };
    if let Wanted::Named(name) = wanted {
        let tools = match tools {
            Ok(tools) => tools,
            Err(issue) => {
                return Ok(Choice::degraded(
                    issue.to_owned(),
                    "registry unavailable; workbook name cannot be verified",
                ));
            }
        };
        let doc = plugin
            .and_then(|dir| pyread::read_text(&dir.join("docs/workbook-routing.md")).ok())
            .unwrap_or_default();
        return Ok(if known_workbooks(&tools, &doc).contains(name) {
            Choice {
                chosen: name.to_owned(),
                ..Choice::new(
                    "explicit",
                    "explicit --workbook name verified against registry",
                )
            }
        } else {
            Choice::degraded(
                format!("unknown-workbook:{name}"),
                "workbook name is not in the registry or routing doc",
            )
        });
    }
    let tools = match tools {
        Ok(tools) => tools,
        Err(issue) => {
            return Ok(Choice::degraded(
                issue.to_owned(),
                "registry unavailable; autonomous routing skipped",
            ));
        }
    };
    let text = match prompt.filter(|prompt| !prompt.is_empty()) {
        Some(prompt) => prompt,
        None => find_block(context).map_or(context, |(start, _)| &context[..start]),
    };
    Ok(route(&routed_text(text), &tools))
}

fn route(text: &str, tools: &[Tool]) -> Choice {
    let selection = workbook_select::select(text);
    let scored: Vec<(&str, String)> = selection
        .scores
        .iter()
        .filter(|&&(_, score)| score > 0)
        .map(|&(entry, score)| (entry, format!("{entry}:{score}")))
        .collect();
    let all = || scored.iter().map(|(_, shown)| shown.clone()).collect();
    if selection.mode == "ambiguous" {
        let tied = selection.candidates.join(", ");
        return Choice {
            eliminated: all(),
            ..Choice::new("fallback", format!("ambiguous suite entries tied: {tied}"))
        };
    }
    let entry = selection.entry.filter(|_| selection.mode != "fallback");
    let Some(entry) = entry else {
        return Choice {
            eliminated: all(),
            ..Choice::new(
                "fallback",
                "no confident suite entry; use workbook-routing shape table or figure-it-out",
            )
        };
    };
    let eliminated = scored
        .iter()
        .filter(|(name, _)| *name != entry)
        .map(|(_, shown)| shown.clone())
        .collect();
    let Some(name) = entry_workbook(tools, entry) else {
        let reason = format!("suite entry {entry} has no playbook leg in registry");
        return Choice {
            eliminated,
            ..Choice::new("fallback", reason)
        };
    };
    let stage = if selection.mode == "explicit" {
        "T1"
    } else {
        "T2"
    };
    let reason = format!(
        "suite entry {entry} ({}) registry playbook leg",
        selection.mode
    );
    Choice {
        chosen: name,
        eliminated,
        ..Choice::new(stage, reason)
    }
}

/// The start of a text as the router reads it: a byte that isn't UTF-8 is a character of no pattern.
fn routed_text(bytes: &[u8]) -> String {
    let characters = bytes.utf8_chunks().flat_map(|chunk| {
        let invalid = chunk.invalid().iter().map(|_| char::REPLACEMENT_CHARACTER);
        chunk.valid().chars().chain(invalid)
    });
    characters.take(ROUTE_TEXT_LIMIT).collect()
}

/// A registry tool: the suite entry it serves and the paths of its playbooks.
struct Tool {
    entry: Option<String>,
    playbooks: Vec<String>,
}

fn key(name: &str) -> Vec<u32> {
    name.chars().map(u32::from).collect()
}

/// A JSON string, with a lone surrogate as a character that no pattern here takes.
fn string(value: &Loaded) -> Option<String> {
    let Loaded::Str(points) = value else {
        return None;
    };
    Some(
        points
            .iter()
            .map(|&point| char::from_u32(point).unwrap_or(char::REPLACEMENT_CHARACTER))
            .collect(),
    )
}

/// The registry's tools, or the issue that the block records.
fn load_registry(path: &Path) -> Result<Result<Vec<Tool>, &'static str>, Failed> {
    let data = match pyread::read_json(path) {
        Ok(Ok(data)) => data,
        Ok(Err(_)) | Err(LoadError::Malformed { .. }) => return Ok(Err("registry-unreadable")),
        Err(LoadError::TooDeep) => return Err(Failed::too_deep()),
    };
    let Loaded::Object(mut data) = data else {
        return Ok(Err("registry-malformed"));
    };
    let Some(Loaded::Array(tools)) = data.remove(&key("tools")) else {
        return Ok(Err("registry-malformed"));
    };
    let tools = tools
        .iter()
        .map(|tool| {
            let Loaded::Object(tool) = tool else {
                return None;
            };
            let playbooks = match tool.get(&key("verification")) {
                Some(Loaded::Object(verification)) => match verification.get(&key("playbooks")) {
                    Some(Loaded::Array(paths)) => paths.iter().filter_map(string).collect(),
                    _ => Vec::new(),
                },
                _ => Vec::new(),
            };
            Some(Tool {
                entry: tool.get(&key("suite_entry")).and_then(string),
                playbooks,
            })
        })
        .collect::<Option<Vec<_>>>();
    Ok(tools.ok_or("registry-malformed"))
}

/// The workbook a playbook's path names: its `Path.stem`, if that is a workbook's name.
fn stem(path: &str) -> Option<String> {
    let path = files::pure(path.as_bytes());
    let name = std::str::from_utf8(files::name(&path)).ok()?;
    let stem = match name.rfind('.') {
        Some(at) if at > 0 && at < name.len() - 1 => &name[..at],
        _ => name,
    };
    pytext::is_slug(stem).then(|| stem.to_owned())
}

fn known_workbooks(tools: &[Tool], doc: &str) -> BTreeSet<String> {
    let registered = tools.iter().flat_map(|tool| &tool.playbooks);
    registered
        .filter_map(|path| stem(path))
        .chain(
            DOC_PLAYBOOK
                .captures_iter(doc)
                .map(|found| found[1].to_owned()),
        )
        .collect()
}

/// The first playbook under `playbooks/` of the tools that serve a suite entry.
fn entry_workbook(tools: &[Tool], entry: &str) -> Option<String> {
    tools
        .iter()
        .filter(|tool| tool.entry.as_deref() == Some(entry))
        .flat_map(|tool| &tool.playbooks)
        .filter(|path| path.contains("/playbooks/"))
        .find_map(|path| stem(path))
}

/// The length of the data without the white space that `str.rstrip` takes off its end.
fn trimmed_length(data: &[u8]) -> usize {
    let mut end = data.len();
    while end > 0 {
        let mut start = end - 1;
        while start > 0 && end - start < 4 && data[start] & 0xC0 == 0x80 {
            start -= 1;
        }
        let space = std::str::from_utf8(&data[start..end]).is_ok_and(|last| {
            let mut characters = last.chars();
            characters.next().is_some_and(pytext::is_space) && characters.next().is_none()
        });
        if !space {
            break;
        }
        end = start;
    }
    end
}

fn rfind(data: &[u8], wanted: &[u8]) -> Option<usize> {
    let last = data.len().checked_sub(wanted.len())?;
    (0..=last).rev().find(|&at| data[at..].starts_with(wanted))
}

/// Where the trailing block starts and stops: the last begin marker of a text that ends with the end
/// marker, where it starts a line and no end marker stands between them.
fn find_block(data: &[u8]) -> Option<(usize, usize)> {
    let stop = trimmed_length(data);
    if !data[..stop].ends_with(END.as_bytes()) {
        return None;
    }
    let end = stop - END.len();
    let begin = rfind(&data[..end], BEGIN.as_bytes())?;
    let starts_a_line = begin == 0 || data[begin - 1] == b'\n';
    let inside = data.get(begin + BEGIN.len()..end).unwrap_or_default();
    (starts_a_line && rfind(inside, END.as_bytes()).is_none()).then_some((begin, stop))
}

/// The text with its trailing block replaced, or with the block added at its end.
fn apply_block(data: &[u8], block: &str) -> Vec<u8> {
    let block = block.as_bytes();
    if let Some((start, stop)) = find_block(data) {
        return [&data[..start], block, &data[stop..]].concat();
    }
    let mut out = data.to_vec();
    if !out.is_empty() {
        if !out.ends_with(b"\n") {
            out.push(b'\n');
        }
        if !out.ends_with(b"\n\n") {
            out.push(b'\n');
        }
    }
    out.extend_from_slice(block);
    out.push(b'\n');
    out
}

fn is_link(path: &Path) -> bool {
    fs::symlink_metadata(path).is_ok_and(|found| found.is_symlink())
}

/// The name of the phase's directory and the path of its `CONTEXT.md`, refusing any link on the way.
fn locate(root: &Path, phase: u64) -> Result<(Vec<u8>, PathBuf), Failed> {
    let root = files::resolve(root).map_err(|_| Failed::refused("I/O error: a loop of links"))?;
    let planning = root.join(".planning");
    let phases = planning.join("phases");
    for part in [&planning, &phases] {
        if is_link(part) {
            return Err(Failed::refused("refusing a symlinked planning directory"));
        }
    }
    if !files::is_dir(&phases).map_err(|_| Failed::refused("I/O error: can't look at phases"))? {
        return Err(Failed::missing(phase));
    }
    let mut matches = Vec::new();
    for entry in fs::read_dir(&phases)? {
        let entry = entry?;
        let name = entry.file_name().into_vec();
        let decoded = pytext::decode(&name);
        if roadmap::directory_digits(&decoded).is_some_and(|digits| is_number(&digits, phase)) {
            matches.push((decoded, name, entry));
        }
    }
    matches.sort_by(|a, b| a.0.cmp(&b.0));
    if matches.len() > 1 {
        let names: Vec<String> = matches
            .iter()
            .map(|(_, name, _)| args::printable(name))
            .collect();
        return Err(Failed::refused(format!(
            "phase {phase} is ambiguous: {}",
            names.join(", ")
        )));
    }
    let Some((_, name, entry)) = matches.pop() else {
        return Err(Failed::missing(phase));
    };
    let kind = entry.file_type()?;
    if kind.is_symlink() {
        return Err(Failed::refused("refusing a symlinked phase directory"));
    }
    if !kind.is_dir() {
        return Err(Failed::missing(phase));
    }
    let context = phases
        .join(std::ffi::OsStr::from_bytes(&name))
        .join("CONTEXT.md");
    if is_link(&context) {
        return Err(Failed::refused("refusing symlinked CONTEXT.md"));
    }
    if fs::symlink_metadata(&context).is_ok_and(|found| !found.is_file()) {
        return Err(Failed::refused("CONTEXT.md is not a regular file"));
    }
    Ok((name, context))
}

/// Whether decimal digits of any script write this number, as `int` reads them.
fn is_number(digits: &str, number: u64) -> bool {
    let value = digits.chars().try_fold(0_u64, |total, digit| {
        total.checked_mul(10)?.checked_add(pytext::digit(digit))
    });
    value == Some(number)
}

/// The file's bytes, none when there is no file.
fn read_context(context: &Path) -> Result<Vec<u8>, Failed> {
    let Ok(found) = fs::symlink_metadata(context) else {
        return Ok(Vec::new());
    };
    if found.len() > MAX_CONTEXT_BYTES {
        return Err(Failed::refused("CONTEXT.md exceeds size limit"));
    }
    Ok(fs::read(context)?)
}

/// Replaces the file in one step, keeping its mode; returns false when it holds these bytes already.
fn write_atomic(path: &Path, data: &[u8]) -> Result<bool, Failed> {
    let mut mode = 0o644;
    if let Ok(found) = fs::symlink_metadata(path) {
        if fs::read(path)? == data {
            return Ok(false);
        }
        mode = found.permissions().mode() & 0o7777;
    }
    // A name that can't be guessed, and `create_new` fails on anything already there, links
    // included, so a planted link can't redirect the write.
    let mut random = [0; 8];
    File::open("/dev/urandom")?.read_exact(&mut random)?;
    let temporary = files::parent(path).join(format!(
        ".CONTEXT.md.{:016x}.tmp",
        u64::from_ne_bytes(random)
    ));
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(mode)
        .open(&temporary)?;
    let written = file
        .write_all(data)
        .and_then(|()| file.set_permissions(fs::Permissions::from_mode(mode)))
        .and_then(|()| file.sync_all())
        .and_then(|()| fs::rename(&temporary, path));
    if written.is_err() {
        let _ = fs::remove_file(&temporary);
    }
    written?;
    Ok(true)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn block() -> String {
        Choice::new("explicit-none", "r").block()
    }

    #[test]
    fn a_block_is_added_once_and_then_replaced() {
        let added = apply_block(b"# Ctx\nbody", &block());
        assert!(added.starts_with(format!("# Ctx\nbody\n\n{BEGIN}\n").as_bytes()));
        assert_eq!(apply_block(&added, &block()), added);
        let mut spaced = added.clone();
        spaced.extend_from_slice("\u{a0}\u{2000}\x1c\n".as_bytes());
        assert_eq!(apply_block(&spaced, &block()), spaced);
    }

    #[test]
    fn markers_in_the_text_are_ordinary_bytes() {
        for text in [
            format!("x {BEGIN} y\n{END}\n"),
            format!("{BEGIN}\n{END}\n{END}\n"),
            format!("{END}\n"),
            format!("{BEGIN}\n{END}\n\u{200b}"),
        ] {
            assert_eq!(find_block(text.as_bytes()), None, "{text:?}");
        }
        assert_eq!(trimmed_length(b"a \x80 "), 3);
        assert_eq!(trimmed_length(b"a\xA0"), 2);
    }

    #[test]
    fn a_stem_is_the_name_without_its_last_suffix() {
        assert_eq!(stem("a/playbooks/fix-bug.md").as_deref(), Some("fix-bug"));
        assert_eq!(stem("playbooks/fix.v2.md"), None);
        assert_eq!(stem("playbooks/.md"), None);
        assert_eq!(stem("plain/").as_deref(), Some("plain"));
    }

    #[test]
    fn a_phase_number_in_any_script_counts() {
        assert!(is_number("007", 7));
        assert!(is_number("\u{663}", 3));
        assert!(!is_number("99999999999999999999999", 7));
    }
}
