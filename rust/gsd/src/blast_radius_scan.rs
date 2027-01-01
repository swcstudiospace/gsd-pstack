//! `blast-radius-scan`: the port of `omp-plugin/scripts/blast_radius_scan.py`. Given a repo tree
//! (`--root`) and the changed paths (`--changed`, one per line), it builds a reference graph over
//! the tree — path-like text tokens, quoted relative specs and Python imports — and reports every
//! file that transitively references a changed file, as sorted JSON.
//!
//! The Python leg reads imports with a small lexer where the script uses `ast`: import and
//! from-import statements are found at any nesting depth, with aliases, comma lists and
//! parenthesised continuations, and strings and comments are passed over so that their text is
//! never mistaken for a statement. A file whose brackets don't balance or whose strings don't
//! end — the shapes of syntax error a lexer can see — yields no import edges, as it does from
//! the script; a file that starts with a byte-order mark or holds a NUL byte is likewise
//! rejected whole. Import and from-import statements are themselves validated strictly — an
//! empty module or name list, a trailing comma or dot, a missing comma, an alias after `*` and
//! the like mark the whole file malformed, as `ast.parse` rejects it whole. One residual class
//! remains: a purely grammatical error *outside* an import statement, in a file whose brackets
//! balance and whose strings end (a misplaced colon in a `def` line with balanced brackets, an
//! invalid assignment target, a `return` outside a function), still yields no edges from the
//! script while the lexer reads the import statements it can make sense of; and an import
//! written inside an f-string format spec is not read as one.

use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet, VecDeque};
use std::ffi::OsString;
use std::fs;
use std::io;
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::sync::LazyLock;

use regex::Regex;
use unicode_normalization::UnicodeNormalization;

use crate::argparse::{Argument, Parser, Stop};
use crate::args;
use crate::files;
use crate::pyjson::{self, Loaded, Value};
use crate::pytext;

const COMMAND: &str = "gsd blast-radius-scan";

const HELP: &str = "usage: gsd blast-radius-scan [-h] --root DIR --changed FILE

Read-only blast-radius scan: given changed paths, report everything that
transitively references them; prints sorted JSON to stdout.
Exit codes: 0 = scan complete, no findings, 1 = findings (absent changed
path, unreadable file, dangling reference), 2 = usage error.";

static PARSER: Parser = Parser {
    abbreviates: false,
    arguments: &[
        Argument::option("--root"),
        Argument::option("--changed"),
        Argument::flag("--self-test"),
    ],
    exclusive: &[],
    one_required: false,
    commands: &[],
};

const SKIP_DIRS: &[&str] = &[
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    ".tox",
    ".mypy_cache",
    ".pytest_cache",
    "dist",
    "build",
];

const EXT_CANDIDATES: &[&str] = &[
    "", ".js", ".ts", ".tsx", ".jsx", ".mjs", ".cjs", ".json", ".py", ".md", ".txt",
];

static TOKEN: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"[A-Za-z0-9_.\-/]+").expect("the pattern is fixed"));
static QUOTED: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r#"(['"])(\.{1,2}/[^'"\n]+)(['"])"#).expect("the pattern is fixed")
});

const SLASH: u32 = b'/' as u32;
const DOT: u32 = b'.' as u32;

/// A path or a piece of one as Python's strings hold it: code points, so that undecodable file
/// names keep their surrogates and every order is the order `sorted` gives.
type Points = Vec<u32>;

fn points(text: &str) -> Points {
    text.chars().map(u32::from).collect()
}

fn joined(parts: &[&[u32]]) -> Points {
    let mut out = Vec::new();
    for (index, part) in parts.iter().enumerate() {
        if index > 0 {
            out.push(SLASH);
        }
        out.extend_from_slice(part);
    }
    out
}

/// `posixpath.dirname`: everything before the last slash.
fn dirname(path: &[u32]) -> &[u32] {
    match path.iter().rposition(|&point| point == SLASH) {
        Some(at) => &path[..at],
        None => &[],
    }
}

/// The part before the first slash.
fn first_part(path: &[u32]) -> &[u32] {
    match path.iter().position(|&point| point == SLASH) {
        Some(at) => &path[..at],
        None => path,
    }
}

/// `posixpath.join` for a base that never ends in a slash and a rest that may.
fn join_posix(base: &[u32], rest: &[u32]) -> Points {
    if rest.first() == Some(&SLASH) {
        return rest.to_vec();
    }
    if base.is_empty() {
        return rest.to_vec();
    }
    let mut out = base.to_vec();
    out.push(SLASH);
    out.extend_from_slice(rest);
    out
}

/// `pathlib`'s suffix of the last part: from its last dot, where a dot has a non-dot before it.
fn suffix(path: &[u32]) -> &[u32] {
    let name = match path.iter().rposition(|&point| point == SLASH) {
        Some(at) => &path[at + 1..],
        None => path,
    };
    match name.iter().rposition(|&point| point == DOT) {
        Some(at) if at > 0 && name[at - 1] != DOT => &name[at..],
        _ => &[],
    }
}

/// Whether the path's suffix, lowered as Python lowers it, is `.py`.
fn is_python(path: &[u32]) -> bool {
    let suffix = suffix(path);
    suffix.len() == 3
        && suffix[0] == DOT
        && matches!(suffix[1], 0x70 | 0x50)
        && matches!(suffix[2], 0x79 | 0x59)
}

/// The path with its suffix taken off, as `with_suffix("")` leaves it.
fn stem(path: &[u32]) -> &[u32] {
    &path[..path.len() - suffix(path).len()]
}

/// Whether a normalised target lies outside the tree.
fn is_outside(base: &[u32]) -> bool {
    base == points("..") || base.starts_with(&points("../"))
}

/// The error text `OSError.strerror` carries, without the number Rust adds to it.
fn strerror(error: &io::Error) -> String {
    let text = error.to_string();
    match error.raw_os_error() {
        Some(code) => text
            .strip_suffix(&format!(" (os error {code})"))
            .unwrap_or(&text)
            .to_owned(),
        None => text,
    }
}

