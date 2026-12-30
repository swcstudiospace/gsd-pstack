//! `thread-store`, ported from `omp-plugin/scripts/thread_store.py`: which records under
//! `.planning/threads/` are sound, and what is wrong with the rest. It only reads.

use std::collections::{BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::sync::LazyLock;

use regex::Regex;

use crate::argparse::{Argument, Parser, Stop, Takes};
use crate::args;
use crate::files;
use crate::pyjson::{self, Value};
use crate::pyread;
use crate::pytext::{self, is_space};

const COMMAND: &str = "gsd thread-store";

const HELP: &str = "usage: gsd thread-store [REPO | --root DIR | --repo DIR] [--json] [--dry-run]

Checks the thread records of .planning/threads/ and prints them with what is wrong.
Exit codes: 0 every record is sound, 1 findings, 2 no readable threads folder.";

const STATUSES: &[&str] = &["open", "in_progress", "resolved"];

static PARSER: Parser = Parser {
    abbreviates: false,
    arguments: &[
        Argument::positional("path", Takes::Optional),
        Argument::option("--root"),
        Argument::option("--repo"),
        Argument::flag("--json"),
        Argument::flag("--dry-run"),
        Argument::flag("--self-test"),
    ],
    exclusive: &["path", "--root", "--repo"],
    one_required: false,
    commands: &[],
};

static REFERENCE: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"\.planning/threads/([A-Za-z0-9][A-Za-z0-9._-]*\.md)")
        .expect("the pattern is fixed")
});

/// A string as Python holds it.
type Text = Vec<u32>;

/// How the script ends without a report, with what it says.
enum Failed {
    /// Exit code 2: the threads folder can't be used.
    Unusable(String),
    /// A traceback and exit code 1.
    Broken(String),
}

#[derive(PartialEq, Eq, PartialOrd, Ord)]
struct Finding {
    path: Text,
    code: &'static str,
    detail: Text,
}

/// A sound record.
struct Thread {
    slug: Text,
    title: String,
    status: String,
    updated: String,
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
    let chosen = ["path", "--root", "--repo"]
        .into_iter()
        .filter_map(|name| given.last(name))
        .find(|value| !value.is_empty())
        .unwrap_or(b".");
    match report(&files::pure(chosen)) {
        Ok((report, sound)) => {
            let printed = args::print(&pyjson::dumps(&report));
            if printed != ExitCode::SUCCESS || !sound {
                ExitCode::from(args::FAILED)
            } else {
                ExitCode::SUCCESS
            }
        }
        Err(failed) => {
            let (why, code) = match failed {
                Failed::Unusable(why) => (why, args::USAGE),
                Failed::Broken(why) => (why, args::FAILED),
            };
            args::warn(&format!("{COMMAND}: error: {why}"));
            ExitCode::from(code)
        }
    }
}

fn shown(path: &Path) -> String {
    args::printable(path.as_os_str().as_encoded_bytes())
}

/// The threads folder of a repository, or of its `.planning` folder.
fn threads_folder(root: &Path) -> PathBuf {
    if files::name(root) == b".planning" {
        files::join(root, b"threads")
    } else {
        files::join(root, b".planning/threads")
    }
}

/// The report, and whether it has no findings.
fn report(root: &Path) -> Result<(Value, bool), Failed> {
    let threads = threads_folder(root);
    let is_folder = |path: &Path| {
        files::is_dir(path)
            .map_err(|path| Failed::Broken(format!("{} can't be looked at", shown(&path))))
    };
    if !is_folder(root)? || !is_folder(&threads)? {
        return Err(Failed::Unusable(format!(
            "threads directory '{}' does not exist or is not a readable directory",
            shown(&threads)
        )));
    }
    let unreadable =
        |path: &Path| Failed::Unusable(format!("threads directory: {} can't be read", shown(path)));
    let mut sound: Vec<Thread> = Vec::new();
    let mut findings: Vec<Finding> = Vec::new();
    let is_file = |path: &Path| files::is_file(path).map_err(|path| unreadable(&path));
    for (_, name) in files::sorted_names(&threads).map_err(|_| unreadable(&threads))? {
        let path = files::join(&threads, &name);
        if !is_file(&path)? {
            continue;
        }
        let Some(stem) = markdown_stem(&name) else {
            continue;
        };
        let relative = relative(&path, root);
        let mut found = |code, detail: Text| {
            findings.push(Finding {
                path: relative.clone(),
                code,
                detail,
            });
        };
        let text = match pyread::read_text(&path) {
            Ok(text) => text,
            Err(said) => {
                let mut detail = points("cannot be read as UTF-8: ");
                detail.extend(said);
                found("unreadable_record", detail);
                continue;
            }
        };
        let (mut fields, body) = match frontmatter(&text) {
            Ok(read) => read,
            Err(detail) => {
                found("bad_frontmatter", detail);
                continue;
            }
        };
        let mut wrong = false;
        let mut record = |code, detail: Text| {
            wrong = true;
            found(code, detail);
        };
        let slug = fields.remove("slug").unwrap_or_default();
        let status = fields.remove("status").unwrap_or_default();
        if slug.is_empty() {
            record("missing_field", points("missing slug"));
        } else if points(&slug) != pytext::decode(stem) {
            let mut detail = points(&format!("slug '{slug}' differs from filename stem '"));
            detail.extend(pytext::decode(stem));
            detail.push(u32::from('\''));
            record("slug_mismatch", detail);
        }
        if status.is_empty() {
            record("missing_field", points("missing status"));
        } else if !STATUSES.contains(&status.as_str()) {
            let detail = format!("status '{status}' is not one of {}", STATUSES.join(", "));
            record("invalid_status", points(&detail));
        }
        let references: BTreeSet<&str> = REFERENCE
            .captures_iter(&body)
            .filter_map(|found| found.get(1).map(|name| name.as_str()))
            .collect();
        for reference in references {
            if !is_file(&files::join(&threads, reference.as_bytes()))? {
                let detail =
                    format!("references '.planning/threads/{reference}' which does not exist");
                record("dangling_ref", points(&detail));
            }
        }
        if !wrong {
            sound.push(Thread {
                slug: points(&slug),
                title: fields.remove("title").unwrap_or_default(),
                status,
                updated: fields.remove("updated").unwrap_or_default(),
            });
        }
    }
    // Both sorts keep the order of equal items, as Python's does.
    sound.sort_by(|one, other| one.slug.cmp(&other.slug));
    findings.sort();
    let clean = findings.is_empty();
    Ok((written(sound, findings), clean))
}

