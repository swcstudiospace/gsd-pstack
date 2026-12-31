//! `workflow-stack`: the port of `omp-plugin/scripts/workflow_stack.py`. It checks, lists and plans
//! the workflow stacks of a repository and keeps each stack's circuit breaker. Only `record` writes,
//! and only the breaker state file, under the same `flock` as the script.

use std::collections::BTreeMap;
use std::fs::{self, File, OpenOptions};
use std::io;
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::OpenOptionsExt;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::time::{SystemTime, UNIX_EPOCH};

use crate::argparse::{Argument, Given, Parser, Stop};
use crate::args;
use crate::files;
use crate::pyint::Int;
use crate::pyjson::{self, LoadError, Loaded};
use crate::pyread;
use crate::pytext::{self, digit, is_decimal, strip_points};
use crate::pytime::{civil, days, month_length};
use crate::superpowers;
use crate::tool_registry::{self, Refusal, Tool, field, integer, is_kebab, list, text};

const COMMAND: &str = "gsd workflow-stack";

const HELP: &str = "usage: gsd workflow-stack [-h] [--repo ROOT] COMMAND ...

Validate, list and plan /gsd-poteto workflow stacks, and keep their breakers.

  validate [--stacks DIR] [--registry PATH]
  list     [--stacks DIR] [--registry PATH]
  plan     --stack ID [--stacks DIR] [--registry PATH]
  check    --stack ID [--now TS] [--stacks DIR] [--registry PATH] [--state-dir DIR]
  record   --stack ID --results FILE [--now TS] [--stacks DIR] [--registry PATH]
           [--state-dir DIR]
  state    --stack ID [--state-dir DIR]

Exit codes: 0 ok, 1 invalid or unknown, 2 usage, 3 breaker open.";

const STACKS: &str = "omp-plugin/stacks";
const REGISTRY: &str = "omp-plugin/registry/tools.json";
const STATE: &str = ".gsd/workflow-stacks";
const KINDS: [&str; 4] = [
    "gsd-workflow",
    "pstack-playbook",
    "cursor-skill",
    "superpowers-skill",
];
const TOP_KEYS: [&str; 8] = [
    "schema_version",
    "id",
    "title",
    "goal",
    "when",
    "steps",
    "breaker",
    "resources",
];
const STATE_KEYS: [&str; 9] = [
    "schema_version",
    "stack",
    "state",
    "consecutive_failures",
    "opened_at",
    "trips",
    "closes",
    "last_run_at",
    "last_outcome",
];
/// The most digits Python writes an `int` with.
const MAX_DIGITS: usize = 4300;
/// `datetime.max`, in seconds since 1970.
const LAST_SECOND: i64 = 253_402_300_799;
#[cfg(target_arch = "aarch64")]
const NO_FOLLOW: i32 = 0o100_000;
#[cfg(not(target_arch = "aarch64"))]
const NO_FOLLOW: i32 = 0o400_000;

const STACKS_ARGUMENT: Argument = Argument::option("--stacks");
const REGISTRY_ARGUMENT: Argument = Argument::option("--registry");
const STACK_ARGUMENT: Argument = Argument::option("--stack").required();

const fn command(arguments: &'static [Argument]) -> Parser {
    Parser {
        abbreviates: true,
        arguments,
        exclusive: &[],
        one_required: false,
        commands: &[],
    }
}

static PARSER: Parser = Parser {
    abbreviates: false,
    arguments: &[Argument::option("--repo"), Argument::flag("--self-test")],
    exclusive: &[],
    one_required: false,
    commands: &[
        ("validate", command(&[STACKS_ARGUMENT, REGISTRY_ARGUMENT])),
        ("list", command(&[STACKS_ARGUMENT, REGISTRY_ARGUMENT])),
        (
            "plan",
            command(&[STACK_ARGUMENT, STACKS_ARGUMENT, REGISTRY_ARGUMENT]),
        ),
        (
            "check",
            command(&[
                STACK_ARGUMENT,
                Argument::option("--now"),
                STACKS_ARGUMENT,
                REGISTRY_ARGUMENT,
                Argument::option("--state-dir"),
            ]),
        ),
        (
            "record",
            command(&[
                STACK_ARGUMENT,
                Argument::option("--results").required(),
                Argument::option("--now"),
                STACKS_ARGUMENT,
                REGISTRY_ARGUMENT,
                Argument::option("--state-dir"),
            ]),
        ),
        (
            "state",
            command(&[STACK_ARGUMENT, Argument::option("--state-dir")]),
        ),
    ],
};

/// A string as Python holds it: JSON can write lone surrogates, and a path can hold them.
type Text = Vec<u32>;

/// How a command fails, with what it says.
enum Failed {
    /// A `StackError`: exit 1, with the message as JSON.
    Stack(Text),
    /// Exit 2, with the message as JSON.
    Usage(Text),
    /// Exit 1, where the script ends in a traceback.
    Broken(String),
}

impl From<Refusal> for Failed {
    fn from(refusal: Refusal) -> Self {
        match refusal {
            Refusal::Said(message) => Self::Stack(message),
            Refusal::Broken(why) => Self::Broken(why),
        }
    }
}

/// What a command prints and how it ends.
struct Answer {
    report: Loaded,
    code: u8,
}

fn points(text: &str) -> Text {
    text.chars().map(u32::from).collect()
}

fn join(parts: &[&[u32]]) -> Text {
    parts.concat()
}

fn quoted(text: &[u32]) -> Text {
    let mut out = Vec::new();
    pyread::quote(text, &mut out);
    out
}

fn decoded(path: &Path) -> Text {
    pytext::decode(path.as_os_str().as_bytes())
}

fn object<const N: usize>(entries: [(&str, Loaded); N]) -> Loaded {
    Loaded::Object(
        entries
            .into_iter()
            .map(|(key, value)| (points(key), value))
            .collect(),
    )
}

fn string(value: &[u32]) -> Loaded {
    Loaded::Str(value.to_vec())
}

fn strings<'a>(values: impl IntoIterator<Item = &'a [u32]>) -> Loaded {
    Loaded::Array(values.into_iter().map(string).collect())
}

fn count(number: usize) -> Loaded {
    Loaded::Int(number.to_string())
}

