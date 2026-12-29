//! `new-plugin-pr-check`: the port of `omp-plugin/scripts/new_plugin_pr_check.py`. It reads a JSON
//! description of a pull request and lists why it doesn't qualify as adding one new third-party plugin.
//! It writes nothing.

use std::collections::{BTreeMap, BTreeSet, HashSet};
use std::fs;
use std::io::{self, Read};
use std::os::unix::ffi::OsStrExt;
use std::path::PathBuf;
use std::process::ExitCode;

use crate::args;
use crate::files;
use crate::pyjson::{self, LoadError, Loaded, Value};
use crate::pytext;

const COMMAND: &str = "gsd new-plugin-pr-check";

const SPEC: args::Spec = args::Spec {
    values: &["--fixture-file", "--fixture-json", "--root"],
    flags: &[],
    python_only: &["--self-test"],
    operand: Some("fixture"),
};

const HELP: &str = "usage: gsd new-plugin-pr-check [-h] [--fixture-file FILE] [--fixture-json JSON] [--root DIR] [fixture]

Check whether a PR fixture adds exactly one new third-party plugin; prints JSON to stdout.

  fixture              fixture JSON file, or '-' for stdin
  --fixture-file FILE  fixture JSON file (same as positional)
  --fixture-json JSON  fixture JSON inline as a string
  --root DIR           repo root; an existing third_party/NAME folder is a reason

Exit codes: 0 = qualifies, 1 = reasons listed, 2 = malformed fixture or usage error.";

const MARKETPLACE: &str = ".cursor-plugin/marketplace.json";
const BLOCKED: [&str; 5] = ["hooks", "commands", "agents", "skills", "rules"];
const PLUGIN_FILES: [&str; 5] = [
    "README.md",
    "CHANGELOG.md",
    "LICENSE",
    "mcp.json",
    ".cursor-plugin/plugin.json",
];
const ASSET_SUFFIXES: [&str; 5] = [".png", ".svg", ".jpg", ".jpeg", ".webp"];

/// A string as Python holds it. A fixture can write lone surrogates, so it is code points.
type Text = Vec<u32>;
type Object = BTreeMap<Text, Loaded>;

/// Why there is no verdict.
enum Stop {
    /// Exit 2, as the script's usage errors.
    Unusable(String),
    /// Exit 1, where the script ends in a traceback.
    Failed(String),
}

struct Fixture {
    name: Text,
    source: Text,
    files: Vec<Text>,
    manifest: Object,
}

pub fn run(arguments: &[&[u8]]) -> ExitCode {
    let given = match args::parse(arguments, &SPEC) {
        Ok(args::Parsed::Help) => return args::help(HELP),
        Ok(args::Parsed::Values(given)) => given,
        Err((message, argument)) => return args::usage_error(COMMAND, message, argument),
    };
    let last = |name: &str| {
        let value = given.iter().rev().find(|(given, _)| *given == name);
        value.map(|&(_, value)| value)
    };
    let sources = [
        last("fixture"),
        last("--fixture-file"),
        last("--fixture-json"),
    ];
    let (message, code) = match check(sources, last("--root")) {
        Ok(reasons) => {
            let qualifies = reasons.is_empty();
            let report = Value::object([
                ("qualifies", Value::Bool(qualifies)),
                (
                    "reasons",
                    Value::Array(reasons.into_iter().map(Value::Str).collect()),
                ),
            ]);
            let printed = args::print(&pyjson::dumps(&report));
            return if printed == ExitCode::SUCCESS && !qualifies {
                ExitCode::from(args::FAILED)
            } else {
                printed
            };
        }
        Err(Stop::Unusable(message)) => (message, args::USAGE),
        Err(Stop::Failed(message)) => (message, args::FAILED),
    };
    args::warn(&format!("{COMMAND}: error: {message}"));
    ExitCode::from(code)
}

