//! `ai-spec-check`: the port of `omp-plugin/scripts/ai_spec_check.py`. It says which sections an
//! `AI-SPEC.md` has, and which of its evaluation claims an eval review backs with a file.

use std::fs;
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use crate::args;
use crate::files::{is_file, join, pure, resolve};
use crate::pyjson::{self, Value};
use crate::pytext::{self, is_decimal, is_space, is_word, strip};

const COMMAND: &str = "gsd ai-spec-check";

const SPEC: args::Spec = args::Spec {
    values: &["--repo", "--spec", "--eval-review"],
    flags: &[],
    python_only: &["--self-test"],
    operand: None,
};

const HELP: &str = "usage: gsd ai-spec-check [-h] [--repo DIR] [--spec FILE] [--eval-review FILE]

Check AI-SPEC.md sections and claim evidence.

  --repo DIR          repository root (default: cwd)
  --spec FILE         AI-SPEC.md path, relative to --repo (default: AI-SPEC.md)
  --eval-review FILE  EVAL-REVIEW.md path, relative to --repo; without it claims are unchecked

Exit codes: 1 = the spec is missing or unreadable, 2 = usage error or an eval review that
can't be read, 0 otherwise.";

/// The canonical sections in upstream order, each with the words that name it in a heading.
const SECTIONS: [(&str, &[&str]); 9] = [
    ("Failure Modes", &["failure modes", "failure mode"]),
    (
        "Domain Rubric Ingredients",
        &[
            "domain rubric ingredients",
            "domain rubric",
            "rubric ingredients",
        ],
    ),
    (
        "Framework Selection",
        &[
            "framework selection",
            "selected framework",
            "framework choice",
        ],
    ),
    (
        "Framework Quick Reference",
        &["framework quick reference", "quick reference"],
    ),
    ("Implementation Guidance", &["implementation guidance"]),
    (
        "AI Systems Best Practices",
        &["ai systems best practices", "best practices"],
    ),
    (
        "Evaluation Strategy",
        &["evaluation strategy", "eval strategy", "evaluation"],
    ),
    ("Guardrails", &["guardrails", "guardrail"]),
    (
        "Production Monitoring",
        &["production monitoring", "monitoring"],
    ),
];
const EVALUATION: usize = 6;

/// The file endings that make a lone name a path, in the order the pattern tries them.
const ENDINGS: [&str; 14] = [
    "py", "md", "json", "yaml", "yml", "toml", "ts", "tsx", "js", "jsx", "cfg", "sh", "txt", "csv",
];

/// Why there is no report.
enum Stop {
    /// Exit 2, as the script's usage errors.
    Unusable(String),
    /// Exit 1, where the script ends in a traceback.
    Failed(String),
}

/// Lower case, without a leading `Section N`, and with one space for all that isn't `a-z0-9`.
fn normalize(text: &str) -> String {
    let lowered = strip(text).to_lowercase();
    after_section_number(&lowered)
        .split(|c: char| !(c.is_ascii_lowercase() || c.is_ascii_digit()))
        .filter(|word| !word.is_empty())
        .collect::<Vec<_>>()
        .join(" ")
}

/// What follows `^section\s+[\d.]+[a-z]?\s*[:\-–—]?\s*`, or the whole text where that isn't found.
fn after_section_number(text: &str) -> &str {
    let Some(rest) = text.strip_prefix("section") else {
        return text;
    };
    let number = rest.trim_start_matches(is_space);
    let after = number.trim_start_matches(|c| is_decimal(c) || c == '.');
    if number.len() == rest.len() || after.len() == number.len() {
        return text;
    }
    let after = after
        .strip_prefix(|c: char| c.is_ascii_lowercase())
        .unwrap_or(after)
        .trim_start_matches(is_space);
    after
        .strip_prefix([':', '-', '–', '—'])
        .unwrap_or(after)
        .trim_start_matches(is_space)
}

/// A markdown heading's level and title, as `^(#{1,6})\s+(.+?)\s*$` reads them.
fn heading(line: &str) -> Option<(usize, &str)> {
    let level = line.len() - line.trim_start_matches('#').len();
    let rest = &line[level..];
    let title = rest.trim_start_matches(is_space);
    if !(1..=6).contains(&level) || title.len() == rest.len() {
        return None;
    }
    if !title.is_empty() {
        return Some((level, title.trim_end_matches(is_space)));
    }
    // Only white space: `\s+` leaves its last character to be the title.
    let (last, _) = rest.char_indices().next_back().filter(|&(at, _)| at > 0)?;
    Some((level, &rest[last..]))
}

struct Document<'a> {
    lines: Vec<&'a str>,
    /// Each heading's level, title and line.
    headings: Vec<(usize, &'a str, usize)>,
    /// Which heading names each section.
    named: [Option<usize>; 9],
}

