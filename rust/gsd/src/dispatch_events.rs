//! `dispatch-events`, ported from `omp-plugin/scripts/dispatch_events.py`: the versioned,
//! failure-isolated event log for /gsd-poteto fan-out dispatch. Events are appended to
//! `.gsd/_events/<run_id>.jsonl` under an exclusive `flock`, with the same validation, scrubbing
//! and envelope bytes as the script, and a run's events fold into the same reducer model.
//! [`emit`] and [`Emitter`] keep the script's library surface for the fan-out port that follows.

use std::collections::{BTreeMap, BTreeSet};
use std::ffi::OsString;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Write};
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::os::unix::fs::{DirBuilderExt, FileExt, MetadataExt, OpenOptionsExt};
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::sync::LazyLock;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use regex::Regex;

use crate::args;
use crate::files;
use crate::pyint::Int;
use crate::pyjson::{self, Loaded};
use crate::pytext;

/// A string as Python holds it.
type Text = Vec<u32>;

/// One JSON object as Python holds it.
type Object = BTreeMap<Text, Loaded>;

const SCHEMA_VERSION: i64 = 1;
const EVENT_TYPES: [&str; 7] = [
    "run.started",
    "unit.bound",
    "unit.parked",
    "unit.started",
    "unit.succeeded",
    "unit.failed",
    "run.finished",
];
const MAX_LINE_BYTES: usize = 16384;
const MAX_LOG_BYTES: u64 = 4 * 1024 * 1024;
const TAIL_BYTES: u64 = 64 * 1024;
const LOCK_TIMEOUT_S: f64 = 5.0;
const MAX_PROBLEMS: usize = 20;
const SUMMARY_MAX: usize = 200;
const WORKBOOK_MAX: usize = 200;
const MAX_WORKBOOKS: usize = 20;
const MAX_SEQ: u64 = 1 << 53;
const MAX_COUNT: u64 = 1_000_000_000;
const PRESCRUB_CAP: usize = 20000;
const REDACTED: &str = "[REDACTED]";

fn points(text: &str) -> Text {
    text.chars().map(u32::from).collect()
}

fn text_of(text: &[u32]) -> String {
    text.iter()
        .filter_map(|&point| char::from_u32(point))
        .collect()
}

fn string(text: &str) -> Loaded {
    Loaded::Str(points(text))
}

fn int(value: i64) -> Loaded {
    Loaded::Int(value.to_string())
}

fn get<'a>(object: &'a Object, key: &str) -> Option<&'a Loaded> {
    object.get(&points(key))
}

fn get_str(object: &Object, key: &str) -> Option<Text> {
    match get(object, key) {
        Some(Loaded::Str(text)) => Some(text.clone()),
        _ => None,
    }
}

/// Whether the value is a Python `int` (never a `bool`), and its digits when it is.
fn int_digits(value: Option<&Loaded>) -> Option<&str> {
    match value {
        Some(Loaded::Int(digits)) => Some(digits),
        _ => None,
    }
}

/// The value of a JSON integer that fits the emitter's range, as `1 <= seq <= 2**53` asks.
fn seq_value(value: Option<&Loaded>) -> Option<u64> {
    let digits = int_digits(value)?;
    if digits.starts_with('-') || digits.len() > 16 {
        return None;
    }
    digits
        .parse::<u64>()
        .ok()
        .filter(|&seq| (1..=MAX_SEQ).contains(&seq))
}

// ---------------------------------------------------------------------------
// Validation and sanitising helpers
// ---------------------------------------------------------------------------

static RUN_ID_RE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,80}$").expect("fixed pattern"));
static UNIT_ID_RE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"^[a-z0-9][a-z0-9_\-]{0,40}$").expect("fixed pattern"));
static CODE_RE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"^[a-z0-9][a-z0-9_.\-]{0,40}$").expect("fixed pattern"));
static RECORD_ID_RE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,120}$").expect("fixed pattern"));

/// The text as the `regex` crate can search it: one `char` per code point, a surrogate standing
/// in as U+FFFD, which no pattern here can tell from a surrogate.
fn shadow(text: &[u32]) -> String {
    text.iter()
        .map(|&point| char::from_u32(point).unwrap_or(char::REPLACEMENT_CHARACTER))
        .collect()
}

fn fullmatch(pattern: &Regex, text: &[u32]) -> bool {
    pattern.is_match(&shadow(text))
}

fn is_run_id(value: &[u32]) -> bool {
    fullmatch(&RUN_ID_RE, value)
}

/// Whether the code point is a Unicode format character (category Cf), as Python 3.14's
/// `unicodedata` reports.
fn is_format(point: u32) -> bool {
    const RANGES: [(u32, u32); 22] = [
        (0x00AD, 0x00AD),
        (0x0600, 0x0605),
        (0x061C, 0x061C),
        (0x06DD, 0x06DD),
        (0x070F, 0x070F),
        (0x0890, 0x0891),
        (0x08E2, 0x08E2),
        (0x180E, 0x180E),
        (0x200B, 0x200F),
        (0x202A, 0x202E),
        (0x2060, 0x2064),
        (0x2066, 0x206F),
        (0xFEFF, 0xFEFF),
        (0xFFF9, 0xFFFB),
        (0x110BD, 0x110BD),
        (0x110CD, 0x110CD),
        (0x13430, 0x13438),
        (0x1BCA0, 0x1BCA3),
        (0x1D173, 0x1D17A),
        (0xE0001, 0xE0001),
        (0xE0020, 0xE007F),
        (0x061D, 0x061D),
    ];
    RANGES
        .iter()
        .any(|&(low, high)| (low..=high).contains(&point))
}

fn neutralise(text: &[u32]) -> Text {
    let mut out: Text = text
        .iter()
        .map(|&point| {
            if (0x00..=0x1F).contains(&point) || (0x7F..=0x9F).contains(&point) {
                u32::from('?')
            } else {
                point
            }
        })
        .collect();
    if out.iter().all(|&point| point < 0x80) {
        return out;
    }
    for point in &mut out {
        if is_format(*point) {
            *point = u32::from('?');
        }
    }
    out
}

/// Which characters may not stand before a match, for the patterns Python guards with a
/// look-behind (which the `regex` crate lacks).
#[derive(Clone, Copy, PartialEq, Eq)]
enum Behind {
    None,
    Alphanumeric,
    AlphanumericDashUnderscore,
    UpperDigit,
    AlphanumericDash,
}

impl Behind {
    fn rejects(self, before: Option<char>) -> bool {
        let Some(c) = before else { return false };
        match self {
            Behind::None => false,
            Behind::Alphanumeric => c.is_ascii_alphanumeric(),
            Behind::AlphanumericDashUnderscore => c.is_ascii_alphanumeric() || c == '_' || c == '-',
            Behind::UpperDigit => c.is_ascii_uppercase() || c.is_ascii_digit(),
            Behind::AlphanumericDash => c.is_ascii_alphanumeric() || c == '-',
        }
    }
}

struct Secret {
    pattern: Regex,
    behind: Behind,
    /// The capture group to replace, for the URL userinfo rules whose match Python frames with
    /// a look-behind and a look-ahead; 0 replaces the whole match.
    group: usize,
}

