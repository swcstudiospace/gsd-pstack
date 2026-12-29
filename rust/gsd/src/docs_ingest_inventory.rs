//! `docs-ingest-inventory`: the port of `omp-plugin/scripts/docs_ingest_inventory.py`. It lists the
//! documents below each root with their digests, headings and links, and marks relative links that lead
//! nowhere. It writes nothing.

use std::collections::{BTreeSet, HashSet};
use std::ffi::{OsStr, OsString};
use std::fs;
use std::io;
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::sync::LazyLock;

use regex::Regex;
use sha2::{Digest, Sha256};

use crate::args;
use crate::codebase_inventory::extension;
use crate::files;
use crate::pyjson::{self, Value};
use crate::pytext;

const COMMAND: &str = "gsd docs-ingest-inventory";

const SPEC: args::Spec = args::Spec {
    values: &["--root"],
    flags: &[],
    python_only: &["--self-test"],
};

const HELP: &str = "usage: gsd docs-ingest-inventory [-h] [--root DIR]

Read-only inventory of a documentation tree; prints JSON {documents, counts} to stdout.

  --root DIR  documentation root to inventory; repeatable (required)

Exit codes: 0 = clean inventory, 1 = unreadable file or broken relative link, 2 = usage error or no
documents found.";

const SUFFIXES: [&str; 5] = [".md", ".markdown", ".mdx", ".txt", ".rst"];

/// Python's `\s`, which is also what `str.strip` takes off: Unicode white space and the four
/// information separators.
macro_rules! space {
    () => {
        r"[\s\x1c-\x1f]"
    };
}

static ATX: LazyLock<Regex> = LazyLock::new(|| {
    pattern(concat!(
        "^",
        space!(),
        "{0,3}#{1,6}",
        space!(),
        "+(.*?)",
        space!(),
        "*$"
    ))
});
static CLOSING: LazyLock<Regex> =
    LazyLock::new(|| pattern(concat!(space!(), "#+", space!(), "*$")));
static SETEXT: LazyLock<Regex> =
    LazyLock::new(|| pattern(concat!("^", space!(), "*(=+|-+)", space!(), "*$")));
static ORDERED: LazyLock<Regex> = LazyLock::new(|| pattern(concat!(r"^\d+[.)]", space!())));
static LINK: LazyLock<Regex> = LazyLock::new(|| {
    pattern(concat!(
        r"!?\[[^\]]*\]\(",
        space!(),
        r"*(<[^>]+>|[^\s\x1c-\x1f)]+)"
    ))
});
static REFERENCE: LazyLock<Regex> = LazyLock::new(|| {
    pattern(concat!(
        "^",
        space!(),
        r"{0,3}\[[^\]]+\]:",
        space!(),
        r"*(<[^>]+>|[^\s\x1c-\x1f]+)"
    ))
});
static SCHEME: LazyLock<Regex> = LazyLock::new(|| pattern("^[A-Za-z][A-Za-z0-9+.-]*:"));

fn pattern(source: &str) -> Regex {
    Regex::new(source).expect("the patterns are fixed and tested")
}

pub fn run(arguments: &[&[u8]]) -> ExitCode {
    let given = match args::parse(arguments, &SPEC) {
        Ok(args::Parsed::Help) => return args::help(HELP),
        Ok(args::Parsed::Values(given)) => given,
        Err((message, argument)) => return args::usage_error(COMMAND, message, argument),
    };
    let roots: Vec<PathBuf> = given.iter().map(|&(_, value)| pure(value)).collect();
    if roots.is_empty() {
        return unusable("--root is required".into());
    }
    match Inventory::of(&roots) {
        Ok(inventory) if inventory.documents.is_empty() => {
            unusable("no documents found under any --root".into())
        }
        Ok(inventory) => {
            let findings = inventory.broken > 0 || inventory.unreadable > 0;
            let printed = args::print(&pyjson::dumps(&inventory.into_value()));
            if printed == ExitCode::SUCCESS && findings {
                ExitCode::from(args::FAILED)
            } else {
                printed
            }
        }
        Err(message) => unusable(message),
    }
}

