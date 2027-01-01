//! `review-gate`: the port of `omp-plugin/scripts/review_gate.py`. It scores the review-evidence
//! checklist of a pull request's body and, with `--live-pr`, asks `gh` for the checks. It writes
//! nothing.
//!
//! The script's two Substrate steps aren't ported. Without `GSD_SUBSTRATE_DIFF_RISK` and
//! `GSD_SUBSTRATE_VERDICTS`, which are off unless set, it doesn't take them either. The first can
//! lower a score, so a live run that asks for it is refused. The second changes neither the result
//! nor the exit code, so it is only reported as not done.

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::os::unix::process::ExitStatusExt;
use std::process::{Command, ExitCode};
use std::sync::LazyLock;
use std::time::Duration;

use regex::Regex;

use crate::argparse::{Argument, Parser, Stop};
use crate::args;
use crate::core_contract::{self, substitute};
use crate::files;
use crate::process::capture;
use crate::pyint;
use crate::pyjson::{self, LoadError, Loaded, Value};
use crate::pytext::{self, space, strip_points, universal_newlines};

const COMMAND: &str = "gsd review-gate";

const HELP: &str = "usage: gsd review-gate [-h] [--body FILE] [--summary FILE] [--checks-json FILE]
                       [--required NAME] [--live-pr N] [--repo OWNER/REPO]

Verify the 5/5 review-evidence checklist of a PR body or phase SUMMARY, as sorted JSON.

  --body FILE         PR body markdown file (required)
  --summary FILE      phase SUMMARY markdown file
  --checks-json FILE  JSON array of {name, status or conclusion, headSha}
  --required NAME     check that must be green (repeatable; default: every check supplied)
  --live-pr N         PR number to query through gh
  --repo OWNER/REPO   the repository of --live-pr

Exit codes: 0 = score 5, 1 = score below 5, 2 = usage error, 3 = --live-pr was asked for and gh
could not answer (the offline result is still printed).";

static PARSER: Parser = Parser {
    abbreviates: false,
    arguments: &[
        Argument::option("--body"),
        Argument::option("--summary"),
        Argument::option("--checks-json"),
        Argument::option("--required"),
        Argument::option("--live-pr").typed(|value| pyint::parse(value).is_some()),
        Argument::option("--repo"),
        Argument::flag("--self-test"),
    ],
    exclusive: &[],
    one_required: false,
    commands: &[],
};

const ITEMS: [&str; 10] = [
    "tests_all_selector_states",
    "override_and_unknown",
    "fixture_dry_runs",
    "workbook_cases",
    "golden_parity",
    "security_tests",
    "tornado_tests",
    "ci_green_on_head_sha",
    "no_open_review_or_hitl",
    "limitations_listed",
];

const MAX_BYTES: u64 = 2_000_000;
const GH_TIMEOUT: Duration = Duration::from_secs(30);
const REDACTED: &str = "[REDACTED]";
const DEGRADED: u8 = 3;

static CHECKBOX: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(concat!(
        "^",
        space!(),
        r"{0,6}[-*+]",
        space!(),
        r"+\[([ xX])\]",
        space!(),
        r"*(.*)$"
    ))
    .expect("the pattern is fixed and tested")
});

/// A pattern of `EXTRA_SECRET_RES`. What a look-behind or `\b` says in the script is here a test
/// of the character before a match, and whether there has to be one.
struct Extra {
    pattern: Regex,
    turned_down: fn(char) -> bool,
    needs_one: bool,
}