/// What `str(UnicodeDecodeError)` says about the first place `data` isn't UTF-8, or nothing
/// where it is. The decoder's own ranges: an overlong form, a surrogate or a point past
/// U+10FFFF is an invalid continuation, and a sequence cut off by the end of the data is
/// unexpected end of data.
fn utf8_problem(data: &[u8]) -> Option<String> {
    fn describe(byte: u8, start: usize, end: usize, reason: &str) -> String {
        if end - start == 1 {
            format!("'utf-8' codec can't decode byte 0x{byte:02x} in position {start}: {reason}")
        } else {
            format!(
                "'utf-8' codec can't decode bytes in position {start}-{}: {reason}",
                end - 1
            )
        }
    }
    let mut at = 0;
    while at < data.len() {
        let byte = data[at];
        if byte < 0x80 {
            at += 1;
            continue;
        }
        let (extra, low, high) = match byte {
            0xC2..=0xDF => (1, 0x80, 0xBF),
            0xE0 => (2, 0xA0, 0xBF),
            0xE1..=0xEC | 0xEE..=0xEF => (2, 0x80, 0xBF),
            0xED => (2, 0x80, 0x9F),
            0xF0 => (3, 0x90, 0xBF),
            0xF1..=0xF3 => (3, 0x80, 0xBF),
            0xF4 => (3, 0x80, 0x8F),
            _ => return Some(describe(byte, at, at + 1, "invalid start byte")),
        };
        for step in 1..=extra {
            let index = at + step;
            if index >= data.len() {
                return Some(describe(byte, at, data.len(), "unexpected end of data"));
            }
            let (low, high) = if step == 1 { (low, high) } else { (0x80, 0xBF) };
            if !(low..=high).contains(&data[index]) {
                return Some(describe(byte, at, index, "invalid continuation byte"));
            }
        }
        at += extra + 1;
    }
    None
}

/// Every file below `root`, as its relative posix path, sorted. As `os.walk` with its defaults:
/// a folder in `SKIP_DIRS` is not entered, a link to a folder is listed nowhere and not entered,
/// and a folder that can't be listed is passed over without a word.
fn collect_files(root: &Path) -> Vec<Points> {
    let mut found = Vec::new();
    let mut pending = vec![(root.to_path_buf(), Vec::new())];
    while let Some((directory, prefix)) = pending.pop() {
        let Ok(entries) = fs::read_dir(&directory) else {
            continue;
        };
        for entry in entries {
            let Ok(entry) = entry else { continue };
            let name = entry.file_name();
            let mut relative = prefix.clone();
            if !relative.is_empty() {
                relative.push(SLASH);
            }
            relative.extend_from_slice(&pytext::decode(name.as_bytes()));
            // `os.walk` sorts an entry by what it leads to, so a link to a folder is a folder
            // for pruning; but it is never entered, and it is not a file either.
            if fs::metadata(entry.path()).is_ok_and(|found| found.is_dir()) {
                let real = entry.file_type().is_ok_and(|kind| kind.is_dir());
                if real
                    && !SKIP_DIRS
                        .iter()
                        .any(|skip| name.as_bytes() == skip.as_bytes())
                {
                    pending.push((entry.path(), relative));
                }
            } else {
                found.push(relative);
            }
        }
    }
    found.sort();
    found
}

/// The file system path of a tree path, or nothing where the name can't be written back.
fn fs_path(root: &Path, relative: &[u32]) -> Option<PathBuf> {
    let bytes = pytext::encode(relative)?;
    Some(root.join(PathBuf::from(OsString::from_vec(bytes))))
}

/// One finding of the scan: a code, the path it is about and what is wrong.
struct Finding {
    code: &'static str,
    path: Points,
    detail: Points,
}

fn finding(code: &'static str, path: &[u32], detail: Points) -> Finding {
    Finding {
        code,
        path: path.to_vec(),
        detail,
    }
}

/// The tree paths that path-like tokens in `text` name: for each token the longest suffix that
/// is a tree path, and only that one.
fn text_edges(source: &[u32], text: &str, nodes: &HashSet<Points>) -> HashSet<Points> {
    let mut targets = HashSet::new();
    for found in TOKEN.find_iter(text) {
        let mut token = found.as_str().trim_start_matches('/');
        while let Some(rest) = token.strip_prefix("./") {
            token = rest;
        }
        if token.is_empty() {
            continue;
        }
        let parts: Vec<&str> = token
            .split('/')
            .filter(|part| !part.is_empty() && *part != ".")
            .collect();
        if token.split('/').any(|part| part == "..") {
            continue;
        }
        for index in 0..parts.len() {
            let suffix = points(&parts[index..].join("/"));
            if nodes.contains(&suffix) {
                targets.insert(suffix);
                break;
            }
        }
    }
    targets.remove(source);
    targets
}

/// A `./` or `../` spec against its file's folder: the tree paths it resolves to, in the order
/// the script tries them, and the normalised target whether or not any of them is in the tree.
fn resolve_relative(
    source: &[u32],
    spec: &[u32],
    nodes: &HashSet<Points>,
) -> (Vec<Points>, Points) {
    let base = files::normpath(&join_posix(dirname(source), spec));
    let base = if base == points(".") {
        Vec::new()
    } else {
        base
    };
    if is_outside(&base) {
        return (Vec::new(), base);
    }
    let mut candidates = vec![base.clone()];
    for extension in EXT_CANDIDATES.iter().skip(1) {
        let mut candidate = base.clone();
        candidate.extend_from_slice(&points(extension));
        candidates.push(candidate);
    }
    for extension in EXT_CANDIDATES {
        let mut candidate = base.clone();
        candidate.extend_from_slice(&points("/index"));
        candidate.extend_from_slice(&points(extension));
        candidates.push(candidate);
    }
    let found = candidates
        .into_iter()
        .filter(|candidate| nodes.contains(candidate))
        .collect();
    (found, base)
}

