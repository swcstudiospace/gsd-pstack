//! `pr-tidy-check`: the port of `omp-plugin/scripts/pr_tidy_check.py`. From one pull request written
//! as `{title, body, files}` it says what would make it hard to review. It reads only that file.

use std::process::ExitCode;

use crate::args;
use crate::files::pure;
use crate::pyint::{self, MOST_DIGITS, Number, add, printed};
use crate::pyjson::{self, Loaded, Value};
use crate::pyread;
use crate::pytext::{is_space, is_word, strip_points};

const COMMAND: &str = "gsd pr-tidy-check";

const SPEC: args::Spec = args::Spec {
    values: &["--input", "--max-files", "--max-diff"],
    flags: &[],
    python_only: &["--self-test"],
    operand: None,
};

const HELP: &str = "usage: gsd pr-tidy-check [-h] --input FILE [--max-files N] [--max-diff N]

Read-only PR reviewability check over a {title, body, files} fixture; prints
JSON findings to stdout.

  --input FILE   PR fixture JSON file
  --max-files N  blocker ceiling on changed files (default: 20)
  --max-diff N   blocker ceiling on changed lines (default: 400)

Exit codes: 0 = no blocker findings (warnings allowed), 1 = blockers listed,
2 = usage error or malformed fixture.";

const LOCKFILES: [&str; 7] = [
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "cargo.lock",
    "poetry.lock",
    "gemfile.lock",
    "uv.lock",
];
const GENERATED_SUFFIXES: [&str; 5] = [".pb.go", "_pb2.py", ".min.js", ".min.css", ".map"];
const CODE_SUFFIXES: [&str; 19] = [
    ".py", ".js", ".ts", ".tsx", ".jsx", ".mjs", ".cjs", ".go", ".rs", ".java", ".kt", ".rb",
    ".php", ".swift", ".c", ".h", ".cpp", ".cc", ".sh",
];

/// Why there is no report.
enum Stop {
    /// Exit 2, as the script's usage errors and malformed input.
    Unusable(String),
    /// Exit 1, where the script ends in a traceback.
    Failed(String),
}

fn malformed(what: impl Into<String>) -> Stop {
    Stop::Unusable(format!("malformed fixture: {}", what.into()))
}

fn points(text: &str) -> Vec<u32> {
    text.chars().map(u32::from).collect()
}

/// The text with each surrogate as the replacement character, which no rule here tells apart.
fn lossy(points: &[u32]) -> String {
    points
        .iter()
        .map(|&point| char::from_u32(point).unwrap_or(char::REPLACEMENT_CHARACTER))
        .collect()
}

#[derive(Debug, PartialEq, Eq)]
struct Kind {
    generated: bool,
    test: bool,
    source: bool,
}

/// What a path looks like, from its lower-case form.
fn kind(path: &str) -> Kind {
    let lower = path.to_lowercase();
    let parts: Vec<&str> = lower.split('/').collect();
    let base = parts.last().copied().unwrap_or_default();
    let within = |names: &[&str]| parts.iter().any(|part| names.contains(part));
    let ends = |suffixes: &[&str]| suffixes.iter().any(|suffix| lower.ends_with(suffix));
    let generated = within(&["generated", "__generated__"])
        || LOCKFILES.contains(&base)
        || base.ends_with(".lock")
        || lower.contains(".generated.")
        || lower.ends_with(".generated")
        || ends(&GENERATED_SUFFIXES);
    let test = within(&["test", "tests", "__tests__", "spec", "specs"])
        || base.starts_with("test_")
        || ["_test.", ".test.", ".spec."]
            .iter()
            .any(|mark| base.contains(mark));
    Kind {
        generated,
        test,
        source: !generated && !test && ends(&CODE_SUFFIXES),
    }
}

/// Where `word`, in ASCII lower case, is found in any case, as `re.IGNORECASE` reads it: what
/// stands before it and after it.
fn found<'a>(text: &'a str, word: &'a str) -> impl Iterator<Item = (&'a str, &'a str)> {
    text.char_indices().filter_map(move |(at, _)| {
        let mut rest = text[at..].chars();
        let same = word.chars().all(|wanted| {
            rest.next().is_some_and(|found| {
                found.eq_ignore_ascii_case(&wanted) || (wanted == 's' && found == 'ſ')
            })
        });
        same.then(|| (&text[..at], rest.as_str()))
    })
}

fn starts_word(before: &str) -> bool {
    !before.chars().next_back().is_some_and(is_word)
}

fn ends_word(after: &str) -> bool {
    !after.chars().next().is_some_and(is_word)
}

/// `tl;?dr|\bsummary\b`
fn has_summary(body: &str) -> bool {
    found(body, "tldr").next().is_some()
        || found(body, "tl;dr").next().is_some()
        || found(body, "summary").any(|(before, after)| starts_word(before) && ends_word(after))
}