/// What the script masks beyond `core_contract`'s patterns.
static EXTRA_SECRETS: LazyLock<[Extra; 5]> = LazyLock::new(|| {
    let extra = |pattern: &str, turned_down: fn(char) -> bool| Extra {
        pattern: Regex::new(pattern).expect("the patterns are fixed and tested"),
        turned_down,
        needs_one: false,
    };
    let anything: fn(char) -> bool = |_| false;
    let word: fn(char) -> bool = pytext::is_word;
    [
        // A token right after a hyphen, as on a removed line of a diff; only there.
        Extra {
            needs_one: true,
            ..extra(
                r"(?:sk-[A-Za-z0-9_\-]{16,}|xox[a-z]-[A-Za-z0-9\-]{10,})",
                |c| c != '-',
            )
        },
        extra(r"github_pat_[A-Za-z0-9_]{10,}", anything),
        extra(r"gh[pousr]_[A-Za-z0-9]{10,}", word),
        extra(
            concat!(r"(?i:bearer", space!(), r"+[A-Za-z0-9._~+/=\-İı]{8,})"),
            word,
        ),
        extra(
            concat!(
                r"(?i:author[iİı]zat[iİı]on:",
                space!(),
                r"*[^\s\x1c-\x1f]+(?:",
                space!(),
                r"+[^\s\x1c-\x1f]+)?)"
            ),
            word,
        ),
    ]
});

/// `text` with the matches of one of [`EXTRA_SECRETS`] masked.
fn mask(text: &str, extra: &Extra) -> String {
    substitute(
        text,
        &extra.pattern,
        |before, _| before.map_or(extra.needs_one, extra.turned_down),
        |_| REDACTED.to_owned(),
    )
}

fn redact(text: &str) -> String {
    EXTRA_SECRETS
        .iter()
        .fold(core_contract::scrub(text, REDACTED), |text, secret| {
            mask(&text, secret)
        })
}

fn has_secret(text: &str) -> bool {
    core_contract::has_secret(text)
        || EXTRA_SECRETS
            .iter()
            .any(|secret| mask(text, secret) != text)
}

/// A string as Python holds it: JSON can write lone surrogates.
type Text = Vec<u32>;

