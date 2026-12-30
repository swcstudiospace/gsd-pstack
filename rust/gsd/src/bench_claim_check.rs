//! `bench-claim-check`: the port of `omp-plugin/scripts/bench_claim_check.py`. It reads a document of
//! benchmark claims and marks each as evidenced only when it names a file that exists below the root.
//! It writes nothing.

use std::fs;
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::sync::LazyLock;

use regex::Regex;

use crate::args;
use crate::codebase_inventory::extension;
use crate::files;
use crate::pyjson::{self, LoadError, Loaded, Value};
use crate::pytext::{self, lines, space, strip, strip_points};

const COMMAND: &str = "gsd bench-claim-check";

const SPEC: args::Spec = args::Spec {
    values: &["--claims", "--root"],
    flags: &[],
    python_only: &["--self-test"],
    operand: None,
};

const HELP: &str = "usage: gsd bench-claim-check [-h] [--claims FILE] [--root DIR]

Read-only check that every benchmark claim names evidence that exists under --root; prints JSON to
stdout.

  --claims FILE  benchmark claims document (required)
  --root DIR     repo root evidence paths resolve under (required)

Exit codes: 0 = every claim evidenced, 1 = unproven claims, 2 = usage error or malformed claims file.";

const SUFFIXES: [&str; 7] = [".md", ".txt", ".json", ".log", ".csv", ".png", ".svg"];

static BULLET: LazyLock<Regex> = LazyLock::new(|| {
    pattern(concat!(
        "^",
        space!(),
        "*(?:[-*+]",
        space!(),
        r"+|\d+[.)]",
        space!(),
        "+)(.*)$"
    ))
});
/// `[iİı]` here and below: Python's case-blind `i` also matches the dotted and dotless ones.
static CLAIM_LABEL: LazyLock<Regex> = LazyLock::new(|| {
    pattern(concat!(
        "(?i)^",
        space!(),
        "*cla[iİı]m",
        space!(),
        "*:",
        space!(),
        "*(.*)$"
    ))
});
static HEADING: LazyLock<Regex> = LazyLock::new(|| pattern(concat!("^", space!(), "*#")));
/// The label's two spellings. Python's `\b` in front is written out, because its idea of a word
/// character (a letter, a number or `_`) is narrower than the `regex` crate's.
static EVIDENCE: LazyLock<[Regex; 2]> = LazyLock::new(|| {
    let labelled = |label: &str| {
        pattern(&format!(
            r"(?i)(?:^|(?-i:[^\p{{L}}\p{{N}}_]))({label}{space}*[:=]{space}*(?:`([^`]+)`|([^\s\x1c-\x1f]+)))",
            space = space!()
        ))
    };
    [
        labelled("ev[iİı]dence(?:_path)?"),
        labelled(concat!("ev[iİı]dence", space!(), "+path")),
    ]
});
static LINK: LazyLock<Regex> = LazyLock::new(|| pattern(r"\[[^\]]*\]\(([^)\s\x1c-\x1f]+)\)"));
static TICKED: LazyLock<Regex> = LazyLock::new(|| pattern("`([^`]+)`"));
static BRACKETED: LazyLock<Regex> = LazyLock::new(|| pattern(r"\(([^()\s\x1c-\x1f]+)\)"));
static BARE: LazyLock<Regex> = LazyLock::new(|| pattern(r"(?:[A-Za-z0-9_.\-]+/)+[A-Za-z0-9_.\-]+"));
static EMPTY_BRACKETS: LazyLock<Regex> =
    LazyLock::new(|| pattern(concat!(space!(), r"*\(", space!(), r"*\)", space!(), "*")));
static SPACES: LazyLock<Regex> = LazyLock::new(|| pattern(concat!(space!(), "+")));

fn pattern(source: &str) -> Regex {
    Regex::new(source).expect("the patterns are fixed and tested")
}

/// One claim. Both parts are code points: a JSON document can write a lone surrogate.
struct Claim {
    text: Vec<u32>,
    evidence: Option<Vec<u32>>,
}

/// Why there is no report.
enum Stop {
    /// Exit 2, as the script's usage errors.
    Unusable(String),
    /// Exit 1, where the script ends in a traceback.
    Failed(String),
}

pub fn run(arguments: &[&[u8]]) -> ExitCode {
    let given = match args::parse(arguments, &SPEC) {
        Ok(args::Parsed::Help) => return args::help(HELP),
        Ok(args::Parsed::Values(given)) => given,
        Err((message, argument)) => return args::usage_error(COMMAND, message, argument),
    };
    let last = |name: &str| {
        let value = given.iter().rev().find(|(given, _)| *given == name);
        value
            .map(|&(_, value)| value)
            .filter(|value| !value.is_empty())
    };
    let (message, code) = match check(last("--claims"), last("--root")) {
        Ok((report, proven)) => {
            let printed = args::print(&pyjson::dumps(&report));
            return if printed == ExitCode::SUCCESS && !proven {
                ExitCode::from(args::FAILED)
            } else {
                printed
            };
        }
        Err(Stop::Unusable(message)) => (message, args::USAGE),
        Err(Stop::Failed(message)) => (message, args::FAILED),
    };
    args::warn(&format!("{COMMAND}: error: {message}"));
    ExitCode::from(code)
}

