//! Run records under `<repo>/.gsd/`, and the three operations on them: `transition`, `resume` and
//! `status`, with runner.py's messages and exit codes. Dispatch stays in Python.

use std::ffi::OsStr;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Write};
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::{FileExt, OpenOptionsExt};
use std::path::{Component, Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

use serde_json::{Map, Value, json};

use crate::kernel::{self, Evidence, Facts, State};
use crate::pyfmt;
use crate::redact;

pub const STATE_ROOT: &str = ".gsd";
const ACTIVE_CLAIM_NAME: &str = "active.json";

/// A refusal (exit 3) or a usage or record error (exit 2), as runner.py tells them apart.
#[derive(Debug)]
pub enum Error {
    Refused(String),
    Usage(String),
}

impl From<io::Error> for Error {
    fn from(error: io::Error) -> Self {
        Error::Usage(error.to_string())
    }
}

pub type Result<T> = std::result::Result<T, Error>;

/// The Core repository a run belongs to, with the tool registry that judges its verdicts.
pub struct Store {
    repo: PathBuf,
    tools: Vec<Value>,
}

impl Store {
    pub fn open(repo: &Path, registry: &Path) -> Result<Store> {
        let text = fs::read_to_string(registry).map_err(|e| {
            Error::Usage(format!("registry unreadable: {}: {e}", registry.display()))
        })?;
        let data: Value = serde_json::from_str(&text).map_err(|e| {
            Error::Usage(format!(
                "registry is not valid JSON: {}: {e}",
                registry.display()
            ))
        })?;
        let tools = data["tools"].as_array().cloned().ok_or_else(|| {
            Error::Usage(format!(
                "registry failed validation: {} has no tools",
                registry.display()
            ))
        })?;
        Ok(Store {
            repo: resolve(repo)?,
            tools,
        })
    }

    /// Resolves `path` under the repository and refuses anything outside `<repo>/.gsd/`.
    fn state_path(&self, path: &Path) -> Result<PathBuf> {
        let root = resolve(&self.repo.join(STATE_ROOT))?;
        let resolved = resolve(&self.repo.join(path))?;
        if resolved.starts_with(&root) {
            return Ok(resolved);
        }
        Err(Error::Refused(format!(
            "state write refused: {} resolves outside {STATE_ROOT}/ (run state is Core-owned under .gsd/ only; \
             .planning/ is written by GSD-Core's own writers)",
            path.display()
        )))
    }

    fn find(&self, run_id: &str) -> Result<(Map<String, Value>, PathBuf)> {
        let base = self.state_path(Path::new(STATE_ROOT))?;
        let file = format!("{run_id}.json");
        let mut matches = Vec::new();
        if let Ok(tools) = fs::read_dir(&base) {
            for tool in tools {
                let candidate = tool?.path().join("runs").join(&file);
                if candidate.is_file() {
                    matches.push(candidate);
                }
            }
        }
        matches.sort();
        match matches.as_slice() {
            [] => Err(Error::Usage(format!(
                "no run record for {} under {STATE_ROOT}/",
                pyfmt::repr_str(run_id)
            ))),
            [path] => {
                let text = fs::read_to_string(path)?;
                let record = serde_json::from_str::<Value>(&text).map_err(|e| {
                    Error::Usage(format!("run record {} is corrupt: {e}", path.display()))
                })?;
                let Value::Object(map) = record else {
                    return Err(Self::corrupt(path, "not an object"));
                };
                if field_str(&map, "status").and_then(State::parse).is_none() {
                    return Err(Self::corrupt(path, "no known status"));
                }
                if !map
                    .get("transitions")
                    .and_then(Value::as_array)
                    .is_some_and(|t| t.iter().all(Value::is_object))
                {
                    return Err(Self::corrupt(path, "no transitions"));
                }
                for key in ["tool", "run_id"] {
                    if field_str(&map, key).is_none() {
                        return Err(Self::corrupt(path, &format!("no {key}")));
                    }
                }
                // `persist` writes where the record says it lives: one naming another file
                // would be copied there while this file kept its old state.
                let directory = path
                    .parent()
                    .and_then(Path::parent)
                    .and_then(Path::file_name);
                if field_str(&map, "run_id") != Some(run_id)
                    || field_str(&map, "tool").map(OsStr::new) != directory
                {
                    return Err(Self::corrupt(
                        path,
                        "run_id or tool does not match its path",
                    ));
                }
                Ok((map, path.clone()))
            }
            many => Err(Error::Usage(format!(
                "run id {} is ambiguous: {} records",
                pyfmt::repr_str(run_id),
                many.len()
            ))),
        }
    }

    fn corrupt(path: &Path, what: &str) -> Error {
        Error::Usage(format!("run record {} is corrupt: {what}", path.display()))
    }

    fn persist(&self, record: &Map<String, Value>, path: &Path) -> Result<()> {
        let tool = field_str(record, "tool").ok_or_else(|| Self::corrupt(path, "no tool"))?;
        let run_id = field_str(record, "run_id").ok_or_else(|| Self::corrupt(path, "no run_id"))?;
        let target = self.state_path(
            &Path::new(STATE_ROOT)
                .join(tool)
                .join("runs")
                .join(format!("{run_id}.json")),
        )?;
        atomic_write(
            &target,
            &(pyfmt::dumps(&Value::Object(record.clone())) + "\n"),
        )
    }

    /// Releases the tool's active claim if this run holds it. Best effort, as in runner.py.
    fn release_claim(&self, tool: &str, run_id: &str) {
        let Ok(path) = self.state_path(&Path::new(STATE_ROOT).join(tool).join(ACTIVE_CLAIM_NAME))
        else {
            return;
        };
        let release = || -> io::Result<()> {
            let mut file = OpenOptions::new().read(true).write(true).open(&path)?;
            file.lock()?;
            let mut text = String::new();
            file.read_to_string(&mut text)?;
            let claim: Value = serde_json::from_str(&text)?;
            if claim["run_id"].as_str() == Some(run_id) {
                let released =
                    pyfmt::dumps(&json!({"run_id": null, "tool": tool, "status": "terminal"}))
                        + "\n";
                file.write_all_at(released.as_bytes(), 0)?;
                file.set_len(released.len() as u64)?;
                file.sync_all()?;
            }
            Ok(())
        };
        let _ = release();
    }

    /// Moves a run to `to`, persisting the record. Returns the exit code and the payload.
    ///
    /// The record's lock (shared with runner.py) is held from re-read to claim release.
    pub fn transition(
        &self,
        run_id: &OsStr,
        to: &OsStr,
        verdict: Option<Value>,
        note: &str,
    ) -> Result<(u8, Value)> {
        let run_id = checked_run_id(run_id)?;
        let (_, path) = self.find(run_id)?;
        let _lock = lock_record(&path)?;
        let (mut record, path) = self.find(run_id)?;
        let current = field_str(&record, "status")
            .and_then(State::parse)
            .ok_or_else(|| Self::corrupt(&path, "no known status"))?;
        let target = to.to_str().and_then(State::parse).ok_or_else(|| {
            let states = State::ALL.map(State::name).join(", ");
            Error::Usage(format!(
                "unknown state {}; states: {states}",
                pyfmt::repr_bytes(to.as_bytes())
            ))
        })?;
        let to = target.name();
        let tool_name = field_str(&record, "tool")
            .ok_or_else(|| Self::corrupt(&path, "no tool"))?
            .to_string();
        let tool = self
            .tools
            .iter()
            .find(|t| t["name"].as_str() == Some(&tool_name));
        let facts = match (target, verdict.as_ref()) {
            (State::Done, Some(verdict)) => self.facts(&tool_name, verdict),
            _ => Facts::default(),
        };
        if !kernel::decide(current, target, &facts) {
            if !current.allows(target) {
                let allowed = match current.next() {
                    [] => "terminal".to_string(),
                    next => next.iter().map(|s| s.name()).collect::<Vec<_>>().join(", "),
                };
                return Err(Error::Refused(format!(
                    "transition {} -> {to} is not allowed (from {}: {allowed})",
                    current.name(),
                    current.name()
                )));
            }
            let tool = tool.ok_or_else(|| Self::corrupt(&path, "unknown tool"))?;
            let errors = self.verdict_errors(tool, verdict.as_ref());
            return Err(Error::Refused(format!(
                "completion refused: {}",
                errors.join("; ")
            )));
        }
        if target == State::Done {
            let verdict = verdict.unwrap_or(Value::Null);
            record.insert("verdict".into(), scrub_verdict(verdict));
        }
        record.insert("status".into(), Value::String(target.name().into()));
        let note = if note.is_empty() {
            format!("{} -> {to}", current.name())
        } else {
            redact::scrub(note)
        };
        let transitions = record
            .get_mut("transitions")
            .and_then(Value::as_array_mut)
            .ok_or_else(|| Self::corrupt(&path, "no transitions"))?;
        let entry = json!({"seq": transitions.len() + 1, "from": current.name(), "to": to, "at": now(), "note": note});
        transitions.push(entry);
        let count = transitions.len();
        self.persist(&record, &path)?;
        if target.terminal() {
            self.release_claim(&tool_name, field_str(&record, "run_id").unwrap_or(run_id));
        }
        let payload =
            json!({"run_id": run_id, "tool": tool_name, "status": to, "transitions": count});
        Ok((target.exit_code(), payload))
    }

    /// What state a run stopped in and what is owed (`resume` and `status`).
    pub fn resume(&self, run_id: &OsStr) -> Result<Value> {
        let run_id = checked_run_id(run_id)?;
        let (record, path) = self.find(run_id)?;
        let status = field_str(&record, "status")
            .and_then(State::parse)
            .ok_or_else(|| Self::corrupt(&path, "no known status"))?;
        let transitions = record
            .get("transitions")
            .and_then(Value::as_array)
            .ok_or_else(|| Self::corrupt(&path, "no transitions"))?;
        let owed = match status {
            State::Selected => {
                "dispatch was recorded but the run never started; start it (selected -> running) or mark it failed"
            }
            State::Running => {
                "work was in progress when the record stopped; verify the work's real state before transitioning to verifying"
            }
            State::Verifying => {
                "verification was in progress; re-run the tool's declared leg and submit its verdict"
            }
            State::ParkedHitl => {
                "a human decision is owed (see the selection rationale) before the run can proceed"
            }
            State::Done => "nothing; the run completed with a recorded verdict",
            State::Blocked => "nothing automatic; the blocking reason is in the transition notes",
            State::Failed => "nothing; the run failed and the record is its report",
        };
        Ok(json!({
            "run_id": run_id,
            "tool": record.get("tool").cloned().unwrap_or(Value::Null),
            "status": status.name(),
            "terminal": status.terminal(),
            "interrupted": !status.terminal(),
            "last_transition": transitions.last().cloned().unwrap_or(Value::Null),
            "transitions_recorded": transitions.len(),
            "verdict_recorded": record.get("verdict").is_some_and(|v| !v.is_null()),
            "owed": owed,
            "next_allowed": status.next().iter().map(|s| s.name()).collect::<Vec<_>>(),
            "record_path": path.display().to_string(),
        }))
    }

    fn legs(tool: &Value) -> Vec<Value> {
        let verification = &tool["verification"];
        let list = |key: &str| verification[key].as_array().cloned().unwrap_or_default();
        let mut legs = list("playbooks");
        legs.extend(list("artefacts"));
        if truthy(&verification["ww_task"]) {
            legs.push(verification["ww_task"].clone());
        }
        legs
    }

    fn evidence(&self, evidence: &Value) -> Evidence {
        let Some(map) = evidence.as_object() else {
            return Evidence::Invalid;
        };
        match (map.contains_key("command"), map.get("artefact")) {
            (true, None) if exit_code_is_zero(map.get("exit_code")) => Evidence::CommandPassed,
            (true, None) => Evidence::CommandFailed,
            (false, Some(artefact)) if self.artefact_exists(artefact) => Evidence::ArtefactPresent,
            (false, Some(_)) => Evidence::ArtefactMissing,
            _ => Evidence::Invalid,
        }
    }

    /// An artefact is evidence only if it names something inside the repository.
    fn artefact_exists(&self, artefact: &Value) -> bool {
        let Some(path) = artefact.as_str() else {
            return false;
        };
        // Like pathlib, drop trailing `/` and `.` components, which stat() would refuse.
        let joined = self
            .repo
            .join(Path::new(path).components().collect::<PathBuf>());
        joined.exists()
            && resolve(&joined).is_ok_and(|p| p != self.repo && p.starts_with(&self.repo))
    }

    /// The facts the kernel judges, read from a verdict.
    pub fn facts(&self, tool_name: &str, verdict: &Value) -> Facts {
        let tool = self
            .tools
            .iter()
            .find(|t| t["name"].as_str() == Some(tool_name));
        let checks = verdict["checks"].as_array().map(|checks| {
            checks
                .iter()
                .map(|check| (truthy(&check["name"]), self.evidence(&check["evidence"])))
                .collect()
        });
        Facts {
            declared: tool.is_some_and(|t| Self::legs(t).contains(&verdict["leg"])),
            passed: verdict["result"] == "pass",
            checks: checks.unwrap_or_default(),
        }
    }

    /// Why a verdict does not complete a run, worded as `runner.validate_verdict` words it.
    fn verdict_errors(&self, tool: &Value, verdict: Option<&Value>) -> Vec<String> {
        let Some(verdict) = verdict.filter(|v| v.is_object()) else {
            return vec![
                "verdict must be a JSON object produced by the tool's verification leg".into(),
            ];
        };
        let mut errors = Vec::new();
        let legs = Self::legs(tool);
        let get = |key: &str| verdict.get(key).cloned().unwrap_or(Value::Null);
        let leg = get("leg");
        if !legs.contains(&leg) {
            let declared = if legs.is_empty() {
                "none".into()
            } else {
                pyfmt::repr(&Value::Array(legs))
            };
            errors.push(format!(
                "verdict leg {} is not a leg this tool declares (declared: {declared}); a run may only be \
                 completed by its own workbook/artefact leg",
                pyfmt::repr(&leg)
            ));
        }
        if get("result") != "pass" {
            errors.push(format!(
                "verdict result must be 'pass' (got {})",
                pyfmt::repr(&get("result"))
            ));
        }
        let checks = verdict["checks"].as_array().filter(|c| !c.is_empty());
        if checks.is_none() {
            errors.push("verdict must carry at least one check".into());
        }
        for (i, check) in checks.into_iter().flatten().enumerate() {
            if !check.is_object() || !truthy(&check["name"]) {
                errors.push(format!("check {i}: missing name"));
                continue;
            }
            let name = pyfmt::repr(&check["name"]);
            let evidence = &check["evidence"];
            if !evidence.is_object() {
                errors.push(format!("check {name}: no evidence object"));
                continue;
            }
            match self.evidence(evidence) {
                Evidence::Invalid => errors.push(format!(
                    "check {name}: evidence must be exactly one of {{command, exit_code}} or {{artefact}}"
                )),
                Evidence::CommandFailed => errors.push(format!(
                    "check {name}: command evidence exit_code must be 0 (got {})",
                    pyfmt::repr(evidence.get("exit_code").unwrap_or(&Value::Null))
                )),
                Evidence::ArtefactMissing => errors.push(format!(
                    "check {name}: artefact evidence {} does not exist under the repo",
                    pyfmt::repr(&evidence["artefact"])
                )),
                Evidence::CommandPassed | Evidence::ArtefactPresent => {}
            }
        }
        errors
    }
}

/// `redact::scrub_value` for a validated verdict, leaving artefact paths unredacted so they still
/// resolve.
fn scrub_verdict(mut verdict: Value) -> Value {
    fn checks(verdict: &mut Value) -> impl Iterator<Item = &mut Value> {
        let checks = verdict.get_mut("checks").and_then(Value::as_array_mut);
        checks.into_iter().flatten()
    }
    let paths: Vec<_> = checks(&mut verdict)
        .map(|check| check.pointer_mut("/evidence/artefact").map(Value::take))
        .collect();
    let mut verdict = redact::scrub_value(verdict);
    for (check, path) in checks(&mut verdict).zip(paths) {
        if let (Some(slot), Some(path)) = (check.pointer_mut("/evidence/artefact"), path) {
            *slot = path;
        }
    }
    verdict
}

/// `[A-Za-z0-9][A-Za-z0-9._-]*`: a run id names one file, never a path or a pattern.
fn checked_run_id(run_id: &OsStr) -> Result<&str> {
    run_id
        .to_str()
        .filter(|id| {
            id.starts_with(|c: char| c.is_ascii_alphanumeric())
                && id
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'.' | b'_' | b'-'))
        })
        .ok_or_else(|| {
            Error::Usage(format!(
                "invalid run id {}",
                pyfmt::repr_bytes(run_id.as_bytes())
            ))
        })
}