/// The `_SECRETS` table: the shared `core_contract` shapes except its bearer rule, then this
/// log's stricter local rules, in the script's order.
static SECRETS: LazyLock<Vec<Secret>> = LazyLock::new(|| {
    let secret = |pattern: &str, behind: Behind| Secret {
        pattern: Regex::new(pattern).expect("the patterns are fixed and tested"),
        behind,
        group: 0,
    };
    let grouped = |pattern: &str| Secret {
        pattern: Regex::new(pattern).expect("the patterns are fixed and tested"),
        behind: Behind::None,
        group: 1,
    };
    let space = pytext::space!();
    let not_space = r"[^\s\x1c-\x1f]";
    vec![
        secret(r"gh[pousr]_[A-Za-z0-9_]{20,}", Behind::Alphanumeric),
        secret(r"github_pat_[A-Za-z0-9_]{20,}", Behind::Alphanumeric),
        secret(
            r"sk-[A-Za-z0-9_\-]{16,}",
            Behind::AlphanumericDashUnderscore,
        ),
        secret(r"(?:AKIA|ASIA)[A-Z0-9]{16}", Behind::UpperDigit),
        secret(r"xox[a-z]-[A-Za-z0-9\-]{10,}", Behind::AlphanumericDash),
        secret(
            concat!(
                r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----",
                r"|-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----[\s\S]*"
            ),
            Behind::None,
        ),
        secret(
            r"eyJ[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]{3,}(?:\.[A-Za-z0-9_\-]*)+",
            Behind::None,
        ),
        secret(r"sk-[A-Za-z0-9_\-]{16,}", Behind::None),
        secret(r"gh[pousr]_[A-Za-z0-9]{20,}", Behind::None),
        secret(r"github_pat_[A-Za-z0-9_]{20,}", Behind::None),
        secret(r"xox[abprs]-[A-Za-z0-9\-]{10,}", Behind::None),
        secret(r"AKIA[0-9A-Z]{16}", Behind::None),
        secret(
            &format!(r#"(?i)bearer{space}+(?:\"[^\"]*\"?|'[^']*'?|{not_space}+)"#),
            Behind::None,
        ),
        secret(
            &format!(
                r#"(?i)authorization[A-Za-z0-9_\-]*[\"']?{space}*[=:]{space}*(?:\"[^\"]*\"|'[^']*'|(?:[A-Za-z][A-Za-z0-9_\-]*{space}+)?{not_space}+)"#
            ),
            Behind::None,
        ),
        secret(
            &format!(
                r#"(?i)(?:token|secret|password|passwd|api[_-]?key|authorization)[A-Za-z0-9_\-]*[\"']?{space}*[=:]{space}*(?:\"[^\"]*\"|'[^']*'|{not_space}+)"#
            ),
            Behind::None,
        ),
        grouped(r"://([^/\s\x1c-\x1f:@]+:[^/\s\x1c-\x1f@]+)@"),
        grouped(r"://([A-Za-z0-9_\-]{20,})@"),
    ]
});

/// Every match of one secret pattern replaced by `[REDACTED]`, as `re.sub` walks the text: a
/// match the look-behind turns down is tried again from the next character.
fn substitute(text: &[u32], secret: &Secret) -> Text {
    let shown = shadow(text);
    let marker = points(REDACTED);
    let mut out: Text = Vec::with_capacity(text.len());
    let (mut copied, mut from) = (0usize, 0usize);
    while let Some(found) = secret.pattern.captures_at(&shown, from) {
        let whole = found.get(0).map_or(0..0, |m| m.range());
        let part = found.get(secret.group).map_or(0..0, |m| m.range());
        let index = |byte: usize| shown[..byte].chars().count();
        let before = shown[..whole.start].chars().next_back();
        if secret.behind.rejects(before) {
            from = whole.start
                + shown[whole.start..]
                    .chars()
                    .next()
                    .map_or(1, char::len_utf8);
            continue;
        }
        out.extend_from_slice(&text[copied..index(part.start)]);
        out.extend_from_slice(&marker);
        copied = index(part.end);
        from = part.end;
    }
    out.extend_from_slice(&text[copied..]);
    out
}

fn scrub(text: &[u32]) -> Text {
    SECRETS
        .iter()
        .fold(text.to_vec(), |text, secret| substitute(&text, secret))
}

/// Neutralise control characters, scrub secrets, clip to `limit`.
fn clean_text(text: &[u32], limit: usize) -> Text {
    let capped = &text[..text.len().min(PRESCRUB_CAP)];
    let scrubbed = scrub(&neutralise(capped));
    scrubbed[..scrubbed.len().min(limit)].to_vec()
}

/// The forms of the repo path that an error summary may carry: as given made absolute, and
/// fully resolved, longest first.
fn repo_variants(repo: &Path) -> Vec<Text> {
    let bytes = repo.as_os_str().as_bytes();
    let absolute = if bytes.first() == Some(&b'/') {
        files::normpath(bytes)
    } else {
        let cwd = std::env::current_dir().unwrap_or_else(|_| PathBuf::from("/"));
        let mut joined = cwd.as_os_str().as_bytes().to_vec();
        joined.push(b'/');
        joined.extend_from_slice(bytes);
        files::normpath(&joined)
    };
    let resolved = files::resolve(repo).unwrap_or_else(|path| path);
    let mut variants: Vec<Text> = Vec::new();
    for candidate in [absolute, resolved.as_os_str().as_bytes().to_vec()] {
        let mut text = pytext::decode(&candidate);
        while matches!(text.last(), Some(0x2F | 0x5C)) {
            text.pop();
        }
        if text.len() > 1 && !variants.contains(&text) {
            variants.push(text);
        }
    }
    variants.sort_by_key(|variant| std::cmp::Reverse(variant.len()));
    variants
}

fn replace_all(text: &[u32], needle: &[u32], replacement: &[u32]) -> Text {
    if needle.is_empty() {
        return text.to_vec();
    }
    let mut out = Vec::with_capacity(text.len());
    let mut at = 0;
    while at + needle.len() <= text.len() {
        if &text[at..at + needle.len()] == needle {
            out.extend_from_slice(replacement);
            at += needle.len();
        } else {
            out.push(text[at]);
            at += 1;
        }
    }
    out.extend_from_slice(&text[at..]);
    out
}

fn relativise(text: &[u32], repo: &Path) -> Text {
    let mut text = text.to_vec();
    for variant in repo_variants(repo) {
        for sep in ['/', '\\'] {
            let mut needle = variant.clone();
            needle.push(u32::from(sep));
            text = replace_all(&text, &needle, &[]);
        }
        text = replace_all(&text, &variant, &points("."));
    }
    text
}

/// The workbook string, or `None` when it is not a safe repo-relative path.
fn valid_workbook(value: &[u32]) -> Option<Text> {
    if value.is_empty() || value.len() > WORKBOOK_MAX || value.contains(&0) {
        return None;
    }
    if matches!(value.first(), Some(0x2F | 0x5C)) {
        return None;
    }
    // A Windows drive head: a letter, a colon and a slash.
    if value.len() >= 3
        && char::from_u32(value[0]).is_some_and(|c| c.is_ascii_alphabetic())
        && value[1] == u32::from(':')
        && matches!(value[2], 0x2F | 0x5C)
    {
        return None;
    }
    let is_sep = |point: &u32| matches!(*point, 0x2F | 0x5C);
    if value.split(is_sep).any(|part| part == points("..")) {
        return None;
    }
    Some(neutralise(value))
}

/// The valid workbook list, or `None` unless every entry is safe.
fn valid_workbooks(value: &Loaded) -> Option<Vec<Text>> {
    let Loaded::Array(items) = value else {
        return None;
    };
    if items.is_empty() || items.len() > MAX_WORKBOOKS {
        return None;
    }
    items
        .iter()
        .map(|item| match item {
            Loaded::Str(text) => valid_workbook(text),
            _ => None,
        })
        .collect()
}

/// The valid per-workbook steps list, or `None` unless every entry is safe.
fn valid_steps(value: &Loaded) -> Option<Vec<(Text, bool)>> {
    let Loaded::Array(items) = value else {
        return None;
    };
    if items.is_empty() || items.len() > MAX_WORKBOOKS {
        return None;
    }
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        let Loaded::Object(entry) = item else {
            return None;
        };
        if entry.len() != 2 {
            return None;
        }
        let workbook = match get(entry, "workbook") {
            Some(Loaded::Str(text)) => valid_workbook(text)?,
            _ => return None,
        };
        let ok = match get(entry, "ok") {
            Some(Loaded::Bool(ok)) => *ok,
            _ => return None,
        };
        out.push((workbook, ok));
    }
    Some(out)
}

fn steps_value(steps: &[(Text, bool)]) -> Loaded {
    Loaded::Array(
        steps
            .iter()
            .map(|(workbook, ok)| {
                Loaded::Object(Object::from([
                    (points("workbook"), Loaded::Str(workbook.clone())),
                    (points("ok"), Loaded::Bool(*ok)),
                ]))
            })
            .collect(),
    )
}

/// A `detail` value: the copied dict, or the sentinel `Err` when invalid.
fn valid_detail(value: Option<&Loaded>) -> Result<Option<Object>, ()> {
    let Some(value) = value else { return Ok(None) };
    let Loaded::Object(entries) = value else {
        return Err(());
    };
    let keys: BTreeSet<Text> = entries.keys().cloned().collect();
    let units: BTreeSet<Text> = [points("units")].into_iter().collect();
    let join: BTreeSet<Text> = ["succeeded", "failed", "parked", "pending"]
        .into_iter()
        .map(points)
        .collect();
    if keys != units && keys != join {
        return Err(());
    }
    let mut out = Object::new();
    for key in &keys {
        let digits = int_digits(entries.get(key)).ok_or(())?;
        let number: u64 = digits.parse().map_err(|_| ())?;
        if digits.starts_with('-') || number > MAX_COUNT {
            return Err(());
        }
        out.insert(key.clone(), Loaded::Int(digits.to_owned()));
    }
    Ok(Some(out))
}

// ---------------------------------------------------------------------------
// Envelope building
// ---------------------------------------------------------------------------

/// The fields an emitter may be given, as the script's keyword arguments: the envelope is
/// built from these named parameters only, and unknown fields are dropped.
#[derive(Default)]
pub struct Fields {
    pub(crate) unit_id: Option<Text>,
    pub(crate) subcommand: Option<Text>,
    pub(crate) workbook: Option<Text>,
    pub(crate) workbooks: Option<Vec<Text>>,
    pub(crate) steps: Option<Vec<(Text, bool)>>,
    pub(crate) record_id: Option<Text>,
    pub(crate) duration_ms: Option<Int>,
    /// An `error={...}` dict, as `(code, summary)`.
    pub(crate) error: Option<(Option<Text>, Option<Text>)>,
    pub(crate) error_code: Option<Text>,
    pub(crate) error_summary: Option<Text>,
    /// A `detail={...}` dict, as a JSON object value.
    pub(crate) detail: Option<Loaded>,
}

/// `(ok, error-or-None)`: accepts an `error` dict or `error_code`/`error_summary`.
fn build_error(fields: &Fields, repo: &Path) -> Result<Option<(Text, Text)>, ()> {
    let raw = match &fields.error {
        Some(error) => Some(error.clone()),
        None if fields.error_code.is_some() || fields.error_summary.is_some() => {
            let pair = (fields.error_code.clone(), fields.error_summary.clone());
            if pair.0.is_none() && pair.1.is_none() {
                None
            } else {
                Some(pair)
            }
        }
        None => None,
    };
    let Some((code, summary)) = raw else {
        return Ok(None);
    };
    let Some(code) = code else { return Err(()) };
    if !fullmatch(&CODE_RE, &code) {
        return Err(());
    }
    let summary = summary.unwrap_or_default();
    let capped = &summary[..summary.len().min(PRESCRUB_CAP)];
    let summary = relativise(&neutralise(capped), repo);
    Ok(Some((code, clean_text(&summary, SUMMARY_MAX))))
}