enum Failed {
    /// Exit 2, with what the script says.
    Refused(String),
    /// Exit 1, where the script ends in a traceback.
    Broken(&'static str),
}

fn refused(why: &str) -> Failed {
    Failed::Refused(why.to_owned())
}

/// One check: its name, its conclusion or status, and the commit it ran on.
struct Check {
    name: Text,
    state: Option<Text>,
    sha: Text,
}

impl Check {
    fn is_green(&self) -> bool {
        self.state
            .as_deref()
            .is_some_and(|state| is_word_of(state, "success"))
    }
}

/// `state.lower() == word` for a lower-case ASCII word that no other character lowers into.
fn is_word_of(state: &[u32], word: &str) -> bool {
    state.len() == word.len()
        && state
            .iter()
            .zip(word.bytes())
            .all(|(&point, byte)| u8::try_from(point).is_ok_and(|p| p.eq_ignore_ascii_case(&byte)))
}

fn key(name: &str) -> Text {
    name.chars().map(u32::from).collect()
}

/// `SHA_RE`, whose `$` also takes one newline at the end.
fn is_sha(text: &[u32]) -> bool {
    let text = text.strip_suffix(&[u32::from(b'\n')]).unwrap_or(text);
    (7..=64).contains(&text.len())
        && text
            .iter()
            .all(|&point| u8::try_from(point).is_ok_and(|byte| byte.is_ascii_hexdigit()))
}

/// `REPO_RE`, whose `$` also takes one newline at the end.
fn is_repository(repo: &[u8]) -> bool {
    let repo = repo.strip_suffix(b"\n").unwrap_or(repo);
    let part = |c: &u8| c.is_ascii_alphanumeric() || b"_.-".contains(c);
    let mut halves = repo.splitn(2, |&byte| byte == b'/');
    let (Some(owner), Some(name)) = (halves.next(), halves.next()) else {
        return false;
    };
    owner.first().is_some_and(u8::is_ascii_alphanumeric)
        && owner.iter().all(part)
        && !name.is_empty()
        && name.iter().all(part)
        && name != b"."
        && name != b".."
}

/// The first of `conclusion`, `status` and `state` that holds more than white space, stripped.
fn state_of(entry: &BTreeMap<Text, Loaded>) -> Option<Text> {
    ["conclusion", "status", "state"].iter().find_map(|name| {
        let Some(Loaded::Str(value)) = entry.get(&key(name)) else {
            return None;
        };
        let value = strip_points(value);
        (!value.is_empty()).then(|| value.to_vec())
    })
}

/// `validate_checks`.
fn checks_from(data: &Loaded) -> Result<Vec<Check>, Failed> {
    let Loaded::Array(entries) = data else {
        return Err(refused("checks JSON must be an array of check objects"));
    };
    entries
        .iter()
        .map(|entry| {
            let Loaded::Object(entry) = entry else {
                return Err(refused("every checks entry must be an object"));
            };
            let name = match entry.get(&key("name")) {
                Some(Loaded::Str(name)) if !name.is_empty() => name.clone(),
                _ => {
                    return Err(refused(
                        "every checks entry needs a non-empty string 'name'",
                    ));
                }
            };
            let state = state_of(entry);
            let stated = ["status", "conclusion", "state"]
                .iter()
                .any(|name| entry.contains_key(&key(name)));
            if state.is_none() && !stated {
                return Err(refused("every checks entry needs 'status' or 'conclusion'"));
            }
            let sha = match entry.get(&key("headSha")) {
                None | Some(Loaded::Null) => Vec::new(),
                Some(Loaded::Str(sha)) => sha.clone(),
                Some(_) => return Err(refused("'headSha' must be a string when present")),
            };
            Ok(Check { name, state, sha })
        })
        .collect()
}

/// `_read_text`.
fn read_text(path: &[u8], label: &str) -> Result<String, Failed> {
    let path = files::pure(path);
    let name = args::printable(files::name(&path));
    let unreadable = || Failed::Refused(format!("{label} '{name}' is not a readable file"));
    let found = files::stat(&path)
        .ok()
        .flatten()
        .filter(fs::Metadata::is_file)
        .ok_or_else(unreadable)?;
    if found.len() > MAX_BYTES {
        let why = format!("{label} '{name}' exceeds {MAX_BYTES} bytes");
        return Err(Failed::Refused(why));
    }
    let data = fs::read(&path).map_err(|_| unreadable())?;
    Ok(String::from_utf8_lossy(&data).into_owned())
}

/// `json.loads`, with `bad` for what it rejects as a `ValueError`.
fn load(text: &str, bad: &str) -> Result<Loaded, Failed> {
    let points: Text = text.chars().map(u32::from).collect();
    pyjson::loads(&points).map_err(|error| match error {
        LoadError::Malformed { .. } => refused(bad),
        LoadError::TooDeep => Failed::Broken("the JSON is nested too deeply"),
    })
}

/// `_gh_json`: what `gh` printed, or why there is nothing to go by.
fn gh_json(arguments: &[&str]) -> Result<Result<Loaded, String>, Failed> {
    let output = match capture(Command::new("gh").args(arguments), GH_TIMEOUT) {
        Ok(Some(output)) => output,
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
            return Ok(Err("gh is not installed or not on PATH".to_owned()));
        }
        Ok(None) | Err(_) => return Ok(Err("gh could not be executed".to_owned())),
    };
    if !output.status.success() {
        let code = output
            .status
            .code()
            .or_else(|| output.status.signal().map(|signal| -signal))
            .unwrap_or(1);
        let [command, action] = [0, 1].map(|at| arguments.get(at).copied().unwrap_or(""));
        return Ok(Err(format!(
            "gh {command} {action} failed (exit {code}; unauthenticated or PR not reachable?)"
        )));
    }
    let text = universal_newlines(&String::from_utf8_lossy(&output.stdout));
    match load(&text, "gh returned non-JSON output") {
        Ok(value) => Ok(Ok(value)),
        Err(Failed::Refused(why)) => Ok(Err(why)),
        Err(broken) => Err(broken),
    }
}

