//! `cursor-sdk-scan`: the port of `omp-plugin/scripts/cursor_sdk_scan.py`. It reads TypeScript and
//! JavaScript sources that import `@cursor/sdk` and reports the SDK's known traps. It never runs the
//! code it reads and writes nothing.

use std::collections::BTreeMap;
use std::fs;
use std::io::{self, IsTerminal, Read};
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::sync::LazyLock;

use regex::Regex;

use crate::args;
use crate::codebase_inventory::extension;
use crate::files::{self, join, pure};
use crate::pyjson::{self, LoadError, Loaded, Value};
use crate::pytext::{self, digit, is_decimal, is_word, space, strip, universal_newlines};

const COMMAND: &str = "gsd cursor-sdk-scan";

const SPEC: args::Spec = args::Spec {
    values: &["--root", "--input"],
    flags: &[],
    python_only: &["--self-test"],
    operand: None,
};

const HELP: &str = "usage: gsd cursor-sdk-scan [-h] [--root DIR] [--input FILE]

Read-only scan for named @cursor/sdk traps in .ts/.js/.mjs sources.

  --root DIR    directory (or single source file) to scan recursively
  --input FILE  JSON [{path, text}] sources file, or \"-\" for stdin

With neither, the JSON sources are read from stdin.
Exit codes: 0 = scan completed, 2 = input error.";

const SUFFIXES: [&str; 3] = [".ts", ".js", ".mjs"];
const SKIPPED: [&str; 2] = [".git", "node_modules"];
const ENV_KEY: &str = "CURSOR_API_KEY";

fn pattern(source: &str) -> Regex {
    Regex::new(source).expect("the patterns are fixed and tested")
}

// Python's `\b` in front of each of these is checked by `words`, and behind where it says so.
static AGENT_CALL: LazyLock<Regex> = LazyLock::new(|| {
    pattern(concat!(
        "Agent",
        space!(),
        r"*\??\.",
        space!(),
        "*(prompt|create|resume)",
        space!(),
        r"*\("
    ))
});
static STREAM: LazyLock<Regex> = LazyLock::new(|| pattern(concat!(r"\.stream", space!(), r"*\(")));
static TRY: LazyLock<Regex> = LazyLock::new(|| pattern(concat!("try", space!(), r"*\{")));
static API_KEY: LazyLock<Regex> = LazyLock::new(|| pattern("apiKey"));
static CLOUD_KEY: LazyLock<Regex> = LazyLock::new(|| pattern(concat!("cloud", space!(), "*:")));
static WORKSPACE: LazyLock<Regex> =
    LazyLock::new(|| pattern(concat!("(?:repos|workspace)", space!(), r"*[:,}]")));
/// The first branch's three words start at a word boundary, and so does the second's `import`.
static SDK_IMPORT: LazyLock<Regex> = LazyLock::new(|| {
    pattern(&format!(
        "(?:import|from|require{s}*\\()(?:{s})*[\"'`][^\"'`]*@cursor/sdk(?:/[^\"'`]*)?[\"'`]\
         |import{s}*\\({s}*[\"'][^\"']*@cursor/sdk(?:/[^\"']*)?[\"']{s}*\\)",
        s = space!()
    ))
});
static NUMBER: LazyLock<Regex> = LazyLock::new(|| pattern(r"^\d+(?:\.\d*)?(?:[eE][+-]?\d+)?"));

/// A string as Python holds it: a JSON source can write lone surrogates, and a file name can hold them.
type Text = Vec<u32>;

/// In the order the report lists them.
#[derive(PartialEq, Eq, PartialOrd, Ord)]
struct Finding {
    file: Text,
    line: usize,
    id: &'static str,
    summary: String,
    severity: &'static str,
}

/// Why there is no report.
enum Stop {
    /// Exit 2, as the script's input errors.
    Unusable(String),
    /// Exit 1, where the script ends in a traceback.
    Failed(String),
}

struct Source {
    path: Text,
    text: String,
}