fn cannot(path: &Path) -> Failed {
    let shown = args::printable(path.as_os_str().as_bytes());
    Failed::Broken(format!("cannot look at {shown}"))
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
    let Some(command) = given.command else {
        args::warn(HELP);
        return ExitCode::from(args::USAGE);
    };
    let (message, code) = match answer(command, &given) {
        Ok(Answer { report, code }) => {
            let printed = args::print(&pyjson::dumps_indented(&report));
            return if code == 0 {
                printed
            } else {
                ExitCode::from(code)
            };
        }
        Err(Failed::Stack(message)) => (message, args::FAILED),
        Err(Failed::Usage(message)) => (message, args::USAGE),
        Err(Failed::Broken(why)) => {
            args::warn(&format!("{COMMAND}: error: {why}"));
            return ExitCode::from(args::FAILED);
        }
    };
    args::warn(&pyjson::dumps_line(&object([("error", string(&message))])));
    ExitCode::from(code)
}

/// Where a command reads from.
struct Places<'a> {
    repo: PathBuf,
    stacks: Option<&'a [u8]>,
    registry: Option<&'a [u8]>,
}

fn answer(command: &str, given: &Given<'_>) -> Result<Answer, Failed> {
    let written = given.last("--repo").unwrap_or(b".");
    let repo = files::resolve(&files::pure(written)).map_err(|path| cannot(&path))?;
    if !files::is_dir(&repo).map_err(|path| cannot(&path))? {
        let message = join(&[
            &points("repo is not a directory: "),
            &pytext::decode(written),
        ]);
        return Err(Failed::Usage(message));
    }
    // As the script reads them, an empty value is no value.
    let value = |name| given.last(name).filter(|value| !value.is_empty());
    let places = Places {
        repo,
        stacks: value("--stacks"),
        registry: value("--registry"),
    };
    let stack = pytext::decode(given.last("--stack").unwrap_or_default());
    match command {
        "validate" => validate(&places),
        "list" => listing(&places),
        "plan" => Ok(Answer {
            report: plan(&places, &stack)?.report,
            code: 0,
        }),
        "check" => check(&places, &stack, given.last("--now"), value("--state-dir")),
        "record" => record(
            &places,
            &stack,
            given.last("--results").unwrap_or_default(),
            given.last("--now"),
            value("--state-dir"),
        ),
        _ => {
            let state_dir = state_dir(&places.repo, value("--state-dir"))?;
            let state = load_breaker(&state_dir, &stack)?;
            let mut shown = state;
            shown.remove(&points("schema_version"));
            shown.insert(points("stack"), string(&stack));
            Ok(Answer {
                report: Loaded::Object(shown),
                code: 0,
            })
        }
    }
}

// The stacks.

struct Stacks {
    /// The valid stacks with their ids, sorted by id.
    valid: Vec<(Text, Loaded)>,
    /// Each problem as the file it is in and what it is.
    errors: Vec<(Text, Text)>,
    tools: BTreeMap<Text, Tool>,
}

/// `_is_safe_rel`: relative, with no `.`, `..` or empty part and no backslash.
fn is_safe_rel(path: &[u32]) -> bool {
    let (slash, dot) = (u32::from('/'), u32::from('.'));
    !path.is_empty()
        && path == strip_points(path)
        && !path.contains(&u32::from('\\'))
        && path
            .split(|&point| point == slash)
            .all(|part| !(part.is_empty() || part == [dot] || part == [dot, dot]))
}

/// Whether a repository path leads to a file inside the repository.
fn resolves(repo: &Path, rel: &[u32]) -> Result<bool, Failed> {
    if !is_safe_rel(rel) {
        return Ok(false);
    }
    // A name that Python can't hand to the system is no file.
    let Some(bytes) = pytext::encode(rel).filter(|bytes| !bytes.contains(&0)) else {
        return Ok(false);
    };
    let target = files::resolve(&files::join(repo, &bytes)).map_err(|path| cannot(&path))?;
    if !target.starts_with(repo) {
        return Ok(false);
    }
    files::is_file(&target).map_err(|path| cannot(&path))
}

fn kind_matches(kind: &str, path: &[u32]) -> bool {
    let starts = |prefix: &str| path.starts_with(&points(prefix));
    let ends = |suffix: &str| path.ends_with(&points(suffix));
    let holds = |part: &str| {
        let part = points(part);
        path.windows(part.len()).any(|window| window == part)
    };
    match kind {
        "gsd-workflow" => starts("gsd-core/") && ends(".md"),
        "pstack-playbook" => starts("plugins/pstack/") && holds("/playbooks/") && ends(".md"),
        "cursor-skill" => starts("plugins/") && ends("/SKILL.md"),
        "superpowers-skill" => starts("superpowers/skills/") && ends("/SKILL.md"),
        _ => false,
    }
}

/// Whether a JSON value is an `int` from `low` to `high`.
fn int_within(value: Option<&Loaded>, low: u64, high: u64) -> bool {
    integer(value).is_some_and(|number| number >= Int::from(low) && number <= Int::from(high))
}

/// The keys of an object that aren't among those known, joined as the messages list them.
fn unknown_keys(entries: &BTreeMap<Text, Loaded>, known: &[&str]) -> Option<Text> {
    let extra: Vec<&[u32]> = entries
        .keys()
        .map(Vec::as_slice)
        .filter(|key| !known.iter().any(|known| *key == points(known)))
        .collect();
    (!extra.is_empty()).then(|| extra.join(&points(", ")[..]))
}

struct Check<'a> {
    repo: &'a Path,
    tools: &'a BTreeMap<Text, Tool>,
    errors: Vec<Text>,
    /// The step each tool named so far is in.
    seen: BTreeMap<Text, usize>,
}

