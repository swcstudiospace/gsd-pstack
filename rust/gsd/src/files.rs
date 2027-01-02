//! Paths as Python's `pathlib` treats them.

use std::collections::HashMap;
use std::ffi::OsString;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Write};
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::os::unix::fs::{OpenOptionsExt, PermissionsExt};
use std::path::{Path, PathBuf};

use crate::pytext;

/// A path as `pathlib` writes it: without empty and `.` parts, and `.` for nothing at all. Exactly two
/// leading slashes are kept.
pub(crate) fn pure(path: &[u8]) -> PathBuf {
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

/// The `omp-plugin` directory of the checkout whose `rust/target/` the binary sits under. No other
/// place is searched, so a plugin planted above a copied binary is never picked up.
pub(crate) fn plugin_dir() -> Option<PathBuf> {
    let binary = std::env::current_exe().ok()?;
    let target = binary
        .ancestors()
        .find(|dir| dir.ends_with("rust/target"))?;
    Some(target.ancestors().nth(2)?.join("omp-plugin"))
}

/// `Path.mkdir(parents=True, exist_ok=True)`, with the folder that Python's error would name.
pub(crate) fn make_dirs(path: &Path) -> Result<(), (PathBuf, io::Error)> {
    let failed = |error| (path.to_path_buf(), error);
    match fs::create_dir(path) {
        Ok(()) => Ok(()),
        Err(error) if error.kind() == io::ErrorKind::NotFound => {
            let above = parent(path);
            if above == path {
                return Err(failed(error));
            }
            make_dirs(&above)?;
            match fs::create_dir(path) {
                Err(error) if !path.is_dir() => Err(failed(error)),
                _ => Ok(()),
            }
        }
        Err(_) if path.is_dir() => Ok(()),
        Err(error) => Err(failed(error)),
    }
}

#[cfg(target_arch = "aarch64")]
pub(crate) const NO_FOLLOW: i32 = 0o100_000;
#[cfg(not(target_arch = "aarch64"))]
pub(crate) const NO_FOLLOW: i32 = 0o400_000;

/// `fsio.locked`: an exclusive `flock` on the file, for as long as what is returned is open. With an
/// error comes the path that Python's would name.
pub(crate) fn locked(path: &Path) -> Result<File, (PathBuf, io::Error)> {
    locked_mode(path, true)
}

/// `fsio.locked` with Python's `blocking` choice: a non-blocking attempt that finds the lock
/// held fails with `WouldBlock`, where a blocking one waits.
pub(crate) fn locked_mode(path: &Path, blocking: bool) -> Result<File, (PathBuf, io::Error)> {
    make_dirs(&parent(path))?;
    let failed = |error| (path.to_path_buf(), error);
    let file = OpenOptions::new()
        .append(true)
        .create(true)
        .mode(0o666)
        .custom_flags(NO_FOLLOW)
        .open(path)
        .map_err(failed)?;
    if blocking {
        file.lock().map_err(failed)?;
    } else {
        file.try_lock().map_err(|error| match error {
            std::fs::TryLockError::WouldBlock => failed(io::Error::from(io::ErrorKind::WouldBlock)),
            std::fs::TryLockError::Error(error) => failed(error),
        })?;
    }
    Ok(file)
}

/// Replaces the file in one step, as `fsio.atomic_write` does: a temporary file beside it, then a
/// rename. Without a mode, the file keeps its own, and a new one is its owner's alone. A durable
/// write also syncs the directory.
pub(crate) fn atomic_write(
    path: &Path,
    data: &[u8],
    mode: Option<u32>,
    durable: bool,
) -> io::Result<()> {
    let directory = parent(path);
    fs::create_dir_all(&directory)?;
    let mode = match mode {
        Some(mode) => mode,
        // Never following a planted link to choose the mode of what replaces it.
        None => match fs::symlink_metadata(path) {
            Ok(found) if found.is_file() => found.permissions().mode() & 0o7777,
            Ok(_) => 0o600,
            Err(error) if error.kind() == io::ErrorKind::NotFound => 0o600,
            Err(error) => return Err(error),
        },
    };
    // A name that can't be guessed, and `create_new` fails on anything already there, links
    // included, so a planted link can't redirect the write.
    let mut random = [0; 8];
    File::open("/dev/urandom")?.read_exact(&mut random)?;
    let mut temporary = b".".to_vec();
    temporary.extend_from_slice(name(path));
    temporary.extend_from_slice(format!(".{:016x}.tmp", u64::from_ne_bytes(random)).as_bytes());
    let temporary = directory.join(OsString::from_vec(temporary));
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(mode)
        .open(&temporary)?;
    let written = file
        .write_all(data)
        .and_then(|()| file.set_permissions(fs::Permissions::from_mode(mode)))
        .and_then(|()| file.sync_all())
        .and_then(|()| fs::rename(&temporary, path));
    if written.is_err() {
        let _ = fs::remove_file(&temporary);
    }
    written?;
    if durable {
        // A file system that can't sync a directory says so, and nothing is lost by that.
        match File::open(&directory)?.sync_all() {
            Err(error) if !matches!(error.raw_os_error(), Some(CANT_SYNC | NOT_SUPPORTED)) => {
                return Err(error);
            }
            _ => {}
        }
    }
    Ok(())
}

pub(crate) fn join(directory: &Path, rest: &[u8]) -> PathBuf {
    let mut path = directory.as_os_str().as_bytes().to_vec();
    if rest.first() == Some(&b'/') {
        path.clear();
    } else if path.last() != Some(&b'/') {
        // Only `/` and `//` end in a slash. A second one would change what [`pure`] makes of them.
        path.push(b'/');
    }
    path.extend_from_slice(rest);
    pure(&path)
}

/// `Path.parent` of a path written by [`pure`].
pub(crate) fn parent(path: &Path) -> PathBuf {
    let bytes = path.as_os_str().as_bytes();
    match bytes.iter().rposition(|&byte| byte == b'/') {
        Some(at) if bytes[..at].iter().any(|&byte| byte != b'/') => pure(&bytes[..at]),
        Some(at) => pure(&bytes[..=at]),
        None => PathBuf::from("."),
    }
}

/// `Path.name` of a path written by [`pure`].
pub(crate) fn name(path: &Path) -> &[u8] {
    let bytes = path.as_os_str().as_bytes();
    if bytes == b"." {
        return b"";
    }
    bytes
        .rsplit(|&byte| byte == b'/')
        .next()
        .unwrap_or_default()
}

/// The names in a directory, each decoded and as it is, in the order of Python's strings.
pub(crate) fn sorted_names(directory: &Path) -> io::Result<Vec<(Vec<u32>, Vec<u8>)>> {
    let mut names = Vec::new();
    for entry in fs::read_dir(directory)? {
        let name = entry?.file_name().into_vec();
        names.push((pytext::decode(&name), name));
    }
    names.sort();
    Ok(names)
}

/// `posixpath.normpath`, of bytes or of the code points of a string.
pub(crate) fn normpath<T: Copy + PartialEq + From<u8>>(path: &[T]) -> Vec<T> {
    let (slash, dot) = (T::from(b'/'), T::from(b'.'));
    let is_up = |part: &[T]| part.len() == 2 && part.iter().all(|&c| c == dot);
    let slashes = path.iter().take_while(|&&c| c == slash).count();
    let initial = match slashes {
        0 => 0,
        2 => 2,
        _ => 1,
    };
    let mut parts: Vec<&[T]> = Vec::new();
    for part in path.split(|&c| c == slash) {
        if part.is_empty() || (part.len() == 1 && part[0] == dot) {
            continue;
        }
        let kept = !is_up(part)
            || (initial == 0 && parts.is_empty())
            || parts.last().is_some_and(|last| is_up(last));
        if kept {
            parts.push(part);
        } else {
            parts.pop();
        }
    }
    let mut normal = vec![slash; initial];
    for (index, part) in parts.into_iter().enumerate() {
        if index > 0 {
            normal.push(slash);
        }
        normal.extend_from_slice(part);
    }
    if normal.is_empty() {
        normal.push(dot);
    }
    normal
}

/// The absolute path with no `.`, `..` or symbolic link in it, as `Path.resolve` gives. What doesn't
/// exist is kept by name, so `missing/../found` is `found`, also where a link leads there. A path that
/// ends up in a loop of links is an error, as in Python up to 3.12.
pub fn resolve(path: &Path) -> Result<PathBuf, PathBuf> {
    let base = if path.is_absolute() {
        PathBuf::from("/")
    } else {
        std::env::current_dir().map_err(|_| path.to_path_buf())?
    };
    let resolved = follow(base, path);
    match fs::metadata(&resolved) {
        Err(error) if error.raw_os_error() == Some(LINK_LOOP) => Err(resolved),
        _ => Ok(resolved),
    }
}

enum Step {
    Part(Vec<u8>),
    /// Every part of this link's target has been walked.
    Expanded(PathBuf),
}

/// The parts of `path`, the first one last, so that a list of them is walked by popping it.
fn steps(path: &Path) -> impl Iterator<Item = Step> {
    path.as_os_str()
        .as_encoded_bytes()
        .rsplit(|&byte| byte == b'/')
        .map(|part| Step::Part(part.to_vec()))
}

/// Where Python 3.11 and 3.12 stop at a loop of links: the parts still to walk are kept by name, and
/// only `..` and `.` are taken out of them.
fn unresolved(mut path: PathBuf, left: Vec<Step>) -> PathBuf {
    // What is left of each link target being walked, the innermost first.
    let mut level = Vec::new();
    for step in left.into_iter().rev() {
        match step {
            Step::Part(part) => level.push(part),
            Step::Expanded(_) => join_left(&mut path, &std::mem::take(&mut level)),
        }
    }
    join_left(&mut path, &level);
    path
}

fn join_left(path: &mut PathBuf, parts: &[Vec<u8>]) {
    // Python joins what is left of a target as one string, which starts over at `/` where the part
    // just walked was followed by two slashes.
    if parts.len() > 1 && parts[0].is_empty() {
        *path = PathBuf::from("/");
    }
    for part in parts {
        match part.as_slice() {
            b"" | b"." => {}
            b".." => {
                path.pop();
            }
            _ => path.push(OsString::from_vec(part.clone())),
        }
    }
}

/// `path` as seen from the resolved folder `base`. It walks one part at a time and keeps its own list
/// of what is left, so a chain of links of any length resolves.
fn follow(base: PathBuf, path: &Path) -> PathBuf {
    let mut resolved = base;
    let mut left: Vec<Step> = steps(path).collect();
    // Each link met so far, with where it leads once that is known.
    let mut links: HashMap<PathBuf, Option<PathBuf>> = HashMap::new();
    while let Some(step) = left.pop() {
        let part = match step {
            Step::Expanded(link) => {
                links.insert(link, Some(resolved.clone()));
                continue;
            }
            Step::Part(part) => part,
        };
        match part.as_slice() {
            b"" | b"." => {}
            b".." => {
                resolved.pop();
            }
            _ => {
                let next = resolved.join(OsString::from_vec(part));
                // Only a link can be read: anything else, there or not, is kept by name.
                let Ok(target) = fs::read_link(&next) else {
                    resolved = next;
                    continue;
                };
                match links.get(&next) {
                    Some(Some(known)) => resolved = known.clone(),
                    Some(None) => return unresolved(next, left),
                    None => {
                        links.insert(next.clone(), None);
                        if target.is_absolute() {
                            resolved = PathBuf::from("/");
                        }
                        left.push(Step::Expanded(next));
                        left.extend(steps(&target));
                    }
                }
            }
        }
    }
    resolved
}

/// `EINVAL` and `EOPNOTSUPP` on Linux.
const CANT_SYNC: i32 = 22;
const NOT_SUPPORTED: i32 = 95;

/// `ELOOP` on Linux: too many symbolic links on the way to the path.
const LINK_LOOP: i32 = 40;

/// What the path leads to, following links, or `None` if nothing is there. As `pathlib` up to Python
/// 3.13, any other failure, such as no permission to look, is an error and not a "no": a report must
/// not come out shorter because part of a tree couldn't be seen. The error kept is the one this call
/// got, with the path, so a caller can say what stopped it without asking again.
pub(crate) fn stat(path: &Path) -> Result<Option<fs::Metadata>, (PathBuf, io::Error)> {
    match fs::metadata(path) {
        Ok(found) => Ok(Some(found)),
        Err(error)
            if matches!(
                error.kind(),
                io::ErrorKind::NotFound | io::ErrorKind::NotADirectory
            ) || error.raw_os_error() == Some(LINK_LOOP) =>
        {
            Ok(None)
        }
        Err(error) => Err((path.to_path_buf(), error)),
    }
}

pub fn is_dir(path: &Path) -> Result<bool, PathBuf> {
    Ok(stat(path)
        .map_err(|(failed, _)| failed)?
        .is_some_and(|found| found.is_dir()))
}

pub fn is_file(path: &Path) -> Result<bool, PathBuf> {
    Ok(stat(path)
        .map_err(|(failed, _)| failed)?
        .is_some_and(|found| found.is_file()))
}

/// Every entry below `root`, as its path relative to `root`. Like `rglob`, it lists a symbolic link to
/// a directory but doesn't go into it, and it passes over a directory that it can't open. A listing
/// that fails part way is an error, so that no file is left out without a word.
pub fn walk(root: &Path) -> Result<Vec<PathBuf>, PathBuf> {
    let mut found = Vec::new();
    let mut pending = vec![PathBuf::new()];
    while let Some(relative) = pending.pop() {
        let directory = root.join(&relative);
        let Ok(entries) = fs::read_dir(&directory) else {
            continue;
        };
        for entry in entries {
            let Ok(entry) = entry else {
                return Err(directory);
            };
            let child = relative.join(entry.file_name());
            if entry.file_type().is_ok_and(|kind| kind.is_dir()) {
                pending.push(child.clone());
            }
            found.push(child);
        }
    }
    Ok(found)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::{PermissionsExt, symlink};

    #[test]
    fn paths_as_posixpath_normalises_them() {
        for (path, normal) in [
            ("", "."),
            ("a//./b/", "a/b"),
            ("//a", "//a"),
            ("///a", "/a"),
            ("a/../..", ".."),
            ("/..", "/"),
        ] {
            assert_eq!(normpath(path.as_bytes()), normal.as_bytes(), "{path}");
        }
    }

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
    fn a_loop_of_links_keeps_what_is_left_as_python_joins_it() {
        let made = std::env::temp_dir().join(format!("gsd-loop-{}", std::process::id()));
        fs::create_dir_all(&made).unwrap();
        let made = fs::canonicalize(made).unwrap();
        symlink("./a//b/", made.join("a")).unwrap();
        symlink("c/d", made.join("c")).unwrap();
        // Two slashes after the looping name start over at `/`; one keeps the names where they are.
        assert_eq!(resolve(&made.join("a")), Ok(PathBuf::from("/b")));
        assert_eq!(resolve(&made.join("c")), Err(made.join("c/d")));
        fs::remove_dir_all(&made).unwrap();
    }

    #[test]
    fn joins_as_pathlib_joins() {
        for (directory, rest, joined) in [
            ("docs", "other.md/", "docs/other.md"),
            (".", "a", "a"),
            ("/", "a", "/a"),
            ("//", "a", "//a"),
            ("docs", "/etc", "/etc"),
        ] {
            let made = join(Path::new(directory), rest.as_bytes());
            assert_eq!(made.as_os_str(), joined, "{directory:?} {rest:?}");
        }
    }

    #[test]
    fn what_cant_be_looked_at_is_an_error_not_a_no() {
        let made = std::env::temp_dir().join(format!("gsd-stat-{}", std::process::id()));
        fs::create_dir_all(made.join("shut")).unwrap();
        symlink("loop", made.join("loop")).unwrap();
        fs::write(made.join("file"), b"").unwrap();
        for absent in ["gone", "loop", "file/below", "file/"] {
            assert_eq!(is_file(&made.join(absent)), Ok(false), "{absent}");
        }
        let mode = |bits| fs::Permissions::from_mode(bits);
        fs::set_permissions(made.join("shut"), mode(0o000)).unwrap();
        let below = made.join("shut/x");
        // The root user can look anywhere, so there is nothing to check as root.
        if fs::metadata(&below).is_err_and(|error| error.kind() == io::ErrorKind::PermissionDenied)
        {
            assert_eq!(is_dir(&below), Err(below.clone()));
            // The error kept is the one that was got, not a fresh look that could fail differently.
            let (_, error) = stat(&below).unwrap_err();
            assert_eq!(error.kind(), io::ErrorKind::PermissionDenied);
        }
        fs::set_permissions(made.join("shut"), mode(0o700)).unwrap();
        fs::remove_dir_all(&made).unwrap();
    }

    #[test]
    fn links_of_any_length_resolve_and_loops_stop() {
        let made = std::env::temp_dir().join(format!("gsd-files-{}", std::process::id()));
        fs::create_dir(&made).unwrap();
        let root = fs::canonicalize(&made).unwrap();
        // A chain that ends at something that doesn't exist, longer than Linux would follow.
        symlink("gone", root.join("link0")).unwrap();
        for index in 1..100 {
            symlink(
                format!("link{}", index - 1),
                root.join(format!("link{index}")),
            )
            .unwrap();
        }
        assert_eq!(resolve(&root.join("link99")).unwrap(), root.join("gone"));
        assert_eq!(resolve(&root.join("link99/../x")).unwrap(), root.join("x"));
        for (name, target) in [("loop", "loop"), ("self", "./self"), ("a", "b"), ("b", "a")] {
            symlink(target, root.join(name)).unwrap();
        }
        for looping in ["loop", "loop/x", "self", "a/x"] {
            assert!(resolve(&root.join(looping)).is_err(), "{looping}");
        }
        // A link met again after it was followed is not a loop.
        fs::create_dir(root.join("real")).unwrap();
        symlink(root.join("real"), root.join("here")).unwrap();
        assert_eq!(
            resolve(&root.join("here/../here/a")).unwrap(),
            root.join("real/a")
        );
        fs::remove_dir_all(&made).unwrap();
    }
}