/// The reasons against the fixture given as a path, a file option or inline.
fn check(sources: [Option<&[u8]>; 3], root: Option<&[u8]>) -> Result<Vec<Text>, Stop> {
    let unusable = |message: &str| Stop::Unusable(message.to_owned());
    let chosen = sources.iter().flatten().count();
    if chosen > 1 {
        return Err(unusable(
            "positional fixture, --fixture-file and --fixture-json are mutually exclusive",
        ));
    }
    let [operand, file, inline] = sources;
    let text = match (inline, operand.or(file)) {
        (Some(inline), _) => inline.to_vec(),
        (None, None) => {
            return Err(unusable(
                "a fixture file, --fixture-file, --fixture-json, or '-' is required",
            ));
        }
        // The script takes an empty `--fixture-file` for none at all, and crashes on it.
        (None, Some(b"")) if file.is_some() => {
            return Err(Stop::Failed("--fixture-file is empty".to_owned()));
        }
        (None, Some(b"-")) => read_input()?,
        (None, Some(path)) => {
            let cannot = |why: String| Stop::Unusable(format!("cannot read fixture file: {why}"));
            let data = fs::read(files::pure(path)).map_err(|error| cannot(error.to_string()))?;
            std::str::from_utf8(&data).map_err(|_| cannot("not UTF-8".to_owned()))?;
            data
        }
    };
    let loaded = pyjson::loads(&pytext::decode(&text)).map_err(|error| match error {
        LoadError::Malformed => unusable("malformed fixture JSON"),
        LoadError::TooDeep => Stop::Failed("fixture JSON is nested too deeply".to_owned()),
    })?;
    let fixture =
        validate(loaded).map_err(|why| Stop::Unusable(format!("malformed fixture: {why}")))?;
    let root = root.filter(|root| !root.is_empty());
    let root = match root {
        None => None,
        Some(root) => {
            let root = files::pure(root);
            if !files::is_dir(&root).map_err(cannot_look)? {
                let shown = args::printable(root.as_os_str().as_bytes());
                return Err(Stop::Unusable(format!(
                    "root '{shown}' does not exist or is not a directory"
                )));
            }
            Some(root)
        }
    };
    reasons(&fixture, root)
}

/// Standard input, which Python reads as strict UTF-8 and doesn't guard.
fn read_input() -> Result<Vec<u8>, Stop> {
    let mut data = Vec::new();
    io::stdin()
        .lock()
        .read_to_end(&mut data)
        .map_err(|error| Stop::Failed(format!("cannot read standard input: {error}")))?;
    if std::str::from_utf8(&data).is_err() {
        return Err(Stop::Failed("standard input is not UTF-8".to_owned()));
    }
    Ok(data)
}

fn cannot_look(path: PathBuf) -> Stop {
    let shown = args::printable(path.as_os_str().as_bytes());
    Stop::Failed(format!("cannot look at {shown}"))
}

fn points(text: &str) -> Text {
    text.chars().map(u32::from).collect()
}

/// The parts written one after the other.
fn line(parts: &[&[u32]]) -> Text {
    parts.concat()
}

fn validate(loaded: Loaded) -> Result<Fixture, &'static str> {
    let Loaded::Object(mut fixture) = loaded else {
        return Err("fixture must be a JSON object");
    };
    for (key, missing) in [
        ("files", "fixture is missing 'files'"),
        ("manifest", "fixture is missing 'manifest'"),
        ("name", "fixture is missing 'name'"),
        ("source", "fixture is missing 'source'"),
    ] {
        if !fixture.contains_key(&points(key)) {
            return Err(missing);
        }
    }
    let mut take = |key: &str| fixture.remove(&points(key));
    let Some(Loaded::Str(name)) = take("name") else {
        return Err("fixture 'name' must be a string");
    };
    let Some(Loaded::Str(source)) = take("source") else {
        return Err("fixture 'source' must be a string");
    };
    let listed = "fixture 'files' must be a list of strings";
    let Some(Loaded::Array(items)) = take("files") else {
        return Err(listed);
    };
    let files = items
        .into_iter()
        .map(|item| match item {
            Loaded::Str(path) => Ok(path),
            _ => Err(listed),
        })
        .collect::<Result<_, _>>()?;
    let Some(Loaded::Object(manifest)) = take("manifest") else {
        return Err("fixture 'manifest' must be an object");
    };
    Ok(Fixture {
        name,
        source,
        files,
        manifest,
    })
}