fn written(sound: Vec<Thread>, findings: Vec<Finding>) -> Value {
    let open = sound
        .iter()
        .filter(|thread| thread.status != "resolved")
        .count();
    let resolved = sound.len() - open;
    let threads = sound
        .into_iter()
        .map(|thread| {
            Value::object([
                ("slug", Value::Str(thread.slug)),
                ("title", Value::text(&thread.title)),
                ("status", Value::text(&thread.status)),
                ("updated", Value::text(&thread.updated)),
            ])
        })
        .collect();
    let findings = findings
        .into_iter()
        .map(|finding| {
            Value::object([
                ("code", Value::text(finding.code)),
                ("path", Value::Str(finding.path)),
                ("detail", Value::Str(finding.detail)),
            ])
        })
        .collect();
    Value::object([
        ("threads", Value::Array(threads)),
        (
            "counts",
            Value::object([
                ("open", Value::count(open)),
                ("resolved", Value::count(resolved)),
            ]),
        ),
        ("findings", Value::Array(findings)),
    ])
}

fn points(text: &str) -> Text {
    text.chars().map(u32::from).collect()
}

/// `Path.stem` of a name whose `suffix` is `.md` in either case. `.md` alone has no suffix.
fn markdown_stem(name: &[u8]) -> Option<&[u8]> {
    let (stem, suffix) = name.split_at(name.iter().rposition(|&byte| byte == b'.')?);
    (!stem.is_empty() && suffix.eq_ignore_ascii_case(b".md")).then_some(stem)
}

/// The path from the root, both with their links followed, or the name alone where it leads outside.
fn relative(path: &Path, root: &Path) -> Text {
    let from_root = files::resolve(path).ok().zip(files::resolve(root).ok());
    let bytes = from_root
        .as_ref()
        .and_then(|(path, root)| path.strip_prefix(root).ok())
        .map_or_else(
            || files::name(path),
            |relative| relative.as_os_str().as_encoded_bytes(),
        );
    pytext::decode(bytes)
}

/// The keys of the leading `---` block and the text after it, or why there is no such block.
fn frontmatter(text: &str) -> Result<(BTreeMap<&str, String>, String), Text> {
    let lines = pytext::lines(text);
    let fence = |line: &&str| pytext::strip(line) == "---";
    if !lines.first().is_some_and(fence) {
        return Err(points("missing opening '---' frontmatter delimiter"));
    }
    let Some(closing) = lines.iter().skip(1).position(fence).map(|at| at + 1) else {
        return Err(points("unterminated frontmatter block (no closing '---')"));
    };
    let mut fields = BTreeMap::new();
    for (index, line) in lines.iter().enumerate().take(closing).skip(1) {
        if pytext::strip(line).is_empty() || line.trim_start_matches(is_space).starts_with('#') {
            continue;
        }
        let pair = line
            .split_once(':')
            .map(|(key, value)| (pytext::strip(key), pytext::strip(value)))
            .filter(|(key, _)| !key.is_empty());
        let Some((key, value)) = pair else {
            let mut detail = points(&format!("malformed frontmatter line {}: ", index + 1));
            pyread::quote(&points(pytext::strip(line)), &mut detail);
            return Err(detail);
        };
        if fields.contains_key(key) {
            return Err(points(&format!("duplicate frontmatter key '{key}'")));
        }
        let unquoted = ['"', '\'']
            .into_iter()
            .find_map(|mark| value.strip_prefix(mark)?.strip_suffix(mark));
        fields.insert(key, unquoted.unwrap_or(value).to_owned());
    }
    Ok((fields, lines[closing + 1..].join("\n")))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn markdown_names_as_pathlib_splits_them() {
        for (name, stem) in [
            ("a.md", Some("a")),
            ("a.b.MD", Some("a.b")),
            ("..md", Some(".")),
            (".md", None),
            ("a.md.", None),
            ("a.mdx", None),
            ("md", None),
        ] {
            assert_eq!(
                markdown_stem(name.as_bytes()),
                stem.map(str::as_bytes),
                "{name}"
            );
        }
    }
}
