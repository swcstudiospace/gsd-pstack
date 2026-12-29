//! `pstack-docs-check`: the port of `omp-plugin/scripts/pstack_docs_check.py`. It compares what the
//! pstack README and guide say (slash commands, links and anchors, inventory, counts, agent and model
//! names) with the skills, playbooks and agents in the tree. It writes nothing.

use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::ffi::OsStr;
use std::fs;
use std::io;
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::sync::LazyLock;

use regex::{Captures, Regex};

use crate::args;
use crate::files::{self, join, normpath, parent, pure};
use crate::pyjson::{self, Value};
use crate::pytext::{self, end, space, start, strip, universal_newlines};

const COMMAND: &str = "gsd pstack-docs-check";

const SPEC: args::Spec = args::Spec {
    values: &["--root"],
    flags: &[],
    python_only: &["--self-test"],
    operand: None,
};

const HELP: &str = "usage: gsd pstack-docs-check [-h] [--root DIR]

Read-only pstack docs/tree consistency check; prints JSON findings to stdout.

  --root DIR  plugins root containing pstack/ (or the pstack directory itself)

Exit codes: 0 = no findings, 1 = findings, 2 = usage error.";

const SETUP: &str = "skills/setup-pstack/SKILL.md";
const EXTERNAL: [&str; 6] = [
    "add-plugin",
    "autopilot",
    "create-skill",
    "in-cloud",
    "loop",
    "plugin",
];
const RENAMED: [(&str, &str); 1] = [("babysit", "autopilot")];
const SMALL: [&str; 20] = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
];
const TENS: [&str; 8] = [
    "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety",
];
/// The most digits Python 3.11 and later turn into an integer.
const MAX_DIGITS: usize = 4300;

fn pattern(source: &str) -> Regex {
    Regex::new(source).expect("the patterns are fixed and tested")
}

/// A count such as "all 12 skills". The `claim` group is what Python's pattern matches, between its
/// two `\b`. `[iİı]` and `[a-zİı]`: what Python's case-blind `i` and `a-z` also match.
static CLAIM: LazyLock<Regex> = LazyLock::new(|| {
    pattern(concat!(
        "(?i)",
        start!(),
        r"(?P<claim>(?:(all|has|of|sh[iİı]ps|the|w[iİı]th) )?(\d+|[a-zİı]+(?:-[a-zİı]+)?) ",
        r"(short )?(sk[iİı]lls|pr[iİı]nc[iİı]ples|playbooks|agents))",
        end!()
    ))
});
static PROSE: LazyLock<Regex> = LazyLock::new(|| {
    pattern(concat!(
        "(?i)",
        start!(),
        r"(?P<claim>(opus|sonnet|grok) (\d+(?:\.\d+)?))",
        end!()
    ))
});
/// Python's `\b` in front is checked by [`model_ids`].
static MODEL: LazyLock<Regex> =
    LazyLock::new(|| pattern(r"(?:claude-[a-z]+|grok|gpt)-\d(?:[\p{L}\p{N}_.-]*[\p{L}\p{N}_])?"));