fn unusable(message: String) -> ExitCode {
    args::warn(&format!("{COMMAND}: error: {message}"));
    ExitCode::from(args::USAGE)
}

/// A path as `pathlib` writes it: without empty and `.` parts, and `.` for nothing at all. Exactly two
/// leading slashes are kept.
fn pure(path: &[u8]) -> PathBuf {
    let slashes = path.iter().take_while(|&&byte| byte == b'/').count();
    let mut written = match slashes {
        0 => Vec::new(),
        2 => b"//".to_vec(),
        _ => b"/".to_vec(),
    };
    let root = written.len();
    for part in path.split(|&byte| byte == b'/') {
        if part.is_empty() || part == b"." {
            continue;
        }
        if written.len() > root {
            written.push(b'/');
        }
        written.extend_from_slice(part);
    }
    if written.is_empty() {
        written.push(b'.');
    }
    PathBuf::from(OsString::from_vec(written))
}

fn join(directory: &Path, rest: &[u8]) -> PathBuf {
    let mut path = directory.as_os_str().as_bytes().to_vec();
    if rest.first() == Some(&b'/') {
        path.clear();
    } else {
        path.push(b'/');
    }
    path.extend_from_slice(rest);
    pure(&path)
}

/// `Path.parent` of a path written by [`pure`].
fn parent(path: &Path) -> PathBuf {
    let bytes = path.as_os_str().as_bytes();
    match bytes.iter().rposition(|&byte| byte == b'/') {
        Some(at) if bytes[..at].iter().any(|&byte| byte != b'/') => pure(&bytes[..at]),
        Some(at) => pure(&bytes[..=at]),
        None => PathBuf::from("."),
    }
}

/// `str()` of the `OSError` Python would raise: enough to say which path stopped the run.
fn failed(path: &Path, error: &io::Error) -> String {
    let shown = args::printable(path.as_os_str().as_bytes());
    format!("{error}: {shown}")
}

/// Whether something is there, as `Path.exists` up to Python 3.13 says: a path it can't ask about for
/// any reason but its absence stops the run.
fn exists(path: &Path) -> Result<Option<fs::Metadata>, String> {
    // A path with a null byte, from `%00` in a link, names nothing.
    if path.as_os_str().as_bytes().contains(&0) {
        return Ok(None);
    }
    files::stat(path).map_err(|(_, error)| failed(path, &error))
}

fn is_document(path: &Path) -> bool {
    let name = path.file_name().unwrap_or_default();
    let suffix = extension(name.as_bytes());
    SUFFIXES
        .iter()
        .any(|known| known.chars().map(u32::from).eq(suffix.iter().copied()))
}

/// The document files under one root, in the order `os.walk` visits them with sorted names.
fn documents_below(root: &Path) -> Result<Vec<PathBuf>, String> {
    if exists(root)?.is_some_and(|found| found.is_file()) {
        return Ok(if is_document(root) {
            vec![root.to_path_buf()]
        } else {
            Vec::new()
        });
    }
    let mut found = Vec::new();
    let mut pending = vec![root.to_path_buf()];
    while let Some(directory) = pending.pop() {
        // Like `os.walk`, a directory that can't be listed is passed over.
        let Ok(entries) =
            fs::read_dir(&directory).and_then(Iterator::collect::<io::Result<Vec<_>>>)
        else {
            continue;
        };
        let mut directories = Vec::new();
        let mut names = Vec::new();
        for entry in entries {
            let name = entry.file_name();
            let path = directory.join(&name);
            // A link to a directory counts as one and is not followed. One whose metadata fails
            // (a broken link or a loop) lands in `names`, as `os.walk` puts a `DirEntry` that
            // isn't a directory there.
            if fs::metadata(&path).is_ok_and(|data| data.is_dir()) {
                let followed = entry.file_type().is_ok_and(|kind| kind.is_symlink());
                if !followed && !name.as_bytes().starts_with(b".") {
                    directories.push(name);
                }
            } else {
                names.push(name);
            }
        }
        let order = |name: &OsString| pytext::decode(name.as_bytes());
        names.sort_by_cached_key(order);
        directories.sort_by_cached_key(order);
        for name in names {
            let path = join(&directory, name.as_bytes());
            if is_document(&path) {
                found.push(path);
            }
        }
        // Popped from the end, so reversed to visit them in order.
        pending.extend(
            directories
                .iter()
                .rev()
                .map(|name: &OsString| join(&directory, OsStr::as_bytes(name))),
        );
    }
    Ok(found)
}

