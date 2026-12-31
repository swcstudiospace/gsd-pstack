//! The tool registry as `tool_registry.py` loads and checks it, for the ports that read it.

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::os::unix::ffi::OsStrExt;
use std::path::Path;

use crate::pyint::Int;
use crate::pyjson::{self, LoadError, Loaded};
use crate::pyread;
use crate::pyregex;
use crate::pytext::{self, strip_points};

/// A string as Python holds it.
type Text = Vec<u32>;

/// What a port needs of one tool of a registry that passed every check.
pub(crate) struct Tool {
    pub(crate) workflow: Text,
    pub(crate) state_dir: Text,
    pub(crate) playbooks: Vec<Text>,
    pub(crate) artefacts: Vec<Text>,
    pub(crate) ww_task: Option<Text>,
}

/// Why there are no tools.
pub(crate) enum Refusal {
    /// What the script's `ValueError` says.
    Said(Text),
    /// The script ends in a traceback, or the port can't tell what it would say.
    Broken(String),
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Kind {
    String,
    Integer,
    Array,
    Object,
    Null,
}

enum Items {
    Any,
    Each(&'static Rule),
    /// One rule for each place.
    Placed(&'static [Rule]),
}

/// One node of the registry's schema, with the keys that the schema uses and no others.
struct Rule {
    kinds: &'static [Kind],
    choices: &'static [&'static str],
    /// `minLength: 1`
    filled: bool,
    /// `pattern`: a kebab-case name.
    name: bool,
    /// `minimum: 1`
    positive: bool,
    least: usize,
    most: Option<usize>,
    items: Items,
    required: &'static [&'static str],
    properties: &'static [(&'static str, Rule)],
}

const ANY: Rule = Rule {
    kinds: &[],
    choices: &[],
    filled: false,
    name: false,
    positive: false,
    least: 0,
    most: None,
    items: Items::Any,
    required: &[],
    properties: &[],
};
const STRING: Rule = Rule {
    kinds: &[Kind::String],
    ..ANY
};
const FILLED: Rule = Rule {
    filled: true,
    ..STRING
};
const NAMED: Rule = Rule {
    name: true,
    ..STRING
};
const OPTIONAL: Rule = Rule {
    kinds: &[Kind::String, Kind::Null],
    ..ANY
};
const COUNT: Rule = Rule {
    kinds: &[Kind::Integer],
    positive: true,
    ..ANY
};
const OBJECT: Rule = Rule {
    kinds: &[Kind::Object],
    ..ANY
};
const STRINGS: Rule = Rule {
    kinds: &[Kind::Array],
    items: Items::Each(&STRING),
    ..ANY
};

const CUE: Rule = Rule {
    kinds: &[Kind::Array],
    least: 3,
    most: Some(3),
    items: Items::Placed(&[FILLED, COUNT, NAMED]),
    ..ANY
};

const TOOL: Rule = Rule {
    required: &[
        "name",
        "kind",
        "suite_entry",
        "workflow",
        "subagent",
        "skills",
        "cues",
        "verification",
        "termination",
        "failure",
        "coverage",
        "entry_point",
        "state_dir",
    ],
    properties: &[
        ("name", NAMED),
        (
            "kind",
            Rule {
                choices: &["gsd", "swarm", "task"],
                ..STRING
            },
        ),
        ("suite_entry", OPTIONAL),
        ("workflow", FILLED),
        ("subagent", FILLED),
        ("skills", STRINGS),
        (
            "cues",
            Rule {
                kinds: &[Kind::Array],
                items: Items::Each(&CUE),
                ..ANY
            },
        ),
        (
            "verification",
            Rule {
                required: &["playbooks", "artefacts", "done_check", "ww_task"],
                properties: &[
                    ("playbooks", STRINGS),
                    ("artefacts", STRINGS),
                    ("done_check", FILLED),
                    ("ww_task", OPTIONAL),
                    ("ww_note", STRING),
                ],
                ..OBJECT
            },
        ),
        ("termination", FILLED),
        ("failure", FILLED),
        (
            "coverage",
            Rule {
                choices: &[
                    "covered",
                    "ww-task",
                    "host-conditional",
                    "refuse-when-absent",
                ],
                ..STRING
            },
        ),
        (
            "entry_point",
            Rule {
                required: &["type", "ref"],
                properties: &[
                    (
                        "type",
                        Rule {
                            choices: &["code", "contract"],
                            ..STRING
                        },
                    ),
                    ("ref", FILLED),
                ],
                ..OBJECT
            },
        ),
        ("state_dir", FILLED),
    ],
    ..OBJECT
};