pub fn run(arguments: &[&[u8]]) -> ExitCode {
    let given = match args::parse(arguments, &SPEC) {
        Ok(args::Parsed::Help) => return args::help(HELP),
        Ok(args::Parsed::Values(given)) => given,
        Err((message, argument)) => return args::usage_error(COMMAND, message, argument),
    };
    let last = |name: &str| {
        let value = given.iter().rev().find(|(given, _)| *given == name);
        value.map(|&(_, value)| value)
    };
    let (message, code) = match sources(last("--input"), last("--root")).and_then(|sources| {
        let report = pyjson::dumps_unicode(&report(&sources));
        // Standard output takes a surrogate only where it stands for a byte of a file name.
        let lenient = pytext::forgiving_locale();
        pytext::encode(&report)
            .filter(|_| lenient || report.iter().all(|&point| char::from_u32(point).is_some()))
            .ok_or_else(|| Stop::Failed("a path can't be written".to_owned()))
    }) {
        Ok(report) => return args::print_bytes(&report),
        Err(Stop::Unusable(message)) => (message, args::USAGE),
        Err(Stop::Failed(message)) => (message, args::FAILED),
    };
    args::warn(&format!("{COMMAND}: error: {message}"));
    ExitCode::from(code)
}

fn unusable(message: &str) -> Stop {
    Stop::Unusable(message.to_owned())
}

fn cannot(path: &Path, why: &dyn std::fmt::Display) -> Stop {
    let shown = args::printable(path.as_os_str().as_bytes());
    Stop::Unusable(format!("cannot read {shown}: {why}"))
}

/// The sources named by `--input`, else `--root`, else standard input.
fn sources(input: Option<&[u8]>, root: Option<&[u8]>) -> Result<Vec<Source>, Stop> {
    let text = match (input, root) {
        (Some(b"-"), _) => read_input()?,
        (Some(path), _) => {
            let path = pure(path);
            let data = fs::read(&path).map_err(|error| cannot(&path, &error))?;
            let text = String::from_utf8(data).map_err(|_| cannot(&path, &"not UTF-8"))?;
            pytext::decode(universal_newlines(&text).as_bytes())
        }
        (None, Some(root)) => return collect(&pure(root)),
        (None, None) => {
            if io::stdin().is_terminal() {
                return Err(unusable(
                    "pass --root DIR or --input FILE (JSON [{path, text}])",
                ));
            }
            read_input()?
        }
    };
    let loaded = pyjson::loads(&text).map_err(|error| match error {
        LoadError::Malformed { .. } => unusable("malformed JSON"),
        LoadError::TooDeep => Stop::Failed("the JSON is nested too deeply".to_owned()),
    })?;
    from_json(loaded)
}

fn read_input() -> Result<Text, Stop> {
    let mut data = Vec::new();
    io::stdin()
        .lock()
        .read_to_end(&mut data)
        .map_err(|error| Stop::Unusable(format!("cannot read stdin: {error}")))?;
    pytext::from_stdin(&data).ok_or_else(|| unusable("cannot read stdin: not UTF-8"))
}

/// Code points as text to search. A surrogate is neither a letter nor a space, and neither is what
/// stands in for it.
fn searchable(points: &[u32]) -> String {
    points
        .iter()
        .map(|&point| char::from_u32(point).unwrap_or(char::REPLACEMENT_CHARACTER))
        .collect()
}

fn from_json(loaded: Loaded) -> Result<Vec<Source>, Stop> {
    let wrong = || unusable("input must be a JSON array of {path, text} sources");
    let key = |name: &str| name.chars().map(u32::from).collect::<Text>();
    let items = match loaded {
        Loaded::Array(items) => items,
        Loaded::Object(mut document) => match document.remove(&key("sources")) {
            Some(Loaded::Array(items)) => items,
            _ => return Err(wrong()),
        },
        _ => return Err(wrong()),
    };
    items
        .into_iter()
        .map(|item| {
            let Loaded::Object(mut item) = item else {
                return Err(unusable("each source must be an object with path and text"));
            };
            match (item.remove(&key("path")), item.remove(&key("text"))) {
                (Some(Loaded::Str(path)), Some(Loaded::Str(text))) => Ok(Source {
                    path,
                    text: searchable(&text),
                }),
                _ => Err(unusable("each source needs string path and text")),
            }
        })
        .collect()
}

