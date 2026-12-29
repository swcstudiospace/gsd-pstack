//! `orchestrate-plan-check`: the port of `omp-plugin/scripts/orchestrate_plan_check.py`. It says of
//! each adapter of an orchestrate tree whether it advertises its stdin, stdout and exit codes. It only
//! reads.

use std::collections::BTreeSet;
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use crate::args;
use crate::files::{self, join, pure};
use crate::pyjson::{self, Loaded, Value};
use crate::pyread;
use crate::pytext::{self, digit, is_decimal, is_space, is_word, strip_points};

const COMMAND: &str = "gsd orchestrate-plan-check";

const SPEC: args::Spec = args::Spec {
    values: &["--root"],
    flags: &[],
    python_only: &["--self-test"],
    operand: None,
};

const HELP: &str = "usage: gsd orchestrate-plan-check [-h] --root DIR

Read-only check that every orchestrate adapter advertises its stdin, stdout and
exit-code contract; prints sorted JSON to stdout.

  --root DIR  the adapters directory itself, a scripts directory, the skill
              directory or the plugin root

Exit codes: 0 = every adapter advertises the full contract, 1 = findings,
2 = usage error.";

const SOURCE_SUFFIXES: [&str; 7] = [".cjs", ".js", ".mjs", ".py", ".sh", ".ts", ".tsx"];
const EXCLUDED: [&str; 5] = ["__tests__", "node_modules", "support", "test", "tests"];
/// The most digits Python's `int` reads from a string.
const MOST_DIGITS: usize = 4300;

/// Python's `str`, which may hold surrogates.
type Text = Vec<u32>;

/// Why there is no report.
enum Stop {
    /// Exit 2, as the script's usage errors.
    Unusable(String),
    /// Exit 1, where the script ends in a traceback.
    Failed(String),
}

fn text(value: &str) -> Text {
    value.chars().map(u32::from).collect()
}

fn cannot(path: PathBuf) -> Stop {
    let shown = args::printable(path.as_os_str().as_bytes());
    Stop::Failed(format!("cannot look at {shown}"))
}

