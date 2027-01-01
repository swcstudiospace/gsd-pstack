//! `lifecycle-next`: the port of `omp-plugin/scripts/lifecycle_next.py`. From a `.planning/` tree it
//! says which step of the lifecycle comes next. With `--apply` it adds that decision to
//! `.gsd/_dispatch/lifecycle.jsonl`, under the same `flock` as the script. It writes nothing under
//! `.planning/`.

use std::cmp::Ordering;
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::io;
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use sha2::{Digest, Sha256};

use crate::argparse::{Argument, Parser, Stop};
use crate::args;
use crate::files::{self, join};
use crate::progress_report;
use crate::pyint::{self, Int, Number};
use crate::pyjson::{self, LoadError, Loaded};
use crate::pyread;
use crate::pytext;
use crate::roadmap;

const COMMAND: &str = "gsd lifecycle-next";

const HELP: &str = "usage: gsd lifecycle-next [-h] --root DIR [--phase N] [--subcommand NAME]
                          [--registry FILE] [--apply]

Selects the next lifecycle step for a .planning/ tree and prints it as JSON.
Exit codes: 0 run or noop, 1 diagnose or await_hitl, 2 usage error or unknown subcommand or phase.
Without --apply nothing is written.";

fn is_int(value: &[u8]) -> bool {
    pyint::parse(value).is_some()
}

static PARSER: Parser = Parser {
    abbreviates: false,
    arguments: &[
        Argument::option("--root"),
        Argument::option("--phase").typed(is_int),
        Argument::option("--subcommand"),
        Argument::option("--registry"),
        Argument::flag("--apply"),
        Argument::flag("--self-test"),
    ],
    exclusive: &[],
    one_required: false,
    commands: &[],
};

const DIAGNOSTIC: [&str; 4] = [
    "progress-report",
    "planning-health",
    "lifecycle-next",
    "poteto-explain",
];
const MARKERS: [&str; 3] = ["audit", "complete", "cleanup"];
const EMPTY_BLOCKERS: [&str; 7] = [
    "none",
    "none.",
    "n/a",
    "na",
    "no blockers",
    "no blockers.",
    "(none)",
];
const DETAIL_CAP: usize = 10;
const RECORD_FIELDS: [&str; 11] = [
    "phase",
    "step",
    "state",
    "subcommand",
    "source",
    "input_hash",
    "checks_failed",
    "reason_code",
    "reason_text",
    "workbook",
    "hitl",
];
const LOG: &str = ".gsd/_dispatch/lifecycle.jsonl";

type Record = BTreeMap<Vec<u32>, Loaded>;

/// How the command ends without its decision.
pub(crate) enum Failed {
    /// Exit 2, as the script's usage errors.
    Unusable(String),
    /// Exit 1, where the script ends in a traceback.
    Broken(String),
}

impl From<PathBuf> for Failed {
    fn from(path: PathBuf) -> Self {
        Self::Broken(format!("cannot look at {}", shown(&path)))
    }
}

fn shown(path: &Path) -> String {
    args::printable(path.as_os_str().as_bytes())
}

fn points(text: &str) -> Vec<u32> {
    text.chars().map(u32::from).collect()
}

fn text(value: &str) -> Loaded {
    Loaded::Str(points(value))
}

fn texts<S: AsRef<str>>(values: impl IntoIterator<Item = S>) -> Loaded {
    Loaded::Array(values.into_iter().map(|v| text(v.as_ref())).collect())
}

fn integer(number: &Number) -> Loaded {
    Loaded::Int(number.1.clone())
}

fn integers<'a>(numbers: impl IntoIterator<Item = &'a Number>) -> Loaded {
    Loaded::Array(numbers.into_iter().map(integer).collect())
}

fn object<const N: usize>(entries: [(&str, Loaded); N]) -> Record {
    entries
        .into_iter()
        .map(|(key, value)| (points(key), value))
        .collect()
}

/// `_safe_text`: everything outside ASCII escaped, controls turned into `?`, and the length capped.
fn safe_text(value: &[u32], limit: usize) -> String {
    let mut safe = String::new();
    for &point in value {
        match point {
            0..0x20 | 0x7f => safe.push('?'),
            0x20..0x7f => safe.extend(char::from_u32(point)),
            0x80..0x100 => safe.push_str(&format!("\\x{point:02x}")),
            0x100..0x1_0000 => safe.push_str(&format!("\\u{point:04x}")),
            _ => safe.push_str(&format!("\\U{point:08x}")),
        }
    }
    if safe.len() > limit {
        safe.truncate(limit - 3);
        safe.push_str("...");
    }
    safe
}

fn capped<S: AsRef<str>>(items: &[S]) -> String {
    let mut shown = items
        .iter()
        .take(DETAIL_CAP)
        .map(AsRef::as_ref)
        .collect::<Vec<_>>()
        .join(", ");
    if items.len() > DETAIL_CAP {
        shown.push_str(&format!(", ... (+{} more)", items.len() - DETAIL_CAP));
    }
    shown
}

