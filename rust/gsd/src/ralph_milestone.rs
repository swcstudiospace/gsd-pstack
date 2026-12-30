//! `ralph-milestone`, ported from `omp-plugin/scripts/ralph_milestone.py`: the state of a bounded
//! loop over the work units of one milestone, in `.gsd/ralph-milestone/state.json`. It hands out the
//! next unit and records that one is done; it never does the work itself.

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use sha2::{Digest, Sha256};

use crate::argparse::{Argument, Parser, Stop};
use crate::args;
use crate::files;
use crate::pyint::{self, Int};
use crate::pyjson::{self, LoadError, Loaded};
use crate::pyread;
use crate::pytext;

const COMMAND: &str = "gsd ralph-milestone";

const HELP: &str =
    "usage: gsd ralph-milestone init --milestone-id ID --goal TEXT --unit NAME [--unit NAME ...]
                                [--repo DIR] [--max-total N] [--stall-limit N]
       gsd ralph-milestone {step,complete,status} [--repo DIR]

Keeps the state of a bounded loop over a milestone's work units.
Exit codes: 0 ok or next, 2 usage or missing state, 3 BLOCKED, 4 COMPLETE.";

const fn command(arguments: &'static [Argument]) -> Parser {
    Parser {
        abbreviates: false,
        arguments,
        exclusive: &[],
        one_required: false,
        commands: &[],
    }
}

fn is_int(value: &[u8]) -> bool {
    pyint::parse(value).is_some()
}

static PARSER: Parser = Parser {
    abbreviates: false,
    arguments: &[Argument::flag("--self-test")],
    exclusive: &[],
    one_required: false,
    commands: &[
        (
            "init",
            command(&[
                Argument::option("--milestone-id").required(),
                Argument::option("--goal").required(),
                Argument::option("--unit").required(),
                Argument::option("--repo"),
                Argument::option("--max-total").typed(is_int),
                Argument::option("--stall-limit").typed(is_int),
            ]),
        ),
        ("step", command(&[Argument::option("--repo")])),
        ("complete", command(&[Argument::option("--repo")])),
        ("status", command(&[Argument::option("--repo")])),
    ],
};

const EXIT_BLOCKED: u8 = 3;
const EXIT_COMPLETE: u8 = 4;
const DEFAULT_MAX_TOTAL: u64 = 50;
const DEFAULT_STALL_LIMIT: u64 = 2;
const REQUIRED_KEYS: [&str; 6] = [
    "milestone_id",
    "goal",
    "plan_hash",
    "units",
    "pointer",
    "iteration",
];

/// How the script ends without its report.
#[derive(Debug)]
enum Failed {
    /// A `StateError`: exit 2.
    State(String),
    /// A traceback: exit 1.
    Broken(String),
}

impl From<PathBuf> for Failed {
    fn from(path: PathBuf) -> Self {
        Self::Broken(format!("{} can't be looked at", shown(&path)))
    }
}

fn broken(why: &str) -> Failed {
    Failed::Broken(format!("the state can't be used: {why}"))
}

fn shown(path: &Path) -> String {
    args::printable(path.as_os_str().as_encoded_bytes())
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
        return args::usage_error(COMMAND, "is required", b"a subcommand");
    };
    let repo = files::pure(given.last("--repo").unwrap_or(b"."));
    let state = files::join(&repo, b".gsd/ralph-milestone/state.json");
    let report = match command {
        "init" => init(
            &state,
            &Plan {
                milestone_id: given.last("--milestone-id").unwrap_or_default(),
                goal: given.last("--goal").unwrap_or_default(),
                units: given.all("--unit").collect(),
                max_total: given.last("--max-total"),
                stall_limit: given.last("--stall-limit"),
            },
        ),
        "step" => step(&state),
        "complete" => complete(&state),
        _ => load(&state).map(|state| (Loaded::Object(state), 0)),
    };
    let printed = report.and_then(|(report, code)| {
        within_limit(&report)?;
        Ok((pyjson::dumps_line(&report), code))
    });
    match printed {
        Ok((line, code)) => {
            let printed = args::print(&line);
            if printed == ExitCode::SUCCESS {
                ExitCode::from(code)
            } else {
                printed
            }
        }
        Err(failed) => {
            let (why, code) = match failed {
                Failed::State(why) => (why, args::USAGE),
                Failed::Broken(why) => (why, args::FAILED),
            };
            args::warn(&format!("{COMMAND}: error: {why}"));
            ExitCode::from(code)
        }
    }
}

