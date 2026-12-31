//! `merge-conflict-scan`: the port of `omp-plugin/scripts/merge_conflict_scan.py`. It lists the
//! unmerged paths of a `git status --porcelain` text, captured or live, and every conflict marker in
//! the working tree. It writes nothing.

use std::collections::{BTreeMap, BTreeSet};
use std::ffi::OsStr;
use std::fs;
use std::io::{self, Read};
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::process::{Command, ExitCode, Output, Stdio};
use std::sync::mpsc;
use std::thread;
use std::time::{Duration, Instant};

use crate::argparse::{Argument, Parser, Stop};
use crate::args;
use crate::files;
use crate::pyjson::{self, Loaded, Value};
use crate::pyread;
use crate::pytext;

const COMMAND: &str = "gsd merge-conflict-scan";

const HELP: &str = "usage: gsd merge-conflict-scan [-h] [--root ROOT] [--porcelain-file FILE]

Read-only scan: unmerged paths (porcelain fixture or live git) and conflict
markers in the working tree, as JSON.

  --root ROOT            working tree to scan (default: current directory)
  --porcelain-file FILE  captured git status --porcelain; git is then not run

Exit codes: 0 = none found, 1 = unmerged paths or markers, 2 = usage error,
malformed porcelain text, or git unavailable.";

static PARSER: Parser = Parser {
    abbreviates: false,
    arguments: &[
        Argument::option("--root"),
        Argument::option("--porcelain-file"),
        Argument::flag("--self-test"),
    ],
    exclusive: &[],
    one_required: false,
    commands: &[],
};

const GIT_TIMEOUT: Duration = Duration::from_secs(30);
const MARKER: &str = "<<<<<<<";

/// A string as Python holds it: a name or git's output can hold bytes that aren't UTF-8.
type Text = Vec<u32>;

/// How a scan fails, with what it says.
enum Failed {
    /// Exit 2, with the message as JSON.
    Refused(Text),
    /// Exit 1, where the script ends in a traceback.
    Broken(String),
}

struct Report {
    unmerged: Vec<String>,
    /// The file and the line, sorted.
    markers: Vec<(String, usize)>,
    scanned: usize,
    live_leg: &'static str,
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
    // As the script reads them, an empty value is no value.
    let value = |name| given.last(name).filter(|value| !value.is_empty());
    match scan(value("--root"), value("--porcelain-file")) {
        Ok(report) => {
            let clean = report.unmerged.is_empty() && report.markers.is_empty();
            let printed = args::print(&pyjson::dumps(&shown(report)));
            if clean {
                printed
            } else {
                ExitCode::from(args::FAILED)
            }
        }
        Err(Failed::Refused(message)) => {
            let error = BTreeMap::from([(points("error"), Loaded::Str(message))]);
            args::warn(&pyjson::dumps_line(&Loaded::Object(error)));
            ExitCode::from(args::USAGE)
        }
        Err(Failed::Broken(why)) => {
            args::warn(&format!("{COMMAND}: error: {why}"));
            ExitCode::from(args::FAILED)
        }
    }
}

fn points(text: &str) -> Text {
    text.chars().map(u32::from).collect()
}

fn said(start: &str, rest: &[u32]) -> Text {
    let mut message = points(start);
    message.extend_from_slice(rest);
    message
}

fn broken(path: &Path, error: &dyn std::fmt::Display) -> Failed {
    let shown = args::printable(path.as_os_str().as_bytes());
    Failed::Broken(format!("cannot read {shown}: {error}"))
}

