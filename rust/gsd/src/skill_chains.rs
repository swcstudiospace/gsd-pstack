//! `skill_chains.py`: declarative skill cross-reference chains for `/gsd-poteto` subcommands.
//!
//! A manifest at `omp-plugin/registry/skill-chains.json` declares, per subcommand and invocation
//! point, which skills (from the pinned `superpowers` pack or the Cursor/GSD-Core trees) run
//! before a pstack workbook. This port validates the manifest (`check`), shows the winning
//! entries (`resolve`) and invokes a chain (`run`) with the script's output and exit codes.
//! [`render_tool_refs`] is the library surface `fanout_dispatch.py` calls in Python.

use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::fs;
use std::io::{self, Write};
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use sha2::{Digest, Sha256};

use crate::files;
use crate::pyint::Int;
use crate::pyjson::{self, LoadError, Loaded};
use crate::pyread;
use crate::pytext::{self, strip_points};
use crate::tool_registry::{field, integer, is_kebab, list, text};

const MANIFEST_REL: &str = "omp-plugin/registry/skill-chains.json";
const REGISTRY_REL: &str = "omp-plugin/registry/tools.json";
const OVERLAY_REL: &str = "omp-plugin/registry/superpowers.json";

const INVOCATION_POINTS: [&str; 4] = ["pre-discuss", "post-plan", "post-execute", "phase-audit"];
const FAILURE_POLICIES: [&str; 3] = ["gate", "fail_run", "degrade"];
const REQUIRED_INPUTS: [&str; 2] = ["goal", "phase"];
const RESULT_FIELDS: [&str; 6] = [
    "name",
    "description",
    "path",
    "digest",
    "iron_law",
    "directives",
];
const REQUIRED_ENTRY_KEYS: [&str; 10] = [
    "id",
    "subcommand",
    "invocation_point",
    "purpose",
    "precedence",
    "skills",
    "workbook",
    "expected_output",
    "failure_policy",
    "verification_participating",
];
const ENTRY_KEYS: [&str; 12] = [
    "id",
    "subcommand",
    "invocation_point",
    "purpose",
    "precedence",
    "skills",
    "workbook",
    "expected_output",
    "failure_policy",
    "verification_participating",
    "requires",
    "chain",
];
const TOP_KEYS: [&str; 3] = ["schema_version", "max_depth", "entries"];
const MAX_SKILLS: usize = 8;
const MAX_PURPOSE_CHARS: usize = 200;
const MAX_ID_CHARS: usize = 64;

pub const EXIT_OK: u8 = 0;
pub const EXIT_FINDINGS: u8 = 1;
pub const EXIT_USAGE: u8 = 2;
pub const EXIT_SKILL: u8 = 3;
pub const EXIT_WORKBOOK: u8 = 4;
pub const EXIT_VERIFICATION: u8 = 5;
pub const EXIT_CHAIN: u8 = 6;

/// A string as Python holds it.
type Text = Vec<u32>;

/// A `ChainError` message.
type ChainError = Text;

fn points(value: &str) -> Text {
    value.chars().map(u32::from).collect()
}

fn show(value: &[u32]) -> String {
    value
        .iter()
        .map(|&point| char::from_u32(point).unwrap_or('\u{fffd}'))
        .collect()
}

fn join(parts: &[&[u32]]) -> Text {
    parts.concat()
}

fn quoted(value: &[u32]) -> Text {
    let mut out = Vec::new();
    pyread::quote(value, &mut out);
    out
}

fn say(template: &str) -> Text {
    points(template)
}

/// `repr` of a float: `nan`/`inf` spellings, else the shortest round-trip form `json` writes.
fn float_text(number: f64) -> String {
    if number.is_nan() {
        "nan".to_owned()
    } else if number.is_infinite() {
        if number < 0.0 { "-inf" } else { "inf" }.to_owned()
    } else {
        pyjson::dumps_line(&Loaded::Float(number))
    }
}

/// `repr` of what `json.loads` made. An object's members are written in sorted key order; the
/// order they were written in is not kept by [`Loaded`].
fn repr(value: &Loaded) -> Text {
    match value {
        Loaded::Null => say("None"),
        Loaded::Bool(true) => say("True"),
        Loaded::Bool(false) => say("False"),
        Loaded::Int(digits) => points(digits),
        Loaded::Float(number) => points(&float_text(*number)),
        Loaded::Str(value) => quoted(value),
        Loaded::Array(items) => {
            let mut out = say("[");
            for (index, item) in items.iter().enumerate() {
                if index > 0 {
                    out.extend(say(", "));
                }
                out.extend(repr(item));
            }
            out.push(u32::from(']'));
            out
        }
        Loaded::Object(entries) => {
            let mut out = say("{");
            for (index, (key, item)) in entries.iter().enumerate() {
                if index > 0 {
                    out.extend(say(", "));
                }
                out.extend(quoted(key));
                out.extend(say(": "));
                out.extend(repr(item));
            }
            out.push(u32::from('}'));
            out
        }
    }
}

fn repr_text(value: Option<&Text>) -> Text {
    value.map_or_else(|| say("None"), |value| quoted(value))
}

fn repr_of(value: Option<&Loaded>) -> Text {
    value.map_or_else(|| say("None"), repr)
}

/// `str` of what `json.loads` made.
fn py_str(value: &Loaded) -> Text {
    match value {
        Loaded::Str(value) => value.clone(),
        other => repr(other),
    }
}

fn is_file(path: &Path) -> bool {
    files::is_file(path).unwrap_or(false)
}

fn is_dir(path: &Path) -> bool {
    files::is_dir(path).unwrap_or(false)
}

/// `path.resolve().relative_to(repo.resolve())` succeeding, as `_within` asks.
fn within(repo: &Path, path: &Path) -> bool {
    let (Ok(repo), Ok(path)) = (files::resolve(repo), files::resolve(path)) else {
        return false;
    };
    path.starts_with(repo)
}

fn sha256(raw: &[u8]) -> String {
    format!("sha256:{:x}", Sha256::digest(raw))
}

/// Bytes read as the script reads a skill or workbook file, or what its `OSError` says.
fn read_bytes(path: &Path) -> Result<Vec<u8>, Text> {
    fs::read(path).map_err(|error| pyread::os_error(&error, path))
}

/// Text decoded with `errors="replace"`, as code points.
fn decode_replace(raw: &[u8]) -> Text {
    String::from_utf8_lossy(raw)
        .chars()
        .map(u32::from)
        .collect()
}

/// `str.splitlines` over code points.
fn splitlines(text: &[u32]) -> Vec<&[u32]> {
    let mut lines = Vec::new();
    let mut start = 0;
    let mut at = 0;
    while at < text.len() {
        match text[at] {
            0x0A => {
                lines.push(&text[start..at]);
                at += 1;
                start = at;
            }
            0x0D => {
                lines.push(&text[start..at]);
                at += 1;
                if text.get(at) == Some(&0x0A) {
                    at += 1;
                }
                start = at;
            }
            0x0B | 0x0C | 0x1C | 0x1D | 0x1E | 0x85 | 0x2028 | 0x2029 => {
                lines.push(&text[start..at]);
                at += 1;
                start = at;
            }
            _ => at += 1,
        }
    }
    if start < text.len() {
        lines.push(&text[start..]);
    }
    lines
}

// ---------------------------------------------------------------------------
// The Superpowers overlay, as `superpowers_overlay.load(repo, {})` reads it
// ---------------------------------------------------------------------------

/// The overlay's skill rows, after the pack check has dropped the missing ones.
struct Overlay {
    skills: BTreeMap<Text, Loaded>,
}

/// The structural errors of an overlay document, as `validate_shape` lists them.
fn overlay_shape_errors(data: &Loaded, document: &[u32]) -> Vec<Text> {
    if !matches!(data, Loaded::Object(_)) {
        return vec![say("overlay: must be a JSON object")];
    }
    let mut errors: Vec<Text> = Vec::new();
    let one = match field(data, "schema_version") {
        Some(Loaded::Int(digits)) => digits == "1",
        Some(Loaded::Float(number)) => *number == 1.0,
        _ => false,
    };
    if !one || matches!(field(data, "schema_version"), Some(Loaded::Bool(_))) {
        errors.push(say("schema_version: must be the integer 1"));
    }
    if !matches!(field(data, "enabled"), Some(Loaded::Bool(_))) {
        errors.push(say("enabled: must be a boolean"));
    }
    if !text(field(data, "pack")).is_some_and(is_kebab) {
        errors.push(say("pack: must be a kebab-case directory name"));
    }
    let precedence = list(field(data, "precedence"));
    if precedence.is_empty()
        || !precedence
            .iter()
            .all(|item| text(Some(item)).is_some_and(|item| !strip_points(item).is_empty()))
    {
        errors.push(say("precedence: must be a non-empty list of strings"));
    }
    let no_excluded: BTreeMap<Text, Loaded> = BTreeMap::new();
    let excluded = match field(data, "excluded") {
        Some(Loaded::Object(excluded))
            if excluded
                .values()
                .all(|why| text(Some(why)).is_some_and(|why| !strip_points(why).is_empty())) =>
        {
            excluded
        }
        _ => {
            errors.push(say("excluded: must map skill -> non-empty reason"));
            &no_excluded
        }
    };
    let no_skills: BTreeMap<Text, Loaded> = BTreeMap::new();
    let skills = match field(data, "skills") {
        Some(Loaded::Object(skills)) if !skills.is_empty() => skills,
        _ => {
            errors.push(say("skills: must be a non-empty object"));
            &no_skills
        }
    };
    for name in pyjson::keys_at(document, &["skills"]) {
        let Some(row) = skills.get(&name) else {
            continue;
        };
        let where_ = join(&[&say("skills."), &name]);
        if !is_kebab(&name) {
            errors.push(join(&[&where_, &say(": name must be kebab-case")]));
        }
        if excluded.contains_key(&name) {
            errors.push(join(&[&where_, &say(": also listed under excluded")]));
        }
        if !matches!(row, Loaded::Object(_)) {
            errors.push(join(&[&where_, &say(": must be an object")]));
            continue;
        }
        if !matches!(text(field(row, "audience")), Some(audience) if audience == points("worker") || audience == points("orchestrator"))
        {
            errors.push(join(&[
                &where_,
                &say(".audience: must be one of worker, orchestrator"),
            ]));
        }
        let law = field(row, "iron_law");
        if !matches!(law, None | Some(Loaded::Null))
            && !text(law).is_some_and(|law| !strip_points(law).is_empty() && !law.contains(&0x0A))
        {
            errors.push(join(&[
                &where_,
                &say(".iron_law: must be null or one line"),
            ]));
        }
        let directives = list(field(row, "directives"));
        let short = |directive: &Loaded| {
            text(Some(directive)).is_some_and(|line| {
                !strip_points(line).is_empty() && !line.contains(&0x0A) && line.len() <= 300
            })
        };
        if !(1..=6).contains(&directives.len()) || !directives.iter().all(short) {
            errors.push(join(&[
                &where_,
                &say(".directives: 1..6 one-line strings of at most 300 chars"),
            ]));
        }
    }
    fn refs(
        label: &[u32],
        names: Option<&Loaded>,
        audience: Option<&str>,
        skills: &BTreeMap<Text, Loaded>,
        errors: &mut Vec<Text>,
    ) {
        let given = list(names);
        let names: Vec<&[u32]> = given.iter().filter_map(|name| text(Some(name))).collect();
        if given.is_empty() || names.len() != given.len() {
            errors.push(join(&[
                label,
                &say(": must be a non-empty list of skill names"),
            ]));
            return;
        }
        if names.iter().collect::<BTreeSet<_>>().len() != names.len() {
            errors.push(join(&[label, &say(": duplicate skill")]));
        }
        for name in names {
            match (skills.get(name), audience) {
                (None, _) => errors.push(join(&[label, &say(": unknown skill "), &quoted(name)])),
                (Some(row @ Loaded::Object(_)), Some(audience))
                    if text(field(row, "audience")) != Some(points(audience).as_slice()) =>
                {
                    errors.push(join(&[
                        label,
                        &say(": "),
                        &quoted(name),
                        &say(&format!(" is not a {audience} skill")),
                    ]));
                }
                _ => {}
            }
        }
    }
    let always = field(data, "always");
    if !matches!(always, Some(Loaded::Array(items)) if items.is_empty()) {
        refs(&say("always"), always, Some("worker"), skills, &mut errors);
    }
    match field(data, "attach") {
        Some(Loaded::Object(attach)) => {
            for tool in pyjson::keys_at(document, &["attach"]) {
                let label = join(&[&say("attach."), &tool]);
                refs(
                    &label,
                    attach.get(&tool),
                    Some("worker"),
                    skills,
                    &mut errors,
                );
            }
        }
        _ => errors.push(say("attach: must map tool -> skills")),
    }
    let flow = list(field(data, "flow"));
    if flow.is_empty() {
        errors.push(say("flow: must be a non-empty list"));
    }
    let mut steps: BTreeSet<Text> = BTreeSet::new();
    for (index, row) in flow.iter().enumerate() {
        let filled = |key: &str| text(field(row, key)).filter(|value| !value.is_empty());
        let (Some(step), Some(_)) = (filled("step"), filled("tool")) else {
            errors.push(say(&format!(
                "flow[{index}]: needs string 'step' and 'tool'"
            )));
            continue;
        };
        if !steps.insert(step.to_vec()) {
            errors.push(join(&[
                &say(&format!("flow[{index}]: duplicate step ")),
                &quoted(step),
            ]));
        }
        let label = say(&format!("flow[{index}].skills"));
        refs(&label, field(row, "skills"), None, skills, &mut errors);
    }
    errors
}