impl<'a> Document<'a> {
    fn new(text: &'a str) -> Self {
        let lines = pytext::lines(text);
        let headings: Vec<_> = lines
            .iter()
            .enumerate()
            .filter_map(|(at, line)| heading(line).map(|(level, title)| (level, title, at)))
            .collect();
        let mut named = [None; 9];
        for (position, (_, title, _)) in headings.iter().enumerate() {
            let title = normalize(title);
            let found = SECTIONS.iter().enumerate().position(|(at, (_, aliases))| {
                named[at].is_none() && aliases.iter().any(|alias| title.contains(alias))
            });
            if let Some(found) = found {
                named[found] = Some(position);
            }
        }
        Self {
            lines,
            headings,
            named,
        }
    }

    /// The lines under a heading, up to the next one of its level or a shallower one.
    fn body(&self, position: usize) -> &[&'a str] {
        let (level, _, start) = self.headings[position];
        let end = self.headings[position + 1..]
            .iter()
            .find(|&&(next, _, _)| level >= next)
            .map_or(self.lines.len(), |&(_, _, at)| at);
        &self.lines[start + 1..end]
    }

    fn has(&self, section: usize) -> bool {
        self.named[section].is_some_and(|position| {
            self.body(position)
                .iter()
                .any(|line| heading(line).is_none() && !strip(line).is_empty())
        })
    }

    /// The claims of the evaluation section: its first table's rows, or its bullets.
    fn claims(&self) -> Vec<String> {
        let Some(position) = self.named[EVALUATION] else {
            return Vec::new();
        };
        let body = self.body(position);
        let rows: Vec<String> = table_rows(body, true)
            .iter()
            .filter_map(|cells| {
                let parts: Vec<&str> = cells
                    .iter()
                    .take(2)
                    .filter(|cell| !cell.is_empty())
                    .copied()
                    .collect();
                (!parts.is_empty()).then(|| parts.join(" — "))
            })
            .collect();
        if !rows.is_empty() {
            return rows;
        }
        body.iter()
            .filter_map(|line| bullet(line).map(str::to_owned))
            .collect()
    }
}

/// `^:?-+:?$`
fn is_rule(cell: &str) -> bool {
    let cell = cell.strip_prefix(':').unwrap_or(cell);
    let cell = cell.strip_suffix(':').unwrap_or(cell);
    !cell.is_empty() && cell.bytes().all(|byte| byte == b'-')
}

/// The data rows of the markdown tables, without their header rows: of them all, or of the first.
fn table_rows<'a>(lines: &[&'a str], first_only: bool) -> Vec<Vec<&'a str>> {
    let mut rows = Vec::new();
    let (mut header, mut table) = (false, false);
    for line in lines {
        let line = strip(line);
        if !line.starts_with('|') {
            if first_only && table {
                break;
            }
            header = false;
            continue;
        }
        table = true;
        let cells: Vec<&str> = line.trim_matches('|').split('|').map(strip).collect();
        if cells.iter().all(|cell| cell.is_empty() || is_rule(cell)) {
            continue;
        }
        if header {
            rows.push(cells);
        }
        header = true;
    }
    rows
}

/// The text of a bullet, as `^\s*[-*]\s+(?:\[[ xX]\]\s+)?(.+?)\s*$` takes it, if it isn't blank.
fn bullet(line: &str) -> Option<&str> {
    let rest = line.trim_start_matches(is_space).strip_prefix(['-', '*'])?;
    let mut text = rest.trim_start_matches(is_space);
    if text.len() == rest.len() {
        return None;
    }
    let boxed = ["[ ]", "[x]", "[X]"]
        .iter()
        .find_map(|mark| text.strip_prefix(mark));
    if let Some(after) = boxed {
        let tail = after.trim_start_matches(is_space);
        let spaces = after[..after.len() - tail.len()].chars().count();
        // The box is left out where space and then text follow it. With nothing but two or more
        // spaces after it, one of them is taken for the text.
        if spaces > 0 && !tail.is_empty() {
            text = tail;
        } else if spaces > 1 {
            return None;
        }
    }
    let text = text.trim_end_matches(is_space);
    (!text.is_empty()).then_some(text)
}