/// Allowlisted envelope fields, or `None` when any value is invalid.
fn build_fields(repo: &Path, type_: &str, fields: &Fields) -> Option<Object> {
    let unit_event = unit_status(type_).is_some();
    let unit_id = if unit_event {
        let unit_id = fields.unit_id.as_ref()?;
        if !fullmatch(&UNIT_ID_RE, unit_id) {
            return None;
        }
        Some(unit_id.clone())
    } else {
        None
    };
    let subcommand = match &fields.subcommand {
        Some(subcommand) => {
            if !fullmatch(&UNIT_ID_RE, subcommand) {
                return None;
            }
            Some(subcommand.clone())
        }
        None => None,
    };
    let workbook = match &fields.workbook {
        Some(workbook) => Some(valid_workbook(workbook)?),
        None => None,
    };
    let workbooks = match &fields.workbooks {
        Some(list) => {
            if list.len() > MAX_WORKBOOKS {
                return None;
            }
            let checked: Option<Vec<Text>> = list.iter().map(|item| valid_workbook(item)).collect();
            let checked = checked?;
            if checked.is_empty() {
                None
            } else {
                Some(checked)
            }
        }
        None => None,
    };
    let steps = match &fields.steps {
        Some(list) => {
            let value = steps_value(list);
            let checked = valid_steps(&value)?;
            if checked
                .iter()
                .any(|(workbook, _)| scrub(workbook) != *workbook)
            {
                return None;
            }
            Some(checked)
        }
        None => None,
    };
    let record_id = match &fields.record_id {
        Some(record_id) => {
            if !fullmatch(&RECORD_ID_RE, record_id) {
                return None;
            }
            Some(record_id.clone())
        }
        None => None,
    };
    let identities: Vec<&Text> = [
        unit_id.as_ref(),
        subcommand.as_ref(),
        workbook.as_ref(),
        record_id.as_ref(),
    ]
    .into_iter()
    .flatten()
    .chain(workbooks.iter().flatten())
    .collect();
    if identities
        .iter()
        .any(|identity| scrub(identity) != **identity)
    {
        return None;
    }
    if let Some(duration) = &fields.duration_ms
        && (*duration < Int::from(0) || *duration > Int::from(MAX_SEQ))
    {
        return None;
    }
    let error = build_error(fields, repo).ok()?;
    let detail = match valid_detail(fields.detail.as_ref()) {
        Ok(detail) => detail,
        Err(()) => return None,
    };
    let or_null = |value: Option<Text>| value.map_or(Loaded::Null, Loaded::Str);
    let mut parts = Object::from([
        (points("unit_id"), or_null(unit_id)),
        (points("subcommand"), or_null(subcommand)),
        (points("workbook"), or_null(workbook)),
        (
            points("workbooks"),
            workbooks.map_or(Loaded::Null, |list| {
                Loaded::Array(list.into_iter().map(Loaded::Str).collect())
            }),
        ),
        (points("record_id"), or_null(record_id)),
        (
            points("duration_ms"),
            fields
                .duration_ms
                .as_ref()
                .map_or(Loaded::Null, |duration| Loaded::Int(duration.to_string())),
        ),
        (
            points("error"),
            error.map_or(Loaded::Null, |(code, summary)| {
                Loaded::Object(Object::from([
                    (points("code"), Loaded::Str(code)),
                    (points("summary"), Loaded::Str(summary)),
                ]))
            }),
        ),
        (
            points("detail"),
            detail.map_or(Loaded::Null, Loaded::Object),
        ),
    ]);
    if let Some(steps) = steps {
        parts.insert(points("steps"), steps_value(&steps));
    }
    Some(parts)
}

/// The status a unit's latest event of this type leaves it in, for the unit event types.
fn unit_status(type_: &str) -> Option<&'static str> {
    match type_ {
        "unit.bound" => Some("pending"),
        "unit.started" => Some("running"),
        "unit.succeeded" => Some("succeeded"),
        "unit.failed" => Some("failed"),
        "unit.parked" => Some("parked"),
        _ => None,
    }
}

/// `json.dumps(envelope, sort_keys=True, separators=(",", ":"))` as ASCII bytes, with the
/// newline the log line ends in.
fn encode(envelope: &Object) -> Option<Vec<u8>> {
    let mut bytes = pyjson::dumps_canonical(&Loaded::Object(envelope.clone()))?.into_bytes();
    bytes.push(b'\n');
    Some(bytes)
}

// ---------------------------------------------------------------------------
// Log location, emit
// ---------------------------------------------------------------------------

/// `<repo>/.gsd/_events/<run_id>.jsonl`; `None` for an invalid run id.
pub fn log_path(repo: &Path, run_id: &str) -> Option<PathBuf> {
    is_run_id(&points(run_id)).then(|| {
        repo.join(".gsd")
            .join("_events")
            .join(format!("{run_id}.jsonl"))
    })
}

/// Why an events directory can't be used.
enum DirError {
    /// Absent, where the caller asked not to create it.
    Missing,
    /// A path component is a symlink or of the wrong kind.
    Refused(&'static str),
    /// An operating system failure, with the Python exception name it raises.
    Os(String),
}

fn python_error(error: &io::Error) -> String {
    match error.raw_os_error() {
        Some(13) => "PermissionError",
        Some(20) => "NotADirectoryError",
        Some(21) => "IsADirectoryError",
        Some(17) => "FileExistsError",
        Some(36) => "FileNotFoundError",
        _ => "OSError",
    }
    .to_owned()
}

/// `<repo>/.gsd/_events` with no symlink below the repo root.
fn events_dir(repo: &Path, create: bool) -> Result<PathBuf, DirError> {
    let mut current = repo.to_path_buf();
    for part in [".gsd", "_events"] {
        current.push(part);
        let info = match fs::symlink_metadata(&current) {
            Ok(info) => info,
            Err(error) if error.kind() == io::ErrorKind::NotFound => {
                if !create {
                    return Err(DirError::Missing);
                }
                match fs::DirBuilder::new().mode(0o755).create(&current) {
                    Ok(()) => {}
                    Err(error) if error.kind() == io::ErrorKind::AlreadyExists => {}
                    Err(error) => return Err(DirError::Os(python_error(&error))),
                }
                fs::symlink_metadata(&current)
                    .map_err(|error| DirError::Os(python_error(&error)))?
            }
            Err(error) => return Err(DirError::Os(python_error(&error))),
        };
        if info.file_type().is_symlink() {
            return Err(DirError::Refused(
                "events directory path contains a symlink",
            ));
        }
        if !info.is_dir() {
            return Err(DirError::Refused(
                "events directory path is not a directory",
            ));
        }
    }
    Ok(current)
}

/// Exclusive `flock` with a bounded wait; `true` when held or unsupported.
fn lock(file: &File) -> bool {
    let deadline = Instant::now() + Duration::from_secs_f64(LOCK_TIMEOUT_S);
    loop {
        match file.try_lock() {
            Ok(()) => return true,
            Err(fs::TryLockError::WouldBlock) => {
                if Instant::now() > deadline {
                    return false;
                }
                std::thread::sleep(Duration::from_millis(2));
            }
            // A filesystem without flock: best effort, as the script has it.
            Err(fs::TryLockError::Error(_)) => return true,
        }
    }
}

/// The highest valid `seq` among the complete lines of `data`.
fn max_seq(data: &[u8], drop_first: bool) -> Option<u64> {
    let mut lines = data.split(|&byte| byte == b'\n');
    if drop_first {
        lines.next();
    }
    let mut best: Option<u64> = None;
    for raw in lines {
        let line = strip_bytes(raw);
        if line.is_empty() {
            continue;
        }
        let Ok(Loaded::Object(object)) = pyjson::loads(&decode_replace(line)) else {
            continue;
        };
        if let Some(seq) = seq_value(get(&object, "seq")) {
            best = Some(best.map_or(seq, |held: u64| held.max(seq)));
        }
    }
    best
}

/// `bytes.strip()`: the ASCII white space at both ends taken off.
fn strip_bytes(bytes: &[u8]) -> &[u8] {
    let space = |byte: &u8| matches!(byte, b' ' | b'\t' | b'\n' | b'\r' | 0x0B | 0x0C);
    let start = bytes
        .iter()
        .position(|byte| !space(byte))
        .unwrap_or(bytes.len());
    let end = bytes
        .iter()
        .rposition(|byte| !space(byte))
        .map_or(start, |at| at + 1);
    &bytes[start..end.max(start)]
}

/// UTF-8 decoded with U+FFFD for what isn't, as `errors="replace"` reads a log.
fn decode_replace(bytes: &[u8]) -> Text {
    let mut out = Vec::with_capacity(bytes.len());
    for chunk in bytes.utf8_chunks() {
        out.extend(chunk.valid().chars().map(u32::from));
        if !chunk.invalid().is_empty() {
            out.push(0xFFFD);
        }
    }
    out
}

fn read_range(file: &File, mut offset: u64, mut length: u64) -> Vec<u8> {
    let mut data = Vec::with_capacity(length as usize);
    let mut buffer = [0u8; 65536];
    while length > 0 {
        let want = usize::try_from(length.min(buffer.len() as u64)).unwrap_or(0);
        match file.read_at(&mut buffer[..want], offset) {
            Ok(0) | Err(_) => break,
            Ok(read) => {
                data.extend_from_slice(&buffer[..read]);
                offset += read as u64;
                length -= read as u64;
            }
        }
    }
    data
}

/// `(last accepted seq, whether the file lacks a final newline)`.
fn tail_state(file: &File, size: u64) -> (u64, bool) {
    if size == 0 {
        return (0, false);
    }
    let window = size.min(TAIL_BYTES);
    let tail = read_range(file, size - window, window);
    let needs_newline = !tail.ends_with(b"\n");
    let mut best = max_seq(&tail, window < size);
    if best.is_none() && window < size {
        best = max_seq(&read_range(file, 0, size), false);
    }
    (best.unwrap_or(0), needs_newline)
}

/// The clock's moment as the envelope writes it: `YYYY-MM-DDTHH:MM:SSZ` in UTC.
fn format_ts(total_seconds: i64) -> String {
    let days = total_seconds.div_euclid(86400);
    let day = total_seconds.rem_euclid(86400);
    let (year, month, month_day) = crate::pytime::civil(days);
    format!(
        "{year:04}-{month:02}-{month_day:02}T{:02}:{:02}:{:02}Z",
        day / 3600,
        (day / 60) % 60,
        day % 60
    )
}

fn now_ts() -> String {
    let seconds = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |held| held.as_secs());
    format_ts(i64::try_from(seconds).unwrap_or(0))
}