/// `mod.load(repo, {})`: no overlay where there is no file, it is switched off or its pack is
/// absent; a malformed registry is a `ChainError` once `skill_chains` wraps it. The environment
/// the script passes is empty, so the `GSD_POTETO_SUPERPOWERS` switch never applies here.
fn overlay_load(repo: &Path) -> Result<Option<Overlay>, ChainError> {
    let path = files::join(repo, OVERLAY_REL.as_bytes());
    if !is_file(&path) {
        return Ok(None);
    }
    let unusable = |why: &[u32]| join(&[&say(OVERLAY_REL), &say(": unreadable: "), why]);
    let read = pyread::read_text(&path).map_err(|why| unusable(&why))?;
    let document = points(&read);
    let data = match pyjson::loads(&document) {
        Ok(data) => data,
        Err(LoadError::Malformed { message, at }) => {
            let why = points(&pyjson::explain(&document, &message, at));
            return Err(unusable(&why));
        }
        Err(LoadError::TooDeep) => {
            return Err(say("the overlay is nested too deeply"));
        }
    };
    let errors = overlay_shape_errors(&data, &document);
    if !errors.is_empty() {
        let mut message = say(OVERLAY_REL);
        message.extend(say(": "));
        for (index, error) in errors.iter().enumerate() {
            if index > 0 {
                message.extend(say("; "));
            }
            message.extend(error.iter().copied());
        }
        return Err(message);
    }
    if !matches!(field(&data, "enabled"), Some(Loaded::Bool(true))) {
        return Ok(None);
    }
    let pack = text(field(&data, "pack")).unwrap_or_default();
    let shelf = join(&[pack, &say("/skills")]);
    let shelf_path = files::join(repo, &pytext::encode(&shelf).unwrap_or_default());
    if !is_dir(&shelf_path) {
        return Ok(None);
    }
    let mut kept = BTreeMap::new();
    if let Some(Loaded::Object(rows)) = field(&data, "skills") {
        for (name, row) in rows {
            let file = join(&[&shelf, &say("/"), name, &say("/SKILL.md")]);
            let file_path = files::join(repo, &pytext::encode(&file).unwrap_or_default());
            if is_file(&file_path) {
                kept.insert(name.clone(), row.clone());
            }
        }
    }
    Ok(Some(Overlay { skills: kept }))
}

// ---------------------------------------------------------------------------
// Loaders
// ---------------------------------------------------------------------------

fn manifest_path(repo: &Path) -> PathBuf {
    files::join(repo, MANIFEST_REL.as_bytes())
}

/// A JSON file read as `json.loads(path.read_text(encoding="utf-8"))` reads it, or what the
/// failure says.
fn read_json(path: &Path) -> Result<Loaded, Text> {
    match pyread::read_json(path) {
        Ok(Ok(value)) => Ok(value),
        Ok(Err(said)) => Err(said),
        Err(LoadError::TooDeep) => Err(say("maximum recursion depth exceeded")),
        Err(LoadError::Malformed { .. }) => {
            unreachable!("read_json reports malformed input itself")
        }
    }
}

enum Manifest {
    Absent,
    Present(Loaded),
}

/// `load`: the parsed manifest, nothing when the file is absent, `ChainError` if unreadable.
fn load_manifest(repo: &Path) -> Result<Manifest, ChainError> {
    let path = manifest_path(repo);
    if !is_file(&path) {
        return Ok(Manifest::Absent);
    }
    match read_json(&path) {
        Ok(data) => Ok(Manifest::Present(data)),
        Err(why) => Err(join(&[&say(MANIFEST_REL), &say(": unreadable: "), &why])),
    }
}

/// `_tools`: the registry tool names, or nothing when the registry can't be read as one.
fn tools(repo: &Path) -> Option<HashSet<Text>> {
    let data = read_json(&files::join(repo, REGISTRY_REL.as_bytes())).ok()?;
    let listed = list(Some(field(&data, "tools")?));
    if !matches!(field(&data, "tools"), Some(Loaded::Array(_))) {
        return None;
    }
    let mut names = HashSet::new();
    let mut count = 0usize;
    for tool in listed {
        let name = field(tool, "name")?;
        match name {
            Loaded::Array(_) | Loaded::Object(_) => return None,
            Loaded::Str(name) => {
                names.insert(name.clone());
                count += 1;
            }
            _ => count += 1,
        }
    }
    if count == 0 {
        return None;
    }
    Some(names)
}

// ---------------------------------------------------------------------------
// Reference resolution
// ---------------------------------------------------------------------------

/// `_frontmatter`: the `key: value` pairs between the `---` lines of a skill file.
fn frontmatter(text: &[u32]) -> BTreeMap<Text, Text> {
    let lines = splitlines(text);
    let mut out: BTreeMap<Text, Text> = BTreeMap::new();
    if lines.first().map(|line| strip_points(line)) != Some(say("---").as_slice()) {
        return out;
    }
    for line in &lines[1..] {
        if strip_points(line) == say("---").as_slice() {
            break;
        }
        let Some(at) = line.iter().position(|&point| point == u32::from(':')) else {
            continue;
        };
        let key = strip_points(&line[..at]);
        if key.is_empty() {
            continue;
        }
        let mut raw: Text = strip_points(&line[at + 1..]).to_vec();
        if raw.len() >= 2 && raw.first() == raw.last() {
            if raw.first() == Some(&u32::from('"')) {
                raw = match pyjson::loads(&raw) {
                    Ok(Loaded::Str(value)) => value,
                    _ => raw[1..raw.len() - 1].to_vec(),
                };
            } else if raw.first() == Some(&u32::from('\'')) {
                raw = raw[1..raw.len() - 1].to_vec();
            }
        }
        out.entry(key.to_vec()).or_insert(raw);
    }
    out
}

/// `_cursor_skill_file`: a Cursor skill by path, or by the kebab-case name it is filed under.
fn cursor_skill_file(repo: &Path, target: &[u32]) -> Result<PathBuf, ChainError> {
    let target_bytes = pytext::encode(target).unwrap_or_default();
    if target.contains(&u32::from('/')) {
        let mut path = files::join(repo, &target_bytes);
        if is_dir(&path) {
            path = files::join(&path, b"SKILL.md");
        }
        if !within(repo, &path) {
            return Err(join(&[
                &say("cursor skill path escapes the repo: "),
                &quoted(target),
            ]));
        }
        if !is_file(&path) {
            return Err(join(&[
                &say("cursor skill path does not resolve: "),
                &quoted(target),
            ]));
        }
        return Ok(path);
    }
    if !is_kebab(target) {
        return Err(join(&[
            &say("cursor skill name is not kebab-case: "),
            &quoted(target),
        ]));
    }
    let mut found: Vec<PathBuf> = Vec::new();
    let plugins = files::join(repo, b"plugins");
    if is_dir(&plugins)
        && let Ok(entries) = fs::read_dir(&plugins)
    {
        for entry in entries.flatten() {
            let candidate = files::join(
                &files::join(&files::join(&entry.path(), b"skills"), &target_bytes),
                b"SKILL.md",
            );
            if is_file(&candidate) {
                found.push(candidate);
            }
        }
    }
    let gsd_skills = files::join(&files::join(repo, b"gsd-core"), b"skills");
    if is_dir(&gsd_skills) {
        let candidate = files::join(&files::join(&gsd_skills, &target_bytes), b"SKILL.md");
        if is_file(&candidate) {
            found.push(candidate);
        }
    }
    found.sort_by(|a, b| a.as_os_str().as_bytes().cmp(b.as_os_str().as_bytes()));
    found.dedup();
    match found.len() {
        0 => Err(join(&[&say("unknown cursor skill "), &quoted(target)])),
        1 => Ok(found.pop().unwrap_or_default()),
        _ => {
            let rels: Vec<Text> = found
                .iter()
                .map(|path| {
                    pytext::decode(
                        path.strip_prefix(repo)
                            .unwrap_or(path)
                            .as_os_str()
                            .as_bytes(),
                    )
                })
                .collect();
            let mut message = join(&[&say("ambiguous cursor skill "), &quoted(target), &say(": ")]);
            for (index, rel) in rels.iter().enumerate() {
                if index > 0 {
                    message.extend(say(", "));
                }
                message.extend(rel.iter().copied());
            }
            Err(message)
        }
    }
}

