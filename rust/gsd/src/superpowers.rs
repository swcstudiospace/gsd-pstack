//! The Superpowers overlay as `superpowers_overlay.py` loads it: which worker skills go with a tool.

use std::collections::{BTreeMap, BTreeSet};
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::path::{Path, PathBuf};

use crate::files;
use crate::pyjson::{self, LoadError, Loaded};
use crate::pyread;
use crate::pytext::{self, strip_points};
use crate::tool_registry::{Refusal, field, is_kebab, list, text};

const OVERLAY: &str = "omp-plugin/registry/superpowers.json";
const SWITCH: &str = "GSD_POTETO_SUPERPOWERS";

/// A string as Python holds it.
type Text = Vec<u32>;

pub(crate) struct Overlay {
    skills: BTreeSet<Text>,
    always: Vec<Text>,
    attach: BTreeMap<Text, Vec<Text>>,
    pack: Text,
    precedence: Vec<Text>,
    /// Per-skill `(iron_law, directives)` for the skills the pack holds.
    rows: BTreeMap<Text, (Option<Text>, Vec<Text>)>,
}

impl Overlay {
    /// The worker skills of a tool: its own and then those every worker gets.
    pub(crate) fn skills_for(&self, tool: &[u32]) -> Vec<&[u32]> {
        let mut skills: Vec<&[u32]> = Vec::new();
        let attached = self.attach.get(tool).into_iter().flatten();
        for name in attached.chain(&self.always) {
            if self.skills.contains(name) && !skills.contains(&name.as_slice()) {
                skills.push(name);
            }
        }
        skills
    }
}

fn points(text: &str) -> Text {
    text.chars().map(u32::from).collect()
}

fn join(parts: &[&[u32]]) -> Text {
    parts.concat()
}

/// A string with more than spaces in it.
fn written(value: Option<&Loaded>) -> Option<&[u32]> {
    text(value).filter(|text| !strip_points(text).is_empty())
}

fn one_line(value: &[u32]) -> bool {
    !value.contains(&u32::from('\n'))
}

/// Checks a list of skill names against the skills, and the audience where one is asked.
fn refs(
    label: &[u32],
    names: Option<&Loaded>,
    audience: Option<&str>,
    skills: &BTreeMap<Text, Loaded>,
    errors: &mut Vec<Text>,
) {
    let given = list(names);
    let names: Vec<&[u32]> = given.iter().filter_map(|name| text(Some(name))).collect();
    if given.is_empty() || names.len() != given.len() {
        errors.push(join(&[
            label,
            &points(": must be a non-empty list of skill names"),
        ]));
        return;
    }
    if names.iter().collect::<BTreeSet<_>>().len() != names.len() {
        errors.push(join(&[label, &points(": duplicate skill")]));
    }
    for name in names {
        match (skills.get(name), audience) {
            (None, _) => errors.push(join(&[
                label,
                &points(": unknown skill '"),
                name,
                &points("'"),
            ])),
            (Some(row @ Loaded::Object(_)), Some(audience))
                if text(field(row, "audience")) != Some(points(audience).as_slice()) =>
            {
                errors.push(join(&[
                    label,
                    &points(": '"),
                    name,
                    &points(&format!("' is not a {audience} skill")),
                ]));
            }
            _ => {}
        }
    }
}