/// The pairing key of a plan or summary: each `PLAN` or `SUMMARY` that stands as a word becomes `@`.
fn role_key(stem: &str) -> String {
    let bytes = stem.as_bytes();
    let is_alnum = |at: usize| bytes.get(at).is_some_and(u8::is_ascii_alphanumeric);
    let mut key = String::with_capacity(stem.len());
    let mut at = 0;
    while at < bytes.len() {
        let token = ["PLAN", "SUMMARY"].into_iter().find(|token| {
            bytes
                .get(at..at + token.len())
                .is_some_and(|found| found.eq_ignore_ascii_case(token.as_bytes()))
                && (at == 0 || !is_alnum(at - 1))
                && !is_alnum(at + token.len())
        });
        if let Some(token) = token {
            key.push('@');
            at += token.len();
        } else {
            key.push(char::from(bytes[at]));
            at += 1;
        }
    }
    key
}

/// The key without its `@` and the `-` and `_` around it.
fn display_id(key: &str) -> String {
    let joint = |c: char| c == '-' || c == '_';
    let parts: Vec<&str> = key.split('@').collect();
    let mut ident = String::new();
    for (index, mut part) in parts.iter().copied().enumerate() {
        if index > 0 {
            part = part.trim_start_matches(joint);
        }
        if index + 1 < parts.len() {
            part = part.trim_end_matches(joint);
        }
        ident.push_str(part);
    }
    if ident.is_empty() {
        key.to_owned()
    } else {
        ident
    }
}

/// `Path.is_symlink`, which raises where the path can't be looked at.
fn is_symlink(path: &Path) -> Result<bool, PathBuf> {
    match fs::symlink_metadata(path) {
        Ok(found) => Ok(found.file_type().is_symlink()),
        Err(error)
            if matches!(
                error.kind(),
                io::ErrorKind::NotFound | io::ErrorKind::NotADirectory
            ) =>
        {
            Ok(false)
        }
        Err(_) => Err(path.to_path_buf()),
    }
}

/// A name that is no plain file name. Ordinary dot files are left alone.
fn bad_name(name: &[u8], path: &Path) -> Result<bool, PathBuf> {
    if name.starts_with(b"..") {
        return Ok(true);
    }
    if name.starts_with(b".") {
        return Ok(false);
    }
    let safe = name.len() <= 128
        && name.first().is_some_and(u8::is_ascii_alphanumeric)
        && name
            .iter()
            .all(|&b| b.is_ascii_alphanumeric() || b"._-".contains(&b));
    if !safe || name.windows(2).any(|pair| pair == b"..") {
        return Ok(true);
    }
    is_symlink(path)
}

struct Phase {
    number: Number,
    name: String,
    context: bool,
    plans: BTreeSet<String>,
    summaries: BTreeSet<String>,
}

impl Phase {
    fn missing(&self) -> Vec<String> {
        self.plans
            .difference(&self.summaries)
            .map(|key| display_id(key))
            .collect()
    }

    fn loaded(&self) -> Loaded {
        Loaded::Object(object([
            ("context", Loaded::Bool(self.context)),
            ("name", text(&self.name)),
            ("num", integer(&self.number)),
            ("plans", texts(&self.plans)),
            ("summaries", texts(&self.summaries)),
        ]))
    }
}

/// What is on disk, as the selector sees it.
pub(crate) struct Observation {
    bad_names: Vec<String>,
    blockers: Vec<String>,
    complete: BTreeSet<Number>,
    dirs: Vec<Phase>,
    markers: [bool; 3],
    roadmap_present: bool,
    state_present: bool,
    total: BTreeSet<Number>,
}

impl Observation {
    fn loaded(&self) -> Loaded {
        let markers = MARKERS
            .iter()
            .zip(self.markers)
            .map(|(step, present)| (points(step), Loaded::Bool(present)))
            .collect();
        Loaded::Object(object([
            ("bad_names", texts(&self.bad_names)),
            ("blockers", texts(&self.blockers)),
            ("complete", integers(&self.complete)),
            (
                "dirs",
                Loaded::Array(self.dirs.iter().map(Phase::loaded).collect()),
            ),
            ("markers", Loaded::Object(markers)),
            ("roadmap_present", Loaded::Bool(self.roadmap_present)),
            ("state_present", Loaded::Bool(self.state_present)),
            ("total", integers(&self.total)),
        ]))
    }
}

/// The entries of a directory in the order of their names; none where it can't be listed.
fn entries(directory: &Path) -> Vec<(Vec<u32>, Vec<u8>)> {
    files::sorted_names(directory).unwrap_or_default()
}