impl Check<'_> {
    fn say(&mut self, place: &str, what: &str) {
        self.errors.push(points(&format!("{place}{what}")));
    }

    /// A message with one string from the stack or the registry between quotes.
    fn name(&mut self, place: &str, before: &str, name: &[u32], after: &str) {
        self.errors.push(join(&[
            &points(&format!("{place}{before} '")),
            name,
            &points(&format!("'{after}")),
        ]));
    }

    fn lanes(&mut self, lanes: &Loaded, place: &str, index: usize) -> Result<(), Failed> {
        let names = list(Some(lanes));
        if !(1..=9).contains(&names.len()) {
            self.say(place, ".lanes: must be a list of 1..9 tool names");
            return Ok(());
        }
        let tools = self.tools;
        for (lane, name) in names.iter().enumerate() {
            let label = format!("{place}.lanes[{lane}]");
            let Some(name) = text(Some(name)).filter(|name| !name.is_empty()) else {
                self.say(&label, ": must be a non-empty tool name");
                continue;
            };
            let Some(tool) = tools.get(name) else {
                self.name(&label, ": unknown tool", name, "");
                continue;
            };
            if let Some(&step) = self.seen.get(name) {
                self.name(
                    &label,
                    ": duplicate tool",
                    name,
                    &format!(" (also steps[{step}])"),
                );
                continue;
            }
            self.seen.insert(name.to_vec(), index);
            let workbook = points("/playbooks/");
            if !tool.playbooks.iter().any(|path| {
                path.windows(workbook.len())
                    .any(|window| window == workbook)
            }) {
                self.name(&label, ": tool", name, " owns no steps-playbook workbook");
            }
            for playbook in &tool.playbooks {
                if !resolves(self.repo, playbook)? {
                    self.name(&label, ": playbook", playbook, " does not resolve");
                }
            }
        }
        Ok(())
    }

    fn step(&mut self, step: &Loaded, index: usize) -> Result<(), Failed> {
        let place = format!("steps[{index}]");
        let Loaded::Object(entries) = step else {
            self.say(&place, ": must be an object with 'tool' and 'role'");
            return Ok(());
        };
        if let Some(extra) = unknown_keys(entries, &["tool", "role", "lanes"]) {
            self.errors.push(join(&[
                &points(&format!("{place}: unknown key(s): ")),
                &extra,
            ]));
        }
        for key in ["tool", "role"] {
            if field(step, key).is_none() {
                self.say(&place, &format!(": missing '{key}'"));
            }
        }
        if let Some(named) = field(step, "tool") {
            self.tool(named, &format!("{place}.tool"), index)?;
        }
        if let Some(lanes) = field(step, "lanes") {
            self.lanes(lanes, &place, index)?;
        }
        if let Some(role) = field(step, "role")
            && !is_text(role, 40)
        {
            self.say(
                &place,
                ".role: must be a non-empty string of at most 40 characters",
            );
        }
        Ok(())
    }

    fn tool(&mut self, named: &Loaded, place: &str, index: usize) -> Result<(), Failed> {
        let Some(name) = text(Some(named)).filter(|name| !name.is_empty()) else {
            self.say(place, ": must be a non-empty tool name");
            return Ok(());
        };
        let tools = self.tools;
        let Some(tool) = tools.get(name) else {
            self.name(place, ": unknown tool", name, "");
            return Ok(());
        };
        if let Some(&step) = self.seen.get(name) {
            self.name(
                place,
                ": duplicate tool",
                name,
                &format!(" (also steps[{step}])"),
            );
            return Ok(());
        }
        self.seen.insert(name.to_vec(), index);
        let task = tool
            .ww_task
            .as_ref()
            .is_some_and(|task| !strip_points(task).is_empty());
        if tool.playbooks.is_empty() && tool.artefacts.is_empty() && !task {
            self.name(place, ": tool", name, " declares no verification leg");
        }
        for playbook in &tool.playbooks {
            if !resolves(self.repo, playbook)? {
                self.name(place, ": playbook", playbook, " does not resolve");
            }
        }
        Ok(())
    }

    fn resources(&mut self, resources: &Loaded) -> Result<(), Failed> {
        let given = match resources {
            Loaded::Array(given) if given.len() <= 20 => given,
            _ => {
                self.say("resources", ": must be a list of at most 20 resources");
                return Ok(());
            }
        };
        let mut paths: BTreeMap<&[u32], usize> = BTreeMap::new();
        for (index, resource) in given.iter().enumerate() {
            let place = format!("resources[{index}]");
            let Loaded::Object(entries) = resource else {
                self.say(&place, ": must be an object with 'kind' and 'path'");
                continue;
            };
            if let Some(extra) = unknown_keys(entries, &["kind", "path"]) {
                self.errors.push(join(&[
                    &points(&format!("{place}: unknown key(s): ")),
                    &extra,
                ]));
            }
            for key in ["kind", "path"] {
                if field(resource, key).is_none() {
                    self.say(&place, &format!(": missing '{key}'"));
                }
            }
            let kind = field(resource, "kind").and_then(|kind| {
                KINDS
                    .into_iter()
                    .find(|known| text(Some(kind)) == Some(points(known).as_slice()))
            });
            if field(resource, "kind").is_some() && kind.is_none() {
                self.say(
                    &place,
                    &format!(".kind: must be one of {}", KINDS.join(", ")),
                );
            }
            let Some(path) = field(resource, "path") else {
                continue;
            };
            let Some(path) = text(Some(path)).filter(|path| is_safe_rel(path)) else {
                self.say(
                    &place,
                    ".path: must be a repo-relative path without '.' or '..'",
                );
                continue;
            };
            if let Some(kind) = kind.filter(|kind| !kind_matches(kind, path)) {
                self.say(&place, &format!(".path: does not match kind '{kind}'"));
            } else if let Some(&first) = paths.get(path) {
                self.name(
                    &place,
                    ".path: duplicate resource",
                    path,
                    &format!(" (also resources[{first}])"),
                );
            } else if !resolves(self.repo, path)? {
                self.name(
                    &place,
                    ".path: does not resolve to a file under the repo:",
                    path,
                    "",
                );
            } else {
                paths.insert(path, index);
            }
        }
        Ok(())
    }
}

/// `_text`: a string with no space around it, not empty and not longer than `most`.
fn is_text(value: &Loaded, most: usize) -> bool {
    text(Some(value))
        .is_some_and(|text| !text.is_empty() && text == strip_points(text) && text.len() <= most)
}

