//! Paths as Python's `pathlib` treats them.

use std::ffi::OsString;
use std::fs;
use std::io;
use std::os::unix::ffi::OsStringExt;
use std::path::{Path, PathBuf};

/// The most links that Linux follows in one path.
const LINK_LIMIT: u32 = 40;

/// The absolute path with no `.`, `..` or symbolic link in it, as `Path.resolve` gives. What doesn't
/// exist is kept by name, so `missing/../found` is `found`, also where a link leads there.
pub fn resolve(path: &Path) -> io::Result<PathBuf> {
    let base = if path.is_absolute() {
        PathBuf::from("/")
    } else {
        std::env::current_dir()?
    };
    Ok(follow(base, path, 0))
}

/// `path` as seen from the resolved folder `base`.
fn follow(base: PathBuf, path: &Path, links: u32) -> PathBuf {
    let mut resolved = if path.is_absolute() {
        PathBuf::from("/")
    } else {
        base
    };
    for part in path
        .as_os_str()
        .as_encoded_bytes()
        .split(|&byte| byte == b'/')
    {
        match part {
            b"" | b"." => {}
            b".." => {
                resolved.pop();
            }
            _ => {
                let next = resolved.join(OsString::from_vec(part.to_vec()));
                resolved = match fs::canonicalize(&next) {
                    Ok(real) => real,
                    // It doesn't exist. A link to something that doesn't exist still leads
                    // somewhere by name.
                    Err(_) => match fs::read_link(&next) {
                        Ok(target) if links < LINK_LIMIT => follow(resolved, &target, links + 1),
                        _ => next,
                    },
                };
            }
        }
    }
    resolved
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