/// Appends events to one run's log. `emit` never fails outwardly: any failure returns
/// `false` and writes nothing.
pub struct Emitter {
    repo: PathBuf,
    run_id: Text,
    /// The fixed timestamp of the self-test; the wall clock otherwise.
    fixed_ts: Option<String>,
}

impl Emitter {
    pub fn new(repo: &Path, run_id: &str) -> Self {
        Self {
            repo: repo.to_path_buf(),
            run_id: points(run_id),
            fixed_ts: None,
        }
    }

    /// An emitter for a run id as the command line decoded it.
    fn decoded(repo: &Path, run_id: Text) -> Self {
        Self {
            repo: repo.to_path_buf(),
            run_id,
            fixed_ts: None,
        }
    }

    fn at(repo: &Path, run_id: &str, fixed_ts: &str) -> Self {
        Self {
            repo: repo.to_path_buf(),
            run_id: points(run_id),
            fixed_ts: Some(fixed_ts.to_owned()),
        }
    }

    pub fn emit(&self, type_: &str, fields: &Fields) -> bool {
        self.emit_points(&points(type_), fields)
    }

    /// `emit` with the type as the command line decoded it.
    pub fn emit_points(&self, type_: &[u32], fields: &Fields) -> bool {
        self.emit_inner(type_, fields).unwrap_or(false)
    }

    fn emit_inner(&self, type_: &[u32], fields: &Fields) -> Option<bool> {
        let type_ = EVENT_TYPES
            .iter()
            .copied()
            .find(|known| points(known) == type_)?;
        if !is_run_id(&self.run_id) {
            return Some(false);
        }
        let parts = build_fields(&self.repo, type_, fields)?;
        let run_id = text_of(&self.run_id);
        let mut envelope = Object::from([
            (points("schema_version"), int(SCHEMA_VERSION)),
            (points("run_id"), Loaded::Str(self.run_id.clone())),
            (points("type"), string(type_)),
            (
                points("ts"),
                string(self.fixed_ts.as_deref().unwrap_or(&now_ts())),
            ),
        ]);
        envelope.extend(parts);
        // The size check with the widest possible seq, before touching the disk, so a
        // dropped event never leaves an empty log behind.
        let mut widest = envelope.clone();
        widest.insert(points("seq"), Loaded::Int(MAX_SEQ.to_string()));
        widest.insert(points("event_id"), string(&format!("{run_id}:{MAX_SEQ}")));
        if encode(&widest)?.len() > MAX_LINE_BYTES {
            return Some(false);
        }
        let directory = events_dir(&self.repo, true).ok()?;
        let flags = 0o400_000 | 0o2_000_000 | 0o000_4000; // O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK
        let file = OpenOptions::new()
            .read(true)
            .append(true)
            .create(true)
            .mode(0o644)
            .custom_flags(flags)
            .open(directory.join(format!("{run_id}.jsonl")))
            .ok()?;
        let info = file.metadata().ok()?;
        if !info.is_file() || info.nlink() != 1 {
            return Some(false);
        }
        if !lock(&file) {
            return Some(false);
        }
        let size = file.metadata().ok()?.len();
        let (last, needs_newline) = tail_state(&file, size);
        let seq = last + 1;
        envelope.insert(points("seq"), Loaded::Int(seq.to_string()));
        envelope.insert(points("event_id"), string(&format!("{run_id}:{seq}")));
        let line = encode(&envelope)?;
        if line.len() > MAX_LINE_BYTES {
            return Some(false);
        }
        // A truncated final line (no newline) is isolated, not extended.
        let data = if needs_newline {
            [b"\n".as_slice(), line.as_slice()].concat()
        } else {
            line
        };
        if size + data.len() as u64 > MAX_LOG_BYTES {
            return Some(false);
        }
        Some((&file).write(&data).ok()? == data.len())
    }
}

/// One-shot convenience over [`Emitter`] with the same guarantees.
pub fn emit(repo: &Path, run_id: &str, type_: &str, fields: &Fields) -> bool {
    Emitter::new(repo, run_id).emit(type_, fields)
}

// ---------------------------------------------------------------------------
// Reader
// ---------------------------------------------------------------------------

/// What [`read_log`] found: the parsed events, the count of lines that weren't, the refusal
/// or read failure if any, and whether the log is there.
struct ReadLog {
    events: Vec<Loaded>,
    invalid_lines: u64,
    error: Option<Text>,
    exists: bool,
}

/// Parse one run's log. Never fails outwardly; problems land in `error`.
fn read_log(repo: &Path, run_id: &[u32]) -> ReadLog {
    let mut out = ReadLog {
        events: Vec::new(),
        invalid_lines: 0,
        error: None,
        exists: false,
    };
    if !is_run_id(run_id) {
        out.error = Some(points("invalid run_id"));
        return out;
    }
    let run = text_of(run_id);
    let directory = match events_dir(repo, false) {
        Ok(directory) => directory,
        Err(DirError::Missing) => return out,
        Err(DirError::Refused(why)) => {
            out.error = Some(points(why));
            return out;
        }
        Err(DirError::Os(name)) => {
            out.error = Some(points(&format!("cannot read event log: {name}")));
            return out;
        }
    };
    let path = directory.join(format!("{run}.jsonl"));
    let cannot = |name: String| ReadLog {
        events: Vec::new(),
        invalid_lines: 0,
        error: Some(points(&format!("cannot read event log: {name}"))),
        exists: false,
    };
    let info = match fs::symlink_metadata(&path) {
        Ok(info) => info,
        Err(error) if error.kind() == io::ErrorKind::NotFound => return out,
        Err(error) => return cannot(python_error(&error)),
    };
    out.exists = true;
    if info.file_type().is_symlink() {
        out.error = Some(points("log is a symlink"));
        return out;
    }
    if !info.is_file() || info.nlink() != 1 {
        out.error = Some(points("log is not a regular file"));
        return out;
    }
    let flags = 0o400_000 | 0o2_000_000 | 0o000_4000; // O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK
    let file = match OpenOptions::new()
        .read(true)
        .custom_flags(flags)
        .open(&path)
    {
        Ok(file) => file,
        Err(error) => {
            let mut failed = cannot(python_error(&error));
            failed.exists = true;
            return failed;
        }
    };
    let held = match file.metadata() {
        Ok(held) => held,
        Err(error) => {
            let mut failed = cannot(python_error(&error));
            failed.exists = true;
            return failed;
        }
    };
    if !held.is_file() || held.nlink() != 1 {
        out.error = Some(points("log is not a regular file"));
        return out;
    }
    if held.len() > MAX_LOG_BYTES {
        out.error = Some(points("log exceeds 4 MiB cap"));
        return out;
    }
    let data = read_range(&file, 0, MAX_LOG_BYTES + 1);
    drop(file);
    if data.len() as u64 > MAX_LOG_BYTES {
        out.error = Some(points("log exceeds 4 MiB cap"));
        return out;
    }
    let text = decode_replace(&data);
    for line in text.split(|&point| point == u32::from('\n')) {
        if pytext::strip_points(line).is_empty() {
            continue;
        }
        match pyjson::loads(line) {
            Ok(Loaded::Object(object)) => out.events.push(Loaded::Object(object)),
            _ => out.invalid_lines += 1,
        }
    }
    out
}

/// Run ids of valid `*.jsonl` regular files, newest first: (mtime desc, name desc).
/// `limit` caps the result; an absent or unreadable events directory yields none.
fn list_runs(repo: &Path, limit: usize) -> Vec<Text> {
    if limit == 0 {
        return Vec::new();
    }
    let Ok(directory) = events_dir(repo, false) else {
        return Vec::new();
    };
    let Ok(entries) = fs::read_dir(&directory) else {
        return Vec::new();
    };
    let mut found: Vec<(i128, Text)> = Vec::new();
    for entry in entries {
        let Ok(entry) = entry else { continue };
        let name = entry.file_name();
        let Some(run) = name.as_bytes().strip_suffix(b".jsonl") else {
            continue;
        };
        let run_id = pytext::decode(run);
        if !is_run_id(&run_id) {
            continue;
        }
        // `entry.stat(follow_symlinks=False)`: the entry's own record, never a link's target.
        let Ok(info) = fs::symlink_metadata(entry.path()) else {
            continue;
        };
        if !info.is_file() {
            continue;
        }
        let mtime = i128::from(info.mtime()) * 1_000_000_000 + i128::from(info.mtime_nsec());
        found.push((mtime, run_id));
    }
    found.sort_by(|one, other| other.cmp(one));
    found
        .into_iter()
        .take(limit)
        .map(|(_, run_id)| run_id)
        .collect()
}

/// The newest run id, or `None`.
fn latest_run_id(repo: &Path) -> Option<Text> {
    list_runs(repo, 1).into_iter().next()
}

// ---------------------------------------------------------------------------
// Reducer (pure: no clock, no IO)
// ---------------------------------------------------------------------------

fn opt_str(value: Option<&Loaded>, limit: usize, pattern: Option<&Regex>) -> Option<Text> {
    let Some(Loaded::Str(text)) = value else {
        return None;
    };
    if text.is_empty() {
        return None;
    }
    if let Some(pattern) = pattern
        && !fullmatch(pattern, text)
    {
        return None;
    }
    Some(clean_text(text, limit))
}