fn object(entries: Vec<(&str, Loaded)>) -> Loaded {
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

/// `_skill_result`: the structured result of invoking one declared skill reference.
fn skill_result(
    repo: &Path,
    reference: &[u32],
    overlay: Option<&Overlay>,
) -> Result<Loaded, ChainError> {
    let Some(at) = reference.iter().position(|&point| point == u32::from(':')) else {
        return Err(join(&[
            &say("invalid skill reference "),
            &quoted(reference),
        ]));
    };
    let (source, target) = (&reference[..at], &reference[at + 1..]);
    if source == say("superpowers").as_slice() {
        let Some(overlay) = overlay else {
            return Err(say("superpowers overlay is not available"));
        };
        let Some(row) = overlay.skills.get(target) else {
            return Err(join(&[&say("unknown superpowers skill "), &quoted(target)]));
        };
        if text(field(row, "audience")) != Some(points("worker").as_slice()) {
            return Err(join(&[
                &say("superpowers skill "),
                &quoted(target),
                &say(" is not a worker skill"),
            ]));
        }
        let rel = join(&[&say("superpowers/skills/"), target, &say("/SKILL.md")]);
        let rel_bytes = pytext::encode(&rel).unwrap_or_default();
        let path = files::join(repo, &rel_bytes);
        if !is_file(&path) {
            return Err(join(&[&say("superpowers skill file missing: "), &rel]));
        }
        let raw = read_bytes(&path)?;
        let fm = frontmatter(&decode_replace(&raw));
        let name = fm
            .get(&points("name"))
            .filter(|name| !name.is_empty())
            .map_or_else(|| target.to_vec(), Clone::clone);
        let directives = match field(row, "directives") {
            Some(Loaded::Array(items)) => items.clone(),
            _ => Vec::new(),
        };
        return Ok(object(vec![
            ("ref", string(reference)),
            ("source", string(&points("superpowers"))),
            ("id", string(target)),
            ("path", string(&rel)),
            ("digest", string(&points(&sha256(&raw)))),
            ("name", string(&name)),
            (
                "description",
                string(
                    fm.get(&points("description"))
                        .map_or(&[][..], Vec::as_slice),
                ),
            ),
            (
                "iron_law",
                field(row, "iron_law").cloned().unwrap_or(Loaded::Null),
            ),
            ("directives", Loaded::Array(directives)),
        ]));
    }
    if source == say("cursor").as_slice() {
        let path = cursor_skill_file(repo, target)?;
        let rel = pytext::decode(
            path.strip_prefix(repo)
                .unwrap_or(&path)
                .as_os_str()
                .as_bytes(),
        );
        let raw = read_bytes(&path)?;
        let fm = frontmatter(&decode_replace(&raw));
        let fallback = if path
            .file_name()
            .is_some_and(|name| name.as_bytes() == b"SKILL.md")
        {
            path.parent()
                .and_then(|parent| parent.file_name())
                .map(|name| pytext::decode(name.as_bytes()))
                .unwrap_or_default()
        } else {
            path.file_name()
                .map(|name| pytext::decode(name.as_bytes()))
                .unwrap_or_default()
        };
        let name = fm
            .get(&points("name"))
            .filter(|name| !name.is_empty())
            .cloned()
            .unwrap_or(fallback);
        return Ok(object(vec![
            ("ref", string(reference)),
            ("source", string(&points("cursor"))),
            ("id", string(&name)),
            ("path", string(&rel)),
            ("digest", string(&points(&sha256(&raw)))),
            ("name", string(&name)),
            (
                "description",
                string(
                    fm.get(&points("description"))
                        .map_or(&[][..], Vec::as_slice),
                ),
            ),
            ("iron_law", Loaded::Null),
            ("directives", Loaded::Array(Vec::new())),
        ]));
    }
    Err(join(&[
        &say("skill reference must be superpowers:<id> or cursor:<name|path>, got "),
        &quoted(reference),
    ]))
}

/// `_non_empty`: a result field carries something.
fn non_empty(value: Option<&Loaded>) -> bool {
    match value {
        None | Some(Loaded::Null) => false,
        Some(Loaded::Str(value)) => !strip_points(value).is_empty(),
        Some(Loaded::Array(items)) => !items.is_empty(),
        Some(Loaded::Object(entries)) => !entries.is_empty(),
        Some(_) => true,
    }
}

/// `_first_heading`: the first `#`-headed line of a workbook.
fn first_heading(text: &[u32]) -> Text {
    for line in splitlines(text) {
        let line = strip_points(line);
        let hashes = line
            .iter()
            .take_while(|&&point| point == u32::from('#'))
            .count();
        if !(1..=6).contains(&hashes) {
            continue;
        }
        let rest = &line[hashes..];
        if rest
            .first()
            .is_some_and(|&point| char::from_u32(point).is_some_and(pytext::is_space))
        {
            let heading = strip_points(rest);
            if !heading.is_empty() {
                return heading.to_vec();
            }
        }
    }
    Vec::new()
}

// ---------------------------------------------------------------------------
// Validation
// ---------------------------------------------------------------------------

/// `_chain_checks`: the cycle paths and the over-depth entries of the chain map.
fn chain_checks(chain_map: &BTreeMap<Text, Vec<Text>>, max_depth: &Int) -> (Vec<Text>, Vec<Text>) {
    struct Walk<'a> {
        map: &'a BTreeMap<Text, Vec<Text>>,
        state: HashMap<Text, u8>,
        depth: HashMap<Text, usize>,
        reported: HashSet<Vec<Text>>,
        cycles: Vec<Text>,
    }
    impl Walk<'_> {
        fn visit(&mut self, node: &[u32], stack: &mut Vec<Text>) -> usize {
            self.state.insert(node.to_vec(), 1);
            stack.push(node.to_vec());
            let mut longest = 0usize;
            let children = self.map.get(node).cloned().unwrap_or_default();
            for child in &children {
                if !self.map.contains_key(child) {
                    continue;
                }
                if self.state.get(child) == Some(&1) {
                    let at = stack.iter().position(|item| item == child).unwrap_or(0);
                    let mut cycle: Vec<Text> = stack[at..].to_vec();
                    cycle.push(child.clone());
                    if self.reported.insert(cycle.clone()) {
                        let mut message = say("chain cycle: ");
                        for (index, item) in cycle.iter().enumerate() {
                            if index > 0 {
                                message.extend(say(" -> "));
                            }
                            message.extend(item.iter().copied());
                        }
                        self.cycles.push(message);
                    }
                    continue;
                }
                if self.state.get(child).copied().unwrap_or(0) == 0 {
                    self.visit(child, stack);
                }
                longest = longest.max(1 + self.depth.get(child).copied().unwrap_or(0));
            }
            stack.pop();
            self.state.insert(node.to_vec(), 2);
            self.depth.insert(node.to_vec(), longest);
            longest
        }
    }
    let mut walk = Walk {
        map: chain_map,
        state: HashMap::new(),
        depth: HashMap::new(),
        reported: HashSet::new(),
        cycles: Vec::new(),
    };
    for node in chain_map.keys() {
        if walk.state.get(node).copied().unwrap_or(0) == 0 {
            let node = node.clone();
            walk.visit(&node, &mut Vec::new());
        }
    }
    let mut depths = Vec::new();
    let mut ordered: Vec<(&Text, &usize)> = walk.depth.iter().collect();
    ordered.sort_by(|a, b| a.0.cmp(b.0));
    for (node, depth) in ordered {
        if Int::from(*depth as u64) > *max_depth {
            depths.push(join(&[
                &say("entry "),
                &quoted(node),
                &say(&format!(
                    ": chain depth {depth} exceeds max_depth {max_depth}"
                )),
            ]));
        }
    }
    (walk.cycles, depths)
}