/// The two files a dotted module name can mean below `base_dir`.
fn module_candidates(base_dir: &[u32], dotted: &[u32]) -> Vec<Points> {
    let parts: Vec<&[u32]> = dotted
        .split(|&point| point == DOT)
        .filter(|part| !part.is_empty())
        .collect();
    if parts.is_empty() {
        return Vec::new();
    }
    let relative = joined(&parts);
    let joined = if base_dir.is_empty() {
        relative
    } else {
        join_posix(base_dir, &relative)
    };
    let mut file = joined.clone();
    file.extend_from_slice(&points(".py"));
    let mut package = joined;
    package.extend_from_slice(&points("/__init__.py"));
    vec![file, package]
}

// The import statements of one Python file, read by a lexer in place of `ast`.

#[derive(Clone, PartialEq, Debug)]
enum Tok {
    Name(String),
    Dot,
    Comma,
    LParen,
    RParen,
    Semi,
    Colon,
    Newline,
    Star,
    Other,
}

enum Stmt {
    Import(Vec<String>),
    FromImport {
        level: usize,
        module: String,
        names: Vec<String>,
    },
}

/// Python's identifier rules: a name starts with `_` or an XID-start character and continues
/// with `_` or an XID-continue character — the `unicode-ident` crate's tables are the XID
/// tables, so combining marks (Mn/Mc) and the other continue-only categories are taken in a
/// continuation and kept out of a start, exactly as CPython's tokenizer has them.
fn is_name_start(c: char) -> bool {
    c == '_' || unicode_ident::is_xid_start(c)
}

fn is_name_char(c: char) -> bool {
    c == '_' || unicode_ident::is_xid_continue(c)
}

/// The name at `at`, and where it ends. CPython's parser NFKC-normalises every identifier
/// before `ast` sees it (PEP 3131), so a name written with a combining mark names the
/// precomposed module: the name is normalised here the same way.
fn read_name(chars: &[char], at: usize) -> (String, usize) {
    let mut end = at;
    while end < chars.len() && is_name_char(chars[end]) {
        end += 1;
    }
    let raw: String = chars[at..end].iter().collect();
    (raw.nfkc().collect(), end)
}

/// What a name directly before a quote means: its string prefix, where it is one of the
/// combinations Python's tokenizer accepts — `r`, `b`, `u`, `f`, `rb`, `br`, `rf` and `fr` in
/// any case. Duplicates (`rr`, `uu`), `u` combined with anything, and `b` combined with `f`
/// (CPython: "'b' and 'f' prefixes are incompatible") are not among them.
fn prefix_of(name: &str) -> Option<(bool, bool)> {
    let mut chars = name.chars();
    let first = chars.next()?.to_ascii_lowercase();
    let second = chars.next().map(|c| c.to_ascii_lowercase());
    if chars.next().is_some() {
        return None;
    }
    match (first, second) {
        ('r', None) => Some((true, false)),
        ('b' | 'u', None) => Some((false, false)),
        ('f', None) => Some((false, true)),
        ('r', Some('b')) | ('b', Some('r')) => Some((true, false)),
        ('r', Some('f')) | ('f', Some('r')) => Some((true, true)),
        _ => None,
    }
}

/// Past the string whose quote stands at `at`; raw strings still keep a quote after a
/// backslash from ending them, so one rule serves raw and non-raw alike. An f-string's replacement fields are
/// scanned as code, so a string inside one is passed over too. A string that never ends sets
/// `malformed`: `ast` rejects such a file whole.
fn skip_string(chars: &[char], at: usize, f: bool, malformed: &mut bool) -> usize {
    let quote = chars[at];
    let triple = chars.get(at + 1) == Some(&quote) && chars.get(at + 2) == Some(&quote);
    let mut at = at + if triple { 3 } else { 1 };
    while at < chars.len() {
        let c = chars[at];
        if c == '\\' {
            at += 2;
            continue;
        }
        if f && c == '{' {
            if chars.get(at + 1) == Some(&'{') {
                at += 2;
            } else {
                at = skip_field(chars, at + 1, malformed);
            }
            continue;
        }
        if f && c == '}' && chars.get(at + 1) == Some(&'}') {
            at += 2;
            continue;
        }
        if c == quote {
            if !triple {
                return at + 1;
            }
            if chars.get(at + 1) == Some(&quote) && chars.get(at + 2) == Some(&quote) {
                return at + 3;
            }
        }
        if (c == '\n' || c == '\r') && !triple {
            // Python's source reader treats a lone carriage return as a line break too,
            // so a string that runs into one is unterminated there.
            *malformed = true;
            return at;
        }
        at += 1;
    }
    *malformed = true;
    at
}

/// Past one f-string replacement field, from just after its `{` to just after its `}`.
fn skip_field(chars: &[char], mut at: usize, malformed: &mut bool) -> usize {
    let mut depth = 1;
    while at < chars.len() {
        match chars[at] {
            '{' => {
                depth += 1;
                at += 1;
            }
            '}' => {
                depth -= 1;
                at += 1;
                if depth == 0 {
                    return at;
                }
            }
            '"' | '\'' => {
                at = skip_string(chars, at, false, malformed);
            }
            '#' => {
                while at < chars.len() && chars[at] != '\n' {
                    at += 1;
                }
            }
            c if is_name_start(c) => {
                let (name, end) = read_name(chars, at);
                match (prefix_of(&name), chars.get(end)) {
                    (Some((_, f)), Some(&quote)) if quote == '"' || quote == '\'' => {
                        at = skip_string(chars, end, f, malformed);
                    }
                    _ => at = end,
                }
            }
            _ => at += 1,
        }
    }
    at
}