fn observe_phase(
    path: &Path,
    shown_as: &[u32],
    phase: &mut Phase,
    bad: &mut Vec<String>,
) -> Result<(), PathBuf> {
    for (shown, name) in entries(path) {
        let child = join(path, &name);
        if bad_name(&name, &child)? {
            let mut both = shown_as.to_vec();
            both.push(u32::from('/'));
            both.extend(shown);
            bad.push(safe_text(&both, 80));
            continue;
        }
        if name.starts_with(b".") || !files::is_file(&child)? {
            continue;
        }
        let (stem, suffix) = roadmap::split_name(&name);
        if !suffix.eq_ignore_ascii_case(b".md") {
            continue;
        }
        // A name that got this far is ASCII.
        let stem = String::from_utf8_lossy(stem);
        let tokens: Vec<String> = stem
            .to_ascii_uppercase()
            .split(['-', '_'])
            .map(str::to_owned)
            .collect();
        let has = |token: &str| tokens.iter().any(|found| found == token);
        if has("SUMMARY") {
            phase.summaries.insert(role_key(&stem));
        } else if has("PLAN") {
            phase.plans.insert(role_key(&stem));
        } else if has("CONTEXT") {
            phase.context = true;
        }
    }
    Ok(())
}

pub(crate) fn observe(root: &Path) -> Result<Observation, Failed> {
    let planning = roadmap::planning(root);
    let repo = repo_root(root);

    let roadmap = progress_report::read(&join(&planning, b"ROADMAP.md"));
    let (total, complete) = match &roadmap {
        Some(text) => roadmap::parse(text)
            .ok_or_else(|| Failed::Broken("a phase number is too long".to_owned()))?,
        None => (BTreeSet::new(), BTreeSet::new()),
    };

    let state = progress_report::read(&join(&planning, b"STATE.md"));
    let mut blockers: Vec<String> = state
        .as_deref()
        .map(progress_report::blocker_bullets)
        .unwrap_or_default()
        .into_iter()
        .filter(|bullet| !EMPTY_BLOCKERS.contains(&pytext::strip(bullet).to_lowercase().as_str()))
        .map(|bullet| safe_text(&points(bullet), 200))
        .collect();
    blockers.sort();

    let mut dirs = Vec::new();
    let mut bad_names = Vec::new();
    let phases = join(&planning, b"phases");
    if files::is_dir(&phases)? {
        for (shown, name) in entries(&phases) {
            let path = join(&phases, &name);
            if bad_name(&name, &path)? {
                bad_names.push(safe_text(&shown, 80));
                continue;
            }
            let Some(number) =
                roadmap::directory_digits(&shown).and_then(|digits| roadmap::number(&digits))
            else {
                continue;
            };
            if !files::is_dir(&path)? {
                continue;
            }
            let mut phase = Phase {
                number,
                name: String::from_utf8_lossy(&name).into_owned(),
                context: false,
                plans: BTreeSet::new(),
                summaries: BTreeSet::new(),
            };
            observe_phase(&path, &shown, &mut phase, &mut bad_names)?;
            dirs.push(phase);
        }
    }
    dirs.sort_by(|a, b| (&a.number, &a.name).cmp(&(&b.number, &b.name)));
    bad_names.sort();

    let dispatch = join(&repo, b".gsd/_dispatch");
    let mut markers = [false; 3];
    for (step, present) in MARKERS.iter().zip(&mut markers) {
        let marker = join(&dispatch, format!("milestone-{step}.done").as_bytes());
        *present = files::is_file(&marker)? && !is_symlink(&marker)?;
    }

    Ok(Observation {
        bad_names,
        blockers,
        complete,
        dirs,
        markers,
        roadmap_present: roadmap.is_some(),
        state_present: state.is_some(),
        total,
    })
}

fn repo_root(root: &Path) -> PathBuf {
    if files::name(root) == b".planning" {
        files::parent(root)
    } else {
        root.to_path_buf()
    }
}