/// `validate`: all findings for a parsed manifest ([] = valid); each names its entry.
fn validate(repo: &Path, data: &Loaded) -> Vec<Text> {
    let mut findings: Vec<Text> = Vec::new();
    let Loaded::Object(top) = data else {
        return vec![say("manifest: must be a JSON object")];
    };
    for key in top.keys() {
        if !TOP_KEYS.contains(&show(key).as_str()) {
            findings.push(join(&[&say("manifest: unknown key "), &quoted(key)]));
        }
    }
    let sv = field(data, "schema_version");
    let sv_ok = match sv {
        Some(Loaded::Int(digits)) => digits == "1",
        Some(Loaded::Float(number)) => *number == 1.0,
        _ => false,
    };
    if !sv_ok {
        findings.push(join(&[
            &say("schema_version: must be the integer 1, got "),
            &repr_of(sv),
        ]));
    }
    let mut max_depth = integer(field(data, "max_depth"));
    if max_depth.as_ref().is_none_or(|depth| *depth < Int::from(0)) {
        findings.push(join(&[
            &say("max_depth: must be a non-negative integer, got "),
            &repr_of(field(data, "max_depth")),
        ]));
        max_depth = None;
    }
    let Some(Loaded::Array(entries)) = field(data, "entries") else {
        findings.push(say("entries: must be a list"));
        return findings;
    };
    let entries = entries.clone();
    let tools = tools(repo);
    if tools.is_none() {
        findings.push(say(&format!("{REGISTRY_REL}: unreadable")));
    }
    let overlay = match overlay_load(repo) {
        Ok(overlay) => overlay,
        Err(error) => {
            findings.push(error);
            None
        }
    };
    let mut seen: HashMap<Text, usize> = HashMap::new();
    let mut slots: HashMap<(Text, Text), BTreeMap<Int, Option<Text>>> = HashMap::new();
    let mut chain_map: BTreeMap<Text, Vec<Text>> = BTreeMap::new();
    for (i, entry) in entries.iter().enumerate() {
        let where_ = say(&format!("entries[{i}]"));
        let Loaded::Object(_) = entry else {
            findings.push(join(&[&where_, &say(": must be a JSON object")]));
            continue;
        };
        let eid_raw = field(entry, "id");
        let label = match eid_raw {
            Some(Loaded::Str(eid)) => join(&[&where_, &say(" (id "), &quoted(eid), &say(")")]),
            _ => where_.clone(),
        };
        if let Loaded::Object(keys) = entry {
            for key in keys.keys() {
                if !ENTRY_KEYS.contains(&show(key).as_str()) {
                    findings.push(join(&[&label, &say(": unknown key "), &quoted(key)]));
                }
            }
        }
        let missing: Vec<&str> = REQUIRED_ENTRY_KEYS
            .iter()
            .filter(|key| field(entry, key).is_none())
            .copied()
            .collect();
        if !missing.is_empty() {
            findings.push(join(&[
                &label,
                &say(": missing required field(s) "),
                &say(&missing.join(", ")),
            ]));
        }
        let eid: Option<Text> = match eid_raw {
            Some(Loaded::Str(eid)) if is_kebab(eid) && eid.len() <= MAX_ID_CHARS => {
                if let Some(first) = seen.get(eid) {
                    findings.push(join(&[
                        &label,
                        &say(": duplicate id "),
                        &quoted(eid),
                        &say(&format!(" (also entries[{first}])")),
                    ]));
                    None
                } else {
                    seen.insert(eid.clone(), i);
                    Some(eid.clone())
                }
            }
            _ => {
                findings.push(join(&[
                    &label,
                    &say(&format!(
                        ": id must be kebab-case, at most {MAX_ID_CHARS} chars"
                    )),
                ]));
                None
            }
        };
        let sub_raw = field(entry, "subcommand");
        let sub: Option<Text> = match sub_raw {
            Some(Loaded::Str(sub)) if tools.as_ref().is_none_or(|tools| tools.contains(sub)) => {
                Some(sub.clone())
            }
            _ => {
                findings.push(join(&[
                    &label,
                    &say(": subcommand "),
                    &repr_of(sub_raw),
                    &say(" is not a registry tool"),
                ]));
                None
            }
        };
        let point_raw = field(entry, "invocation_point");
        let point: Option<Text> = match point_raw {
            Some(Loaded::Str(point)) if INVOCATION_POINTS.contains(&show(point).as_str()) => {
                Some(point.clone())
            }
            _ => {
                findings.push(join(&[
                    &label,
                    &say(": invocation_point "),
                    &repr_of(point_raw),
                    &say(&format!(" is not one of {}", INVOCATION_POINTS.join(", "))),
                ]));
                None
            }
        };
        let purpose = field(entry, "purpose");
        if !matches!(purpose, Some(Loaded::Str(purpose)) if !strip_points(purpose).is_empty() && purpose.len() <= MAX_PURPOSE_CHARS)
        {
            findings.push(join(&[
                &label,
                &say(&format!(
                    ": purpose must be a non-empty string of at most {MAX_PURPOSE_CHARS} chars"
                )),
            ]));
        }
        let prec = integer(field(entry, "precedence"));
        let prec = match prec {
            Some(prec) if prec >= Int::from(1) && prec <= Int::from(100) => Some(prec),
            _ => {
                findings.push(join(&[
                    &label,
                    &say(": precedence must be an integer 1..100"),
                ]));
                None
            }
        };
        let skills = field(entry, "skills");
        let skills_list = list(skills);
        if !(matches!(skills, Some(Loaded::Array(_)))
            && (1..=MAX_SKILLS).contains(&skills_list.len())
            && skills_list
                .iter()
                .all(|skill| matches!(skill, Loaded::Str(_))))
        {
            findings.push(join(&[
                &label,
                &say(&format!(
                    ": skills must be a list of 1..{MAX_SKILLS} references"
                )),
            ]));
        } else {
            let refs: Vec<&[u32]> = skills_list
                .iter()
                .filter_map(|skill| text(Some(skill)))
                .collect();
            if refs.iter().collect::<BTreeSet<_>>().len() != refs.len() {
                findings.push(join(&[&label, &say(": duplicate skill reference")]));
            }
            for reference in refs {
                if let Err(error) = skill_result(repo, reference, overlay.as_ref()) {
                    findings.push(join(&[
                        &label,
                        &say(": skill "),
                        &quoted(reference),
                        &say(": "),
                        &error,
                    ]));
                }
            }
        }
        let eo = field(entry, "expected_output");
        let eo_list = list(eo);
        if !(matches!(eo, Some(Loaded::Array(_)))
            && !eo_list.is_empty()
            && eo_list
                .iter()
                .all(|field_| matches!(field_, Loaded::Str(_))))
        {
            findings.push(join(&[
                &label,
                &say(": expected_output must be a non-empty list of result fields"),
            ]));
        } else {
            for field_ in eo_list {
                let Some(field_) = text(Some(field_)) else {
                    continue;
                };
                if !RESULT_FIELDS.contains(&show(field_).as_str()) {
                    findings.push(join(&[
                        &label,
                        &say(": expected_output field "),
                        &quoted(field_),
                        &say(&format!(" is not one of {}", RESULT_FIELDS.join(", "))),
                    ]));
                }
            }
        }
        if let Some(wb) = field(entry, "workbook")
            && !matches!(wb, Loaded::Null)
        {
            match wb {
                Loaded::Str(wb) if !wb.is_empty() => {
                    let is_playbook = wb.starts_with(&points("plugins/pstack/"))
                        && contains(wb, &points("/playbooks/"))
                        && wb.ends_with(&points(".md"));
                    if !is_playbook {
                        findings.push(join(&[
                            &label,
                            &say(": workbook "),
                            &quoted(wb),
                            &say(" is not a pstack playbook path"),
                        ]));
                    } else {
                        let path = files::join(repo, &pytext::encode(wb).unwrap_or_default());
                        if !within(repo, &path) || !is_file(&path) {
                            findings.push(join(&[
                                &label,
                                &say(": workbook "),
                                &quoted(wb),
                                &say(" does not resolve"),
                            ]));
                        }
                    }
                }
                _ => findings.push(join(&[
                    &label,
                    &say(": workbook must be null or a repo-relative path"),
                ])),
            }
        }
        let policy = field(entry, "failure_policy");
        if !matches!(policy, Some(Loaded::Str(policy)) if FAILURE_POLICIES.contains(&show(policy).as_str()))
        {
            findings.push(join(&[
                &label,
                &say(": failure_policy "),
                &repr_of(policy),
                &say(&format!(" is not one of {}", FAILURE_POLICIES.join(", "))),
            ]));
        }
        let vp = field(entry, "verification_participating");
        match vp {
            Some(Loaded::Bool(vp)) => {
                if *vp
                    && matches!(policy, Some(Loaded::Str(policy)) if policy == &points("degrade"))
                {
                    findings.push(join(&[
                        &label,
                        &say(": verification_participating cannot use failure_policy 'degrade'"),
                    ]));
                }
            }
            _ => findings.push(join(&[
                &label,
                &say(": verification_participating must be a boolean"),
            ])),
        }
        let req = field(entry, "requires");
        let req_list = list(req);
        let req_ok = match req {
            None => true,
            Some(Loaded::Array(_)) => req_list.iter().all(|item| {
                matches!(item, Loaded::Str(item) if REQUIRED_INPUTS.contains(&show(item).as_str()))
            }),
            _ => false,
        };
        if !req_ok {
            findings.push(join(&[
                &label,
                &say(&format!(
                    ": requires must list names from {}",
                    REQUIRED_INPUTS.join(", ")
                )),
            ]));
        } else if req_list
            .iter()
            .filter_map(|item| text(Some(item)))
            .collect::<BTreeSet<_>>()
            .len()
            != req_list.len()
        {
            findings.push(join(&[&label, &say(": requires has duplicate entries")]));
        }
        let chain = field(entry, "chain");
        let chain_list = list(chain);
        let chain_ok = match chain {
            None => true,
            Some(Loaded::Array(_)) => chain_list.iter().all(|item| matches!(item, Loaded::Str(_))),
            _ => false,
        };
        if !chain_ok {
            findings.push(join(&[&label, &say(": chain must be a list of entry ids")]));
        } else if let Some(eid) = &eid {
            chain_map.insert(
                eid.clone(),
                chain_list
                    .iter()
                    .filter_map(|item| text(Some(item)).map(<[u32]>::to_vec))
                    .collect(),
            );
        }
        if let (Some(sub), Some(point), Some(prec)) = (&sub, &point, &prec) {
            let slot = slots.entry((sub.clone(), point.clone())).or_default();
            if let Some(first) = slot.get(prec) {
                let first = repr_text(first.as_ref());
                let current = repr_text(eid.as_ref());
                findings.push(join(&[
                    &say("entries ("),
                    sub,
                    &say(", "),
                    point,
                    &say(&format!("): precedence tie {prec} between ")),
                    &first,
                    &say(" and "),
                    &current,
                ]));
            } else {
                slot.insert(prec.clone(), eid.clone());
            }
        }
    }
    for (eid, chain) in &chain_map {
        for cid in chain {
            if !seen.contains_key(cid) {
                findings.push(join(&[
                    &say("entry "),
                    &quoted(eid),
                    &say(": chain names unknown entry "),
                    &quoted(cid),
                ]));
            }
        }
    }
    if let Some(max_depth) = &max_depth {
        let (cycles, depths) = chain_checks(&chain_map, max_depth);
        findings.extend(cycles);
        findings.extend(depths);
    }
    findings
}

fn contains(haystack: &[u32], needle: &[u32]) -> bool {
    !needle.is_empty()
        && haystack
            .windows(needle.len())
            .any(|window| window == needle)
}

/// `check`: strict validation of the manifest file ([] = valid).
fn check(repo: &Path) -> Vec<Text> {
    let path = manifest_path(repo);
    if !is_file(&path) {
        return vec![say(&format!("{MANIFEST_REL}: missing"))];
    }
    match read_json(&path) {
        Ok(data) => validate(repo, &data),
        Err(why) => vec![join(&[&say(MANIFEST_REL), &say(": unreadable: "), &why])],
    }
}

// ---------------------------------------------------------------------------
// Resolution and invocation
// ---------------------------------------------------------------------------

fn entry_base(entry: &Loaded) -> Loaded {
    let listed = |name: &str| match field(entry, name) {
        Some(Loaded::Array(items)) => items.clone(),
        _ => Vec::new(),
    };
    object(vec![
        ("id", field(entry, "id").cloned().unwrap_or(Loaded::Null)),
        (
            "subcommand",
            field(entry, "subcommand").cloned().unwrap_or(Loaded::Null),
        ),
        (
            "invocation_point",
            field(entry, "invocation_point")
                .cloned()
                .unwrap_or(Loaded::Null),
        ),
        (
            "precedence",
            field(entry, "precedence").cloned().unwrap_or(Loaded::Null),
        ),
        (
            "purpose",
            field(entry, "purpose").cloned().unwrap_or(Loaded::Null),
        ),
        (
            "failure_policy",
            field(entry, "failure_policy")
                .cloned()
                .unwrap_or(Loaded::Null),
        ),
        (
            "verification_participating",
            field(entry, "verification_participating")
                .cloned()
                .unwrap_or(Loaded::Null),
        ),
        ("requires", Loaded::Array(listed("requires"))),
        ("chain", Loaded::Array(listed("chain"))),
        (
            "expected_output",
            field(entry, "expected_output")
                .cloned()
                .unwrap_or(Loaded::Null),
        ),
    ])
}

fn set(entry: &mut Loaded, key: &str, value: Loaded) {
    if let Loaded::Object(entries) = entry {
        entries.insert(points(key), value);
    }
}

fn get<'a>(entry: &'a Loaded, key: &str) -> Option<&'a Loaded> {
    field(entry, key)
}