/// The breaches of the overlay's shape, without looking at any file.
fn validate(data: &Loaded, document: &[u32]) -> Vec<Text> {
    if !matches!(data, Loaded::Object(_)) {
        return vec![points("overlay: must be a JSON object")];
    }
    let mut errors = Vec::new();
    let say = |errors: &mut Vec<Text>, what: &str| errors.push(points(what));
    // As `!= 1`, which `1.0` passes and `true` is turned away from.
    let one = match field(data, "schema_version") {
        Some(Loaded::Int(digits)) => digits == "1",
        Some(&Loaded::Float(number)) => (number - 1.0).abs() < f64::EPSILON / 4.0,
        _ => false,
    };
    if !one {
        say(&mut errors, "schema_version: must be the integer 1");
    }
    if !matches!(field(data, "enabled"), Some(Loaded::Bool(_))) {
        say(&mut errors, "enabled: must be a boolean");
    }
    if !text(field(data, "pack")).is_some_and(is_kebab) {
        say(&mut errors, "pack: must be a kebab-case directory name");
    }
    let precedence = list(field(data, "precedence"));
    if precedence.is_empty() || !precedence.iter().all(|p| written(Some(p)).is_some()) {
        say(
            &mut errors,
            "precedence: must be a non-empty list of strings",
        );
    }
    let empty = BTreeMap::new();
    let excluded = match field(data, "excluded") {
        Some(Loaded::Object(excluded))
            if excluded.values().all(|why| written(Some(why)).is_some()) =>
        {
            excluded
        }
        _ => {
            say(&mut errors, "excluded: must map skill -> non-empty reason");
            &empty
        }
    };
    let skills = match field(data, "skills") {
        Some(Loaded::Object(skills)) if !skills.is_empty() => skills,
        _ => {
            say(&mut errors, "skills: must be a non-empty object");
            &empty
        }
    };
    for name in pyjson::keys_at(document, &["skills"]) {
        let Some(row) = skills.get(&name) else {
            continue;
        };
        let place = join(&[&points("skills."), &name]);
        let say = |errors: &mut Vec<Text>, what: &str| errors.push(join(&[&place, &points(what)]));
        if !is_kebab(&name) {
            say(&mut errors, ": name must be kebab-case");
        }
        if excluded.contains_key(&name) {
            say(&mut errors, ": also listed under excluded");
        }
        if !matches!(row, Loaded::Object(_)) {
            say(&mut errors, ": must be an object");
            continue;
        }
        let audience = text(field(row, "audience"));
        if !["worker", "orchestrator"]
            .iter()
            .any(|known| audience == Some(points(known).as_slice()))
        {
            say(
                &mut errors,
                ".audience: must be one of worker, orchestrator",
            );
        }
        let law = field(row, "iron_law");
        if !matches!(law, None | Some(Loaded::Null)) && !written(law).is_some_and(one_line) {
            say(&mut errors, ".iron_law: must be null or one line");
        }
        let directives = list(field(row, "directives"));
        let short = |directive: &Loaded| {
            written(Some(directive)).is_some_and(|line| one_line(line) && line.len() <= 300)
        };
        if !(1..=6).contains(&directives.len()) || !directives.iter().all(short) {
            say(
                &mut errors,
                ".directives: 1..6 one-line strings of at most 300 chars",
            );
        }
    }
    let always = field(data, "always");
    if !matches!(always, Some(Loaded::Array(names)) if names.is_empty()) {
        refs(
            &points("always"),
            always,
            Some("worker"),
            skills,
            &mut errors,
        );
    }
    match field(data, "attach") {
        Some(Loaded::Object(attach)) => {
            for tool in pyjson::keys_at(document, &["attach"]) {
                let label = join(&[&points("attach."), &tool]);
                refs(
                    &label,
                    attach.get(&tool),
                    Some("worker"),
                    skills,
                    &mut errors,
                );
            }
        }
        _ => say(&mut errors, "attach: must map tool -> skills"),
    }
    let flow = list(field(data, "flow"));
    if flow.is_empty() {
        say(&mut errors, "flow: must be a non-empty list");
    }
    let mut steps = BTreeSet::new();
    for (index, row) in flow.iter().enumerate() {
        let filled = |key| text(field(row, key)).filter(|value| !value.is_empty());
        let (Some(step), Some(_)) = (filled("step"), filled("tool")) else {
            say(
                &mut errors,
                &format!("flow[{index}]: needs string 'step' and 'tool'"),
            );
            continue;
        };
        if !steps.insert(step) {
            errors.push(join(&[
                &points(&format!("flow[{index}]: duplicate step '")),
                step,
                &points("'"),
            ]));
        }
        let label = points(&format!("flow[{index}].skills"));
        refs(&label, field(row, "skills"), None, skills, &mut errors);
    }
    errors
}