/// `fetch_live`: the head commit of the pull request and its checks.
fn fetch_live(pr: &str, repo: &str) -> Result<Result<(Text, Vec<Check>), String>, Failed> {
    let view = gh_json(&["pr", "view", pr, "--repo", repo, "--json", "headRefOid"])?;
    let view = match view {
        Ok(view) => view,
        Err(why) => return Ok(Err(why)),
    };
    let head = match &view {
        Loaded::Object(view) => match view.get(&key("headRefOid")) {
            Some(Loaded::Str(head)) if is_sha(head) => Some(head.clone()),
            _ => None,
        },
        _ => None,
    };
    let Some(head) = head else {
        return Ok(Err("gh pr view returned no usable head SHA".to_owned()));
    };
    let raw = gh_json(&["pr", "checks", pr, "--repo", repo, "--json", "name,state"])?;
    let entries = match raw {
        Ok(Loaded::Array(entries)) => entries,
        Ok(_) => return Ok(Err("gh pr checks returned an unexpected shape".to_owned())),
        Err(why) => return Ok(Err(why)),
    };
    let mut checks = Vec::with_capacity(entries.len());
    for entry in &entries {
        let named = match entry {
            Loaded::Object(entry) => match entry.get(&key("name")) {
                Some(Loaded::Str(name)) => Some((entry, name.clone())),
                _ => None,
            },
            _ => None,
        };
        let Some((entry, name)) = named else {
            return Ok(Err("gh pr checks returned an unexpected entry".to_owned()));
        };
        let state = match entry.get(&key("state")) {
            Some(Loaded::Str(state)) => Some(strip_points(state).to_vec()),
            _ => None,
        };
        checks.push(Check {
            name,
            state: state.filter(|state| !state.is_empty()),
            sha: head.clone(),
        });
    }
    Ok(Ok((head, checks)))
}

/// `classify_items`: for each item, whether every box that names it is ticked. An item that no box
/// names has no entry.
fn classify_items(texts: &[String]) -> [Option<bool>; ITEMS.len()] {
    let mut ticked_items = [None; ITEMS.len()];
    let bound = |c: char| !(c.is_ascii_alphanumeric() || c == '_');
    for line in texts.iter().flat_map(|text| pytext::lines(text)) {
        let Some(found) = CHECKBOX.captures(line) else {
            continue;
        };
        let ticked = &found[1] != " ";
        let label = &found[2];
        for (item, state) in ITEMS.iter().zip(&mut ticked_items) {
            let named = label.match_indices(item).any(|(at, _)| {
                label[..at].chars().next_back().is_none_or(bound)
                    && label[at + item.len()..].chars().next().is_none_or(bound)
            });
            if named {
                *state = Some(state.unwrap_or(true) && ticked);
            }
        }
    }
    ticked_items
}

/// `evaluate_checks`: whether the required checks are green, and on one and the same head commit.
fn evaluate_checks(checks: &[Check], required: &[Text], live_head: Option<&[u32]>) -> (bool, bool) {
    let entries: Vec<&Check> = if required.is_empty() {
        checks.iter().collect()
    } else {
        let mut by_name: BTreeMap<&[u32], Vec<&Check>> = BTreeMap::new();
        for check in checks {
            by_name.entry(&check.name).or_default().push(check);
        }
        let mut entries = Vec::new();
        for name in required {
            let Some(named) = by_name.get(name.as_slice()) else {
                return (false, false);
            };
            entries.extend(named);
        }
        entries
    };
    if entries.is_empty() {
        return (false, false);
    }
    // Only hexadecimal digits pass, so ASCII is all the case that matters.
    let lower = |sha: &[u32]| -> Text {
        sha.iter()
            .map(|&point| u8::try_from(point).map_or(point, |b| u32::from(b.to_ascii_lowercase())))
            .collect()
    };
    let shas: BTreeSet<Text> = entries.iter().map(|check| lower(&check.sha)).collect();
    let head_ok = shas.len() == 1
        && shas
            .first()
            .is_some_and(|sha| is_sha(sha) && live_head.is_none_or(|head| *sha == lower(head)));
    let green = entries.iter().all(|check| check.is_green());
    (green && head_ok, head_ok)
}