const SLASH: u32 = '/' as u32;
const BACKSLASH: u32 = '\\' as u32;

fn starts_with(text: &[u32], start: &str) -> bool {
    text.len() >= start.len()
        && text
            .iter()
            .zip(start.bytes())
            .all(|(&point, byte)| point == u32::from(byte))
}

fn is(text: &[u32], other: &str) -> bool {
    text.iter().copied().eq(other.chars().map(u32::from))
}

/// Whether a path is absolute or steps up out of its folder, with either kind of slash.
fn outside(path: &[u32]) -> bool {
    matches!(path.first(), Some(&(SLASH | BACKSLASH)))
        || path
            .split(|&point| point == SLASH || point == BACKSLASH)
            .any(|part| is(part, ".."))
}

/// `posixpath.normpath`.
fn normpath(path: &[u32]) -> Text {
    if path.is_empty() {
        return points(".");
    }
    let slashes = path.iter().take_while(|&&point| point == SLASH).count();
    let initial = match slashes {
        0 => 0,
        2 => 2,
        _ => 1,
    };
    let mut parts: Vec<&[u32]> = Vec::new();
    for part in path.split(|&point| point == SLASH) {
        if part.is_empty() || is(part, ".") {
            continue;
        }
        let kept = !is(part, "..")
            || (initial == 0 && parts.is_empty())
            || parts.last().is_some_and(|last| is(last, ".."));
        if kept {
            parts.push(part);
        } else {
            parts.pop();
        }
    }
    let mut normal = vec![SLASH; initial];
    normal.extend(parts.join(&SLASH));
    if normal.is_empty() {
        return points(".");
    }
    normal
}

/// The files a new plugin may add by itself.
fn allowed(path: &[u32]) -> bool {
    if PLUGIN_FILES.iter().any(|file| is(path, file)) {
        return true;
    }
    let Some(asset) = path.strip_prefix(points("assets/").as_slice()) else {
        return false;
    };
    !asset.contains(&SLASH)
        && ASSET_SUFFIXES
            .iter()
            .any(|suffix| asset.len() > suffix.len() && asset.ends_with(&points(suffix)))
}

/// `^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$`, over the whole name.
fn plugin_name(name: &[u32]) -> bool {
    let plain = |point: &u32| {
        char::from_u32(*point).is_some_and(|c| c.is_ascii_lowercase() || c.is_ascii_digit())
    };
    name.first().is_some_and(plain)
        && name.last().is_some_and(plain)
        && name
            .iter()
            .all(|point| plain(point) || *point == u32::from('.') || *point == u32::from('-'))
}

/// A string, or the strings of a list.
fn strings_in(value: Option<&Loaded>) -> Vec<&Text> {
    match value {
        Some(Loaded::Str(text)) => vec![text],
        Some(Loaded::Array(items)) => items
            .iter()
            .filter_map(|item| match item {
                Loaded::Str(text) => Some(text),
                _ => None,
            })
            .collect(),
        _ => Vec::new(),
    }
}

/// The tables of MCP servers in an inline `mcpServers` value, which lists can nest.
fn server_maps<'a>(config: &'a Loaded, found: &mut Vec<&'a Object>) {
    match config {
        Loaded::Array(items) => {
            for item in items {
                server_maps(item, found);
            }
        }
        Loaded::Object(table) => match table.get(&points("mcpServers")) {
            None | Some(Loaded::Null) => found.push(table),
            Some(Loaded::Object(servers)) => found.push(servers),
            Some(_) => {}
        },
        _ => {}
    }
}