/// The sources below `root`, or `root` itself when it is a file.
fn collect(root: &Path) -> Result<Vec<Source>, Stop> {
    let look = |path: PathBuf| cannot(&path, &"cannot look at it");
    if files::stat(root).map_err(|(path, _)| look(path))?.is_none() {
        let shown = args::printable(root.as_os_str().as_bytes());
        return Err(Stop::Unusable(format!("root not found: {shown}")));
    }
    if files::is_file(root).map_err(look)? {
        return Ok(vec![read_source(root, root.as_os_str().as_bytes())?]);
    }
    let mut found: Vec<(Text, Vec<u8>, PathBuf)> = Vec::new();
    let mut pending = vec![(root.to_path_buf(), Vec::new())];
    while let Some((directory, relative)) = pending.pop() {
        // Like `os.walk`, a directory that can't be listed is passed over.
        let Ok(entries) =
            fs::read_dir(&directory).and_then(Iterator::collect::<io::Result<Vec<_>>>)
        else {
            continue;
        };
        for entry in entries {
            let name = entry.file_name();
            let name = name.as_bytes();
            let path = join(&directory, name);
            let mut below = relative.clone();
            if !below.is_empty() {
                below.push(b'/');
            }
            below.extend_from_slice(name);
            // A link to a directory counts as one and is not followed.
            if fs::metadata(&path).is_ok_and(|data| data.is_dir()) {
                let followed = entry.file_type().is_ok_and(|kind| kind.is_symlink());
                if !followed && !SKIPPED.iter().any(|skipped| skipped.as_bytes() == name) {
                    pending.push((path, below));
                }
            } else if scanned(name) {
                found.push((pytext::decode(&below), below, path));
            }
        }
    }
    found.sort();
    found
        .into_iter()
        .map(|(_, relative, path)| read_source(&path, &relative))
        .collect()
}

/// Whether the file name has a suffix that is scanned.
fn scanned(name: &[u8]) -> bool {
    let suffix = extension(name);
    SUFFIXES
        .iter()
        .any(|known| known.chars().map(u32::from).eq(suffix.iter().copied()))
}

/// One file, with bytes that aren't UTF-8 replaced, reported as `shown`.
fn read_source(path: &Path, shown: &[u8]) -> Result<Source, Stop> {
    // A pipe or a device is not opened: the script would wait on it for ever.
    if fs::metadata(path).is_ok_and(|data| !data.is_file()) {
        return Err(cannot(path, &"not a file"));
    }
    let data = fs::read(path).map_err(|error| cannot(path, &error))?;
    Ok(Source {
        path: pytext::decode(shown),
        text: String::from_utf8_lossy(&data).into_owned(),
    })
}

fn report(sources: &[Source]) -> Value {
    let mut findings = Vec::new();
    for source in sources {
        scan(source, &mut findings);
    }
    findings.sort();
    let mut by_id: BTreeMap<&str, usize> = BTreeMap::new();
    for finding in &findings {
        *by_id.entry(finding.id).or_default() += 1;
    }
    let by_id = by_id
        .into_iter()
        .map(|(id, count)| (id.chars().map(u32::from).collect(), Value::count(count)))
        .collect();
    let findings = findings.into_iter().map(|finding| {
        Value::object([
            ("file", Value::Str(finding.file)),
            ("id", Value::text(finding.id)),
            ("line", Value::count(finding.line)),
            ("severity", Value::text(finding.severity)),
            ("summary", Value::text(&finding.summary)),
        ])
    });
    Value::object([
        ("counts", Value::object([("by_id", Value::Object(by_id))])),
        ("findings", Value::Array(findings.collect())),
    ])
}

