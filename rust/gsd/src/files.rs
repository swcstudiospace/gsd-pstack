//! Paths as Python's `pathlib` treats them.

use std::collections::HashMap;
use std::ffi::OsString;
use std::fs;
use std::io;
use std::os::unix::ffi::OsStringExt;
use std::path::{Path, PathBuf};

/// The absolute path with no `.`, `..` or symbolic link in it, as `Path.resolve` gives. What doesn't
/// exist is kept by name, so `missing/../found` is `found`, also where a link leads there. A link that
/// leads back to itself is kept by name too.
pub fn resolve(path: &Path) -> io::Result<PathBuf> {
    let base = if path.is_absolute() {
        PathBuf::from("/")
    } else {
        std::env::current_dir()?
    };
    Ok(follow(base, path))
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
                    Some(None) => resolved = next,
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
    use std::os::unix::fs::symlink;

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
        symlink("loop", root.join("loop")).unwrap();
        assert_eq!(resolve(&root.join("loop/x")).unwrap(), root.join("loop/x"));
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