/// Every validation error of one stack resource.
fn stack_errors(
    stack: &Loaded,
    stem: &[u32],
    repo: &Path,
    tools: &BTreeMap<Text, Tool>,
) -> Result<Vec<Text>, Failed> {
    let Loaded::Object(entries) = stack else {
        return Ok(vec![points("stack: must be a JSON object")]);
    };
    let mut check = Check {
        repo,
        tools,
        errors: Vec::new(),
        seen: BTreeMap::new(),
    };
    if let Some(extra) = unknown_keys(entries, &TOP_KEYS) {
        check
            .errors
            .push(join(&[&points("stack: unknown key(s): "), &extra]));
    }
    for key in TOP_KEYS {
        if field(stack, key).is_none() {
            check.say(key, ": required field is missing");
        }
    }
    if let Some(version) = field(stack, "schema_version")
        && !int_within(Some(version), 1, 1)
    {
        check.say("schema_version", ": must be 1");
    }
    if let Some(id) = field(stack, "id") {
        match text(Some(id)).filter(|id| is_kebab(id) && id.len() <= 64) {
            None => check.say(
                "id",
                ": must be a kebab-case identifier of at most 64 characters",
            ),
            Some(id) if id != stem => check.name("id", ": must match the file name", stem, ""),
            Some(_) => {}
        }
    }
    for (key, most) in [("title", 200), ("goal", 500), ("when", 300)] {
        if let Some(value) = field(stack, key)
            && !is_text(value, most)
        {
            check.say(
                key,
                &format!(": must be a non-empty string of at most {most} characters"),
            );
        }
    }
    if let Some(steps) = field(stack, "steps") {
        let given = list(Some(steps));
        if (1..=12).contains(&given.len()) {
            for (index, step) in given.iter().enumerate() {
                check.step(step, index)?;
            }
        } else {
            check.say("steps", ": must be a non-empty list of at most 12 steps");
        }
    }
    if let Some(breaker) = field(stack, "breaker") {
        if let Loaded::Object(entries) = breaker {
            if let Some(extra) = unknown_keys(entries, &["failure_threshold", "cooldown_seconds"]) {
                check
                    .errors
                    .push(join(&[&points("breaker: unknown key(s): "), &extra]));
            }
            if !int_within(field(breaker, "failure_threshold"), 1, 20) {
                check.say("breaker.failure_threshold", ": must be an integer 1..20");
            }
            if !int_within(field(breaker, "cooldown_seconds"), 0, 604_800) {
                check.say("breaker.cooldown_seconds", ": must be an integer 0..604800");
            }
        } else {
            check.say("breaker", ": must be an object");
        }
    }
    if let Some(resources) = field(stack, "resources") {
        check.resources(resources)?;
    }
    Ok(check.errors)
}

/// The names that `glob("*.json")` finds, in the order of Python's strings.
fn stack_files(directory: &Path) -> Result<Vec<(Text, Vec<u8>)>, Failed> {
    match files::sorted_names(directory) {
        Ok(mut names) => {
            names.retain(|(_, name)| name.ends_with(b".json"));
            Ok(names)
        }
        // `glob` passes over a folder it may not list.
        Err(error) if error.kind() == io::ErrorKind::PermissionDenied => Ok(Vec::new()),
        Err(_) => Err(cannot(directory)),
    }
}

fn load_stacks(places: &Places<'_>) -> Result<Stacks, Failed> {
    let registry = match places.registry {
        Some(path) => files::pure(path),
        None => files::join(&places.repo, REGISTRY.as_bytes()),
    };
    let mut stacks = Stacks {
        valid: Vec::new(),
        errors: Vec::new(),
        tools: BTreeMap::new(),
    };
    stacks.tools = match tool_registry::load(&registry) {
        Ok(tools) => tools,
        Err(Refusal::Said(why)) => {
            stacks.errors.push((points("<registry>"), why));
            return Ok(stacks);
        }
        Err(Refusal::Broken(why)) => return Err(Failed::Broken(why)),
    };
    let directory = match places.stacks {
        Some(path) => files::pure(path),
        None => files::join(&places.repo, STACKS.as_bytes()),
    };
    if !files::is_dir(&directory).map_err(|path| cannot(&path))? {
        let why = join(&[
            &points("stacks directory not found: "),
            &decoded(&directory),
        ]);
        stacks.errors.push((points("<stacks>"), why));
        return Ok(stacks);
    }
    let mut seen: BTreeMap<Text, Text> = BTreeMap::new();
    for (label, name) in stack_files(&directory)? {
        let path = files::join(&directory, &name);
        let data = match pyread::read_json(&path) {
            Ok(Ok(data)) => data,
            Ok(Err(why)) => {
                let why = join(&[&points("unreadable or not valid JSON: "), &why]);
                stacks.errors.push((label, why));
                continue;
            }
            Err(_) => return Err(Failed::Broken("a stack is nested too deeply".to_owned())),
        };
        // `Path.stem`, where a name that is all suffix has none.
        let stem = match label.len().checked_sub(5) {
            Some(end) if end > 0 => &label[..end],
            _ => &label[..],
        };
        let problems = stack_errors(&data, stem, &places.repo, &stacks.tools)?;
        if !problems.is_empty() {
            stacks
                .errors
                .extend(problems.into_iter().map(|problem| (label.clone(), problem)));
            continue;
        }
        let id = text(field(&data, "id")).unwrap_or_default().to_vec();
        if let Some(first) = seen.get(&id) {
            let why = join(&[
                &points("id: duplicate stack id '"),
                &id,
                &points("' (also "),
                first,
                &points(")"),
            ]);
            stacks.errors.push((label, why));
            continue;
        }
        seen.insert(id.clone(), label);
        stacks.valid.push((id, data));
    }
    stacks.valid.sort_by(|a, b| a.0.cmp(&b.0));
    Ok(stacks)
}

/// The errors as one line.
fn all_errors(start: &str, errors: &[(Text, Text)]) -> Text {
    let each: Vec<Text> = errors
        .iter()
        .map(|(stack, error)| join(&[stack, &points(": "), error]))
        .collect();
    join(&[&points(start), &each.join(&points("; ")[..])])
}

fn validate(places: &Places<'_>) -> Result<Answer, Failed> {
    let stacks = load_stacks(places)?;
    let ok = stacks.errors.is_empty();
    let errors = stacks
        .errors
        .iter()
        .map(|(stack, error)| object([("error", string(error)), ("stack", string(stack))]));
    let report = object([
        ("count", count(stacks.valid.len())),
        ("errors", Loaded::Array(errors.collect())),
        ("ok", Loaded::Bool(ok)),
        (
            "stacks",
            strings(stacks.valid.iter().map(|(id, _)| id.as_slice())),
        ),
    ]);
    Ok(Answer {
        report,
        code: u8::from(!ok),
    })
}

fn listing(places: &Places<'_>) -> Result<Answer, Failed> {
    let stacks = load_stacks(places)?;
    if !stacks.errors.is_empty() {
        return Err(Failed::Stack(all_errors(
            "stacks invalid: ",
            &stacks.errors,
        )));
    }
    let rows: Vec<Loaded> = stacks
        .valid
        .iter()
        .map(|(id, stack)| {
            let of = |key| field(stack, key).cloned().unwrap_or(Loaded::Null);
            let steps = list(field(stack, "steps"))
                .iter()
                .map(|step| field(step, "tool").cloned().unwrap_or(Loaded::Null));
            object([
                ("breaker", of("breaker")),
                ("id", string(id)),
                ("steps", Loaded::Array(steps.collect())),
                ("title", of("title")),
                ("when", of("when")),
            ])
        })
        .collect();
    let report = object([
        ("count", count(rows.len())),
        ("stacks", Loaded::Array(rows)),
    ]);
    Ok(Answer { report, code: 0 })
}

// The plan.

struct Plan {
    report: Loaded,
    /// The tool of each step, in order.
    tools: Vec<Text>,
    threshold: Int,
    cooldown: i64,
}