/// Whether `path`, as `pathlib` reads it, names a TypeScript or JavaScript file.
fn has_source_suffix(path: &[u32]) -> bool {
    let name = path
        .split(|&point| point == u32::from('/'))
        .rfind(|part| !part.is_empty() && *part != [u32::from('.')])
        .unwrap_or_default();
    let Some(dot) = name.iter().rposition(|&point| point == u32::from('.')) else {
        return false;
    };
    if dot == 0 || dot + 1 == name.len() {
        return false;
    }
    let suffix = searchable(&name[dot..]).to_ascii_lowercase();
    SUFFIXES.contains(&suffix.as_str())
}

/// The findings in one source, which must import the SDK to have any.
fn scan(source: &Source, findings: &mut Vec<Finding>) {
    if !has_source_suffix(&source.path) {
        return;
    }
    let text = source.text.as_str();
    let masked = mask(text);
    if !imports_sdk(text, &masked) {
        return;
    }
    let line = |at: usize| text[..at].matches('\n').count() + 1;
    let mut report = |id, severity, at: usize, summary: String| {
        findings.push(Finding {
            file: source.path.clone(),
            line: line(at),
            id,
            summary,
            severity,
        });
    };
    let scan = Masked(&masked);
    for start in words(&AGENT_CALL, &masked, false) {
        let Some(call) = AGENT_CALL.captures_at(&masked, start) else {
            continue;
        };
        let method = &call[1];
        let paren = start + call[0].len() - 1;
        let Some(close) = scan.matching(paren, b'(', b')') else {
            continue;
        };
        let arguments = scan.arguments(paren + 1, close);
        let options = arguments.get(usize::from(method != "create")).copied();
        if scan.auth_missing(options) {
            let summary = format!(
                "Agent.{method} call passes no apiKey and the file never references \
                 CURSOR_API_KEY; pass apiKey explicitly (or the env fallback)."
            );
            report("sdk/auth-missing", "error", start, summary);
        }
        if method == "resume" && resumes_nothing(text, &arguments) {
            let summary =
                "Agent.resume called without a non-empty agent id in the first argument position.";
            report("sdk/resume-without-id", "error", start, summary.to_owned());
        }
        if scan.cloud_without_workspace(options, text) {
            let summary = "cloud option specifies no repos/workspace; cloud agents \
                           clone cloud.repos[].url, so name the workspace explicitly.";
            report(
                "sdk/cloud-without-workspace",
                "error",
                start,
                summary.to_owned(),
            );
        }
    }
    let handled = scan.try_catch_ranges();
    for stream in STREAM.find_iter(&masked) {
        let at = stream.start();
        if handled.iter().any(|&(start, end)| start <= at && at <= end) {
            continue;
        }
        let end = masked[stream.end()..]
            .find(';')
            .map_or(masked.len(), |found| stream.end() + found);
        if masked[at..end].contains(".catch(") {
            continue;
        }
        let summary = "run.stream() consumed outside any try/catch; a stream \
                       error propagates unhandled. Wrap the consumer in \
                       try/catch (distinct from run.wait() status errors).";
        report(
            "sdk/unhandled-stream-error",
            "warning",
            at,
            summary.to_owned(),
        );
    }
}

/// Whether no word character comes before `at`.
fn opens_a_word(text: &str, at: usize) -> bool {
    !text[..at].chars().next_back().is_some_and(is_word)
}

/// Whether no word character comes at `at`.
fn closes_a_word(text: &str, at: usize) -> bool {
    !text[at..].chars().next().is_some_and(is_word)
}

/// Where each match of `wanted` starts that Python's `\b` lets through: not in the middle of a word,
/// and with `whole` not ending in one.
fn words<'a>(wanted: &'a Regex, text: &'a str, whole: bool) -> impl Iterator<Item = usize> + 'a {
    let mut at = 0;
    std::iter::from_fn(move || {
        loop {
            let found = wanted.find_at(text, at)?;
            let fits =
                opens_a_word(text, found.start()) && (!whole || closes_a_word(text, found.end()));
            // Every pattern starts with an ASCII letter.
            at = if fits { found.end() } else { found.start() + 1 };
            if fits {
                return Some(found.start());
            }
        }
    })
}

fn has_word(wanted: &Regex, text: &str, whole: bool) -> bool {
    words(wanted, text, whole).next().is_some()
}