/// What the command line asks for.
struct Request<'a> {
    body: &'a [u8],
    summary: Option<&'a [u8]>,
    checks: Option<&'a [u8]>,
    required: Vec<Text>,
    /// The pull request to ask `gh` about, and its repository.
    live: Option<(String, String)>,
}

struct Outcome {
    printed: String,
    score: usize,
    degraded: bool,
}

fn run_checks(request: &Request<'_>) -> Result<Outcome, Failed> {
    let mut texts = vec![read_text(request.body, "--body")?];
    if let Some(summary) = request.summary {
        texts.push(read_text(summary, "--summary")?);
    }
    let mut checks = match request.checks {
        Some(path) => {
            let text = read_text(path, "--checks-json")?;
            let data = load(&text, "--checks-json is not valid JSON")?;
            Some(checks_from(&data)?)
        }
        None => None,
    };
    let mut warnings = Vec::new();
    if texts.iter().any(|text| has_secret(text)) {
        warnings.push("secret-looking text found in input; redacted from output".to_owned());
    }
    let mut live_head = None;
    let mut degraded = false;
    if let Some((pr, repo)) = &request.live {
        match fetch_live(pr, repo)? {
            Ok((head, live_checks)) => {
                live_head = Some(head);
                checks.get_or_insert(live_checks);
            }
            Err(why) => {
                degraded = true;
                warnings.push(format!(
                    "live PR leg unavailable, offline result only: {why}"
                ));
            }
        }
    }

    let states = classify_items(&texts);
    let named = |wanted: Option<bool>| -> Value {
        Value::Array(
            ITEMS
                .iter()
                .zip(states)
                .filter(|(_, state)| *state == wanted)
                .map(|(item, _)| Value::text(item))
                .collect(),
        )
    };
    let evidence = checks
        .as_deref()
        .map(|checks| evaluate_checks(checks, &request.required, live_head.as_deref()));
    let checked = states.iter().filter(|&&state| state == Some(true)).count();
    let mut score = 5 * checked / ITEMS.len();
    if checked < ITEMS.len() || evidence.is_some_and(|(green, _)| !green) {
        score = score.min(4);
    }
    warnings.sort();

    let flag = |value: Option<bool>| value.map_or(Value::Null, Value::Bool);
    let mut entries = vec![
        ("checks_green", flag(evidence.map(|(green, _)| green))),
        ("degraded", Value::Bool(degraded)),
        ("head_sha_ok", flag(evidence.map(|(_, head_ok)| head_ok))),
        ("missing", named(None)),
        ("score", Value::count(score)),
        ("unchecked", named(Some(false))),
        (
            "warnings",
            Value::Array(warnings.iter().map(|w| Value::text(w)).collect()),
        ),
    ];
    if let Some(head) = live_head {
        entries.push(("head_sha", Value::Str(head)));
    }
    let result = Value::Object(
        entries
            .into_iter()
            .map(|(name, value)| (key(name), value))
            .collect(),
    );
    Ok(Outcome {
        printed: redact(&pyjson::dumps(&result)),
        score,
        degraded,
    })
}