/// The path-like words of a text, as the script's pattern finds them: names joined by `/`, or one
/// name with a known ending.
fn path_tokens(text: &str) -> Vec<String> {
    let chars: Vec<char> = text.chars().collect();
    let run = |from: usize| {
        from + chars[from..]
            .iter()
            .take_while(|&&c| c.is_ascii_alphanumeric() || matches!(c, '_' | '.' | '-'))
            .count()
    };
    let folders = |mut end: usize| {
        let mut found = None;
        while chars.get(end) == Some(&'/') && run(end + 1) > end + 1 {
            end = run(end + 1);
            found = Some(end);
        }
        found
    };
    let ended = |start: usize, run: usize| {
        (start + 1..run)
            .rev()
            .filter(|&dot| chars[dot] == '.')
            .find_map(|dot| {
                ENDINGS.iter().find_map(|ending| {
                    let end = dot + 1 + ending.len();
                    let same = end <= run && ending.chars().eq(chars[dot + 1..end].iter().copied());
                    (same && !chars.get(end).is_some_and(|&c| is_word(c))).then_some(end)
                })
            })
    };
    let mut tokens: Vec<String> = Vec::new();
    let mut at = 0;
    while at < chars.len() {
        let start = at + usize::from(chars[at] == '/');
        let first = run(start);
        let end = if first > start {
            folders(first).or_else(|| ended(start, first))
        } else {
            None
        };
        let Some(end) = end else {
            at += 1;
            continue;
        };
        let token: String = chars[at..end].iter().collect();
        let token = token.trim_end_matches('.');
        if !token.is_empty() && !tokens.iter().any(|known| known == token) {
            tokens.push(token.to_owned());
        }
        at = end;
    }
    tokens
}

/// A row of the review's coverage table.
struct Row {
    dimension: String,
    status: String,
    finding: String,
}

fn review_rows(text: &str) -> Vec<Row> {
    table_rows(&pytext::lines(text), false)
        .into_iter()
        .filter_map(|cells| {
            let (name, status) = (cells.first()?, normalize(cells.get(1)?));
            let known = matches!(status.as_str(), "covered" | "partial" | "missing");
            (known && !name.is_empty()).then(|| Row {
                dimension: normalize(name),
                status,
                finding: cells.get(3).copied().unwrap_or_default().to_owned(),
            })
        })
        .collect()
}

/// The part of a claim before its first dash with space on both sides.
fn before_dash(claim: &str) -> &str {
    let spaced = claim.char_indices().find(|&(at, c)| {
        matches!(c, '-' | '–' | '—')
            && claim[..at].chars().next_back().is_some_and(is_space)
            && claim[at + c.len_utf8()..]
                .chars()
                .next()
                .is_some_and(is_space)
    });
    spaced.map_or(claim, |(at, _)| claim[..at].trim_end_matches(is_space))
}

/// The row for a claim: the one named as the whole claim, or as its part before a dash, or else the
/// first of those with the longest name found in it.
fn row_for<'a>(rows: &'a [Row], claim: &str) -> Option<&'a Row> {
    let whole = normalize(claim);
    let head = normalize(before_dash(claim));
    let named = |name: &str| rows.iter().find(|row| row.dimension == name);
    named(&whole)
        .or_else(|| named(&head).filter(|_| !head.is_empty()))
        .or_else(|| {
            rows.iter()
                .rev()
                .filter(|row| !row.dimension.is_empty() && whole.contains(&row.dimension))
                .max_by_key(|row| row.dimension.len())
        })
}

/// The first word that leads to a file under `root`, as that file's path there.
fn evidence(root: &Path, finding: &str) -> Result<Option<Vec<u8>>, Stop> {
    let unreadable = |path: PathBuf| Stop::Failed(format!("cannot read {}", path.display()));
    for token in path_tokens(finding) {
        let path = join(root, token.as_bytes());
        if !is_file(&path).map_err(unreadable)? {
            continue;
        }
        if let Ok(within) = resolve(&path).map_err(unreadable)?.strip_prefix(root) {
            return Ok(Some(within.as_os_str().as_bytes().to_vec()));
        }
    }
    Ok(None)
}

fn claim(root: &Path, number: usize, text: &str, rows: Option<&[Row]>) -> Result<Value, Stop> {
    let mut file = None;
    let status = match rows.map(|rows| row_for(rows, text)) {
        None => "unchecked",
        Some(None) => "missing",
        Some(Some(row)) => match row.status.as_str() {
            "missing" => "missing",
            "covered" => {
                file = evidence(root, &row.finding)?;
                if file.is_some() {
                    "implemented-and-evidenced"
                } else {
                    "implemented-unproven"
                }
            }
            _ => "implemented-unproven",
        },
    };
    let mut entries = vec![
        ("id", Value::text(&format!("CLM-{number}"))),
        ("text", Value::text(text)),
        ("status", Value::text(status)),
    ];
    if let Some(file) = file {
        entries.push(("evidence_path", Value::Str(pytext::decode(&file))));
    }
    Ok(Value::Ordered(entries))
}