/// The text with strings and comments blanked, byte for byte, so that a place in one is the same place
/// in the other. Newlines stay, and so does the code inside `${...}` in a template.
fn mask(text: &str) -> String {
    #[derive(Clone, Copy)]
    enum Mode {
        Code,
        LineComment,
        BlockComment,
        Quoted(char),
        Template,
    }
    fn blank(out: &mut String, c: char) {
        match c {
            '\n' => out.push('\n'),
            _ => out.extend(std::iter::repeat_n(' ', c.len_utf8())),
        }
    }
    let mut out = String::with_capacity(text.len());
    let mut mode = Mode::Code;
    // The brace depth inside each open `${...}`.
    let mut depths: Vec<i64> = Vec::new();
    let mut characters = text.chars().peekable();
    while let Some(c) = characters.next() {
        let next = characters.peek().copied();
        match mode {
            Mode::Code => match (c, next) {
                ('}', _) if depths.last() == Some(&0) => {
                    blank(&mut out, c);
                    depths.pop();
                    mode = Mode::Template;
                }
                ('/', Some(second @ ('/' | '*'))) => {
                    blank(&mut out, c);
                    blank(&mut out, second);
                    characters.next();
                    mode = if second == '/' {
                        Mode::LineComment
                    } else {
                        Mode::BlockComment
                    };
                }
                ('\'' | '"', _) => {
                    blank(&mut out, c);
                    mode = Mode::Quoted(c);
                }
                ('`', _) => {
                    blank(&mut out, c);
                    mode = Mode::Template;
                }
                _ => {
                    if let Some(depth) = depths.last_mut() {
                        *depth += match c {
                            '{' => 1,
                            '}' => -1,
                            _ => 0,
                        };
                    }
                    out.push(c);
                }
            },
            Mode::LineComment => {
                blank(&mut out, c);
                if c == '\n' {
                    mode = Mode::Code;
                }
            }
            Mode::BlockComment => {
                blank(&mut out, c);
                if c == '*' && next == Some('/') {
                    blank(&mut out, '/');
                    characters.next();
                    mode = Mode::Code;
                }
            }
            Mode::Quoted(quote) => {
                blank(&mut out, c);
                if c == '\\' {
                    if let Some(escaped) = characters.next() {
                        blank(&mut out, escaped);
                    }
                } else if c == quote || c == '\n' {
                    mode = Mode::Code;
                }
            }
            Mode::Template => {
                blank(&mut out, c);
                if c == '\\' {
                    if let Some(escaped) = characters.next() {
                        blank(&mut out, escaped);
                    }
                } else if c == '`' {
                    mode = Mode::Code;
                } else if c == '$' && next == Some('{') {
                    blank(&mut out, '{');
                    characters.next();
                    depths.push(0);
                    mode = Mode::Code;
                }
            }
        }
    }
    out
}

/// Whether the package is imported in code: the match starts on text the mask kept.
fn imports_sdk(text: &str, masked: &str) -> bool {
    let mut at = 0;
    while let Some(found) = SDK_IMPORT.find_at(text, at) {
        if !opens_a_word(text, found.start()) {
            at = found.start() + 1;
            continue;
        }
        if masked.as_bytes()[found.start()] == text.as_bytes()[found.start()] {
            return true;
        }
        at = found.end();
    }
    false
}

/// Whether `Agent.resume` is given no id: nothing, an empty or null literal, or an object.
fn resumes_nothing(text: &str, arguments: &[(usize, usize)]) -> bool {
    let Some(&(start, end)) = arguments.first() else {
        return true;
    };
    let raw = strip(&text[start..end]);
    if matches!(raw, "" | "null" | "undefined") {
        return true;
    }
    let first = raw.chars().next().unwrap_or_default();
    if matches!(first, '"' | '\'' | '`') && raw.len() > 1 && raw.ends_with(first) {
        return strip(&raw[1..raw.len() - 1]).is_empty();
    }
    matches!(first, '{' | '[')
}