/// `str.splitlines()`.
fn lines(text: &str) -> Vec<&str> {
    let breaks = |c: char| {
        matches!(
            c,
            '\n' | '\r'
                | '\x0b'
                | '\x0c'
                | '\x1c'
                | '\x1d'
                | '\x1e'
                | '\u{85}'
                | '\u{2028}'
                | '\u{2029}'
        )
    };
    let mut lines = Vec::new();
    let mut rest = text;
    while let Some(at) = rest.find(breaks) {
        lines.push(&rest[..at]);
        let mut after = at + rest[at..].chars().next().map_or(1, char::len_utf8);
        if rest[at..].starts_with("\r\n") {
            after += 1;
        }
        rest = &rest[after..];
    }
    if !rest.is_empty() {
        lines.push(rest);
    }
    lines
}

/// `str.strip()`.
fn strip(text: &str) -> &str {
    text.trim_matches(|c: char| c.is_whitespace() || ('\x1c'..='\x1f').contains(&c))
}

/// ATX and Setext headings in document order, text only.
fn headings(lines: &[&str]) -> Vec<String> {
    let mut found = Vec::new();
    for (index, line) in lines.iter().enumerate() {
        if let Some(atx) = ATX.captures(line) {
            let text = CLOSING.replace_all(&atx[1], "");
            found.push(strip(&text).to_owned());
            continue;
        }
        if index > 0 && SETEXT.is_match(line) {
            // Python strips the line above first and checks the prefixes and the ordered-list
            // pattern on the stripped text; only the ATX exclusion sees the line as written.
            let above = strip(lines[index - 1]);
            if !above.is_empty()
                && !ATX.is_match(lines[index - 1])
                && !["- ", "* ", "+ ", "|", "#"]
                    .iter()
                    .any(|start| above.starts_with(start))
                && !ORDERED.is_match(above)
            {
                found.push(above.to_owned());
            }
        }
    }
    found
}

/// The unique destinations of inline links and reference definitions, sorted.
fn links(lines: &[&str]) -> BTreeSet<String> {
    // Python's `str.strip("<>")`: every leading `<` and trailing `>` goes, not just one pair.
    let bare = |target: &str| target.trim_matches(['<', '>']).to_owned();
    let mut found = BTreeSet::new();
    for line in lines {
        for link in LINK.captures_iter(line) {
            found.insert(bare(&link[1]));
        }
        if let Some(reference) = REFERENCE.captures(line) {
            found.insert(bare(&reference[1]));
        }
    }
    found
}

/// `urllib.parse.unquote`. Python decodes each run of escapes on its own, as UTF-8 with replacement,
/// and passes the characters between runs through as they are. A run is never decoded together with
/// the literal text after it, so an escaped lead byte cannot merge with it into another character.
fn unquote(text: &str) -> String {
    let bytes = text.as_bytes();
    let hex = |at: usize| {
        bytes
            .get(at)
            .and_then(|&byte| char::from(byte).to_digit(16))
    };
    let escape = |at: usize| match (bytes.get(at), hex(at + 1), hex(at + 2)) {
        (Some(b'%'), Some(high), Some(low)) => {
            Some(u8::try_from(high * 16 + low).unwrap_or_default())
        }
        _ => None,
    };
    let mut decoded = String::with_capacity(text.len());
    let mut index = 0;
    while index < bytes.len() {
        if let Some(first) = escape(index) {
            let mut run = vec![first];
            index += 3;
            while let Some(byte) = escape(index) {
                run.push(byte);
                index += 3;
            }
            decoded.push_str(&String::from_utf8_lossy(&run));
        } else {
            let character = text[index..].chars().next().unwrap_or_default();
            decoded.push(character);
            index += character.len_utf8().max(1);
        }
    }
    decoded
}