static WORD: LazyLock<Regex> = LazyLock::new(|| pattern(r"[\p{L}\p{N}_]"));
static LINK: LazyLock<Regex> = LazyLock::new(|| {
    pattern(concat!(
        r"\]\(<?([^)\s\x1c-\x1f>]+)>?(?:",
        space!(),
        r#"+"[^"]*")?\)"#
    ))
});
static SCHEME: LazyLock<Regex> = LazyLock::new(|| pattern("(?i)^[a-zİı][a-zİı0-9+.-]*:"));
static AGENT: LazyLock<Regex> = LazyLock::new(|| pattern(r#"subagent_type: "([^"]+)""#));
static FENCE: LazyLock<Regex> = LazyLock::new(|| pattern(concat!("^", space!(), "*(```|~~~)")));
static HEADING: LazyLock<Regex> =
    LazyLock::new(|| pattern(concat!("^#{1,6}", space!(), "+(.*?)", space!(), "*$")));
static INLINE_LINK: LazyLock<Regex> = LazyLock::new(|| pattern(r"\[([^\]]*)\]\([^)]*\)"));
static UNSLUGGED: LazyLock<Regex> = LazyLock::new(|| pattern(r"[^\p{L}\p{N}_\s\x1c-\x1f-]"));
static SPACE: LazyLock<Regex> = LazyLock::new(|| pattern(space!()));

/// A string as Python holds it: a file name can hold surrogates.
type Text = Vec<u32>;

/// In the order the report lists them.
#[derive(PartialEq, Eq, PartialOrd, Ord)]
struct Finding {
    id: &'static str,
    path: Text,
    detail: Text,
}

/// Where the script ends in a traceback.
struct Failed(String);

pub fn run(arguments: &[&[u8]]) -> ExitCode {
    let given = match args::parse(arguments, &SPEC) {
        Ok(args::Parsed::Help) => return args::help(HELP),
        Ok(args::Parsed::Values(given)) => given,
        Err((message, argument)) => return args::usage_error(COMMAND, message, argument),
    };
    let fail = |message: String, code: u8| {
        args::warn(&format!("{COMMAND}: error: {message}"));
        ExitCode::from(code)
    };
    let Some(root) = given
        .last()
        .map(|&(_, root)| root)
        .filter(|root| !root.is_empty())
    else {
        return fail("--root is required".to_owned(), args::USAGE);
    };
    let root = pure(root);
    match files::is_dir(&root) {
        Ok(true) => {}
        Ok(false) => {
            let shown = args::printable(root.as_os_str().as_bytes());
            let message = format!("root '{shown}' does not exist or is not a directory");
            return fail(message, args::USAGE);
        }
        Err(path) => return fail(cannot_look(path).0, args::FAILED),
    }
    match check(&root) {
        Ok(findings) => {
            let clean = findings.is_empty();
            let printed = args::print(&pyjson::dumps(&report(findings)));
            if printed == ExitCode::SUCCESS && !clean {
                ExitCode::from(args::FAILED)
            } else {
                printed
            }
        }
        Err(Failed(message)) => fail(message, args::FAILED),
    }
}

fn cannot_look(path: PathBuf) -> Failed {
    let shown = args::printable(path.as_os_str().as_bytes());
    Failed(format!("cannot look at {shown}"))
}

fn report(mut findings: Vec<Finding>) -> Value {
    findings.sort();
    let mut by_id: BTreeMap<&str, usize> = BTreeMap::new();
    for finding in &findings {
        *by_id.entry(finding.id).or_default() += 1;
    }
    let by_id = by_id
        .into_iter()
        .map(|(id, count)| (points(id), Value::count(count)))
        .collect();
    let findings = findings.into_iter().map(|finding| {
        Value::object([
            ("detail", Value::Str(finding.detail)),
            ("id", Value::text(finding.id)),
            ("path", Value::Str(finding.path)),
        ])
    });
    Value::object([
        ("counts", Value::object([("by_id", Value::Object(by_id))])),
        ("findings", Value::Array(findings.collect())),
    ])
}

fn points(text: &str) -> Text {
    text.chars().map(u32::from).collect()
}

fn decoded(name: &[u8]) -> Text {
    pytext::decode(name)
}

/// The pstack directory below `root`, or `root` itself when it is one, and the plugins root.
fn resolve_pstack(root: &Path) -> Result<(PathBuf, PathBuf), Failed> {
    let direct = join(root, b"pstack");
    let is_dir = |path: &Path| files::is_dir(path).map_err(cannot_look);
    if is_dir(&direct)? {
        return Ok((direct, root.to_path_buf()));
    }
    if root.file_name() == Some(OsStr::new("pstack"))
        || is_dir(&join(root, b"skills"))?
        || is_dir(&join(root, b"docs"))?
        || files::is_file(&join(root, b"README.md")).map_err(cannot_look)?
    {
        return Ok((root.to_path_buf(), parent(root)));
    }
    Ok((direct, root.to_path_buf()))
}

/// The names in `directory` that `keep` takes, in Python's order. What can't be listed holds nothing.
fn names(directory: &Path, keep: fn(&Path, &[u8]) -> bool) -> Result<Vec<Vec<u8>>, Failed> {
    if !files::is_dir(directory).map_err(cannot_look)? {
        return Ok(Vec::new());
    }
    let Ok(entries) = fs::read_dir(directory).and_then(Iterator::collect::<io::Result<Vec<_>>>)
    else {
        return Ok(Vec::new());
    };
    let mut names: Vec<Vec<u8>> = entries
        .into_iter()
        .map(|entry| entry.file_name().as_bytes().to_vec())
        .filter(|name| keep(&join(directory, name), name))
        .collect();
    names.sort_by_cached_key(|name| decoded(name));
    Ok(names)
}

fn is_markdown(path: &Path, name: &[u8]) -> bool {
    let lower = String::from_utf8_lossy(name).to_lowercase();
    files::is_file(path) == Ok(true) && lower.ends_with(".md")
}

fn is_skill(path: &Path, _: &[u8]) -> bool {
    files::is_dir(path) == Ok(true) && files::is_file(&join(path, b"SKILL.md")) == Ok(true)
}

/// Each name without its last three characters, the `.md`.
fn stems(names: Vec<Vec<u8>>) -> Vec<Vec<u8>> {
    names
        .into_iter()
        .filter(|name| decoded(name).len() > 3)
        .map(|name| name[..name.len() - 3].to_vec())
        .collect()
}

fn read_text(path: &Path) -> Option<String> {
    let data = fs::read(path).ok()?;
    String::from_utf8(data)
        .ok()
        .map(|text| universal_newlines(&text))
}

/// What the tree holds, for the documents to be held against.
struct Tree {
    pstack: PathBuf,
    skills: Vec<Vec<u8>>,
    playbooks: Vec<Vec<u8>>,
    agents: Vec<Vec<u8>>,
    teamkit: Vec<Vec<u8>>,
    setup: Option<String>,
}

impl Tree {
    fn of(pstack: PathBuf, plugins: &Path) -> Result<Self, Failed> {
        let below = |path: &str| join(&pstack, path.as_bytes());
        let skills = names(&below("skills"), is_skill)?;
        let playbooks = stems(names(&below("skills/poteto-mode/playbooks"), is_markdown)?);
        let agents = stems(names(&below("agents"), is_markdown)?);
        let teamkit = names(&join(plugins, b"cursor-team-kit/skills"), is_skill)?;
        let setup = read_text(&below(SETUP));
        Ok(Self {
            pstack,
            skills,
            playbooks,
            agents,
            teamkit,
            setup,
        })
    }

    fn principles(&self) -> usize {
        self.skills
            .iter()
            .filter(|skill| skill.starts_with(b"principle-"))
            .count()
    }

    /// The counts a claim about `noun` may state.
    fn expected(&self, noun: &str) -> Option<Vec<usize>> {
        let skills = self.skills.len();
        Some(match noun {
            "agents" => vec![self.agents.len()],
            "playbooks" => vec![self.playbooks.len()],
            "principles" => vec![self.principles()],
            "skills" => vec![skills, skills - self.principles()],
            _ => return None,
        })
    }
}

fn check(root: &Path) -> Result<Vec<Finding>, Failed> {
    let mut findings = Vec::new();
    let (pstack, plugins) = resolve_pstack(root)?;
    if !files::is_dir(&pstack).map_err(cannot_look)? {
        let mut detail = points("pstack tree is missing under '");
        detail.extend(decoded(root.as_os_str().as_bytes()));
        detail.push(u32::from('\''));
        findings.push(Finding {
            id: "missing_pstack_tree",
            path: points("pstack"),
            detail,
        });
        return Ok(findings);
    }
    let guides = names(&join(&pstack, b"docs/guide"), is_markdown)?;
    let tree = Tree::of(pstack, &plugins)?;

    let mut docs = vec![b"README.md".to_vec()];
    docs.extend(
        guides
            .into_iter()
            .map(|name| [b"docs/guide/".as_slice(), &name].concat()),
    );
    let mut texts = Vec::new();
    for doc in docs {
        if let Some(body) = read_text(&join(&tree.pstack, &doc)) {
            texts.push((doc, body));
            continue;
        }
        let path = decoded(&doc);
        let (id, mut detail) = if doc == b"README.md" {
            ("missing_readme", points("README.md"))
        } else {
            ("unreadable_doc", path.clone())
        };
        detail.extend(points(" is missing or unreadable"));
        findings.push(Finding { id, path, detail });
    }
    if tree.setup.is_none() {
        findings.push(Finding {
            id: "missing_setup_skill",
            path: points(SETUP),
            detail: points(&format!("{SETUP} is missing or unreadable")),
        });
    }
    let mut anchors = HashMap::new();
    for (doc, body) in &texts {
        let mut found = Document {
            doc,
            body,
            findings: &mut findings,
        };
        found.counts(&tree)?;
        found.slash_commands(&tree);
        found.links(&tree.pstack, &mut anchors)?;
        found.agents(&tree);
        found.models(&tree);
    }
    if let Some((_, readme)) = texts.iter().find(|(doc, _)| doc == b"README.md") {
        inventory(&tree, readme, &mut findings);
    }
    Ok(findings)
}

/// The skills, playbooks and agents the README doesn't link to.
fn inventory(tree: &Tree, readme: &str, findings: &mut Vec<Finding>) {
    let listed = [
        (
            "skill_not_in_readme",
            "list skill ",
            &tree.skills,
            "skills/",
            "/SKILL.md",
        ),
        (
            "playbook_not_in_readme",
            "list playbook ",
            &tree.playbooks,
            "skills/poteto-mode/playbooks/",
            ".md",
        ),
        (
            "agent_not_in_readme",
            "link agent ",
            &tree.agents,
            "agents/",
            ".md",
        ),
    ];
    for (id, verb, names, directory, suffix) in listed {
        for name in names {
            let link = [
                b"(./".as_slice(),
                directory.as_bytes(),
                name,
                suffix.as_bytes(),
                b")",
            ]
            .concat();
            // The README is UTF-8, so a name that isn't can't be in it.
            if std::str::from_utf8(&link).is_ok_and(|link| readme.contains(link)) {
                continue;
            }
            let mut detail = points(&format!("README.md does not {verb}"));
            detail.extend(decoded(name));
            findings.push(Finding {
                id,
                path: points("README.md"),
                detail,
            });
        }
    }
}

/// One document being checked.
struct Document<'a> {
    doc: &'a [u8],
    body: &'a str,
    findings: &'a mut Vec<Finding>,
}

/// Each match of a pattern whose `claim` group is followed by its boundary. The next search starts
/// where the claim ends, so that the boundary can also open the next one.
fn claims<'a>(wanted: &'a Regex, body: &'a str) -> impl Iterator<Item = Captures<'a>> {
    let mut at = 0;
    std::iter::from_fn(move || {
        let found = wanted.captures_at(body, at)?;
        at = found.name("claim")?.end();
        Some(found)
    })
}

/// Model ids that don't start in the middle of a word.
fn model_ids(body: &str) -> impl Iterator<Item = regex::Match<'_>> {
    let mut at = 0;
    std::iter::from_fn(move || {
        loop {
            let found = MODEL.find_at(body, at)?;
            let before = &body[..found.start()];
            let inside = before
                .chars()
                .next_back()
                .is_some_and(|c| WORD.is_match(c.encode_utf8(&mut [0; 4])));
            // Every match starts with an ASCII letter.
            at = if inside {
                found.start() + 1
            } else {
                found.end()
            };
            if !inside {
                return Some(found);
            }
        }
    })
}

