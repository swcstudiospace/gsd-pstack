//! `gsd-run`: the `transition`, `resume` and `status` subcommands of `runner.py`, with the same
//! records, output and exit codes (0 ok, 2 usage, 3 refused or parked, 4 completed).

use std::path::PathBuf;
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
    run: Option<String>,
    to: Option<String>,
    verdict: Option<PathBuf>,
    note: String,
    json: bool,
}

fn parse(mut words: impl Iterator<Item = String>) -> Option<Args> {
    let mut args = Args::default();
    while let Some(word) = words.next() {
        let (flag, inline) = match word.split_once('=') {
            Some((flag, value)) if flag.starts_with("--") => {
                (flag.to_string(), Some(value.to_string()))
            }
            _ => (word, None),
        };
        let mut value = || inline.clone().or_else(|| words.next());
        let global = args.command.is_empty();
        match flag.as_str() {
            "--repo" if global => args.repo = Some(value()?.into()),
            "--registry" if global => args.registry = Some(value()?.into()),
            "--run" if !global => args.run = Some(value()?),
            "--to" if args.command == "transition" => args.to = Some(value()?),
            "--verdict" if args.command == "transition" => args.verdict = Some(value()?.into()),
            "--note" if args.command == "transition" => args.note = value()?,
            "--json" if !global && inline.is_none() => args.json = true,
            "transition" | "resume" | "status" if global => args.command = flag,
            _ => return None,
        }
    }
    let complete = args.run.is_some() && (args.command != "transition" || args.to.is_some());
    complete.then_some(args)
}

/// Runs the command and prints its payload, returning the exit code.
fn run(args: &Args) -> Result<u8, Error> {
    let repo = args.repo.clone().unwrap_or_else(|| ".".into());
    let registry = args.registry.clone().unwrap_or_else(|| {
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../omp-plugin/registry/tools.json")
    });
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
        println!("{}", pyfmt::dumps(&payload));
    } else if let Value::Object(map) = &payload {
        for (key, value) in map {
            println!("{key}: {}", pyfmt::str_of(value));
        }
    }
    Ok(code)
}

fn main() -> ExitCode {
    let Some(args) = parse(std::env::args().skip(1)) else {
        eprintln!("{USAGE}");
        return ExitCode::from(2);
    };
    match run(&args) {
        Ok(code) => ExitCode::from(code),
        Err(Error::Refused(why)) => {
            println!("REFUSED: {why}");
            ExitCode::from(3)
        }
        Err(Error::Usage(why)) => {
            println!("ERROR: {why}");
            ExitCode::from(2)
        }
    }
}
