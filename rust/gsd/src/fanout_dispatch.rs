//! `fanout-dispatch`, ported from `omp-plugin/scripts/fanout_dispatch.py`: fan-out dispatch
//! binding for /gsd-poteto Swarm workpools.
//!
//! An N-unit assignment is bound to N recorded subcommand runs through the ported
//! [`crate::runner`]: selection, record-before-work, one workbook-bound worker brief per
//! workbook (rendered with [`crate::skill_chains`] and the Superpowers overlay), and a
//! join-time verdict gate that re-executes each unit's orchestrator-supplied verification
//! predicate before completing its run. The manifest is written through [`crate::fsio`],
//! events through [`crate::dispatch_events`], and the registry is read through
//! [`crate::tool_registry`] (inside the runner's registry load). The runner port's declared
//! divergence is inherited: no opt-in Substrate receipt is ever sent.

use std::collections::{BTreeMap, HashMap, HashSet};
use std::ffi::OsString;
use std::fs;
use std::io::Read as _;
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::os::unix::process::{CommandExt, ExitStatusExt};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, ExitCode, Stdio};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use sha2::{Digest, Sha256};

use crate::dispatch_events::{self, Fields};
use crate::files;
use crate::fsio;
use crate::pyjson::{self, Loaded};
use crate::pyread;
use crate::pytext;
use crate::pytime;
use crate::runner::{self, Fail, J};
use crate::skill_chains;
use crate::superpowers;
use crate::tool_registry;

const KICKOFF_LINE1: &str =
    "Read your Omp worker brief (assignment + ROLE/directives) before anything else.";
const STATE_ROOT: &str = ".gsd";
const FANOUT_SUBDIR: &str = "fanout-dispatch";
const WORKER_BRIEF: &str = "omp-plugin/skills/gsd-poteto/worker-omp.md";
const COMMAND_TIMEOUT_S: u64 = 120;
const KILL_WAIT_S: u64 = 10;
const VERIFY_DIGEST_KEY: &str = "fanout_verify_sha256";
const FANOUT_UNIT_KEY: &str = "fanout_unit";

/// A string as Python holds it: code points, surrogates included.
type Text = Vec<u32>;

fn points(text: &str) -> Text {
    text.chars().map(u32::from).collect()
}

fn string(points: &[u32]) -> String {
    points
        .iter()
        .map(|&point| char::from_u32(point).unwrap_or('\u{fffd}'))
        .collect()
}

/// `repr` of a string, as the script's messages write one.
fn repr_str(value: &str) -> String {
    let mut quoted = Vec::new();
    pyread::quote(&points(value), &mut quoted);
    string(&quoted)
}

/// `repr` of a JSON value, as Python writes one in a message.
fn repr_j(value: &J) -> String {
    let mut out = Vec::new();
    repr_into(value, &mut out);
    string(&out)
}

fn repr_into(value: &J, out: &mut Text) {
    match value {
        J::Str(found) => pyread::quote(found, out),
        J::Null => out.extend(points("None")),
        J::Bool(true) => out.extend(points("True")),
        J::Bool(false) => out.extend(points("False")),
        J::Int(digits) => out.extend(points(digits)),
        J::Float(number) => out.extend(points(&pyjson::float(*number))),
        J::Array(items) => {
            out.push(u32::from('['));
            for (index, item) in items.iter().enumerate() {
                if index > 0 {
                    out.extend(points(", "));
                }
                repr_into(item, out);
            }
            out.push(u32::from(']'));
        }
        J::Object(entries) => {
            out.push(u32::from('{'));
            for (index, (key, item)) in entries.iter().enumerate() {
                if index > 0 {
                    out.extend(points(", "));
                }
                pyread::quote(key, out);
                out.extend(points(": "));
                repr_into(item, out);
            }
            out.push(u32::from('}'));
        }
    }
}

/// `str` of a value: a string itself, anything else its `repr`.
fn str_j(value: &J) -> String {
    match value {
        J::Str(found) => string(found),
        other => repr_j(other),
    }
}

/// A command-line word as the runner sees it (the `poteto_explain` reading).
fn word(bytes: &[u8]) -> String {
    crate::poteto_explain::word(bytes)
}

/// The ordered form as the sorted form `pyjson` writes: `json.dumps(..., sort_keys=True)`.
fn to_loaded(value: &J) -> Loaded {
    match value {
        J::Null => Loaded::Null,
        J::Bool(found) => Loaded::Bool(*found),
        J::Int(digits) => Loaded::Int(digits.clone()),
        J::Float(number) => Loaded::Float(*number),
        J::Str(found) => Loaded::Str(found.clone()),
        J::Array(items) => Loaded::Array(items.iter().map(to_loaded).collect()),
        J::Object(entries) => Loaded::Object(
            entries
                .iter()
                .map(|(key, item)| (key.clone(), to_loaded(item)))
                .collect::<BTreeMap<_, _>>(),
        ),
    }
}

/// `json.dumps(value, indent=2, sort_keys=True)`.
fn dumps_sorted(value: &J) -> String {
    pyjson::dumps_indented(&to_loaded(value))
}

/// Join as `repo / path` does: an absolute right side replaces.
fn join_py(base: &Path, rel: &Path) -> PathBuf {
    if rel.is_absolute() {
        rel.to_path_buf()
    } else {
        base.join(rel)
    }
}

fn path_text(path: &Path) -> String {
    string(&pytext::decode(path.as_os_str().as_bytes()))
}

// ---------------------------------------------------------------------------
// Failures: the script's `FanoutError`, and the `runner` / `OSError` /
// `ValueError` failures its `main` reports.
// ---------------------------------------------------------------------------

#[derive(Debug)]
enum FanoutFail {
    /// `FanoutError`: a usage-class violation (exit 2, reported plainly).
    Usage(String),
    /// A failure of the ported runner.
    Runner(Fail),
    /// An `OSError` or `ValueError` text, reported as `I/O or JSON error: ...`.
    Said(String),
}

type Outcome<T> = Result<T, FanoutFail>;

fn usage(message: String) -> FanoutFail {
    FanoutFail::Usage(message)
}

fn fail_text(fail: &Fail) -> String {
    match fail {
        Fail::Runner(message) | Fail::Gate(message) | Fail::Said(message) => message.clone(),
    }
}

fn os_said(error: &std::io::Error, path: &Path) -> FanoutFail {
    FanoutFail::Said(string(&pyread::os_error(error, path)))
}

// ---------------------------------------------------------------------------
// Registry: the runner's registry, plus the tools in file order by name.
// ---------------------------------------------------------------------------

struct Registry {
    runner: runner::Registry,
    tools: Vec<J>,
    by_name: HashMap<String, J>,
    loaded_by_name: HashMap<String, Loaded>,
}

/// A registry from a document already in hand (the self-test fixture).
fn registry_from_doc(doc: &J) -> Registry {
    let tools = doc
        .get("tools")
        .and_then(J::as_array)
        .map(<[J]>::to_vec)
        .unwrap_or_default();
    let mut by_name = HashMap::new();
    let mut loaded_by_name = HashMap::new();
    for tool in &tools {
        if let Some(name) = tool.get("name").and_then(J::as_str) {
            by_name.insert(name.clone(), tool.clone());
            loaded_by_name.insert(name, to_loaded(tool));
        }
    }
    Registry {
        runner: runner::Registry::from_doc(doc),
        tools,
        by_name,
        loaded_by_name,
    }
}

fn load_registry(path: &Path) -> Outcome<Registry> {
    let runner_registry = match runner::load_registry(path) {
        Ok(registry) => registry,
        Err(Fail::Said(message)) => {
            return Err(usage(format!("registry unreadable: {message}")));
        }
        Err(other) => return Err(FanoutFail::Runner(other)),
    };
    let tools = runner_registry.tools_j().to_vec();
    let mut by_name = HashMap::new();
    let mut loaded_by_name = HashMap::new();
    for tool in &tools {
        if let Some(name) = tool.get("name").and_then(J::as_str) {
            by_name.insert(name.clone(), tool.clone());
            loaded_by_name.insert(name, to_loaded(tool));
        }
    }
    Ok(Registry {
        runner: runner_registry,
        tools,
        by_name,
        loaded_by_name,
    })
}

// ---------------------------------------------------------------------------
// Assignment validation and binding
// ---------------------------------------------------------------------------

struct Unit {
    id: String,
    task: String,
    tool: Option<String>,
    verify: J,
}

fn unit_id_ok(value: &str) -> bool {
    let mut chars = value.chars();
    let Some(first) = chars.next() else {
        return false;
    };
    if !first.is_ascii_lowercase() && !first.is_ascii_digit() {
        return false;
    }
    let rest: Vec<char> = chars.collect();
    rest.len() <= 40
        && rest
            .iter()
            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || *c == '_' || *c == '-')
}

fn blank(value: &J) -> bool {
    match value {
        J::Str(found) => pytext::strip_points(found).is_empty(),
        _ => true,
    }
}

fn validate_assignment(data: &J) -> Outcome<(String, Vec<Unit>)> {
    let J::Object(_) = data else {
        return Err(usage("assignment must be a JSON object".to_owned()));
    };
    let goal = data.get("goal");
    let Some(goal) = goal
        .and_then(J::as_str)
        .filter(|goal| !goal.trim().is_empty())
    else {
        return Err(usage(
            "assignment.goal must be a non-empty string".to_owned(),
        ));
    };
    let goal = goal.to_owned();
    let Some(units) = data
        .get("units")
        .and_then(J::as_array)
        .filter(|units| !units.is_empty())
    else {
        return Err(usage(
            "assignment.units must be a non-empty list".to_owned(),
        ));
    };
    let mut seen: HashSet<String> = HashSet::new();
    let mut clean: Vec<Unit> = Vec::new();
    for (index, unit) in units.iter().enumerate() {
        if !matches!(unit, J::Object(_)) {
            return Err(usage(format!("unit {index} must be an object")));
        }
        let uid = unit.get("id").and_then(J::as_str);
        let Some(uid) = uid.filter(|uid| unit_id_ok(uid)) else {
            return Err(usage(format!(
                "unit {index} id must match ^[a-z0-9][a-z0-9_-]{{0,40}}$; got {}",
                unit.get("id").map_or_else(|| "None".to_owned(), repr_j)
            )));
        };
        let uid = uid.to_owned();
        if !seen.insert(uid.clone()) {
            return Err(usage(format!("duplicate unit id {}", repr_str(&uid))));
        }
        let task = unit.get("task").and_then(J::as_str);
        let Some(task) = task.filter(|task| !task.trim().is_empty()) else {
            return Err(usage(format!("unit {uid} task must be a non-empty string")));
        };
        let task = task.to_owned();
        let tool = match unit.get("tool") {
            None | Some(J::Null) => None,
            Some(other) => {
                let Some(name) = other.as_str().filter(|name| unit_id_ok(name)) else {
                    return Err(usage(format!(
                        "unit {uid} tool must be a registry name or null"
                    )));
                };
                Some(name)
            }
        };
        let verify = unit.get("verify").cloned().unwrap_or(J::Null);
        if !matches!(verify, J::Null) {
            let commands: Vec<J> = match &verify {
                J::Array(items) if !items.is_empty() => items.clone(),
                other => vec![other.clone()],
            };
            let shaped = matches!(verify, J::Str(_) | J::Array(_));
            let filled = commands
                .iter()
                .all(|command| matches!(command, J::Str(_)) && !blank(command));
            if !shaped || !filled {
                return Err(usage(format!(
                    "unit {uid} verify must be a non-empty command string, a non-empty \
                     list of command strings, or null"
                )));
            }
        }
        clean.push(Unit {
            id: uid,
            task,
            tool,
            verify,
        });
    }
    Ok((goal, clean))
}