fn plan(places: &Places<'_>, id: &[u32]) -> Result<Plan, Failed> {
    let stacks = load_stacks(places)?;
    if !stacks.errors.is_empty() {
        return Err(Failed::Stack(all_errors(
            "stack set invalid: ",
            &stacks.errors,
        )));
    }
    let Some((_, stack)) = stacks.valid.iter().find(|(known, _)| known == id) else {
        return Err(Failed::Stack(join(&[
            &points("unknown stack "),
            &quoted(id),
        ])));
    };
    let (overlay, warnings) = superpowers::load(&places.repo)?;
    let mut tools = Vec::new();
    let mut steps = Vec::new();
    for (index, step) in list(field(stack, "steps")).iter().enumerate() {
        let named = |name: &[u32]| -> BTreeMap<Text, Loaded> {
            let mut row = BTreeMap::from([(points("tool"), string(name))]);
            if let Some(tool) = stacks.tools.get(name) {
                row.insert(points("workflow"), string(&tool.workflow));
                row.insert(points("state_dir"), string(&tool.state_dir));
                row.insert(
                    points("workbooks"),
                    strings(tool.playbooks.iter().map(Vec::as_slice)),
                );
            }
            row
        };
        let apply = |row: &mut BTreeMap<Text, Loaded>, name: &[u32]| {
            let applied = overlay
                .as_ref()
                .map_or_else(Vec::new, |overlay| overlay.skills_for(name));
            if !applied.is_empty() {
                row.insert(points("superpowers"), strings(applied));
            }
        };
        let name = text(field(step, "tool")).unwrap_or_default();
        let mut row = named(name);
        row.insert(points("index"), count(index + 1));
        row.insert(
            points("role"),
            field(step, "role").cloned().unwrap_or(Loaded::Null),
        );
        if let Some(tool) = stacks.tools.get(name) {
            row.insert(
                points("artefacts"),
                strings(tool.artefacts.iter().map(Vec::as_slice)),
            );
            row.insert(
                points("ww_task"),
                tool.ww_task.as_deref().map_or(Loaded::Null, string),
            );
        }
        if let Some(lanes) = field(step, "lanes") {
            let lanes = list(Some(lanes))
                .iter()
                .filter_map(|lane| text(Some(lane)))
                .map(|lane| {
                    let mut row = named(lane);
                    apply(&mut row, lane);
                    Loaded::Object(row)
                });
            row.insert(points("lanes"), Loaded::Array(lanes.collect()));
        }
        apply(&mut row, name);
        tools.push(name.to_vec());
        steps.push(Loaded::Object(row));
    }
    let of = |key| field(stack, key).cloned().unwrap_or(Loaded::Null);
    let breaker = of("breaker");
    let number = |key| integer(field(&breaker, key)).map(|number| number.to_string());
    let threshold = number("failure_threshold")
        .and_then(|number| Int::read(number.as_bytes()))
        .unwrap_or_else(|| Int::from(1));
    let cooldown = number("cooldown_seconds")
        .and_then(|number| number.parse().ok())
        .unwrap_or_default();
    let head = object([
        ("goal", of("goal")),
        ("id", of("id")),
        ("title", of("title")),
        ("when", of("when")),
    ]);
    let resources = of("resources");
    let mut report = BTreeMap::from([
        (points("breaker"), breaker),
        (points("resources"), resources),
        (points("stack"), head),
        (points("steps"), Loaded::Array(steps)),
    ]);
    if !warnings.is_empty() {
        report.insert(
            points("warnings"),
            strings(warnings.iter().map(Vec::as_slice)),
        );
    }
    Ok(Plan {
        report: Loaded::Object(report),
        tools,
        threshold,
        cooldown,
    })
}

// Times.

/// Why a value is no UTC time.
enum NoTime {
    /// It isn't written as `YYYY-MM-DDTHH:MM:SSZ`.
    Shape,
    /// It is, but `strptime` turns it away.
    Date,
}

/// The seconds since 1970 of a strict UTC time, read as `TIME_RE` and then `strptime` read it.
fn parse_time(value: &[u32]) -> Result<i64, NoTime> {
    let text = value.strip_suffix(&[u32::from('\n')]).unwrap_or(value);
    let number = |point: u32| {
        char::from_u32(point)
            .filter(|&c| is_decimal(c))
            .map(|c| digit(c) as i64)
    };
    let shaped = text.len() == 20
        && text.iter().enumerate().all(|(at, &point)| match at {
            4 | 7 => point == u32::from('-'),
            10 => point == u32::from('T'),
            13 | 16 => point == u32::from(':'),
            19 => point == u32::from('Z'),
            _ => number(point).is_some(),
        });
    if !shaped {
        return Err(NoTime::Shape);
    }
    // A last line end passes the pattern and is then left over.
    if value.len() != text.len() {
        return Err(NoTime::Date);
    }
    let read = |from: usize, to: usize| {
        text[from..to]
            .iter()
            .filter_map(|&point| number(point))
            .fold(0, |sum, digit| sum * 10 + digit)
    };
    // `strptime` takes only ASCII for some digits of each field.
    let ascii =
        |at: usize, low: char, high: char| (u32::from(low)..=u32::from(high)).contains(&text[at]);
    let written = (ascii(5, '1', '1') && ascii(6, '0', '2')
        || ascii(5, '0', '0') && ascii(6, '1', '9'))
        && (ascii(8, '3', '3') && ascii(9, '0', '1')
            || ascii(8, '1', '2')
            || ascii(8, '0', '0') && ascii(9, '1', '9'))
        && (ascii(11, '2', '2') && ascii(12, '0', '3') || ascii(11, '0', '1'))
        && ascii(14, '0', '5')
        && ascii(17, '0', '5');
    let (year, month, day) = (read(0, 4), read(5, 7), read(8, 10));
    if !written || year == 0 || day > month_length(year, month) {
        return Err(NoTime::Date);
    }
    let clock = read(11, 13) * 3600 + read(14, 16) * 60 + read(17, 19);
    Ok(days(year, month, day) * 86_400 + clock)
}

/// The same, with what `parse_time` of the script says.
fn time(value: &[u32]) -> Result<i64, Text> {
    parse_time(value).map_err(|why| {
        let start = match why {
            NoTime::Shape => "time must be UTC YYYY-MM-DDTHH:MM:SSZ, got ",
            NoTime::Date => "invalid UTC time: ",
        };
        join(&[&points(start), &quoted(value)])
    })
}

