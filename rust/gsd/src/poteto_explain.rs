//! `poteto-explain`: the port of `omp-plugin/scripts/poteto_explain.py`. It answers, read-only and
//! with one JSON object, what `/gsd-poteto` would do with a prompt and why: the runner's dry-run
//! selection, the suite route for the effective prompt, and the lifecycle decision. Nothing is
//! written anywhere; `would_write` is always empty.

use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs;
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use regex::RegexBuilder;

use crate::argparse::{Argument, Parser, Stop, Takes};
use crate::args;
use crate::files;
use crate::lifecycle_next;
use crate::pyint;
use crate::pyjson::{self, Loaded};
use crate::pyread;
use crate::pytext;
use crate::superpowers;
use crate::tool_registry::{self, Refusal};
use crate::workbook_select;
use crate::workbook_table;

const COMMAND: &str = "gsd poteto-explain";

const HELP: &str = "usage: gsd poteto-explain [-h] [--root ROOT] [--phase PHASE] [--tool TOOL]
                          [--require-lifecycle] [--self-test] [PROMPT ...]

Explain, read-only, which /gsd-poteto tool and workbook a prompt would select.
exit codes: 0 explained; 1 parked for HITL or inconsistent; 2 usage error;
3 degraded (lifecycle unavailable)";

static PARSER: Parser = Parser {
    abbreviates: false,
    arguments: &[
        Argument::option("--root"),
        Argument::option("--phase"),
        Argument::option("--tool"),
        Argument::flag("--require-lifecycle"),
        Argument::flag("--self-test"),
        Argument::positional("prompt", Takes::Many),
    ],
    exclusive: &[],
    one_required: false,
    commands: &[],
};

const EXIT_OK: u8 = 0;
const EXIT_FINDINGS: u8 = 1;
const EXIT_USAGE: u8 = 2;
const EXIT_DEGRADED: u8 = 3;

const NAME_PATTERN: &str = "^[a-z0-9][a-z0-9_-]{0,40}$";
const PHASE_PATTERN: &str = r"^[0-9]{1,3}(\.[0-9]{1,3})?$";
const MAX_PROMPT_CHARS: usize = 4000;
const LIFECYCLE_UNAVAILABLE: &str = "lifecycle-next unavailable";
pub(crate) const FALLBACK_TOOL: &str = "workbook-select";
pub(crate) const AMBIGUITY_MARGIN: i64 = 1;
/// `suite_route.CONFIDENCE_THRESHOLD`.
pub(crate) const CONFIDENCE_THRESHOLD: i64 = 2;

/// A string as Python holds it.
type Text = Vec<u32>;

pub(crate) fn points(text: &str) -> Text {
    text.chars().map(u32::from).collect()
}

pub(crate) fn string(points: &[u32]) -> String {
    points
        .iter()
        .map(|&point| char::from_u32(point).unwrap_or('\u{fffd}'))
        .collect()
}

fn text(value: &str) -> Loaded {
    Loaded::Str(points(value))
}

fn object(entries: Vec<(&str, Loaded)>) -> Loaded {
    Loaded::Object(
        entries
            .into_iter()
            .map(|(key, value)| (points(key), value))
            .collect(),
    )
}

fn array(items: Vec<Loaded>) -> Loaded {
    Loaded::Array(items)
}

fn strings(items: &[String]) -> Loaded {
    array(items.iter().map(|item| text(item)).collect())
}

fn integer(value: i64) -> Loaded {
    Loaded::Int(value.to_string())
}

fn field<'a>(value: &'a Loaded, name: &str) -> Option<&'a Loaded> {
    tool_registry::field(value, name)
}

pub(crate) fn field_text(value: &Loaded, name: &str) -> Option<String> {
    tool_registry::text(field(value, name)).map(string)
}

pub(crate) fn as_string(value: &Loaded) -> Option<String> {
    tool_registry::text(Some(value)).map(string)
}

fn as_int(value: &Loaded) -> Option<i64> {
    match value {
        Loaded::Int(digits) => digits.parse().ok(),
        Loaded::Float(number) => Some(*number as i64),
        _ => None,
    }
}

/// `repr` of a string, as the runner's messages write one.
pub(crate) fn repr(value: &str) -> String {
    let mut quoted = Vec::new();
    pyread::quote(&points(value), &mut quoted);
    string(&quoted)
}

/// A command-line word as the runner sees it: undecodable bytes have already been through
/// `prompt.encode("utf-8", "replace")` by the time anything is scored, so each surrogate the
/// shell's decoding left becomes `?`, exactly as that encode writes it.
pub(crate) fn word(bytes: &[u8]) -> String {
    pytext::decode(bytes)
        .iter()
        .map(|&point| {
            if (0xD800..0xE000).contains(&point) {
                '?'
            } else {
                char::from_u32(point).unwrap_or('?')
            }
        })
        .collect()
}

// ---------------------------------------------------------------------------
// The registry, as `runner` reads it through `tool_registry`.
// ---------------------------------------------------------------------------

pub(crate) fn tools(registry: &Loaded) -> &[Loaded] {
    tool_registry::list(field(registry, "tools"))
}

pub(crate) fn by_name(registry: &Loaded) -> HashMap<String, &Loaded> {
    let mut map = HashMap::new();
    for tool in tools(registry) {
        if let Some(name) = field_text(tool, "name") {
            map.insert(name, tool);
        }
    }
    map
}

fn sorted_names(registry: &Loaded) -> Vec<String> {
    let mut names: Vec<String> = by_name(registry).into_keys().collect();
    names.sort();
    names
}

/// `runner._tool_workbook`: the one workbook bound for a tool, its sole registry leg, else null.
pub(crate) fn tool_workbook(tool: &Loaded) -> Loaded {
    let playbooks = field(tool, "verification")
        .map(|verification| tool_registry::list(field(verification, "playbooks")))
        .unwrap_or(&[]);
    if playbooks.len() == 1 {
        playbooks[0].clone()
    } else {
        Loaded::Null
    }
}