/// A finding, in the order the report sorts them: its id, path and detail.
type Finding = (&'static str, Text, Text);

/// A contract as the report shows it.
struct Contract {
    stdin: Option<Text>,
    stdout: Option<Text>,
    exit_codes: BTreeSet<u64>,
}

/// Whether `lower()` of a name is one of the directories that hold no adapter.
fn excluded(name: &[u8]) -> bool {
    let name = String::from_utf8_lossy(name).to_lowercase();
    EXCLUDED.contains(&name.as_str())
}

/// `\bword\b` or `lead.word`, anywhere in the text: `process.stdin|\bstdin\b` and its like. A `--`
/// before the word ends a word too.
fn mentions(text: &str, word: &str) -> bool {
    text.match_indices(word).any(|(at, _)| {
        let (before, after) = (&text[..at], &text[at + word.len()..]);
        before.ends_with("process.")
            || (!before.chars().next_back().is_some_and(is_word)
                && !after.chars().next().is_some_and(is_word))
    })
}

fn names_stdin(source: &str) -> bool {
    mentions(source, "stdin")
}

fn names_stdout(source: &str) -> bool {
    mentions(source, "stdout")
        || source.match_indices("console.log").any(|(at, found)| {
            let after = &source[at + found.len()..];
            !after.chars().next().is_some_and(is_word)
        })
}

/// The digits of `^\s*=\s*(\d+)`, or of `^\s*\(\s*(\d+)\s*\)` for a call.
fn literal(after: &str, call: bool) -> Option<&str> {
    let rest = after.trim_start_matches(is_space);
    let rest = rest.strip_prefix(if call { '(' } else { '=' })?;
    let rest = rest.trim_start_matches(is_space);
    let end = rest.find(|c| !is_decimal(c)).unwrap_or(rest.len());
    let (digits, rest) = rest.split_at(end);
    if digits.is_empty() || (call && !rest.trim_start_matches(is_space).starts_with(')')) {
        return None;
    }
    Some(digits)
}

/// The literal exit codes of a source that lie in 0..=255.
fn exit_codes(source: &str, codes: &mut BTreeSet<u64>) -> Result<(), Stop> {
    let calls = [
        ("process.exit", true),
        ("sys.exit", true),
        ("process.exitCode", false),
    ];
    for (name, call) in calls {
        for (at, found) in source.match_indices(name) {
            let Some(digits) = literal(&source[at + found.len()..], call) else {
                continue;
            };
            if digits.chars().count() > MOST_DIGITS {
                return Err(Stop::Failed("an exit code is too long".to_owned()));
            }
            let code = digits.chars().try_fold(0u64, |code, c| {
                Some(code * 10 + digit(c)).filter(|&code| code <= 255)
            });
            codes.extend(code);
        }
    }
    Ok(())
}

/// `Path.suffix` of a name, if it is that of a source file.
fn is_source(name: &[u8]) -> bool {
    match name.iter().rposition(|&byte| byte == b'.') {
        Some(at) if at > 0 && at + 1 < name.len() => SOURCE_SUFFIXES
            .iter()
            .any(|suffix| name[at..].eq_ignore_ascii_case(suffix.as_bytes())),
        _ => false,
    }
}

/// The texts of an adapter's source files, outside its test and support directories.
fn source_texts(adapter: &Path) -> Result<Vec<String>, Stop> {
    let mut texts = Vec::new();
    for relative in files::walk(adapter).map_err(cannot)? {
        let path = adapter.join(&relative);
        if !files::is_file(&path).map_err(cannot)? {
            continue;
        }
        let mut parts: Vec<Vec<u8>> = relative
            .into_os_string()
            .into_vec()
            .split(|&byte| byte == b'/')
            .map(<[u8]>::to_vec)
            .collect();
        let Some(name) = parts.pop() else {
            continue;
        };
        if !is_source(&name) || parts.iter().any(|part| excluded(part)) {
            continue;
        }
        // A file that can't be read, or isn't UTF-8, is passed over.
        if let Ok(text) = pyread::read_text(&path) {
            texts.push(text);
        }
    }
    Ok(texts)
}

/// The contract a `contract.json` states, with what is wrong with it.
fn from_manifest(path: &Path) -> Result<(Contract, Option<Text>), Stop> {
    let mut contract = Contract {
        stdin: None,
        stdout: None,
        exit_codes: BTreeSet::new(),
    };
    let data = match pyread::read_json(path) {
        Ok(Ok(data)) => data,
        Ok(Err(said)) => return Ok((contract, Some(said))),
        Err(_) => return Err(Stop::Failed("the JSON is nested too deeply".to_owned())),
    };
    let Loaded::Object(data) = data else {
        return Ok((contract, Some(text("top level must be a JSON object"))));
    };
    let stated = |key: &str| match data.get(&text(key)) {
        Some(Loaded::Str(value)) => Some(strip_points(value).to_vec()).filter(|v| !v.is_empty()),
        _ => None,
    };
    contract.stdin = stated("stdin");
    contract.stdout = stated("stdout");
    let codes = match data.get(&text("exit_codes")) {
        Some(Loaded::Array(codes)) if !codes.is_empty() => codes
            .iter()
            .map(|code| match code {
                Loaded::Int(written) => written.parse().ok().filter(|&code: &u64| code <= 255),
                _ => None,
            })
            .collect::<Option<BTreeSet<u64>>>(),
        _ => None,
    };
    let mut problems = Vec::new();
    if contract.stdin.is_none() {
        problems.push("stdin must be a non-empty string");
    }
    if contract.stdout.is_none() {
        problems.push("stdout must be a non-empty string");
    }
    match codes {
        Some(codes) => contract.exit_codes = codes,
        None => problems.push("exit_codes must be a non-empty array of integers in 0..255"),
    }
    let problem = (!problems.is_empty()).then(|| text(&problems.join("; ")));
    Ok((contract, problem))
}

/// The contract of one adapter: the one its `contract.json` states, or what its sources advertise.
fn advertised(
    adapter: &Path,
    name: &[u32],
    relative: &[u32],
    findings: &mut Vec<Finding>,
) -> Result<Contract, Stop> {
    let manifest = join(adapter, b"contract.json");
    if files::is_file(&manifest).map_err(cannot)? {
        let (contract, problem) = from_manifest(&manifest)?;
        if let Some(problem) = problem {
            let mut detail = text("malformed contract.json: ");
            detail.extend(problem);
            let path = below(relative, &text("contract.json"));
            findings.push(("malformed_contract", path, detail));
        }
        return Ok(contract);
    }
    let texts = source_texts(adapter)?;
    let advertised = |seen: bool| seen.then(|| text("advertised"));
    let mut contract = Contract {
        stdin: advertised(texts.iter().any(|source| names_stdin(source))),
        stdout: advertised(texts.iter().any(|source| names_stdout(source))),
        exit_codes: BTreeSet::new(),
    };
    for source in &texts {
        exit_codes(source, &mut contract.exit_codes)?;
    }
    let missing = [
        (
            contract.stdin.is_none(),
            "missing_contract_stdin",
            "a stdin contract",
        ),
        (
            contract.stdout.is_none(),
            "missing_contract_stdout",
            "a stdout contract",
        ),
        (
            contract.exit_codes.is_empty(),
            "missing_contract_exit_codes",
            "exit codes",
        ),
    ];
    for (_, id, what) in missing.into_iter().filter(|(missing, ..)| *missing) {
        let mut detail = text("adapter '");
        detail.extend_from_slice(name);
        detail.extend(text(&format!("' does not advertise {what}")));
        findings.push((id, relative.to_vec(), detail));
    }
    Ok(contract)
}

/// A path below another, both as the report writes them, where `.` is the root itself.
fn below(directory: &[u32], name: &[u32]) -> Text {
    if directory == [u32::from('.')] {
        return name.to_vec();
    }
    let mut path = directory.to_vec();
    path.push(u32::from('/'));
    path.extend_from_slice(name);
    path
}

/// The adapters by name, and what is wrong with them.
type Checked = (Vec<(Text, Contract)>, Vec<Finding>);

/// The adapters directory of the tree, with its path from the root.
fn adapters_directory(root: &Path) -> Result<Option<(PathBuf, &'static str)>, Stop> {
    let mut candidates = Vec::new();
    if files::name(root) == b"adapters" {
        candidates.push((root.to_path_buf(), "."));
    }
    for relative in [
        "adapters",
        "scripts/adapters",
        "skills/orchestrate/scripts/adapters",
    ] {
        candidates.push((join(root, relative.as_bytes()), relative));
    }
    for (path, relative) in candidates {
        if files::is_dir(&path).map_err(cannot)? {
            return Ok(Some((path, relative)));
        }
    }
    Ok(None)
}

fn check(root: &Path) -> Result<Checked, Stop> {
    let mut adapters = Vec::new();
    let mut findings = Vec::new();
    let Some((directory, relative)) = adapters_directory(root)? else {
        let mut detail = text("no adapters directory found under '");
        detail.extend(pytext::decode(files::name(root)));
        detail.extend(text("'"));
        findings.push(("missing_adapters_dir", text("."), detail));
        return Ok((adapters, findings));
    };
    let relative = text(relative);
    let Ok(children) = files::sorted_names(&directory) else {
        let detail = text("adapters directory is unreadable");
        findings.push(("missing_adapters_dir", relative, detail));
        return Ok((adapters, findings));
    };
    for (shown, name) in children {
        let child = join(&directory, &name);
        if !files::is_dir(&child).map_err(cannot)? || excluded(&name) || name.starts_with(b".") {
            continue;
        }
        let contract = advertised(&child, &shown, &below(&relative, &shown), &mut findings)?;
        adapters.push((shown, contract));
    }
    if adapters.is_empty() {
        let detail = text("adapters directory contains no adapter subdirectories");
        findings.push(("no_adapters", relative, detail));
    }
    findings.sort();
    Ok((adapters, findings))
}

fn value(adapters: Vec<(Text, Contract)>, findings: Vec<Finding>) -> Value {
    let stated = |value: Option<Text>| value.map_or(Value::Null, Value::Str);
    let adapters = adapters
        .into_iter()
        .map(|(name, contract)| {
            let codes = contract.exit_codes.into_iter().map(Value::Int).collect();
            let contract = Value::object([
                ("exit_codes", Value::Array(codes)),
                ("stdin", stated(contract.stdin)),
                ("stdout", stated(contract.stdout)),
            ]);
            Value::object([("contract", contract), ("name", Value::Str(name))])
        })
        .collect();
    let findings = findings
        .into_iter()
        .map(|(id, path, detail)| {
            Value::object([
                ("detail", Value::Str(detail)),
                ("id", Value::Str(text(id))),
                ("path", Value::Str(path)),
            ])
        })
        .collect();
    Value::object([
        ("adapters", Value::Array(adapters)),
        ("findings", Value::Array(findings)),
    ])
}

/// The report and whether it holds findings.
fn report(root: Option<&[u8]>) -> Result<(Value, bool), Stop> {
    let given = root
        .filter(|given| !given.is_empty())
        .ok_or_else(|| Stop::Unusable("--root is required".to_owned()))?;
    let root = pure(given);
    if !files::is_dir(&root).map_err(cannot)? {
        let shown = args::printable(root.as_os_str().as_bytes());
        return Err(Stop::Unusable(format!(
            "root '{shown}' does not exist or is not a directory"
        )));
    }
    let (adapters, findings) = check(&root)?;
    let found = !findings.is_empty();
    Ok((value(adapters, findings), found))
}

pub fn run(arguments: &[&[u8]]) -> ExitCode {
    let given = match args::parse(arguments, &SPEC) {
        Ok(args::Parsed::Help) => return args::help(HELP),
        Ok(args::Parsed::Values(given)) => given,
        Err((message, argument)) => return args::usage_error(COMMAND, message, argument),
    };
    let root = given
        .iter()
        .rev()
        .find(|(name, _)| *name == "--root")
        .map(|&(_, value)| value);
    let (message, code) = match report(root) {
        Ok((value, found)) => {
            let printed = args::print(&pyjson::dumps(&value));
            return if printed == ExitCode::SUCCESS && found {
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
    fn streams_are_named_as_the_patterns_name_them() {
        for source in [
            "process.stdinX",
            "a --stdin b",
            "stdin",
            "(stdin)",
            "xprocess.stdin",
        ] {
            assert!(names_stdin(source), "{source}");
        }
        for source in ["stdinX", "--stdinX", "my_stdin", "éstdin"] {
            assert!(!names_stdin(source), "{source}");
        }
        assert!(names_stdout("console.log(1)") && names_stdout("xconsole.log "));
        assert!(!names_stdout("console.logs stdouts"));
    }

    #[test]
    fn exit_codes_are_literal_calls_and_assignments() {
        let mut codes = BTreeSet::new();
        let source = "process.exit ( 1 )\nsys.exit(\n\u{662}) process.exitCode=3 process.exit(x) \
                      process.exit(4 sys.exit(256) process.exitCode = 0000000000000000000000005";
        assert!(exit_codes(source, &mut codes).is_ok());
        assert_eq!(codes.into_iter().collect::<Vec<_>>(), [1, 2, 3, 5]);
    }
}