fn report_value(present: bool, document: Option<&Document>, claims: Vec<Value>) -> Value {
    let sections = SECTIONS
        .iter()
        .enumerate()
        .map(|(at, (name, _))| {
            let found = document.is_some_and(|document| document.has(at));
            Value::Ordered(vec![
                ("name", Value::text(name)),
                ("present", Value::Bool(found)),
            ])
        })
        .collect();
    Value::Ordered(vec![
        ("spec_present", Value::Bool(present)),
        ("sections", Value::Array(sections)),
        ("claims", Value::Array(claims)),
    ])
}

/// The report, and whether the spec was there to read.
fn report(repo: &[u8], spec: &[u8], review: Option<&[u8]>) -> Result<(Value, bool), Stop> {
    let unreadable = |path: PathBuf| Stop::Failed(format!("cannot read {}", path.display()));
    let root = resolve(&pure(repo)).map_err(unreadable)?;
    let spec = join(&root, &pure_bytes(spec));
    let absent = || Ok((report_value(false, None, Vec::new()), false));
    if !is_file(&spec).map_err(unreadable)? {
        return absent();
    }
    let Ok(spec) = fs::read(&spec) else {
        return absent();
    };
    let spec = String::from_utf8_lossy(&spec);
    let mut rows = None;
    if let Some(review) = review {
        let review = join(&root, &pure_bytes(review));
        if is_file(&review).map_err(unreadable)? {
            let text = fs::read(&review).map_err(|error| {
                Stop::Unusable(format!(
                    "cannot read eval review '{}': {error}",
                    review.display()
                ))
            })?;
            rows = Some(review_rows(&String::from_utf8_lossy(&text)));
        }
    }
    let document = Document::new(&spec);
    let claims = document
        .claims()
        .iter()
        .enumerate()
        .map(|(at, text)| claim(&root, at + 1, text, rows.as_deref()))
        .collect::<Result<Vec<_>, _>>()?;
    Ok((report_value(true, Some(&document), claims), true))
}

/// The bytes of `Path(text)`, in which nothing at all is `.`.
fn pure_bytes(text: &[u8]) -> Vec<u8> {
    pure(text).as_os_str().as_bytes().to_vec()
}

pub fn run(arguments: &[&[u8]]) -> ExitCode {
    let given = match args::parse(arguments, &SPEC) {
        Ok(args::Parsed::Help) => return args::help(HELP),
        Ok(args::Parsed::Values(given)) => given,
        Err((message, argument)) => return args::usage_error(COMMAND, message, argument),
    };
    let last = |wanted: &str| {
        given
            .iter()
            .rev()
            .find(|(name, _)| *name == wanted)
            .map(|&(_, value)| value)
    };
    let found = report(
        last("--repo").unwrap_or(b"."),
        last("--spec").unwrap_or(b"AI-SPEC.md"),
        last("--eval-review"),
    );
    let written = found.and_then(|(value, present)| {
        let points = pyjson::dumps_unicode(&value);
        // Standard output takes a surrogate only where it stands for a byte of a file name.
        let lenient = pytext::forgiving_locale();
        let bytes = pytext::encode(&points)
            .filter(|_| lenient || points.iter().all(|&point| char::from_u32(point).is_some()))
            .ok_or_else(|| Stop::Failed("a path can't be written".to_owned()))?;
        Ok((bytes, present))
    });
    let (message, code) = match written {
        Ok((bytes, present)) => {
            let printed = args::print_bytes(&bytes);
            return if printed == ExitCode::SUCCESS && !present {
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn headings_bullets_and_numbers_as_the_patterns_read_them() {
        assert_eq!(heading("##  A title  "), Some((2, "A title")));
        assert_eq!(heading("#   "), Some((1, " ")));
        assert_eq!(heading("# "), None);
        assert_eq!(heading("#A"), None);
        assert_eq!(heading("####### A"), None);
        for (line, text) in [
            ("- [x] done ", Some("done")),
            ("* [x]", Some("[x]")),
            ("- [ ] ", Some("[ ]")),
            ("- [ ]  ", None),
            ("-[x] a", None),
            ("**bold**", None),
        ] {
            assert_eq!(bullet(line), text, "{line:?}");
        }
        assert_eq!(normalize("Section 4b — AI Systems"), "ai systems");
        assert_eq!(normalize("Sections 4"), "sections 4");
        assert_eq!(before_dash("a - b — c"), "a");
    }

    #[test]
    fn paths_as_the_pattern_finds_them() {
        for (text, found) in [
            ("see src/a/b.py, then x.tsx.", &["src/a/b.py", "x.tsx"][..]),
            ("./bench/run and /etc/x", &["./bench/run", "/etc/x"]),
            ("a//b and c/", &[]),
            ("a.pyc a.py_ .md x.json-x", &["x.json"]),
            ("notes.md.bak", &["notes.md"]),
        ] {
            assert_eq!(path_tokens(text), found, "{text:?}");
        }
    }
}