pub(crate) fn tool_entry(tool: &Loaded) -> Loaded {
    field(tool, "suite_entry").cloned().unwrap_or(Loaded::Null)
}

// ---------------------------------------------------------------------------
// `difflib`, for `runner.near_miss`: SequenceMatcher ratios and close matches.
// ---------------------------------------------------------------------------

fn calculate_ratio(matches: usize, length: usize) -> f64 {
    if length == 0 {
        1.0
    } else {
        2.0 * matches as f64 / length as f64
    }
}

/// `difflib.SequenceMatcher` with no junk function and autojunk on, over code points.
struct SequenceMatcher {
    a: Vec<char>,
    b: Vec<char>,
    b2j: HashMap<char, Vec<usize>>,
}

impl SequenceMatcher {
    fn new(a: Vec<char>, b: Vec<char>) -> Self {
        let mut b2j: HashMap<char, Vec<usize>> = HashMap::new();
        for (index, &item) in b.iter().enumerate() {
            b2j.entry(item).or_default().push(index);
        }
        // Popular elements are purged from b2j; with no junk set they still extend a match.
        if b.len() >= 200 {
            let test = b.len() / 100 + 1;
            b2j.retain(|_, indices| indices.len() <= test);
        }
        Self { a, b, b2j }
    }

    fn longest_match(
        &self,
        alo: usize,
        ahi: usize,
        blo: usize,
        bhi: usize,
    ) -> (usize, usize, usize) {
        let (mut besti, mut bestj, mut bestsize) = (alo, blo, 0usize);
        let mut j2len: HashMap<usize, usize> = HashMap::new();
        for i in alo..ahi {
            let mut newj2len: HashMap<usize, usize> = HashMap::new();
            if let Some(indices) = self.b2j.get(&self.a[i]) {
                for &j in indices {
                    if j < blo {
                        continue;
                    }
                    if j >= bhi {
                        break;
                    }
                    let size = if j == 0 {
                        1
                    } else {
                        j2len.get(&(j - 1)).copied().unwrap_or(0) + 1
                    };
                    newj2len.insert(j, size);
                    if size > bestsize {
                        besti = i + 1 - size;
                        bestj = j + 1 - size;
                        bestsize = size;
                    }
                }
            }
            j2len = newj2len;
        }
        while besti > alo && bestj > blo && self.a[besti - 1] == self.b[bestj - 1] {
            besti -= 1;
            bestj -= 1;
            bestsize += 1;
        }
        while besti + bestsize < ahi
            && bestj + bestsize < bhi
            && self.a[besti + bestsize] == self.b[bestj + bestsize]
        {
            bestsize += 1;
        }
        (besti, bestj, bestsize)
    }

    /// The total size of the matching blocks; adjacent blocks collapse without changing it.
    fn matches(&self) -> usize {
        let mut total = 0;
        let mut queue = vec![(0, self.a.len(), 0, self.b.len())];
        while let Some((alo, ahi, blo, bhi)) = queue.pop() {
            let (i, j, size) = self.longest_match(alo, ahi, blo, bhi);
            if size > 0 {
                total += size;
                if alo < i && blo < j {
                    queue.push((alo, i, blo, j));
                }
                if i + size < ahi && j + size < bhi {
                    queue.push((i + size, ahi, j + size, bhi));
                }
            }
        }
        total
    }

    fn ratio(&self) -> f64 {
        calculate_ratio(self.matches(), self.a.len() + self.b.len())
    }

    fn real_quick_ratio(&self) -> f64 {
        calculate_ratio(self.a.len().min(self.b.len()), self.a.len() + self.b.len())
    }

    fn quick_ratio(&self) -> f64 {
        let mut full: HashMap<char, i64> = HashMap::new();
        for &item in &self.b {
            *full.entry(item).or_default() += 1;
        }
        let mut avail: HashMap<char, i64> = HashMap::new();
        let mut matches = 0usize;
        for &item in &self.a {
            let number = if let Some(&left) = avail.get(&item) {
                left
            } else {
                full.get(&item).copied().unwrap_or(0)
            };
            avail.insert(item, number - 1);
            if number > 0 {
                matches += 1;
            }
        }
        calculate_ratio(matches, self.a.len() + self.b.len())
    }
}

/// `difflib.get_close_matches(word, names, n=len(names), cutoff=0.8)`: every name that passes, in
/// the order given (the caller re-sorts by ratio, as `near_miss` does).
fn close_matches(word: &str, names: &[String]) -> Vec<String> {
    let wanted: Vec<char> = word.chars().collect();
    let mut found = Vec::new();
    for name in names {
        let matcher = SequenceMatcher::new(name.chars().collect(), wanted.clone());
        if matcher.real_quick_ratio() >= 0.8
            && matcher.quick_ratio() >= 0.8
            && matcher.ratio() >= 0.8
        {
            found.push(name.clone());
        }
    }
    found
}

fn ratio(name: &str, word: &str) -> f64 {
    SequenceMatcher::new(name.chars().collect(), word.chars().collect()).ratio()
}

// ---------------------------------------------------------------------------
// Selection: `runner.score_tool`, `_first_token_hit`, `near_miss`, `select_tool`.
// ---------------------------------------------------------------------------

/// `runner._collapsed_name_text`: `re.sub(r"[-\s]+", "-", text.lower())`.
fn collapsed(text: &str) -> String {
    let mut out = String::new();
    let mut in_run = false;
    for item in pytext::lower(text).chars() {
        if item == '-' || pytext::is_space(item) {
            if !in_run {
                out.push('-');
                in_run = true;
            }
        } else {
            out.push(item);
            in_run = false;
        }
    }
    out
}