/// What is wrong with the planning files, in the order the script checks it.
fn findings(obs: &Observation) -> Vec<(&'static str, String)> {
    let mut by_number: BTreeMap<&Number, usize> = BTreeMap::new();
    for phase in &obs.dirs {
        *by_number.entry(&phase.number).or_default() += 1;
    }
    let names = |wanted: &dyn Fn(&Phase) -> bool| -> Vec<&str> {
        obs.dirs
            .iter()
            .filter(|phase| wanted(phase))
            .map(|phase| phase.name.as_str())
            .collect()
    };
    let mut found = Vec::new();
    if !obs.roadmap_present {
        let why = ".planning/ROADMAP.md missing or unreadable";
        found.push(("E_ROADMAP_MISSING", why.to_owned()));
    } else if obs.total.is_empty() {
        let why = "ROADMAP.md lists no phase entries";
        found.push(("E_ROADMAP_MISSING", why.to_owned()));
    }
    if !obs.state_present {
        let why = ".planning/STATE.md missing or unreadable";
        found.push(("E_STATE_MISSING", why.to_owned()));
    }
    if !obs.bad_names.is_empty() {
        let why = format!("unsafe names: {}", capped(&obs.bad_names));
        found.push(("E_BAD_FILENAME", why));
    }
    let twice: Vec<&str> = by_number
        .iter()
        .filter(|&(_, &count)| count > 1)
        .map(|(number, _)| number.1.as_str())
        .collect();
    if !twice.is_empty() {
        let why = format!("several directories for phase {}", capped(&twice));
        found.push(("E_DUP_PHASE", why));
    }
    if !obs.total.is_empty() {
        let orphans = names(&|phase| !obs.total.contains(&phase.number));
        if !orphans.is_empty() {
            let why = format!(
                "phase directories without ROADMAP entry: {}",
                capped(&orphans)
            );
            found.push(("E_PHASE_DIR_NO_ROADMAP", why));
        }
        let gone: Vec<&str> = obs
            .complete
            .iter()
            .filter(|&number| !by_number.contains_key(number))
            .map(|number| number.1.as_str())
            .collect();
        if !gone.is_empty() {
            let why = format!("checked phases without directory: {}", capped(&gone));
            found.push(("E_COMPLETE_NO_DIR", why));
        }
    }
    let unplanned = names(&|phase| !phase.summaries.is_subset(&phase.plans));
    if !unplanned.is_empty() {
        let why = format!("SUMMARY without matching PLAN in: {}", capped(&unplanned));
        found.push(("E_SUMMARY_WITHOUT_PLAN", why));
    }
    let blind = names(&|phase| !phase.plans.is_empty() && !phase.context);
    if !blind.is_empty() {
        let why = format!("PLAN without CONTEXT in: {}", capped(&blind));
        found.push(("E_PLAN_WITHOUT_CONTEXT", why));
    }
    let active = names(&|phase| {
        obs.total.contains(&phase.number)
            && !obs.complete.contains(&phase.number)
            && (phase.context || !phase.plans.is_empty() || !phase.summaries.is_empty())
            && !(!phase.plans.is_empty() && phase.missing().is_empty())
    });
    if active.len() > 1 {
        let why = format!("several phases in progress: {}", capped(&active));
        found.push(("E_MULTI_IN_PROGRESS", why));
    }
    found
}

/// The row of the lifecycle table that applies to a consistent tree.
struct Row {
    state: &'static str,
    phase: Option<Number>,
    step: Option<&'static str>,
    action: &'static str,
    code: String,
    why: String,
    missing: Vec<String>,
}

fn phase_row(number: &Number, info: Option<&Phase>) -> Row {
    let n = &number.1;
    let row = |state, step, code: &str, why: String, missing| Row {
        state,
        phase: Some(number.clone()),
        step: Some(step),
        action: "run",
        code: code.to_owned(),
        why,
        missing,
    };
    match info {
        Some(info) if !info.plans.is_empty() => {
            let missing = info.missing();
            if missing.is_empty() {
                let why = format!("phase {n}: all plans summarized but ROADMAP entry is unchecked");
                return row(
                    "phase_complete_remaining",
                    "complete-phase",
                    "PHASE_ARTIFACTS_COMPLETE",
                    why,
                    missing,
                );
            }
            let (state, code) = if info.summaries.is_empty() {
                ("planned", "PLANS_NOT_EXECUTED")
            } else {
                ("executing", "PLANS_PARTIAL")
            };
            let why = format!("phase {n}: plans without SUMMARY: {}", capped(&missing));
            row(state, "execute", code, why, missing)
        }
        Some(info) if info.context => {
            let why = format!("phase {n}: CONTEXT present, no PLAN yet");
            row("discussing", "plan", "CONTEXT_ONLY", why, Vec::new())
        }
        _ => {
            let why = format!("phase {n}: no CONTEXT/PLAN/SUMMARY artifacts");
            row("not_started", "discuss", "NO_ARTIFACTS", why, Vec::new())
        }
    }
}

fn lifecycle(obs: &Observation, wanted: Option<&Number>) -> Row {
    let incomplete: Vec<&Number> = obs.total.difference(&obs.complete).collect();
    let mut advanced = None;
    let focus = match wanted {
        Some(wanted) if obs.complete.contains(wanted) => {
            let later = incomplete
                .iter()
                .find(|&&number| number > wanted)
                .or_else(|| incomplete.first());
            advanced = later.map(|_| wanted);
            later.copied()
        }
        Some(wanted) => Some(wanted),
        None => incomplete.first().copied(),
    };
    let Some(focus) = focus else {
        let close = |step, action, code: String, why| Row {
            state: "all_complete",
            phase: None,
            step,
            action,
            code,
            why,
            missing: Vec::new(),
        };
        for (step, present) in MARKERS.into_iter().zip(obs.markers) {
            if !present {
                let code = format!("MILESTONE_{}", step.to_ascii_uppercase());
                let why = format!("all phases checked; milestone {step} marker absent");
                return close(Some(step), "run", code, why);
            }
        }
        let why = "all phases checked and audit/complete/cleanup markers present";
        return close(None, "noop", "MILESTONE_DONE".to_owned(), why.to_owned());
    };
    let info = obs.dirs.iter().rev().find(|phase| &phase.number == focus);
    let mut row = phase_row(focus, info);
    if let Some(wanted) = advanced {
        row.state = "phase_complete_remaining";
        row.code = format!("ADVANCED_{}", row.code);
        row.why = format!(
            "phase {} already complete; advanced -> {}",
            wanted.1, row.why
        );
    }
    row
}