/// The value of one decimal digit of any script. The digits of a script are ten in a row, from zero.
fn digit(c: char) -> u64 {
    static DIGIT: LazyLock<Regex> = LazyLock::new(|| pattern(r"^\d$"));
    let is_digit = |point: u32| {
        char::from_u32(point).is_some_and(|c| DIGIT.is_match(c.encode_utf8(&mut [0; 4])))
    };
    let point = u32::from(c);
    let mut first = point;
    while first > 0 && is_digit(first - 1) {
        first -= 1;
    }
    u64::from((point - first) % 10)
}

/// The number a claim states, as digits or in words. `Some(u64::MAX)` for one too large for any count.
fn number(word: &str) -> Result<Option<u64>, Failed> {
    if word.chars().next().is_some_and(|c| !c.is_alphabetic()) {
        if word.chars().count() > MAX_DIGITS {
            return Err(Failed("a count has too many digits".to_owned()));
        }
        let value = word.chars().fold(0u64, |value, c| {
            value.saturating_mul(10).saturating_add(digit(c))
        });
        return Ok(Some(value));
    }
    let lower = word.to_lowercase();
    let mut parts = lower.split('-');
    let first = parts.next().unwrap_or_default();
    let unit = parts.next();
    let small = |word: &str| SMALL.iter().position(|&known| known == word);
    if unit.is_none()
        && let Some(value) = small(first)
    {
        return Ok(Some(value as u64));
    }
    let Some(tens) = TENS.iter().position(|&known| known == first) else {
        return Ok(None);
    };
    let ones = match unit {
        None => Some(0),
        Some(unit) => small(unit).filter(|&ones| ones < 10),
    };
    Ok(ones.map(|ones| ((tens + 2) * 10 + ones) as u64))
}