/// `runner._bare_name_hits`: (extended, hyphen) bare-name tests for a tool name. The extended
/// pattern is `(?<![\w-])part[- ]part(?![\w-])` over the lowered text, matched here by hand
/// because the `regex` crate has no lookarounds; its parts are literals, so a scan is exact.
fn bare_name_hits(text: &str, name: &str) -> (bool, bool) {
    let lowered = pytext::lower(text);
    let chars: Vec<char> = lowered.chars().collect();
    let lowered_name = pytext::lower(name);
    let parts: Vec<Vec<char>> = lowered_name
        .split('-')
        .map(|part| part.chars().collect())
        .collect();
    let boundary = |at: usize| at == 0 || !(pytext::is_word(chars[at - 1]) || chars[at - 1] == '-');
    let extended = (0..chars.len()).any(|start| {
        if !boundary(start) {
            return false;
        }
        let mut at = start;
        for (index, part) in parts.iter().enumerate() {
            if index > 0 {
                if !matches!(chars.get(at), Some('-' | ' ')) {
                    return false;
                }
                at += 1;
            }
            if chars.get(at..at + part.len()) != Some(part.as_slice()) {
                return false;
            }
            at += part.len();
        }
        chars
            .get(at)
            .is_none_or(|&item| !pytext::is_word(item) && item != '-')
    });
    let hyphen = RegexBuilder::new(&format!(r"\b{}\b", regex::escape(name)))
        .case_insensitive(true)
        .build()
        .is_ok_and(|pattern| pattern.is_match(text));
    (extended, hyphen)
}

/// `runner.score_tool`: (score, cues matched) for one tool against a prompt.
pub(crate) fn score_tool(text: &str, tool: &Loaded) -> (i64, Vec<String>) {
    let head = workbook_select::cue_head_text(text);
    let name = field_text(tool, "name").unwrap_or_default();
    let (extended_hit, hyphen_hit) = bare_name_hits(text, &name);
    let name_hit = extended_hit || hyphen_hit;
    let lowered_name = pytext::lower(&name);
    let mut score: i64 = 0;
    let mut matched: Vec<String> = Vec::new();
    let suite_entry = field_text(tool, "suite_entry");
    let is_entry = suite_entry
        .as_deref()
        .is_some_and(|entry| workbook_table::ENTRIES.iter().any(|row| row.name == entry));
    if let (Some(entry), true) = (suite_entry.as_deref(), is_entry) {
        // The bare pattern of the entry, or nothing where the entry is `fallback` (which has none).
        let bare = (entry != "fallback").then(|| format!(r"\b{}\b", entry.replace('-', r"\-")));
        for hit in workbook_select::entry_hits(text, entry) {
            if name_hit
                && bare.as_deref() != Some(hit.pattern)
                && collapsed(&hit.group) == lowered_name
            {
                continue;
            }
            score += i64::from(hit.weight);
            matched.push(format!("suite:{}", hit.pattern));
        }
        if extended_hit && !hyphen_hit {
            score += 5;
            matched.push(format!("name:{name}"));
        }
    } else if extended_hit {
        score += 5;
        matched.push(format!("name:{name}"));
    }
    for cue in tool_registry::list(field(tool, "cues")) {
        let Loaded::Array(parts) = cue else { continue };
        let (Some(pattern), Some(weight), Some(family)) = (
            parts.first().and_then(as_string),
            parts.get(1).and_then(as_int),
            parts.get(2).and_then(as_string),
        ) else {
            continue;
        };
        let found = RegexBuilder::new(&pattern)
            .case_insensitive(true)
            .build()
            .ok()
            .and_then(|regex| regex.find(&head).map(|hit| hit.as_str().to_owned()));
        let Some(group) = found else { continue };
        if extended_hit && collapsed(&group) == lowered_name {
            continue;
        }
        score += weight;
        matched.push(format!("cue:{family}:{pattern}"));
    }
    (score, matched)
}

/// The first whitespace-delimited field of a prompt and the rest, as `str.split(None, 1)` reads
/// them: (field, remainder with its leading whitespace already gone), or nothing for a blank
/// prompt.
fn first_field(prompt: &str) -> Option<(String, String)> {
    let chars: Vec<char> = prompt.chars().collect();
    let start = chars.iter().position(|&item| !pytext::is_space(item))?;
    let end = chars[start..]
        .iter()
        .position(|&item| pytext::is_space(item))
        .map_or(chars.len(), |at| start + at);
    let rest = chars[end..]
        .iter()
        .skip_while(|&&item| pytext::is_space(item))
        .collect();
    Some((chars[start..end].iter().collect(), rest))
}

/// The token both `_first_token_hit` and `near_miss` normalise to: (token, was slashed, remainder).
fn normalised_token(prompt: &str) -> Option<(String, bool, String)> {
    let (field, remainder) = first_field(prompt)?;
    let slashed = field.starts_with('/');
    let raw = if slashed { &field[1..] } else { &field };
    let token = pytext::lower(raw)
        .trim_end_matches([':', ';', ','])
        .to_owned();
    Some((token, slashed, remainder))
}

fn lstrip(text: &str) -> &str {
    let at = text
        .char_indices()
        .find(|(_, item)| !pytext::is_space(*item))
        .map_or(text.len(), |(at, _)| at);
    &text[at..]
}

/// `runner._first_token_hit`: (tool, effective prompt) where the first token names a tool.
pub(crate) fn first_token_hit<'a>(
    by_name: &HashMap<String, &'a Loaded>,
    prompt: &str,
) -> Option<(&'a Loaded, String)> {
    let (token, _, remainder) = normalised_token(prompt)?;
    let tool = by_name.get(&token)?;
    let rest = lstrip(remainder.strip_prefix(':').unwrap_or(&remainder));
    Some((tool, rest.to_owned()))
}

/// `^[a-z0-9]+(?:[-_][a-z0-9]+)+$`, the near-miss slug shape.
fn is_slug(token: &str) -> bool {
    let chars: Vec<char> = token.chars().collect();
    let word = |item: char| item.is_ascii_lowercase() || item.is_ascii_digit();
    let mut at = 0;
    let mut groups = 0;
    while at < chars.len() && word(chars[at]) {
        at += 1;
    }
    if at == 0 {
        return false;
    }
    while at < chars.len() {
        if !matches!(chars[at], '-' | '_') {
            return false;
        }
        at += 1;
        let start = at;
        while at < chars.len() && word(chars[at]) {
            at += 1;
        }
        if at == start {
            return false;
        }
        groups += 1;
    }
    groups > 0
}

