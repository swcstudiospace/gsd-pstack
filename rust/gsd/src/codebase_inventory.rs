//! `codebase-inventory`: the port of `omp-plugin/scripts/codebase_inventory.py`. It lists the files below
//! a directory with their sizes, and the links and checkouts it doesn't go into. It reads no file.

use std::collections::BTreeMap;
use std::ffi::{OsStr, OsString};
use std::fs;
use std::io;
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use gsd_run::pyfmt;

use crate::args;
use crate::files;
use crate::pyjson::{self, Value};
use crate::pytext;

const COMMAND: &str = "gsd codebase-inventory";

const SPEC: args::Spec = args::Spec {
    values: &["--root"],
    flags: &[],
    python_only: &["--self-test"],
    operand: None,
};

const HELP: &str = "usage: gsd codebase-inventory [-h] [--root DIR]

Read-only codebase inventory for a directory tree; prints sorted JSON {files, by_ext, totals, submodules,
symlinks, findings} to stdout.

  --root DIR  directory tree to inventory (required)

Exit codes: 0 = no findings, 1 = findings listed, 2 = usage error.";

pub fn run(arguments: &[&[u8]]) -> ExitCode {
    let given = match args::parse(arguments, &SPEC) {
        Ok(args::Parsed::Help) => return args::help(HELP),
        Ok(args::Parsed::Values(given)) => given,
        Err((message, argument)) => return args::usage_error(COMMAND, message, argument),
    };
    let root = given.last().map_or(&b""[..], |&(_, value)| value);
    if root.is_empty() {
        args::warn(&format!("{COMMAND}: error: --root is required"));
        return ExitCode::from(args::USAGE);
    }
    let path = Path::new(OsStr::from_bytes(root));
    let inventory = match files::is_dir(path) {
        Ok(true) => files::resolve(path).and_then(|root| Inventory::of(&root)),
        Ok(false) => {
            args::warn(&format!(
                "{COMMAND}: error: not a directory: {}",
                args::printable(root)
            ));
            return ExitCode::from(args::USAGE);
        }
        Err(path) => Err(path),
    };
    match inventory {
        Ok(inventory) => {
            let found = !inventory.findings.is_empty();
            let printed = args::print(&pyjson::dumps(&inventory.into_value()));
            if printed == ExitCode::SUCCESS && found {
                ExitCode::from(args::FAILED)
            } else {
                printed
            }
        }
        Err(path) => {
            let path = args::printable(path.as_os_str().as_bytes());
            args::warn(&format!("{COMMAND}: error: cannot read {path}"));
            ExitCode::from(args::FAILED)
        }
    }
}

/// A name or path as Python holds it, which also orders it as Python does.
type Text = Vec<u32>;

struct Record {
    path: Text,
    ext: Text,
    bytes: u64,
}