type State = BTreeMap<Vec<u32>, Loaded>;

fn key(name: &str) -> Vec<u32> {
    name.chars().map(u32::from).collect()
}

fn text(value: &str) -> Loaded {
    Loaded::Str(key(value))
}

/// An integer as JSON holds it. Python refuses to write one of more than 4300 digits.
fn number(value: &Int) -> Loaded {
    Loaded::Int(value.to_string())
}

fn small(value: u64) -> Loaded {
    Loaded::Int(value.to_string())
}

fn set(state: &mut State, name: &str, value: Loaded) {
    state.insert(key(name), value);
}

/// `state[name]`, for a key that `load` has seen or a `KeyError`.
fn get<'a>(state: &'a State, name: &str) -> Result<&'a Loaded, Failed> {
    state.get(&key(name)).ok_or_else(|| broken(name))
}

/// `int(value)`.
fn int(value: &Loaded) -> Result<Int, Failed> {
    match value {
        Loaded::Int(digits) => Int::read(digits.as_bytes()),
        Loaded::Bool(value) => Some(Int::from(u64::from(*value))),
        Loaded::Float(number) if number.is_finite() => {
            Int::read(format!("{:.0}", number.trunc()).as_bytes())
        }
        Loaded::Str(points) => points
            .iter()
            .map(|&point| char::from_u32(point))
            .collect::<Option<String>>()
            .and_then(|written| Int::read(written.as_bytes())),
        _ => None,
    }
    .ok_or_else(|| broken("not a number"))
}

/// `int(state[name])`.
fn field(state: &State, name: &str) -> Result<Int, Failed> {
    int(get(state, name)?)
}

/// `int(state.get(name, default))`.
fn field_or(state: &State, name: &str, default: u64) -> Result<Int, Failed> {
    state.get(&key(name)).map_or(Ok(Int::from(default)), int)
}

/// `len(units)`.
fn count(units: &Loaded) -> Result<Int, Failed> {
    let count = match units {
        Loaded::Array(items) => items.len(),
        Loaded::Str(points) => points.len(),
        Loaded::Object(entries) => entries.len(),
        _ => return Err(broken("units has no length")),
    };
    Ok(Int::from(count as u64))
}

/// `units[pointer]`, where the pointer is below the count.
fn unit(units: &Loaded, pointer: &Int) -> Result<Loaded, Failed> {
    let missing = || broken("there is no unit at the pointer");
    let length = match units {
        Loaded::Array(items) => items.len(),
        Loaded::Str(points) => points.len(),
        _ => return Err(missing()),
    };
    // A negative index counts from the end.
    let at = if *pointer < Int::from(0) {
        pointer.add(&Int::from(length as u64))
    } else {
        pointer.clone()
    };
    let at: usize = at.to_string().parse().map_err(|_| missing())?;
    match units {
        Loaded::Array(items) => items.get(at).cloned(),
        Loaded::Str(points) => points.get(at).map(|&point| Loaded::Str(vec![point])),
        _ => None,
    }
    .ok_or_else(missing)
}

/// Whether every unit has been done.
fn done(state: &State) -> Result<bool, Failed> {
    Ok(field(state, "pointer")? >= count(get(state, "units")?)?)
}

/// `plan_hash + ":" + str(iteration)`, where the hash has to be a string.
fn resume_key(state: &State, iteration: &Int) -> Result<Loaded, Failed> {
    let Loaded::Str(hash) = get(state, "plan_hash")? else {
        return Err(broken("plan_hash is not a string"));
    };
    let mut joined = hash.clone();
    joined.extend(key(&format!(":{iteration}")));
    Ok(Loaded::Str(joined))
}

/// What every report of a step or a completion says.
fn payload(state: &State, status: &str) -> Result<State, Failed> {
    let iteration = field(state, "iteration")?;
    let resume = resume_key(state, &iteration)?;
    let units = get(state, "units")?;
    let pointer = field(state, "pointer")?;
    let length = count(units)?;
    let next = if pointer >= length {
        Loaded::Null
    } else {
        unit(units, &pointer)?
    };
    let mut report = State::new();
    set(&mut report, "status", text(status));
    set(&mut report, "plan_hash", get(state, "plan_hash")?.clone());
    set(&mut report, "iteration", number(&iteration));
    set(&mut report, "resume_key", resume);
    set(&mut report, "next_unit", next);
    set(
        &mut report,
        "remaining",
        number(&length.add(&pointer.negated())),
    );
    Ok(report)
}