/// Whether a relative link leads nowhere. External and anchor-only links are never broken.
fn broken(target: &str, directory: &Path, root: &Path) -> Result<bool, String> {
    if target.is_empty()
        || target.starts_with('#')
        || target.starts_with("//")
        || SCHEME.is_match(target)
    {
        return Ok(false);
    }
    let path = target.split('#').next().unwrap_or_default();
    let path = path.split('?').next().unwrap_or_default();
    if path.is_empty() {
        return Ok(false);
    }
    let decoded = unquote(path);
    // Python: `doc_root / decoded.lstrip("/")` rebases an absolute decoded path under the root.
    let mut candidate = if decoded.starts_with('/') {
        join(root, decoded.trim_start_matches('/').as_bytes())
    } else {
        join(directory, decoded.as_bytes())
    };
    // A trailing slash asks for a folder: kept for the look, a file behind it is nowhere (ENOTDIR,
    // which `exists` treats as absence), not the file itself and not a fatal error.
    if decoded.ends_with('/')
        && candidate.as_os_str().as_bytes().last() != Some(&b'/')
    {
        let mut bytes = candidate.as_os_str().as_bytes().to_vec();
        bytes.push(b'/');
        candidate = PathBuf::from(OsString::from_vec(bytes));
    }
    Ok(exists(&candidate)?.is_none())
}

#[derive(Default)]
struct Document {
    bytes: u64,
    sha256: String,
    headings: Vec<String>,
    links: Vec<(String, bool)>,
}

#[derive(Default)]
struct Inventory {
    /// Each path as code points, so that the order is Python's, with what was read.
    documents: Vec<(Vec<u32>, Document)>,
    unreadable: usize,
    broken: usize,
}

impl Inventory {
    fn of(roots: &[PathBuf]) -> Result<Self, String> {
        for root in roots {
            if exists(root)?.is_none() {
                let shown = args::printable(root.as_os_str().as_bytes());
                return Err(format!("root does not exist: {shown}"));
            }
        }
        let mut inventory = Self::default();
        let mut seen = HashSet::new();
        for root in roots {
            let is_directory = exists(root)?.is_some_and(|found| found.is_dir());
            let top = if is_directory {
                root.clone()
            } else {
                parent(root)
            };
            for path in documents_below(root)? {
                // A loop of links has no resolved form, so it stands for itself.
                if !seen.insert(files::resolve(&path).unwrap_or_else(|_| path.clone())) {
                    continue;
                }
                let document = inventory.read(&path, &top)?;
                let key = pytext::decode(path.as_os_str().as_bytes());
                inventory.documents.push((key, document));
            }
        }
        inventory.documents.sort_by(|a, b| a.0.cmp(&b.0));
        Ok(inventory)
    }

    fn read(&mut self, path: &Path, top: &Path) -> Result<Document, String> {
        let mut document = Document::default();
        // A pipe or a device is not opened: the script would wait on it for ever.
        let special = fs::metadata(path).is_ok_and(|data| !data.is_file());
        let data = if special { None } else { fs::read(path).ok() };
        let Some(data) = data else {
            // Python's entry defaults: bytes 0 and an empty sha256 when the read itself fails;
            // a decode failure below keeps the raw-bytes digest it already recorded.
            self.unreadable += 1;
            return Ok(document);
        };
        document.bytes = data.len() as u64;
        document.sha256 = format!("{:x}", Sha256::digest(&data));
        let Ok(text) = std::str::from_utf8(&data) else {
            self.unreadable += 1;
            return Ok(document);
        };
        let lines = lines(text);
        document.headings = headings(&lines);
        let directory = parent(path);
        for target in links(&lines) {
            let leads_nowhere = broken(&target, &directory, top)?;
            self.broken += usize::from(leads_nowhere);
            document.links.push((target, leads_nowhere));
        }
        Ok(document)
    }