/// Ordered workbook paths of a manifest or binding unit.
fn unit_workbooks(unit: &J) -> Vec<J> {
    if let Some(workbooks) = unit.get("workbooks").and_then(J::as_array)
        && !workbooks.is_empty()
    {
        return workbooks
            .iter()
            .filter(|workbook| matches!(workbook, J::Str(_)))
            .cloned()
            .collect();
    }
    match unit.get("workbook") {
        Some(workbook @ J::Str(_)) => vec![workbook.clone()],
        _ => Vec::new(),
    }
}

fn parked(uid: &str, reason: &str) -> J {
    J::object(vec![
        ("id", J::text(uid)),
        ("status", J::text("parked")),
        ("tool", J::Null),
        ("run_id", J::Null),
        ("workbook", J::Null),
        ("selection_mode", J::Null),
        ("reason", J::text(reason)),
        ("kickoff", J::Null),
        ("assignment", J::Null),
    ])
}

/// Pure selection + workbook resolution for one unit (no writes).
fn resolve_binding(repo: &Path, registry: &Registry, unit: &Unit) -> Outcome<J> {
    if let Some(explicit) = &unit.tool
        && !registry.by_name.contains_key(explicit)
    {
        return Err(usage(format!(
            "unknown tool {} for unit {}",
            repr_str(explicit),
            repr_str(&unit.id)
        )));
    }
    let selection = runner::select_tool(&registry.runner, &unit.task, unit.tool.as_deref(), false)
        .map_err(FanoutFail::Runner)?;
    let mode = selection.mode().to_owned();
    if mode == "parked" {
        let candidates = selection
            .candidates()
            .map(|candidates| {
                candidates
                    .iter()
                    .map(|candidate| {
                        candidate
                            .get("tool")
                            .map_or_else(|| "None".to_owned(), str_j)
                    })
                    .collect::<Vec<_>>()
                    .join(", ")
            })
            .unwrap_or_default();
        return Ok(parked(
            &unit.id,
            &format!("ambiguous-selection: {candidates}"),
        ));
    }
    if mode == "fallback" {
        return Ok(parked(
            &unit.id,
            "no confident subcommand (router fallback)",
        ));
    }
    let tool_name = selection.tool_name().unwrap_or_default().to_owned();
    let tool = registry.by_name.get(&tool_name).cloned().unwrap_or(J::Null);
    let playbooks: Vec<J> = tool
        .get("verification")
        .and_then(|verification| verification.get("playbooks"))
        .and_then(J::as_array)
        .map(<[J]>::to_vec)
        .unwrap_or_default();
    let playbook_texts: Vec<String> = playbooks.iter().map(str_j).collect();
    if playbooks.is_empty() || (playbooks.len() == 1 && !playbook_texts[0].contains("/playbooks/"))
    {
        return Ok(parked(
            &unit.id,
            &format!("tool {tool_name} has no single steps-playbook leg"),
        ));
    }
    for path in &playbook_texts {
        if !path.contains("/playbooks/") {
            return Ok(parked(
                &unit.id,
                &format!("tool {tool_name} declares a non-steps playbook leg: {path}"),
            ));
        }
    }
    for path in &playbook_texts {
        if !join_py(repo, Path::new(path)).is_file() {
            return Ok(parked(
                &unit.id,
                &format!("workbook leg {path} does not resolve"),
            ));
        }
    }
    let count = playbooks.len();
    if count > 1
        && !matches!(unit.verify, J::Null)
        && !matches!(&unit.verify, J::Array(items) if items.len() == count)
    {
        return Ok(parked(
            &unit.id,
            &format!(
                "tool {tool_name} has {count} workbooks: verify must be a list of {count} predicates"
            ),
        ));
    }
    Ok(J::object(vec![
        ("id", J::text(&unit.id)),
        ("status", J::text("bound")),
        ("tool", J::text(&tool_name)),
        ("run_id", J::Null),
        (
            "workbook",
            if count == 1 {
                playbooks[0].clone()
            } else {
                J::Null
            },
        ),
        ("workbooks", J::Array(playbooks)),
        ("selection_mode", J::text(&mode)),
        ("reason", J::text(selection.rationale())),
        ("kickoff", J::Null),
        ("assignment", J::Null),
        ("assignments", J::Array(Vec::new())),
        ("verify", unit.verify.clone()),
    ]))
}

// ---------------------------------------------------------------------------
// Brief rendering
// ---------------------------------------------------------------------------

#[allow(clippy::too_many_arguments)]
fn render_assignment(
    unit: &Unit,
    binding: &J,
    goal: &str,
    playbook_text: &str,
    workbook: Option<&str>,
    index: usize,
    count: usize,
    discipline: &str,
    skill_refs: &str,
) -> String {
    let workbook = workbook.map(str::to_owned).unwrap_or_else(|| {
        binding
            .get("workbook")
            .map_or_else(|| "None".to_owned(), str_j)
    });
    let label = if count > 1 {
        format!("{workbook} ({index} of {count})")
    } else {
        workbook.clone()
    };
    let tool = binding.get("tool").map_or_else(|| "None".to_owned(), str_j);
    let run_id = binding
        .get("run_id")
        .map_or_else(|| "None".to_owned(), str_j);
    let mut out = format!(
        "# Unit {} — subcommand {tool}\n\n\
         Worker brief: {WORKER_BRIEF}\n\
         Run record: {run_id} (.gsd/{tool}/runs/{run_id}.json)\n\
         Workbook: {label}\n\n\
         ## Workbook steps (verbatim source: {workbook})\n\n\
         {playbook_text}\n\n\
         ## Goal\n\n{goal}\n\n\
         ## Task\n\n{}\n\n",
        unit.id, unit.task
    );
    if !skill_refs.is_empty() {
        out.push_str(skill_refs);
        out.push('\n');
    }
    if !discipline.is_empty() {
        out.push_str(discipline);
        out.push('\n');
    }
    out.push_str(
        "## Bar\n\n\
         No bar stated: the change must be no worse than its base and \
         pass its own tests. The kickoff bar is the whole bar.\n",
    );
    out
}

fn render_kickoff(
    unit: &Unit,
    goal: &str,
    assignment_rel: &str,
    assignment_rels: Option<&[String]>,
) -> String {
    let head = format!("{KICKOFF_LINE1}\n\nGoal: {goal}\nTask: {}\n", unit.task);
    match assignment_rels {
        None => format!("{head}Assignment: {assignment_rel}\n"),
        Some(rels) => {
            let mut out = format!("{head}Assignments (run in order, one workbook each):\n");
            for (index, rel) in rels.iter().enumerate() {
                out.push_str(&format!("  {}. {rel}\n", index + 1));
            }
            out
        }
    }
}

// ---------------------------------------------------------------------------
// Dispatch-time record binding, events
// ---------------------------------------------------------------------------

fn verify_digest(fanout_id: &str, unit_id: &str, verify: &J) -> String {
    let blob = pyjson::dumps_line(&Loaded::Array(vec![
        Loaded::Str(points(fanout_id)),
        Loaded::Str(points(unit_id)),
        to_loaded(verify),
    ]));
    format!("{:x}", Sha256::digest(blob.as_bytes()))
}

fn record_dispatch(
    repo: &Path,
    run_id: &str,
    fanout_id: &str,
    unit_id: &str,
    verify: &J,
) -> Outcome<()> {
    let (mut record, path) = runner::find_run(repo, run_id).map_err(FanoutFail::Runner)?;
    record.set(
        FANOUT_UNIT_KEY,
        J::Array(vec![J::text(fanout_id), J::text(unit_id)]),
    );
    record.set(
        VERIFY_DIGEST_KEY,
        J::text(&verify_digest(fanout_id, unit_id, verify)),
    );
    runner::atomic_write_json(&path, &record).map_err(FanoutFail::Runner)
}

fn predates_binding(record: &J) -> bool {
    record.get(VERIFY_DIGEST_KEY).is_none() && record.get(FANOUT_UNIT_KEY).is_none()
}

fn warn_unverified(unit_id: &str, run_id: &str) {
    eprintln!(
        "WARNING: --accept-unverified: unit {unit_id} (run {run_id}) has no \
         dispatch-time binding; its manifest is not authenticated"
    );
}

fn fail_aborted_runs(repo: &Path, registry: &Registry, run_ids: &[String]) {
    for run_id in run_ids {
        let outcome = runner::transition(
            repo,
            &registry.runner,
            run_id,
            "failed",
            None,
            "fan-out dispatch aborted",
        );
        if let Err(fail) = outcome {
            eprintln!(
                "WARNING: aborted dispatch left run {run_id} live: {}",
                fail_text(&fail)
            );
        }
    }
}

fn fanout_dir(repo: &Path, fanout_id: &str) -> PathBuf {
    repo.join(STATE_ROOT).join(FANOUT_SUBDIR).join(fanout_id)
}

fn emit(repo: &Path, fanout_id: &str, type_: &str, fields: &Fields) -> bool {
    dispatch_events::emit(repo, fanout_id, type_, fields)
}

fn text_field(value: Option<&J>) -> Option<Text> {
    match value {
        Some(J::Str(found)) => Some(found.clone()),
        _ => None,
    }
}

// ---------------------------------------------------------------------------
// Plan and dispatch
// ---------------------------------------------------------------------------