/// `repo / a string that was read`, where the string names a file at all.
fn below(repo: &Path, rest: &[u32]) -> Result<PathBuf, Refusal> {
    let bytes = pytext::encode(rest)
        .ok_or_else(|| Refusal::Broken("a skill name can't be a file name".to_owned()))?;
    Ok(files::join(repo, &bytes))
}

fn broken(path: PathBuf) -> Refusal {
    let shown = path.into_os_string().into_vec();
    Refusal::Broken(format!(
        "cannot look at {}",
        String::from_utf8_lossy(&shown)
    ))
}

/// The overlay and its warnings: no overlay where there is no file, it is switched off or its pack
/// is absent. Skills whose `SKILL.md` is missing are dropped with a warning each.
pub(crate) fn load(repo: &Path) -> Result<(Option<Overlay>, Vec<Text>), Refusal> {
    let path = files::join(repo, OVERLAY.as_bytes());
    if !files::is_file(&path).map_err(broken)? {
        return Ok((None, Vec::new()));
    }
    let unusable = |why: &[u32]| Refusal::Said(join(&[&points(OVERLAY), &points(": "), why]));
    let read = pyread::read_text(&path)
        .map_err(|why| unusable(&join(&[&points("unreadable: "), &why])))?;
    let document = points(&read);
    let data = match pyjson::loads(&document) {
        Ok(data) => data,
        Err(LoadError::Malformed { message, at }) => {
            let why = points(&pyjson::explain(&document, &message, at));
            return Err(unusable(&join(&[&points("unreadable: "), &why])));
        }
        Err(LoadError::TooDeep) => {
            return Err(Refusal::Broken(
                "the overlay is nested too deeply".to_owned(),
            ));
        }
    };
    let errors = validate(&data, &document);
    if !errors.is_empty() {
        return Err(unusable(&errors.join(&points("; ")[..])));
    }
    let off = std::env::var_os(SWITCH).is_some_and(|value| {
        let value = pytext::decode(value.as_os_str().as_bytes());
        let value: String = strip_points(&value)
            .iter()
            .map(|&point| char::from_u32(point).unwrap_or('?'))
            .collect();
        ["0", "off", "false", "no"].contains(&value.to_lowercase().as_str())
    });
    if off || !matches!(field(&data, "enabled"), Some(Loaded::Bool(true))) {
        return Ok((None, Vec::new()));
    }
    let pack = text(field(&data, "pack")).unwrap_or_default();
    let shelf = join(&[pack, &points("/skills")]);
    if !files::is_dir(&below(repo, &shelf)?).map_err(broken)? {
        let warning = join(&[
            &points("superpowers pack not found at "),
            &shelf,
            &points("; continuing with plain GSD-Core"),
        ]);
        return Ok((None, vec![warning]));
    }
    let mut skills = BTreeSet::new();
    let mut warnings = Vec::new();
    if let Some(Loaded::Object(written)) = field(&data, "skills") {
        for name in written.keys() {
            let file = join(&[&shelf, &points("/"), name, &points("/SKILL.md")]);
            if files::is_file(&below(repo, &file)?).map_err(broken)? {
                skills.insert(name.clone());
            } else {
                warnings.push(join(&[
                    &points("superpowers skill '"),
                    name,
                    &points("' missing from the pack; dropped from the overlay"),
                ]));
            }
        }
    }
    let names = |value: Option<&Loaded>| -> Vec<Text> {
        list(value)
            .iter()
            .filter_map(|name| text(Some(name)).map(<[u32]>::to_vec))
            .collect()
    };
    let attach = match field(&data, "attach") {
        Some(Loaded::Object(attach)) => attach
            .iter()
            .map(|(tool, listed)| (tool.clone(), names(Some(listed))))
            .collect(),
        _ => BTreeMap::new(),
    };
    let rows = match field(&data, "skills") {
        Some(Loaded::Object(written)) => written
            .iter()
            .filter(|(name, _)| skills.contains(*name))
            .map(|(name, row)| {
                let iron = match field(row, "iron_law") {
                    Some(Loaded::Str(value)) => Some(value.clone()),
                    _ => None,
                };
                let directives = list(field(row, "directives"))
                    .iter()
                    .filter_map(|directive| text(Some(directive)).map(<[u32]>::to_vec))
                    .collect();
                (name.clone(), (iron, directives))
            })
            .collect(),
        _ => BTreeMap::new(),
    };
    let overlay = Overlay {
        skills,
        always: names(field(&data, "always")),
        attach,
        pack: pack.to_vec(),
        precedence: list(field(&data, "precedence"))
            .iter()
            .filter_map(|rule| text(Some(rule)).map(<[u32]>::to_vec))
            .collect(),
        rows,
    };
    Ok((Some(overlay), warnings))
}