impl Document<'_> {
    fn line(&self, at: usize) -> usize {
        self.body[..at].matches('\n').count() + 1
    }

    fn report(&mut self, id: &'static str, detail: Text) {
        self.findings.push(Finding {
            id,
            path: decoded(self.doc),
            detail,
        });
    }

    fn at(&mut self, id: &'static str, at: usize, message: &str) {
        let line = self.line(at);
        self.report(id, points(&format!("line {line}: {message}")));
    }

    fn counts(&mut self, tree: &Tree) -> Result<(), Failed> {
        for found in claims(&CLAIM, self.body) {
            let Some(claim) = found.name("claim") else {
                continue;
            };
            let short = found.get(4).is_some();
            if found.get(2).is_none() && !short {
                continue;
            }
            let Some(claimed) = number(&found[3])? else {
                continue;
            };
            let noun = if short {
                "principles".to_owned()
            } else {
                found[5].to_lowercase()
            };
            // The script looks up the noun as written, and crashes on one spelled with `ſ` or `ı`.
            let expected = tree
                .expected(&noun)
                .ok_or_else(|| Failed(format!("no count for '{noun}'")))?;
            if expected.iter().any(|&count| count as u64 == claimed) {
                continue;
            }
            let counts: Vec<String> = expected.iter().map(usize::to_string).collect();
            let message = format!(
                "says \"{}\", but the tree has {}",
                claim.as_str(),
                counts.join(" or ")
            );
            self.at("count_claim_mismatch", claim.start(), &message);
        }
        Ok(())
    }

    fn slash_commands(&mut self, tree: &Tree) {
        let body = self.body;
        for (slash, _) in body.match_indices('/') {
            // What may come before the slash: the start of the text, or one of these.
            let before = body[..slash].chars().next_back();
            let opens = before.is_none_or(|c| {
                matches!(c, '`' | '(' | '|' | '"' | '\'' | '>')
                    || SPACE.is_match(c.encode_utf8(&mut [0; 4]))
            });
            let Some(name) = command(&body[slash + 1..]).filter(|_| opens) else {
                continue;
            };
            // The script's match starts at the character before the slash.
            let at = slash - before.map_or(0, char::len_utf8);
            let is = |list: &[Vec<u8>]| list.iter().any(|known| known == name.as_bytes());
            if is(&tree.skills) {
                continue;
            }
            if let Some((_, now)) = RENAMED.iter().find(|(old, _)| *old == name) {
                let message = format!("names /{name}, which Cursor now ships as /{now}");
                self.at("renamed_slash_command", at, &message);
            } else if !is(&tree.teamkit) && !EXTERNAL.contains(&name) {
                let message = format!(
                    "names /{name}, which no pstack skill, cursor-team-kit skill, or listed built-in provides"
                );
                self.at("unknown_slash_command", at, &message);
            }
        }
    }

    fn links(
        &mut self,
        pstack: &Path,
        anchors: &mut HashMap<PathBuf, BTreeSet<String>>,
    ) -> Result<(), Failed> {
        for found in LINK.captures_iter(self.body) {
            let href = &found[1];
            if SCHEME.is_match(href) {
                continue;
            }
            let at = found.get(0).map_or(0, |whole| whole.start());
            let (target, anchor) = href.split_once('#').unwrap_or((href, ""));
            let rel = if target.is_empty() {
                self.doc.to_vec()
            } else {
                let folder = self.doc.iter().rposition(|&byte| byte == b'/');
                let joined = match folder {
                    Some(end) if !target.starts_with('/') => {
                        [&self.doc[..=end], target.as_bytes()].concat()
                    }
                    _ => target.as_bytes().to_vec(),
                };
                normpath(&joined)
            };
            let from = rel
                .iter()
                .position(|&byte| byte != b'/')
                .unwrap_or(rel.len());
            let candidate = join(pstack, &rel[from..]);
            let there = !candidate.as_os_str().as_bytes().contains(&0)
                && files::stat(&candidate)
                    .map_err(|(path, _)| cannot_look(path))?
                    .is_some();
            if !there {
                let message = format!("links to {href}, which does not exist");
                self.at("dangling_link", at, &message);
                continue;
            }
            let markdown = String::from_utf8_lossy(&rel)
                .to_lowercase()
                .ends_with(".md");
            if anchor.is_empty() || !markdown {
                continue;
            }
            let found = anchors
                .entry(candidate.clone())
                .or_insert_with(|| headings(&candidate));
            if !found.contains(anchor) {
                let line = self.line(at);
                let mut detail = points(&format!("line {line}: links to {href}, but "));
                detail.extend(decoded(&rel));
                detail.extend(points(" has no heading with that anchor"));
                self.report("dangling_anchor", detail);
            }
        }
        Ok(())
    }

    fn agents(&mut self, tree: &Tree) {
        for found in AGENT.captures_iter(self.body) {
            let name = &found[1];
            if tree.agents.iter().any(|agent| agent == name.as_bytes()) {
                continue;
            }
            let at = found.get(0).map_or(0, |whole| whole.start());
            let message =
                format!("names subagent_type \"{name}\", which pstack/agents does not ship");
            self.at("unknown_agent", at, &message);
        }
    }

    /// Model ids and names that `setup-pstack` doesn't use.
    fn models(&mut self, tree: &Tree) {
        let Some(setup) = &tree.setup else {
            return;
        };
        for found in model_ids(self.body) {
            if !setup.contains(found.as_str()) {
                let message = format!(
                    "names model {}, which setup-pstack does not use",
                    found.as_str()
                );
                self.at("unknown_model", found.start(), &message);
            }
        }
        for found in claims(&PROSE, self.body) {
            let Some(claim) = found.name("claim") else {
                continue;
            };
            let family = found[2].to_lowercase();
            let version = &found[3];
            let prefix = if family == "grok" {
                format!("grok-{version}")
            } else {
                format!("claude-{family}-{}", version.replace('.', "-"))
            };
            if !setup.contains(&prefix) {
                let message = format!(
                    "says \"{}\", but setup-pstack has no {prefix} default",
                    claim.as_str()
                );
                self.at("model_prose_mismatch", claim.start(), &message);
            }
        }
    }
}