/// `chosen_entries`: the winning entry per invocation point, and the skipped rest.
fn chosen_entries(
    data: &Loaded,
    subcommand: &[u32],
    point: Option<&[u32]>,
) -> Result<(Vec<Loaded>, Vec<Loaded>), ChainError> {
    if let Some(point) = point
        && !INVOCATION_POINTS.contains(&show(point).as_str())
    {
        return Err(say(&format!(
            "point must be one of {}",
            INVOCATION_POINTS.join(", ")
        )));
    }
    let mut groups: BTreeMap<Text, Vec<Loaded>> = BTreeMap::new();
    for entry in list(field(data, "entries")) {
        if !matches!(entry, Loaded::Object(_)) {
            continue;
        }
        if text(field(entry, "subcommand")) != Some(subcommand) {
            continue;
        }
        if let Some(point) = point
            && text(field(entry, "invocation_point")) != Some(point)
        {
            continue;
        }
        let Some(at) = text(field(entry, "invocation_point")) else {
            continue;
        };
        groups.entry(at.to_vec()).or_default().push(entry.clone());
    }
    let mut chosen: Vec<Loaded> = Vec::new();
    let mut skipped: Vec<Loaded> = Vec::new();
    for at in INVOCATION_POINTS {
        let Some(group) = groups.get(&points(at)) else {
            continue;
        };
        let mut ordered = group.clone();
        ordered.sort_by(|a, b| {
            let by_prec = integer(field(b, "precedence")).cmp(&integer(field(a, "precedence")));
            by_prec.then_with(|| {
                text(field(a, "id"))
                    .unwrap_or_default()
                    .cmp(text(field(b, "id")).unwrap_or_default())
            })
        });
        let first = ordered[0].clone();
        chosen.push(first.clone());
        for other in &ordered[1..] {
            skipped.push(object(vec![
                ("id", field(other, "id").cloned().unwrap_or(Loaded::Null)),
                (
                    "reason",
                    string(&join(&[
                        &say("lower precedence than "),
                        &repr_of(field(&first, "id")),
                        &say(&format!(" at {at}")),
                    ])),
                ),
            ]));
        }
    }
    chosen.sort_by_key(|entry| {
        INVOCATION_POINTS
            .iter()
            .position(|at| text(field(entry, "invocation_point")) == Some(points(at).as_slice()))
            .unwrap_or(usize::MAX)
    });
    Ok((chosen, skipped))
}

/// `_expand`: the chosen entries with their chains first, in invocation order.
fn expand(
    by_id: &HashMap<Text, Loaded>,
    ids: &[Text],
    max_depth: &Int,
) -> Result<Vec<Loaded>, ChainError> {
    struct Walk<'a> {
        by_id: &'a HashMap<Text, Loaded>,
        max_depth: &'a Int,
        order: Vec<Loaded>,
        done: HashSet<Text>,
        stack: Vec<Text>,
    }
    impl Walk<'_> {
        fn visit(&mut self, eid: &[u32]) -> Result<(), ChainError> {
            if self.done.contains(eid) {
                return Ok(());
            }
            if let Some(at) = self.stack.iter().position(|item| item == eid) {
                let mut cycle: Vec<Text> = self.stack[at..].to_vec();
                cycle.push(eid.to_vec());
                let mut message = say("skill chain cycle: ");
                for (index, item) in cycle.iter().enumerate() {
                    if index > 0 {
                        message.extend(say(" -> "));
                    }
                    message.extend(item.iter().copied());
                }
                return Err(message);
            }
            if Int::from(self.stack.len() as u64) > *self.max_depth {
                return Err(join(&[
                    &say(&format!(
                        "skill chain depth exceeds max_depth {} at ",
                        self.max_depth
                    )),
                    &quoted(eid),
                ]));
            }
            let Some(entry) = self.by_id.get(eid) else {
                return Err(join(&[&say("chain names unknown entry "), &quoted(eid)]));
            };
            let entry = entry.clone();
            self.stack.push(eid.to_vec());
            for child in list(field(&entry, "chain")).to_vec() {
                if let Some(child) = text(Some(&child)) {
                    self.visit(child)?;
                }
            }
            self.stack.pop();
            self.done.insert(eid.to_vec());
            self.order.push(entry);
            Ok(())
        }
    }
    let mut walk = Walk {
        by_id,
        max_depth,
        order: Vec::new(),
        done: HashSet::new(),
        stack: Vec::new(),
    };
    for eid in ids {
        walk.visit(eid)?;
    }
    Ok(walk.order)
}

/// `resolve`: the resolved chain for one subcommand (a `ChainError` when invalid).
fn resolve(repo: &Path, subcommand: &[u32], point: Option<&[u32]>) -> Result<Loaded, ChainError> {
    let data = match load_manifest(repo)? {
        Manifest::Absent => {
            return Ok(object(vec![
                ("schema_version", Loaded::Int("1".to_owned())),
                ("subcommand", string(subcommand)),
                ("entries", Loaded::Array(Vec::new())),
                ("skipped", Loaded::Array(Vec::new())),
            ]));
        }
        Manifest::Present(data) => data,
    };
    let findings = validate(repo, &data);
    if !findings.is_empty() {
        let mut message = Vec::new();
        for (index, finding) in findings.iter().enumerate() {
            if index > 0 {
                message.extend(say("; "));
            }
            message.extend(finding.iter().copied());
        }
        return Err(message);
    }
    let overlay = overlay_load(repo)?;
    let (chosen, skipped) = chosen_entries(&data, subcommand, point)?;
    let mut entries = Vec::new();
    for entry in &chosen {
        let mut view = entry_base(entry);
        let mut skills = Vec::new();
        for reference in list(field(entry, "skills")) {
            let Some(reference) = text(Some(reference)) else {
                continue;
            };
            skills.push(skill_result(repo, reference, overlay.as_ref())?);
        }
        set(&mut view, "skills", Loaded::Array(skills));
        match field(entry, "workbook") {
            None | Some(Loaded::Null) => set(&mut view, "workbook", Loaded::Null),
            Some(Loaded::Str(wb)) => {
                let path = files::join(repo, &pytext::encode(wb).unwrap_or_default());
                let raw = read_bytes(&path)?;
                set(
                    &mut view,
                    "workbook",
                    object(vec![
                        ("path", string(wb)),
                        ("digest", string(&points(&sha256(&raw)))),
                        ("heading", string(&first_heading(&decode_replace(&raw)))),
                    ]),
                );
            }
            Some(_) => set(&mut view, "workbook", Loaded::Null),
        }
        entries.push(view);
    }
    Ok(object(vec![
        ("schema_version", Loaded::Int("1".to_owned())),
        ("subcommand", string(subcommand)),
        ("entries", Loaded::Array(entries)),
        ("skipped", Loaded::Array(skipped)),
    ]))
}

/// `_failure`: a failure's exit code and status, where verification gates hardest.
fn failure(entry: &Loaded, code: u8) -> (u8, &'static str) {
    if matches!(
        get(entry, "verification_participating"),
        Some(Loaded::Bool(true))
    ) {
        return (EXIT_VERIFICATION, "verification_failed");
    }
    if code == EXIT_WORKBOOK {
        return (EXIT_WORKBOOK, "workbook_failed");
    }
    (EXIT_SKILL, "skill_failed")
}

/// `run_chain`: invoke the chosen skills, then their pstack workbooks.
fn run_chain(
    repo: &Path,
    subcommand: &[u32],
    goal: Option<&[u32]>,
    phase: Option<&Int>,
    point: Option<&[u32]>,
) -> Result<(u8, Loaded), ChainError> {
    let mut envelope = object(vec![
        ("schema_version", Loaded::Int("1".to_owned())),
        ("subcommand", string(subcommand)),
        ("goal", goal.map_or(Loaded::Null, string)),
        (
            "phase",
            phase.map_or(Loaded::Null, |phase| Loaded::Int(phase.to_string())),
        ),
        ("status", string(&points("ok"))),
        ("entries", Loaded::Array(Vec::new())),
        ("skipped", Loaded::Array(Vec::new())),
    ]);
    let data = match load_manifest(repo) {
        Ok(Manifest::Present(data)) => data,
        Ok(Manifest::Absent) => {
            set(&mut envelope, "status", string(&points("no_chains")));
            return Ok((EXIT_OK, envelope));
        }
        Err(error) => {
            set(&mut envelope, "status", string(&points("invalid_manifest")));
            set(
                &mut envelope,
                "findings",
                Loaded::Array(vec![string(&error)]),
            );
            return Ok((EXIT_FINDINGS, envelope));
        }
    };
    let findings = validate(repo, &data);
    if !findings.is_empty() {
        set(&mut envelope, "status", string(&points("invalid_manifest")));
        set(
            &mut envelope,
            "findings",
            Loaded::Array(findings.iter().map(|finding| string(finding)).collect()),
        );
        return Ok((EXIT_FINDINGS, envelope));
    }
    let (overlay, chosen, skipped) = match overlay_load(repo)
        .and_then(|overlay| chosen_entries(&data, subcommand, point).map(|pair| (overlay, pair)))
    {
        Ok((overlay, (chosen, skipped))) => (overlay, chosen, skipped),
        Err(error) => {
            set(&mut envelope, "status", string(&points("invalid_manifest")));
            set(
                &mut envelope,
                "findings",
                Loaded::Array(vec![string(&error)]),
            );
            return Ok((EXIT_FINDINGS, envelope));
        }
    };
    set(&mut envelope, "skipped", Loaded::Array(skipped));
    let by_id: HashMap<Text, Loaded> = list(field(&data, "entries"))
        .iter()
        .filter_map(|entry| text(field(entry, "id")).map(|id| (id.to_vec(), entry.clone())))
        .collect();
    let max_depth = integer(field(&data, "max_depth")).unwrap_or(Int::from(0));
    let ids: Vec<Text> = chosen
        .iter()
        .filter_map(|entry| text(field(entry, "id")).map(<[u32]>::to_vec))
        .collect();
    let order = match expand(&by_id, &ids, &max_depth) {
        Ok(order) => order,
        Err(error) => {
            set(&mut envelope, "status", string(&points("chain_error")));
            set(&mut envelope, "error", string(&error));
            return Ok((EXIT_CHAIN, envelope));
        }
    };
    if order.is_empty() {
        set(
            &mut envelope,
            "status",
            string(&points("no_chain_for_subcommand")),
        );
        return Ok((EXIT_OK, envelope));
    }
    let mut degraded: Vec<Text> = Vec::new();
    let mut records: Vec<Loaded> = Vec::new();
    for entry in &order {
        let eid = text(field(entry, "id")).unwrap_or_default();
        let missing: Vec<Text> = list(field(entry, "requires"))
            .iter()
            .filter_map(|item| text(Some(item)).map(<[u32]>::to_vec))
            .filter(|item| {
                (item == &points("goal") && goal.is_none_or(<[u32]>::is_empty))
                    || (item == &points("phase") && phase.is_none())
            })
            .collect();
        if !missing.is_empty() {
            let mut error = join(&[&say("entry "), &quoted(eid), &say(" requires ")]);
            for (index, item) in missing.iter().enumerate() {
                if index > 0 {
                    error.extend(say(", "));
                }
                error.extend(item.iter().copied());
            }
            set(&mut envelope, "status", string(&points("usage_error")));
            set(&mut envelope, "error", string(&error));
            set(&mut envelope, "entries", Loaded::Array(records));
            return Ok((EXIT_USAGE, envelope));
        }
        let mut record = entry_base(entry);
        let mut skills: Vec<Loaded> = Vec::new();
        let mut failed: Option<Text> = None;
        for reference in list(field(entry, "skills")) {
            let Some(reference) = text(Some(reference)) else {
                continue;
            };
            match skill_result(repo, reference, overlay.as_ref()) {
                Err(error) => {
                    failed = Some(join(&[
                        &say("skill "),
                        &quoted(reference),
                        &say(": "),
                        &error,
                    ]));
                    break;
                }
                Ok(result) => {
                    let empty: Vec<Text> = list(field(entry, "expected_output"))
                        .iter()
                        .filter_map(|field_| text(Some(field_)).map(<[u32]>::to_vec))
                        .filter(|field_| !non_empty(get(&result, &show(field_))))
                        .collect();
                    if !empty.is_empty() {
                        skills.push(result);
                        let mut message =
                            join(&[&say("skill "), &quoted(reference), &say(" produced no ")]);
                        for (index, item) in empty.iter().enumerate() {
                            if index > 0 {
                                message.extend(say(", "));
                            }
                            message.extend(item.iter().copied());
                        }
                        failed = Some(message);
                        break;
                    }
                    skills.push(result);
                }
            }
        }
        let degrade_ok = matches!(field(entry, "failure_policy"), Some(Loaded::Str(policy)) if policy == &points("degrade"))
            && !matches!(
                field(entry, "verification_participating"),
                Some(Loaded::Bool(true))
            );
        if let Some(failed) = failed {
            if degrade_ok {
                degraded.push(eid.to_vec());
                records.push(object(vec![
                    ("id", string(eid)),
                    ("degraded", string(&failed)),
                ]));
                continue;
            }
            let (code, status) = failure(entry, EXIT_SKILL);
            set(&mut envelope, "status", string(&points(status)));
            set(&mut envelope, "failed_entry", string(eid));
            set(&mut envelope, "error", string(&failed));
            set(&mut envelope, "entries", Loaded::Array(records));
            return Ok((code, envelope));
        }
        set(&mut record, "skills", Loaded::Array(skills.clone()));
        match field(entry, "workbook") {
            None | Some(Loaded::Null) => {
                set(&mut record, "workbook", Loaded::Null);
                set(&mut record, "workbook_call", Loaded::Null);
            }
            Some(Loaded::Str(wb)) => {
                let path = files::join(repo, &pytext::encode(wb).unwrap_or_default());
                let raw = read_bytes(&path)?;
                let text = decode_replace(&raw);
                if strip_points(&text).is_empty() {
                    let reason = join(&[&say("workbook "), &quoted(wb), &say(" is empty")]);
                    if degrade_ok {
                        degraded.push(eid.to_vec());
                        records.push(object(vec![
                            ("id", string(eid)),
                            ("degraded", string(&reason)),
                        ]));
                        continue;
                    }
                    let (code, status) = failure(entry, EXIT_WORKBOOK);
                    set(&mut envelope, "status", string(&points(status)));
                    set(&mut envelope, "failed_entry", string(eid));
                    set(&mut envelope, "error", string(&reason));
                    set(&mut envelope, "entries", Loaded::Array(records));
                    return Ok((code, envelope));
                }
                let digest = sha256(&raw);
                set(
                    &mut record,
                    "workbook",
                    object(vec![
                        ("path", string(wb)),
                        ("digest", string(&points(&digest))),
                        ("heading", string(&first_heading(&text))),
                    ]),
                );
                let results: Vec<Loaded> = skills
                    .iter()
                    .map(|skill| {
                        object(vec![
                            ("id", get(skill, "id").cloned().unwrap_or(Loaded::Null)),
                            ("path", get(skill, "path").cloned().unwrap_or(Loaded::Null)),
                            (
                                "digest",
                                get(skill, "digest").cloned().unwrap_or(Loaded::Null),
                            ),
                        ])
                    })
                    .collect();
                set(
                    &mut record,
                    "workbook_call",
                    object(vec![
                        ("path", string(wb)),
                        ("digest", string(&points(&digest))),
                        (
                            "params",
                            object(vec![
                                ("goal", goal.map_or(Loaded::Null, string)),
                                (
                                    "phase",
                                    phase.map_or(Loaded::Null, |phase| {
                                        Loaded::Int(phase.to_string())
                                    }),
                                ),
                                ("skill_results", Loaded::Array(results)),
                            ]),
                        ),
                    ]),
                );
            }
            Some(_) => {
                set(&mut record, "workbook", Loaded::Null);
                set(&mut record, "workbook_call", Loaded::Null);
            }
        }
        records.push(record);
    }
    set(&mut envelope, "entries", Loaded::Array(records));
    if !degraded.is_empty() {
        set(&mut envelope, "status", string(&points("partial")));
        set(
            &mut envelope,
            "degraded",
            Loaded::Array(degraded.iter().map(|id| string(id)).collect()),
        );
    }
    Ok((EXIT_OK, envelope))
}