/// The report, and whether every claim in it is evidenced.
fn check(claims: Option<&[u8]>, root: Option<&[u8]>) -> Result<(Value, bool), Stop> {
    let unusable = |message: &str| Stop::Unusable(message.to_owned());
    let claims = claims.ok_or_else(|| unusable("--claims is required"))?;
    let root = files::pure(root.ok_or_else(|| unusable("--root is required"))?);
    let claims = files::pure(claims);
    let shown = |path: &Path| args::printable(path.as_os_str().as_bytes());
    let cannot = |path: PathBuf| Stop::Failed(format!("cannot look at {}", shown(&path)));
    if !files::is_dir(&root).map_err(cannot)? {
        let root = shown(&root);
        return Err(Stop::Unusable(format!(
            "--root '{root}' does not exist or is not a directory"
        )));
    }
    if !files::is_file(&claims).map_err(cannot)? {
        let claims = shown(&claims);
        return Err(Stop::Unusable(format!(
            "claims file '{claims}' does not exist"
        )));
    }
    let claims = load(&claims)?;
    if claims.is_empty() {
        return Err(unusable("claims file contains no claims"));
    }
    let total = claims.len();
    let mut evidenced = 0;
    let mut listed = Vec::with_capacity(total);
    for claim in claims {
        let found = backed(&root, claim.evidence.as_deref()).map_err(|path| {
            Stop::Unusable(format!(
                "cannot read claims: cannot look at {}",
                shown(&path)
            ))
        })?;
        evidenced += usize::from(found);
        let status = if found { "evidenced" } else { "unproven" };
        listed.push(Value::object([
            (
                "evidence_path",
                claim.evidence.map_or(Value::Null, Value::Str),
            ),
            ("status", Value::text(status)),
            ("text", Value::Str(claim.text)),
        ]));
    }
    let counts = Value::object([
        ("evidenced", Value::count(evidenced)),
        ("total", Value::count(total)),
        ("unproven", Value::count(total - evidenced)),
    ]);
    let report = Value::object([("claims", Value::Array(listed)), ("counts", counts)]);
    Ok((report, evidenced == total))
}

/// Whether the evidence is a file below the root, once links and `..` are followed.
fn backed(root: &Path, evidence: Option<&[u32]>) -> Result<bool, PathBuf> {
    let Some(path) = evidence.filter(|points| !points.is_empty()) else {
        return Ok(false);
    };
    // A name Python can't hand to the system names nothing.
    let Some(path) = pytext::encode(path).filter(|bytes| !bytes.contains(&0)) else {
        return Ok(false);
    };
    let (Ok(path), Ok(root)) = (
        files::resolve(&files::join(root, &path)),
        files::resolve(root),
    ) else {
        return Ok(false);
    };
    Ok(path.starts_with(root) && files::is_file(&path)?)
}

/// The claims of a document: JSON by its suffix, else Markdown or plain text.
fn load(path: &Path) -> Result<Vec<Claim>, Stop> {
    let unreadable = |why: &str| Stop::Unusable(format!("cannot read claims: {why}"));
    let data = fs::read(path).map_err(|error| unreadable(&error.to_string()))?;
    let text = String::from_utf8(data).map_err(|_| unreadable("not UTF-8"))?;
    let name = path.file_name().unwrap_or_default();
    let suffix = extension(name.as_bytes());
    if !".json".chars().map(u32::from).eq(suffix.iter().copied()) {
        return Ok(from_text(&text));
    }
    let points = pytext::decode(text.as_bytes());
    let loaded = pyjson::loads(&points).map_err(|error| match error {
        LoadError::Malformed { .. } => unreadable("malformed claims JSON"),
        LoadError::TooDeep => Stop::Failed("claims JSON is nested too deeply".to_owned()),
    })?;
    from_json(loaded).map_err(unreadable)
}

fn from_json(loaded: Loaded) -> Result<Vec<Claim>, &'static str> {
    let key = |name: &str| name.chars().map(u32::from).collect::<Vec<u32>>();
    let items = match loaded {
        Loaded::Object(mut document) => document.remove(&key("claims")),
        other => Some(other),
    };
    let Some(Loaded::Array(items)) = items else {
        return Err("claims JSON must be a list or an object with a 'claims' list");
    };
    let mut claims = Vec::with_capacity(items.len());
    for item in items {
        let (text, evidence) = match item {
            Loaded::Str(text) => (strip_points(&text).to_vec(), None),
            Loaded::Object(mut item) => {
                let text = item
                    .remove(&key("text"))
                    .or_else(|| item.remove(&key("claim")));
                let Some(Loaded::Str(text)) = text else {
                    return Err("each claim object needs a non-empty 'text'/'claim' string");
                };
                let text = strip_points(&text).to_vec();
                if text.is_empty() {
                    return Err("each claim object needs a non-empty 'text'/'claim' string");
                }
                // The first of these that is there and not null.
                let named =
                    ["evidence_path", "evidence", "path"]
                        .iter()
                        .find_map(|name| match item.remove(&key(name)) {
                            None | Some(Loaded::Null) => None,
                            value => value,
                        });
                let evidence = match named {
                    None => None,
                    Some(Loaded::Str(path)) => {
                        Some(strip_points(&path).to_vec()).filter(|path| !path.is_empty())
                    }
                    Some(_) => return Err("claim evidence must be a string or null"),
                };
                (text, evidence)
            }
            _ => return Err("each claim must be a string or an object"),
        };
        if !text.is_empty() {
            claims.push(Claim { text, evidence });
        }
    }
    Ok(claims)
}