fn plan(repo: &Path, registry: &Registry, assignment: &J) -> Outcome<(u8, J)> {
    let (goal, units) = validate_assignment(assignment)?;
    let mut claimed: HashMap<String, String> = HashMap::new();
    let mut out_units: Vec<J> = Vec::new();
    for unit in &units {
        let mut binding = resolve_binding(repo, registry, unit)?;
        if binding.get("status").and_then(J::as_str).as_deref() == Some("bound") {
            let tool = binding.get("tool").and_then(J::as_str).unwrap_or_default();
            if let Some(first) = claimed.get(&tool) {
                binding = parked(
                    &unit.id,
                    &format!("same-tool collision with unit {first} ({tool})"),
                );
            } else {
                claimed.insert(tool, unit.id.clone());
            }
        }
        out_units.push(binding);
    }
    let bound = out_units
        .iter()
        .filter(|unit| unit.get("status").and_then(J::as_str).as_deref() == Some("bound"))
        .count();
    let total = out_units.len();
    let payload = J::object(vec![
        ("goal", J::text(&goal)),
        ("registry_tools", J::int(registry.tools.len() as i64)),
        ("units", J::Array(out_units)),
        ("bound", J::int(bound as i64)),
        ("parked", J::int((total - bound) as i64)),
        ("would_persist", J::Bool(false)),
    ]);
    Ok((u8::from(bound != total), payload))
}

#[allow(clippy::too_many_lines)]
fn dispatch(repo: &Path, registry: &Registry, assignment: &J, dry_run: bool) -> Outcome<(u8, J)> {
    let (goal, units) = validate_assignment(assignment)?;
    // Pre-validate ALL explicit tool names before any side effect.
    for unit in &units {
        if let Some(explicit) = &unit.tool
            && !registry.by_name.contains_key(explicit)
        {
            return Err(usage(format!(
                "unknown tool {} for unit {}",
                repr_str(explicit),
                repr_str(&unit.id)
            )));
        }
    }
    let (overlay, overlay_warnings) = match superpowers::load(repo) {
        Ok((overlay, warnings)) => (
            overlay,
            warnings
                .iter()
                .map(|warning| string(warning))
                .collect::<Vec<String>>(),
        ),
        Err(tool_registry::Refusal::Said(message)) => {
            return Err(usage(string(&message)));
        }
        Err(tool_registry::Refusal::Broken(message)) => {
            return Err(usage(message));
        }
    };
    for warning in &overlay_warnings {
        eprintln!("WARNING: {warning}");
    }
    let fanout_id: Option<String> = if dry_run {
        None
    } else {
        Some(mint_fanout_id())
    };
    let mut claimed: HashMap<String, String> = HashMap::new();
    let mut out_units: Vec<J> = Vec::new();
    let fdir = fanout_id.as_deref().map(|id| fanout_dir(repo, id));
    if let Some(fdir) = &fdir {
        if let Some(parent) = fdir.parent() {
            fs::create_dir_all(parent).map_err(|error| os_said(&error, parent))?;
        }
        match fs::create_dir(fdir) {
            Ok(()) => {}
            Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => {
                return Ok((
                    3,
                    J::object(vec![(
                        "error",
                        J::text(&format!("fanout dir already exists: {}", path_text(fdir))),
                    )]),
                ));
            }
            Err(error) => return Err(os_said(&error, fdir)),
        }
    }

    let build_payload = |out_units: &[J]| -> J {
        let bound = out_units
            .iter()
            .filter(|unit| unit.get("status").and_then(J::as_str).as_deref() == Some("bound"))
            .count();
        let mut entries: Vec<(&str, J)> = vec![
            ("fanout_id", fanout_id.as_deref().map_or(J::Null, J::text)),
            ("goal", J::text(&goal)),
            ("registry_tools", J::int(registry.tools.len() as i64)),
            ("units", J::Array(out_units.to_vec())),
            ("bound", J::int(bound as i64)),
            ("parked", J::int((out_units.len() - bound) as i64)),
            ("would_persist", J::Bool(dry_run)),
        ];
        if !overlay_warnings.is_empty() {
            entries.push((
                "warnings",
                J::Array(
                    overlay_warnings
                        .iter()
                        .map(|warning| J::text(warning))
                        .collect(),
                ),
            ));
        }
        J::Object(
            entries
                .into_iter()
                .map(|(key, value)| (points(key), value))
                .collect(),
        )
    };

    let mut recorded: Vec<String> = Vec::new();
    let mut run_units = |out_units: &mut Vec<J>, recorded: &mut Vec<String>| -> Outcome<()> {
        for unit in &units {
            let mut binding = resolve_binding(repo, registry, unit)?;
            if binding.get("status").and_then(J::as_str).as_deref() == Some("parked") {
                out_units.push(binding);
                continue;
            }
            let tool = binding.get("tool").and_then(J::as_str).unwrap_or_default();
            let applied: Vec<String> = overlay.as_ref().map_or_else(Vec::new, |overlay| {
                overlay
                    .skills_for(&points(&tool))
                    .iter()
                    .map(|skill| string(skill))
                    .collect()
            });
            if !applied.is_empty() {
                binding.set(
                    "superpowers",
                    J::Array(applied.iter().map(|skill| J::text(skill)).collect()),
                );
            }
            if let Some(first) = claimed.get(&tool) {
                out_units.push(parked(
                    &unit.id,
                    &format!("same-tool collision with unit {first} ({tool})"),
                ));
                continue;
            }
            if dry_run {
                let holders = runner::lock_holders(repo, &HashSet::from([tool.clone()]));
                if let Some(holder) = holders.first() {
                    let holder_id = holder
                        .get("run_id")
                        .map_or_else(|| "None".to_owned(), str_j);
                    out_units.push(parked(
                        &unit.id,
                        &format!("same-tool live holder {holder_id} ({tool})"),
                    ));
                    continue;
                }
                claimed.insert(tool.clone(), unit.id.clone());
                out_units.push(binding);
                continue;
            }
            let (code, out) = runner::dispatch(
                repo,
                &registry.runner,
                &unit.task,
                unit.tool.as_deref(),
                false,
                false,
            )
            .map_err(FanoutFail::Runner)?;
            if code == runner::EXIT_BLOCKED {
                let refusal = out.get("refusal");
                let holder = refusal
                    .and_then(|refusal| refusal.get("existing_run_id"))
                    .filter(|holder| holder.truthy())
                    .map_or_else(|| "live holder".to_owned(), str_j);
                out_units.push(parked(
                    &unit.id,
                    &format!("same-tool live holder {holder} ({tool})"),
                ));
                continue;
            }
            let run_id = out
                .get("work_order")
                .and_then(|order| order.get("run_id"))
                .and_then(J::as_str)
                .unwrap_or_default();
            recorded.push(run_id.clone());
            record_dispatch(
                repo,
                &run_id,
                fanout_id.as_deref().unwrap_or_default(),
                &unit.id,
                &binding.get("verify").cloned().unwrap_or(J::Null),
            )?;
            binding.set("run_id", J::text(&run_id));
            binding.set(
                "selection_mode",
                out.get("selection")
                    .and_then(|selection| selection.get("mode"))
                    .cloned()
                    .unwrap_or(J::Null),
            );
            claimed.insert(tool.clone(), unit.id.clone());
            out_units.push(binding);
            let index = out_units.len() - 1;
            // The manifest names the run before any brief work.
            if let Some(fdir) = &fdir {
                let manifest = build_payload(out_units);
                fsio::atomic_write_json(
                    &fdir.join("manifest.json"),
                    &to_loaded(&manifest),
                    Some(0o644),
                    true,
                )
                .map_err(|error| os_said(&error, &fdir.join("manifest.json")))?;
            }
            let workbooks: Vec<String> = out_units[index]
                .get("workbooks")
                .and_then(J::as_array)
                .map(|items| items.iter().map(str_j).collect())
                .unwrap_or_default();
            let count = workbooks.len();
            let base = format!(
                "{STATE_ROOT}/{FANOUT_SUBDIR}/{}/unit-{}",
                fanout_id.as_deref().unwrap_or_default(),
                unit.id
            );
            let names: Vec<String> = if count == 1 {
                vec![format!("{base}.assignment.md")]
            } else {
                (1..=count)
                    .map(|i| format!("{base}.workbook-{i}.assignment.md"))
                    .collect()
            };
            let discipline =
                superpowers::render(repo, &overlay, &tool).map_err(FanoutFail::Said)?;
            let loaded_tool = registry
                .loaded_by_name
                .get(&tool)
                .cloned()
                .unwrap_or(Loaded::Null);
            let skill_refs = skill_chains::render_tool_refs(repo, &loaded_tool);
            for (i, (workbook, rel)) in workbooks.iter().zip(names.iter()).enumerate() {
                let workbook_path = join_py(repo, Path::new(workbook));
                let text = pyread::read_text(&workbook_path)
                    .map_err(|said| FanoutFail::Said(string(&said)))?;
                let rendered = render_assignment(
                    unit,
                    &out_units[index],
                    &goal,
                    &text,
                    Some(workbook),
                    i + 1,
                    count,
                    &discipline,
                    &skill_refs,
                );
                let target = join_py(repo, Path::new(rel));
                fsio::atomic_write(&target, rendered.as_bytes(), Some(0o644), false)
                    .map_err(|error| os_said(&error, &target))?;
            }
            let kickoff_rel = format!("{base}.kickoff.txt");
            let kickoff = render_kickoff(
                unit,
                &goal,
                &names[0],
                if count > 1 { Some(&names) } else { None },
            );
            let target = join_py(repo, Path::new(&kickoff_rel));
            fsio::atomic_write(&target, kickoff.as_bytes(), Some(0o644), false)
                .map_err(|error| os_said(&error, &target))?;
            out_units[index].set(
                "assignments",
                J::Array(names.iter().map(|name| J::text(name)).collect()),
            );
            out_units[index].set(
                "assignment",
                if count == 1 {
                    J::text(&names[0])
                } else {
                    J::Null
                },
            );
            out_units[index].set("kickoff", J::text(&kickoff_rel));
        }
        if !dry_run && let Some(fdir) = &fdir {
            let manifest = build_payload(out_units);
            fsio::atomic_write_json(
                &fdir.join("manifest.json"),
                &to_loaded(&manifest),
                Some(0o644),
                true,
            )
            .map_err(|error| os_said(&error, &fdir.join("manifest.json")))?;
        }
        Ok(())
    };

    if let Err(fail) = run_units(&mut out_units, &mut recorded) {
        fail_aborted_runs(repo, registry, &recorded);
        if let Some(fdir) = &fdir {
            let mut aborted = build_payload(&out_units);
            aborted.set("aborted", J::Bool(true));
            if let Err(error) = fsio::atomic_write_json(
                &fdir.join("manifest.json"),
                &to_loaded(&aborted),
                Some(0o644),
                true,
            ) {
                eprintln!(
                    "WARNING: could not mark {} aborted: {}",
                    fanout_id.as_deref().unwrap_or_default(),
                    string(&pyread::os_error(&error, &fdir.join("manifest.json")))
                );
            }
        }
        return Err(fail);
    }
    let payload = build_payload(&out_units);
    let bound = payload.get("bound").and_then(|bound| match bound {
        J::Int(digits) => digits.parse::<usize>().ok(),
        _ => None,
    });
    if !dry_run {
        let fanout_id = fanout_id.as_deref().unwrap_or_default();
        emit(
            repo,
            fanout_id,
            "run.started",
            &Fields {
                detail: Some(Loaded::Object(BTreeMap::from([(
                    points("units"),
                    Loaded::Int(out_units.len().to_string()),
                )]))),
                ..Fields::default()
            },
        );
        for entry in &out_units {
            if entry.get("status").and_then(J::as_str).as_deref() == Some("bound") {
                emit(
                    repo,
                    fanout_id,
                    "unit.bound",
                    &Fields {
                        unit_id: text_field(entry.get("id")),
                        subcommand: text_field(entry.get("tool")),
                        workbook: text_field(entry.get("workbook")),
                        workbooks: entry.get("workbooks").and_then(J::as_array).map(|items| {
                            items
                                .iter()
                                .filter_map(|item| text_field(Some(item)))
                                .collect()
                        }),
                        record_id: text_field(entry.get("run_id")),
                        ..Fields::default()
                    },
                );
            } else {
                emit(
                    repo,
                    fanout_id,
                    "unit.parked",
                    &Fields {
                        unit_id: text_field(entry.get("id")),
                        error: Some((
                            Some(points("parked")),
                            entry.get("reason").and_then(|reason| match reason {
                                J::Str(found) => Some(found.clone()),
                                _ => None,
                            }),
                        )),
                        ..Fields::default()
                    },
                );
            }
        }
    }
    let total = out_units.len();
    Ok((u8::from(bound != Some(total)), payload))
}