/// A string as it is printed: surrogates stand in as U+FFFD.
fn show(text: &[u32]) -> String {
    text.iter()
        .map(|&point| char::from_u32(point).unwrap_or('\u{fffd}'))
        .collect()
}

/// The `---` frontmatter of a `SKILL.md`, as `superpowers_overlay._frontmatter` reads it.
fn frontmatter(text: &str) -> BTreeMap<String, String> {
    let mut lines = text.lines();
    let Some(first) = lines.next() else {
        return BTreeMap::new();
    };
    if first.trim() != "---" {
        return BTreeMap::new();
    }
    let mut out = BTreeMap::new();
    for line in lines {
        if line.trim() == "---" {
            break;
        }
        if let Some((key, value)) = line.split_once(':') {
            let value = value.trim().trim_matches('"').trim_matches('\'');
            out.insert(key.trim().to_owned(), value.to_owned());
        }
    }
    out
}

/// `re.sub(r"^use when\s+", "", description, flags=re.I)`.
fn use_when(description: &str) -> String {
    let lowered = description.to_lowercase();
    if let Some(rest) = lowered.strip_prefix("use when")
        && rest.chars().next().is_some_and(char::is_whitespace)
    {
        return description[8..].trim_start().to_owned();
    }
    description.to_owned()
}

/// `superpowers_overlay.render`: the brief section for a tool; empty when nothing
/// applies. A `SKILL.md` that can't be read says what Python's `OSError` says.
pub(crate) fn render(repo: &Path, overlay: &Option<Overlay>, tool: &str) -> Result<String, String> {
    let Some(overlay) = overlay else {
        return Ok(String::new());
    };
    let names = overlay.skills_for(&points(tool));
    if names.is_empty() {
        return Ok(String::new());
    }
    let pack = show(&overlay.pack);
    let mut lines: Vec<String> = vec![
        "## Superpowers discipline".to_owned(),
        String::new(),
        format!("superpowers-applied: {tool}"),
        String::new(),
    ];
    for rule in &overlay.precedence {
        lines.push(format!("- {}", show(rule)));
    }
    for name in names {
        let name_text = show(name);
        let rel = format!("{pack}/skills/{name_text}/SKILL.md");
        let path = below(repo, &points(&rel))
            .map_err(|_| "a skill name can't be a file name".to_owned())?;
        let text = pyread::read_text(&path).map_err(|said| show(&said))?;
        let description = frontmatter(&text)
            .get("description")
            .cloned()
            .unwrap_or_default();
        let use_ = use_when(&description);
        lines.push(String::new());
        lines.push(format!("### {name_text}"));
        lines.push(format!(
            "Source: {rel} (read it in full when the step applies)"
        ));
        if !use_.is_empty() {
            lines.push(format!("Use when: {use_}"));
        }
        if let Some((iron, directives)) = overlay.rows.get(name) {
            if let Some(iron) = iron
                && !iron.is_empty()
            {
                lines.push(format!("Iron law: {}", show(iron)));
            }
            for directive in directives {
                lines.push(format!("- {}", show(directive)));
            }
        }
    }
    Ok(lines.join("\n") + "\n")
}