/// Bulleted, numbered and `Claim:` lines; a document with none has a claim on every line that isn't a
/// heading or a rule.
fn from_text(document: &str) -> Vec<Claim> {
    let mut claims = Vec::new();
    let mut plain = Vec::new();
    for line in lines(document) {
        let stripped = strip(line);
        if matches!(stripped, "" | "---" | "***" | "___") {
            continue;
        }
        let marked = BULLET.captures(line).or_else(|| CLAIM_LABEL.captures(line));
        if let Some(marked) = marked {
            claims.push(claim(&marked[1]));
        } else if !HEADING.is_match(line) {
            plain.push(stripped);
        }
    }
    if claims.is_empty() {
        claims = plain.into_iter().map(claim).collect();
    }
    claims
        .into_iter()
        .filter(|(text, _)| !text.is_empty())
        .map(|(text, evidence)| Claim {
            text: text.chars().map(u32::from).collect(),
            evidence: evidence.map(|path| path.chars().map(u32::from).collect()),
        })
        .collect()
}

fn clean_path(raw: &str) -> String {
    strip(raw)
        .trim_matches('`')
        .trim_end_matches(['.', ',', ';', ')'])
        .to_owned()
}

/// The text without the marker at `from..to`, and without the brackets and dashes it leaves behind.
fn without(text: &str, from: usize, to: usize) -> String {
    let joined = format!("{}{}", &text[..from], &text[to..]);
    let closed = EMPTY_BRACKETS.replace_all(strip(&joined), " ");
    SPACES
        .replace_all(&closed, " ")
        .trim_matches([' ', '\t', '—', '–', '-', '(', ',', ';', '|'])
        .to_owned()
}

fn path_like(token: &str) -> Option<String> {
    let token = clean_path(token);
    if token.is_empty()
        || ["http://", "https://", "#"]
            .iter()
            .any(|start| token.starts_with(start))
    {
        return None;
    }
    let lower = token.to_ascii_lowercase();
    let known = token.contains('/') || SUFFIXES.iter().any(|suffix| lower.ends_with(suffix));
    known.then_some(token)
}

/// The text of one claim and the evidence it names: an `evidence:` label, else a link, else a path in
/// backticks, in brackets or bare.
fn claim(content: &str) -> (String, Option<String>) {
    let text = strip(content);
    for label in EVIDENCE.iter() {
        let Some(found) = label.captures(text) else {
            continue;
        };
        let marker = found.get(1).map_or(0..0, |marker| marker.range());
        let path = found.get(2).or_else(|| found.get(3));
        let path = clean_path(path.map_or("", |path| path.as_str()));
        return (without(text, marker.start, marker.end), Some(path));
    }
    for link in LINK.captures_iter(text) {
        if let Some(path) = path_like(&link[1]) {
            let whole = link.get(0).map_or(0..0, |whole| whole.range());
            return (without(text, whole.start, whole.end), Some(path));
        }
    }
    let path = [&TICKED, &BRACKETED]
        .iter()
        .find_map(|quoted| {
            quoted
                .captures_iter(text)
                .find_map(|found| path_like(&found[1]))
        })
        .or_else(|| BARE.find(text).map(|found| clean_path(found.as_str())));
    (text.to_owned(), path)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn read(content: &str) -> (String, Option<String>) {
        claim(content)
    }

    #[test]
    fn each_way_of_naming_evidence() {
        for (content, text, path) in [
            ("Fast (evidence: `runs/a.log`)", "Fast", Some("runs/a.log")),
            (
                "Fast — EVİDENCE_PATH=runs/a.log.",
                "Fast",
                Some("runs/a.log"),
            ),
            ("Fast, evidence path: a.log", "Fast", Some("a.log")),
            ("Fast [run](a.log) here", "Fast here", Some("a.log")),
            (
                "see `a b` and `x.csv`",
                "see `a b` and `x.csv`",
                Some("x.csv"),
            ),
            ("in (b.svg) and c/d", "in (b.svg) and c/d", Some("b.svg")),
            ("in c/d.", "in c/d.", Some("c/d")),
            ("no_evidence: x", "no_evidence: x", None),
            ("evidence: ...", "", Some("")),
        ] {
            assert_eq!(
                read(content),
                (text.to_owned(), path.map(str::to_owned)),
                "{content}"
            );
        }
        // A combining mark is not part of a word to Python, so the label after it counts.
        assert_eq!(read("e\u{301}evidence: a").1.as_deref(), Some("a"));
    }
}