fn now_stamp() -> String {
    let now = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default();
    let secs = now.as_secs() as i64;
    let days = secs.div_euclid(86_400);
    let rest = secs.rem_euclid(86_400);
    let (year, month, day) = pytime::civil(days);
    format!(
        "{year:04}{month:02}{day:02}T{:02}{:02}{:02}Z",
        rest / 3600,
        (rest % 3600) / 60,
        rest % 60
    )
}

fn mint_fanout_id() -> String {
    let mut random = [0u8; 4];
    if let Ok(mut file) = fs::File::open("/dev/urandom") {
        let _ = file.read_exact(&mut random);
    }
    let hex: String = random.iter().map(|byte| format!("{byte:02x}")).collect();
    format!("fanout-{}-{hex}", now_stamp())
}

// ---------------------------------------------------------------------------
// Join: predicate re-execution and the verdict gate
// ---------------------------------------------------------------------------

struct Step {
    workbook: J,
    ok: bool,
    reason: String,
}

fn steps_field(steps: &[Step]) -> Vec<(&str, J)> {
    if steps.len() > 1 {
        vec![(
            "steps",
            J::Array(
                steps
                    .iter()
                    .map(|step| {
                        J::object(vec![
                            ("workbook", step.workbook.clone()),
                            ("ok", J::Bool(step.ok)),
                            ("reason", J::text(&step.reason)),
                        ])
                    })
                    .collect(),
            ),
        )]
    } else {
        Vec::new()
    }
}

fn event_steps(steps: &[Step]) -> Option<Vec<(Text, bool)>> {
    if steps.len() <= 1 {
        return None;
    }
    Some(
        steps
            .iter()
            .map(|step| {
                (
                    text_field(Some(&step.workbook)).unwrap_or_default(),
                    step.ok,
                )
            })
            .collect(),
    )
}

/// (ok, reason, steps) — re-execute EVERY orchestrator predicate of `unit`.
fn verify_unit_steps(repo: &Path, unit: &J) -> (bool, String, Vec<Step>) {
    let mut workbooks = unit_workbooks(unit);
    if workbooks.is_empty() {
        workbooks.push(J::Null);
    }
    let count = workbooks.len();
    let verify = unit.get("verify").cloned().unwrap_or(J::Null);
    let predicates: Vec<J> = match &verify {
        J::Array(items) => items.clone(),
        J::Null => vec![J::Null; count],
        other => vec![other.clone()],
    };
    if predicates.len() != count {
        return (
            false,
            format!("verify does not match the unit's {count} workbooks"),
            Vec::new(),
        );
    }
    let mut steps: Vec<Step> = Vec::new();
    for (workbook, predicate) in workbooks.iter().zip(predicates.iter()) {
        let (ok, why) = verify_unit_predicate(repo, predicate);
        steps.push(Step {
            workbook: workbook.clone(),
            ok,
            reason: why,
        });
    }
    if count == 1 {
        return (steps[0].ok, steps[0].reason.clone(), steps);
    }
    let failed = steps
        .iter()
        .enumerate()
        .filter(|(_, step)| !step.ok)
        .map(|(index, step)| {
            format!(
                "workbook {}/{count} {}: {}",
                index + 1,
                str_j(&step.workbook),
                step.reason
            )
        })
        .collect::<Vec<_>>()
        .join("; ");
    if !failed.is_empty() {
        return (false, failed, steps);
    }
    (
        true,
        format!("orchestrator verification predicates re-executed exit 0 ({count} workbooks)"),
        steps,
    )
}

/// (ok, reason) — re-execute the ORCHESTRATOR-supplied predicate of one workbook.
fn verify_unit_predicate(repo: &Path, verify: &J) -> (bool, String) {
    let Some(predicate) = verify.as_str().filter(|text| !text.trim().is_empty()) else {
        return (
            false,
            "no orchestrator verification predicate for this unit".to_owned(),
        );
    };
    let spawned = Command::new("/bin/sh")
        .arg("-c")
        .arg(&predicate)
        .current_dir(repo)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .process_group(0)
        .spawn();
    let mut child = match spawned {
        Ok(child) => child,
        Err(error) => {
            return (
                false,
                format!(
                    "verification predicate unrunnable: {}",
                    string(&pyread::os_error(&error, Path::new("/bin/sh")))
                ),
            );
        }
    };
    let (exited, status) = await_exit(&mut child, Duration::from_secs(COMMAND_TIMEOUT_S));
    let returncode = kill_group_and_reap(&mut child, status);
    if !exited {
        return (
            false,
            format!("verification predicate timed out ({COMMAND_TIMEOUT_S}s)"),
        );
    }
    let Some(returncode) = returncode else {
        return (
            false,
            "verification predicate could not be reaped".to_owned(),
        );
    };
    if returncode != 0 {
        return (
            false,
            format!("verification predicate exit {returncode} (not 0)"),
        );
    }
    (
        true,
        "orchestrator verification predicate re-executed exit 0".to_owned(),
    )
}

/// True once the leader exits within `timeout`, with its exit status. The
/// script polls with `os.waitid(..., WNOWAIT)` so the leader stays unreaped
/// until the group is killed; `try_wait` reaps it, so the group is killed
/// immediately afterwards in [`kill_group_and_reap`], before the pid can be
/// recycled in practice.
fn await_exit(child: &mut Child, timeout: Duration) -> (bool, Option<std::process::ExitStatus>) {
    let deadline = Instant::now() + timeout;
    let mut delay = Duration::from_micros(500);
    loop {
        match child.try_wait() {
            Ok(Some(status)) => return (true, Some(status)),
            Ok(None) => {}
            Err(_) => return (false, None),
        }
        let remaining = deadline.saturating_duration_since(Instant::now());
        if remaining.is_zero() {
            return (false, None);
        }
        delay = (delay * 2).min(Duration::from_millis(50));
        std::thread::sleep(delay.min(remaining));
    }
}

/// Kill the predicate's process group and reap the leader; bounded, as the
/// script's `_kill_group_and_reap`. The group is signalled through the `kill`
/// command (this crate forbids `unsafe`, so no `killpg` call): `-KILL -<pgid>`,
/// falling back to killing the leader alone.
fn kill_group_and_reap(child: &mut Child, status: Option<std::process::ExitStatus>) -> Option<i32> {
    let mut status = status;
    if status.is_none() {
        // The leader may still be running (timeout): signal its group.
        let pgid = child.id();
        let signalled = Command::new("kill")
            .arg("-KILL")
            .arg(format!("-{pgid}"))
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status()
            .is_ok_and(|code| code.success());
        if !signalled {
            let _ = child.kill();
        }
    } else {
        // The leader exited but its group may hold backgrounded children:
        // the script signals the group while the leader is unreaped; here
        // the leader is reaped, so signal the group best-effort at once.
        let pgid = child.id();
        let _ = Command::new("kill")
            .arg("-KILL")
            .arg(format!("-{pgid}"))
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status();
    }
    if status.is_none() {
        let deadline = Instant::now() + Duration::from_secs(KILL_WAIT_S);
        loop {
            match child.try_wait() {
                Ok(Some(found)) => {
                    status = Some(found);
                    break;
                }
                Ok(None) => {
                    if Instant::now() >= deadline {
                        return None;
                    }
                    std::thread::sleep(Duration::from_millis(1));
                }
                Err(_) => return None,
            }
        }
    }
    let status = status?;
    Some(match status.code() {
        Some(code) => code,
        None => -status.signal().unwrap_or_default(),
    })
}

fn fanout_id_ok(value: &str) -> bool {
    let bytes = value.as_bytes();
    if bytes.len() != 32 || !value.starts_with("fanout-") {
        return false;
    }
    let digits =
        |range: std::ops::Range<usize>| bytes[range].iter().all(|byte| byte.is_ascii_digit());
    digits(7..15)
        && bytes[15] == b'T'
        && digits(16..22)
        && bytes[22] == b'Z'
        && bytes[23] == b'-'
        && bytes[24..32]
            .iter()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(byte))
}

fn read_json_file(path: &Path) -> Outcome<J> {
    let text = pyread::read_text(path).map_err(|said| FanoutFail::Said(string(&said)))?;
    runner::parse(&points(&text)).map_err(|fail| match fail {
        Fail::Said(message) => FanoutFail::Said(message),
        other => FanoutFail::Runner(other),
    })
}