#[derive(Default)]
struct Inventory {
    files: Vec<Record>,
    submodules: Vec<Text>,
    symlinks: Vec<Text>,
    /// `(code, path, detail)`, the order they are reported in.
    findings: Vec<(&'static str, Text, Text)>,
}

/// One entry of a directory: its name, and its type if the listing gave one.
struct Entry {
    name: OsString,
    kind: Option<fs::FileType>,
}

impl Inventory {
    /// Walks `root`, which is resolved. A directory that can't be listed is a finding. A path that the
    /// Python script would fail on is returned as the error.
    fn of(root: &Path) -> Result<Self, PathBuf> {
        let mut found = Self::default();
        let mut pending = vec![(root.to_path_buf(), Vec::new())];
        while let Some((directory, relative)) = pending.pop() {
            let entries = match list(&directory) {
                Ok(entries) => entries,
                Err(error) => {
                    let path = if relative.is_empty() {
                        b".".as_slice()
                    } else {
                        &relative
                    };
                    found.finding("unreadable_dir", path, os_error(&error, &directory));
                    continue;
                }
            };
            let mut below = Vec::new();
            for entry in entries {
                let mut path = relative.clone();
                if !path.is_empty() {
                    path.push(b'/');
                }
                path.extend_from_slice(entry.name.as_bytes());
                let full = directory.join(&entry.name);
                let is = |test: fn(&fs::FileType) -> bool| entry.kind.as_ref().is_some_and(test);
                if entry.name == ".git" && is(fs::FileType::is_dir) {
                    continue;
                }
                if is(fs::FileType::is_symlink) {
                    found.link(root, &directory, &full, &entry.name, &path);
                } else if is(fs::FileType::is_dir) {
                    if files::is_file(&full.join(".git"))? {
                        found.submodules.push(pytext::decode(&path));
                    } else {
                        below.push((full, path));
                    }
                } else if is(fs::FileType::is_file) {
                    match fs::symlink_metadata(&full) {
                        Ok(data) => found.file(&entry.name, &path, data.len()),
                        Err(error) => {
                            found.finding("unreadable_file", &path, os_error(&error, &full));
                        }
                    }
                } else {
                    found.finding(
                        "unsupported_file_type",
                        &path,
                        pytext::decode(b"not a regular file or directory"),
                    );
                }
            }
            // Popped from the end, so reversed to visit the directories in order.
            pending.extend(below.into_iter().rev());
        }
        Ok(found)
    }

    fn link(&mut self, root: &Path, directory: &Path, link: &Path, name: &OsStr, path: &[u8]) {
        const UNRESOLVED: &[u8] = b"cannot resolve symlink: ";
        let resolved = match files::resolve(link) {
            Ok(resolved) => resolved,
            Err(looping) => {
                let mut detail = pytext::decode(UNRESOLVED);
                detail.extend(pytext::decode(b"Symlink loop from "));
                detail.extend(repr(&looping));
                return self.finding("symlink_loop", path, detail);
            }
        };
        if !resolved.starts_with(root) {
            let detail = quoting("resolves to '", &resolved, "' outside the root");
            return self.finding("symlink_escaping_root", path, detail);
        }
        match fs::metadata(link) {
            Ok(data) if data.is_dir() => {
                if directory.starts_with(&resolved) {
                    let detail = quoting("resolves to ancestor '", &resolved, "'");
                    self.finding("symlink_loop", path, detail);
                } else {
                    self.symlinks.push(pytext::decode(path));
                }
            }
            Ok(data) if data.is_file() => self.file(name, path, data.len()),
            Err(error) if error.kind() != io::ErrorKind::NotFound => {
                let mut detail = pytext::decode(UNRESOLVED);
                detail.extend(os_error(&error, link));
                self.finding("symlink_loop", path, detail);
            }
            _ => self.finding(
                "broken_symlink",
                path,
                pytext::decode(b"symlink target does not exist"),
            ),
        }
    }

    fn file(&mut self, name: &OsStr, path: &[u8], bytes: u64) {
        self.files.push(Record {
            path: pytext::decode(path),
            ext: extension(name.as_bytes()),
            bytes,
        });
    }

    fn finding(&mut self, code: &'static str, path: &[u8], detail: Text) {
        self.findings.push((code, pytext::decode(path), detail));
    }