    fn into_value(self) -> Value {
        let count = |of: fn(&Document) -> usize| -> usize {
            self.documents
                .iter()
                .map(|(_, document)| of(document))
                .sum()
        };
        let counts = Value::object([
            ("broken_links", Value::count(self.broken)),
            ("documents", Value::count(self.documents.len())),
            ("headings", Value::count(count(|d| d.headings.len()))),
            ("links", Value::count(count(|d| d.links.len()))),
            (
                "total_bytes",
                Value::Int(self.documents.iter().map(|(_, d)| d.bytes).sum()),
            ),
            ("unreadable", Value::count(self.unreadable)),
        ]);
        let documents = self.documents.into_iter().map(|(path, document)| {
            let headings = document.headings.iter().map(|text| Value::text(text));
            let links = document.links.iter().map(|(target, broken)| {
                Value::object([
                    ("broken", Value::Bool(*broken)),
                    ("target", Value::text(target)),
                ])
            });
            Value::object([
                ("bytes", Value::Int(document.bytes)),
                ("headings", Value::Array(headings.collect())),
                ("links", Value::Array(links.collect())),
                ("path", Value::Str(path)),
                ("sha256", Value::text(&document.sha256)),
            ])
        });
        Value::object([
            ("counts", counts),
            ("documents", Value::Array(documents.collect())),
        ])
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn paths_as_pathlib_writes_them() {
        for (given, written) in [
            ("", "."),
            ("./a/./b//", "a/b"),
            ("a/../b", "a/../b"),
            ("//a", "//a"),
            ("///a/", "/a"),
            ("/", "/"),
        ] {
            assert_eq!(pure(given.as_bytes()), Path::new(written), "{given:?}");
        }
        for (path, above) in [("a", "."), ("a/b", "a"), ("/a", "/"), ("/", "/")] {
            assert_eq!(parent(Path::new(path)), Path::new(above), "{path:?}");
        }
    }

    #[test]
    fn percent_runs_as_urllib_reads_them() {
        assert_eq!(unquote("a%20b%zz%"), "a b%zz%");
        assert_eq!(unquote("%C3%A9é%C3é%A9"), "éé\u{fffd}é\u{fffd}");
        assert_eq!(unquote("%C3é"), "\u{fffd}é");
        assert_eq!(unquote("%E2%82é"), "\u{fffd}é");
        assert_eq!(unquote("é%C3%A9"), "éé");
        assert_eq!(unquote("%E2%82%ACé"), "€é");
        assert_eq!(unquote("%C3%A9%C3"), "é\u{fffd}");
    }

    #[test]
    fn a_file_behind_a_trailing_slash_is_broken_not_fatal() {
        let made = std::env::temp_dir().join(format!("gsd-links-{}", std::process::id()));
        let docs = made.join("docs");
        fs::create_dir_all(docs.join("sub")).unwrap();
        fs::write(docs.join("other.md"), b"").unwrap();
        for (target, expected) in [
            ("other.md", false),
            ("other.md/", true),
            ("sub/", false),
            ("gone.md/", true),
            ("gone.md", true),
        ] {
            assert_eq!(broken(target, &docs, &docs), Ok(expected), "{target}");
        }
        fs::remove_dir_all(&made).unwrap();
    }

    #[test]
    fn lines_and_headings() {
        let text = "# One #\r\nTwo\x0c===\u{2028}1. no\n---\n##\x1fThree  ";
        assert_eq!(headings(&lines(text)), ["One", "Two", "Three"]);
    }
}