#[allow(clippy::too_many_lines)]
fn join(
    repo: &Path,
    registry: &Registry,
    fanout_id: &str,
    results: &J,
    accept_unverified: bool,
) -> Outcome<(u8, J)> {
    if !fanout_id_ok(fanout_id) {
        return Err(usage(format!("invalid fanout id {}", repr_str(fanout_id))));
    }
    let fdir = fanout_dir(repo, fanout_id);
    let manifest_path = fdir.join("manifest.json");
    if !manifest_path.is_file() {
        return Err(usage(format!("no manifest for {fanout_id}")));
    }
    let manifest = read_json_file(&manifest_path)?;
    if manifest.get("aborted").is_some_and(J::truthy) {
        return Err(usage(format!(
            "{fanout_id} was aborted during dispatch; dispatch again"
        )));
    }
    if !matches!(results, J::Object(_))
        || results.get("fanout_id").and_then(J::as_str).as_deref() != Some(fanout_id)
    {
        return Err(usage("results.fanout_id does not match".to_owned()));
    }
    let mut by_id: HashMap<String, J> = HashMap::new();
    if let Some(items) = results.get("results").and_then(J::as_array) {
        for item in items {
            if matches!(item, J::Object(_))
                && let Some(id) = item.get("id").and_then(J::as_str)
            {
                by_id.insert(id, item.get("verdict").cloned().unwrap_or(J::Null));
            }
        }
    }
    let manifest_units: Vec<J> = manifest
        .get("units")
        .and_then(J::as_array)
        .map(<[J]>::to_vec)
        .unwrap_or_default();
    let mut out_units: Vec<J> = Vec::new();
    let mut done = 0usize;
    let mut refused = 0usize;
    let mut no_result = 0usize;
    let mut events = 0usize;
    for unit in &manifest_units {
        if unit.get("status").and_then(J::as_str).as_deref() != Some("bound") {
            continue;
        }
        let uid = unit.get("id").and_then(J::as_str).unwrap_or_default();
        let run_id = unit
            .get("run_id")
            .and_then(J::as_str)
            .unwrap_or_default()
            .to_owned();
        let Some(verdict) = by_id.get(&uid) else {
            out_units.push(J::object(vec![
                ("id", J::text(&uid)),
                ("run_id", J::text(&run_id)),
                ("status", J::text("no-result")),
                ("reason", J::text("no verdict supplied for this unit")),
            ]));
            no_result += 1;
            continue;
        };
        let verdict = verdict.clone();
        let (record, _) = runner::find_run(repo, &run_id).map_err(FanoutFail::Runner)?;
        let record_tool = record.get("tool").and_then(J::as_str).unwrap_or_default();
        let Some(tool) = registry.by_name.get(&record_tool) else {
            return Err(FanoutFail::Runner(Fail::Runner(format!(
                "run {run_id} names tool {} absent from the registry",
                repr_str(&record_tool)
            ))));
        };
        let tool = tool.clone();
        let unverified = accept_unverified && predates_binding(&record);
        let record_status = record
            .get("status")
            .and_then(J::as_str)
            .unwrap_or_default()
            .to_owned();
        if runner::TERMINAL.contains(&record_status.as_str()) {
            if record_status == "done" {
                let recorded = runner::validate_verdict(
                    repo,
                    &tool,
                    record.get("verdict").unwrap_or(&J::Null),
                );
                let binding = J::Array(vec![J::text(fanout_id), J::text(&uid)]);
                if record.get(FANOUT_UNIT_KEY) != Some(&binding) && !unverified {
                    out_units.push(J::object(vec![
                        ("id", J::text(&uid)),
                        ("run_id", J::text(&run_id)),
                        ("status", J::text("refused")),
                        (
                            "reason",
                            J::text(
                                "run was not dispatched for this fan-out unit \
                                 (a done run is final: dispatch the unit again, \
                                 or pass --accept-unverified if it was \
                                 dispatched before unit binding)",
                            ),
                        ),
                    ]));
                    refused += 1;
                    continue;
                }
                if !recorded.is_empty() {
                    out_units.push(J::object(vec![
                        ("id", J::text(&uid)),
                        ("run_id", J::text(&run_id)),
                        ("status", J::text("refused")),
                        (
                            "reason",
                            J::text(&format!(
                                "run marked done without a valid recorded verdict: {}",
                                recorded.join("; ")
                            )),
                        ),
                    ]));
                    refused += 1;
                    continue;
                }
                if unverified {
                    warn_unverified(&uid, &run_id);
                }
                out_units.push(J::object(vec![
                    ("id", J::text(&uid)),
                    ("run_id", J::text(&run_id)),
                    ("status", J::text("done")),
                    ("reason", J::text("run already done (idempotent re-join)")),
                ]));
                done += 1;
            } else {
                out_units.push(J::object(vec![
                    ("id", J::text(&uid)),
                    ("run_id", J::text(&run_id)),
                    ("status", J::text("refused")),
                    (
                        "reason",
                        J::text(&format!("run already {record_status} (terminal)")),
                    ),
                ]));
                refused += 1;
            }
            continue;
        }
        let unit_wbs = unit_workbooks(unit);
        let ident = Fields {
            unit_id: Some(points(&uid)),
            subcommand: text_field(unit.get("tool")),
            workbook: text_field(unit.get("workbook")),
            workbooks: if unit_wbs.len() > 1 {
                Some(
                    unit_wbs
                        .iter()
                        .filter_map(|workbook| text_field(Some(workbook)))
                        .collect(),
                )
            } else {
                None
            },
            record_id: Some(points(&run_id)),
            ..Fields::default()
        };
        let mut errors = runner::validate_verdict(repo, &tool, &verdict);
        match record.get(VERIFY_DIGEST_KEY) {
            None | Some(J::Null) => {
                if !unverified {
                    errors.push(
                        "run record has no dispatch-time predicate digest; move the \
                         run to failed (runner.py transition) and dispatch again, or \
                         pass --accept-unverified if it was dispatched before \
                         predicate binding"
                            .to_owned(),
                    );
                }
            }
            Some(digest) => {
                let expected =
                    verify_digest(fanout_id, &uid, unit.get("verify").unwrap_or(&J::Null));
                if *digest != J::text(&expected) {
                    errors.push(
                        "manifest verify predicate differs from the one recorded at dispatch"
                            .to_owned(),
                    );
                }
            }
        }
        if !errors.is_empty() {
            let reason = errors.join("; ");
            out_units.push(J::object(vec![
                ("id", J::text(&uid)),
                ("run_id", J::text(&run_id)),
                ("status", J::text("refused")),
                ("reason", J::text(&reason)),
            ]));
            refused += 1;
            events += 1;
            emit(
                repo,
                fanout_id,
                "unit.failed",
                &Fields {
                    error: Some((Some(points("refused")), Some(points(&reason)))),
                    ..ident_copy(&ident)
                },
            );
            continue;
        }
        if unverified {
            warn_unverified(&uid, &run_id);
        }
        events += 1;
        emit(repo, fanout_id, "unit.started", &ident);
        let (ok, reason, steps) = verify_unit_steps(repo, unit);
        if !ok {
            let mut entries = vec![
                ("id", J::text(&uid)),
                ("run_id", J::text(&run_id)),
                ("status", J::text("refused")),
                ("reason", J::text(&reason)),
            ];
            entries.extend(steps_field(&steps));
            out_units.push(J::object(entries));
            refused += 1;
            emit(
                repo,
                fanout_id,
                "unit.failed",
                &Fields {
                    error: Some((Some(points("refused")), Some(points(&reason)))),
                    steps: event_steps(&steps),
                    ..ident_copy(&ident)
                },
            );
            continue;
        }
        let transition = |state: &str, verdict: Option<&J>| {
            runner::transition(repo, &registry.runner, &run_id, state, verdict, "")
        };
        let path: &[&str] = match record_status.as_str() {
            "selected" | "parked-hitl" => &["running", "verifying"],
            "running" => &["verifying"],
            _ => &[],
        };
        let mut gate: Option<String> = None;
        let mut outcome: Result<(), FanoutFail> = Ok(());
        for state in path {
            match transition(state, None) {
                Ok(_) => {}
                Err(Fail::Gate(message)) => {
                    gate = Some(message);
                    break;
                }
                Err(other) => {
                    outcome = Err(FanoutFail::Runner(other));
                    break;
                }
            }
        }
        if outcome.is_ok() && gate.is_none() {
            match transition("done", Some(&verdict)) {
                Ok(_) => {}
                Err(Fail::Gate(message)) => gate = Some(message),
                Err(other) => outcome = Err(FanoutFail::Runner(other)),
            }
        }
        outcome?;
        if let Some(message) = gate {
            let mut entries = vec![
                ("id", J::text(&uid)),
                ("run_id", J::text(&run_id)),
                ("status", J::text("refused")),
                ("reason", J::text(&message)),
            ];
            entries.extend(steps_field(&steps));
            out_units.push(J::object(entries));
            refused += 1;
            emit(
                repo,
                fanout_id,
                "unit.failed",
                &Fields {
                    error: Some((Some(points("refused")), Some(points(&message)))),
                    steps: event_steps(&steps),
                    ..ident_copy(&ident)
                },
            );
            continue;
        }
        let mut entries = vec![
            ("id", J::text(&uid)),
            ("run_id", J::text(&run_id)),
            ("status", J::text("done")),
            ("reason", J::text("verdict passed; run completed")),
        ];
        entries.extend(steps_field(&steps));
        out_units.push(J::object(entries));
        done += 1;
        emit(
            repo,
            fanout_id,
            "unit.succeeded",
            &Fields {
                steps: event_steps(&steps),
                ..ident_copy(&ident)
            },
        );
    }
    if no_result == 0 && events > 0 {
        let parked_count = manifest_units
            .iter()
            .filter(|unit| unit.get("status").and_then(J::as_str).as_deref() != Some("bound"))
            .count();
        let detail = Loaded::Object(BTreeMap::from([
            (points("succeeded"), Loaded::Int(done.to_string())),
            (points("failed"), Loaded::Int(refused.to_string())),
            (points("parked"), Loaded::Int(parked_count.to_string())),
            (points("pending"), Loaded::Int("0".to_owned())),
        ]));
        emit(
            repo,
            fanout_id,
            "run.finished",
            &Fields {
                detail: Some(detail),
                ..Fields::default()
            },
        );
    }
    let payload = J::object(vec![
        ("fanout_id", J::text(fanout_id)),
        ("units", J::Array(out_units)),
        ("done", J::int(done as i64)),
        ("refused", J::int(refused as i64)),
        ("no_result", J::int(no_result as i64)),
    ]);
    Ok((u8::from(refused != 0 || no_result != 0), payload))
}

fn ident_copy(ident: &Fields) -> Fields {
    Fields {
        unit_id: ident.unit_id.clone(),
        subcommand: ident.subcommand.clone(),
        workbook: ident.workbook.clone(),
        workbooks: ident.workbooks.clone(),
        steps: None,
        record_id: ident.record_id.clone(),
        duration_ms: None,
        error: None,
        error_code: None,
        error_summary: None,
        detail: None,
    }
}

// ---------------------------------------------------------------------------
// The command line, as the script's `argparse` reads it.
// ---------------------------------------------------------------------------