fn hitl(decision: String, choices: [(&str, &str); 3], default: &str) -> Loaded {
    let consequences = choices
        .iter()
        .map(|(option, consequence)| (points(option), text(consequence)))
        .collect();
    Loaded::Object(object([
        ("consequences", Loaded::Object(consequences)),
        ("decision", text(&decision)),
        ("default", text(default)),
        ("options", texts(choices.map(|(option, _)| option))),
    ]))
}

/// A decision: the record that is printed, and the exit code that goes with it.
pub(crate) struct Decision {
    record: Record,
    code: u8,
}

impl Decision {
    fn new(code: u8, fields: impl IntoIterator<Item = (&'static str, Loaded)>) -> Self {
        let mut record: Record = object([
            ("action", Loaded::Null),
            ("checks_failed", Loaded::Array(Vec::new())),
            ("findings", Loaded::Array(Vec::new())),
            ("hitl", Loaded::Null),
            ("input_hash", Loaded::Null),
            ("missing_plans", Loaded::Array(Vec::new())),
            ("phase", Loaded::Null),
            ("reason_code", Loaded::Null),
            ("reason_text", Loaded::Null),
            ("source", text("auto")),
            ("state", Loaded::Null),
            ("step", Loaded::Null),
            ("subcommand", Loaded::Null),
            ("workbook", Loaded::Null),
        ]);
        record.extend(fields.into_iter().map(|(key, value)| (points(key), value)));
        Self { record, code }
    }

    /// The decision's record, for the ports that embed one (poteto-explain).
    pub(crate) fn record(&self) -> &Record {
        &self.record
    }

    fn error(code: &str, why: &str, extra: Option<(&'static str, Loaded)>) -> Self {
        let fields = [
            ("action", text("error")),
            ("error", text(code)),
            ("reason_code", text(code)),
            ("reason_text", text(why)),
        ];
        Self::new(args::USAGE, fields.into_iter().chain(extra))
    }
}

fn optional(value: Option<&str>) -> Loaded {
    value.map_or(Loaded::Null, text)
}

fn is_subcommand(sub: &[u32]) -> bool {
    let plain = |point: u32| {
        char::from_u32(point).is_some_and(|c| c.is_ascii_lowercase() || c.is_ascii_digit())
    };
    (1..=41).contains(&sub.len())
        && plain(sub[0])
        && sub
            .iter()
            .all(|&p| plain(p) || p == u32::from('_') || p == u32::from('-'))
}

/// The pure selector: what is on disk, what was asked, and the registered names give the decision.
pub(crate) fn select(
    obs: &Observation,
    phase: Option<&(bool, Number)>,
    sub: Option<&[u32]>,
    valid: &[Loaded],
) -> Decision {
    let registered = |sub: &[u32]| {
        valid
            .iter()
            .any(|name| matches!(name, Loaded::Str(name) if name == sub))
    };
    if let Some(sub) = sub
        && !(is_subcommand(sub) && registered(sub))
    {
        let mut quoted = Vec::new();
        pyread::quote(&points(&safe_text(sub, 48)), &mut quoted);
        let quoted: String = quoted.into_iter().filter_map(char::from_u32).collect();
        let why = format!(
            "subcommand {quoted} is not a registered tool name; valid names are listed in \
             valid_subcommands"
        );
        let extra = ("valid_subcommands", Loaded::Array(valid.to_vec()));
        return Decision::error("UnknownSubcommand", &why, Some(extra));
    }
    let wanted = match phase {
        Some((negative, number)) => {
            if *negative || number.1 == "0" {
                return Decision::error("UnknownPhase", "phase must be a positive integer", None);
            }
            if !obs.total.is_empty() && !obs.total.contains(number) {
                let why = format!("phase {} is not in ROADMAP.md", number.1);
                let extra = ("valid_phases", integers(&obs.total));
                return Decision::error("UnknownPhase", &why, Some(extra));
            }
            Some(number)
        }
        None => None,
    };
    let asked = wanted.map_or(Loaded::Null, integer);
    let named = sub.map_or(Loaded::Null, |sub| Loaded::Str(sub.to_vec()));

    let payload = Loaded::Object(object([
        ("observation", obs.loaded()),
        ("phase", asked.clone()),
        ("subcommand", named.clone()),
    ]));
    let canonical = pyjson::dumps_canonical(&payload).unwrap_or_default();
    let digest: String = Sha256::digest(canonical.as_bytes())
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect();
    let input_hash = text(&digest);

    let sub_name: Option<String> =
        sub.map(|sub| sub.iter().filter_map(|&p| char::from_u32(p)).collect());
    let diagnostic = sub_name
        .as_deref()
        .is_some_and(|sub| DIAGNOSTIC.contains(&sub));
    let explicit = |state: &str, phase: Loaded, code: &str, why: String, extra: Vec<_>| {
        let fields = [
            ("action", text("run")),
            ("state", text(state)),
            ("phase", phase),
            ("step", text("explicit")),
            ("subcommand", named.clone()),
            ("source", text("explicit")),
            ("input_hash", input_hash.clone()),
            ("reason_code", text(code)),
            ("reason_text", text(&why)),
        ];
        Decision::new(0, fields.into_iter().chain(extra))
    };
    let refused = |why: String| match &sub_name {
        Some(sub) => format!("explicit {sub} refused; {why}"),
        None => why,
    };

    let found = findings(obs);
    if !found.is_empty() {
        let codes = texts(found.iter().map(|(code, _)| *code));
        let listed = Loaded::Array(
            found
                .iter()
                .map(|(code, detail)| {
                    Loaded::Object(object([("code", text(code)), ("detail", text(detail))]))
                })
                .collect(),
        );
        if let Some(sub) = sub_name.as_deref().filter(|_| diagnostic) {
            let why = format!("diagnostic subcommand {sub} runs despite integrity failures");
            let extra = vec![("checks_failed", codes), ("findings", listed)];
            return explicit("inconsistent", asked, "EXPLICIT_DIAGNOSTIC", why, extra);
        }
        let why = found
            .iter()
            .map(|(code, detail)| format!("{code}: {detail}"))
            .collect::<Vec<_>>()
            .join("; ");
        let names = found
            .iter()
            .map(|(code, _)| *code)
            .collect::<Vec<_>>()
            .join(", ");
        let ask = hitl(
            format!("planning artifacts are inconsistent ({names}); choose how to proceed"),
            [
                (
                    "fix-artifacts-then-rerun",
                    "edit .planning by hand, then rerun lifecycle-next",
                ),
                (
                    "run-planning-health",
                    "read-only diagnosis; no files change",
                ),
                ("abort", "stop; nothing is changed"),
            ],
            "run-planning-health",
        );
        return Decision::new(
            args::FAILED,
            [
                ("action", text("diagnose")),
                ("state", text("inconsistent")),
                ("phase", asked),
                ("step", text("diagnose")),
                ("subcommand", text("planning-health")),
                ("input_hash", input_hash),
                ("checks_failed", codes),
                ("findings", listed),
                ("reason_code", text(found[0].0)),
                ("reason_text", text(&refused(why))),
                ("hitl", ask),
            ],
        );
    }

    if !obs.blockers.is_empty() {
        if let Some(sub) = sub_name.as_deref().filter(|_| diagnostic) {
            let why = format!("diagnostic subcommand {sub} runs while blocked");
            return explicit("blocked", asked, "EXPLICIT_DIAGNOSTIC", why, Vec::new());
        }
        let why = format!("STATE.md blockers: {}", capped(&obs.blockers));
        let ask = hitl(
            format!(
                "STATE.md records unresolved blockers: {}",
                capped(&obs.blockers)
            ),
            [
                (
                    "resolve-blocker",
                    "clear the STATE.md blocker, then rerun lifecycle-next",
                ),
                ("defer", "leave blockers recorded; lifecycle stays parked"),
                ("abort", "stop; nothing is changed"),
            ],
            "resolve-blocker",
        );
        return Decision::new(
            args::FAILED,
            [
                ("action", text("await_hitl")),
                ("state", text("blocked")),
                ("phase", asked),
                ("step", text("await_hitl")),
                ("input_hash", input_hash),
                ("reason_code", text("BLOCKED_STATE")),
                ("reason_text", text(&refused(why))),
                ("hitl", ask),
            ],
        );
    }

    let row = lifecycle(obs, wanted);
    let phase = row.phase.as_ref().map_or(Loaded::Null, integer);
    if let Some(sub) = &sub_name {
        let step = row.step.unwrap_or("noop");
        let why = format!("explicit subcommand {sub} requested; lifecycle would {step}");
        return explicit(row.state, phase, "EXPLICIT_OVERRIDE", why, Vec::new());
    }
    Decision::new(
        0,
        [
            ("action", text(row.action)),
            ("state", text(row.state)),
            ("phase", phase),
            ("step", optional(row.step)),
            // Every step of the table runs the subcommand of the same name.
            ("subcommand", optional(row.step)),
            ("input_hash", input_hash),
            ("reason_code", text(&row.code)),
            ("reason_text", text(&row.why)),
            ("missing_plans", texts(&row.missing)),
        ],
    )
}

fn refuse(why: impl Into<String>) -> Failed {
    Failed::Unusable(format!("apply failed: {}", why.into()))
}

fn cannot_write(path: &Path, error: &io::Error) -> Failed {
    refuse(format!("{}: {error}", shown(path)))
}

/// The last line of the log that holds an object.
fn last_record(log: &str) -> Result<Option<Record>, Failed> {
    for line in pytext::lines(log).into_iter().rev() {
        match pyjson::loads(&points(line)) {
            Ok(Loaded::Object(record)) => return Ok(Some(record)),
            Ok(_) | Err(LoadError::Malformed { .. }) => {}
            Err(LoadError::TooDeep) => {
                return Err(Failed::Broken("the log is nested too deeply".to_owned()));
            }
        }
    }
    Ok(None)
}

fn applied(written: bool, seq: Loaded) -> Loaded {
    Loaded::Object(object([
        ("deduped", Loaded::Bool(!written)),
        ("path", text(LOG)),
        ("seq", seq),
        ("written", Loaded::Bool(written)),
    ]))
}

/// Appends the decision to the log, unless the last record is of the same input and subcommand.
fn apply(root: &Path, decision: &Record) -> Result<Loaded, Failed> {
    let repo = repo_root(root);
    let gsd = join(&repo, b".gsd");
    let dispatch = join(&gsd, b"_dispatch");
    for part in [&gsd, &dispatch] {
        if is_symlink(part).map_err(|path| refuse(format!("cannot look at {}", shown(&path))))? {
            let name = args::printable(files::name(part));
            return Err(refuse(format!("{name} is a symlink; refusing to write")));
        }
    }
    let inside = files::resolve(&repo).map(|repo| join(&repo, b".gsd/_dispatch"));
    if inside.is_err() || inside != files::resolve(&dispatch) {
        return Err(refuse("dispatch dir resolves outside <root>/.gsd/"));
    }
    files::make_dirs(&dispatch).map_err(|(path, error)| cannot_write(&path, &error))?;
    let log = join(&dispatch, b"lifecycle.jsonl");
    if is_symlink(&log).map_err(|path| refuse(format!("cannot look at {}", shown(&path))))? {
        return Err(refuse("lifecycle.jsonl is a symlink; refusing to write"));
    }
    let _lock = files::locked(&join(&dispatch, b"lifecycle.lock"))
        .map_err(|(path, error)| cannot_write(&path, &error))?;
    let existing = match fs::read(&log) {
        Ok(data) => String::from_utf8(data)
            .map_err(|_| Failed::Broken("the log is not UTF-8".to_owned()))?,
        Err(error) if error.kind() == io::ErrorKind::NotFound => String::new(),
        Err(error) => return Err(cannot_write(&log, &error)),
    };
    let mut existing = pytext::universal_newlines(&existing);
    let last = last_record(&existing)?.filter(|record| !record.is_empty());
    let field = |record: &Record, name: &str| record.get(&points(name)).cloned();
    let same = |ours: Option<Loaded>, theirs: Option<Loaded>| match (ours, theirs) {
        (Some(Loaded::Str(ours)), Some(Loaded::Str(theirs))) => ours == theirs,
        (Some(Loaded::Null) | None, Some(Loaded::Null) | None) => true,
        _ => false,
    };
    let previous = last.as_ref().and_then(|last| field(last, "seq"));
    if let Some(last) = &last
        && ["input_hash", "subcommand"]
            .into_iter()
            .all(|name| same(field(decision, name), field(last, name)))
    {
        return Ok(applied(false, previous.unwrap_or(Loaded::Null)));
    }
    let previous = match previous {
        Some(Loaded::Int(digits)) => Int::read(digits.as_bytes()),
        Some(Loaded::Bool(value)) => Some(Int::from(u64::from(value))),
        _ => None,
    };
    let seq = previous
        .unwrap_or_else(|| Int::from(0))
        .add(&Int::from(1))
        .to_string();
    if seq.trim_start_matches('-').len() > pyint::MOST_DIGITS {
        return Err(Failed::Broken("the sequence number is too long".to_owned()));
    }
    let seq = Loaded::Int(seq);
    let mut record: Record = RECORD_FIELDS
        .into_iter()
        .filter_map(|name| field(decision, name).map(|value| (points(name), value)))
        .collect();
    record.insert(points("schema_version"), Loaded::Int("1".to_owned()));
    record.insert(points("seq"), seq.clone());
    let line = pyjson::dumps_canonical(&Loaded::Object(record)).unwrap_or_default();
    if !existing.is_empty() && !existing.ends_with('\n') {
        existing.push('\n');
    }
    existing.push_str(&line);
    existing.push('\n');
    files::atomic_write(&log, existing.as_bytes(), Some(0o600), false)
        .map_err(|error| cannot_write(&log, &error))?;
    Ok(applied(true, seq))
}

/// A number as Python orders it among others, exactly however large: the sign of an infinity, the
/// whole part and what is over it.
fn number(name: &Loaded) -> Option<(i8, Int, f64)> {
    let whole = |digits: &str| Int::read(digits.as_bytes());
    match name {
        Loaded::Bool(value) => Some((0, Int::from(u64::from(*value)), 0.0)),
        Loaded::Int(digits) => Some((0, whole(digits)?, 0.0)),
        Loaded::Float(value) if value.is_infinite() => {
            let sign = if *value > 0.0 { 1 } else { -1 };
            Some((sign, Int::from(0), 0.0))
        }
        Loaded::Float(value) => Some((0, whole(&format!("{:.0}", value.trunc()))?, value.fract())),
        _ => None,
    }
}

/// `sorted({t["name"] for t in tools})`, or `None` where that raises.
fn sorted_names(tools: &Loaded) -> Option<Vec<Loaded>> {
    let tools: &[Loaded] = match tools {
        Loaded::Array(tools) => tools,
        Loaded::Str(text) if text.is_empty() => &[],
        Loaded::Object(entries) if entries.is_empty() => &[],
        _ => return None,
    };
    let names = tools
        .iter()
        .map(|tool| match tool {
            Loaded::Object(tool) => tool.get(&points("name")),
            _ => None,
        })
        .collect::<Option<Vec<_>>>()?;
    if names.iter().all(|name| matches!(name, Loaded::Str(_))) {
        let strings: BTreeSet<&Vec<u32>> = names
            .iter()
            .filter_map(|name| match name {
                Loaded::Str(name) => Some(name),
                _ => None,
            })
            .collect();
        Some(strings.into_iter().cloned().map(Loaded::Str).collect())
    } else if names.iter().all(|name| number(name).is_some()) {
        let mut numbers: Vec<_> = names
            .iter()
            .filter_map(|&name| Some((number(name)?, name)))
            .collect();
        // Stable, and `-0.0` equals `0`, so the first of equal names stays, as in a `set`.
        numbers.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(Ordering::Equal));
        numbers.dedup_by(|later, first| later.0 == first.0);
        Some(numbers.into_iter().map(|(_, name)| name.clone()).collect())
    } else if names.iter().all(|name| matches!(name, Loaded::Null)) {
        Some(names.into_iter().take(1).cloned().collect())
    } else if let [only] = names[..] {
        (!matches!(only, Loaded::Array(_) | Loaded::Object(_))).then(|| vec![only.clone()])
    } else {
        None
    }
}

fn registry_names(path: &Path) -> Result<Vec<Loaded>, Failed> {
    let cannot = |why: &str| Failed::Unusable(format!("cannot read registry: {why}"));
    let data = match pyread::read_json(path) {
        Ok(Ok(data)) => data,
        Ok(Err(why)) => {
            let why: String = why.iter().filter_map(|&p| char::from_u32(p)).collect();
            return Err(cannot(&why));
        }
        Err(LoadError::Malformed { message, .. }) => return Err(cannot(&message)),
        Err(LoadError::TooDeep) => {
            return Err(Failed::Broken(
                "the registry is nested too deeply".to_owned(),
            ));
        }
    };
    let tools = match &data {
        Loaded::Object(data) => data.get(&points("tools")),
        _ => None,
    };
    tools
        .and_then(sorted_names)
        .ok_or_else(|| cannot("it does not list tools by name"))
}

fn decide(
    root: Option<&[u8]>,
    registry: Option<&[u8]>,
    phase: Option<&[u8]>,
    sub: Option<&[u8]>,
    write: bool,
) -> Result<(Record, u8), Failed> {
    let given = root
        .filter(|given| !given.is_empty())
        .ok_or_else(|| Failed::Unusable("--root is required".to_owned()))?;
    let root = files::pure(given);
    if !files::is_dir(&root)? {
        return Err(Failed::Unusable(format!(
            "--root is not a directory: {}",
            safe_text(&pytext::decode(given), 80)
        )));
    }
    let registry = match registry {
        Some(registry) => files::pure(registry),
        None => {
            let plugin = files::plugin_dir().ok_or_else(|| {
                Failed::Unusable("cannot find the registry; pass --registry".to_owned())
            })?;
            join(&plugin, b"registry/tools.json")
        }
    };
    let names = registry_names(&registry)?;
    let phase = phase.and_then(pyint::parse);
    let sub = sub.map(pytext::decode);
    let decision = select(&observe(&root)?, phase.as_ref(), sub.as_deref(), &names);
    let mut output = decision.record;
    if write && decision.code != args::USAGE {
        let done = apply(&root, &output)?;
        output.insert(points("apply"), done);
    }
    Ok((output, decision.code))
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
    let decided = decide(
        given.last("--root"),
        given.last("--registry"),
        given.last("--phase"),
        given.last("--subcommand"),
        given.has("--apply"),
    );
    let (why, code) = match decided {
        Ok((output, code)) => {
            let printed = args::print(&pyjson::dumps_line(&Loaded::Object(output)));
            return if printed == ExitCode::SUCCESS {
                ExitCode::from(code)
            } else {
                printed
            };
        }
        Err(Failed::Unusable(why)) => (why, args::USAGE),
        Err(Failed::Broken(why)) => (why, args::FAILED),
    };
    args::warn(&format!("{COMMAND}: error: {why}"));
    ExitCode::from(code)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn plans_and_summaries_pair_by_their_words() {
        assert_eq!(role_key("01-01-plan"), "01-01-@");
        assert_eq!(role_key("01-01-SUMMARY"), "01-01-@");
        assert_eq!(role_key("PLANS-xPLAN"), "PLANS-xPLAN");
        assert_eq!(display_id("01-01-@"), "01-01");
        assert_eq!(display_id("a--@__@-b"), "ab");
        assert_eq!(display_id("@"), "@");
    }

    #[test]
    fn untrusted_text_is_escaped_and_capped() {
        assert_eq!(safe_text(&[97, 9, 233, 0x2028], 80), "a?\\xe9\\u2028");
        assert_eq!(safe_text(&points("abcdefgh"), 6), "abc...");
    }
}
