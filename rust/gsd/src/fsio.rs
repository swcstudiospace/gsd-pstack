//! `fsio.py`: shared filesystem primitives for on-disk state, for Rust consumers.
//!
//! [`atomic_write`] and [`atomic_write_json`] replace a file in one step, so a reader sees the
//! old content or the new, never a partial write. [`locked`] holds an exclusive `flock` on a
//! sidecar file. The Python module remains what the scripts import; this module serves the
//! ported subcommands. The write mechanism itself lives in [`crate::files`], which the earlier
//! ports already used as `fsio.atomic_write`/`fsio.locked`; this module is the full `fsio`
//! surface over it, with nothing duplicated.

use std::fmt;
use std::fs::File;
use std::io;
use std::path::{Path, PathBuf};

use crate::files;
use crate::pyjson::{self, Loaded, Value};

/// `fsio.LockBusy`: a non-blocking lock is held elsewhere.
///
/// Only [`locked`] with `blocking: false` raises it; a blocking lock waits.
#[derive(Debug)]
pub struct LockBusy {
    message: String,
}

impl LockBusy {
    /// The message Python raises with: `{name} is held by another process`.
    pub fn message(&self) -> &str {
        &self.message
    }
}

impl fmt::Display for LockBusy {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(&self.message)
    }
}

impl std::error::Error for LockBusy {}

/// What [`locked`] can fail with: contention, or the open/lock failure Python would surface as
/// an `OSError` naming the path.
#[derive(Debug)]
pub enum LockError {
    Busy(LockBusy),
    Failed(PathBuf, io::Error),
}

impl fmt::Display for LockError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Busy(busy) => busy.fmt(formatter),
            Self::Failed(path, error) => write!(formatter, "{}: {error}", path.display()),
        }
    }
}

impl std::error::Error for LockError {}

/// The lock [`locked`] took, held for as long as this is alive. Dropping it closes the file,
/// which releases the `flock`, as leaving Python's `with` block unlocks and closes.
pub struct Lock {
    _file: File,
}

/// Replace `path` with `data` in one step, as `fsio.atomic_write` does.
///
/// `mode` defaults to the existing file's mode (by `lstat`, never following a symlink;
/// a non-regular file means `0o600`), else `0o600` for a new file. A symlink at `path` is
/// replaced, not followed. `fsync_dir` also makes the rename itself durable, tolerating only
/// `EINVAL`/`EOPNOTSUPP` from the directory sync.
pub fn atomic_write(
    path: &Path,
    data: &[u8],
    mode: Option<u32>,
    fsync_dir: bool,
) -> io::Result<()> {
    files::atomic_write(path, data, mode, fsync_dir)
}

/// [`atomic_write`] of a value read by [`pyjson::loads`], as `fsio.atomic_write_json` writes
/// it: `json.dumps(obj, indent=2, sort_keys=True)` plus a newline. Durable when `fsync_dir`,
/// which is the caller's choice here; Python's default is `True`.
pub fn atomic_write_json(
    path: &Path,
    value: &Loaded,
    mode: Option<u32>,
    fsync_dir: bool,
) -> io::Result<()> {
    let text = pyjson::dumps_indented(value);
    atomic_write(path, format!("{text}\n").as_bytes(), mode, fsync_dir)
}

/// [`atomic_write`] of a constructed [`Value`], serialised by [`pyjson::dumps`] — the same
/// `json.dumps(..., indent=2, sort_keys=True)`. `Value` has no float or negative-integer
/// variant, so a value holding either belongs in the [`Loaded`] form above.
pub fn atomic_write_json_value(
    path: &Path,
    value: &Value,
    mode: Option<u32>,
    fsync_dir: bool,
) -> io::Result<()> {
    let text = pyjson::dumps(value);
    atomic_write(path, format!("{text}\n").as_bytes(), mode, fsync_dir)
}