const TOP_USAGE: &str = "usage: fanout_dispatch.py [-h] [--repo REPO] [--registry REGISTRY]\n                          [--self-test]\n                          {plan,dispatch,join} ...";
const PLAN_USAGE: &str = "usage: fanout_dispatch.py plan [-h] --assignment ASSIGNMENT";
const DISPATCH_USAGE: &str =
    "usage: fanout_dispatch.py dispatch [-h] --assignment ASSIGNMENT [--dry-run]";
const JOIN_USAGE: &str = "usage: fanout_dispatch.py join [-h] --fanout FANOUT --results RESULTS\n                               [--accept-unverified]";

const TOP_HELP: &str = "usage: fanout_dispatch.py [-h] [--repo REPO] [--registry REGISTRY]\n                          [--self-test]\n                          {plan,dispatch,join} ...\n\nFan-out dispatch binding: N units -> N recorded subcommand runs -> N workbook-\nbound worker briefs; join gates completion on per-unit evidence.\n\npositional arguments:\n  {plan,dispatch,join}\n    plan                pure binding plan (zero writes)\n    dispatch            bind + record runs + write briefs\n    join                verify per-unit evidence, complete runs\n\noptions:\n  -h, --help            show this help message and exit\n  --repo REPO           repo root\n  --registry REGISTRY\n  --self-test\n\nExit codes: plan/dispatch 0 all bound, 1 any parked, 2 usage, 3 refused\n(dispatch: fanout dir exists); join 0 all done, 1 any refused/no-result, 2\nusage. --self-test 0/1.";
const PLAN_HELP: &str = "usage: fanout_dispatch.py plan [-h] --assignment ASSIGNMENT\n\noptions:\n  -h, --help            show this help message and exit\n  --assignment ASSIGNMENT";
const DISPATCH_HELP: &str = "usage: fanout_dispatch.py dispatch [-h] --assignment ASSIGNMENT [--dry-run]\n\noptions:\n  -h, --help            show this help message and exit\n  --assignment ASSIGNMENT\n  --dry-run";
const JOIN_HELP: &str = "usage: fanout_dispatch.py join [-h] --fanout FANOUT --results RESULTS\n                               [--accept-unverified]\n\noptions:\n  -h, --help           show this help message and exit\n  --fanout FANOUT\n  --results RESULTS\n  --accept-unverified  join units dispatched before predicate binding (runs\n                       their manifest predicate unauthenticated)";

const TOP_OPTIONS: &[&str] = &["-h", "--help", "--repo", "--registry", "--self-test"];
const PLAN_OPTIONS: &[&str] = &["-h", "--help", "--assignment"];
const DISPATCH_OPTIONS: &[&str] = &["-h", "--help", "--assignment", "--dry-run"];
const JOIN_OPTIONS: &[&str] = &[
    "-h",
    "--help",
    "--fanout",
    "--results",
    "--accept-unverified",
];
const COMMANDS: &[&str] = &["plan", "dispatch", "join"];

fn top_error(message: &str) -> ExitCode {
    eprintln!("{TOP_USAGE}");
    eprintln!("fanout_dispatch.py: error: {message}");
    ExitCode::from(2)
}

fn sub_error(command: &str, usage: &str, message: &str) -> ExitCode {
    eprintln!("{usage}");
    eprintln!("fanout_dispatch.py {command}: error: {message}");
    ExitCode::from(2)
}

fn print_stdout(text: &str) {
    use std::io::Write as _;
    let _ = writeln!(std::io::stdout(), "{text}");
}

fn error_json(message: &str) -> ExitCode {
    let payload = Loaded::Object(BTreeMap::from([(
        points("error"),
        Loaded::Str(points(message)),
    )]));
    eprintln!("{}", pyjson::dumps_line(&payload));
    ExitCode::from(2)
}

/// The long option a word names, allowing the unambiguous abbreviations
/// `argparse` allows in a subcommand parser.
fn named_option<'a>(word: &str, options: &[&'a str]) -> Option<Option<&'a str>> {
    let long: Vec<&str> = options
        .iter()
        .filter(|option| option.starts_with("--"))
        .copied()
        .collect();
    if let Some(exact) = long.iter().find(|option| **option == word) {
        return Some(Some(exact));
    }
    let matches: Vec<&str> = long
        .iter()
        .filter(|option| option.starts_with(word))
        .copied()
        .collect();
    match matches.as_slice() {
        [one] => Some(Some(one)),
        [] => None,
        _ => Some(None),
    }
}

fn is_option_like(word: &[u8]) -> bool {
    word.len() > 1 && word[0] == b'-' && word != b"--"
}

struct Top {
    repo: Vec<u8>,
    registry: Option<Vec<u8>>,
    self_test: bool,
    command: Option<(String, Vec<Vec<u8>>)>,
    extras: Vec<Vec<u8>>,
}

fn parse_top(arguments: &[&[u8]]) -> Result<Top, ExitCode> {
    let mut top = Top {
        repo: b".".to_vec(),
        registry: None,
        self_test: false,
        command: None,
        extras: Vec::new(),
    };
    let mut at = 0;
    let mut literal = false;
    while at < arguments.len() {
        let raw = arguments[at];
        at += 1;
        if !literal && raw == b"--" {
            literal = true;
            continue;
        }
        if !literal && (raw == b"-h" || raw == b"--help") {
            print_stdout(TOP_HELP);
            return Err(ExitCode::SUCCESS);
        }
        if !literal && is_option_like(raw) {
            let (head, attached) = crate::args::split_attached(raw);
            let head_text = word(head);
            // The top parser has allow_abbrev=False: exact names only.
            let exact = TOP_OPTIONS
                .iter()
                .find(|option| **option == head_text)
                .copied();
            match exact {
                Some(name @ ("--repo" | "--registry")) => {
                    let value = match attached {
                        Some(value) => value.to_vec(),
                        None => {
                            let next = arguments.get(at).copied();
                            match next.filter(|next| crate::args::is_value(next, TOP_OPTIONS)) {
                                Some(next) => {
                                    at += 1;
                                    next.to_vec()
                                }
                                None => {
                                    return Err(top_error(&format!(
                                        "argument {name}: expected one argument"
                                    )));
                                }
                            }
                        }
                    };
                    if name == "--repo" {
                        top.repo = value;
                    } else {
                        top.registry = Some(value);
                    }
                    continue;
                }
                Some("--self-test") => {
                    if let Some(value) = attached {
                        return Err(top_error(&format!(
                            "argument --self-test: ignored explicit argument {}",
                            repr_str(&word(value))
                        )));
                    }
                    top.self_test = true;
                    continue;
                }
                _ => {
                    top.extras.push(raw.to_vec());
                    continue;
                }
            }
        }
        let name = word(raw);
        if COMMANDS.contains(&name.as_str()) {
            let rest: Vec<Vec<u8>> = arguments[at..].iter().map(|word| word.to_vec()).collect();
            top.command = Some((name, rest));
            return Ok(top);
        }
        return Err(top_error(&format!(
            "argument command: invalid choice: {} (choose from plan, dispatch, join)",
            repr_str(&name)
        )));
    }
    Ok(top)
}

struct SubGiven {
    values: Vec<(String, Vec<u8>)>,
    flags: HashSet<String>,
    extras: Vec<Vec<u8>>,
}

impl SubGiven {
    fn last(&self, name: &str) -> Option<String> {
        self.values
            .iter()
            .rev()
            .find(|(given, _)| given == name)
            .map(|(_, value)| word(value))
    }

    fn last_raw(&self, name: &str) -> Option<Vec<u8>> {
        self.values
            .iter()
            .rev()
            .find(|(given, _)| given == name)
            .map(|(_, value)| value.clone())
    }
}

#[allow(clippy::too_many_arguments)]
fn parse_sub(
    command: &str,
    usage: &str,
    help: &str,
    options: &[&str],
    value_options: &[&str],
    flag_options: &[&str],
    words: &[Vec<u8>],
) -> Result<SubGiven, ExitCode> {
    let mut given = SubGiven {
        values: Vec::new(),
        flags: HashSet::new(),
        extras: Vec::new(),
    };
    let mut at = 0;
    let mut literal = false;
    while at < words.len() {
        let raw = &words[at];
        at += 1;
        if !literal && raw == b"--" {
            literal = true;
            continue;
        }
        if !literal && (raw == b"-h" || raw == b"--help") {
            print_stdout(help);
            return Err(ExitCode::SUCCESS);
        }
        if !literal && is_option_like(raw) {
            let (head, attached) = crate::args::split_attached(raw);
            let head_text = word(head);
            match named_option(&head_text, options) {
                Some(Some(name)) if value_options.contains(&name) => {
                    let value = match attached {
                        Some(value) => value.to_vec(),
                        None => {
                            let next = words.get(at);
                            match next.filter(|next| crate::args::is_value(next, options)) {
                                Some(next) => {
                                    at += 1;
                                    next.clone()
                                }
                                None => {
                                    return Err(sub_error(
                                        command,
                                        usage,
                                        &format!("argument {name}: expected one argument"),
                                    ));
                                }
                            }
                        }
                    };
                    given.values.push((name.to_owned(), value));
                    continue;
                }
                Some(Some(name)) if flag_options.contains(&name) => {
                    if let Some(value) = attached {
                        return Err(sub_error(
                            command,
                            usage,
                            &format!(
                                "argument {name}: ignored explicit argument {}",
                                repr_str(&word(value))
                            ),
                        ));
                    }
                    given.flags.insert(name.to_owned());
                    continue;
                }
                _ => {
                    given.extras.push(raw.clone());
                    continue;
                }
            }
        }
        given.extras.push(raw.clone());
    }
    Ok(given)
}

fn report_fail(fail: &FanoutFail) -> ExitCode {
    match fail {
        FanoutFail::Usage(message) => error_json(message),
        FanoutFail::Said(message) => error_json(&format!("I/O or JSON error: {message}")),
        FanoutFail::Runner(Fail::Runner(message)) | FanoutFail::Runner(Fail::Gate(message)) => {
            error_json(message)
        }
        FanoutFail::Runner(Fail::Said(message)) => {
            error_json(&format!("I/O or JSON error: {message}"))
        }
    }
}