/// The tokens of a Python file that the import statements are read from, and whether the
/// file is malformed in a way a lexer can see: brackets that don't balance or a string that
/// doesn't end. Newlines inside brackets and after a backslash are not logical lines, and
/// strings and comments are single opaque tokens. A colon starts a statement only outside
/// brackets: a suite colon stands there, while a slice, dict or annotation colon stands
/// inside them and is never followed by a statement.
fn lex(text: &str) -> (Vec<Tok>, bool) {
    let chars: Vec<char> = text.chars().collect();
    let mut tokens = Vec::new();
    let mut malformed = false;
    let mut at = 0;
    let mut depth = 0usize;
    while at < chars.len() {
        let c = chars[at];
        match c {
            ' ' | '\t' | '\x0b' | '\x0c' => at += 1,
            '\\' if matches!(chars.get(at + 1), Some('\n' | '\r')) => {
                at += 2;
                if chars.get(at) == Some(&'\n') && chars.get(at - 1) == Some(&'\r') {
                    at += 1;
                }
            }
            '#' => {
                while at < chars.len() && chars[at] != '\n' && chars[at] != '\r' {
                    at += 1;
                }
            }
            '\n' | '\r' => {
                at += 1;
                if c == '\r' && chars.get(at) == Some(&'\n') {
                    at += 1;
                }
                if depth == 0 {
                    tokens.push(Tok::Newline);
                }
            }
            '(' => {
                depth += 1;
                tokens.push(Tok::LParen);
                at += 1;
            }
            '[' | '{' => {
                depth += 1;
                tokens.push(Tok::Other);
                at += 1;
            }
            ')' => {
                if depth == 0 {
                    malformed = true;
                }
                depth = depth.saturating_sub(1);
                tokens.push(Tok::RParen);
                at += 1;
            }
            ']' | '}' => {
                if depth == 0 {
                    malformed = true;
                }
                depth = depth.saturating_sub(1);
                tokens.push(Tok::Other);
                at += 1;
            }
            ',' => {
                tokens.push(Tok::Comma);
                at += 1;
            }
            ';' => {
                tokens.push(Tok::Semi);
                at += 1;
            }
            ':' => {
                tokens.push(if depth == 0 { Tok::Colon } else { Tok::Other });
                at += 1;
            }
            '.' => {
                tokens.push(Tok::Dot);
                at += 1;
            }
            '*' => {
                tokens.push(Tok::Star);
                at += 1;
            }
            '"' | '\'' => {
                at = skip_string(&chars, at, false, &mut malformed);
                tokens.push(Tok::Other);
            }
            c if is_name_start(c) => {
                let (name, end) = read_name(&chars, at);
                match (prefix_of(&name), chars.get(end)) {
                    (Some((_, f)), Some(&quote)) if quote == '"' || quote == '\'' => {
                        at = skip_string(&chars, end, f, &mut malformed);
                        tokens.push(Tok::Other);
                    }
                    (None, Some(&quote))
                        if (quote == '"' || quote == '\'')
                            && !name.is_empty()
                            && name
                                .chars()
                                .all(|c| "rbfu".contains(c.to_ascii_lowercase())) =>
                    {
                        // A prefix-shaped name that is not a legal prefix (`rr`, `bf`, ...):
                        // CPython's tokenizer rejects the file, so it is malformed whole.
                        malformed = true;
                        at = skip_string(&chars, end, false, &mut malformed);
                        tokens.push(Tok::Other);
                    }
                    _ => {
                        tokens.push(Tok::Name(name));
                        at = end;
                    }
                }
            }
            _ => {
                tokens.push(Tok::Other);
                at += 1;
            }
        }
    }
    if depth != 0 {
        malformed = true;
    }
    (tokens, malformed)
}

/// A dotted name at `at` (`a.b.c`, with spaces around the dots as the grammar allows), and
/// where it ends. A dot that no name follows is not the end of the name but a malformed
/// statement — `import a.` is a syntax error, not an import of `a` — so it sets `invalid`.
fn dotted(tokens: &[Tok], mut at: usize, invalid: &mut bool) -> Option<(String, usize)> {
    let Some(Tok::Name(first)) = tokens.get(at) else {
        return None;
    };
    let mut name = first.clone();
    at += 1;
    while tokens.get(at) == Some(&Tok::Dot) {
        let Some(Tok::Name(part)) = tokens.get(at + 1) else {
            *invalid = true;
            return None;
        };
        name.push('.');
        name.push_str(part);
        at += 2;
    }
    Some((name, at))
}

/// Past an `as` name at `at`, where there is one. An `as` that no single name follows is
/// malformed, as the grammar has it.
fn skip_alias(tokens: &[Tok], at: usize, invalid: &mut bool) -> usize {
    if matches!(tokens.get(at), Some(Tok::Name(name)) if name == "as") {
        if matches!(tokens.get(at + 1), Some(Tok::Name(_))) {
            at + 2
        } else {
            *invalid = true;
            at + 1
        }
    } else {
        at
    }
}

/// Whether the token at `at` can end an import statement: a logical newline, a semicolon or
/// the end of the file. Anything else standing there — a second name with no comma, a dot, a
/// colon — is a form `ast` rejects.
fn at_statement_end(tokens: &[Tok], at: usize) -> bool {
    matches!(tokens.get(at), None | Some(Tok::Newline | Tok::Semi))
}

/// The compound keywords whose header a suite colon can end.
fn is_compound_keyword(name: &str) -> bool {
    matches!(
        name,
        "if" | "elif"
            | "else"
            | "for"
            | "while"
            | "def"
            | "class"
            | "try"
            | "except"
            | "finally"
            | "with"
            | "match"
            | "case"
            | "async"
    )
}