fn finished(state: &State) -> Result<(Loaded, u8), Failed> {
    Ok((Loaded::Object(payload(state, "COMPLETE")?), EXIT_COMPLETE))
}

/// The report that asks for a person, for the cap or for a stall.
fn blocked(state: &State, reason: &str) -> Result<(Loaded, u8), Failed> {
    let mut report = payload(state, "BLOCKED")?;
    set(&mut report, "reason", text(reason));
    if reason == "stall" {
        set(&mut report, "stall", number(&field_or(state, "stall", 0)?));
        let limit = field_or(state, "stall_limit", DEFAULT_STALL_LIMIT)?;
        set(&mut report, "stall_limit", number(&limit));
    } else {
        let cap = field_or(state, "max_total", DEFAULT_MAX_TOTAL)?;
        set(&mut report, "max_total", number(&cap));
    }
    let mut ask = State::new();
    set(&mut ask, "action", text("yield"));
    set(&mut ask, "needs", text("human-approval"));
    set(&mut ask, "reason", text(reason));
    set(&mut ask, "resume_key", get(&report, "resume_key")?.clone());
    set(&mut report, "hitl", Loaded::Object(ask));
    Ok((Loaded::Object(report), EXIT_BLOCKED))
}

fn capped(state: &State) -> Result<bool, Failed> {
    Ok(field(state, "iteration")? > field_or(state, "max_total", DEFAULT_MAX_TOTAL)?)
}

/// Python refuses to write an integer of more than 4300 digits.
fn within_limit(value: &Loaded) -> Result<(), Failed> {
    match value {
        Loaded::Int(digits) if digits.trim_start_matches('-').len() > pyint::MOST_DIGITS => {
            Err(broken("a number has too many digits"))
        }
        Loaded::Array(items) => items.iter().try_for_each(within_limit),
        Loaded::Object(entries) => entries.values().try_for_each(within_limit),
        _ => Ok(()),
    }
}

fn save(path: &Path, state: &State) -> Result<(), Failed> {
    let state = Loaded::Object(state.clone());
    within_limit(&state)?;
    let mut written = pyjson::dumps_indented(&state);
    written.push('\n');
    files::atomic_write(path, written.as_bytes(), None, true)
        .map_err(|error| Failed::Broken(format!("the state can't be written: {error}")))
}

fn load(path: &Path) -> Result<State, Failed> {
    if !files::is_file(path)? {
        return Err(Failed::State(format!("missing state: {}", shown(path))));
    }
    let unreadable = || Failed::State(format!("unreadable state: {}", shown(path)));
    let data = match pyread::read_json(path) {
        Ok(Ok(data)) => data,
        Ok(Err(_)) | Err(LoadError::Malformed { .. }) => return Err(unreadable()),
        Err(LoadError::TooDeep) => return Err(broken("it is nested too deeply")),
    };
    let Loaded::Object(state) = data else {
        return Err(unreadable());
    };
    if let Some(missing) = REQUIRED_KEYS
        .iter()
        .find(|name| !state.contains_key(&key(name)))
    {
        return Err(Failed::State(format!(
            "incomplete state, missing {missing}: {}",
            shown(path)
        )));
    }
    Ok(state)
}

/// What `init` is given.
struct Plan<'a> {
    milestone_id: &'a [u8],
    goal: &'a [u8],
    units: Vec<&'a [u8]>,
    max_total: Option<&'a [u8]>,
    stall_limit: Option<&'a [u8]>,
}

fn is_blank(argument: &[u8]) -> bool {
    pytext::strip_points(&pytext::decode(argument)).is_empty()
}