/// `\btests?\b`
fn mentions_tests(body: &str) -> bool {
    ["test", "tests"].into_iter().any(|word| {
        found(body, word).any(|(before, after)| starts_word(before) && ends_word(after))
    })
}

struct Entry {
    path: Vec<u32>,
    added: Number,
    deleted: Number,
}

struct Pull {
    title: Vec<u32>,
    body: Vec<u32>,
    files: Vec<Entry>,
}

/// The pull request in a parsed fixture, checked in the order the script checks it.
fn validate(payload: &Loaded) -> Result<Pull, Stop> {
    let Loaded::Object(payload) = payload else {
        return Err(malformed("fixture must be a JSON object"));
    };
    let field = |key: &str| {
        payload
            .get(&points(key))
            .ok_or_else(|| malformed(format!("fixture is missing '{key}'")))
    };
    let (title, body, files) = (field("title")?, field("body")?, field("files")?);
    let Loaded::Str(title) = title else {
        return Err(malformed("title must be a string"));
    };
    let Loaded::Str(body) = body else {
        return Err(malformed("body must be a string"));
    };
    let Loaded::Array(files) = files else {
        return Err(malformed("files must be a list"));
    };
    let mut checked = Vec::new();
    for (index, entry) in files.iter().enumerate() {
        let here = format!("files[{index}]");
        let Loaded::Object(entry) = entry else {
            return Err(malformed(format!("{here} must be an object")));
        };
        let field = |key: &str| {
            entry
                .get(&points(key))
                .ok_or_else(|| malformed(format!("{here} is missing '{key}'")))
        };
        let (path, added, deleted) = (field("path")?, field("added")?, field("deleted")?);
        let path = match path {
            Loaded::Str(path) if !strip_points(path).is_empty() => path.clone(),
            _ => return Err(malformed(format!("{here}.path must be a non-empty string"))),
        };
        let count = |value: &Loaded, key: &str| match value {
            Loaded::Int(written) => {
                // `-0` is zero, which isn't negative.
                let digits = written.trim_start_matches('-');
                if digits.len() < written.len() && digits.bytes().any(|digit| digit != b'0') {
                    return Err(malformed(format!("{here}.{key} must not be negative")));
                }
                pyint::number(digits).ok_or_else(|| malformed(format!("{here}.{key} is too long")))
            }
            _ => Err(malformed(format!("{here}.{key} must be an integer"))),
        };
        checked.push(Entry {
            path,
            added: count(added, "added")?,
            deleted: count(deleted, "deleted")?,
        });
    }
    Ok(Pull {
        title: title.clone(),
        body: body.clone(),
        files: checked,
    })
}

struct Report {
    value: Value,
    blocked: bool,
}

fn check(pull: &Pull, max_files: &Number, max_diff: &Number) -> Result<Report, Stop> {
    let zero = || (1, "0".to_owned());
    let added = pull.files.iter().fold(zero(), |sum, f| add(&sum, &f.added));
    let deleted = pull
        .files
        .iter()
        .fold(zero(), |sum, f| add(&sum, &f.deleted));
    let lines = add(&added, &deleted);
    let kinds: Vec<Kind> = pull.files.iter().map(|f| kind(&lossy(&f.path))).collect();
    let generated = kinds.iter().filter(|kind| kind.generated).count();
    let tests = kinds.iter().filter(|kind| kind.test).count();
    let sources = kinds.iter().filter(|kind| kind.source).count();
    let files = pull.files.len();

    let mut findings: Vec<(&str, &str, String)> = Vec::new();
    let mut find = |id, severity, summary: &str| findings.push((id, severity, summary.to_owned()));
    if strip_points(&pull.title).is_empty() {
        find("missing_title", "warning", "PR title is blank");
    }
    if strip_points(&pull.body).is_empty() {
        find("missing_description", "warning", "PR body is blank");
    } else {
        let body = lossy(&pull.body);
        if !has_summary(&body) {
            find(
                "missing_tldr",
                "warning",
                "PR body has no TL;DR/Summary marker",
            );
        }
        if !mentions_tests(&body) {
            find(
                "missing_test_plan",
                "warning",
                "PR body never mentions tests",
            );
        }
    }
    if files == 0 {
        find("empty_diff", "warning", "PR changes no files");
    }
    if (files.to_string().len(), files.to_string()) > *max_files {
        let summary = format!(
            "{files} files changed, ceiling is {}; consider splitting the PR",
            max_files.1
        );
        find("too_many_files", "blocker", &summary);
    }
    if lines > *max_diff {
        // Python refuses to write a longer number, which the script reports as a malformed fixture.
        if lines.0 > MOST_DIGITS {
            return Err(malformed("the changed lines are too long a number"));
        }
        let summary = format!(
            "{} changed lines, ceiling is {}; consider splitting the PR",
            lines.1, max_diff.1
        );
        find("diff_too_large", "blocker", &summary);
    }
    if files != 0 && generated == files {
        find(
            "generated_only_diff",
            "blocker",
            "every changed file is generated; there is no hand-written change to review",
        );
    }
    if sources != 0 && tests == 0 {
        find(
            "missing_test_change",
            "blocker",
            "source files changed with no test-file change alongside them",
        );
    }

    findings.sort();
    let of = |severity: &str| findings.iter().filter(|f| f.1 == severity).count();
    let (blockers, warnings, total) = (of("blocker"), of("warning"), findings.len());
    let findings = findings
        .into_iter()
        .map(|(id, severity, summary)| {
            Value::object([
                ("id", Value::Str(points(id))),
                ("severity", Value::Str(points(severity))),
                ("summary", Value::Str(points(&summary))),
            ])
        })
        .collect();
    let counts = Value::object([
        ("added", printed(&added)),
        ("blockers", Value::count(blockers)),
        ("deleted", printed(&deleted)),
        ("diff_lines", printed(&lines)),
        ("files", Value::count(files)),
        ("generated_files", Value::count(generated)),
        ("max_diff_lines", printed(max_diff)),
        ("max_files", printed(max_files)),
        ("source_files", Value::count(sources)),
        ("test_files", Value::count(tests)),
        ("total", Value::count(total)),
        ("warnings", Value::count(warnings)),
    ]);
    let value = Value::object([("counts", counts), ("findings", Value::Array(findings))]);
    Ok(Report {
        value,
        blocked: blockers != 0,
    })
}