/// The import statements among the tokens, in the order they stand — or `None` where any
/// import statement among them is malformed, because `ast.parse` rejects such a file whole
/// and the script takes no edges from it at all. A statement starts after a logical newline,
/// a semicolon or a suite colon; `from` in `yield from` and `raise ... from` never stands at
/// one of those places. A colon is a suite colon only where the segment it ends began with a
/// compound keyword: a lambda colon, a variable-annotation colon and every bracketed colon
/// (which `lex` already keeps from being a `Colon` token at all) start nothing.
fn statements(tokens: &[Tok]) -> Option<Vec<Stmt>> {
    let mut found = Vec::new();
    let mut invalid = false;
    let mut at = 0;
    let mut start = true;
    // The segment since the last newline, semicolon or colon, and whether it began with a
    // compound keyword — only such a segment's colon is a suite colon.
    let mut segment_first = true;
    let mut suite_segment = false;
    while at < tokens.len() {
        match &tokens[at] {
            Tok::Newline | Tok::Semi => {
                start = true;
                segment_first = true;
                suite_segment = false;
                at += 1;
            }
            Tok::Colon => {
                start = suite_segment;
                segment_first = true;
                suite_segment = false;
                at += 1;
            }
            Tok::Name(name) if start && name == "import" => {
                segment_first = false;
                at += 1;
                let mut names = Vec::new();
                loop {
                    match dotted(tokens, at, &mut invalid) {
                        Some((name, next)) => {
                            names.push(name);
                            at = skip_alias(tokens, next, &mut invalid);
                        }
                        None => {
                            invalid = true;
                            break;
                        }
                    }
                    if invalid || tokens.get(at) != Some(&Tok::Comma) {
                        break;
                    }
                    at += 1;
                }
                if names.is_empty() || !at_statement_end(tokens, at) {
                    invalid = true;
                }
                if !invalid {
                    found.push(Stmt::Import(names));
                }
                start = false;
            }
            Tok::Name(name) if start && name == "from" => {
                segment_first = false;
                at += 1;
                let mut level = 0;
                while tokens.get(at) == Some(&Tok::Dot) {
                    level += 1;
                    at += 1;
                }
                let mut module = String::new();
                if !matches!(tokens.get(at), Some(Tok::Name(name)) if name == "import") {
                    match dotted(tokens, at, &mut invalid) {
                        Some((name, next)) => {
                            module = name;
                            at = next;
                        }
                        None => {
                            if level == 0 {
                                invalid = true;
                            }
                        }
                    }
                }
                if level == 0 && module.is_empty() {
                    // `from import x`: no dots and no module is not a from-import.
                    invalid = true;
                }
                if matches!(tokens.get(at), Some(Tok::Name(name)) if name == "import") {
                    at += 1;
                } else {
                    invalid = true;
                }
                if !invalid {
                    let parens = tokens.get(at) == Some(&Tok::LParen);
                    if parens {
                        at += 1;
                    }
                    let mut names = Vec::new();
                    if tokens.get(at) == Some(&Tok::Star) && !parens {
                        names.push("*".to_owned());
                        at += 1;
                    } else {
                        loop {
                            match tokens.get(at) {
                                Some(Tok::Name(name)) => {
                                    names.push(name.clone());
                                    at = skip_alias(tokens, at + 1, &mut invalid);
                                }
                                Some(Tok::RParen) if parens => break,
                                _ => {
                                    invalid = true;
                                    break;
                                }
                            }
                            if invalid {
                                break;
                            }
                            match tokens.get(at) {
                                Some(Tok::Comma) => {
                                    at += 1;
                                    // A trailing comma is allowed inside parentheses only.
                                    if parens && tokens.get(at) == Some(&Tok::RParen) {
                                        break;
                                    }
                                }
                                Some(Tok::RParen) if parens => break,
                                _ if !parens => break,
                                _ => {
                                    invalid = true;
                                    break;
                                }
                            }
                        }
                    }
                    if parens {
                        if tokens.get(at) == Some(&Tok::RParen) {
                            at += 1;
                        } else {
                            invalid = true;
                        }
                    }
                    if names.is_empty() || !at_statement_end(tokens, at) {
                        invalid = true;
                    }
                    if !invalid {
                        found.push(Stmt::FromImport {
                            level,
                            module,
                            names,
                        });
                    }
                }
                start = false;
            }
            Tok::Name(name) => {
                if segment_first {
                    suite_segment = is_compound_keyword(name);
                    segment_first = false;
                }
                start = false;
                at += 1;
            }
            _ => {
                segment_first = false;
                start = false;
                at += 1;
            }
        }
    }
    if invalid { None } else { Some(found) }
}

/// The `(targets, dangling details)` of a Python file's import statements, as `_python_edges`
/// computes them from the `ast` walk: every base directory is tried in order, and a statement
/// dangles when nothing it names is in the tree and what it names belongs to a top-level
/// package the tree has.
fn python_edges(
    source: &[u32],
    text: &str,
    nodes: &HashSet<Points>,
    top_levels: &HashSet<Points>,
) -> (HashSet<Points>, Vec<Points>) {
    // `ast.parse` raises on either, and the script then takes no edges from the file at all.
    if text.starts_with('\u{feff}') || text.contains('\0') {
        return (HashSet::new(), Vec::new());
    }
    let (tokens, malformed) = lex(text);
    if malformed {
        return (HashSet::new(), Vec::new());
    }
    let Some(statements) = statements(&tokens) else {
        return (HashSet::new(), Vec::new());
    };
    let source_dir = dirname(source);
    let resolve = |base_dirs: &[&[u32]], dotted_name: &str| -> Vec<Points> {
        let dotted_name = points(dotted_name);
        let mut found = Vec::new();
        for base_dir in base_dirs {
            for candidate in module_candidates(base_dir, &dotted_name) {
                if nodes.contains(&candidate) {
                    found.push(candidate);
                }
            }
        }
        found
    };
    let mut targets = HashSet::new();
    let mut dangling = Vec::new();
    for statement in statements {
        match statement {
            Stmt::Import(names) => {
                for name in &names {
                    let found = resolve(&[&[], source_dir], name);
                    targets.extend(found.iter().cloned());
                    let top = name.split('.').next().unwrap_or_default();
                    if found.is_empty() && top_levels.contains(&points(top)) {
                        dangling.push(points(&format!(
                            "import '{name}' resolves to an absent module"
                        )));
                    }
                }
            }
            Stmt::FromImport {
                level,
                module,
                names,
            } if level > 0 => {
                let mut package_parts: Vec<&[u32]> = if source_dir.is_empty() {
                    Vec::new()
                } else {
                    source_dir.split(|&point| point == SLASH).collect()
                };
                for _ in 1..level {
                    package_parts.pop();
                }
                let base_dir = joined(&package_parts);
                let mut found = if module.is_empty() {
                    Vec::new()
                } else {
                    resolve(&[&base_dir], &module)
                };
                for alias in &names {
                    let sub = if module.is_empty() {
                        alias.clone()
                    } else {
                        format!("{module}.{alias}")
                    };
                    found.extend(resolve(&[&base_dir], &sub));
                }
                targets.extend(found.iter().cloned());
                if found.is_empty() {
                    let written = format!("{}{module}", ".".repeat(level));
                    dangling.push(points(&format!(
                        "relative import '{written}' resolves to an absent module"
                    )));
                }
            }
            Stmt::FromImport { module, names, .. } => {
                let mut found = resolve(&[&[], source_dir], &module);
                for alias in &names {
                    found.extend(resolve(&[&[], source_dir], &format!("{module}.{alias}")));
                }
                targets.extend(found.iter().cloned());
                let top = module.split('.').next().unwrap_or_default();
                if found.is_empty() && top_levels.contains(&points(top)) {
                    dangling.push(points(&format!(
                        "import '{module}' resolves to an absent module"
                    )));
                }
            }
        }
    }
    (targets, dangling)
}