    fn into_value(mut self) -> Value {
        self.files.sort_by(|a, b| a.path.cmp(&b.path));
        self.findings.sort();
        self.submodules.sort();
        self.symlinks.sort();
        let mut by_ext: BTreeMap<Text, (u64, u64)> = BTreeMap::new();
        for record in &self.files {
            let (bytes, files) = by_ext.entry(record.ext.clone()).or_default();
            *bytes += record.bytes;
            *files += 1;
        }
        let total: u64 = self.files.iter().map(|record| record.bytes).sum();
        let sizes = |bytes, files| {
            Value::object([("bytes", Value::Int(bytes)), ("files", Value::Int(files))])
        };
        let totals = sizes(total, self.files.len() as u64);
        let by_ext = by_ext
            .into_iter()
            .map(|(ext, (bytes, files))| (ext, sizes(bytes, files)))
            .collect();
        let files = self.files.into_iter().map(|record| {
            Value::object([
                ("bytes", Value::Int(record.bytes)),
                ("ext", Value::Str(record.ext)),
                ("path", Value::Str(record.path)),
            ])
        });
        let findings = self.findings.into_iter().map(|(code, path, detail)| {
            Value::object([
                ("code", Value::text(code)),
                ("detail", Value::Str(detail)),
                ("path", Value::Str(path)),
            ])
        });
        let strings = |list: Vec<Text>| Value::Array(list.into_iter().map(Value::Str).collect());
        Value::object([
            ("by_ext", Value::Object(by_ext)),
            ("files", Value::Array(files.collect())),
            ("findings", Value::Array(findings.collect())),
            ("submodules", strings(self.submodules)),
            ("symlinks", strings(self.symlinks)),
            ("totals", totals),
        ])
    }
}

/// The entries of a directory, sorted by name as Python sorts them.
fn list(directory: &Path) -> io::Result<Vec<Entry>> {
    let mut entries = Vec::new();
    for entry in fs::read_dir(directory)? {
        let entry = entry?;
        entries.push(Entry {
            name: entry.file_name(),
            kind: entry.file_type().ok(),
        });
    }
    entries.sort_by_cached_key(|entry| pytext::decode(entry.name.as_bytes()));
    Ok(entries)
}

/// `Path(name).suffix.lower()`, as Python 3.11 to 3.13 read a suffix: from the last dot, if something
/// comes before it and after it.
pub(crate) fn extension(name: &[u8]) -> Text {
    let suffix = match name.iter().rposition(|&byte| byte == b'.') {
        Some(dot) if dot > 0 && dot + 1 < name.len() => &name[dot..],
        _ => return Vec::new(),
    };
    let mut lowered = Vec::new();
    for chunk in suffix.utf8_chunks() {
        lowered.extend(chunk.valid().to_lowercase().chars().map(u32::from));
        lowered.extend(pytext::decode(chunk.invalid()));
    }
    lowered
}

/// `repr()` of the path as the string Python holds for it.
fn repr(path: &Path) -> Text {
    pytext::decode(pyfmt::repr_bytes(path.as_os_str().as_bytes()).as_bytes())
}

/// The path between two pieces of text, as an f-string writes it.
fn quoting(before: &str, path: &Path, after: &str) -> Text {
    let mut bytes = OsString::from(before).into_vec();
    bytes.extend_from_slice(path.as_os_str().as_bytes());
    bytes.extend_from_slice(after.as_bytes());
    pytext::decode(&bytes)
}

/// `str()` of the `OSError` that Python raises for this failure on this path.
fn os_error(error: &io::Error, path: &Path) -> Text {
    let number = error.raw_os_error().unwrap_or(0);
    let message = error.to_string();
    let reason = message
        .strip_suffix(&format!(" (os error {number})"))
        .unwrap_or(&message);
    let mut text = pytext::decode(format!("[Errno {number}] {reason}: ").as_bytes());
    text.extend(repr(path));
    text
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn suffixes_as_pathlib_gives_them() {
        let text = |name: &str| pytext::decode(name.as_bytes());
        for (name, suffix) in [
            ("a.py", ".py"),
            ("x.", ""),
            ("a..b", ".b"),
            ("..a", ".a"),
            ("...", ""),
            (".gitignore", ""),
            ("a.tar.GZ", ".gz"),
            ("a.\u{130}", ".i\u{307}"),
        ] {
            assert_eq!(extension(name.as_bytes()), text(suffix), "{name:?}");
        }
        assert_eq!(extension(b"a.B\xff"), [0x2e, 0x62, 0xdcff]);
    }
}