fn report(given: &[(&str, &[u8])]) -> Result<Report, Stop> {
    let last = |wanted: &str| {
        given
            .iter()
            .rev()
            .find(|(name, _)| *name == wanted)
            .map(|&(_, value)| value)
    };
    let input = last("--input")
        .filter(|input| !input.is_empty())
        .ok_or_else(|| Stop::Unusable("--input is required".to_owned()))?;
    let ceiling = |name: &str, default: &str| {
        // The parser has already refused what `int` refuses.
        let (negative, number) = pyint::parse(last(name).unwrap_or(default.as_bytes()))
            .ok_or_else(|| Stop::Unusable(format!("invalid int value for {name}")))?;
        if negative {
            return Err(Stop::Unusable("ceilings must not be negative".to_owned()));
        }
        Ok(number)
    };
    let max_files = ceiling("--max-files", "20")?;
    let max_diff = ceiling("--max-diff", "400")?;
    let unreadable = |why: String| Stop::Unusable(format!("cannot read input fixture: {why}"));
    let payload = match pyread::read_json(&pure(input)) {
        Ok(Ok(payload)) => payload,
        Ok(Err(said)) => return Err(unreadable(lossy(&said))),
        Err(_) => return Err(Stop::Failed("the JSON is nested too deeply".to_owned())),
    };
    check(&validate(&payload)?, &max_files, &max_diff)
}

pub fn run(arguments: &[&[u8]]) -> ExitCode {
    // `argparse` turns each value into an `int` as it reads it, so a bad one beats a later `--help`.
    let integer = |name: &str, value: &[u8]| {
        !matches!(name, "--max-files" | "--max-diff") || pyint::parse(value).is_some()
    };
    let given = match args::parse_checked(arguments, &SPEC, integer) {
        Ok(args::Parsed::Help) => return args::help(HELP),
        Ok(args::Parsed::Values(given)) => given,
        Err((message, argument)) => return args::usage_error(COMMAND, message, argument),
    };
    let (message, code) = match report(&given) {
        Ok(report) => {
            let printed = args::print(&pyjson::dumps(&report.value));
            return if printed == ExitCode::SUCCESS && report.blocked {
                ExitCode::from(args::FAILED)
            } else {
                printed
            };
        }
        Err(Stop::Unusable(message)) => (message, args::USAGE),
        Err(Stop::Failed(message)) => (message, args::FAILED),
    };
    args::warn(&format!(
        "{COMMAND}: error: {}",
        message.trim_matches(is_space)
    ));
    ExitCode::from(code)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn markers_as_the_patterns_find_them() {
        for body in ["TL;DR", "xtldry", "the Summary.", "ſummary"] {
            assert!(has_summary(body), "{body}");
        }
        assert!(!has_summary("summarys tl:dr _summary"));
        assert!(mentions_tests("unit TESTS.") && mentions_tests("a test"));
        assert!(!mentions_tests("testing contests test_x"));
    }

    #[test]
    fn paths_as_the_script_sorts_them() {
        let of = |path: &str| {
            let kind = kind(path);
            (kind.generated, kind.test, kind.source)
        };
        assert_eq!(of("src/a.PY"), (false, false, true));
        assert_eq!(of("Tests/a.py"), (false, true, false));
        assert_eq!(of("x/__generated__/a.py"), (true, false, false));
        assert_eq!(of("a.generated"), (true, false, false));
        assert_eq!(of("docs/a.md"), (false, false, false));
    }
}