/// `^[a-z0-9][a-z0-9_-]*$`, the near-miss slashed slug shape.
fn is_slash_slug(token: &str) -> bool {
    let mut chars = token.chars();
    let first = chars.next();
    first.is_some_and(|item| item.is_ascii_lowercase() || item.is_ascii_digit())
        && chars.all(|item| {
            item.is_ascii_lowercase() || item.is_ascii_digit() || matches!(item, '-' | '_')
        })
}

/// `runner.near_miss`: a first token that looks like a mistyped registered name, if one is there.
pub(crate) fn near_miss(by_name: &HashMap<String, &Loaded>, prompt: &str) -> Option<Loaded> {
    let (token, slashed, _) = normalised_token(prompt)?;
    if token.is_empty() || by_name.contains_key(&token) {
        return None;
    }
    if !(is_slug(&token) || (slashed && is_slash_slug(&token))) {
        return None;
    }
    let norm = token.replace('_', "-");
    let mut names: Vec<String> = by_name.keys().cloned().collect();
    names.sort();
    let report = |reason: &str, suggestions: Vec<String>| {
        object(vec![
            ("token", text(&token)),
            ("reason", text(reason)),
            ("suggestions", strings(&suggestions)),
        ])
    };
    if norm != token && by_name.contains_key(&norm) {
        return Some(report("separator", vec![norm]));
    }
    if norm.chars().count() >= 4 {
        let prefixed: Vec<String> = names
            .iter()
            .filter(|name| name.starts_with(&norm) && **name != norm)
            .take(3)
            .cloned()
            .collect();
        if !prefixed.is_empty() {
            return Some(report("prefix", prefixed));
        }
    }
    let close = close_matches(&norm, &names);
    if close.is_empty() {
        return None;
    }
    let mut scored: Vec<(f64, String)> = close
        .into_iter()
        .map(|name| (ratio(&name, &norm), name))
        .collect();
    scored.sort_by(|a, b| {
        b.0.partial_cmp(&a.0)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| a.1.cmp(&b.1))
    });
    let suggestions: Vec<String> = scored.into_iter().take(3).map(|(_, name)| name).collect();
    Some(report("typo", suggestions))
}

const PROGRAMME_SCOPE_MARKERS: &[&str] = &[
    r"\bprogram\s+(our|the)\s+codebases?\b",
    r"\bphases?\s+on\s+outstanding\s+milestones?\b",
];
const PROGRAMME_MARKERS: &[&str] = &[
    r"\blinear\s+issues?\b",
    r"\bsub[- ]issues?\b",
    r"\bnotion\b",
    r"\bhitl\b",
    r"\bblocking\s+questions?\b",
    r"\bcatalogue\b|\bcatalog\b",
    r"\bslash\s+command\b",
    r"\bsubcommands?\b",
];
const PROGRAMME_MARKER_THRESHOLD: usize = 3;

/// `runner._programme_markers`: the matched commissioning markers of a programme-shaped prompt.
pub(crate) fn programme_markers(text: &str) -> Vec<String> {
    let hits = |patterns: &[&str]| -> Vec<String> {
        patterns
            .iter()
            .filter(|pattern| {
                RegexBuilder::new(pattern)
                    .case_insensitive(true)
                    .build()
                    .is_ok_and(|regex| regex.is_match(text))
            })
            .map(|pattern| (*pattern).to_owned())
            .collect()
    };
    let scope = hits(PROGRAMME_SCOPE_MARKERS);
    let support = hits(PROGRAMME_MARKERS);
    if scope.is_empty() || scope.len() + support.len() < PROGRAMME_MARKER_THRESHOLD {
        return Vec::new();
    }
    scope.into_iter().chain(support).collect()
}

/// `runner._materially_different`.
pub(crate) fn materially_different(a: &Loaded, b: &Loaded) -> bool {
    field_text(a, "kind") != field_text(b, "kind")
        || field_text(a, "subagent") != field_text(b, "subagent")
}

/// A selection as `_select_tool` builds it, before it becomes JSON.
struct Selection {
    mode: String,
    tool: Option<String>,
    score: Option<i64>,
    cues_matched: Vec<String>,
    rivals: Vec<Loaded>,
    rationale: String,
    /// Absent only from the programme-shaped park, which has no route at all.
    effective_prompt: Option<String>,
    entry: Loaded,
    workbook: Loaded,
    candidates: Option<Vec<Loaded>>,
    reason: Option<String>,
    question: Option<String>,
    warnings: Option<Vec<String>>,
    near_miss: Option<Loaded>,
}

impl Selection {
    fn to_loaded(&self) -> Loaded {
        let mut entries: Vec<(&str, Loaded)> = vec![
            ("cues_matched", strings(&self.cues_matched)),
            ("mode", text(&self.mode)),
            ("rationale", text(&self.rationale)),
            ("rivals", array(self.rivals.clone())),
            ("score", self.score.map_or(Loaded::Null, integer)),
            ("tool", self.tool.as_deref().map_or(Loaded::Null, text)),
        ];
        if let Some(candidates) = &self.candidates {
            entries.push(("candidates", array(candidates.clone())));
        }
        if let Some(reason) = &self.reason {
            entries.push(("reason", text(reason)));
        }
        if let Some(question) = &self.question {
            entries.push(("question", text(question)));
        }
        if let Some(effective) = &self.effective_prompt {
            entries.push(("effective_prompt", text(effective)));
            entries.push(("entry", self.entry.clone()));
            entries.push(("workbook", self.workbook.clone()));
        }
        if let Some(warnings) = &self.warnings {
            entries.push(("warnings", strings(warnings)));
        }
        if let Some(near) = &self.near_miss {
            entries.push(("near_miss", near.clone()));
        }
        object(entries)
    }
}

fn base_selection(mode: &str) -> Selection {
    Selection {
        mode: mode.to_owned(),
        tool: None,
        score: None,
        cues_matched: Vec::new(),
        rivals: Vec::new(),
        rationale: String::new(),
        effective_prompt: None,
        entry: Loaded::Null,
        workbook: Loaded::Null,
        candidates: None,
        reason: None,
        question: None,
        warnings: None,
        near_miss: None,
    }
}