/// `strftime` of a time, whose year glibc doesn't pad.
fn format_time(seconds: i64) -> String {
    let (year, month, day) = civil(seconds.div_euclid(86_400));
    let clock = seconds.rem_euclid(86_400);
    let (hour, minute, second) = (clock / 3600, clock / 60 % 60, clock % 60);
    format!("{year}-{month:02}-{day:02}T{hour:02}:{minute:02}:{second:02}Z")
}

/// `--now`, or the time it is.
fn now(given: Option<&[u8]>) -> Result<(Text, i64), Failed> {
    let written = match given {
        Some(given) => pytext::decode(given),
        None => {
            let since = SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .ok()
                .and_then(|since| i64::try_from(since.as_secs()).ok())
                .ok_or_else(|| Failed::Broken("the clock is before 1970".to_owned()))?;
            points(&format_time(since))
        }
    };
    let seconds = time(&written).map_err(Failed::Usage)?;
    Ok((written, seconds))
}

/// `opened_at` plus the cooldown, which `datetime` can't hold past year 9999.
fn after(opened: i64, cooldown: i64) -> Result<i64, Failed> {
    Some(opened + cooldown)
        .filter(|&at| at <= LAST_SECOND)
        .ok_or_else(|| Failed::Broken("the cooldown ends after year 9999".to_owned()))
}

// The breaker.

type State = BTreeMap<Text, Loaded>;

fn initial_state(id: &[u32]) -> State {
    let zero = || count(0);
    BTreeMap::from(
        [
            ("schema_version", count(1)),
            ("stack", string(id)),
            ("state", Loaded::Str(points("closed"))),
            ("consecutive_failures", zero()),
            ("opened_at", Loaded::Null),
            ("trips", zero()),
            ("closes", zero()),
            ("last_run_at", Loaded::Null),
            ("last_outcome", Loaded::Null),
        ]
        .map(|(key, value)| (points(key), value)),
    )
}

fn is_word(value: Option<&Loaded>, words: &[&str]) -> bool {
    words
        .iter()
        .any(|word| text(value) == Some(points(word).as_slice()))
}

/// Every problem with a stored breaker state.
fn state_errors(state: &Loaded, id: &[u32]) -> Vec<Text> {
    let Loaded::Object(entries) = state else {
        return vec![points("breaker state: must be a JSON object")];
    };
    let mut errors = Vec::new();
    if let Some(extra) = unknown_keys(entries, &STATE_KEYS) {
        errors.push(join(&[&points("breaker state: unknown key(s): "), &extra]));
    }
    let say = |errors: &mut Vec<Text>, what: &str| {
        errors.push(points(&format!("breaker state: {what}")));
    };
    for key in STATE_KEYS {
        if field(state, key).is_none() {
            say(&mut errors, &format!("missing '{key}'"));
        }
    }
    let given = |key| field(state, key);
    if given("schema_version").is_some() && !int_within(given("schema_version"), 1, 1) {
        say(&mut errors, "schema_version must be 1");
    }
    if given("stack").is_some() && text(given("stack")) != Some(id) {
        errors.push(join(&[
            &points("breaker state: stack must be '"),
            id,
            &points("'"),
        ]));
    }
    if given("state").is_some() && !is_word(given("state"), &["closed", "open", "half_open"]) {
        say(&mut errors, "state must be one of closed, open, half_open");
    }
    for key in ["consecutive_failures", "trips", "closes"] {
        if given(key).is_some() && integer(given(key)).is_none_or(|number| number < Int::from(0)) {
            say(&mut errors, &format!("{key} must be an integer >= 0"));
        }
    }
    let unset = |value: Option<&Loaded>| matches!(value, None | Some(Loaded::Null));
    for key in ["opened_at", "last_run_at"] {
        if !unset(given(key)) && !text(given(key)).is_some_and(|at| parse_time(at).is_ok()) {
            say(
                &mut errors,
                &format!("{key} must be null or a UTC timestamp"),
            );
        }
    }
    if !unset(given("last_outcome")) && !is_word(given("last_outcome"), &["pass", "fail"]) {
        say(&mut errors, "last_outcome must be null, 'pass' or 'fail'");
    }
    if is_word(given("state"), &["open"]) && text(given("opened_at")).is_none() {
        say(&mut errors, "an open breaker needs opened_at");
    }
    errors
}

fn state_dir(repo: &Path, given: Option<&[u8]>) -> Result<PathBuf, Failed> {
    match given {
        Some(given) => files::resolve(&files::pure(given)).map_err(|path| cannot(&path)),
        None => Ok(files::join(repo, STATE.as_bytes())),
    }
}

/// The state file of a stack, refused where it would leave the state folder or is a symlink.
fn breaker_path(state_dir: &Path, id: &[u32]) -> Result<PathBuf, Failed> {
    let Some(name) = pytext::encode(id).filter(|_| is_kebab(id) && id.len() <= 64) else {
        return Err(Failed::Stack(join(&[
            &points("invalid stack id "),
            &quoted(id),
        ])));
    };
    let folder = files::join(state_dir, &name);
    let path = files::join(&folder, b"breaker.json");
    let root = files::resolve(state_dir).map_err(|path| cannot(&path))?;
    let held = files::resolve(&folder).map_err(|path| cannot(&path))?;
    if !held.starts_with(&root) {
        return Err(Failed::Stack(join(&[
            &points("breaker state escapes the state directory: "),
            &decoded(&path),
        ])));
    }
    match fs::symlink_metadata(&path) {
        Ok(found) if found.file_type().is_symlink() => Err(Failed::Stack(join(&[
            &points("breaker state path is a symlink: "),
            &decoded(&path),
        ]))),
        Err(error)
            if !matches!(
                error.kind(),
                io::ErrorKind::NotFound | io::ErrorKind::NotADirectory
            ) =>
        {
            Err(cannot(&path))
        }
        _ => Ok(path),
    }
}

/// The stored state of a stack's breaker, or the first state where there is none.
fn load_breaker(state_dir: &Path, id: &[u32]) -> Result<State, Failed> {
    let path = breaker_path(state_dir, id)?;
    let said = |start: &str, why: &[u32]| Failed::Stack(join(&[&points(start), why]));
    let data = match fs::read(&path) {
        Ok(data) => data,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(initial_state(id)),
        Err(error) => {
            return Err(said(
                "breaker state unreadable: ",
                &pyread::os_error(&error, &path),
            ));
        }
    };
    let read = pyread::decode(&data)
        .map_err(|_| Failed::Broken("the breaker state isn't UTF-8".to_owned()))?;
    let document = points(&read);
    let state = match pyjson::loads(&document) {
        Ok(state) => state,
        Err(LoadError::Malformed { message, at }) => {
            let why = points(&pyjson::explain(&document, &message, at));
            return Err(said("breaker state is not valid JSON: ", &why));
        }
        Err(LoadError::TooDeep) => {
            return Err(Failed::Broken(
                "the breaker state is nested too deeply".to_owned(),
            ));
        }
    };
    let problems = state_errors(&state, id);
    match state {
        Loaded::Object(state) if problems.is_empty() => Ok(state),
        _ => Err(said(
            "breaker state invalid: ",
            &problems.join(&points("; ")[..]),
        )),
    }
}