/// A normalised event and no refusal, or no event and `(label, reason, unsupported)`.
fn validate_event(run_id: &[u32], raw: &Loaded) -> Result<Object, (String, &'static str, bool)> {
    let Loaded::Object(raw) = raw else {
        return Err(("?".to_owned(), "not an object", false));
    };
    let seq = seq_value(get(raw, "seq"));
    let label = seq.map_or_else(|| "?".to_owned(), |seq| seq.to_string());
    // `schema_version`: below 1 or not an int is missing or invalid; above 1 is unsupported.
    match int_digits(get(raw, "schema_version")) {
        Some("1") => {}
        Some(digits) if !digits.starts_with('-') && digits != "0" => {
            return Err((label, "unsupported schema_version (newer than 1)", true));
        }
        _ => return Err((label, "missing or invalid schema_version", false)),
    }
    let Some(seq) = seq else {
        return Err((label, "bad seq", false));
    };
    let Some(Loaded::Str(type_)) = get(raw, "type") else {
        return Err((label, "bad type", false));
    };
    let type_text = text_of(type_);
    if !EVENT_TYPES.contains(&type_text.as_str()) {
        return Err((label, "bad type", false));
    }
    if get_str(raw, "run_id").as_deref() != Some(run_id) {
        return Err((label, "run_id does not match the log", false));
    }
    let event_id = format!("{}:{seq}", text_of(run_id));
    if get_str(raw, "event_id").as_deref() != Some(&points(&event_id)) {
        return Err((label, "bad event_id", false));
    }
    let unit_id = if unit_status(&type_text).is_some() {
        match get(raw, "unit_id") {
            Some(Loaded::Str(unit_id)) if fullmatch(&UNIT_ID_RE, unit_id) => Some(unit_id.clone()),
            _ => return Err((label, "bad unit_id", false)),
        }
    } else {
        None
    };
    let duration = match int_digits(get(raw, "duration_ms")) {
        Some(digits) if !digits.starts_with('-') => Some(Loaded::Int(digits.to_owned())),
        _ => None,
    };
    let error = match get(raw, "error") {
        Some(Loaded::Object(error)) => match get(error, "code") {
            Some(Loaded::Str(code)) if fullmatch(&CODE_RE, code) => {
                let summary = match get(error, "summary") {
                    Some(Loaded::Str(summary)) => clean_text(summary, SUMMARY_MAX),
                    _ => Vec::new(),
                };
                Some(Loaded::Object(Object::from([
                    (points("code"), Loaded::Str(code.clone())),
                    (points("summary"), Loaded::Str(summary)),
                ])))
            }
            _ => None,
        },
        _ => None,
    };
    let workbook = match get(raw, "workbook") {
        Some(Loaded::Str(text)) => valid_workbook(text),
        _ => None,
    };
    let workbooks = get(raw, "workbooks").and_then(valid_workbooks);
    let steps = get(raw, "steps").and_then(valid_steps);
    let mut event = Object::from([
        (points("seq"), Loaded::Int(seq.to_string())),
        (points("event_id"), string(&event_id)),
        (points("type"), Loaded::Str(type_.clone())),
        (
            points("ts"),
            opt_str(get(raw, "ts"), 40, None).map_or(Loaded::Null, Loaded::Str),
        ),
        (points("unit_id"), unit_id.map_or(Loaded::Null, Loaded::Str)),
        (
            points("subcommand"),
            opt_str(get(raw, "subcommand"), 41, Some(&UNIT_ID_RE))
                .map_or(Loaded::Null, Loaded::Str),
        ),
        (
            points("workbook"),
            workbook.map_or(Loaded::Null, Loaded::Str),
        ),
        (
            points("workbooks"),
            workbooks.map_or(Loaded::Null, |list| {
                Loaded::Array(list.into_iter().map(Loaded::Str).collect())
            }),
        ),
        (
            points("record_id"),
            opt_str(get(raw, "record_id"), 121, Some(&RECORD_ID_RE))
                .map_or(Loaded::Null, Loaded::Str),
        ),
        (points("duration_ms"), duration.unwrap_or(Loaded::Null)),
        (points("error"), error.unwrap_or(Loaded::Null)),
    ]);
    if let Some(steps) = steps {
        event.insert(points("steps"), steps_value(&steps));
    }
    Ok(event)
}

fn gap_problem(low: u64, high: u64) -> Text {
    if low == high {
        points(&format!("missing seq {low}"))
    } else {
        points(&format!("missing seq {low}-{high}"))
    }
}

/// Fold events into the run model (see the script's module docstring).
fn reduce_events(
    run_id: &[u32],
    events: &[Loaded],
    invalid_lines: u64,
    read_error: Option<&[u32]>,
) -> Object {
    let mut ignored: BTreeSet<Text> = BTreeSet::new();
    let mut unsupported = false;
    let mut chosen: BTreeMap<Text, (String, Object)> = BTreeMap::new();
    let mut duplicates: u64 = 0;
    for raw in events {
        let event = match validate_event(run_id, raw) {
            Ok(event) => event,
            Err((label, reason, newer)) => {
                ignored.insert(points(&format!("event {label} ignored: {reason}")));
                unsupported |= newer;
                continue;
            }
        };
        let canon = pyjson::dumps_canonical(&Loaded::Object(event.clone())).unwrap_or_default();
        let id = get_str(&event, "event_id").unwrap_or_default();
        match chosen.get(&id) {
            None => {
                chosen.insert(id, (canon, event));
            }
            Some((held, _)) => {
                duplicates += 1;
                if canon < *held {
                    chosen.insert(id, (canon, event));
                }
            }
        }
    }
    let mut ordered: Vec<&Object> = chosen.values().map(|(_, event)| event).collect();
    ordered.sort_by(|one, other| {
        let seq = |event: &Object| seq_value(get(event, "seq")).unwrap_or(0);
        seq(one)
            .cmp(&seq(other))
            .then_with(|| get_str(one, "event_id").cmp(&get_str(other, "event_id")))
    });

    let mut by_unit: BTreeMap<Text, Vec<&Object>> = BTreeMap::new();
    let (mut started, mut finished) = (false, false);
    for event in &ordered {
        match get_str(event, "type")
            .map(|type_| text_of(&type_))
            .as_deref()
        {
            Some("run.started") => started = true,
            Some("run.finished") => finished = true,
            _ => {
                if let Some(unit_id) = get_str(event, "unit_id") {
                    by_unit.entry(unit_id).or_default().push(event);
                }
            }
        }
    }

    let mut counts: BTreeMap<&str, u64> = BTreeMap::from([
        ("pending", 0),
        ("running", 0),
        ("succeeded", 0),
        ("failed", 0),
        ("parked", 0),
    ]);
    let mut units: Vec<Loaded> = Vec::new();
    let mut problems_orphan: Vec<Text> = Vec::new();
    for (unit_id, history) in &by_unit {
        let last = history.last().copied().unwrap_or(&EMPTY_EVENT);
        let status = get_str(last, "type")
            .and_then(|type_| unit_status(&text_of(&type_)))
            .unwrap_or_default();
        let mut merged: [Option<Loaded>; 5] = [None, None, None, None, None];
        let keys = ["subcommand", "workbook", "workbooks", "steps", "record_id"];
        let mut started_at: Option<Option<Text>> = None;
        for event in history {
            for (slot, key) in merged.iter_mut().zip(keys) {
                if let Some(value) = get(event, key)
                    && !matches!(value, Loaded::Null)
                {
                    *slot = Some(value.clone());
                }
            }
            if get_str(event, "type")
                .map(|type_| text_of(&type_))
                .as_deref()
                == Some("unit.started")
            {
                started_at = Some(get_str(event, "ts"));
            }
        }
        let orphan = !history.iter().any(|event| {
            matches!(
                get_str(event, "type")
                    .map(|type_| text_of(&type_))
                    .as_deref(),
                Some("unit.bound" | "unit.parked")
            )
        });
        if orphan {
            problems_orphan.push(points(&format!(
                "unit {}: events without unit.bound or unit.parked",
                text_of(unit_id)
            )));
        }
        let [subcommand, workbook, workbooks, steps, record_id] = merged;
        let workbooks = match workbooks {
            Some(held) => held,
            None => match &workbook {
                Some(Loaded::Str(single)) => Loaded::Array(vec![Loaded::Str(single.clone())]),
                _ => Loaded::Array(Vec::new()),
            },
        };
        *counts.entry(status).or_default() += 1;
        let ended_at = if matches!(status, "succeeded" | "failed") {
            get_str(last, "ts")
        } else {
            None
        };
        units.push(Loaded::Object(Object::from([
            (points("unit_id"), Loaded::Str(unit_id.clone())),
            (points("status"), string(status)),
            (points("subcommand"), subcommand.unwrap_or(Loaded::Null)),
            (points("workbook"), workbook.unwrap_or(Loaded::Null)),
            (points("workbooks"), workbooks),
            (points("steps"), steps.unwrap_or(Loaded::Null)),
            (points("record_id"), record_id.unwrap_or(Loaded::Null)),
            (
                points("error"),
                get(last, "error").cloned().unwrap_or(Loaded::Null),
            ),
            (
                points("started_at"),
                started_at.flatten().map_or(Loaded::Null, Loaded::Str),
            ),
            (
                points("ended_at"),
                ended_at.map_or(Loaded::Null, Loaded::Str),
            ),
            (
                points("duration_ms"),
                get(last, "duration_ms").cloned().unwrap_or(Loaded::Null),
            ),
            (
                points("last_seq"),
                int(i64::try_from(seq_value(get(last, "seq")).unwrap_or(0)).unwrap_or(0)),
            ),
            (points("orphan"), Loaded::Bool(orphan)),
        ])));
    }

    let mut gaps: Vec<Loaded> = Vec::new();
    let mut previous: u64 = 0;
    let mut seen: BTreeSet<u64> = BTreeSet::new();
    for event in &ordered {
        if let Some(seq) = seq_value(get(event, "seq")) {
            seen.insert(seq);
        }
    }
    for seq in &seen {
        if *seq > previous + 1 {
            gaps.push(Loaded::Array(vec![
                Loaded::Int((previous + 1).to_string()),
                Loaded::Int((seq - 1).to_string()),
            ]));
        }
        previous = *seq;
    }
    let last_seq = previous;

    let invalid = invalid_lines;
    let mut problems: Vec<Text> = Vec::new();
    if let Some(error) = read_error {
        let mut problem = points("read error: ");
        problem.extend_from_slice(&clean_text(error, 200));
        problems.push(problem);
    }
    if invalid > 0 {
        problems.push(points(&format!("{invalid} invalid line(s) in the log")));
    }
    problems.extend(ignored.iter().cloned());
    for gap in &gaps {
        if let Loaded::Array(pair) = gap
            && let [Loaded::Int(low), Loaded::Int(high)] = &pair[..]
        {
            let low: u64 = low.parse().unwrap_or(0);
            let high: u64 = high.parse().unwrap_or(0);
            problems.push(gap_problem(low, high));
        }
    }
    problems.extend(problems_orphan.iter().cloned());
    if finished && (counts["pending"] > 0 || counts["running"] > 0) {
        problems.push(points("run finished with pending or running units"));
    }
    if problems.len() > MAX_PROBLEMS {
        let extra = problems.len() - MAX_PROBLEMS;
        problems.truncate(MAX_PROBLEMS);
        problems.push(points(&format!("... and {extra} more")));
    }

    let state = if read_error.is_some() || (unsupported && ordered.is_empty()) {
        "error"
    } else if ordered.is_empty() {
        "empty"
    } else if !gaps.is_empty()
        || invalid > 0
        || !problems_orphan.is_empty()
        || unsupported
        || !ignored.is_empty()
    {
        "partial"
    } else if finished {
        if counts["pending"] > 0 || counts["running"] > 0 {
            "partial"
        } else {
            "complete"
        }
    } else {
        "live"
    };

    Object::from([
        (points("schema_version"), int(SCHEMA_VERSION)),
        (points("run_id"), Loaded::Str(run_id.to_vec())),
        (points("state"), string(state)),
        (
            points("problems"),
            Loaded::Array(problems.into_iter().map(Loaded::Str).collect()),
        ),
        (points("unsupported_version"), Loaded::Bool(unsupported)),
        (points("gaps"), Loaded::Array(gaps)),
        (
            points("events_seen"),
            Loaded::Int(ordered.len().to_string()),
        ),
        (points("duplicates"), Loaded::Int(duplicates.to_string())),
        (points("invalid_lines"), Loaded::Int(invalid.to_string())),
        (points("last_seq"), Loaded::Int(last_seq.to_string())),
        (points("started"), Loaded::Bool(started)),
        (points("finished"), Loaded::Bool(finished)),
        (
            points("counts"),
            Loaded::Object(
                counts
                    .into_iter()
                    .map(|(key, value)| (points(key), Loaded::Int(value.to_string())))
                    .collect(),
            ),
        ),
        (points("units"), Loaded::Array(units)),
    ])
}

