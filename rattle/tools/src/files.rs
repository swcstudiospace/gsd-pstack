// SPDX-License-Identifier: AGPL-3.0-or-later

//! Paths as bytes, and the walk that Python's `Path.rglob` does.

use std::ffi::OsStr;
use std::fs;
use std::io::{self, Read};

/// `parent/name`.
pub fn join(parent: &[u8], name: &[u8]) -> Vec<u8> {
    let mut path = parent.to_vec();
    if path.last() != Some(&b'/') {
        path.push(b'/');
    }
    path.extend_from_slice(name);
    path
}

/// The part of a path after its last `/`.
pub fn name(path: &[u8]) -> &[u8] {
    let mut start = 0;
    for (index, &byte) in path.iter().enumerate() {
        if byte == b'/' {
            start = index + 1;
        }
    }
    &path[start..]
}

/// The absolute path with no `.`, `..` or symbolic link in it, as `Path.resolve` gives. What doesn't exist
/// is kept by name, so `missing/../found` is `found`, also where a link leads there.
pub fn resolve(path: &[u8]) -> Vec<u8> {
    let current = match std::env::current_dir() {
        Ok(current) => current.as_os_str().as_bytes().to_vec(),
        Err(_) => b".".to_vec(),
    };
    follow(current, path, 0)
}

/// The most links that Linux follows in one path.
const LINK_LIMIT: u32 = 40;

/// `path` as seen from the resolved folder `base`.
fn follow(base: Vec<u8>, path: &[u8], links: u32) -> Vec<u8> {
    let mut resolved = if path.first() == Some(&b'/') { b"/".to_vec() } else { base };
    for part in path.split(|&byte| byte == b'/') {
        match part {
            b"" | b"." => {}
            b".." => {
                let parent = resolved.len() - name(&resolved).len();
                resolved.truncate(parent.saturating_sub(1).max(1));
            }
            _ => {
                let next = join(&resolved, part);
                resolved = match fs::canonicalize(OsStr::from_bytes(&next)) {
                    Ok(real) => real.as_os_str().as_bytes().to_vec(),
                    // It doesn't exist. A link to something that doesn't exist still leads somewhere by name.
                    Err(_) => match fs::read_link(OsStr::from_bytes(&next)) {
                        Ok(target) if links < LINK_LIMIT => {
                            follow(resolved, target.as_os_str().as_bytes(), links + 1)
                        }
                        _ => next,
                    },
                };
            }
        }
    }
    resolved
}

/// Follows symbolic links, as `Path.is_dir` does.
pub fn is_dir(path: &[u8]) -> bool {
    match fs::metadata(OsStr::from_bytes(path)) {
        Ok(found) => found.is_dir(),
        Err(_) => false,
    }
}

/// Follows symbolic links, as `Path.is_file` does.
pub fn is_file(path: &[u8]) -> bool {
    match fs::metadata(OsStr::from_bytes(path)) {
        Ok(found) => found.is_file(),
        Err(_) => false,
    }
}

/// Every entry below `root`, as its path relative to `root`. Like `rglob`, it lists a symbolic link to a
/// directory but doesn't go into it, and it passes over a directory that it can't open. A listing that fails
/// part way is an error, with the folder it failed in, so that no file is left out without a word.
pub fn walk(root: &[u8]) -> Result<Vec<Vec<u8>>, Vec<u8>> {
    let mut found = Vec::new();
    let mut pending: Vec<Vec<u8>> = Vec::new();
    pending.push(Vec::new());
    while let Some(relative) = pending.pop() {
        let directory = if relative.is_empty() { root.to_vec() } else { join(root, &relative) };
        let entries = match fs::read_dir(OsStr::from_bytes(&directory)) {
            Ok(entries) => entries,
            Err(_) => continue,
        };
        for entry in entries {
            let Ok(entry) = entry else {
                return Err(directory);
            };
            let file_name = entry.file_name();
            let file_name = file_name.as_os_str().as_bytes();
            let child = if relative.is_empty() { file_name.to_vec() } else { join(&relative, file_name) };
            if let Ok(kind) = entry.file_type() {
                if kind.is_dir() {
                    pending.push(child.clone());
                }
            }
            found.push(child);
        }
    }
    Ok(found)
}

/// Gives the contents of a file to `take`, a piece at a time.
pub fn read_in_pieces(path: &[u8], mut take: impl FnMut(&[u8])) -> io::Result<()> {
    let mut file = fs::File::open(OsStr::from_bytes(path))?;
    let mut buffer = [0u8; 65536];
    loop {
        match file.read(&mut buffer) {
            Ok(0) => return Ok(()),
            Ok(count) => take(&buffer[..count]),
            Err(error) => {
                if error.kind() != io::ErrorKind::Interrupted {
                    return Err(error);
                }
            }
        }
    }
}