/// What the breaker says about a run at one time.
struct Admission {
    allowed: bool,
    probe: bool,
    state: &'static str,
    retry_at: Option<String>,
}

fn admission(state: &State, cooldown: i64, now: i64) -> Result<Admission, Failed> {
    let kind = text(state.get(&points("state")));
    let admit = |probe, state| Admission {
        allowed: true,
        probe,
        state,
        retry_at: None,
    };
    if kind == Some(points("half_open").as_slice()) {
        return Ok(admit(true, "half_open"));
    }
    if kind != Some(points("open").as_slice()) {
        return Ok(admit(false, "closed"));
    }
    let opened =
        time(text(state.get(&points("opened_at"))).unwrap_or_default()).map_err(Failed::Stack)?;
    let retry = after(opened, cooldown)?;
    Ok(if now >= retry {
        admit(true, "half_open")
    } else {
        Admission {
            allowed: false,
            probe: false,
            state: "open",
            retry_at: Some(format_time(retry)),
        }
    })
}

fn kept(state: &State, key: &str) -> Loaded {
    state.get(&points(key)).cloned().unwrap_or(Loaded::Null)
}

fn when(value: Option<&str>) -> Loaded {
    value.map_or(Loaded::Null, |value| Loaded::Str(points(value)))
}

fn check(
    places: &Places<'_>,
    id: &[u32],
    given: Option<&[u8]>,
    folder: Option<&[u8]>,
) -> Result<Answer, Failed> {
    let (_, now) = now(given)?;
    let plan = plan(places, id)?;
    let state_dir = state_dir(&places.repo, folder)?;
    let state = load_breaker(&state_dir, id)?;
    let admission = admission(&state, plan.cooldown, now)?;
    let report = object([
        ("allowed", Loaded::Bool(admission.allowed)),
        ("consecutive_failures", kept(&state, "consecutive_failures")),
        ("probe", Loaded::Bool(admission.probe)),
        ("retry_at", when(admission.retry_at.as_deref())),
        ("stack", string(id)),
        ("state", Loaded::Str(points(admission.state))),
    ]);
    Ok(Answer {
        report,
        code: if admission.allowed { 0 } else { 3 },
    })
}

/// Checks one run result against the steps of the stack and gives whether each passed.
fn results(id: &[u32], tools: &[Text], results: &Loaded) -> Result<Vec<bool>, Text> {
    let Loaded::Object(entries) = results else {
        return Err(points("results: must be a JSON object"));
    };
    if let Some(extra) = unknown_keys(entries, &["stack", "steps"]) {
        return Err(join(&[&points("results: unknown key(s): "), &extra]));
    }
    if field(results, "stack").is_some() && text(field(results, "stack")) != Some(id) {
        return Err(join(&[
            &points("results.stack: must be '"),
            id,
            &points("'"),
        ]));
    }
    let total = tools.len();
    let steps = list(field(results, "steps"));
    if steps.is_empty() || steps.len() > total {
        return Err(points(&format!(
            "results.steps: must be a non-empty list of at most {total} steps"
        )));
    }
    let mut passed = Vec::new();
    for ((position, item), tool) in steps.iter().enumerate().zip(tools) {
        let place = format!("results.steps[{position}]");
        let wrong = |what: &str| points(&format!("{place}{what}"));
        let Loaded::Object(entries) = item else {
            return Err(wrong(": must be an object"));
        };
        if let Some(extra) = unknown_keys(entries, &["index", "tool", "ok", "evidence", "run_id"]) {
            return Err(join(&[&wrong(": unknown key(s): "), &extra]));
        }
        for key in ["index", "tool", "ok"] {
            if field(item, key).is_none() {
                return Err(wrong(&format!(": missing '{key}'")));
            }
        }
        let number = position as u64 + 1;
        if !int_within(field(item, "index"), number, number) {
            return Err(wrong(&format!(".index: must be {number}")));
        }
        if text(field(item, "tool")) != Some(tool) {
            return Err(join(&[&wrong(".tool: must be '"), tool, &points("'")]));
        }
        let Some(&Loaded::Bool(ok)) = field(item, "ok") else {
            return Err(wrong(".ok: must be a boolean"));
        };
        let given = |key| field(item, key).filter(|value| !matches!(value, Loaded::Null));
        if let Some(evidence) = given("evidence")
            && text(Some(evidence)).is_none_or(|evidence| evidence.len() > 500)
        {
            return Err(wrong(
                ".evidence: must be a string of at most 500 characters",
            ));
        }
        if let Some(run) = given("run_id")
            && !text(Some(run)).is_some_and(|run| (1..=100).contains(&run.len()))
        {
            return Err(wrong(".run_id: must be a string of 1..100 characters"));
        }
        passed.push(ok);
    }
    if let Some(position) = passed.iter().take(passed.len() - 1).position(|&ok| !ok) {
        return Err(points(&format!(
            "results.steps[{position}].ok: false before the last step; a stack stops at the first \
             failure"
        )));
    }
    if passed.last() == Some(&true) && passed.len() < total {
        return Err(points(&format!(
            "results.steps: run is incomplete ({} of {total} steps and no failure)",
            passed.len()
        )));
    }
    Ok(passed)
}

/// A count of the breaker plus one.
fn one_more(state: &State, key: &str) -> Result<Int, Failed> {
    let more = integer(state.get(&points(key)))
        .unwrap_or_else(|| Int::from(0))
        .add(&Int::from(1));
    if more.to_string().len() > MAX_DIGITS {
        return Err(Failed::Broken(format!("{key} is too long to write")));
    }
    Ok(more)
}