/// `_norm_entry`: stripped, with its leading `./`s taken off and `posixpath.normpath` applied.
fn norm_entry(entry: &str) -> Points {
    let mut entry = pytext::strip(entry);
    while let Some(rest) = entry.strip_prefix("./") {
        entry = rest;
    }
    if entry.is_empty() {
        return Vec::new();
    }
    files::normpath(&points(entry))
}

/// The blast-radius payload for `root` and the changed entries, and whether it has findings.
fn scan_tree(root: &Path, changed_entries: &[String]) -> (Value, bool) {
    let files = collect_files(root);
    let nodes: HashSet<Points> = files.iter().cloned().collect();
    let mut top_levels: HashSet<Points> =
        files.iter().map(|file| first_part(file).to_vec()).collect();
    for file in &files {
        if is_python(file) {
            top_levels.insert(first_part(stem(file)).to_vec());
        }
    }

    let mut findings: Vec<Finding> = Vec::new();
    let mut texts: HashMap<Points, String> = HashMap::new();
    for file in &files {
        let Some(path) = fs_path(root, file) else {
            continue;
        };
        let data = match fs::read(&path) {
            Ok(data) => data,
            Err(error) => {
                findings.push(finding(
                    "unreadable_file",
                    file,
                    points(&format!("cannot read file: {}", strerror(&error))),
                ));
                continue;
            }
        };
        if data[..data.len().min(8192)].contains(&0) {
            continue;
        }
        if let Some(problem) = utf8_problem(&data) {
            findings.push(finding(
                "unreadable_file",
                file,
                points(&format!("cannot read file as UTF-8: {problem}")),
            ));
            continue;
        }
        texts.insert(
            file.clone(),
            String::from_utf8(data).expect("the data was just checked as UTF-8"),
        );
    }

    let mut references: HashMap<Points, HashSet<Points>> = HashMap::new();
    let mut total_edges = 0;
    for file in &files {
        let Some(text) = texts.get(file) else {
            references.insert(file.clone(), HashSet::new());
            continue;
        };
        let mut targets = text_edges(file, text, &nodes);
        let mut seen_specs: HashSet<String> = HashSet::new();
        for captures in QUOTED.captures_iter(text) {
            // The script's pattern ends on the quote it started with; the crate has no back
            // reference, so the two quotes are compared here.
            if captures[1] != captures[3] || !seen_specs.insert(captures[2].to_owned()) {
                continue;
            }
            let spec = points(&captures[2]);
            let (found, base) = resolve_relative(file, &spec, &nodes);
            let resolved = !found.is_empty();
            targets.extend(found);
            if !resolved {
                let mut detail = points("reference '");
                detail.extend_from_slice(&spec);
                if is_outside(&base) {
                    detail.extend_from_slice(&points("' resolves outside the tree"));
                } else {
                    detail.extend_from_slice(&points("' resolves to '"));
                    detail.extend_from_slice(&base);
                    detail.extend_from_slice(&points("' which is absent from the tree"));
                }
                findings.push(finding("dangling_ref", file, detail));
            }
        }
        if is_python(file) {
            let (py_targets, py_dangling) = python_edges(file, text, &nodes, &top_levels);
            targets.extend(py_targets);
            for detail in py_dangling {
                findings.push(finding("dangling_ref", file, detail));
            }
        }
        targets.remove(file);
        total_edges += targets.len();
        references.insert(file.clone(), targets);
    }

    let changed: Vec<Points> = changed_entries
        .iter()
        .filter(|entry| !pytext::strip(entry).is_empty())
        .map(|entry| norm_entry(entry))
        .collect::<BTreeSet<_>>()
        .into_iter()
        .filter(|entry| !entry.is_empty())
        .collect();
    if changed.is_empty() {
        findings.push(finding(
            "empty_changed",
            &[],
            points("changed file lists no paths"),
        ));
    }
    let mut present = Vec::new();
    for entry in &changed {
        if nodes.contains(entry) {
            present.push(entry.clone());
        } else {
            findings.push(finding(
                "changed_absent",
                entry,
                points("changed path is absent from the tree as a file"),
            ));
        }
    }

    // Breadth first over the reverse graph, from the changed files out.
    let mut dependents: HashMap<Points, BTreeSet<Points>> = HashMap::new();
    for (source, targets) in &references {
        for target in targets {
            dependents
                .entry(target.clone())
                .or_default()
                .insert(source.clone());
        }
    }
    let mut depth: HashMap<Points, usize> = present.iter().map(|path| (path.clone(), 0)).collect();
    let mut via: HashMap<Points, Points> = HashMap::new();
    let mut queue: VecDeque<Points> = present.into_iter().collect();
    while let Some(current) = queue.pop_front() {
        let Some(sources) = dependents.get(&current) else {
            continue;
        };
        for dependent in sources {
            if !depth.contains_key(dependent) {
                depth.insert(dependent.clone(), depth[&current] + 1);
                via.insert(dependent.clone(), current.clone());
                queue.push_back(dependent.clone());
            }
        }
    }
    let mut affected: Vec<(Points, Points, usize)> = depth
        .iter()
        .filter(|pair| *pair.1 > 0)
        .map(|(path, &depth)| (path.clone(), via[path].clone(), depth))
        .collect();
    affected.sort_by(|one, other| (one.2, &one.0).cmp(&(other.2, &other.0)));
    let mut by_depth: BTreeMap<Points, Value> = BTreeMap::new();
    for (_, _, depth) in &affected {
        let entry = by_depth
            .entry(points(&depth.to_string()))
            .or_insert(Value::Int(0));
        if let Value::Int(count) = entry {
            *count += 1;
        }
    }

    findings.sort_by(|one, other| {
        (one.code, &one.path, &one.detail).cmp(&(other.code, &other.path, &other.detail))
    });
    let has_findings = !findings.is_empty();
    let result = Value::object([
        (
            "affected",
            Value::Array(
                affected
                    .iter()
                    .map(|(path, via, depth)| {
                        Value::object([
                            ("depth", Value::Int(*depth as u64)),
                            ("path", Value::Str(path.clone())),
                            ("via", Value::Str(via.clone())),
                        ])
                    })
                    .collect(),
            ),
        ),
        (
            "changed",
            Value::Array(
                changed
                    .iter()
                    .map(|path| Value::Str(path.clone()))
                    .collect(),
            ),
        ),
        (
            "counts",
            Value::object([
                ("affected", Value::count(affected.len())),
                ("by_depth", Value::Object(by_depth)),
                ("changed", Value::count(changed.len())),
                ("files", Value::count(files.len())),
                ("references", Value::count(total_edges)),
            ]),
        ),
        (
            "findings",
            Value::Array(
                findings
                    .iter()
                    .map(|found| {
                        Value::object([
                            ("code", Value::text(found.code)),
                            ("detail", Value::Str(found.detail.clone())),
                            ("path", Value::Str(found.path.clone())),
                        ])
                    })
                    .collect(),
            ),
        ),
    ]);
    (result, has_findings)
}