/// `runner._select_tool`.
fn select_tool_inner(registry: &Loaded, prompt: &str, explicit: Option<&str>) -> Selection {
    let by_name = by_name(registry);
    if let Some(explicit) = explicit
        && let Some(tool) = by_name.get(explicit)
    {
        let name = field_text(tool, "name").unwrap_or_default();
        let mut selection = base_selection("explicit");
        selection.tool = Some(name.clone());
        selection.cues_matched = vec![format!("name:{name}")];
        selection.rationale = format!(
            "explicitly named subcommand {} always wins over autonomous selection",
            repr(&name)
        );
        selection.effective_prompt = Some(prompt.to_owned());
        selection.entry = tool_entry(tool);
        selection.workbook = tool_workbook(tool);
        return selection;
    }
    if let Some((tool, remainder)) = first_token_hit(&by_name, prompt) {
        let name = field_text(tool, "name").unwrap_or_default();
        let mut selection = base_selection("explicit_first_token");
        selection.tool = Some(name.clone());
        selection.cues_matched = vec![format!("first_token:{name}")];
        selection.rationale = format!(
            "first token names subcommand {}; explicit first token always wins",
            repr(&name)
        );
        selection.effective_prompt = Some(remainder);
        selection.entry = tool_entry(tool);
        selection.workbook = tool_workbook(tool);
        return selection;
    }
    let markers = programme_markers(prompt);
    if !markers.is_empty() {
        let mut selection = base_selection("parked");
        selection.cues_matched = markers
            .iter()
            .map(|pattern| format!("programme:{pattern}"))
            .collect();
        selection.candidates = Some(Vec::new());
        selection.reason = Some("programme-shaped-prompt".to_owned());
        selection.question = Some(
            "This prompt commissions a programme of work (tracked phases, catalogue scope, \
             multi-step mechanics), not a single tool run. How should it be handled -- as a \
             programme, or narrowed to one named tool?"
                .to_owned(),
        );
        selection.rationale = format!(
            "programme-shaped prompt: {} distinct commissioning markers at or above the \
             threshold {PROGRAMME_MARKER_THRESHOLD} with a programme-scope marker; parking for \
             a human decision instead of letting task vocabulary pick a single tool",
            markers.len()
        );
        return selection;
    }
    let mut scored: Vec<(i64, usize, &Loaded, Vec<String>)> = Vec::new();
    for (index, tool) in tools(registry).iter().enumerate() {
        if field_text(tool, "name").as_deref() == Some(FALLBACK_TOOL) {
            continue;
        }
        let (score, matched) = score_tool(prompt, tool);
        scored.push((score, index, tool, matched));
    }
    scored.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| a.1.cmp(&b.1)));
    if scored.is_empty() || scored[0].0 < CONFIDENCE_THRESHOLD {
        let best = scored.first().map_or(0, |top| top.0);
        let fallback = by_name.get(FALLBACK_TOOL).copied();
        let mut selection = base_selection("fallback");
        selection.tool = Some(FALLBACK_TOOL.to_owned());
        selection.score = Some(best);
        selection.cues_matched = scored.first().map_or_else(Vec::new, |top| top.3.clone());
        selection.rationale = format!(
            "best autonomous score {best} is below the router confidence threshold \
             {CONFIDENCE_THRESHOLD}; falling back to {FALLBACK_TOOL} (workbook selection), \
             as the suite router does"
        );
        selection.effective_prompt = Some(prompt.to_owned());
        selection.entry = fallback.map_or(Loaded::Null, tool_entry);
        selection.workbook = fallback.map_or(Loaded::Null, tool_workbook);
        return selection;
    }
    let (best_score, _, best_tool, best_matched) = &scored[0];
    let best_score = *best_score;
    let mut rivals: Vec<Loaded> = Vec::new();
    for (score, _, tool, matched) in &scored[1..] {
        if *score >= CONFIDENCE_THRESHOLD
            && best_score - score <= AMBIGUITY_MARGIN
            && materially_different(best_tool, tool)
        {
            rivals.push(object(vec![
                ("tool", text(&field_text(tool, "name").unwrap_or_default())),
                ("score", integer(*score)),
                ("cues_matched", strings(matched)),
            ]));
        }
    }
    if !rivals.is_empty() {
        let mut candidates = vec![object(vec![
            (
                "tool",
                text(&field_text(best_tool, "name").unwrap_or_default()),
            ),
            ("score", integer(best_score)),
            ("cues_matched", strings(best_matched)),
        ])];
        candidates.extend(rivals.iter().cloned());
        let mut selection = base_selection("parked");
        selection.score = Some(best_score);
        selection.cues_matched = best_matched.clone();
        selection.rivals = rivals;
        selection.candidates = Some(candidates);
        selection.reason = Some("ambiguous-selection".to_owned());
        selection.question = Some(format!(
            "Which tool should run? Candidates scored within {AMBIGUITY_MARGIN} of each \
             other and differ materially."
        ));
        selection.rationale = format!(
            "materially different tools scored within {AMBIGUITY_MARGIN} of each other; \
             parking for a human decision instead of guessing"
        );
        selection.effective_prompt = Some(prompt.to_owned());
        selection.entry = Loaded::Null;
        selection.workbook = Loaded::Null;
        return selection;
    }
    let mut selection = base_selection("autonomous");
    selection.tool = field_text(best_tool, "name");
    selection.score = Some(best_score);
    selection.cues_matched = best_matched.clone();
    selection.rivals = rivals;
    selection.rationale = format!(
        "highest router/cue score {best_score} at or above threshold \
         {CONFIDENCE_THRESHOLD}, with no materially different rival within {AMBIGUITY_MARGIN}"
    );
    selection.effective_prompt = Some(prompt.to_owned());
    selection.entry = tool_entry(best_tool);
    selection.workbook = tool_workbook(best_tool);
    selection
}