/// An exclusive flock on the record's `<run_id>.lock` sidecar, held until the file is dropped.
/// `with_extension` swaps only the trailing `.json`, so dotted ids never share a lock.
fn lock_record(record: &Path) -> Result<File> {
    let path = record.with_extension("lock");
    // As `fsio.locked`: a symlink is refused by the open itself, so no check can race it.
    let file = OpenOptions::new()
        .append(true)
        .create(true)
        .mode(0o644)
        .custom_flags(libc::O_NOFOLLOW)
        .open(&path)
        .map_err(|error| open_error(&path, error))?;
    file.lock()?;
    Ok(file)
}

/// A failed open, worded as Python words the `OSError`.
fn open_error(path: &Path, error: io::Error) -> Error {
    let Some(code) = error.raw_os_error() else {
        return error.into();
    };
    let text = error.to_string();
    let reason = text
        .strip_suffix(&format!(" (os error {code})"))
        .unwrap_or(&text);
    Error::Usage(format!(
        "[Errno {code}] {reason}: {}",
        pyfmt::repr_str(&path.display().to_string())
    ))
}

fn field_str<'a>(record: &'a Map<String, Value>, key: &str) -> Option<&'a str> {
    record.get(key).and_then(Value::as_str)
}

/// The integer 0: `false` and `0.0` are not an exit status.
fn exit_code_is_zero(value: Option<&Value>) -> bool {
    value.and_then(Value::as_i64) == Some(0) && value.is_some_and(Value::is_number)
}