// ---------------------------------------------------------------------------
// Brief rendering
// ---------------------------------------------------------------------------

/// Worker-brief section for the tool's Cursor-plugin skill cross-references, as
/// `skill_chains.render_tool_refs` renders it for `fanout_dispatch.py`.
pub fn render_tool_refs(repo: &Path, tool: &Loaded) -> String {
    let refs: Vec<Loaded> = match field(tool, "skills") {
        Some(Loaded::Array(items)) => items.clone(),
        Some(Loaded::Object(entries)) => {
            entries.keys().map(|key| Loaded::Str(key.clone())).collect()
        }
        Some(Loaded::Str(value)) => value
            .iter()
            .map(|&point| Loaded::Str(vec![point]))
            .collect(),
        _ => Vec::new(),
    };
    if refs.is_empty() {
        return String::new();
    }
    let mut lines: Vec<Text> = vec![
        points("## Cross-referenced skills"),
        Vec::new(),
        points(
            "Cross-referenced by this subcommand; read each skill in full when the step applies.",
        ),
        Vec::new(),
    ];
    for entry in &refs {
        let shown = py_str(entry);
        let reference = join(&[&say("cursor:"), &shown]);
        match skill_result(repo, &reference, None) {
            Err(_) => lines.push(join(&[&say("- "), &shown])),
            Ok(result) => {
                let description = text(get(&result, "description")).unwrap_or_default();
                let words: Vec<&[u32]> = split_words(description);
                let mut line = join(&[
                    &say("- "),
                    text(get(&result, "id")).unwrap_or_default(),
                    &say(": "),
                    text(get(&result, "path")).unwrap_or_default(),
                ]);
                if !words.is_empty() {
                    line.extend(say(" - "));
                    for (index, word) in words.iter().enumerate() {
                        if index > 0 {
                            line.push(u32::from(' '));
                        }
                        line.extend(word.iter().copied());
                    }
                }
                lines.push(line);
            }
        }
    }
    let mut out = String::new();
    for line in &lines {
        out.push_str(&show(line));
        out.push('\n');
    }
    out
}

/// `str.split()`: runs of non-white-space.
fn split_words(text: &[u32]) -> Vec<&[u32]> {
    let mut words = Vec::new();
    let mut start: Option<usize> = None;
    for (at, &point) in text.iter().enumerate() {
        let space = char::from_u32(point).is_some_and(pytext::is_space);
        match (space, start) {
            (true, Some(begin)) => {
                words.push(&text[begin..at]);
                start = None;
            }
            (false, None) => start = Some(at),
            _ => {}
        }
    }
    if let Some(begin) = start {
        words.push(&text[begin..]);
    }
    words
}

// ---------------------------------------------------------------------------
// Self-test
// ---------------------------------------------------------------------------

fn print_line(text: &str) {
    let mut out = io::stdout().lock();
    let _ = out.write_all(text.as_bytes());
    let _ = out.write_all(b"\n");
    let _ = out.flush();
}

fn print_text(text: &[u32]) {
    print_line(&show(text));
}

fn warn_line(text: &str) {
    let mut out = io::stderr().lock();
    let _ = out.write_all(text.as_bytes());
    let _ = out.write_all(b"\n");
    let _ = out.flush();
}

fn warn_text(text: &[u32]) {
    warn_line(&show(text));
}

/// The checkout the binary belongs to: two levels above `omp-plugin/`, where the script's
/// `Path(__file__).resolve().parents[2]` lands for `skill_chains.py`.
fn real_repo() -> PathBuf {
    files::plugin_dir()
        .and_then(|dir| dir.parent().map(Path::to_path_buf))
        .unwrap_or_else(|| PathBuf::from("."))
}

fn write_file(path: &Path, content: &[u8]) {
    if let Some(parent) = path.parent() {
        let _ = fs::create_dir_all(parent);
    }
    let _ = fs::write(path, content);
}

const FIXTURE_OVERLAY: &str = r#"{"schema_version": 1, "enabled": true, "pack": "superpowers", "precedence": ["p"], "excluded": {}, "skills": {"tdd": {"audience": "worker", "iron_law": "LAW", "directives": ["d"]}}, "always": [], "attach": {}, "flow": [{"step": "s", "tool": "alpha", "skills": ["tdd"]}]}"#;

const FIXTURE_MANIFEST: &str = r#"{"schema_version": 1, "max_depth": 2, "entries": [{"id": "alpha", "subcommand": "alpha", "invocation_point": "post-plan", "purpose": "do the thing", "precedence": 10, "skills": ["superpowers:tdd"], "workbook": "plugins/pstack/skills/poteto-mode/playbooks/x.md", "expected_output": ["name", "iron_law"], "failure_policy": "fail_run", "verification_participating": false, "requires": ["goal"], "chain": []}]}"#;

fn fixture_data() -> Loaded {
    pyjson::loads(&points(FIXTURE_MANIFEST)).unwrap_or(Loaded::Null)
}

fn entry_mut(data: &mut Loaded, index: usize) -> Option<&mut Loaded> {
    match data {
        Loaded::Object(top) => match top.get_mut(&points("entries")) {
            Some(Loaded::Array(entries)) => entries.get_mut(index),
            _ => None,
        },
        _ => None,
    }
}

fn set_key(entry: &mut Loaded, key: &str, value: Loaded) {
    if let Loaded::Object(entries) = entry {
        entries.insert(points(key), value);
    }
}

/// `run_chain` on the self-test's readable fixtures: a raised error reads as findings.
fn run_chain_fixture(repo: &Path, subcommand: &[u32], goal: Option<&[u32]>) -> (u8, Loaded) {
    run_chain(repo, subcommand, goal, None, None).unwrap_or_else(|_| {
        (
            EXIT_FINDINGS,
            object(vec![("status", string(&points("invalid_manifest")))]),
        )
    })
}