/// The command a slash starts, from what follows it: a name, after `pstack:` if written so, that no
/// letter, `/`, `<` or `-` carries on.
fn command(after: &str) -> Option<&str> {
    let named = |text: &str| {
        let end = text
            .find(|c: char| !(c.is_ascii_lowercase() || c.is_ascii_digit() || c == '-'))
            .unwrap_or(text.len());
        let next = text[end..].chars().next();
        let carried = next.is_some_and(|c| {
            matches!(c, '/' | '<' | '-') || WORD.is_match(c.encode_utf8(&mut [0; 4]))
        });
        (text.starts_with(|c: char| c.is_ascii_lowercase()) && !carried).then_some(end)
    };
    if let Some(rest) = after.strip_prefix("pstack:")
        && let Some(end) = named(rest)
    {
        return Some(&rest[..end]);
    }
    named(after).map(|end| &after[..end])
}

/// The anchors of a document's headings, numbered when one repeats.
fn headings(path: &Path) -> BTreeSet<String> {
    let mut found = BTreeSet::new();
    let mut seen: HashMap<String, usize> = HashMap::new();
    let Some(text) = read_text(path) else {
        return found;
    };
    let mut fenced = false;
    for line in text.split('\n') {
        if FENCE.is_match(line) {
            fenced = !fenced;
        }
        let Some(heading) = HEADING.captures(line).filter(|_| !fenced) else {
            continue;
        };
        let plain = INLINE_LINK
            .replace_all(&heading[1], "$1")
            .replace(['`', '*'], "");
        let lower = strip(&plain).to_lowercase();
        let slug = UNSLUGGED.replace_all(&lower, "");
        let slug = SPACE.replace_all(&slug, "-").into_owned();
        let repeat = seen.entry(slug.clone()).or_default();
        found.insert(match *repeat {
            0 => slug,
            repeat => format!("{slug}-{repeat}"),
        });
        *repeat += 1;
    }
    found
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn claims_as_pythons_word_boundaries_split_them() {
        let found = |body: &str| {
            claims(&CLAIM, body)
                .map(|found| found["claim"].to_owned())
                .collect::<Vec<_>>()
        };
        assert_eq!(
            found("all 3 skills, the two agents"),
            ["all 3 skills", "the two agents"]
        );
        // The longer reading fails its boundary, so the shorter one counts.
        assert_eq!(found("all skills agentsx"), ["all skills"]);
        assert_eq!(found("e\u{301}4 agents x4 agents"), ["4 agents"]);
    }

    #[test]
    fn numbers_in_digits_and_words() {
        for (word, value) in [
            ("12", Some(12)),
            ("\u{663}\u{664}", Some(34)),
            ("\u{1d7d9}", Some(1)),
            ("Twenty-One", Some(21)),
            ("ninety", Some(90)),
            ("ten", Some(10)),
            ("twenty-ten", None),
            ("one-two", None),
            ("many", None),
        ] {
            assert_eq!(number(word).ok(), Some(value), "{word}");
        }
    }

    #[test]
    fn commands_after_a_slash() {
        for (after, name) in [
            ("alpha.", Some("alpha")),
            ("pstack:alpha ", Some("alpha")),
            ("pstack:alpha_", Some("pstack")),
            ("pstack:9", Some("pstack")),
            ("alpha/b", None),
            ("alpha-", Some("alpha-")),
            ("alphaX", None),
            ("9", None),
        ] {
            assert_eq!(command(after), name, "{after}");
        }
    }

    #[test]
    fn models_that_start_a_word() {
        let found: Vec<_> = model_ids("gpt-5, xgpt-5 claude-opus-4-1. é-grok-4.")
            .map(|found| found.as_str())
            .collect();
        assert_eq!(found, ["gpt-5", "claude-opus-4-1", "grok-4"]);
    }
}