/// Python truthiness of a JSON value.
fn truthy(value: &Value) -> bool {
    match value {
        Value::Null => false,
        Value::Bool(b) => *b,
        Value::Number(n) => n.as_f64() != Some(0.0),
        Value::String(s) => !s.is_empty(),
        Value::Array(a) => !a.is_empty(),
        Value::Object(o) => !o.is_empty(),
    }
}

/// `Path.resolve()`: symlinks resolved as far as the path exists, `.` and `..` removed after that.
fn resolve(path: &Path) -> io::Result<PathBuf> {
    let absolute = std::path::absolute(path)?;
    let mut resolved = PathBuf::from("/");
    for part in absolute.components() {
        match part {
            Component::RootDir | Component::Prefix(_) | Component::CurDir => {}
            Component::ParentDir => {
                resolved.pop();
            }
            Component::Normal(name) => {
                resolved.push(name);
                match fs::canonicalize(&resolved) {
                    Ok(real) => resolved = real,
                    Err(e) if e.kind() == io::ErrorKind::NotFound => {}
                    Err(e) => return Err(e),
                }
            }
        }
    }
    Ok(resolved)
}

/// A temporary file beside the target, synced, then renamed over it, so a reader never sees half.
fn atomic_write(path: &Path, text: &str) -> Result<()> {
    let parent = path.parent().unwrap_or(Path::new("."));
    fs::create_dir_all(parent)?;
    let temporary = parent.join(format!("tmp{}-{}.tmp", std::process::id(), nanos()));
    let written = (|| -> io::Result<()> {
        let mut file: File = OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(&temporary)?;
        file.write_all(text.as_bytes())?;
        file.sync_all()?;
        fs::rename(&temporary, path)
    })();
    if written.is_err() {
        let _ = fs::remove_file(&temporary);
    }
    Ok(written?)
}

fn nanos() -> u128 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or_default()
}

/// The time now as `%Y-%m-%dT%H:%M:%SZ`.
fn now() -> String {
    let seconds = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or_default();
    let (year, month, day) = civil_from_days((seconds / 86_400) as i64);
    let time = seconds % 86_400;
    format!(
        "{year:04}-{month:02}-{day:02}T{:02}:{:02}:{:02}Z",
        time / 3600,
        time / 60 % 60,
        time % 60
    )
}

/// The Gregorian date `days` after 1970-01-01 (Howard Hinnant's algorithm).
fn civil_from_days(days: i64) -> (i64, u32, u32) {
    let z = days + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z.rem_euclid(146_097);
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let day = (doy - (153 * mp + 2) / 5 + 1) as u32;
    let month = if mp < 10 { mp + 3 } else { mp - 9 } as u32;
    (yoe + era * 400 + i64::from(month <= 2), month, day)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn dates_are_gregorian() {
        assert_eq!(civil_from_days(0), (1970, 1, 1));
        assert_eq!(civil_from_days(19_782), (2024, 2, 29));
        assert_eq!(civil_from_days(20_446), (2025, 12, 24));
    }
}