/// `_self_test`, with the script's labels and exit code.
fn self_test() -> ExitCode {
    let mut failures = 0usize;
    let mut expect = |label: &str, ok: bool| {
        print_line(&format!("{} {label}", if ok { "PASS" } else { "FAIL" }));
        if !ok {
            failures += 1;
        }
    };
    let real = real_repo();
    expect(
        "shipped manifest validates against the real repo",
        check(&real).is_empty(),
    );
    let resolved = resolve(&real, &points("ralph-debug"), None);
    let Ok(resolved) = resolved else {
        // The script raises the `ChainError` here and ends in a traceback.
        return ExitCode::from(1);
    };
    let ids: Vec<Text> = list(get(&resolved, "entries"))
        .first()
        .map(|entry| {
            list(get(entry, "skills"))
                .iter()
                .filter_map(|skill| text(get(skill, "id")).map(<[u32]>::to_vec))
                .collect()
        })
        .unwrap_or_default();
    expect(
        "shipped manifest resolves ralph-debug to skills + workbook",
        ids == vec![
            points("systematic-debugging"),
            points("test-driven-development"),
        ],
    );
    let root = std::env::temp_dir().join(format!("gsd-skill-chains-{}", std::process::id()));
    let _ = fs::remove_dir_all(&root);
    let registry = files::join(&files::join(&root, b"omp-plugin"), b"registry");
    write_file(
        &files::join(&registry, b"tools.json"),
        br#"{"tools": [{"name": "alpha"}]}"#,
    );
    write_file(
        &files::join(&registry, b"superpowers.json"),
        FIXTURE_OVERLAY.as_bytes(),
    );
    let skill = files::join(
        &files::join(&files::join(&root, b"superpowers"), b"skills"),
        b"tdd",
    );
    write_file(
        &files::join(&skill, b"SKILL.md"),
        b"---\nname: tdd\ndescription: Use when testing\n---\nLAW\n",
    );
    let playbooks = files::join(
        &files::join(
            &files::join(
                &files::join(&files::join(&root, b"plugins"), b"pstack"),
                b"skills",
            ),
            b"poteto-mode",
        ),
        b"playbooks",
    );
    write_file(
        &files::join(&playbooks, b"x.md"),
        b"# Workbook\n\n1. step\n",
    );
    write_file(
        &files::join(&registry, b"skill-chains.json"),
        FIXTURE_MANIFEST.as_bytes(),
    );
    expect("fixture manifest is valid", check(&root).is_empty());
    let (code, env) = run_chain_fixture(&root, &points("alpha"), Some(&points("g")));
    let first = list(get(&env, "entries")).first();
    expect(
        "run invokes the skill then the pstack workbook",
        code == EXIT_OK
            && text(get(&env, "status")) == Some(points("ok").as_slice())
            && first.is_some_and(|entry| {
                let skill = list(get(entry, "skills")).first();
                skill.is_some_and(|skill| {
                    text(get(skill, "iron_law")) == Some(points("LAW").as_slice())
                }) && text(get(
                    get(entry, "workbook").unwrap_or(&Loaded::Null),
                    "heading",
                )) == Some(points("Workbook").as_slice())
                    && list(get(
                        get(
                            get(entry, "workbook_call").unwrap_or(&Loaded::Null),
                            "params",
                        )
                        .unwrap_or(&Loaded::Null),
                        "skill_results",
                    ))
                    .first()
                    .is_some_and(|result| text(get(result, "id")) == Some(points("tdd").as_slice()))
            }),
    );
    let has = |data: &Loaded, needle: &str| {
        validate(&root, data)
            .iter()
            .any(|finding| show(finding).contains(needle))
    };
    let mut bad = fixture_data();
    if let Some(entry) = entry_mut(&mut bad, 0) {
        set_key(
            entry,
            "skills",
            Loaded::Array(vec![string(&points("superpowers:nope"))]),
        );
    }
    expect(
        "dangling superpowers ref named by entry",
        validate(&root, &bad)
            .iter()
            .any(|finding| show(finding).contains("alpha") && show(finding).contains("nope")),
    );
    let mut bad = fixture_data();
    if let Some(entry) = entry_mut(&mut bad, 0) {
        set_key(entry, "verification_participating", Loaded::Bool(true));
        set_key(entry, "failure_policy", string(&points("degrade")));
    }
    expect(
        "verification-participating degrade rejected",
        has(&bad, "degrade"),
    );
    let mut bad = fixture_data();
    if let Loaded::Object(top) = &mut bad
        && let Some(Loaded::Array(entries)) = top.get_mut(&points("entries"))
    {
        let mut extra = entries[0].clone();
        set_key(&mut extra, "id", string(&points("beta")));
        entries.push(extra);
    }
    expect(
        "duplicate precedence tie named",
        has(&bad, "precedence tie"),
    );
    let mut cyc = fixture_data();
    if let Some(entry) = entry_mut(&mut cyc, 0) {
        set_key(
            entry,
            "chain",
            Loaded::Array(vec![string(&points("alpha"))]),
        );
    }
    expect(
        "self cycle detected with path",
        validate(&root, &cyc).iter().any(|finding| {
            show(finding).contains("cycle") && show(finding).contains("alpha -> alpha")
        }),
    );
    let mut deep = fixture_data();
    set_key(&mut deep, "max_depth", Loaded::Int("0".to_owned()));
    if let Loaded::Object(top) = &mut deep
        && let Some(Loaded::Array(entries)) = top.get_mut(&points("entries"))
    {
        let mut extra = entries[0].clone();
        set_key(&mut extra, "id", string(&points("beta")));
        set_key(
            &mut extra,
            "chain",
            Loaded::Array(vec![string(&points("alpha"))]),
        );
        entries.push(extra);
    }
    expect(
        "chain depth over max_depth flagged",
        has(&deep, "chain depth"),
    );
    write_file(&files::join(&playbooks, b"bad.md"), b"");
    let mut empty = fixture_data();
    if let Some(entry) = entry_mut(&mut empty, 0) {
        set_key(
            entry,
            "workbook",
            string(&points(
                "plugins/pstack/skills/poteto-mode/playbooks/bad.md",
            )),
        );
    }
    write_file(
        &files::join(&registry, b"skill-chains.json"),
        pyjson::dumps_indented(&empty).as_bytes(),
    );
    let (code, env) = run_chain_fixture(&root, &points("alpha"), Some(&points("g")));
    expect(
        "empty workbook is EXIT_WORKBOOK",
        code == EXIT_WORKBOOK
            && text(get(&env, "status")) == Some(points("workbook_failed").as_slice()),
    );
    write_file(
        &files::join(&registry, b"skill-chains.json"),
        FIXTURE_MANIFEST.as_bytes(),
    );
    let (code, env) = run_chain_fixture(&root, &points("alpha"), None);
    expect(
        "missing required goal is EXIT_USAGE",
        code == EXIT_USAGE && text(get(&env, "status")) == Some(points("usage_error").as_slice()),
    );
    let _ = fs::remove_dir_all(&root);
    ExitCode::from(u8::from(failures > 0))
}

// ---------------------------------------------------------------------------
// CLI, as `argparse` reads it for this parser (Python 3.11/3.12 wording)
// ---------------------------------------------------------------------------

const TOP_USAGE: &str = "usage: skill_chains.py [-h] [--self-test] {check,resolve,run} ...";
const TOP_HELP: &str = "usage: skill_chains.py [-h] [--self-test] {check,resolve,run} ...\n\npositional arguments:\n  {check,resolve,run}\n\noptions:\n  -h, --help           show this help message and exit\n  --self-test";
const CHECK_USAGE: &str = "usage: skill_chains.py check [-h] [--repo REPO]";
const CHECK_HELP: &str = "usage: skill_chains.py check [-h] [--repo REPO]\n\noptions:\n  -h, --help   show this help message and exit\n  --repo REPO";
const RESOLVE_USAGE: &str = "usage: skill_chains.py resolve [-h] [--repo REPO] --subcommand SUBCOMMAND\n                               [--point POINT]";
const RESOLVE_HELP: &str = "usage: skill_chains.py resolve [-h] [--repo REPO] --subcommand SUBCOMMAND\n                               [--point POINT]\n\noptions:\n  -h, --help            show this help message and exit\n  --repo REPO\n  --subcommand SUBCOMMAND\n  --point POINT";
const RUN_USAGE: &str = "usage: skill_chains.py run [-h] [--repo REPO] --subcommand SUBCOMMAND\n                           [--point POINT] [--goal GOAL] [--phase PHASE]";
const RUN_HELP: &str = "usage: skill_chains.py run [-h] [--repo REPO] --subcommand SUBCOMMAND\n                           [--point POINT] [--goal GOAL] [--phase PHASE]\n\noptions:\n  -h, --help            show this help message and exit\n  --repo REPO\n  --subcommand SUBCOMMAND\n  --point POINT\n  --goal GOAL\n  --phase PHASE";
const COMMANDS: [&str; 3] = ["check", "resolve", "run"];

fn cli_error(usage: &str, prog: &str, message: &[u32]) -> ExitCode {
    warn_line(&format!("{usage}\n{prog}: error: {}", show(message)));
    ExitCode::from(EXIT_USAGE)
}

fn is_negative_number(word: &[u8]) -> bool {
    let Some(rest) = word.strip_prefix(b"-") else {
        return false;
    };
    if rest.is_empty() {
        return false;
    }
    if rest.iter().all(u8::is_ascii_digit) {
        return true;
    }
    let digits = if let Some(at) = rest.iter().position(|&byte| byte == b'.') {
        [&rest[..at], &rest[at + 1..]].concat()
    } else {
        return false;
    };
    !digits.is_empty() && digits.iter().all(u8::is_ascii_digit)
}

fn is_option_like(word: &[u8]) -> bool {
    word.len() > 1 && word[0] == b'-' && !is_negative_number(word)
}

fn split_attached(word: &[u8]) -> (&[u8], Option<&[u8]>) {
    match word.iter().position(|&byte| byte == b'=') {
        Some(at) => (&word[..at], Some(&word[at + 1..])),
        None => (word, None),
    }
}

/// The long option a head names: an exact match, or the one it abbreviates.
fn long_option<'a>(head: &[u8], options: &[&'a str]) -> Result<Option<&'a str>, Vec<&'a str>> {
    let head_text = String::from_utf8_lossy(head).into_owned();
    if let Some(exact) = options.iter().find(|name| name.as_bytes() == head) {
        return Ok(Some(*exact));
    }
    if !head.starts_with(b"--") {
        return Ok(None);
    }
    let matches: Vec<&str> = options
        .iter()
        .filter(|name| name.starts_with(&head_text))
        .copied()
        .collect();
    match matches.len() {
        0 => Ok(None),
        1 => Ok(Some(matches[0])),
        _ => Err(matches),
    }
}

struct Parsed {
    repo: Option<Vec<u8>>,
    subcommand: Option<Text>,
    point: Option<Text>,
    goal: Option<Text>,
    phase: Option<Int>,
    extras: Vec<Text>,
}

fn sub_options(cmd: &str) -> Vec<&'static str> {
    match cmd {
        "check" => vec!["--repo"],
        "resolve" => vec!["--repo", "--subcommand", "--point"],
        _ => vec!["--repo", "--subcommand", "--point", "--goal", "--phase"],
    }
}

fn sub_usage(cmd: &str) -> &'static str {
    match cmd {
        "check" => CHECK_USAGE,
        "resolve" => RESOLVE_USAGE,
        _ => RUN_USAGE,
    }
}

fn sub_help(cmd: &str) -> &'static str {
    match cmd {
        "check" => CHECK_HELP,
        "resolve" => RESOLVE_HELP,
        _ => RUN_HELP,
    }
}