static EMPTY_EVENT: Object = Object::new();

/// `read_log` folded through `reduce_events`.
fn load_model(repo: &Path, run_id: &[u32]) -> Object {
    let data = read_log(repo, run_id);
    reduce_events(
        run_id,
        &data.events,
        data.invalid_lines,
        data.error.as_deref(),
    )
}

// ---------------------------------------------------------------------------
// CLI
// ---------------------------------------------------------------------------

const TOP_HELP: &str = "usage: dispatch_events.py [-h] [--repo REPO] [--self-test] {show,emit} ...\n\nVersioned event log for /gsd-poteto fan-out dispatch.\n\npositional arguments:\n  {show,emit}\n    show       print the reducer model as JSON\n    emit       append one event\n\noptions:\n  -h, --help   show this help message and exit\n  --repo REPO  repo root\n  --self-test\n\nExit codes: show 0 empty/live/complete, 1 partial/error; emit 0 written, 1 not\nwritten; 2 usage. --self-test 0/1.";
const SHOW_HELP: &str = "usage: dispatch_events.py show [-h] RUN_ID|latest\n\npositional arguments:\n  RUN_ID|latest\n\noptions:\n  -h, --help     show this help message and exit";
const EMIT_HELP: &str = "usage: dispatch_events.py emit [-h] [--unit-id UNIT_ID]\n                               [--subcommand SUBCOMMAND] [--workbook WORKBOOK]\n                               [--record-id RECORD_ID]\n                               [--duration-ms DURATION_MS]\n                               [--error-code ERROR_CODE]\n                               [--error-summary ERROR_SUMMARY]\n                               RUN_ID TYPE\n\npositional arguments:\n  RUN_ID\n  TYPE\n\noptions:\n  -h, --help            show this help message and exit\n  --unit-id UNIT_ID\n  --subcommand SUBCOMMAND\n  --workbook WORKBOOK\n  --record-id RECORD_ID\n  --duration-ms DURATION_MS\n  --error-code ERROR_CODE\n  --error-summary ERROR_SUMMARY";

const TOP_OPTIONS: &[&str] = &["-h", "--help", "--repo", "--self-test"];
const SHOW_OPTIONS: &[&str] = &["-h", "--help"];
const EMIT_OPTIONS: &[&str] = &[
    "-h",
    "--help",
    "--unit-id",
    "--subcommand",
    "--workbook",
    "--record-id",
    "--duration-ms",
    "--error-code",
    "--error-summary",
];

/// An error as the script's `_error` writes it: one JSON object on standard error.
fn error_json(message: &[u32], code: u8) -> ExitCode {
    let object = Loaded::Object(Object::from([(
        points("error"),
        Loaded::Str(message.to_vec()),
    )]));
    args::warn(&pyjson::dumps_line(&object));
    ExitCode::from(code)
}

fn cli_error(message: &[u32]) -> ExitCode {
    error_json(message, args::USAGE)
}

/// Whether a code point stands in Python's `repr` of a string without an escape.
fn repr_printable(point: u32) -> bool {
    if (0x20..=0x7E).contains(&point) {
        return true;
    }
    let Some(c) = char::from_u32(point) else {
        return false;
    };
    !c.is_control() && !c.is_whitespace() && !is_format(point)
}

/// A string as Python's `repr` writes it, for the messages that quote a value.
fn repr_text(text: &[u32]) -> Text {
    let quote = if text.contains(&u32::from('\'')) && !text.contains(&u32::from('"')) {
        u32::from('"')
    } else {
        u32::from('\'')
    };
    let mut out = vec![quote];
    for &point in text {
        match point {
            0x5C => out.extend(points("\\\\")),
            0x0A => out.extend(points("\\n")),
            0x0D => out.extend(points("\\r")),
            0x09 => out.extend(points("\\t")),
            _ if point == quote => {
                out.push(u32::from('\\'));
                out.push(point);
            }
            _ if repr_printable(point) => out.push(point),
            _ if point < 0x100 => out.extend(points(&format!("\\x{point:02x}"))),
            _ if point < 0x10000 => out.extend(points(&format!("\\u{point:04x}"))),
            _ => out.extend(points(&format!("\\U{point:08x}"))),
        }
    }
    out.push(quote);
    out
}

/// What a `-h`/`--help` word asks for.
enum Help {
    /// Print the help and stop, with success.
    Print,
    /// The flag was given a value it ignores nothing of: an error.
    Ignored(Text),
    /// Not a help word.
    No,
}

fn help_word(word: &[u8]) -> Help {
    if word == b"-h" || word == b"--help" {
        return Help::Print;
    }
    if let Some(value) = word.strip_prefix(b"--help=") {
        return Help::Ignored(pytext::decode(value));
    }
    if word.len() > 2 && word.starts_with(b"-h") {
        if word[2] == b'=' {
            return Help::Ignored(pytext::decode(&word[3..]));
        }
        return Help::Print;
    }
    Help::No
}

fn ignored_explicit(value: &[u32]) -> Text {
    let mut message = points("argument -h/--help: ignored explicit argument ");
    message.extend_from_slice(&repr_text(value));
    message
}

struct EmitArgs {
    run_id: Vec<u8>,
    type_: Vec<u8>,
    unit_id: Option<Vec<u8>>,
    subcommand: Option<Vec<u8>>,
    workbook: Option<Vec<u8>>,
    record_id: Option<Vec<u8>>,
    duration_ms: Option<Int>,
    error_code: Option<Vec<u8>>,
    error_summary: Option<Vec<u8>>,
}

enum Command {
    Show(Vec<u8>),
    Emit(Box<EmitArgs>),
}

struct TopLevel {
    repo: Vec<u8>,
    self_test: bool,
    command: Option<Command>,
}

