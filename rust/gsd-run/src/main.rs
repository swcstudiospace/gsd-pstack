//! `gsd-run`: the `transition`, `resume` and `status` subcommands of `runner.py`, with the same
//! records, output and exit codes (0 ok, 2 usage, 3 refused or parked, 4 completed).

use std::ffi::{OsStr, OsString};
use std::io::Write;
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use gsd_run::pyfmt;
use gsd_run::store::{Error, Store};
use serde_json::Value;

const USAGE: &str = "usage: gsd-run [--repo DIR] [--registry FILE] {transition,resume,status} \
    --run ID [--to STATE] [--verdict FILE] [--note TEXT] [--json]";

#[derive(Default)]
struct Args {
    repo: Option<PathBuf>,
    registry: Option<PathBuf>,
    command: String,
    run: Option<OsString>,
    to: Option<OsString>,
    verdict: Option<PathBuf>,
    note: String,
    json: bool,
}

/// `--note` as runner.py keeps it: each byte that is not UTF-8 becomes `?`.
fn replaced(value: &OsStr) -> String {
    let mut text = String::new();
    for chunk in value.as_bytes().utf8_chunks() {
        text.push_str(chunk.valid());
        text.extend(chunk.invalid().iter().map(|_| '?'));
    }
    text
}

fn parse(mut words: impl Iterator<Item = OsString>) -> Option<Args> {
    let mut args = Args::default();
    while let Some(word) = words.next() {
        let bytes = word.as_bytes();
        let (flag, inline) = match bytes.iter().position(|&b| b == b'=') {
            Some(at) if bytes.starts_with(b"--") => {
                (&bytes[..at], Some(OsStr::from_bytes(&bytes[at + 1..])))
            }
            _ => (bytes, None),
        };
        let flag = std::str::from_utf8(flag).ok()?;
        let mut value = || inline.map(OsStr::to_os_string).or_else(|| words.next());
        let global = args.command.is_empty();
        match flag {
            "--repo" if global => args.repo = Some(value()?.into()),
            "--registry" if global => args.registry = Some(value()?.into()),
            "--run" if !global => args.run = Some(value()?),
            "--to" if args.command == "transition" => args.to = Some(value()?),
            "--verdict" if args.command == "transition" => args.verdict = Some(value()?.into()),
            "--note" if args.command == "transition" => args.note = replaced(&value()?),
            "--json" if !global && inline.is_none() => args.json = true,
            "transition" | "resume" | "status" if global => args.command = flag.to_string(),
            _ => return None,
        }
    }
    let complete = args.run.is_some() && (args.command != "transition" || args.to.is_some());
    complete.then_some(args)
}

/// The checkout that built `exe`: the parent of the `rust/target` it sits under.
fn checkout_of(exe: &Path) -> Option<&Path> {
    exe.ancestors()
        .find(|dir| dir.ends_with("rust/target"))
        .and_then(|target| target.ancestors().nth(2))
}

/// The registry of the binary's own checkout. No other directory is searched, so a registry
/// planted above a copied binary is never picked up.
fn default_registry() -> Result<PathBuf, Error> {
    let exe = std::env::current_exe()?;
    checkout_of(&exe)
        .map(|root| root.join("omp-plugin/registry/tools.json"))
        .filter(|path| path.is_file())
        .ok_or_else(|| {
            Error::Usage(format!(
                "no tool registry for {}; pass --registry FILE",
                exe.display()
            ))
        })
}

/// Writes one line to stdout. A closed pipe is not a failure: the state is already persisted,
/// so the exit code must still say what happened.
fn say(line: std::fmt::Arguments) {
    let _ = writeln!(std::io::stdout().lock(), "{line}");
}

/// Runs the command and prints its payload, returning the exit code.
fn run(args: &Args) -> Result<u8, Error> {
    let repo = args.repo.clone().unwrap_or_else(|| ".".into());
    let registry = match &args.registry {
        Some(path) => path.clone(),
        None => default_registry()?,
    };
    let store = Store::open(&repo, &registry)?;
    let run_id = args.run.as_deref().unwrap_or_default();
    let (code, payload) = if args.command == "transition" {
        let verdict = match &args.verdict {
            Some(path) => {
                let text = std::fs::read_to_string(path)?;
                Some(
                    serde_json::from_str::<Value>(&text)
                        .map_err(|e| Error::Usage(e.to_string()))?,
                )
            }
            None => None,
        };
        store.transition(
            run_id,
            args.to.as_deref().unwrap_or_default(),
            verdict,
            &args.note,
        )?
    } else {
        (0, store.resume(run_id)?)
    };
    if args.json {
        say(format_args!("{}", pyfmt::dumps(&payload)));
    } else if let Value::Object(map) = &payload {
        for (key, value) in map {
            say(format_args!("{key}: {}", pyfmt::str_of(value)));
        }
    }
    Ok(code)
}

fn main() -> ExitCode {
    let Some(args) = parse(std::env::args_os().skip(1)) else {
        eprintln!("{USAGE}");
        return ExitCode::from(2);
    };
    match run(&args) {
        Ok(code) => ExitCode::from(code),
        Err(Error::Refused(why)) => {
            say(format_args!("REFUSED: {why}"));
            ExitCode::from(3)
        }
        Err(Error::Usage(why)) => {
            say(format_args!("ERROR: {why}"));
            ExitCode::from(2)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn default_registry_comes_only_from_the_building_checkout() {
        let root = Some(Path::new("/w"));
        assert_eq!(
            checkout_of(Path::new("/w/rust/target/release/gsd-run")),
            root
        );
        assert_eq!(
            checkout_of(Path::new(
                "/w/rust/target/x86_64-unknown-linux-gnu/debug/gsd-run"
            )),
            root
        );
        assert_eq!(checkout_of(Path::new("/w/bin/gsd-run")), None);
    }
}