/// The changed entries of `--changed`: one per line, stripped, blanks and comments skipped.
/// The error is what the script's `OSError` or `UnicodeDecodeError` says about the file.
fn read_changed(given: &[u8]) -> Result<Vec<String>, String> {
    let path = files::pure(given);
    let data = fs::read(&path).map_err(|error| match error.raw_os_error() {
        Some(code) => format!(
            "[Errno {code}] {}: {}",
            strerror(&error),
            quoted(&args::printable(path.as_os_str().as_bytes()))
        ),
        None => error.to_string(),
    })?;
    if let Some(problem) = utf8_problem(&data) {
        return Err(problem);
    }
    let text = String::from_utf8(data).expect("the data was just checked as UTF-8");
    Ok(pytext::lines(&text)
        .iter()
        .map(|line| pytext::strip(line))
        .filter(|line| !line.is_empty() && !line.starts_with('#'))
        .map(str::to_owned)
        .collect())
}

/// A path as Python's `repr` writes it in an `OSError`: single quotes, unless the path holds
/// one and no double quote.
fn quoted(text: &str) -> String {
    let quote = if text.contains('\'') && !text.contains('"') {
        '"'
    } else {
        '\''
    };
    let mut out = String::new();
    out.push(quote);
    for c in text.chars() {
        match c {
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if c == quote => {
                out.push('\\');
                out.push(c);
            }
            c => out.push(c),
        }
    }
    out.push(quote);
    out
}