/// The state after one admitted run, and what is said of it.
fn applied(
    plan: &Plan,
    id: &[u32],
    state: &State,
    passed: bool,
    probe: bool,
    now: i64,
) -> Result<(State, Loaded), Failed> {
    let mut new = state.clone();
    let set = |new: &mut State, key: &str, value: Loaded| {
        new.insert(points(key), value);
    };
    let word = |word: &str| Loaded::Str(points(word));
    if passed {
        if probe {
            let closes = one_more(state, "closes")?;
            set(&mut new, "closes", Loaded::Int(closes.to_string()));
        }
        set(&mut new, "state", word("closed"));
        set(&mut new, "consecutive_failures", count(0));
        set(&mut new, "opened_at", Loaded::Null);
    } else {
        let failures = one_more(state, "consecutive_failures")?;
        set(
            &mut new,
            "consecutive_failures",
            Loaded::Int(failures.to_string()),
        );
        if probe || failures >= plan.threshold {
            set(&mut new, "state", word("open"));
            set(&mut new, "opened_at", word(&format_time(now)));
            let trips = one_more(state, "trips")?;
            set(&mut new, "trips", Loaded::Int(trips.to_string()));
        } else {
            set(&mut new, "state", word("closed"));
            set(&mut new, "opened_at", Loaded::Null);
        }
    }
    set(&mut new, "last_run_at", word(&format_time(now)));
    set(
        &mut new,
        "last_outcome",
        word(if passed { "pass" } else { "fail" }),
    );
    let retry_at = if text(new.get(&points("state"))) == Some(points("open").as_slice()) {
        Some(format_time(after(now, plan.cooldown)?))
    } else {
        None
    };
    let verdict = object([
        ("admitted", Loaded::Bool(true)),
        ("closes", kept(&new, "closes")),
        ("consecutive_failures", kept(&new, "consecutive_failures")),
        ("opened_at", kept(&new, "opened_at")),
        ("outcome", kept(&new, "last_outcome")),
        ("passed", Loaded::Bool(passed)),
        ("probe", Loaded::Bool(probe)),
        ("retry_at", when(retry_at.as_deref())),
        ("stack", string(id)),
        ("state", kept(&new, "state")),
        ("trips", kept(&new, "trips")),
    ]);
    Ok((new, verdict))
}

/// `fsio.locked`: an exclusive `flock` on the file, for as long as what is returned is open.
fn locked(path: &Path) -> Result<File, Failed> {
    let unwritable = |error: io::Error, path: &Path| {
        Failed::Stack(join(&[
            &points("breaker state unwritable: "),
            &pyread::os_error(&error, path),
        ]))
    };
    files::make_dirs(&files::parent(path)).map_err(|(path, error)| unwritable(error, &path))?;
    let file = OpenOptions::new()
        .append(true)
        .create(true)
        .mode(0o666)
        .custom_flags(NO_FOLLOW)
        .open(path)
        .map_err(|error| unwritable(error, path))?;
    file.lock().map_err(|error| unwritable(error, path))?;
    Ok(file)
}

fn record(
    places: &Places<'_>,
    id: &[u32],
    file: &[u8],
    given: Option<&[u8]>,
    folder: Option<&[u8]>,
) -> Result<Answer, Failed> {
    let (_, now) = now(given)?;
    let plan = plan(places, id)?;
    let file = files::pure(file);
    let said = |start: &str, why: &[u32]| Failed::Stack(join(&[&points(start), why]));
    let data = fs::read(&file).map_err(|error| {
        said(
            "results file unreadable: ",
            &pyread::os_error(&error, &file),
        )
    })?;
    let read = pyread::decode(&data)
        .map_err(|_| Failed::Broken("the results file isn't UTF-8".to_owned()))?;
    let document = points(&read);
    let given = match pyjson::loads(&document) {
        Ok(given) => given,
        Err(LoadError::Malformed { message, at }) => {
            let why = points(&pyjson::explain(&document, &message, at));
            return Err(said("results file is not valid JSON: ", &why));
        }
        Err(LoadError::TooDeep) => {
            return Err(Failed::Broken(
                "the results file is nested too deeply".to_owned(),
            ));
        }
    };
    let steps = results(id, &plan.tools, &given).map_err(Failed::Stack)?;
    let state_dir = state_dir(&places.repo, folder)?;
    let path = breaker_path(&state_dir, id)?;
    let _lock = locked(&files::join(&files::parent(&path), b"breaker.lock"))?;
    let state = load_breaker(&state_dir, id)?;
    let admission = admission(&state, plan.cooldown, now)?;
    if !admission.allowed {
        let report = object([
            ("admitted", Loaded::Bool(false)),
            ("closes", kept(&state, "closes")),
            ("consecutive_failures", kept(&state, "consecutive_failures")),
            ("probe", Loaded::Bool(false)),
            ("retry_at", when(admission.retry_at.as_deref())),
            ("stack", string(id)),
            ("state", kept(&state, "state")),
            ("trips", kept(&state, "trips")),
        ]);
        return Ok(Answer { report, code: 3 });
    }
    let passed = steps.len() == plan.tools.len() && steps.iter().all(|&ok| ok);
    let (new, verdict) = applied(&plan, id, &state, passed, admission.probe, now)?;
    let new = Loaded::Object(new);
    // Checked again before it is written: a year before 1000 is written without its zeros, which
    // wouldn't read back.
    let problems = state_errors(&new, id);
    if !problems.is_empty() {
        return Err(said(
            "breaker state invalid: ",
            &problems.join(&points("; ")[..]),
        ));
    }
    let path = breaker_path(&state_dir, id)?;
    let written = pyjson::dumps_indented(&new) + "\n";
    files::atomic_write(&path, written.as_bytes(), Some(0o644), false).map_err(|error| {
        said(
            "breaker state unwritable: ",
            &pyread::os_error(&error, &path),
        )
    })?;
    Ok(Answer {
        report: verdict,
        code: 0,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn seconds(value: &str) -> Option<i64> {
        parse_time(&points(value)).ok()
    }

    #[test]
    fn times_as_strptime_reads_them() {
        assert_eq!(seconds("1970-01-02T00:00:01Z"), Some(86_401));
        assert_eq!(
            seconds("2024-02-29T23:59:59Z").map(format_time).as_deref(),
            Some("2024-02-29T23:59:59Z")
        );
        assert_eq!(
            seconds("0005-01-01T00:00:00Z").map(format_time).as_deref(),
            Some("5-01-01T00:00:00Z")
        );
        assert_eq!(seconds("9999-12-31T23:59:59Z"), Some(LAST_SECOND));
        for value in [
            "2025-02-29T00:00:00Z",
            "0000-01-01T00:00:00Z",
            "2026-01-01T24:00:00Z",
            "2026-01-01T00:00:60Z",
            "2026-01-01T00:00:00Z\n",
            "2026-01-01 00:00:00Z",
        ] {
            assert_eq!(seconds(value), None, "{value:?}");
        }
    }
}