fn init(path: &Path, plan: &Plan<'_>) -> Result<(Loaded, u8), Failed> {
    let refused = |why: &str| Err(Failed::State(why.to_owned()));
    if is_blank(plan.milestone_id) {
        return refused("milestone-id must not be empty");
    }
    if is_blank(plan.goal) {
        return refused("goal must not be empty");
    }
    let limit =
        |given: Option<&[u8]>, default: u64| given.map_or(Some(Int::from(default)), Int::read);
    let (Some(max_total), Some(stall_limit)) = (
        limit(plan.max_total, DEFAULT_MAX_TOTAL),
        limit(plan.stall_limit, DEFAULT_STALL_LIMIT),
    ) else {
        return Err(broken("not a number"));
    };
    if max_total < Int::from(1) {
        return refused("max-total must be at least 1");
    }
    if stall_limit < Int::from(1) {
        return refused("stall-limit must be at least 1");
    }
    let joined = [plan.milestone_id, plan.goal].concat();
    if std::str::from_utf8(plan.milestone_id).is_err() || std::str::from_utf8(plan.goal).is_err() {
        return Err(Failed::Broken(
            "the milestone and the goal have to be UTF-8".to_owned(),
        ));
    }
    let mut hash = format!("{:x}", Sha256::digest(&joined));
    hash.truncate(12);

    let string = |argument: &[u8]| Loaded::Str(pytext::decode(argument));
    let mut state = State::new();
    set(&mut state, "milestone_id", string(plan.milestone_id));
    set(&mut state, "goal", string(plan.goal));
    set(&mut state, "plan_hash", text(&hash));
    let units = plan.units.iter().map(|&unit| string(unit)).collect();
    set(&mut state, "units", Loaded::Array(units));
    set(&mut state, "completed", Loaded::Array(Vec::new()));
    set(&mut state, "pointer", small(0));
    set(&mut state, "iteration", small(1));
    set(&mut state, "max_total", number(&max_total));
    set(&mut state, "stall_limit", number(&stall_limit));
    set(&mut state, "stall", small(0));
    set(&mut state, "status", text("active"));
    set(&mut state, "resume_key", text(&format!("{hash}:1")));
    save(path, &state)?;
    Ok((Loaded::Object(state), 0))
}

fn step(path: &Path) -> Result<(Loaded, u8), Failed> {
    let mut state = load(path)?;
    if done(&state)? {
        return finished(&state);
    }
    if capped(&state)? {
        return blocked(&state, "cap");
    }
    let stall = field_or(&state, "stall", 0)?.add(&Int::from(1));
    set(&mut state, "stall", number(&stall));
    let resume = resume_key(&state, &field(&state, "iteration")?)?;
    set(&mut state, "resume_key", resume);
    save(path, &state)?;
    if stall >= field_or(&state, "stall_limit", DEFAULT_STALL_LIMIT)? {
        return blocked(&state, "stall");
    }
    Ok((Loaded::Object(payload(&state, "NEXT")?), 0))
}

/// `list(state["completed"])` where that is a dictionary.
fn keys_of_completed(path: &Path) -> Result<Vec<Loaded>, Failed> {
    let written = pyread::read_text(path).map_err(|_| broken("it can't be read again"))?;
    let points: Vec<u32> = written.chars().map(u32::from).collect();
    let keys = pyjson::member_keys(&points, "completed");
    Ok(keys.into_iter().map(Loaded::Str).collect())
}

fn complete(path: &Path) -> Result<(Loaded, u8), Failed> {
    let mut state = load(path)?;
    if done(&state)? {
        return finished(&state);
    }
    if capped(&state)? {
        return blocked(&state, "cap");
    }
    let units = get(&state, "units")?.clone();
    let pointer = field(&state, "pointer")?;
    let finished_unit = unit(&units, &pointer)?;
    let mut completed = match state.get(&key("completed")) {
        None => Vec::new(),
        Some(Loaded::Array(items)) => items.clone(),
        Some(Loaded::Str(points)) => points.iter().map(|&c| Loaded::Str(vec![c])).collect(),
        // Python lists a dictionary's keys in the order of the file.
        Some(Loaded::Object(_)) => keys_of_completed(path)?,
        Some(_) => return Err(broken("completed is not a list")),
    };
    completed.push(finished_unit.clone());
    set(&mut state, "completed", Loaded::Array(completed));
    let pointer = pointer.add(&Int::from(1));
    set(&mut state, "pointer", number(&pointer));
    let iteration = field(&state, "iteration")?.add(&Int::from(1));
    set(&mut state, "iteration", number(&iteration));
    set(&mut state, "stall", small(0));
    let resume = resume_key(&state, &iteration)?;
    set(&mut state, "resume_key", resume);
    let status = if pointer >= count(&units)? {
        "complete"
    } else {
        "active"
    };
    set(&mut state, "status", text(status));
    save(path, &state)?;
    let shown_status = if status == "complete" {
        "COMPLETE"
    } else {
        "NEXT"
    };
    let mut report = payload(&state, shown_status)?;
    set(&mut report, "completed_unit", finished_unit);
    set(&mut report, "stall", small(0));
    Ok((Loaded::Object(report), 0))
}