fn scan(root: Option<&[u8]>, porcelain: Option<&[u8]>) -> Result<Report, Failed> {
    let folder = files::pure(root.unwrap_or(b"."));
    // The default folder is taken as it is.
    if root.is_some()
        && !files::is_dir(&folder).map_err(|path| broken(&path, &"cannot look at it"))?
    {
        let mut message = said("root '", &pytext::decode(folder.as_os_str().as_bytes()));
        message.extend(points("' does not exist or is not a directory"));
        return Err(Failed::Refused(message));
    }
    let (text, live_leg) = match porcelain {
        Some(file) => {
            let read = pyread::read_text(&files::pure(file))
                .map_err(|why| Failed::Refused(said("cannot read porcelain file: ", &why)))?;
            (points(&read), "fixture")
        }
        None => {
            let read = live_porcelain(&folder)
                .map_err(|why| Failed::Refused(said("live git leg unavailable: ", &why)))?;
            (read, "ok")
        }
    };
    let unmerged = unmerged(&text)
        .map_err(|why| Failed::Refused(said("malformed porcelain input: ", &why)))?;
    let (markers, scanned) = markers(&folder)?;
    Ok(Report {
        unmerged,
        markers,
        scanned,
        live_leg,
    })
}

fn shown(report: Report) -> Value {
    let counts = Value::object([
        ("conflict_markers", Value::count(report.markers.len())),
        ("files_scanned", Value::count(report.scanned)),
        ("live_leg", Value::text(report.live_leg)),
        ("unmerged", Value::count(report.unmerged.len())),
    ]);
    let markers = report
        .markers
        .into_iter()
        .map(|(path, line)| {
            Value::object([("line", Value::count(line)), ("path", Value::text(&path))])
        })
        .collect();
    let unmerged = report.unmerged.iter().map(|path| Value::text(path));
    Value::object([
        ("conflict_markers", Value::Array(markers)),
        ("counts", counts),
        ("unmerged", Value::Array(unmerged.collect())),
    ])
}

/// `git status --porcelain -z` of the folder, or why it can't be had.
fn live_porcelain(root: &Path) -> Result<Text, Text> {
    let mut command = Command::new("git");
    command
        .arg("-C")
        .arg(root)
        .args(["status", "--porcelain", "-z"])
        .env("GIT_TERMINAL_PROMPT", "0")
        .env("LC_ALL", "C");
    let output = match capture(&mut command, GIT_TIMEOUT) {
        Ok(Some(output)) => output,
        Ok(None) => return Err(timed_out(root)),
        Err(error) => return Err(pyread::os_error(&error, Path::new("git"))),
    };
    if output.status.success() {
        return Ok(pytext::decode(&output.stdout));
    }
    let told = if output.stderr.is_empty() {
        &output.stdout
    } else {
        &output.stderr
    };
    let told = String::from_utf8_lossy(told);
    let last = pytext::lines(pytext::strip(&told)).pop();
    Err(points(last.unwrap_or("git failed")))
}

/// What `subprocess.TimeoutExpired` says about the git command.
fn timed_out(root: &Path) -> Text {
    let mut message = points("Command '['git', '-C', ");
    pyread::quote(&pytext::decode(root.as_os_str().as_bytes()), &mut message);
    message.extend(points(
        ", 'status', '--porcelain', '-z']' timed out after 30 seconds",
    ));
    message
}

/// Runs the command to its end, or kills it and gives nothing when `limit` passes first. As
/// `subprocess.run`, it waits for both pipes to close, not only for the process to end.
fn capture(command: &mut Command, limit: Duration) -> io::Result<Option<Output>> {
    let deadline = Instant::now() + limit;
    let mut child = command
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()?;
    let stdout = drain(child.stdout.take())?;
    let stderr = drain(child.stderr.take())?;
    let left = || deadline.saturating_duration_since(Instant::now());
    if let (Ok(stdout), Ok(stderr)) = (stdout.recv_timeout(left()), stderr.recv_timeout(left())) {
        loop {
            if let Some(status) = child.try_wait()? {
                return Ok(Some(Output {
                    status,
                    stdout: stdout?,
                    stderr: stderr?,
                }));
            }
            if left().is_zero() {
                break;
            }
            thread::sleep(Duration::from_millis(1));
        }
    }
    child.kill()?;
    child.wait()?;
    Ok(None)
}

/// Reads a pipe to its end on a thread of its own.
fn drain(
    pipe: Option<impl Read + Send + 'static>,
) -> io::Result<mpsc::Receiver<io::Result<Vec<u8>>>> {
    let (send, receive) = mpsc::channel();
    thread::Builder::new().spawn(move || {
        let mut data = Vec::new();
        let read = pipe.map_or(Ok(0), |mut pipe| pipe.read_to_end(&mut data));
        // Nothing is waiting any more once the command has run out of time.
        let _ = send.send(read.map(|_| data));
    })?;
    Ok(receive)
}