const REGISTRY: Rule = Rule {
    required: &["registry_version", "tools"],
    properties: &[
        ("registry_version", COUNT),
        ("programme", STRING),
        (
            "cue_namespace",
            Rule {
                required: &["version", "governed_by", "families"],
                properties: &[
                    ("version", COUNT),
                    ("governed_by", FILLED),
                    ("families", OBJECT),
                ],
                ..OBJECT
            },
        ),
        (
            "tools",
            Rule {
                kinds: &[Kind::Array],
                least: 1,
                items: Items::Each(&TOOL),
                ..ANY
            },
        ),
    ],
    ..OBJECT
};

fn points(text: &str) -> Text {
    text.chars().map(u32::from).collect()
}

/// A message put together from text written here and strings read from the registry.
fn join(parts: &[&[u32]]) -> Text {
    parts.concat()
}

fn quoted(text: &[u32]) -> Text {
    let mut out = Vec::new();
    pyread::quote(text, &mut out);
    out
}

/// `^[a-z0-9]+(-[a-z0-9]+)*$`, where `$` also stands before a last line end.
pub(crate) fn is_kebab(text: &[u32]) -> bool {
    let text = text.strip_suffix(&[u32::from(b'\n')]).unwrap_or(text);
    text.split(|&point| point == u32::from(b'-')).all(|part| {
        !part.is_empty()
            && part.iter().all(|&point| {
                u8::try_from(point).is_ok_and(|c| c.is_ascii_lowercase() || c.is_ascii_digit())
            })
    })
}

pub(crate) fn field<'a>(value: &'a Loaded, name: &str) -> Option<&'a Loaded> {
    match value {
        Loaded::Object(entries) => entries.get(&points(name)),
        _ => None,
    }
}

pub(crate) fn text(value: Option<&Loaded>) -> Option<&[u32]> {
    match value {
        Some(Loaded::Str(text)) => Some(text),
        _ => None,
    }
}

pub(crate) fn list(value: Option<&Loaded>) -> &[Loaded] {
    match value {
        Some(Loaded::Array(items)) => items,
        _ => &[],
    }
}

fn texts(value: Option<&Loaded>) -> Vec<Text> {
    list(value)
        .iter()
        .filter_map(|item| text(Some(item)).map(<[u32]>::to_vec))
        .collect()
}

/// An `int` that Python would compare, from the digits that `json.loads` read.
pub(crate) fn integer(value: Option<&Loaded>) -> Option<Int> {
    match value {
        Some(Loaded::Int(digits)) => Int::read(digits.as_bytes()),
        _ => None,
    }
}

fn check(value: &Loaded, rule: &Rule, path: &str, errors: &mut Vec<Text>) {
    let (kind, shown) = match value {
        Loaded::Null => (Some(Kind::Null), "NoneType"),
        Loaded::Bool(_) => (None, "bool"),
        Loaded::Int(_) => (Some(Kind::Integer), "int"),
        Loaded::Float(_) => (None, "float"),
        Loaded::Str(_) => (Some(Kind::String), "str"),
        Loaded::Array(_) => (Some(Kind::Array), "list"),
        Loaded::Object(_) => (Some(Kind::Object), "dict"),
    };
    if !rule.kinds.is_empty() && !kind.is_some_and(|kind| rule.kinds.contains(&kind)) {
        let word = |kind: &Kind| match kind {
            Kind::String => "string",
            Kind::Integer => "integer",
            Kind::Array => "array",
            Kind::Object => "object",
            Kind::Null => "null",
        };
        let wanted = match rule.kinds {
            [one] => word(one).to_owned(),
            several => listed(several.iter().map(word)),
        };
        errors.push(points(&format!(
            "{path}: expected type {wanted}, got {shown}"
        )));
        return;
    }
    let say = |errors: &mut Vec<Text>, what: &str| errors.push(points(&format!("{path}: {what}")));
    if let Loaded::Str(written) = value {
        if !rule.choices.is_empty() && !rule.choices.iter().any(|choice| *written == points(choice))
        {
            let choices = listed(rule.choices.iter().copied());
            errors.push(join(&[
                &points(&format!("{path}: ")),
                &quoted(written),
                &points(&format!(" not in {choices}")),
            ]));
        }
        if rule.filled && written.is_empty() {
            say(errors, "shorter than minLength 1");
        }
        if rule.name && !is_kebab(written) {
            errors.push(join(&[
                &points(&format!("{path}: ")),
                &quoted(written),
                &points(" does not match ^[a-z0-9]+(-[a-z0-9]+)*$"),
            ]));
        }
    }
    if rule.positive
        && let Some(number) = integer(Some(value))
        && number < Int::from(1)
    {
        say(errors, &format!("{number} below minimum 1"));
    }
    if let Loaded::Array(items) = value {
        if items.len() < rule.least {
            say(errors, &format!("fewer than minItems {}", rule.least));
        }
        if let Some(most) = rule.most.filter(|&most| items.len() > most) {
            say(errors, &format!("more than maxItems {most}"));
        }
        for (index, item) in items.iter().enumerate() {
            let of_item = match rule.items {
                Items::Any => None,
                Items::Each(rule) => Some(rule),
                Items::Placed(rules) => rules.get(index),
            };
            if let Some(rule) = of_item {
                check(item, rule, &format!("{path}[{index}]"), errors);
            }
        }
    }
    if let Loaded::Object(entries) = value {
        for key in rule.required {
            if !entries.contains_key(&points(key)) {
                say(errors, &format!("missing required field '{key}'"));
            }
        }
        for (key, rule) in rule.properties {
            if let Some(item) = entries.get(&points(key)) {
                check(item, rule, &format!("{path}.{key}"), errors);
            }
        }
    }
}