/// Whether the switch in the environment is on, as the script reads it.
fn switched_on(name: &str) -> bool {
    std::env::var_os(name).is_some_and(|value| {
        value
            .to_str()
            .is_some_and(|value| pytext::strip(value).eq_ignore_ascii_case("on"))
    })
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
    // As the script reads them, an empty value is no value.
    let value = |name| given.last(name).filter(|value| !value.is_empty());
    let request = || -> Result<Request<'_>, Failed> {
        let body = value("--body").ok_or_else(|| refused("--body is required"))?;
        let repo = value("--repo");
        let live = match given.last("--live-pr").and_then(pyint::parse) {
            Some((negative, (_, digits))) => {
                if negative || digits == "0" {
                    return Err(refused("--live-pr must be a positive integer"));
                }
                let repo = repo
                    .filter(|repo| is_repository(repo))
                    .ok_or_else(|| refused("--live-pr requires --repo OWNER/REPO"))?;
                Some((digits, String::from_utf8_lossy(repo).into_owned()))
            }
            None if repo.is_some() => {
                return Err(refused("--repo is only valid with --live-pr"));
            }
            None => None,
        };
        if live.is_some() && switched_on("GSD_SUBSTRATE_DIFF_RISK") {
            return Err(refused(
                "GSD_SUBSTRATE_DIFF_RISK is on and this port can't make that check: run review_gate.py",
            ));
        }
        Ok(Request {
            body,
            summary: value("--summary"),
            checks: value("--checks-json"),
            required: given.all("--required").map(pytext::decode).collect(),
            live,
        })
    };
    let outcome = request().and_then(|request| {
        let outcome = run_checks(&request)?;
        if request.live.is_some() && switched_on("GSD_SUBSTRATE_VERDICTS") {
            args::warn("substrate verdict not recorded: only review_gate.py records one");
        }
        Ok(outcome)
    });
    match outcome {
        Ok(outcome) => {
            let printed = args::print(&outcome.printed);
            if outcome.degraded {
                ExitCode::from(DEGRADED)
            } else if outcome.score == 5 {
                printed
            } else {
                ExitCode::from(args::FAILED)
            }
        }
        Err(Failed::Refused(why)) => {
            args::warn(&redact(&format!("{COMMAND}: error: {why}")));
            ExitCode::from(args::USAGE)
        }
        Err(Failed::Broken(why)) => {
            args::warn(&format!("{COMMAND}: error: {why}"));
            ExitCode::from(args::FAILED)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ticked(items: &[&str]) -> String {
        items
            .iter()
            .map(|item| format!("- [x] `{item}`\n"))
            .collect()
    }

    #[test]
    fn an_item_counts_only_when_every_box_for_it_is_ticked() {
        let all = classify_items(&[ticked(&ITEMS)]);
        assert!(all.iter().all(|state| *state == Some(true)));
        let twice = classify_items(&[ticked(&ITEMS), "* [ ] golden_parity".to_owned()]);
        assert_eq!(twice[4], Some(false));
        let none = classify_items(&["- [x] golden_parity_2 and xgolden_parity".to_owned()]);
        assert_eq!(none[4], None);
    }

    #[test]
    fn tokens_are_masked() {
        let token = "A".repeat(12);
        assert_eq!(redact(&format!("ghp_{token}")), REDACTED);
        assert_eq!(redact(&format!("xghp_{token}")), format!("xghp_{token}"));
        let key = "a".repeat(16);
        assert_eq!(redact(&format!("-sk-{key}")), format!("-{REDACTED}"));
        assert_eq!(redact(concat!("Author", "ization: Basic abc")), REDACTED);
        assert!(has_secret(&format!("github_pat_{token}")));
        assert!(!has_secret("nothing here"));
    }

    #[test]
    fn a_repository_is_owner_and_name() {
        for good in ["a/b", "a-1/.github", "a/b\n", "a/..."] {
            assert!(is_repository(good.as_bytes()), "{good:?}");
        }
        for bad in ["a", "a/", "/b", "a/b/c", "a/.", "a/..", "-a/b", "a/b c"] {
            assert!(!is_repository(bad.as_bytes()), "{bad:?}");
        }
    }
}