pub fn run(arguments: &[&[u8]]) -> ExitCode {
    let top = match parse_top(arguments) {
        Ok(top) => top,
        Err(code) => return code,
    };
    let Some((command, words)) = &top.command else {
        if !top.extras.is_empty() {
            let joined = top
                .extras
                .iter()
                .map(|extra| word(extra))
                .collect::<Vec<_>>()
                .join(" ");
            return top_error(&format!("unrecognized arguments: {joined}"));
        }
        if top.self_test {
            return self_test();
        }
        eprintln!("{TOP_USAGE}");
        eprintln!(
            "fanout_dispatch.py: error: a subcommand (plan/dispatch/join) or --self-test is required"
        );
        return ExitCode::from(2);
    };
    let (usage, help, options, value_options, flag_options): (
        &str,
        &str,
        &[&str],
        &[&str],
        &[&str],
    ) = match command.as_str() {
        "plan" => (PLAN_USAGE, PLAN_HELP, PLAN_OPTIONS, &["--assignment"], &[]),
        "dispatch" => (
            DISPATCH_USAGE,
            DISPATCH_HELP,
            DISPATCH_OPTIONS,
            &["--assignment"],
            &["--dry-run"],
        ),
        _ => (
            JOIN_USAGE,
            JOIN_HELP,
            JOIN_OPTIONS,
            &["--fanout", "--results"],
            &["--accept-unverified"],
        ),
    };
    let given = match parse_sub(
        command,
        usage,
        help,
        options,
        value_options,
        flag_options,
        words,
    ) {
        Ok(given) => given,
        Err(code) => return code,
    };
    let required: &[&str] = match command.as_str() {
        "join" => &["--fanout", "--results"],
        _ => &["--assignment"],
    };
    let missing: Vec<&str> = required
        .iter()
        .filter(|name| given.last(name).is_none())
        .copied()
        .collect();
    if !missing.is_empty() {
        return sub_error(
            command,
            usage,
            &format!(
                "the following arguments are required: {}",
                missing.join(", ")
            ),
        );
    }
    let mut extras = top.extras.clone();
    extras.extend(given.extras.iter().cloned());
    if !extras.is_empty() {
        let joined = extras
            .iter()
            .map(|extra| word(extra))
            .collect::<Vec<_>>()
            .join(" ");
        return top_error(&format!("unrecognized arguments: {joined}"));
    }
    if top.self_test {
        return self_test();
    }
    let repo_raw = PathBuf::from(OsString::from_vec(top.repo.clone()));
    let repo = files::resolve(&repo_raw).unwrap_or(repo_raw);
    if !repo.is_dir() {
        return error_json(&format!("repo is not a directory: {}", word(&top.repo)));
    }
    let registry_path = match &top.registry {
        Some(path) => PathBuf::from(OsString::from_vec(path.clone())),
        None => files::plugin_dir()
            .map(|dir| dir.join("registry/tools.json"))
            .unwrap_or_else(|| PathBuf::from("omp-plugin/registry/tools.json")),
    };
    let registry = match load_registry(&registry_path) {
        Ok(registry) => registry,
        Err(fail) => return report_fail(&fail),
    };
    let outcome = match command.as_str() {
        "plan" | "dispatch" => {
            let path = PathBuf::from(OsString::from_vec(
                given.last_raw("--assignment").unwrap_or_default(),
            ));
            match read_json_file(&path) {
                Ok(assignment) => {
                    if command == "plan" {
                        plan(&repo, &registry, &assignment)
                    } else {
                        dispatch(
                            &repo,
                            &registry,
                            &assignment,
                            given.flags.contains("--dry-run"),
                        )
                    }
                }
                Err(fail) => Err(fail),
            }
        }
        _ => {
            let path = PathBuf::from(OsString::from_vec(
                given.last_raw("--results").unwrap_or_default(),
            ));
            match read_json_file(&path) {
                Ok(results) => join(
                    &repo,
                    &registry,
                    &given.last("--fanout").unwrap_or_default(),
                    &results,
                    given.flags.contains("--accept-unverified"),
                ),
                Err(fail) => Err(fail),
            }
        }
    };
    match outcome {
        Ok((code, payload)) => {
            print_stdout(&dumps_sorted(&payload));
            ExitCode::from(code)
        }
        Err(fail) => report_fail(&fail),
    }
}

// ---------------------------------------------------------------------------
// Self-test (conformance fixtures; the unittest suite mirrors these)
// ---------------------------------------------------------------------------

const FIXTURE_REGISTRY: &str = r#"{
  "registry_version": 1,
  "tools": [
    {
      "name": "alpha-fix",
      "kind": "task",
      "suite_entry": null,
      "workflow": "alpha-fix workflow",
      "subagent": "single worker",
      "skills": [],
      "cues": [["\balpha fix\b", 5, "capability"]],
      "verification": {
        "playbooks": ["plugins/pstack/skills/poteto-mode/playbooks/bug-fix.md"],
        "artefacts": [],
        "done_check": "alpha-fix done",
        "ww_task": null
      },
      "termination": "alpha-fix terminates",
      "failure": "alpha-fix parks",
      "coverage": "covered",
      "entry_point": {"type": "contract", "ref": "omp-plugin/docs/command-suite.md"},
      "state_dir": ".gsd/alpha-fix"
    },
    {
      "name": "beta-build",
      "kind": "task",
      "suite_entry": null,
      "workflow": "beta-build workflow",
      "subagent": "single worker",
      "skills": [],
      "cues": [["\bbeta build\b", 5, "capability"]],
      "verification": {
        "playbooks": ["plugins/pstack/skills/poteto-mode/playbooks/feature.md"],
        "artefacts": [],
        "done_check": "beta-build done",
        "ww_task": null
      },
      "termination": "beta-build terminates",
      "failure": "beta-build parks",
      "coverage": "covered",
      "entry_point": {"type": "contract", "ref": "omp-plugin/docs/command-suite.md"},
      "state_dir": ".gsd/beta-build"
    },
    {
      "name": "gamma-watch",
      "kind": "task",
      "suite_entry": null,
      "workflow": "gamma-watch workflow",
      "subagent": "single worker",
      "skills": [],
      "cues": [["\bgamma watch\b", 5, "capability"]],
      "verification": {
        "playbooks": ["plugins/pstack/skills/poteto-mode/playbooks/babysit.md"],
        "artefacts": [],
        "done_check": "gamma-watch done",
        "ww_task": null
      },
      "termination": "gamma-watch terminates",
      "failure": "gamma-watch parks",
      "coverage": "covered",
      "entry_point": {"type": "contract", "ref": "omp-plugin/docs/command-suite.md"},
      "state_dir": ".gsd/gamma-watch"
    },
    {
      "name": "no-leg",
      "kind": "task",
      "suite_entry": null,
      "workflow": "no-leg workflow",
      "subagent": "single worker",
      "skills": [],
      "cues": [["\bno leg\b", 5, "capability"]],
      "verification": {
        "playbooks": [],
        "artefacts": [],
        "done_check": "no-leg done",
        "ww_task": null
      },
      "termination": "no-leg terminates",
      "failure": "no-leg parks",
      "coverage": "covered",
      "entry_point": {"type": "contract", "ref": "omp-plugin/docs/command-suite.md"},
      "state_dir": ".gsd/no-leg"
    },
    {
      "name": "workbook-select",
      "kind": "task",
      "suite_entry": null,
      "workflow": "workbook-select workflow",
      "subagent": "single worker",
      "skills": [],
      "cues": [["\bworkbook select\b", 5, "capability"]],
      "verification": {
        "playbooks": ["omp-plugin/docs/workbook-routing.md"],
        "artefacts": [],
        "done_check": "workbook-select done",
        "ww_task": null
      },
      "termination": "workbook-select terminates",
      "failure": "workbook-select parks",
      "coverage": "covered",
      "entry_point": {"type": "contract", "ref": "omp-plugin/docs/command-suite.md"},
      "state_dir": ".gsd/workbook-select"
    }
  ]
}"#;

fn parse_fixture(text: &str) -> J {
    runner::parse(&points(text)).unwrap_or(J::Null)
}

fn tree_paths(root: &Path) -> Vec<String> {
    let mut found = Vec::new();
    let mut stack = vec![root.to_path_buf()];
    while let Some(dir) = stack.pop() {
        let Ok(entries) = fs::read_dir(&dir) else {
            continue;
        };
        for entry in entries.flatten() {
            let path = entry.path();
            found.push(path_text(&path));
            if path.is_dir() && !path.is_symlink() {
                stack.push(path);
            }
        }
    }
    found.sort();
    found
}

fn run_record_count(repo: &Path) -> usize {
    let base = repo.join(STATE_ROOT);
    let mut count = 0;
    let Ok(tools) = fs::read_dir(&base) else {
        return 0;
    };
    for tool in tools.flatten() {
        let runs = tool.path().join("runs");
        let Ok(files) = fs::read_dir(&runs) else {
            continue;
        };
        count += files
            .flatten()
            .filter(|file| file.path().extension().is_some_and(|ext| ext == "json"))
            .count();
    }
    count
}