/// The unmerged paths of porcelain v1 text, sorted. Text with a NUL is `--porcelain -z` output.
fn unmerged(text: &[u32]) -> Result<Vec<String>, Text> {
    let nul = text.contains(&0);
    let mut fields = if nul {
        text.split(|&point| point == 0).collect()
    } else {
        lines(text)
    }
    .into_iter();
    let letter = |letter: u8| u32::from(letter);
    let mut paths = BTreeSet::new();
    while let Some(line) = fields.next() {
        if pytext::strip_points(line).is_empty() {
            continue;
        }
        // Two letters, a space and at least one more.
        let Some((&[x, y, space], rest @ [_, ..])) = line.split_first_chunk() else {
            return Err(malformed(line));
        };
        if space != letter(b' ') {
            return Err(malformed(line));
        }
        let renamed = |code: u32| code == letter(b'R') || code == letter(b'C');
        // A rename or copy is followed by its original path.
        if nul && (renamed(x) || renamed(y)) {
            fields.next();
        }
        let both = x == y && (x == letter(b'D') || x == letter(b'A'));
        if !both && x != letter(b'U') && y != letter(b'U') {
            continue;
        }
        let mut path = rest;
        if !nul {
            path = unquote(path);
            let arrow = (*b" -> ").map(letter);
            if let Some(at) = path.windows(arrow.len()).rposition(|part| part == arrow)
                && renamed(x)
            {
                path = unquote(&path[at + arrow.len()..]);
            }
        }
        if !path.is_empty() {
            paths.insert(path.to_vec());
        }
    }
    // Told apart before they are written, so that different byte names stay different.
    let mut shown: Vec<String> = paths.iter().map(|path| printable(path)).collect();
    shown.sort();
    Ok(shown)
}

fn malformed(line: &[u32]) -> Text {
    let mut message = points("malformed porcelain line: ");
    pyread::quote(line, &mut message);
    message
}

fn unquote(raw: &[u32]) -> &[u32] {
    let path = pytext::strip_points(raw);
    let quote = u32::from('"');
    match path {
        [first, inside @ .., last] if *first == quote && *last == quote => inside,
        _ => path,
    }
}

/// `str.splitlines()` of code points.
fn lines(text: &[u32]) -> Vec<&[u32]> {
    let breaks = |point: &u32| {
        matches!(
            point,
            0x0A..=0x0D | 0x1C..=0x1E | 0x85 | 0x2028 | 0x2029
        )
    };
    let mut lines = Vec::new();
    let mut rest = text;
    while let Some(at) = rest.iter().position(breaks) {
        lines.push(&rest[..at]);
        let pair = rest[at..].starts_with(&[0x0D, 0x0A]);
        rest = &rest[at + if pair { 2 } else { 1 }..];
    }
    if !rest.is_empty() {
        lines.push(rest);
    }
    lines
}

/// A git or file system path for output: a byte that isn't UTF-8 as `\xNN`.
fn printable(path: &[u32]) -> String {
    let bytes = pytext::encode(path).unwrap_or_default();
    let mut shown = String::new();
    for chunk in bytes.utf8_chunks() {
        shown.push_str(chunk.valid());
        for byte in chunk.invalid() {
            shown.push_str(&format!("\\x{byte:02x}"));
        }
    }
    shown
}