/// `runner.select_tool` with `strict_first_token` off, as `dispatch` is called from here.
fn select_tool(registry: &Loaded, prompt: &str, explicit: Option<&str>) -> Selection {
    let mut selection = select_tool_inner(registry, prompt, explicit);
    if explicit.is_some() || selection.mode == "explicit_first_token" {
        return selection;
    }
    let by_name = by_name(registry);
    let Some(near) = near_miss(&by_name, prompt) else {
        return selection;
    };
    let token = field_text(&near, "token").unwrap_or_default();
    let suggestions: Vec<String> = tool_registry::list(field(&near, "suggestions"))
        .iter()
        .filter_map(as_string)
        .collect();
    let head = format!(
        "first token '{token}' is not a registered subcommand; did you mean {}? ",
        suggestions.join(", ")
    );
    selection.warnings = Some(vec![format!(
        "{head}Routing continued autonomously (mode {}); pass --tool NAME to be explicit, \
         or --strict-first-token to make this an error.",
        selection.mode
    )]);
    selection.near_miss = Some(near);
    selection
}

// ---------------------------------------------------------------------------
// `runner.dispatch(..., dry_run=True)`: the lock scan and the work-order preview.
// ---------------------------------------------------------------------------

const TERMINAL: &[&str] = &["done", "blocked", "failed"];
const TRANSITIONS: &[(&str, &[&str])] = &[
    ("selected", &["running", "blocked", "failed", "parked-hitl"]),
    (
        "running",
        &["verifying", "blocked", "failed", "parked-hitl"],
    ),
    ("verifying", &["done", "running", "blocked", "failed"]),
    ("parked-hitl", &["running", "blocked", "failed"]),
    ("done", &[]),
    ("blocked", &[]),
    ("failed", &[]),
];

/// `runner._holder_info`.
fn holder_info(record: &Loaded) -> Loaded {
    let last = match field(record, "transitions") {
        Some(Loaded::Array(items)) => items.last().cloned().unwrap_or(Loaded::Null),
        _ => Loaded::Null,
    };
    let status = field(record, "status").cloned().unwrap_or(Loaded::Null);
    let next = match &status {
        Loaded::Str(found) => {
            let name = string(found);
            TRANSITIONS
                .iter()
                .find(|(state, _)| *state == name)
                .map_or_else(Vec::new, |(_, allowed)| {
                    allowed.iter().map(|state| text(state)).collect()
                })
        }
        _ => Vec::new(),
    };
    object(vec![
        (
            "run_id",
            field(record, "run_id").cloned().unwrap_or(Loaded::Null),
        ),
        (
            "tool",
            field(record, "tool").cloned().unwrap_or(Loaded::Null),
        ),
        ("status", status),
        ("last_transition", last),
        ("next_allowed", array(next)),
    ])
}

/// `runner._lock_holders`: non-terminal records for the given tools under `<root>/.gsd`.
fn lock_holders(root: &Path, names: &HashSet<String>) -> Vec<Loaded> {
    let mut holders = Vec::new();
    let base = root.join(".gsd");
    let base = fs::canonicalize(&base).unwrap_or(base);
    if !base.exists() {
        return holders;
    }
    let mut paths: Vec<PathBuf> = Vec::new();
    if let Ok(entries) = fs::read_dir(&base) {
        for entry in entries.flatten() {
            let runs = entry.path().join("runs");
            if let Ok(files) = fs::read_dir(&runs) {
                for file in files.flatten() {
                    let path = file.path();
                    if path
                        .file_name()
                        .is_some_and(|name| name.as_bytes().ends_with(b".json"))
                    {
                        paths.push(path);
                    }
                }
            }
        }
    }
    paths.sort_by(|a, b| a.as_os_str().as_bytes().cmp(b.as_os_str().as_bytes()));
    for path in paths {
        let Ok(bytes) = fs::read(&path) else { continue };
        let Ok(decoded) = String::from_utf8(bytes) else {
            continue;
        };
        let Ok(record) = pyjson::loads(&points(&decoded)) else {
            continue;
        };
        if !matches!(record, Loaded::Object(_)) {
            continue;
        }
        let Some(tool) = field_text(&record, "tool") else {
            continue;
        };
        if !names.contains(&tool) {
            continue;
        }
        if let Some(Loaded::Str(status)) = field(&record, "status")
            && TERMINAL.contains(&string(status).as_str())
        {
            continue;
        }
        holders.push(holder_info(&record));
    }
    holders
}

/// `runner._superpowers_skills`: the overlay's worker skills for a tool, or none where the
/// overlay is absent, off, or malformed.
fn superpowers_skills(root: &Path, tool: &Loaded) -> Vec<Loaded> {
    let Ok((Some(overlay), _)) = superpowers::load(root) else {
        return Vec::new();
    };
    let Some(name) = tool_registry::text(field(tool, "name")) else {
        return Vec::new();
    };
    overlay
        .skills_for(name)
        .into_iter()
        .map(|skill| Loaded::Str(skill.to_vec()))
        .collect()
}

/// `runner._work_order_preview`: the work order a real dispatch would return, minus the run id
/// and record path that only a real dispatch mints.
fn work_order_preview(tool: &Loaded, superpowers: &[Loaded]) -> Loaded {
    let get = |key: &str| field(tool, key).cloned().unwrap_or(Loaded::Null);
    object(vec![
        ("tool", get("name")),
        ("workbook", tool_workbook(tool)),
        ("kind", get("kind")),
        ("workflow", get("workflow")),
        ("subagent", get("subagent")),
        ("skills", get("skills")),
        ("superpowers", array(superpowers.to_vec())),
        ("entry_point", get("entry_point")),
        ("verification", get("verification")),
        ("termination", get("termination")),
        ("failure", get("failure")),
        ("state_dir", get("state_dir")),
    ])
}