/// `str` of a list of these words.
fn listed<'a>(words: impl Iterator<Item = &'a str>) -> String {
    let words: Vec<String> = words.map(|word| format!("'{word}'")).collect();
    format!("[{}]", words.join(", "))
}

/// The weights each well-formed cue family allows.
fn families(
    namespace: &Loaded,
    document: &[u32],
    errors: &mut Vec<Text>,
) -> BTreeMap<Text, Vec<u8>> {
    let mut families = BTreeMap::new();
    if integer(field(namespace, "version")).is_some_and(|version| version != Int::from(1)) {
        let got = integer(field(namespace, "version")).map(|version| version.to_string());
        errors.push(points(&format!(
            "cue_namespace.version: must be 1 (got {})",
            got.unwrap_or_default()
        )));
    }
    if text(field(namespace, "governed_by")).is_none_or(|by| strip_points(by).is_empty()) {
        errors.push(points(
            "cue_namespace.governed_by: must be a non-empty string",
        ));
    }
    let Some(Loaded::Object(written)) = field(namespace, "families") else {
        return families;
    };
    if written.is_empty() {
        errors.push(points("cue_namespace.families: must be a non-empty object"));
        return families;
    }
    // In the order the file lists them, as a `dict` does.
    for family in pyjson::keys_at(document, &["cue_namespace", "families"]) {
        let Some(spec) = written.get(&family) else {
            continue;
        };
        let label = join(&[&points("cue_namespace.families."), &family]);
        let say = |errors: &mut Vec<Text>, what: &str| {
            errors.push(join(&[&label, &points(what)]));
        };
        if !is_kebab(&family) {
            say(errors, ": family name must be kebab-case");
        }
        let Loaded::Object(entries) = spec else {
            say(errors, ": must be an object");
            continue;
        };
        let extra: Vec<&[u32]> = entries
            .keys()
            .map(Vec::as_slice)
            .filter(|key| *key != points("description") && *key != points("weights"))
            .collect();
        if !extra.is_empty() {
            let extra = extra.join(&points(", ")[..]);
            say_with(errors, &label, ": unknown key(s): ", &extra);
        }
        let described = text(field(spec, "description"))
            .is_some_and(|d| !strip_points(d).is_empty() && d.len() <= 200);
        if !described {
            say(
                errors,
                ".description: must be a non-empty string of at most 200 characters",
            );
        }
        let weights: Option<Vec<u8>> = list(field(spec, "weights"))
            .iter()
            .map(|weight| match weight {
                Loaded::Int(digits) => digits.parse().ok().filter(|w| (2..=5).contains(w)),
                _ => None,
            })
            .collect();
        let weights = weights.filter(|weights| {
            !weights.is_empty() && weights.iter().collect::<BTreeSet<_>>().len() == weights.len()
        });
        match weights {
            Some(weights) => {
                families.insert(family, weights);
            }
            None => say(
                errors,
                ".weights: must be a non-empty list of unique integers in 2..5",
            ),
        }
    }
    families
}