/// Exclusive `flock` on the sidecar file `path`, as `fsio.locked` holds it.
///
/// A symlink at `path` is refused (an `OSError` from the `O_NOFOLLOW` open): following it
/// would create or lock its target. With `blocking: false`, contention is
/// [`LockError::Busy`] with Python's message; a blocking lock waits.
pub fn locked(path: &Path, blocking: bool) -> Result<Lock, LockError> {
    match files::locked_mode(path, blocking) {
        Ok(file) => Ok(Lock { _file: file }),
        Err((path, error)) if !blocking && error.kind() == io::ErrorKind::WouldBlock => {
            let name = path
                .file_name()
                .map(|name| name.to_string_lossy().into_owned())
                .unwrap_or_default();
            Err(LockError::Busy(LockBusy {
                message: format!("{name} is held by another process"),
            }))
        }
        Err((path, error)) => Err(LockError::Failed(path, error)),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeMap;
    use std::fs;
    use std::os::unix::fs::{PermissionsExt, symlink};

    fn made(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("gsd-fsio-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        fs::canonicalize(dir).unwrap()
    }

    fn mode_of(path: &Path) -> u32 {
        fs::metadata(path).unwrap().permissions().mode() & 0o7777
    }

    fn points(text: &str) -> Vec<u32> {
        text.chars().map(u32::from).collect()
    }

    fn loaded_str(text: &str) -> Loaded {
        Loaded::Str(points(text))
    }

    fn loaded_obj(entries: Vec<(&str, Loaded)>) -> Loaded {
        Loaded::Object(
            entries
                .into_iter()
                .map(|(key, value)| (points(key), value))
                .collect::<BTreeMap<_, _>>(),
        )
    }

    #[test]
    fn a_new_file_gets_0o600() {
        let dir = made("new");
        let path = dir.join("state.json");
        atomic_write(&path, b"hello", None, false).unwrap();
        assert_eq!(fs::read(&path).unwrap(), b"hello");
        assert_eq!(mode_of(&path), 0o600);
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn an_existing_file_keeps_its_mode_and_an_explicit_mode_is_exact() {
        let dir = made("modes");
        let path = dir.join("state");
        fs::write(&path, b"old").unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o640)).unwrap();
        atomic_write(&path, b"new", None, false).unwrap();
        assert_eq!(mode_of(&path), 0o640);
        atomic_write(&path, b"newer", Some(0o644), false).unwrap();
        assert_eq!(mode_of(&path), 0o644);
        assert_eq!(fs::read(&path).unwrap(), b"newer");
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn a_symlink_at_the_target_is_replaced_not_followed() {
        let dir = made("link");
        let real = dir.join("real");
        fs::write(&real, b"original").unwrap();
        let path = dir.join("link");
        symlink(&real, &path).unwrap();
        atomic_write(&path, b"written", None, false).unwrap();
        assert_eq!(fs::read(&real).unwrap(), b"original");
        assert!(
            !fs::symlink_metadata(&path)
                .unwrap()
                .file_type()
                .is_symlink()
        );
        assert_eq!(fs::read(&path).unwrap(), b"written");
        // The mode came from lstat of the link itself: not a regular file, so 0o600.
        assert_eq!(mode_of(&path), 0o600);
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn a_failed_write_cleans_up_its_temp_file() {
        let dir = made("fail");
        let path = dir.join("adir");
        fs::create_dir(&path).unwrap();
        // Renaming a file over a non-empty directory fails; the temp file must not survive.
        fs::write(path.join("inside"), b"x").unwrap();
        assert!(atomic_write(&path, b"data", None, false).is_err());
        let left: Vec<_> = fs::read_dir(&dir)
            .unwrap()
            .map(|e| e.unwrap().file_name())
            .collect();
        assert_eq!(left, vec![std::ffi::OsString::from("adir")]);
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn fsync_dir_succeeds() {
        let dir = made("sync");
        let path = dir.join("sub/state");
        atomic_write(&path, b"durable", None, true).unwrap();
        assert_eq!(fs::read(&path).unwrap(), b"durable");
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn json_bytes_match_python() {
        // Expected strings are Python's own output for these values:
        // json.dumps(obj, indent=2, sort_keys=True) + "\n", generated with python3.
        let cases: Vec<(Loaded, &str)> = vec![
            (
                loaded_obj(vec![
                    (
                        "b",
                        Loaded::Array(vec![
                            Loaded::Int("1".into()),
                            Loaded::Int("2".into()),
                            loaded_obj(vec![("x", Loaded::Bool(true)), ("y", Loaded::Null)]),
                        ]),
                    ),
                    (
                        "a",
                        loaded_obj(vec![("deep", Loaded::Array(vec![Loaded::Array(vec![])]))]),
                    ),
                ]),
                "{\n  \"a\": {\n    \"deep\": [\n      []\n    ]\n  },\n  \"b\": [\n    1,\n    2,\n    {\n      \"x\": true,\n      \"y\": null\n    }\n  ]\n}\n",
            ),
            (
                loaded_obj(vec![
                    ("emoji", loaded_str("\u{1F600}")),
                    ("accent", loaded_str("café")),
                    ("cjk", loaded_str("漢字")),
                ]),
                "{\n  \"accent\": \"caf\\u00e9\",\n  \"cjk\": \"\\u6f22\\u5b57\",\n  \"emoji\": \"\\ud83d\\ude00\"\n}\n",
            ),
            (
                loaded_obj(vec![(
                    "s",
                    loaded_str("a\"b\\c\nd\te\u{8}f\u{c}g\rh\u{1}i"),
                )]),
                "{\n  \"s\": \"a\\\"b\\\\c\\nd\\te\\bf\\fg\\rh\\u0001i\"\n}\n",
            ),
            (
                loaded_obj(vec![
                    ("one", Loaded::Float(1.0)),
                    ("big", Loaded::Float(1e20)),
                    ("small", Loaded::Float(0.0001)),
                    ("neg", Loaded::Float(-2.5)),
                    ("exp", Loaded::Float(1.5e-7)),
                ]),
                "{\n  \"big\": 1e+20,\n  \"exp\": 1.5e-07,\n  \"neg\": -2.5,\n  \"one\": 1.0,\n  \"small\": 0.0001\n}\n",
            ),
            (
                loaded_obj(vec![
                    ("t", Loaded::Bool(true)),
                    ("f", Loaded::Bool(false)),
                    ("n", Loaded::Null),
                    ("zero", Loaded::Int("0".into())),
                    ("negint", Loaded::Int("-42".into())),
                    ("big", Loaded::Int("123456789012345678901234567890".into())),
                ]),
                "{\n  \"big\": 123456789012345678901234567890,\n  \"f\": false,\n  \"n\": null,\n  \"negint\": -42,\n  \"t\": true,\n  \"zero\": 0\n}\n",
            ),
            (
                loaded_obj(vec![
                    ("o", loaded_obj(vec![])),
                    ("a", Loaded::Array(vec![])),
                    ("s", loaded_str("")),
                ]),
                "{\n  \"a\": [],\n  \"o\": {},\n  \"s\": \"\"\n}\n",
            ),
            (
                loaded_obj(vec![
                    ("Zebra", Loaded::Int("1".into())),
                    ("apple", Loaded::Int("2".into())),
                    ("10", Loaded::Int("3".into())),
                    ("2", Loaded::Int("4".into())),
                    ("Apple", Loaded::Int("5".into())),
                    ("_x", Loaded::Int("6".into())),
                ]),
                "{\n  \"10\": 3,\n  \"2\": 4,\n  \"Apple\": 5,\n  \"Zebra\": 1,\n  \"_x\": 6,\n  \"apple\": 2\n}\n",
            ),
        ];
        let dir = made("json");
        for (index, (value, expected)) in cases.iter().enumerate() {
            let path = dir.join(format!("case{index}.json"));
            atomic_write_json(&path, value, None, true).unwrap();
            assert_eq!(
                fs::read(&path).unwrap(),
                expected.as_bytes(),
                "case {index}"
            );
            assert_eq!(mode_of(&path), 0o600, "case {index}");
        }
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn json_value_form_matches_python_too() {
        let dir = made("jsonvalue");
        let path = dir.join("v.json");
        let value = Value::object([("b", Value::Int(2)), ("a", Value::text("x"))]);
        atomic_write_json_value(&path, &value, None, true).unwrap();
        assert_eq!(
            fs::read(&path).unwrap(),
            b"{\n  \"a\": \"x\",\n  \"b\": 2\n}\n"
        );
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn a_second_non_blocking_lock_is_busy_with_pythons_message() {
        let dir = made("busy");
        let path = dir.join("state.lock");
        let _held = locked(&path, false).unwrap();
        match locked(&path, false) {
            Err(LockError::Busy(busy)) => {
                assert_eq!(busy.message(), "state.lock is held by another process");
                assert_eq!(busy.to_string(), "state.lock is held by another process");
            }
            Err(other) => panic!("wrong error: {other}"),
            Ok(_) => panic!("second lock should not have been taken"),
        }
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn a_blocking_lock_acquires_after_release() {
        let dir = made("block");
        let path = dir.join("deep/state.lock");
        {
            let _held = locked(&path, true).unwrap();
            assert!(path.exists());
        }
        let _again = locked(&path, true).unwrap();
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn a_symlink_at_the_lock_path_is_refused() {
        let dir = made("locklink");
        let real = dir.join("real");
        fs::write(&real, b"").unwrap();
        let path = dir.join("link.lock");
        symlink(&real, &path).unwrap();
        assert!(matches!(locked(&path, true), Err(LockError::Failed(..))));
        assert!(matches!(locked(&path, false), Err(LockError::Failed(..))));
        fs::remove_dir_all(dir).unwrap();
    }
}