/// A subcommand's arguments; an `Err` is the exit the parser already reported.
fn parse_sub(command: &str, words: &[&[u8]], top_extras: &[Vec<u8>]) -> Result<Command, ExitCode> {
    let options: &[&str] = if command == "show" {
        SHOW_OPTIONS
    } else {
        EMIT_OPTIONS
    };
    let capacity = if command == "show" { 1 } else { 2 };
    let mut positionals: Vec<&[u8]> = Vec::new();
    let mut extras: Vec<Text> = top_extras.iter().map(|word| pytext::decode(word)).collect();
    let mut values: Vec<(&str, &[u8])> = Vec::new();
    let mut duration: Option<Int> = None;
    let mut at = 0;
    let mut literal = false;
    while at < words.len() {
        let word = words[at];
        at += 1;
        if !literal && word == b"--" {
            literal = true;
            continue;
        }
        if !literal {
            match help_word(word) {
                Help::Print => {
                    let _ = args::print(if command == "show" {
                        SHOW_HELP
                    } else {
                        EMIT_HELP
                    });
                    return Err(ExitCode::SUCCESS);
                }
                Help::Ignored(value) => return Err(cli_error(&ignored_explicit(&value))),
                Help::No => {}
            }
            let (head, attached) = args::split_attached(word);
            let known = options
                .iter()
                .find(|option| {
                    option.as_bytes() == head && **option != "-h" && **option != "--help"
                })
                .copied();
            if let Some(name) = known {
                let value = match attached {
                    Some(value) => value,
                    None => {
                        let next = words.get(at).copied();
                        match next.filter(|next| args::is_value(next, options)) {
                            Some(next) => {
                                at += 1;
                                next
                            }
                            None => {
                                return Err(cli_error(&points(&format!(
                                    "argument {name}: expected one argument"
                                ))));
                            }
                        }
                    }
                };
                if name == "--duration-ms" {
                    match Int::read(value) {
                        Some(parsed) => duration = Some(parsed),
                        None => {
                            let mut message = points("argument --duration-ms: invalid int value: ");
                            message.extend_from_slice(&repr_text(&pytext::decode(value)));
                            return Err(cli_error(&message));
                        }
                    }
                } else {
                    values.push((name, value));
                }
                continue;
            }
            if !args::is_value(word, options) {
                extras.push(pytext::decode(word));
                continue;
            }
        }
        if positionals.len() < capacity {
            positionals.push(word);
        } else {
            extras.push(pytext::decode(word));
        }
    }
    let missing: Vec<&str> = match (command, positionals.len()) {
        ("show", 0) => vec!["RUN_ID|latest"],
        ("emit", 0) => vec!["RUN_ID", "TYPE"],
        ("emit", 1) => vec!["TYPE"],
        _ => Vec::new(),
    };
    if !missing.is_empty() {
        return Err(cli_error(&points(&format!(
            "the following arguments are required: {}",
            missing.join(", ")
        ))));
    }
    if !extras.is_empty() {
        let mut message = points("unrecognized arguments: ");
        for (index, extra) in extras.iter().enumerate() {
            if index > 0 {
                message.push(u32::from(' '));
            }
            message.extend_from_slice(extra);
        }
        return Err(cli_error(&message));
    }
    let last = |name: &str| {
        values
            .iter()
            .rev()
            .find(|(given, _)| *given == name)
            .map(|(_, value)| value.to_vec())
    };
    match command {
        "show" => Ok(Command::Show(positionals[0].to_vec())),
        _ => Ok(Command::Emit(Box::new(EmitArgs {
            run_id: positionals[0].to_vec(),
            type_: positionals[1].to_vec(),
            unit_id: last("--unit-id"),
            subcommand: last("--subcommand"),
            workbook: last("--workbook"),
            record_id: last("--record-id"),
            duration_ms: duration,
            error_code: last("--error-code"),
            error_summary: last("--error-summary"),
        }))),
    }
}

/// The whole command line, as the script's `argparse` reads it; an `Err` is the exit the
/// parser already reported.
fn parse(arguments: &[&[u8]]) -> Result<TopLevel, ExitCode> {
    let mut repo: Vec<u8> = b".".to_vec();
    let mut self_test = false;
    let mut extras: Vec<Vec<u8>> = Vec::new();
    let mut at = 0;
    let mut literal = false;
    let mut command: Option<Command> = None;
    while at < arguments.len() {
        let word = arguments[at];
        at += 1;
        if !literal && word == b"--" {
            literal = true;
            continue;
        }
        if !literal {
            match help_word(word) {
                Help::Print => {
                    let _ = args::print(TOP_HELP);
                    return Err(ExitCode::SUCCESS);
                }
                Help::Ignored(value) => return Err(cli_error(&ignored_explicit(&value))),
                Help::No => {}
            }
            let (head, attached) = args::split_attached(word);
            if head == b"--repo" {
                let value = match attached {
                    Some(value) => value,
                    None => {
                        let next = arguments.get(at).copied();
                        match next.filter(|next| args::is_value(next, TOP_OPTIONS)) {
                            Some(next) => {
                                at += 1;
                                next
                            }
                            None => {
                                return Err(cli_error(&points(
                                    "argument --repo: expected one argument",
                                )));
                            }
                        }
                    }
                };
                repo = value.to_vec();
                continue;
            }
            if head == b"--self-test" {
                if let Some(value) = attached {
                    let mut message = points("argument --self-test: ignored explicit argument ");
                    message.extend_from_slice(&repr_text(&pytext::decode(value)));
                    return Err(cli_error(&message));
                }
                self_test = true;
                continue;
            }
            if !args::is_value(word, TOP_OPTIONS) {
                extras.push(word.to_vec());
                continue;
            }
        }
        // The first word that nothing else takes is the subcommand.
        if word == b"show" || word == b"emit" {
            let name = if word == b"show" { "show" } else { "emit" };
            command = Some(parse_sub(name, &arguments[at..], &extras)?);
        } else {
            let mut message = points("argument command: invalid choice: ");
            message.extend_from_slice(&repr_text(&pytext::decode(word)));
            message.extend_from_slice(&points(" (choose from show, emit)"));
            return Err(cli_error(&message));
        }
        break;
    }
    if command.is_none() && !extras.is_empty() {
        let mut message = points("unrecognized arguments: ");
        for (index, extra) in extras.iter().enumerate() {
            if index > 0 {
                message.push(u32::from(' '));
            }
            message.extend_from_slice(&pytext::decode(extra));
        }
        return Err(cli_error(&message));
    }
    Ok(TopLevel {
        repo,
        self_test,
        command,
    })
}