/// The length of the identifier `text` starts with: `[A-Za-z_$][\w$]*`.
fn identifier(text: &str) -> Option<usize> {
    if !text.starts_with(|c: char| c.is_ascii_alphabetic() || c == '_' || c == '$') {
        return None;
    }
    Some(
        text.find(|c: char| !is_word(c) && c != '$')
            .unwrap_or(text.len()),
    )
}

/// The masked text of one source.
struct Masked<'a>(&'a str);

impl<'a> Masked<'a> {
    /// The bracket that closes the one at `start`.
    fn matching(&self, start: usize, open: u8, close: u8) -> Option<usize> {
        let mut depth = 0i64;
        for (index, &byte) in self.0.as_bytes().iter().enumerate().skip(start) {
            if byte == open {
                depth += 1;
            } else if byte == close {
                depth -= 1;
                if depth == 0 {
                    return Some(index);
                }
            }
        }
        None
    }

    /// The spans between the top-level commas of an argument list.
    fn arguments(&self, start: usize, end: usize) -> Vec<(usize, usize)> {
        if strip(&self.0[start..end]).is_empty() {
            return Vec::new();
        }
        let mut spans = Vec::new();
        let mut depth = 0i64;
        let mut from = start;
        for (index, &byte) in self.0.as_bytes().iter().enumerate().take(end).skip(start) {
            match byte {
                b'(' | b'[' | b'{' => depth += 1,
                b')' | b']' | b'}' => depth -= 1,
                b',' if depth == 0 => {
                    spans.push((from, index));
                    from = index + 1;
                }
                _ => {}
            }
        }
        spans.push((from, end));
        spans
    }

    /// Past spaces, tabs and line ends.
    fn skip_blank(&self, from: usize) -> usize {
        let rest = &self.0[from..];
        from + (rest.len() - rest.trim_start_matches([' ', '\t', '\r', '\n']).len())
    }

    /// The inside of the first `name = { ... }` in the file.
    fn object(&self, name: &str) -> Option<&'a str> {
        let spaces = |from: usize| {
            let rest = &self.0[from..];
            from + (rest.len() - rest.trim_start_matches(pytext::is_space).len())
        };
        let boundary = |at: usize| {
            let before = self.0[..at].chars().next_back().is_some_and(is_word);
            let after = self.0[at..].chars().next().is_some_and(is_word);
            before != after
        };
        let mut from = 0;
        while let Some(found) = self.0[from..].find(name) {
            let start = from + found;
            let end = start + name.len();
            from = start + 1;
            if !boundary(start) || !boundary(end) {
                continue;
            }
            let equals = spaces(end);
            if !self.0[equals..].starts_with('=') {
                continue;
            }
            let brace = spaces(equals + 1);
            if !self.0[brace..].starts_with('{') {
                continue;
            }
            let close = self.matching(brace, b'{', b'}')?;
            return Some(&self.0[brace + 1..close]);
        }
        None
    }

    /// Whether the options provably carry no `apiKey`.
    fn auth_missing(&self, options: Option<(usize, usize)>) -> bool {
        if self.0.contains(ENV_KEY) {
            return false;
        }
        let Some((start, end)) = options else {
            return true;
        };
        let body = &self.0[start..end];
        if has_word(&API_KEY, body, true) {
            return false;
        }
        let stripped = strip(body);
        if stripped.is_empty() {
            return true;
        }
        if identifier(stripped) == Some(stripped.len()) {
            return self
                .object(stripped)
                .is_some_and(|object| !has_word(&API_KEY, object, true));
        }
        if !stripped.starts_with('{') {
            return false;
        }
        let brace = start + body.find('{').unwrap_or_default();
        let inner = self
            .matching(brace, b'{', b'}')
            .map_or(body, |close| &self.0[brace + 1..close]);
        !spreads(inner)
    }

    /// Whether a `cloud:` option names no repos or workspace.
    fn cloud_without_workspace(&self, options: Option<(usize, usize)>, text: &str) -> bool {
        let Some((start, end)) = options else {
            return false;
        };
        let body = &self.0[start..end];
        let Some(key) = words(&CLOUD_KEY, body, false).next() else {
            return false;
        };
        let Some(key) = CLOUD_KEY.find_at(body, key) else {
            return false;
        };
        let after = start + key.end();
        // The mask blanks a string's quotes too, so its kind is read from the text.
        let rest = text[after..].trim_start_matches([' ', '\t', '\r', '\n']);
        if let Some(quote @ ('\'' | '"' | '`')) = rest.chars().next() {
            return !rest[1..].starts_with(quote);
        }
        let at = self.skip_blank(after);
        let value = &self.0[at..];
        match value.chars().next() {
            None => true,
            Some('{') => {
                let inner = self
                    .matching(at, b'{', b'}')
                    .map_or(&value[1..], |close| &self.0[at + 1..close]);
                !has_word(&WORKSPACE, inner, false)
            }
            Some(first) if is_decimal(first) => NUMBER.find(value).is_none_or(|number| {
                let written: String = number
                    .as_str()
                    .chars()
                    .map(|c| {
                        if is_decimal(c) {
                            char::from(b'0' + u8::try_from(digit(c)).unwrap_or_default())
                        } else {
                            c
                        }
                    })
                    .collect();
                written.parse() != Ok(0.0)
            }),
            Some(_) => match identifier(value).map(|length| &value[..length]) {
                Some("true") | None => true,
                Some("false" | "null" | "undefined") => false,
                Some(name) => self
                    .object(name)
                    .is_some_and(|object| !has_word(&WORKSPACE, object, false)),
            },
        }
    }

    /// The `try` blocks that have a `catch`, from the keyword to the closing brace.
    fn try_catch_ranges(&self) -> Vec<(usize, usize)> {
        let mut ranges = Vec::new();
        for start in words(&TRY, self.0, false) {
            let Some(keyword) = TRY.find_at(self.0, start) else {
                continue;
            };
            let Some(end) = self.matching(keyword.end() - 1, b'{', b'}') else {
                continue;
            };
            let next = &self.0[self.skip_blank(end + 1)..];
            let caught = next
                .strip_prefix("catch")
                .is_some_and(|after| !after.chars().next().is_some_and(|c| is_word(c) || c == '$'));
            if caught {
                ranges.push((start, end));
            }
        }
        ranges
    }
}