/// A subcommand's arguments; an `Err` is the exit the parser already reported.
fn parse_sub(cmd: &str, arguments: &[&[u8]]) -> Result<Parsed, ExitCode> {
    let prog = format!("skill_chains.py {cmd}");
    let usage = sub_usage(cmd);
    let options = sub_options(cmd);
    let mut parsed = Parsed {
        repo: None,
        subcommand: None,
        point: None,
        goal: None,
        phase: None,
        extras: Vec::new(),
    };
    let mut at = 0;
    let mut literal = false;
    while at < arguments.len() {
        let word = arguments[at];
        at += 1;
        if literal {
            parsed.extras.push(pytext::decode(word));
            continue;
        }
        if word == b"--" {
            // A subcommand takes no positionals, so `argparse` hands the `--` back
            // among the unrecognized arguments.
            parsed.extras.push(pytext::decode(word));
            literal = true;
            continue;
        }
        if !is_option_like(word) {
            parsed.extras.push(pytext::decode(word));
            continue;
        }
        let (head, attached) = split_attached(word);
        if head == b"-h" {
            print_line(sub_help(cmd));
            return Err(ExitCode::from(0));
        }
        let mut known: Vec<&str> = vec!["--help"];
        known.extend(options.iter().copied());
        let matched = match long_option(head, &known) {
            Ok(matched) => matched,
            Err(matches) => {
                let mut message = join(&[
                    &say("ambiguous option: "),
                    &pytext::decode(head),
                    &say(" could match "),
                ]);
                for (index, name) in matches.iter().enumerate() {
                    if index > 0 {
                        message.extend(say(", "));
                    }
                    message.extend(say(name));
                }
                return Err(cli_error(usage, &prog, &message));
            }
        };
        let Some(name) = matched else {
            parsed.extras.push(pytext::decode(word));
            continue;
        };
        if name == "--help" {
            if let Some(value) = attached {
                let message = join(&[
                    &say("argument -h/--help: ignored explicit argument "),
                    &quoted(&pytext::decode(value)),
                ]);
                return Err(cli_error(usage, &prog, &message));
            }
            print_line(sub_help(cmd));
            return Err(ExitCode::from(0));
        }
        let value: &[u8] = match attached {
            Some(value) => value,
            None => {
                if at >= arguments.len() {
                    let message = say(&format!("argument {name}: expected one argument"));
                    return Err(cli_error(usage, &prog, &message));
                }
                let next: &[u8] = arguments[at];
                if next == b"--" || is_option_like(next) {
                    let message = say(&format!("argument {name}: expected one argument"));
                    return Err(cli_error(usage, &prog, &message));
                }
                at += 1;
                next
            }
        };
        match name {
            "--repo" => parsed.repo = Some(value.to_vec()),
            "--subcommand" => parsed.subcommand = Some(pytext::decode(value)),
            "--point" => parsed.point = Some(pytext::decode(value)),
            "--goal" => parsed.goal = Some(pytext::decode(value)),
            "--phase" => match Int::read(value) {
                Some(phase) => parsed.phase = Some(phase),
                None => {
                    let message = join(&[
                        &say("argument --phase: invalid int value: "),
                        &quoted(&pytext::decode(value)),
                    ]);
                    return Err(cli_error(usage, &prog, &message));
                }
            },
            _ => unreachable!("the option list is closed"),
        }
    }
    if cmd != "check" && parsed.subcommand.is_none() {
        let message = say("the following arguments are required: --subcommand");
        return Err(cli_error(usage, &prog, &message));
    }
    Ok(parsed)
}

fn repo_path(arg: Option<&[u8]>) -> PathBuf {
    match arg {
        Some(arg) => {
            let path = PathBuf::from(std::ffi::OsString::from_vec(arg.to_vec()));
            files::resolve(&path).unwrap_or(path)
        }
        None => real_repo(),
    }
}

fn print_json(value: &Loaded) {
    print_line(&pyjson::dumps_indented(value));
}

pub fn run(arguments: &[&[u8]]) -> ExitCode {
    let mut self_test_flag = false;
    let mut extras: Vec<Text> = Vec::new();
    let mut cmd: Option<&str> = None;
    let mut rest: &[&[u8]] = &[];
    let mut at = 0;
    let mut literal = false;
    while at < arguments.len() {
        let word = arguments[at];
        at += 1;
        if !literal && word == b"--" {
            literal = true;
            continue;
        }
        if !literal && is_option_like(word) {
            let (head, attached) = split_attached(word);
            if head == b"-h" {
                print_line(TOP_HELP);
                return ExitCode::from(0);
            }
            match long_option(head, &["--help", "--self-test"]) {
                Ok(Some("--help")) => {
                    if let Some(value) = attached {
                        let message = join(&[
                            &say("argument -h/--help: ignored explicit argument "),
                            &quoted(&pytext::decode(value)),
                        ]);
                        return cli_error(TOP_USAGE, "skill_chains.py", &message);
                    }
                    print_line(TOP_HELP);
                    return ExitCode::from(0);
                }
                Ok(Some("--self-test")) => {
                    if let Some(value) = attached {
                        let message = join(&[
                            &say("argument --self-test: ignored explicit argument "),
                            &quoted(&pytext::decode(value)),
                        ]);
                        return cli_error(TOP_USAGE, "skill_chains.py", &message);
                    }
                    self_test_flag = true;
                }
                Ok(Some(_)) => unreachable!("the option list is closed"),
                Ok(None) => extras.push(pytext::decode(word)),
                Err(matches) => {
                    let mut message = join(&[
                        &say("ambiguous option: "),
                        &pytext::decode(head),
                        &say(" could match "),
                    ]);
                    for (index, name) in matches.iter().enumerate() {
                        if index > 0 {
                            message.extend(say(", "));
                        }
                        message.extend(say(name));
                    }
                    return cli_error(TOP_USAGE, "skill_chains.py", &message);
                }
            }
            continue;
        }
        let word_text = pytext::decode(word);
        match COMMANDS.iter().find(|name| points(name) == word_text) {
            Some(name) => {
                cmd = Some(name);
                rest = &arguments[at..];
            }
            None => {
                let message = join(&[
                    &say("argument cmd: invalid choice: "),
                    &quoted(&word_text),
                    &say(" (choose from check, resolve, run)"),
                ]);
                return cli_error(TOP_USAGE, "skill_chains.py", &message);
            }
        }
        break;
    }
    let mut parsed = Parsed {
        repo: None,
        subcommand: None,
        point: None,
        goal: None,
        phase: None,
        extras: Vec::new(),
    };
    if let Some(cmd) = cmd {
        match parse_sub(cmd, rest) {
            Ok(found) => parsed = found,
            Err(code) => return code,
        }
    }
    extras.extend(parsed.extras.iter().cloned());
    if !extras.is_empty() {
        let mut message = say("unrecognized arguments: ");
        for (index, extra) in extras.iter().enumerate() {
            if index > 0 {
                message.push(u32::from(' '));
            }
            message.extend(extra.iter().copied());
        }
        return cli_error(TOP_USAGE, "skill_chains.py", &message);
    }
    if self_test_flag {
        return self_test();
    }
    let Some(cmd) = cmd else {
        warn_line(TOP_USAGE);
        return ExitCode::from(EXIT_USAGE);
    };
    let repo = repo_path(parsed.repo.as_deref());
    if cmd == "check" {
        let findings = check(&repo);
        for finding in &findings {
            print_text(finding);
        }
        if findings.is_empty() {
            print_line("skill chains: ok");
            return ExitCode::from(EXIT_OK);
        }
        print_line(&format!("skill chains: {} finding(s)", findings.len()));
        return ExitCode::from(EXIT_FINDINGS);
    }
    if let Some(point) = &parsed.point
        && !INVOCATION_POINTS.contains(&show(point).as_str())
    {
        warn_line(&format!(
            "error: --point must be one of {}",
            INVOCATION_POINTS.join(", ")
        ));
        return ExitCode::from(EXIT_USAGE);
    }
    let subcommand = parsed.subcommand.unwrap_or_default();
    if cmd == "resolve" {
        return match resolve(&repo, &subcommand, parsed.point.as_deref()) {
            Ok(out) => {
                print_json(&out);
                ExitCode::from(EXIT_OK)
            }
            Err(error) => {
                warn_text(&join(&[&say("error: "), &error]));
                ExitCode::from(EXIT_FINDINGS)
            }
        };
    }
    if let Some(phase) = &parsed.phase
        && *phase < Int::from(1)
    {
        warn_line("error: --phase must be a positive integer");
        return ExitCode::from(EXIT_USAGE);
    }
    let (code, out) = match run_chain(
        &repo,
        &subcommand,
        parsed.goal.as_deref(),
        parsed.phase.as_ref(),
        parsed.point.as_deref(),
    ) {
        Ok(done) => done,
        Err(error) => {
            warn_text(&join(&[&say("error: "), &error]));
            return ExitCode::from(EXIT_FINDINGS);
        }
    };
    print_json(&out);
    let entries = list(get(&out, "entries"));
    if code == EXIT_OK && !entries.is_empty() {
        let names: Vec<String> = entries
            .iter()
            .map(|entry| match get(entry, "id") {
                Some(Loaded::Str(id)) => show(id),
                Some(other) => show(&py_str(other)),
                None => "?".to_owned(),
            })
            .collect();
        warn_line(&format!(
            "skill_chains: {} -> {}",
            show(&subcommand),
            names.join(", ")
        ));
    } else if code != EXIT_OK {
        let status =
            get(&out, "status").map_or_else(|| "None".to_owned(), |value| show(&py_str(value)));
        let error = get(&out, "error").map_or_else(String::new, |value| show(&py_str(value)));
        warn_line(&format!("error: {status}: {error}"));
    }
    ExitCode::from(code)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn made(name: &str) -> PathBuf {
        let dir =
            std::env::temp_dir().join(format!("gsd-skill-chains-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn frontmatter_reads_quoted_and_plain_values() {
        let fm = frontmatter(&points(
            "---\nname: 'tdd'\ndescription: \"Use when: testing\"\nname: other\n---\nbody\n",
        ));
        assert_eq!(fm.get(&points("name")), Some(&points("tdd")));
        assert_eq!(
            fm.get(&points("description")),
            Some(&points("Use when: testing"))
        );
        assert!(frontmatter(&points("no fence\n")).is_empty());
    }

    #[test]
    fn first_heading_needs_a_space_and_at_most_six_hashes() {
        assert_eq!(
            first_heading(&points("text\n##  Title  \n")),
            points("Title")
        );
        assert_eq!(first_heading(&points("#nope\n")), Vec::<u32>::new());
        assert_eq!(
            first_heading(&points("####### too many\n")),
            Vec::<u32>::new()
        );
    }

    #[test]
    fn render_tool_refs_lists_cursor_skills() {
        let root = made("render");
        write_file(
            &files::join(
                &files::join(&files::join(&root, b"plugins"), b"skills"),
                b"SKILL.md",
            ),
            b"",
        );
        let deep = files::join(&files::join(&root, b"gsd-core"), b"skills");
        write_file(
            &files::join(&files::join(&deep, b"helper"), b"SKILL.md"),
            b"---\nname: helper\ndescription: Helps  out\n---\nbody\n",
        );
        let tool = pyjson::loads(&points(r#"{"skills": ["helper", "gone"]}"#)).unwrap();
        assert_eq!(
            render_tool_refs(&root, &tool),
            "## Cross-referenced skills\n\nCross-referenced by this subcommand; read each skill in full when the step applies.\n\n- helper: gsd-core/skills/helper/SKILL.md - Helps out\n- gone\n"
        );
        let empty = pyjson::loads(&points(r#"{"skills": []}"#)).unwrap();
        assert_eq!(render_tool_refs(&root, &empty), "");
        let _ = fs::remove_dir_all(&root);
    }
}