/// `runner.dispatch` with `dry_run=True`: (exit code, result) with nothing persisted or logged.
fn dispatch_dry_run(
    root: &Path,
    registry: &Loaded,
    prompt: &str,
    explicit: Option<&str>,
) -> (i64, BTreeMap<Text, Loaded>) {
    let selection = select_tool(registry, prompt, explicit);
    let mut result: BTreeMap<Text, Loaded> = BTreeMap::new();
    if selection.mode == "parked" {
        let reason = selection
            .reason
            .clone()
            .unwrap_or_else(|| "ambiguous-selection".to_owned());
        let question = selection.question.clone().unwrap_or_else(|| {
            format!(
                "Which tool should run? Candidates scored within {AMBIGUITY_MARGIN} of each \
                 other and differ materially."
            )
        });
        let candidates = selection.candidates.clone().unwrap_or_default();
        let names: HashSet<String> = candidates
            .iter()
            .filter_map(|candidate| field_text(candidate, "tool"))
            .collect();
        let holders = lock_holders(root, &names);
        result.insert(points("selection"), selection.to_loaded());
        result.insert(
            points("hitl"),
            object(vec![
                ("action", text("yield")),
                ("needs", text("human-decision")),
                ("reason", text(&reason)),
                ("prompt", text(prompt)),
                ("candidates", array(candidates)),
                ("question", text(&question)),
            ]),
        );
        result.insert(points("lock_holders"), array(holders));
        return (3, result);
    }
    let by_name = by_name(registry);
    let tool = selection
        .tool
        .as_deref()
        .and_then(|name| by_name.get(name).copied());
    if let Some(tool) = tool {
        let skills = superpowers_skills(root, tool);
        let holders = lock_holders(
            root,
            &HashSet::from([selection.tool.clone().unwrap_or_default()]),
        );
        result.insert(
            points("work_order_preview"),
            work_order_preview(tool, &skills),
        );
        result.insert(points("lock_holders"), array(holders));
    }
    result.insert(points("selection"), selection.to_loaded());
    let code = if selection.mode == "fallback" { 1 } else { 0 };
    (code, result)
}

/// The script's `selection_view`: the selection plus the dispatch exit code and the dry-run
/// extras, marked as persisting nothing.
fn selection_view(code: i64, result: &BTreeMap<Text, Loaded>) -> Loaded {
    let Some(Loaded::Object(mut view)) = result.get(&points("selection")).cloned() else {
        return Loaded::Null;
    };
    view.insert(points("dispatch_exit"), integer(code));
    for key in ["hitl", "lock_holders", "work_order_preview"] {
        if let Some(value) = result.get(&points(key)) {
            view.insert(points(key), value.clone());
        }
    }
    view.insert(points("would_persist"), Loaded::Bool(false));
    Loaded::Object(view)
}

// ---------------------------------------------------------------------------
// The workbook and lifecycle decisions, and the payload itself.
// ---------------------------------------------------------------------------

/// The script's `workbook_decision`: `suite_route.route_with_selection` for the effective prompt.
fn workbook_decision(prompt: &str, selection: &Loaded) -> (Loaded, Vec<String>) {
    let effective = match field(selection, "effective_prompt") {
        Some(Loaded::Str(found)) if !found.is_empty() => string(found),
        _ => prompt.to_owned(),
    };
    let routed = workbook_select::select(&effective);
    let entry_key = routed.entry;
    let entry_row =
        entry_key.and_then(|name| workbook_table::ENTRIES.iter().find(|row| row.name == name));
    let mut problems: Vec<String> = Vec::new();
    let mut agrees = Loaded::Null;
    if let (Some(Loaded::Str(selected)), Some(key)) = (field(selection, "entry"), entry_key)
        && !selected.is_empty()
        && key != "fallback"
    {
        let is = string(selected) == key;
        agrees = Loaded::Bool(is);
        if field_text(selection, "mode").as_deref() == Some("autonomous") && !is {
            problems.push(format!(
                "selection entry {} disagrees with workbook route {}",
                repr(&string(selected)),
                repr(key)
            ));
        }
    }
    let decision = object(vec![
        ("agrees_with_selection", agrees),
        (
            "candidates",
            array(routed.candidates.iter().map(|name| text(name)).collect()),
        ),
        (
            "done_check",
            entry_row.map_or(Loaded::Null, |row| text(row.done_check)),
        ),
        ("entry", entry_key.map_or(Loaded::Null, text)),
        ("mode", text(routed.mode)),
        ("rationale", text(&routed.rationale)),
        (
            "scores",
            array(
                routed
                    .scores
                    .iter()
                    .map(|(name, score)| {
                        object(vec![
                            ("entry", text(name)),
                            ("score", integer(i64::from(*score))),
                        ])
                    })
                    .collect(),
            ),
        ),
        (
            "workbook",
            entry_row.map_or(Loaded::Null, |row| text(row.workbook)),
        ),
    ]);
    (decision, problems)
}

/// The script's `lifecycle_decision`: lifecycle-next's read-only decision, or (none, notes,
/// degraded) where it can't be had. The port carries lifecycle-next inside it, so the sibling is
/// always loadable; a root it cannot observe degrades, as a sibling that raises would.
fn lifecycle_decision(
    root: &Path,
    phase: Option<&str>,
    selection: &Loaded,
    names: &[String],
) -> (Option<Loaded>, Vec<String>, bool) {
    let phase_int =
        phase.and_then(|phase| pyint::parse(phase.split('.').next().unwrap_or("").as_bytes()));
    let explicit = matches!(
        field_text(selection, "mode").as_deref(),
        Some("explicit" | "explicit_first_token")
    );
    let sub: Option<Text> = if explicit {
        tool_registry::text(field(selection, "tool")).map(<[u32]>::to_vec)
    } else {
        None
    };
    let valid: Vec<Loaded> = names.iter().map(|name| text(name)).collect();
    let observation = match lifecycle_next::observe(root) {
        Ok(observation) => observation,
        Err(_) => {
            return (
                None,
                vec!["lifecycle-next failed: OSError".to_owned()],
                true,
            );
        }
    };
    let decision = lifecycle_next::select(&observation, phase_int.as_ref(), sub.as_deref(), &valid);
    (
        Some(Loaded::Object(decision.record().clone())),
        Vec::new(),
        false,
    )
}