pub fn run(arguments: &[&[u8]]) -> ExitCode {
    let top = match parse(arguments) {
        Ok(top) => top,
        Err(code) => return code,
    };
    if top.self_test {
        return self_test();
    }
    let Some(command) = top.command else {
        return error_json(
            &points("a command is required: show or emit (or --self-test)"),
            args::USAGE,
        );
    };
    let repo = PathBuf::from(OsString::from_vec(top.repo.clone()));
    if !fs::metadata(&repo).is_ok_and(|info| info.is_dir()) {
        let mut message = points("repo is not a directory: ");
        message.extend_from_slice(&pytext::decode(&top.repo));
        return error_json(&message, args::USAGE);
    }
    match command {
        Command::Show(given) => {
            let run_id = if given == b"latest" {
                match latest_run_id(&repo) {
                    Some(run_id) => run_id,
                    None => return error_json(&points("no event log found"), args::FAILED),
                }
            } else {
                let run_id = pytext::decode(&given);
                if !is_run_id(&run_id) {
                    let mut message = points("invalid run id: ");
                    message.extend_from_slice(&repr_text(&run_id));
                    return error_json(&message, args::USAGE);
                }
                run_id
            };
            let model = load_model(&repo, &run_id);
            let state = get_str(&model, "state").map(|state| text_of(&state));
            let _ = args::print(&pyjson::dumps_indented(&Loaded::Object(model)));
            match state.as_deref() {
                Some("empty" | "live" | "complete") => ExitCode::SUCCESS,
                _ => ExitCode::from(args::FAILED),
            }
        }
        Command::Emit(given) => {
            let decoded = |value: &Option<Vec<u8>>| value.as_ref().map(|word| pytext::decode(word));
            let fields = Fields {
                unit_id: decoded(&given.unit_id),
                subcommand: decoded(&given.subcommand),
                workbook: decoded(&given.workbook),
                record_id: decoded(&given.record_id),
                duration_ms: given.duration_ms,
                error_code: decoded(&given.error_code),
                error_summary: decoded(&given.error_summary),
                ..Fields::default()
            };
            let emitter = Emitter::decoded(&repo, pytext::decode(&given.run_id));
            if emitter.emit_points(&pytext::decode(&given.type_), &fields) {
                ExitCode::SUCCESS
            } else {
                error_json(&points("event not written"), args::FAILED)
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Self test
// ---------------------------------------------------------------------------

/// The `--self-test` run, with the script's fixed clock: the same checks, the same lines,
/// the same exit code.
fn self_test() -> ExitCode {
    let mut failures: Vec<&str> = Vec::new();
    let expect = |cond: bool, label: &'static str, failures: &mut Vec<&str>| {
        let _ = args::print(&format!("{}: {label}", if cond { "PASS" } else { "FAIL" }));
        if !cond {
            failures.push(label);
        }
    };
    let root = std::env::temp_dir().join(format!(
        "gsd-dispatch-events-self-test-{}",
        std::process::id()
    ));
    let _ = fs::remove_dir_all(&root);
    let repo = root.join("repo");
    let _ = fs::create_dir_all(&repo);
    let fixed = "2026-12-16T12:00:00Z";
    let detail = |pairs: &[(&str, i64)]| {
        Some(Loaded::Object(
            pairs
                .iter()
                .map(|(key, value)| (points(key), int(*value)))
                .collect(),
        ))
    };
    let em = Emitter::at(&repo, "run-1", fixed);
    let failed_event = |unit: &str, code: &str, summary: Text| Fields {
        unit_id: Some(points(unit)),
        error: Some((Some(points(code)), Some(summary))),
        ..Fields::default()
    };
    let written = [
        em.emit(
            "run.started",
            &Fields {
                detail: detail(&[("units", 2)]),
                ..Fields::default()
            },
        ),
        em.emit(
            "unit.bound",
            &Fields {
                unit_id: Some(points("u1")),
                subcommand: Some(points("alpha-fix")),
                workbook: Some(points("docs/a.md")),
                record_id: Some(points("run-a")),
                ..Fields::default()
            },
        ),
        em.emit(
            "unit.bound",
            &Fields {
                unit_id: Some(points("u2")),
                subcommand: Some(points("beta-build")),
                workbook: Some(points("docs/b.md")),
                record_id: Some(points("run-b")),
                ..Fields::default()
            },
        ),
        em.emit(
            "unit.started",
            &Fields {
                unit_id: Some(points("u1")),
                ..Fields::default()
            },
        ),
        em.emit(
            "unit.succeeded",
            &Fields {
                unit_id: Some(points("u1")),
                duration_ms: Some(Int::from(12)),
                ..Fields::default()
            },
        ),
        em.emit(
            "unit.failed",
            &Fields {
                unit_id: Some(points("u2")),
                error: Some((
                    Some(points("gate.fail")),
                    Some(points(&format!(
                        "\x1b[31mboom\x1b[0m {}/x.py {} {}",
                        repo.display(),
                        concat!("password", "=hunter2"),
                        concat!("sk-", "A1b2C3d4E5f6G7h8I9j0")
                    ))),
                )),
                ..Fields::default()
            },
        ),
        em.emit(
            "run.finished",
            &Fields {
                detail: detail(&[
                    ("succeeded", 1),
                    ("failed", 1),
                    ("parked", 0),
                    ("pending", 0),
                ]),
                ..Fields::default()
            },
        ),
    ];
    let model = load_model(&repo, &points("run-1"));
    let count = |key: &str| match get(&model, "counts") {
        Some(Loaded::Object(counts)) => int_digits(get(counts, key))
            .and_then(|digits| digits.parse::<i64>().ok())
            .unwrap_or(-1),
        _ => -1,
    };
    expect(
        written.iter().all(|held| *held)
            && get_str(&model, "state").as_deref() == Some(&points("complete"))
            && count("succeeded") == 1
            && count("failed") == 1
            && int_digits(get(&model, "last_seq")) == Some("7"),
        "emit + read + reduce round trip",
        &mut failures,
    );
    let log_bytes = log_path(&repo, "run-1")
        .and_then(|path| fs::read(path).ok())
        .unwrap_or_default();
    let holds = |needle: &[u8]| log_bytes.windows(needle.len()).any(|held| held == needle);
    expect(
        !holds(concat!("sk-", "A1b2C3d4E5f6G7h8I9j0").as_bytes())
            && !holds(b"hunter2")
            && !holds(repo.as_os_str().as_bytes()),
        "secret canaries and absolute repo path absent from the log",
        &mut failures,
    );
    let summary = match get(&model, "units") {
        Some(Loaded::Array(units)) if units.len() > 1 => match &units[1] {
            Loaded::Object(unit) => match get(unit, "error") {
                Some(Loaded::Object(error)) => get_str(error, "summary"),
                _ => None,
            },
            _ => None,
        },
        _ => None,
    };
    expect(
        !holds(b"\\u001b")
            && !log_bytes.contains(&0x1B)
            && summary.is_some_and(|summary| text_of(&summary).contains("?[31mboom")),
        "control characters neutralised",
        &mut failures,
    );

    let jwt = concat!(
        "eyJhbGciOiJIUzI1NiJ9",
        ".eyJzdWIiOiJzZWxmdGVzdCJ9",
        ".c2lnbmF0dXJlLWNhbmFyeQ"
    );
    let basic = "c2VsZnRlc3Q6Y2FuYXJ5";
    let em_scrub = Emitter::at(&repo, "run-scrub", fixed);
    let wrote = [
        em_scrub.emit(
            "unit.failed",
            &failed_event(
                "u1",
                "auth",
                points(&format!("Authorization: Basic {basic}")),
            ),
        ),
        em_scrub.emit(
            "unit.failed",
            &failed_event("u2", "auth", points(&format!("rejected {jwt}"))),
        ),
        em_scrub.emit(
            "unit.failed",
            &failed_event(
                "u3",
                "auth",
                points("fetch https://user:urlcanary9@example.com/x"),
            ),
        ),
    ];
    let scrub_bytes = log_path(&repo, "run-scrub")
        .and_then(|path| fs::read(path).ok())
        .unwrap_or_default();
    let scrub_holds = |needle: &[u8]| scrub_bytes.windows(needle.len()).any(|held| held == needle);
    expect(
        wrote.iter().all(|held| *held)
            && !scrub_holds(basic.as_bytes())
            && !scrub_holds(b"eyJzdWIiOiJzZWxmdGVzdCJ9"),
        "Basic auth credential and JWT scrubbed from the log",
        &mut failures,
    );
    expect(
        !scrub_holds(b"urlcanary9") && scrub_holds(b"example.com"),
        "URL userinfo credential scrubbed, host kept",
        &mut failures,
    );

    let events = read_log(&repo, &points("run-1")).events;
    let mut shuffled: Vec<Loaded> = events.clone();
    shuffled.extend(events.iter().take(3).cloned());
    shuffled.reverse();
    let again = reduce_events(&points("run-1"), &shuffled, 0, None);
    let comparable = |model: &Object| {
        model
            .iter()
            .filter(|(key, _)| **key != points("duplicates"))
            .map(|(key, value)| (key.clone(), value.clone()))
            .collect::<Object>()
    };
    expect(
        pyjson::dumps_canonical(&Loaded::Object(comparable(&again)))
            == pyjson::dumps_canonical(&Loaded::Object(comparable(&model)))
            && int_digits(get(&again, "duplicates")) == Some("3"),
        "permutation and duplication invariance",
        &mut failures,
    );

    let bad = root.join("bad");
    let _ = fs::create_dir_all(bad.join(".gsd"));
    let _ = fs::write(bad.join(".gsd").join("_events"), "not a dir");
    expect(
        !emit(&bad, "run-1", "run.started", &Fields::default())
            && !emit(&repo, "bad id", "run.started", &Fields::default())
            && !emit(&repo, "run-1", "nope", &Fields::default()),
        "failure isolation: emit returns False, never raises",
        &mut failures,
    );

    let raw_path = repo.join(".gsd").join("_events").join("run-2.jsonl");
    let first = "{\"schema_version\": 1, \"event_id\": \"run-2:1\", \"run_id\": \"run-2\", \"seq\": 1, \"type\": \"run.started\"}";
    let third = "{\"schema_version\": 1, \"event_id\": \"run-2:3\", \"run_id\": \"run-2\", \"seq\": 3, \"type\": \"run.finished\"}";
    let _ = fs::write(
        &raw_path,
        format!("{first}\n{third}\n{{\"schema_version\": 1, \"ev"),
    );
    let gap_model = load_model(&repo, &points("run-2"));
    expect(
        pyjson::dumps_canonical(&Loaded::Array(vec![Loaded::Array(vec![int(2), int(2)])]))
            == get(&gap_model, "gaps").and_then(pyjson::dumps_canonical)
            && int_digits(get(&gap_model, "invalid_lines")) == Some("1")
            && get_str(&gap_model, "state").as_deref() == Some(&points("partial")),
        "gap and truncated final line handled",
        &mut failures,
    );
    expect(
        emit(&repo, "run-2", "run.finished", &Fields::default())
            && int_digits(get(&load_model(&repo, &points("run-2")), "last_seq")) == Some("4"),
        "emit after a truncated line isolates it and continues",
        &mut failures,
    );

    let concurrent = std::thread::scope(|scope| {
        let handles: Vec<_> = (0..3)
            .map(|n| {
                let repo = repo.clone();
                scope.spawn(move || {
                    let emitter = Emitter::new(&repo, "run-3");
                    (0..5).all(|i| {
                        emitter.emit(
                            "unit.started",
                            &Fields {
                                unit_id: Some(points(&format!("w{n}-{i}"))),
                                ..Fields::default()
                            },
                        )
                    })
                })
            })
            .collect();
        handles
            .into_iter()
            .all(|handle| handle.join().unwrap_or(false))
    });
    let mut seqs: Vec<u64> = read_log(&repo, &points("run-3"))
        .events
        .iter()
        .filter_map(|event| match event {
            Loaded::Object(object) => seq_value(get(object, "seq")),
            _ => None,
        })
        .collect();
    seqs.sort_unstable();
    expect(
        concurrent && seqs == (1..=15).collect::<Vec<u64>>(),
        "concurrent emitters get unique contiguous seq",
        &mut failures,
    );

    let _ = fs::remove_dir_all(&root);
    if failures.is_empty() {
        let _ = args::print("PASS");
        ExitCode::SUCCESS
    } else {
        let _ = args::print(&format!("FAILED: {}", failures.len()));
        ExitCode::from(args::FAILED)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn scrubs_the_shapes_the_script_scrubs() {
        for (text, cleaned) in [
            (concat!("password", "=hunter2"), "[REDACTED]"),
            ("xsk-A1b2C3d4E5f6G7h8I9j0", "x[REDACTED]"),
            (
                "fetch https://user:pw@example.com/x",
                "fetch https://[REDACTED]@example.com/x",
            ),
            (
                "fetch https://git@example.com/x",
                "fetch https://git@example.com/x",
            ),
            ("Authorization: Basic abc", "[REDACTED]"),
            ("plain words", "plain words"),
        ] {
            assert_eq!(text_of(&scrub(&points(text))), cleaned, "{text}");
        }
    }

    #[test]
    fn neutralises_controls_and_formats() {
        assert_eq!(neutralise(&points("a\x1b\u{200b}b")), points("a??b"));
        assert_eq!(neutralise(&points("café")), points("café"));
    }

    #[test]
    fn tail_state_reads_the_last_seq() {
        assert_eq!(max_seq(b"{\"seq\": 3}\n{\"seq\": 9}\n", false), Some(9));
        assert_eq!(max_seq(b"{\"seq\": 3}\n{\"seq\": 9}\n", true), Some(9));
        assert_eq!(max_seq(b"{\"seq\": 3}", true), None);
        assert_eq!(max_seq(b"{\"seq\": 0}\n", false), None);
    }
}