#[allow(clippy::too_many_lines)]
fn self_test() -> ExitCode {
    let mut failures: Vec<&str> = Vec::new();
    let mut expect = |cond: bool, label: &'static str| {
        print_stdout(&format!("{}: {label}", if cond { "PASS" } else { "FAIL" }));
        if !cond {
            failures.push(label);
        }
    };
    let root = std::env::temp_dir().join(format!(
        "gsd-fanout-dispatch-self-test-{}",
        std::process::id()
    ));
    let _ = fs::remove_dir_all(&root);
    let repo = root.clone();
    let setup: Result<(), FanoutFail> = (|| {
        for workbook in ["bug-fix", "feature", "babysit"] {
            let path = repo
                .join("plugins/pstack/skills/poteto-mode/playbooks")
                .join(format!("{workbook}.md"));
            if let Some(parent) = path.parent() {
                fs::create_dir_all(parent).map_err(|error| os_said(&error, parent))?;
            }
            fs::write(
                &path,
                format!("### {workbook}\n\n1. Do the {workbook} step.\n"),
            )
            .map_err(|error| os_said(&error, &path))?;
        }
        Ok(())
    })();
    if setup.is_err() {
        let _ = fs::remove_dir_all(&root);
        return ExitCode::from(1);
    }
    let registry = registry_from_doc(&parse_fixture(FIXTURE_REGISTRY));
    let assignment = parse_fixture(
        r#"{"goal": "ship the thing", "units": [
            {"id": "u1", "task": "alpha fix the crash", "tool": null, "verify": "exit 0"},
            {"id": "u2", "task": "beta build the feature", "tool": null, "verify": "exit 0"},
            {"id": "u3", "task": "gamma watch the pr", "tool": null, "verify": "exit 0"}
        ]}"#,
    );
    let verdicts = |fanout_id: &str, dispatched: &J, command: &str| -> J {
        let results: Vec<J> = dispatched
            .get("units")
            .and_then(J::as_array)
            .map(|units| {
                units
                    .iter()
                    .map(|unit| {
                        J::object(vec![
                            ("id", unit.get("id").cloned().unwrap_or(J::Null)),
                            (
                                "verdict",
                                J::object(vec![
                                    ("leg", unit.get("workbook").cloned().unwrap_or(J::Null)),
                                    ("result", J::text("pass")),
                                    (
                                        "checks",
                                        J::Array(vec![J::object(vec![
                                            ("name", J::text("verify")),
                                            (
                                                "evidence",
                                                J::object(vec![
                                                    ("command", J::text(command)),
                                                    ("exit_code", J::int(0)),
                                                ]),
                                            ),
                                        ])]),
                                    ),
                                ]),
                            ),
                        ])
                    })
                    .collect()
            })
            .unwrap_or_default();
        J::object(vec![
            ("fanout_id", J::text(fanout_id)),
            ("results", J::Array(results)),
        ])
    };

    let (code, plan_out) = plan(&repo, &registry, &assignment).unwrap_or((2, J::Null));
    expect(
        code == 0 && plan_out.get("bound") == Some(&J::int(3)),
        "plan: 3 bound",
    );
    expect(
        plan_out.get("would_persist") == Some(&J::Bool(false)),
        "plan: would_persist false",
    );
    expect(!repo.join(STATE_ROOT).exists(), "plan: zero writes");

    let (code, dry) = dispatch(&repo, &registry, &assignment, true).unwrap_or((2, J::Null));
    expect(
        code == 0 && dry.get("bound") == Some(&J::int(3)),
        "dry-run: 3 bound",
    );
    expect(!repo.join(STATE_ROOT).exists(), "dry-run: zero writes");
    let (_, dry2) = dispatch(&repo, &registry, &assignment, true).unwrap_or((2, J::Null));
    expect(
        dumps_sorted(&dry) == dumps_sorted(&dry2),
        "dry-run: byte-identical re-run",
    );

    let (code, real) = dispatch(&repo, &registry, &assignment, false).unwrap_or((2, J::Null));
    expect(
        code == 0 && real.get("bound") == Some(&J::int(3)),
        "dispatch: 3 bound",
    );
    let fid = real
        .get("fanout_id")
        .and_then(J::as_str)
        .unwrap_or_default();
    let fdir = fanout_dir(&repo, &fid);
    expect(
        fdir.join("manifest.json").is_file(),
        "dispatch: manifest written",
    );
    expect(run_record_count(&repo) == 3, "dispatch: 3 run records");
    let kickoff = fs::read_to_string(fdir.join("unit-u1.kickoff.txt")).unwrap_or_default();
    expect(
        kickoff.lines().next() == Some(KICKOFF_LINE1),
        "kickoff: exact line 1",
    );
    let assign = fs::read_to_string(fdir.join("unit-u1.assignment.md")).unwrap_or_default();
    expect(
        assign.contains("1. Do the bug-fix step."),
        "assignment: verbatim steps",
    );
    expect(
        assign.contains("verbatim source:"),
        "assignment: source attribution",
    );

    let results = verdicts(&fid, &real, "exit 0");
    let (code, join_out) = join(&repo, &registry, &fid, &results, false).unwrap_or((2, J::Null));
    expect(
        code == 0 && join_out.get("done") == Some(&J::int(3)),
        "join: 3 done via orchestrator predicate",
    );

    // F-1: a unit WITHOUT an orchestrator predicate cannot be verified.
    let no_pred = parse_fixture(
        r#"{"goal": "g", "units": [{"id": "t1", "task": "alpha fix no predicate", "tool": null}]}"#,
    );
    let (_, real3) = dispatch(&repo, &registry, &no_pred, false).unwrap_or((2, J::Null));
    let fid3 = real3
        .get("fanout_id")
        .and_then(J::as_str)
        .unwrap_or_default()
        .to_owned();
    let u3 = real3
        .get("units")
        .and_then(J::as_array)
        .and_then(|units| units.first().cloned())
        .unwrap_or(J::Null);
    let results3 = verdicts(&fid3, &real3, "exit 0");
    let (code, jout3) = join(&repo, &registry, &fid3, &results3, false).unwrap_or((2, J::Null));
    expect(
        code == 1 && jout3.get("refused") == Some(&J::int(1)),
        "join: no orchestrator predicate refused",
    );
    let run3 = u3.get("run_id").and_then(J::as_str).unwrap_or_default();
    let (rec3, _) = runner::find_run(&repo, &run3).unwrap_or((J::Null, PathBuf::new()));
    expect(
        rec3.get("status").and_then(J::as_str).as_deref() == Some("selected"),
        "join: no-predicate refusal record untouched",
    );

    // F-1: a FAILING orchestrator predicate is refused (beta-build free).
    let failing = parse_fixture(
        r#"{"goal": "g", "units": [{"id": "t2", "task": "beta build failing predicate", "tool": null, "verify": "exit 1"}]}"#,
    );
    let (_, real4) = dispatch(&repo, &registry, &failing, false).unwrap_or((2, J::Null));
    let fid4 = real4
        .get("fanout_id")
        .and_then(J::as_str)
        .unwrap_or_default()
        .to_owned();
    let results4 = verdicts(&fid4, &real4, "exit 0");
    let (code, jout4) = join(&repo, &registry, &fid4, &results4, false).unwrap_or((2, J::Null));
    expect(
        code == 1 && jout4.get("refused") == Some(&J::int(1)),
        "join: failing orchestrator predicate refused",
    );

    // F-1: the verdict author's command is NEVER executed.
    let injected_assign = parse_fixture(
        r#"{"goal": "g", "units": [{"id": "t3", "task": "gamma watch injected verdict", "tool": null, "verify": "exit 0"}]}"#,
    );
    let (_, real5) = dispatch(&repo, &registry, &injected_assign, false).unwrap_or((2, J::Null));
    let fid5 = real5
        .get("fanout_id")
        .and_then(J::as_str)
        .unwrap_or_default()
        .to_owned();
    let results5 = verdicts(&fid5, &real5, "exit 1");
    let (code, jout5) = join(&repo, &registry, &fid5, &results5, false).unwrap_or((2, J::Null));
    expect(
        code == 0 && jout5.get("done") == Some(&J::int(1)),
        "join: verdict-author command not executed (predicate decides)",
    );

    // F-1: an unknown explicit tool in a LATER unit is a usage error first.
    let before = tree_paths(&repo);
    let bad_later = parse_fixture(
        r#"{"goal": "g", "units": [
            {"id": "ok1", "task": "alpha fix ok", "tool": null},
            {"id": "bad1", "task": "anything", "tool": "no-such-tool"}
        ]}"#,
    );
    expect(
        matches!(
            dispatch(&repo, &registry, &bad_later, false),
            Err(FanoutFail::Usage(_))
        ),
        "F-1: unknown later tool refused",
    );
    expect(
        tree_paths(&repo) == before,
        "F-1: no side effects before pre-validation",
    );

    // Failing verdict (result=fail) refused, record untouched.
    let again = parse_fixture(
        r#"{"goal": "g", "units": [{"id": "v1", "task": "gamma watch again", "tool": null, "verify": "exit 0"}]}"#,
    );
    let (_, real2) = dispatch(&repo, &registry, &again, false).unwrap_or((2, J::Null));
    let fid2 = real2
        .get("fanout_id")
        .and_then(J::as_str)
        .unwrap_or_default()
        .to_owned();
    let u2 = real2
        .get("units")
        .and_then(J::as_array)
        .and_then(|units| units.first().cloned())
        .unwrap_or(J::Null);
    let run_id2 = u2
        .get("run_id")
        .and_then(J::as_str)
        .unwrap_or_default()
        .to_owned();
    let bad = J::object(vec![
        ("fanout_id", J::text(&fid2)),
        (
            "results",
            J::Array(vec![J::object(vec![
                ("id", J::text("v1")),
                (
                    "verdict",
                    J::object(vec![
                        ("leg", u2.get("workbook").cloned().unwrap_or(J::Null)),
                        ("result", J::text("fail")),
                        (
                            "checks",
                            J::Array(vec![J::object(vec![
                                ("name", J::text("x")),
                                ("evidence", J::object(vec![("artefact", J::text("nope"))])),
                            ])]),
                        ),
                    ]),
                ),
            ])]),
        ),
    ]);
    let (code, jout) = join(&repo, &registry, &fid2, &bad, false).unwrap_or((2, J::Null));
    expect(
        code == 1 && jout.get("refused") == Some(&J::int(1)),
        "join: failing verdict refused",
    );
    let (rec, _) = runner::find_run(&repo, &run_id2).unwrap_or((J::Null, PathBuf::new()));
    expect(
        rec.get("status").and_then(J::as_str).as_deref() == Some("selected"),
        "join: refused record untouched",
    );

    // Parked: no-leg tool, fallback, same-tool collision.
    let park_assign = parse_fixture(
        r#"{"goal": "g", "units": [
            {"id": "p1", "task": "no leg work", "tool": "no-leg"},
            {"id": "p2", "task": "frobnicate", "tool": null},
            {"id": "p3", "task": "alpha fix one", "tool": null},
            {"id": "p4", "task": "alpha fix two", "tool": null}
        ]}"#,
    );
    let (code, pout) = plan(&repo, &registry, &park_assign).unwrap_or((2, J::Null));
    expect(
        code == 1
            && pout.get("parked") == Some(&J::int(3))
            && pout.get("bound") == Some(&J::int(1)),
        "plan: 3 parked, 1 bound",
    );
    let reason_at = |index: usize| -> String {
        pout.get("units")
            .and_then(J::as_array)
            .and_then(|units| units.get(index).cloned())
            .and_then(|unit| unit.get("reason").and_then(J::as_str))
            .unwrap_or_default()
    };
    expect(
        reason_at(0).contains("no single steps-playbook"),
        "parked: no-leg reason",
    );
    expect(reason_at(1).contains("fallback"), "parked: fallback reason");
    expect(
        reason_at(3).contains("same-tool"),
        "parked: same-tool reason",
    );

    // Usage errors.
    for bad_assign in [
        r#"{"goal": "", "units": []}"#,
        r#"{"goal": "g", "units": [{"id": "BAD", "task": "t"}]}"#,
        r#"{"goal": "g", "units": [{"id": "a", "task": "t"}, {"id": "a", "task": "t"}]}"#,
    ] {
        expect(
            matches!(
                plan(&repo, &registry, &parse_fixture(bad_assign)),
                Err(FanoutFail::Usage(_))
            ),
            "usage: bad assignment refused",
        );
    }
    expect(
        matches!(
            plan(
                &repo,
                &registry,
                &parse_fixture(
                    r#"{"goal": "g", "units": [{"id": "x", "task": "t", "tool": "no-such"}]}"#
                )
            ),
            Err(FanoutFail::Usage(_))
        ),
        "usage: unknown tool refused",
    );

    let _ = fs::remove_dir_all(&root);
    ExitCode::from(u8::from(!failures.is_empty()))
}