/// Every conflict marker below `root`, sorted, and how many files were read. `.git` folders and
/// symbolic links aren't gone into, a folder that can't be listed is passed over, and so is a file
/// that can't be read.
fn markers(root: &Path) -> Result<(Vec<(String, usize)>, usize), Failed> {
    let mut found = Vec::new();
    let mut scanned = 0;
    let mut pending = vec![PathBuf::new()];
    while let Some(relative) = pending.pop() {
        let folder = files::join(root, relative.as_os_str().as_bytes());
        // A listing that fails part way drops the whole folder, as `os.walk` does.
        let Ok(entries) = fs::read_dir(&folder).and_then(Iterator::collect::<io::Result<Vec<_>>>)
        else {
            continue;
        };
        for entry in entries {
            let name = entry.file_name();
            let path = files::join(&folder, name.as_bytes());
            let inside = relative.join(&name);
            let is_folder = entry.file_type().is_ok_and(|kind| {
                kind.is_dir() || (kind.is_symlink() && path.metadata().is_ok_and(|to| to.is_dir()))
            });
            if is_folder && name == OsStr::new(".git") {
                continue;
            }
            let Some(entry) = entry_at(&path)? else {
                continue;
            };
            if is_folder {
                if !entry.is_symlink() {
                    pending.push(inside);
                }
                continue;
            }
            if !entry.is_file() {
                continue;
            }
            let Ok(data) = fs::read(&path) else {
                continue;
            };
            scanned += 1;
            if data.contains(&0) {
                continue;
            }
            let shown = printable(&pytext::decode(inside.as_os_str().as_bytes()));
            found.extend(marked(&data).into_iter().map(|line| (shown.clone(), line)));
        }
    }
    found.sort();
    Ok((found, scanned))
}

/// The entry itself, not what a link leads to. Where `pathlib` raises instead of saying no, the scan
/// fails.
fn entry_at(path: &Path) -> Result<Option<fs::FileType>, Failed> {
    match fs::symlink_metadata(path) {
        Ok(found) => Ok(Some(found.file_type())),
        Err(error)
            if matches!(
                error.kind(),
                io::ErrorKind::NotFound | io::ErrorKind::NotADirectory
            ) =>
        {
            Ok(None)
        }
        Err(error) => Err(broken(path, &error)),
    }
}

/// The numbers of the lines that open a conflict: seven `<` and then a space or nothing. The bytes
/// that aren't UTF-8 are left out first.
fn marked(data: &[u8]) -> Vec<usize> {
    let text: String = data.utf8_chunks().map(|chunk| chunk.valid()).collect();
    pytext::lines(&text)
        .iter()
        .enumerate()
        .filter(|(_, line)| {
            line.strip_prefix(MARKER)
                .is_some_and(|rest| rest.chars().next().is_none_or(pytext::is_space))
        })
        .map(|(index, _)| index + 1)
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn read(text: &str) -> Result<Vec<String>, String> {
        unmerged(&points(text)).map_err(|why| why.into_iter().filter_map(char::from_u32).collect())
    }

    #[test]
    fn unmerged_paths_as_the_script_reads_them() {
        assert_eq!(
            read("UU b\n M c\nAA \"a b\"\nDD a\nRU old -> new\nUU a\n"),
            Ok(vec![
                "a".to_owned(),
                "a b".to_owned(),
                "b".to_owned(),
                "new".to_owned()
            ])
        );
        // With `-z` the original path of a rename follows it and isn't a record.
        assert_eq!(read("R  new\0x\0DU gone\0"), Ok(vec!["gone".to_owned()]));
        assert_eq!(read("x\n"), Err("malformed porcelain line: 'x'".to_owned()));
        assert_eq!(
            read("UU \n"),
            Err("malformed porcelain line: 'UU '".to_owned())
        );
    }

    #[test]
    fn a_byte_that_is_not_utf8_is_written_as_an_escape() {
        assert_eq!(printable(&pytext::decode(b"a\xff\xc3\xa9")), "a\\xff\u{e9}");
    }

    #[test]
    fn markers_as_the_pattern_matches_them() {
        assert_eq!(
            marked(b"<<<<<<<\n<<<<<<< HEAD\r\n<<<<<<<<\n <<<<<<< x\n<<<\xff<<<<\tx\n<<<<<<<x"),
            [1, 2, 5]
        );
    }

    #[test]
    fn a_command_that_outlasts_its_limit_is_killed() {
        let slow = capture(Command::new("sleep").arg("5"), Duration::from_millis(50));
        assert!(matches!(slow, Ok(None)));
        let quick = capture(Command::new("echo").arg("a"), Duration::from_secs(30));
        assert_eq!(
            quick.ok().flatten().map(|output| output.stdout),
            Some(b"a\n".to_vec())
        );
    }
}