/// `str.lower`. Surrogates have no lower case and stay as they are.
fn lower(text: &[u32]) -> Text {
    let mut lowered = Vec::with_capacity(text.len());
    let mut run = String::new();
    for &point in text {
        match char::from_u32(point) {
            Some(c) => run.push(c),
            None => {
                lowered.extend(run.to_lowercase().chars().map(u32::from));
                run.clear();
                lowered.push(point);
            }
        }
    }
    lowered.extend(run.to_lowercase().chars().map(u32::from));
    lowered
}

/// Every reason against the fixture, in the script's order.
fn reasons(fixture: &Fixture, root: Option<PathBuf>) -> Result<Vec<Text>, Stop> {
    let Fixture {
        name,
        source,
        files,
        manifest,
    } = fixture;
    let mut reasons = Vec::new();
    let folder = line(&[&points("third_party/"), name]);
    if !plugin_name(name) {
        reasons.push(line(&[
            &folder,
            &points(": \""),
            name,
            &points("\" is not a valid plugin name"),
        ]));
    }
    if *source != folder {
        reasons.push(line(&[
            &points("source \""),
            source,
            &points("\" is not \""),
            &folder,
            &points("\""),
        ]));
    }

    let mut plugin_files = BTreeSet::new();
    file_reasons(name, files, &mut plugin_files, &mut reasons);

    let manifest_path = line(&[&folder, &points("/.cursor-plugin/plugin.json")]);
    if !plugin_files.contains(&points(".cursor-plugin/plugin.json")) {
        reasons.push(line(&[
            &folder,
            &points(": missing .cursor-plugin/plugin.json"),
        ]));
    }
    let about = |parts: &[&[u32]]| line(&[&manifest_path, &points(": "), &parts.concat()]);
    let declared = manifest.get(&points("name"));
    if !matches!(declared, Some(Loaded::Str(declared)) if declared == name) {
        let shown = match declared {
            None => points("missing"),
            Some(Loaded::Str(declared)) => declared.clone(),
            Some(other) => points(&pyjson::dumps_line(other)),
        };
        reasons.push(about(&[
            &points("name \""),
            &shown,
            &points("\" is not \""),
            name,
            &points("\""),
        ]));
    }
    for key in BLOCKED {
        if manifest.contains_key(&points(key)) {
            reasons.push(about(&[&points(&format!(
                "declares \"{key}\", which needs a human review"
            ))]));
        }
    }
    for key in ["logo", "mcpServers"] {
        for path in strings_in(manifest.get(&points(key))) {
            if outside(path) {
                let message = format!("\"{key}\" points outside the plugin folder: ");
                reasons.push(about(&[&points(&message), path]));
            }
        }
    }
    let servers = manifest.get(&points("mcpServers"));
    for path in strings_in(servers) {
        if outside(path) {
            continue;
        }
        let reference = normpath(path);
        if !plugin_files.contains(&reference) {
            reasons.push(about(&[
                &points("\"mcpServers\" points at "),
                &folder,
                &points("/"),
                &reference,
                &points(", which this pull request doesn't add"),
            ]));
        }
    }
    let inline = match servers {
        Some(Loaded::Array(items)) => items.iter().collect(),
        other => other.into_iter().collect::<Vec<_>>(),
    };
    server_reasons(&inline, &mut reasons);
    if let Some(root) = root
        && exists_below(&root, name)?
    {
        let root = pytext::decode(root.as_os_str().as_bytes());
        reasons.push(line(&[
            &folder,
            &points(": already exists under '"),
            &root,
            &points("'"),
        ]));
    }
    Ok(reasons)
}