fn say_with(errors: &mut Vec<Text>, label: &[u32], what: &str, rest: &[u32]) {
    errors.push(join(&[label, &points(what), rest]));
}

/// Every breach of the contract in a parsed registry.
fn validate(data: &Loaded, document: &[u32]) -> Result<Vec<Text>, Refusal> {
    let mut errors = Vec::new();
    check(data, &REGISTRY, "registry", &mut errors);
    if !errors.is_empty() {
        return Ok(errors);
    }
    let namespace = field(data, "cue_namespace");
    let families = namespace.map_or_else(BTreeMap::new, |namespace| {
        families(namespace, document, &mut errors)
    });
    let mut names = BTreeSet::new();
    let mut claims: BTreeMap<&[u32], &[u32]> = BTreeMap::new();
    let mut owners: BTreeMap<&[u32], &[u32]> = BTreeMap::new();
    let mut used = BTreeSet::new();
    for tool in list(field(data, "tools")) {
        let name = text(field(tool, "name")).unwrap_or_default();
        let label = join(&[&points("tool "), &quoted(name)]);
        if !names.insert(name) {
            say_with(&mut errors, &label, ": duplicate tool name", &[]);
        }
        if let Some(entry) = text(field(tool, "suite_entry")) {
            if let Some(claimed) = claims.get(entry) {
                errors.push(join(&[
                    &label,
                    &points(": suite_entry "),
                    &quoted(entry),
                    &points(" already claimed by "),
                    &quoted(claimed),
                ]));
            }
            claims.insert(entry, name);
        }
        let verification = field(tool, "verification");
        let part = |key| verification.and_then(|verification| field(verification, key));
        let playbooks = list(part("playbooks"));
        let mut seen = BTreeSet::new();
        for playbook in playbooks.iter().filter_map(|item| text(Some(item))) {
            if !seen.insert(playbook) {
                errors.push(join(&[
                    &label,
                    &points(": verification.playbooks lists "),
                    &quoted(playbook),
                    &points(" more than once"),
                ]));
            }
        }
        let task = text(part("ww_task")).is_some_and(|task| !task.is_empty());
        let coverage = text(field(tool, "coverage")).unwrap_or_default();
        let covers = |word: &str| coverage == points(word);
        if playbooks.is_empty() && list(part("artefacts")).is_empty() && !task {
            say_with(
                &mut errors,
                &label,
                ": verification declares no leg (need a playbook, artefact or WW task)",
                &[],
            );
        }
        if covers("ww-task") && !task {
            say_with(
                &mut errors,
                &label,
                ": coverage 'ww-task' requires verification.ww_task",
                &[],
            );
        }
        if task
            && !["ww-task", "host-conditional", "refuse-when-absent"]
                .iter()
                .any(|word| covers(word))
        {
            errors.push(join(&[
                &label,
                &points(": verification.ww_task set but coverage is "),
                &quoted(coverage),
                &points(
                    " (a WW-covered leg must declare coverage ww-task, host-conditional or \
                     refuse-when-absent)",
                ),
            ]));
        }
        let state_dir = text(field(tool, "state_dir")).unwrap_or_default();
        let own = join(&[&points(".gsd/"), name]);
        if state_dir != own {
            errors.push(join(&[
                &label,
                &points(": state_dir must be '"),
                &own,
                &points("' (got "),
                &quoted(state_dir),
                &points("); run state is Core-owned under .gsd/ only (Phase 3 boundary map)"),
            ]));
        }
        let cues = list(field(tool, "cues"));
        if !cues.is_empty() && namespace.is_none() {
            say_with(
                &mut errors,
                &label,
                ": declares cues but registry has no cue_namespace",
                &[],
            );
        }
        for cue in cues {
            // The schema has made each cue a pattern, a weight and a family.
            let [pattern, weight, family] = list(Some(cue)) else {
                continue;
            };
            let pattern = text(Some(pattern)).unwrap_or_default();
            if pyregex::compiles(pattern).is_none() {
                let shown = pytext::encode(&quoted(pattern)).unwrap_or_default();
                return Err(Refusal::Broken(format!(
                    "can't tell whether Python's re takes the cue pattern {}",
                    String::from_utf8_lossy(&shown)
                )));
            }
            match owners.get(pattern) {
                Some(owner) => errors.push(join(&[
                    &label,
                    &points(": cue pattern "),
                    &quoted(pattern),
                    &points(" is already allocated to tool "),
                    &quoted(owner),
                ])),
                None => {
                    owners.insert(pattern, name);
                }
            }
            let family = text(Some(family)).unwrap_or_default();
            used.insert(family);
            if namespace.is_none() {
                continue;
            }
            let Some(allowed) = families.get(family) else {
                errors.push(join(&[
                    &label,
                    &points(": cue family "),
                    &quoted(family),
                    &points(" is not in the governed cue_namespace"),
                ]));
                continue;
            };
            if let Loaded::Int(weight) = weight
                && !weight.parse().is_ok_and(|weight| allowed.contains(&weight))
            {
                let allowed: Vec<String> = allowed.iter().map(u8::to_string).collect();
                errors.push(join(&[
                    &label,
                    &points(&format!(": cue weight {weight} is not allowed by family ")),
                    &quoted(family),
                    &points(&format!(" (allowed: [{}])", allowed.join(", "))),
                ]));
            }
        }
        let entry = field(tool, "entry_point");
        if let Some(reference) = text(entry.and_then(|entry| field(entry, "ref")))
            && reference.first() == Some(&u32::from('#'))
        {
            errors.push(join(&[
                &label,
                &points(": entry_point.ref "),
                &quoted(reference),
                &points(" has an anchor but no file"),
            ]));
        }
    }
    for family in families
        .keys()
        .filter(|family| !used.contains(family.as_slice()))
    {
        errors.push(join(&[
            &points("cue_namespace.families."),
            family,
            &points(": not allocated to any cue"),
        ]));
    }
    Ok(errors)
}