/// A usage error as the script writes it: one JSON object on standard error, exit 2.
fn usage_error(message: &str) -> ExitCode {
    let mut entries = BTreeMap::new();
    entries.insert(points("error"), Loaded::Str(points(message)));
    args::warn(&pyjson::dumps_line(&Loaded::Object(entries)));
    ExitCode::from(args::USAGE)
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
    let usage = |why: &str| {
        args::warn(&format!("{COMMAND}: error: {why}"));
        ExitCode::from(args::USAGE)
    };
    let Some(root) = given.last("--root").filter(|root| !root.is_empty()) else {
        return usage("--root is required");
    };
    let Some(changed) = given
        .last("--changed")
        .filter(|changed| !changed.is_empty())
    else {
        return usage("--changed is required");
    };
    let root = files::pure(root);
    if !fs::metadata(&root).is_ok_and(|found| found.is_dir()) {
        let shown = args::printable(root.as_os_str().as_bytes());
        return usage_error(&format!(
            "root '{shown}' does not exist or is not a directory"
        ));
    }
    let entries = match read_changed(changed) {
        Ok(entries) => entries,
        Err(message) => {
            return usage_error(&format!("cannot read changed file: {message}"));
        }
    };
    let (result, has_findings) = scan_tree(&root, &entries);
    let printed = args::print(&pyjson::dumps(&result));
    if printed != ExitCode::SUCCESS {
        return printed;
    }
    ExitCode::from(if has_findings { args::FAILED } else { 0 })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn utf8_problems_are_said_as_python_says_them() {
        for (data, said) in [
            (
                &b"\xff"[..],
                "'utf-8' codec can't decode byte 0xff in position 0: invalid start byte",
            ),
            (
                &b"\xc2A"[..],
                "'utf-8' codec can't decode byte 0xc2 in position 0: invalid continuation byte",
            ),
            (
                &b"\xe2\x82"[..],
                "'utf-8' codec can't decode bytes in position 0-1: unexpected end of data",
            ),
            (
                &b"\xc2"[..],
                "'utf-8' codec can't decode byte 0xc2 in position 0: unexpected end of data",
            ),
            (
                &b"ab\xe2\x82A"[..],
                "'utf-8' codec can't decode bytes in position 2-3: invalid continuation byte",
            ),
            (
                &b"a\xed\xa0\x80"[..],
                "'utf-8' codec can't decode byte 0xed in position 1: invalid continuation byte",
            ),
        ] {
            assert_eq!(utf8_problem(data).as_deref(), Some(said), "{data:?}");
        }
        assert_eq!(utf8_problem("héllo 😀".as_bytes()), None);
    }

    #[test]
    fn imports_are_read_through_strings_and_nesting() {
        let text = "\
import os, lib.core as core
from lib.util import (g,
    h as i)
s = 'import lib.nope'
def f():
    from . import sibling
    from ..pkg import thing
    import lib.deep.mod
x = 1; from lib import *
# import lib.commented
";
        let nodes: HashSet<Points> = [
            "lib/core.py",
            "lib/util.py",
            "lib/__init__.py",
            "lib/deep/mod.py",
            "pkg/thing.py",
            "app/sibling.py",
        ]
        .iter()
        .map(|path| points(path))
        .collect();
        let top_levels: HashSet<Points> = [points("lib"), points("pkg")].into_iter().collect();
        let (targets, dangling) = python_edges(&points("app/main.py"), text, &nodes, &top_levels);
        let mut sorted: Vec<Points> = targets.into_iter().collect();
        sorted.sort();
        assert_eq!(
            sorted,
            [
                "app/sibling.py",
                "lib/__init__.py",
                "lib/core.py",
                "lib/deep/mod.py",
                "lib/util.py",
                "pkg/thing.py",
            ]
            .iter()
            .map(|path| points(path))
            .collect::<Vec<_>>()
        );
        assert!(dangling.is_empty(), "{dangling:?}");
    }

    #[test]
    fn malformed_files_and_statements_yield_no_edges() {
        let nodes: HashSet<Points> = [points("lib/core.py")].into_iter().collect();
        let top_levels: HashSet<Points> = [points("lib")].into_iter().collect();
        for text in [
            "def broken(:\n    import lib.core\n",
            "import lib.core\ns = 'unterminated\n",
            "s = 'unterminated\rimport lib.core\n",
            "import lib.core)\n",
            "from import lib\n",
            "x = data[0:import]\n",
            // A malformed import statement poisons the whole file, valid imports included.
            "import lib.core extra\nimport lib.core\n",
            "import lib.core,\n",
            "import lib.core,, lib.core\n",
            "import lib.\n",
            "import\n",
            "from lib import\n",
            "from lib import ()\n",
            "from lib import core,\n",
            "from lib import * as star\n",
            "import lib.core as lib.core\n",
            // An invalid string prefix is a tokenizer error, not a name and a string.
            "rr'lib.core'\nimport lib.core\n",
            "bf'lib.core'\nimport lib.core\n",
            "uu'lib.core'\nimport lib.core\n",
        ] {
            let (targets, dangling) = python_edges(&points("main.py"), text, &nodes, &top_levels);
            assert!(targets.is_empty() && dangling.is_empty(), "{text:?}");
        }
        // A colon inside brackets does not hide the statement after it either.
        let (targets, _) = python_edges(
            &points("main.py"),
            "x = {1: 2}\nimport lib.core\n",
            &nodes,
            &top_levels,
        );
        assert_eq!(targets, nodes);
    }

    #[test]
    fn suite_colons_only_start_statements() {
        let nodes: HashSet<Points> = [points("lib/core.py")].into_iter().collect();
        let top_levels: HashSet<Points> = [points("lib")].into_iter().collect();
        for text in [
            "if True: import lib.core\n",
            "try: import lib.core\nexcept ImportError: pass\n",
            "x: int = 5\nimport lib.core\n",
            "f = lambda: 1\nimport lib.core\n",
            "x = data[0:2]\nimport lib.core\n",
        ] {
            let (targets, _) = python_edges(&points("main.py"), text, &nodes, &top_levels);
            assert_eq!(targets, nodes, "{text:?}");
        }
        // A name after a lambda or annotation colon is not an import statement.
        for text in ["f = lambda: import\n", "x: import = 5\n"] {
            let (targets, dangling) = python_edges(&points("main.py"), text, &nodes, &top_levels);
            assert!(targets.is_empty() && dangling.is_empty(), "{text:?}");
        }
    }

    #[test]
    fn combining_mark_identifiers_and_legal_prefixes() {
        // A module name carrying a combining acute (U+0301) is one identifier in Python,
        // and the parser NFKC-normalises it, so it names the precomposed (U+00E9) file.
        let nodes: HashSet<Points> = [points("lib/caf\u{e9}.py")].into_iter().collect();
        let top_levels: HashSet<Points> = [points("lib")].into_iter().collect();
        let (targets, _) = python_edges(
            &points("main.py"),
            "import lib.cafe\u{301}\n",
            &nodes,
            &top_levels,
        );
        assert_eq!(targets, nodes);
        // Legal prefixes still pass their strings over.
        let nodes: HashSet<Points> = [points("lib/core.py")].into_iter().collect();
        for text in [
            "s = rb'import lib.nope'\nimport lib.core\n",
            "s = Rf'import lib.nope'\nimport lib.core\n",
            "s = u'import lib.nope'\nimport lib.core\n",
        ] {
            let (targets, _) = python_edges(&points("main.py"), text, &nodes, &top_levels);
            assert_eq!(targets, nodes, "{text:?}");
        }
    }

    #[test]
    fn dangling_imports_need_a_top_level_the_tree_has() {
        let nodes: HashSet<Points> = [points("lib/core.py")].into_iter().collect();
        let top_levels: HashSet<Points> = [points("lib")].into_iter().collect();
        let (_, dangling) = python_edges(
            &points("main.py"),
            "import lib.missing\nimport os\nfrom lib import gone\n",
            &nodes,
            &top_levels,
        );
        let said: Vec<String> = dangling
            .iter()
            .map(|detail| detail.iter().filter_map(|&p| char::from_u32(p)).collect())
            .collect();
        assert_eq!(
            said,
            [
                "import 'lib.missing' resolves to an absent module",
                "import 'lib' resolves to an absent module",
            ]
        );
    }

    #[test]
    fn changed_entries_are_normalised() {
        assert_eq!(norm_entry(" ./lib/../lib/core.py "), points("lib/core.py"));
        assert_eq!(norm_entry("./"), Vec::<u32>::new());
        assert_eq!(norm_entry("."), points("."));
        assert_eq!(norm_entry("../up.py"), points("../up.py"));
    }
}