/// The script's `explain`: the payload and its exit code. Performs no writes.
fn explain(
    root: &Path,
    registry: &Loaded,
    prompt: &str,
    phase: Option<&str>,
    tool: Option<&str>,
    require_lifecycle: bool,
) -> (u8, Loaded) {
    let (code, result) = dispatch_dry_run(root, registry, prompt, tool);
    let selection = selection_view(code, &result);
    let (workbook, mut problems) = workbook_decision(prompt, &selection);
    let names = sorted_names(registry);
    let (lifecycle, notes, degraded) = lifecycle_decision(root, phase, &selection, &names);
    if field_text(&selection, "mode").as_deref() == Some("parked") {
        problems.push(
            "selection parks for HITL: ambiguous between materially different tools".to_owned(),
        );
    }
    if let Some(Loaded::Object(found)) = &lifecycle
        && matches!(found.get(&points("state")), Some(Loaded::Str(state)) if string(state) == "inconsistent")
    {
        problems.push("lifecycle state is inconsistent".to_owned());
    }
    let payload = object(vec![
        ("lifecycle", lifecycle.unwrap_or(Loaded::Null)),
        ("notes", strings(&notes)),
        ("phase", phase.map_or(Loaded::Null, text)),
        ("problems", strings(&problems)),
        ("schema_version", integer(1)),
        ("selection", selection),
        ("tool_flag", tool.map_or(Loaded::Null, text)),
        ("would_write", array(Vec::new())),
        ("workbook", workbook),
    ]);
    let code = if !problems.is_empty() {
        EXIT_FINDINGS
    } else if degraded && (require_lifecycle || notes != [LIFECYCLE_UNAVAILABLE.to_owned()]) {
        EXIT_DEGRADED
    } else {
        EXIT_OK
    };
    (code, payload)
}

// ---------------------------------------------------------------------------
// The command line, as the script's `main` reads it.
// ---------------------------------------------------------------------------

/// The script's `validate_name` for `--tool`.
fn valid_name(value: &str) -> bool {
    let chars: Vec<char> = value.chars().collect();
    (1..=41).contains(&chars.len())
        && (chars[0].is_ascii_lowercase() || chars[0].is_ascii_digit())
        && chars[1..].iter().all(|item| {
            item.is_ascii_lowercase() || item.is_ascii_digit() || matches!(item, '_' | '-')
        })
}

/// The script's `validate_phase`: digits with an optional `.digits` decimal part.
fn valid_phase(value: &str) -> bool {
    let digits = |part: &str| {
        (1..=3).contains(&part.len()) && part.bytes().all(|byte| byte.is_ascii_digit())
    };
    let parts: Vec<&str> = value.split('.').collect();
    matches!(parts.as_slice(), [whole] if digits(whole))
        || matches!(parts.as_slice(), [whole, part] if digits(whole) && digits(part))
}

/// The script's `validate_prompt`, or the usage error it raises.
fn validate_prompt(prompt: &str) -> Result<(), String> {
    if prompt.contains('\0') {
        return Err("prompt must not contain NUL".to_owned());
    }
    if prompt.chars().all(pytext::is_space) {
        return Err("a non-empty PROMPT is required".to_owned());
    }
    if prompt.chars().count() > MAX_PROMPT_CHARS {
        return Err(format!("prompt exceeds {MAX_PROMPT_CHARS} characters"));
    }
    Ok(())
}

/// The registry file's data, read after `tool_registry::load` has validated it.
fn load_registry_data(path: &Path) -> Option<Loaded> {
    let bytes = fs::read(path).ok()?;
    let decoded = pyread::decode(&bytes).ok()?;
    pyjson::loads(&points(&decoded)).ok()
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
    let usage = |why: String| -> ExitCode {
        args::warn(&format!("usage error: {why}"));
        ExitCode::from(EXIT_USAGE)
    };
    let Some(root_word) = given.last("--root") else {
        return usage("--root is required".to_owned());
    };
    let root_path = files::pure(root_word);
    if !matches!(files::is_dir(&root_path), Ok(true)) {
        return usage(format!(
            "--root is not a directory: {}",
            args::printable(root_path.as_os_str().as_bytes())
        ));
    }
    let root = files::resolve(&root_path).unwrap_or(root_path);
    let phase = given.last("--phase").map(word);
    if let Some(phase) = &phase
        && !valid_phase(phase)
    {
        return usage(format!("--phase must match {PHASE_PATTERN}"));
    }
    let tool = given.last("--tool").map(word);
    if let Some(tool) = &tool
        && !valid_name(tool)
    {
        return usage(format!("--tool must match {NAME_PATTERN}"));
    }
    let prompt = given.all("prompt").map(word).collect::<Vec<_>>().join(" ");
    if let Err(why) = validate_prompt(&prompt) {
        return usage(why);
    }
    let Some(plugin) = files::plugin_dir() else {
        return usage("cannot find the registry".to_owned());
    };
    let registry_path = files::join(&plugin, b"registry/tools.json");
    match tool_registry::load(&registry_path) {
        Ok(_) => {}
        Err(Refusal::Said(why)) => return usage(string(&why)),
        Err(Refusal::Broken(why)) => {
            args::warn(&why);
            return ExitCode::from(EXIT_FINDINGS);
        }
    }
    let Some(registry) = load_registry_data(&registry_path) else {
        return usage("registry is not valid JSON".to_owned());
    };
    if let Some(tool) = &tool
        && !by_name(&registry).contains_key(tool)
    {
        return usage(format!(
            "unknown tool {}; registry has: {}",
            repr(tool),
            sorted_names(&registry).join(", ")
        ));
    }
    let (code, payload) = explain(
        &root,
        &registry,
        &prompt,
        phase.as_deref(),
        tool.as_deref(),
        given.has("--require-lifecycle"),
    );
    let printed = args::print(&pyjson::dumps_indented(&payload));
    if printed != ExitCode::SUCCESS {
        return printed;
    }
    ExitCode::from(code)
}