/// Whether an object's body has `...` at its top level.
fn spreads(body: &str) -> bool {
    let mut depth = 0i64;
    for (index, byte) in body.bytes().enumerate() {
        match byte {
            b'(' | b'[' | b'{' => depth += 1,
            b')' | b']' | b'}' => depth -= 1,
            _ if depth == 0 && body.as_bytes()[index..].starts_with(b"...") => return true,
            _ => {}
        }
    }
    false
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_mask_keeps_code_and_places() {
        let text = "a('é', \"b\\\"c\", `d${e({f: 1})}g`) // h\n/* i\n */ j";
        let masked = mask(text);
        assert_eq!(masked.len(), text.len());
        let kept: Vec<&str> = masked.split_whitespace().collect();
        assert_eq!(kept, ["a(", ",", ",", "e({f:", "1})", ")", "j"]);
    }

    #[test]
    fn imports_are_found_only_in_code() {
        for (text, imported) in [
            ("import { Agent } from \"@cursor/sdk\";", true),
            ("const a = require ( '@cursor/sdk/x' )", true),
            ("await import('@cursor/sdk')", true),
            ("// import '@cursor/sdk'", false),
            ("const a = \"from '@cursor/sdk'\"", false),
            ("reimport '@cursor/sdk'", false),
        ] {
            assert_eq!(imports_sdk(text, &mask(text)), imported, "{text}");
        }
    }

    #[test]
    fn suffixes_as_pathlib_reads_them() {
        for (path, scanned) in [
            ("a.ts", true),
            ("x/a.MJS/.", true),
            (".ts", false),
            ("a.ts/", true),
            ("a.d.js", true),
            ("a.", false),
            ("..ts", true),
        ] {
            let points: Vec<u32> = path.chars().map(u32::from).collect();
            assert_eq!(has_source_suffix(&points), scanned, "{path}");
        }
    }
}