/// The reasons against the added paths, and the paths inside the plugin folder.
fn file_reasons(
    name: &[u32],
    files: &[Text],
    plugin_files: &mut BTreeSet<Text>,
    reasons: &mut Vec<Text>,
) {
    let mut seen = HashSet::new();
    for written in files {
        let mut path = written.as_slice();
        while starts_with(path, "./") {
            path = &path[2..];
        }
        if !seen.insert(path) || is(path, MARKETPLACE) {
            continue;
        }
        if outside(path) {
            reasons.push(line(&[
                written,
                &points(": path is absolute or escapes the plugin folder"),
            ]));
            continue;
        }
        let mut relative = path;
        if starts_with(path, "third_party/") {
            let mut parts = path.splitn(3, |&point| point == SLASH).skip(1);
            let (Some(owner), Some(rest)) = (parts.next(), parts.next().filter(|p| !p.is_empty()))
            else {
                reasons.push(line(&[
                    path,
                    &points(": only new files inside one new third_party/NAME/ folder are allowed"),
                ]));
                continue;
            };
            if owner != name {
                reasons.push(line(&[
                    path,
                    &points(": is inside third_party/"),
                    owner,
                    &points("/, not third_party/"),
                    name,
                    &points("/"),
                ]));
            }
            relative = rest;
        }
        let relative = normpath(relative);
        let top = relative
            .split(|&point| point == SLASH)
            .next()
            .unwrap_or_default();
        if let Some(blocked) = BLOCKED.iter().find(|blocked| is(top, blocked)) {
            let message = format!(": adds {blocked}, which needs a human review");
            reasons.push(line(&[path, &points(&message)]));
        } else if !allowed(&relative) {
            reasons.push(line(&[
                path,
                &points(": not a file type new plugins are allowed to add automatically"),
            ]));
        }
        plugin_files.insert(relative);
    }
}

/// The reasons against servers configured in the manifest itself.
fn server_reasons(inline: &[&Loaded], reasons: &mut Vec<Text>) {
    for item in inline {
        let mut tables = Vec::new();
        server_maps(item, &mut tables);
        for (server, config) in tables.into_iter().flatten() {
            let mut refuse = |why: &str| {
                let message = format!("\": {why}");
                reasons.push(line(&[&points("MCP server \""), server, &points(&message)]));
            };
            let Loaded::Object(config) = config else {
                refuse("config is not an object");
                continue;
            };
            if config.contains_key(&points("command")) {
                refuse("runs a local command, which needs a human review");
            }
            let url = config.get(&points("url"));
            if !matches!(url, Some(Loaded::Str(url)) if starts_with(url, "https://")) {
                refuse("url must be a fixed https:// URL");
            }
        }
    }
}

/// Whether `third_party` already holds the name, in any case. A folder that can't be listed holds
/// nothing, as in the script.
fn exists_below(root: &std::path::Path, name: &[u32]) -> Result<bool, Stop> {
    let unfit = name.is_empty()
        || is(name, ".")
        || is(name, "..")
        || name.contains(&SLASH)
        || name.contains(&BACKSLASH);
    if unfit {
        return Ok(false);
    }
    let third_party = files::join(root, b"third_party");
    if !files::is_dir(&third_party).map_err(cannot_look)? {
        return Ok(false);
    }
    let Ok(entries) = fs::read_dir(&third_party).and_then(Iterator::collect::<io::Result<Vec<_>>>)
    else {
        return Ok(false);
    };
    let wanted = lower(name);
    Ok(entries
        .iter()
        .any(|entry| lower(&pytext::decode(entry.file_name().as_bytes())) == wanted))
}

#[cfg(test)]
mod tests {
    use super::*;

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
            assert_eq!(normpath(&points(path)), points(normal), "{path}");
        }
    }

    #[test]
    fn names_and_files_a_new_plugin_may_have() {
        for (name, good) in [
            ("a", true),
            ("a.b-1", true),
            ("a-", false),
            ("A", false),
            ("", false),
        ] {
            assert_eq!(plugin_name(&points(name)), good, "{name:?}");
        }
        for (path, good) in [
            ("README.md", true),
            ("assets/a.jpeg", true),
            ("assets/.png", false),
            ("assets/a/b.png", false),
            ("readme.md", false),
        ] {
            assert_eq!(allowed(&points(path)), good, "{path}");
        }
    }
}
