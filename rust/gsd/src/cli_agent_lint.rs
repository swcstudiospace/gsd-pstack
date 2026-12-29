//! `cli-agent-lint`: the port of `omp-plugin/scripts/cli_agent_lint.py`. It reads captured `--help`
//! text, never runs the program it came from, and reports what an agent would miss in it. It writes
//! nothing.

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::io::{self, IsTerminal, Read};
use std::os::unix::ffi::OsStrExt;
use std::process::ExitCode;
use std::sync::LazyLock;

use regex::Regex;

use crate::args;
use crate::files;
use crate::pyjson::{self, LoadError, Loaded, Value};
use crate::pytext::{self, lines, strip, universal_newlines};

const COMMAND: &str = "gsd cli-agent-lint";

const SPEC: args::Spec = args::Spec {
    values: &["--input", "--help-file"],
    flags: &["--json", "--dry-run"],
    python_only: &["--self-test"],
    operand: None,
};

/// It passes its own rules.
const HELP: &str =
    "usage: gsd cli-agent-lint [-h] [--input FILE] [--help-file FILE] [--json] [--dry-run]

Text-shape lint over captured CLI --help text; never executes the target.

  --input FILE      JSON spec file {argv_help_text, exit_codes}; repeatable
  --help-file FILE  file holding one captured --help text; repeatable
  --json            accepted; output is always JSON
  --dry-run         accepted; the lint is read-only and writes nothing

With no input file, stdin is read. Non-interactive by default, read-only and idempotent.
Exit codes: 0 = no blockers (warnings allowed), 1 = blocker findings, 2 = usage/input error.
Examples:
  mytool --help | gsd cli-agent-lint --json
  gsd cli-agent-lint --help-file captured-help.txt --dry-run";

const BLOCKER: &str = "blocker";
const WARNING: &str = "warning";

fn pattern(source: &str) -> Regex {
    Regex::new(source).expect("the patterns are fixed and tested")
}

/// Python's `\b`, written out: its word characters are letters, numbers and `_`, fewer than the
/// `regex` crate's.
macro_rules! start {
    () => {
        r"(?:^|(?-i:[^\p{L}\p{N}_]))"
    };
}
macro_rules! end {
    () => {
        r"(?:$|(?-i:[^\p{L}\p{N}_]))"
    };
}

/// A text-shape rule that reports what it doesn't find. `[iİı]` in the patterns: Python's case-blind
/// `i` also matches the dotted and dotless ones.
struct Rule {
    id: &'static str,
    summary: &'static str,
    wanted: Regex,
}

static RULES: LazyLock<[Rule; 5]> = LazyLock::new(|| {
    let rule = |id, summary, wanted: &[&str]| Rule {
        id,
        summary,
        wanted: pattern(&format!("(?i){}", wanted.join("|"))),
    };
    [
        rule(
            "cli/no-json-flag",
            "help text states no --json flag or always-JSON output",
            &[
                concat!("--json", end!()),
                concat!(start!(), "json output", end!()),
                concat!(start!(), "output (?:[iİı]s )?always json", end!()),
                concat!(
                    start!(),
                    "always (?:pr[iİı]nts?|outputs?|em[iİı]ts?) json",
                    end!()
                ),
                // The `\b` before "as" needs the last character of the gap to be no part of a word.
                concat!(
                    start!(),
                    r"pr[iİı]nts?[^.\n]{0,39}(?-i:[^\p{L}\p{N}_.\n])as json",
                    end!()
                ),
            ],
        ),
        rule(
            "cli/no-dry-run",
            "help text states no --dry-run flag",
            &[concat!("--dry[-_]run", end!())],
        ),
        rule(
            "cli/help-no-examples",
            "help text has no Examples section with real invocations",
            &[concat!(start!(), "examples?", end!())],
        ),
        rule(
            "cli/no-stdin",
            "help text states no stdin support",
            &[concat!(start!(), "std[iİı]n", end!()), "standard [iİı]nput"],
        ),
        rule(
            "cli/no-idempotency-note",
            "help text does not mention idempotency (warning only; text cannot prove it)",
            &[concat!(start!(), "[iİı]dempot")],
        ),
    ]
});

static INTERACTIVE: LazyLock<Regex> = LazyLock::new(|| {
    pattern(concat!(
        "(?i)",
        "[iİı]nteract[iİı]ve(?:ly)? by default",
        "|defaults? (?:to|[iİı]nto) [iİı]nteract[iİı]ve",
        "|prompts? (?:you|the user) for",
        "|prompt[iİı]ng [iİı]nteract[iİı]vely",
        "|arrow keys",
        "|press enter to cont[iİı]nue",
    ))
});