/// The tools of a registry file by name, or what keeps it from being used.
pub(crate) fn load(path: &Path) -> Result<BTreeMap<Text, Tool>, Refusal> {
    let shown = pytext::decode(path.as_os_str().as_bytes());
    let data = fs::read(path).map_err(|error| {
        Refusal::Said(join(&[
            &points("registry unreadable: "),
            &shown,
            &points(": "),
            &pyread::os_error(&error, path),
        ]))
    })?;
    // A file that isn't UTF-8 isn't an `OSError`, so only the decoder's own words are said.
    let document = points(&pyread::decode(&data).map_err(Refusal::Said)?);
    let data = match pyjson::loads(&document) {
        Ok(data) => data,
        Err(LoadError::Malformed { message, at }) => {
            return Err(Refusal::Said(join(&[
                &points("registry is not valid JSON: "),
                &shown,
                &points(": "),
                &points(&pyjson::explain(&document, &message, at)),
            ])));
        }
        Err(LoadError::TooDeep) => {
            return Err(Refusal::Broken(
                "the registry is nested too deeply".to_owned(),
            ));
        }
    };
    let errors = validate(&data, &document)?;
    if !errors.is_empty() {
        let mut message = points("registry failed validation:");
        for error in errors {
            message.extend(points("\n  "));
            message.extend(error);
        }
        return Err(Refusal::Said(message));
    }
    let tools = list(field(&data, "tools")).iter().map(|tool| {
        let verification = field(tool, "verification");
        let part = |key| verification.and_then(|verification| field(verification, key));
        let of = |key| text(field(tool, key)).unwrap_or_default().to_vec();
        let read = Tool {
            workflow: of("workflow"),
            state_dir: of("state_dir"),
            playbooks: texts(part("playbooks")),
            artefacts: texts(part("artefacts")),
            ww_task: text(part("ww_task")).map(<[u32]>::to_vec),
        };
        (of("name"), read)
    });
    Ok(tools.collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn names_as_the_pattern_matches_them() {
        for name in ["a", "a-1-b", "x\n"] {
            assert!(is_kebab(&points(name)), "{name:?}");
        }
        for name in ["", "-a", "a-", "a--b", "A", "a_b", "a\n\n"] {
            assert!(!is_kebab(&points(name)), "{name:?}");
        }
    }

    #[test]
    fn the_repository_registry_passes() {
        let path =
            Path::new(env!("CARGO_MANIFEST_DIR")).join("../../omp-plugin/registry/tools.json");
        let tools = load(&path);
        assert!(tools.is_ok_and(|tools| !tools.is_empty()));
    }
}