/// A line that says one of these is not describing an interactive default.
const NEGATIONS: [&str; 7] = [
    "non-interactive",
    "noninteractive",
    "never interactive",
    "not interactive",
    "no interactive",
    "--no-interactive",
    "never prompts",
];

/// A string as Python holds it: a JSON spec can write lone surrogates, and a file name can hold them.
type Text = Vec<u32>;

/// One help text and the name it is reported under.
struct Target {
    name: Text,
    help: String,
}

/// Why there is no report.
enum Stop {
    /// Exit 2, as the script's input errors.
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
    // Every `--input` before every `--help-file`, as the script reads them.
    let paths: Vec<&[u8]> = SPEC
        .values
        .iter()
        .flat_map(|option| given.iter().filter(move |(name, _)| name == option))
        .map(|&(_, path)| path)
        .collect();
    let (message, code) = match read_all(&paths) {
        Ok((targets, exit_codes)) => {
            let (report, blocked) = lint(&targets, &exit_codes);
            let printed = args::print(&pyjson::dumps(&report));
            return if printed == ExitCode::SUCCESS && blocked {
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

/// The help texts and exit codes of every file, or of standard input when no file is named.
fn read_all(paths: &[&[u8]]) -> Result<(Vec<Target>, BTreeSet<u64>), Stop> {
    let mut targets = Vec::new();
    let mut exit_codes = BTreeSet::new();
    for path in paths {
        let path = files::pure(path);
        let shown = args::printable(path.as_os_str().as_bytes());
        let cannot = |why: String| Stop::Unusable(format!("cannot read {shown}: {why}"));
        let data = fs::read(&path).map_err(|error| cannot(error.to_string()))?;
        let text = String::from_utf8(data).map_err(|_| cannot("not UTF-8".to_owned()))?;
        let name = path.file_name().unwrap_or_default();
        let source = pytext::decode(name.as_bytes());
        read_input(
            &universal_newlines(&text),
            &source,
            &mut targets,
            &mut exit_codes,
        )?;
    }
    if targets.is_empty() {
        if io::stdin().is_terminal() {
            return Err(Stop::Unusable(
                "no input: pass --input/--help-file or pipe captured help text on stdin".to_owned(),
            ));
        }
        let mut text = String::new();
        io::stdin()
            .lock()
            .read_to_string(&mut text)
            .map_err(|error| Stop::Unusable(format!("cannot read stdin: {error}")))?;
        let source = points("stdin");
        read_input(&text, &source, &mut targets, &mut exit_codes)?;
    }
    Ok((targets, exit_codes))
}

fn points(text: &str) -> Text {
    text.chars().map(u32::from).collect()
}

/// One input: a JSON spec when it starts like one, else the help text itself.
fn read_input(
    raw: &str,
    source: &[u32],
    targets: &mut Vec<Target>,
    exit_codes: &mut BTreeSet<u64>,
) -> Result<(), Stop> {
    let unusable = |why: &str| {
        let shown: String = source
            .iter()
            .map(|&point| char::from_u32(point).unwrap_or(char::REPLACEMENT_CHARACTER))
            .collect();
        Stop::Unusable(format!("{}: {why}", args::printable(shown.as_bytes())))
    };
    let stripped = strip(raw);
    if !stripped.starts_with('{') {
        if stripped.is_empty() {
            return Err(unusable("empty input (no help text)"));
        }
        targets.push(Target {
            name: source.to_vec(),
            help: raw.to_owned(),
        });
        return Ok(());
    }
    let loaded =
        pyjson::loads(&pytext::decode(stripped.as_bytes())).map_err(|error| match error {
            LoadError::Malformed => unusable("invalid JSON input"),
            LoadError::TooDeep => Stop::Failed("JSON input is nested too deeply".to_owned()),
        })?;
    read_spec(loaded, source, targets, exit_codes).map_err(unusable)
}

/// A surrogate is neither a letter nor a space, and neither is what stands in for it.
fn help(text: &[u32]) -> String {
    text.iter()
        .map(|&point| char::from_u32(point).unwrap_or(char::REPLACEMENT_CHARACTER))
        .collect()
}

fn read_spec(
    loaded: Loaded,
    source: &[u32],
    targets: &mut Vec<Target>,
    exit_codes: &mut BTreeSet<u64>,
) -> Result<(), &'static str> {
    let Loaded::Object(mut spec) = loaded else {
        return Err("JSON input must be an object");
    };
    let mut take = |key: &str| match spec.remove(&points(key)) {
        None | Some(Loaded::Null) => None,
        value => value,
    };
    let before = targets.len();
    for key in ["argv_help_text", "help_text"] {
        match take(key) {
            None => {}
            Some(Loaded::Str(text)) => targets.push(Target {
                name: source.to_vec(),
                help: help(&text),
            }),
            Some(_) => return Err("a help text must be a string"),
        }
    }
    match take("help_texts") {
        None => {}
        Some(Loaded::Array(texts)) => {
            for (index, text) in texts.into_iter().enumerate() {
                let Loaded::Str(text) = text else {
                    return Err("help_texts must be a list of strings");
                };
                let mut name = source.to_vec();
                name.extend(points(&format!("[{index}]")));
                targets.push(Target {
                    name,
                    help: help(&text),
                });
            }
        }
        Some(_) => return Err("help_texts must be a list of strings"),
    }
    if targets.len() == before {
        return Err("JSON input needs argv_help_text, help_text, or help_texts");
    }
    let wrong = "exit_codes must be a list of integers in 0..255";
    match take("exit_codes") {
        None => {}
        Some(Loaded::Array(codes)) => {
            for code in codes {
                let Loaded::Int(code) = code else {
                    return Err(wrong);
                };
                let code = code.parse().ok().filter(|&code: &u64| code < 256);
                exit_codes.insert(code.ok_or(wrong)?);
            }
        }
        Some(_) => return Err(wrong),
    }
    Ok(())
}

/// Whether a line that denies nothing describes an interactive default.
fn interactive(text: &str) -> bool {
    lines(text).into_iter().any(|line| {
        let lowered = line.to_lowercase();
        !NEGATIONS.iter().any(|negation| lowered.contains(negation)) && INTERACTIVE.is_match(line)
    })
}

/// The report, and whether it holds a blocker.
fn lint(targets: &[Target], exit_codes: &BTreeSet<u64>) -> (Value, bool) {
    // By id, which is also the order they are listed in.
    let mut found: BTreeMap<&str, (&str, &str, BTreeSet<&Text>)> = BTreeMap::new();
    for target in targets {
        let mut report = |id, severity, summary| {
            let entry = found
                .entry(id)
                .or_insert((severity, summary, BTreeSet::new()));
            entry.2.insert(&target.name);
        };
        for rule in RULES.iter() {
            if !rule.wanted.is_match(&target.help) {
                report(rule.id, WARNING, rule.summary);
            }
        }
        if interactive(&target.help) {
            report(
                "cli/interactive-default",
                BLOCKER,
                "help text describes an interactive default (prompts or menus an agent cannot answer)",
            );
        }
    }
    let blockers = found.values().filter(|entry| entry.0 == BLOCKER).count();
    let total = found.len();
    let findings = found.into_iter().map(|(id, (severity, summary, names))| {
        let mut text = points(&format!("{summary} (in: "));
        let names: Vec<&[u32]> = names.iter().map(|name| name.as_slice()).collect();
        text.extend(names.join(points(", ").as_slice()));
        text.push(u32::from(')'));
        Value::object([
            ("id", Value::text(id)),
            ("severity", Value::text(severity)),
            ("summary", Value::Str(text)),
        ])
    });
    let findings = Value::Array(findings.collect());
    let counts = Value::object([
        ("blockers", Value::count(blockers)),
        (
            "exit_codes",
            Value::Array(exit_codes.iter().map(|&code| Value::Int(code)).collect()),
        ),
        ("targets", Value::count(targets.len())),
        ("total", Value::count(total)),
        ("warnings", Value::count(total - blockers)),
    ]);
    let report = Value::object([("counts", counts), ("findings", findings)]);
    (report, blockers > 0)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn missing(text: &str) -> Vec<&'static str> {
        RULES
            .iter()
            .filter(|rule| !rule.wanted.is_match(text))
            .map(|rule| rule.id)
            .collect()
    }

    #[test]
    fn its_own_help_has_no_finding() {
        assert_eq!(missing(HELP), Vec::<&str>::new());
        assert!(!interactive(HELP));
    }

    #[test]
    fn word_boundaries_as_python_draws_them() {
        for stated in [
            "prints it as JSON",
            "PRİNTS: as json",
            "e\u{301}json output",
        ] {
            assert!(!missing(stated).contains(&"cli/no-json-flag"), "{stated}");
        }
        for unstated in [
            "printsas json",
            "prints gas json",
            "prints. as json",
            "--jsonl",
        ] {
            assert!(
                missing(unstated).contains(&"cli/no-json-flag"),
                "{unstated}"
            );
        }
    }
}
