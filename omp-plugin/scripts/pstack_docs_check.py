#!/usr/bin/env python3
"""Read-only pstack docs/tree consistency check (v6 pstack-docs-check).

Ports upstream ``plugins/scripts/check-pstack-docs.mjs`` (reimplemented
in Python, stdlib-only): walk the pstack tree (skills, playbooks,
agents) and check what ``pstack/README.md`` and ``pstack/docs/guide/``
say about it -- slash commands, relative links and anchors, README
inventory tables, numeric count claims, ``subagent_type`` names, and
model ids/prose against ``skills/setup-pstack/SKILL.md``.

``--root`` names the plugins root (containing ``pstack/``); the pstack
directory itself is also accepted (named ``pstack``, or holding
``skills/``). When ``--root`` is the pstack tree its parent is the
plugins root, where ``cursor-team-kit/skills`` is looked up.

Findings (exit 1): dangling links/anchors, unknown or renamed
(``/babysit``) slash commands, count claims disagreeing with the tree,
unknown ``subagent_type`` names, model ids/prose setup-pstack does not
use, and skills/playbooks/agents missing from the README inventory.
Markdown suffix matching is same-case (``name.lower()`` vs ``".md"``),
so an uppercase ``.MD`` file counts as a doc.

Output ``{"counts": {"by_id": {...}}, "findings": [...]}``; findings
``{"detail", "id", "path"}`` sorted by ``(id, path, detail)``.

Exit codes: 0 = no findings, 1 = findings, 2 = usage error. JSON on
stdout for 0/1, errors on stderr for 2. ``--self-test`` uses tempfile
fixtures. Read-only outside ``--self-test`` temp dirs.
"""

from __future__ import annotations

import argparse
import json
import posixpath
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

GUIDE = "docs/guide"
SETUP_REL = "skills/setup-pstack/SKILL.md"
EXTERNAL = frozenset(
    ["add-plugin", "autopilot", "create-skill", "in-cloud", "loop", "plugin"]
)
RENAMED = {"babysit": "autopilot"}
SMALL = (
    "zero one two three four five six seven eight nine ten eleven twelve "
    "thirteen fourteen fifteen sixteen seventeen eighteen nineteen"
).split(" ")
TENS = ["", "", "twenty", "thirty", "forty", "fifty",
        "sixty", "seventy", "eighty", "ninety"]
CLAIM_RE = re.compile(
    r"\b(?:(all|has|of|ships|the|with) )?(\d+|[a-z]+(?:-[a-z]+)?) "
    r"(short )?(skills|principles|playbooks|agents)\b",
    re.IGNORECASE,
)
SLASH_RE = re.compile(
    r"(?:^|[\s`(\|\"'>])/(?:pstack:)?([a-z][a-z0-9-]*)(?![\w/\x3c-])",
    re.MULTILINE,
)
LINK_RE = re.compile(r"\]\(\x3c?([^)\s>]+)\>?(?:\s+\"[^\"]*\")?\)")
AGENT_RE = re.compile(r'subagent_type: "([^"]+)"')
MODEL_ID_RE = re.compile(r"\b(?:claude-[a-z]+|grok|gpt)-\d(?:[\w.-]*\w)?")
MODEL_PROSE_RE = re.compile(
    r"\b(opus|sonnet|grok) (\d+(?:\.\d+)?)\b", re.IGNORECASE
)
SKILL_LINK_RE = re.compile(r"^skills/([^/]+)/SKILL\.md$")
SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)
def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _is_markdown_file(path: Path) -> bool:
    try:
        return path.is_file() and path.name.lower().endswith(".md")
    except OSError:
        return False


def _is_skill(path: Path) -> bool:
    try:
        return path.is_dir() and (path / "SKILL.md").is_file()
    except OSError:
        return False


def _names(directory: Path, keep: Callable[[Path], bool]) -> list[str]:
    if not directory.is_dir():
        return []
    try:
        entries = list(directory.iterdir())
    except OSError:
        return []
    return sorted(e.name for e in entries if keep(e))


def _to_number(word: str) -> int | None:
    if word.isdigit():
        return int(word)
    parts = word.lower().split("-")
    tens = parts[0]
    if len(parts) == 1 and tens in SMALL:
        return SMALL.index(tens)
    if tens not in TENS:
        return None
    unit = parts[1] if len(parts) > 1 else None
    if unit is None:
        ones = 0
    elif unit in SMALL:
        ones = SMALL.index(unit)
    else:
        ones = -1
    if TENS.index(tens) > 1 and ones >= 0 and 10 > ones:
        return TENS.index(tens) * 10 + ones
    return None


def _anchors_for(candidate: Path, cache: dict[str, set[str]]) -> set[str]:
    key = str(candidate)
    if key in cache:
        return cache[key]
    found = set()
    seen: dict[str, int] = {}
    text = _read_text(candidate)
    if text is not None:
        fenced = False
        for line in text.split("\n"):
            if re.match(r"\s*(```|~~~)", line):
                fenced = not fenced
            if fenced:
                continue
            heading = re.match(r"^#{1,6}\s+(.*?)\s*$", line)
            if not heading:
                continue
            plain = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading.group(1))
            plain = plain.replace("`", "").replace("*", "")
            slug = re.sub(r"[^\w\s-]", "", plain.strip().lower())
            slug = re.sub(r"\s", "-", slug)
            repeat = seen.get(slug, 0)
            seen[slug] = repeat + 1
            found.add(slug + "-" + str(repeat) if repeat else slug)
    cache[key] = found
    return found
def _resolve_pstack(root: Path) -> tuple[Path, Path]:
    direct = root / "pstack"
    if direct.is_dir():
        return direct, root
    if (root.name == "pstack" or (root / "skills").is_dir()
            or (root / "docs").is_dir()
            or (root / "README.md").is_file()):
        return root, root.parent
    return direct, root


def _payload(findings: list[dict[str, str]]) -> dict[str, Any]:
    ordered = sorted(
        findings, key=lambda f: (f["id"], f["path"], f["detail"])
    )
    by_id: dict[str, int] = {}
    for finding in ordered:
        by_id[finding["id"]] = by_id.get(finding["id"], 0) + 1
    return {"counts": {"by_id": by_id}, "findings": ordered}


def _stems(names: list[str]) -> list[str]:
    return [name[:-3] for name in names if len(name) > 3]


def check_docs(root: Path) -> dict[str, Any]:
    """Return the pstack-docs-check payload for one plugins root."""
    findings: list[dict[str, str]] = []

    def fail(fid: str, path: str, detail: str) -> None:
        findings.append({"detail": detail, "id": fid, "path": path})

    pstack, plugins_root = _resolve_pstack(root)
    if not pstack.is_dir():
        fail("missing_pstack_tree", "pstack",
             "pstack tree is missing under '" + root.as_posix() + "'")
        return _payload(findings)

    skills = _names(pstack / "skills", _is_skill)
    principles = [s for s in skills if s.startswith("principle-")]
    commands = [s for s in skills if not s.startswith("principle-")]
    playbooks = _stems(_names(
        pstack / "skills" / "poteto-mode" / "playbooks",
        _is_markdown_file,
    ))
    agents = _stems(_names(pstack / "agents", _is_markdown_file))
    teamkit = _names(
        plugins_root / "cursor-team-kit" / "skills", _is_skill
    )
    guide_rels = [
        GUIDE + "/" + name
        for name in _names(pstack / "docs" / "guide", _is_markdown_file)
    ]
    docs = ["README.md"] + guide_rels
    texts = {}
    for doc in docs:
        content = _read_text(pstack / doc)
        if content is None:
            if doc == "README.md":
                fail("missing_readme", doc,
                     "README.md is missing or unreadable")
            else:
                fail("unreadable_doc", doc,
                     doc + " is missing or unreadable")
            continue
        texts[doc] = content
    setup_text = _read_text(pstack / SETUP_REL)
    if setup_text is None:
        fail("missing_setup_skill", SETUP_REL,
             SETUP_REL + " is missing or unreadable")
    expected = {
        "agents": [len(agents)],
        "playbooks": [len(playbooks)],
        "principles": [len(principles)],
        "skills": [len(skills), len(commands)],
    }
    skills_set = set(skills)
    teamkit_set = set(teamkit)
    agents_set = set(agents)
    named: dict[str, set[str]] = {doc: set() for doc in texts}
    anchors_cache: dict[str, set[str]] = {}
    for doc, body in texts.items():
        def line_of(index: int, body: str = body) -> int:
            return body.count("\n", 0, index) + 1

        for match in CLAIM_RE.finditer(body):
            whole, word, short, noun = match.groups()
            claimed = _to_number(word)
            kind = "principles" if short else noun.lower()
            if ((whole or short) and claimed is not None
                    and claimed not in expected[kind]):
                fail(
                    "count_claim_mismatch", doc,
                    "line " + str(line_of(match.start())) + ": says \""
                    + match.group(0) + "\", but the tree has "
                    + " or ".join(str(n) for n in expected[kind]),
                )
        for match in SLASH_RE.finditer(body):
            name = match.group(1)
            line = line_of(match.start())
            if name in skills_set:
                named[doc].add(name)
            elif name in RENAMED:
                fail(
                    "renamed_slash_command", doc,
                    "line " + str(line) + ": names /" + name
                    + ", which Cursor now ships as /" + RENAMED[name],
                )
            elif name not in teamkit_set and name not in EXTERNAL:
                fail(
                    "unknown_slash_command", doc,
                    "line " + str(line) + ": names /" + name
                    + ", which no pstack skill, cursor-team-kit skill,"
                    " or listed built-in provides",
                )
        for match in LINK_RE.finditer(body):
            href = match.group(1)
            if SCHEME_RE.match(href):
                continue
            line = line_of(match.start())
            target, _, anchor = href.partition("#")
            if target:
                rel = posixpath.normpath(
                    posixpath.join(posixpath.dirname(doc), target)
                )
            else:
                rel = doc
            skill_match = SKILL_LINK_RE.match(rel)
            if skill_match:
                named[doc].add(skill_match.group(1))
            candidate = pstack / rel.lstrip("/")
            if not candidate.exists():
                fail(
                    "dangling_link", doc,
                    "line " + str(line) + ": links to " + href
                    + ", which does not exist",
                )
            elif (anchor and rel.lower().endswith(".md")
                    and anchor not in _anchors_for(
                        candidate, anchors_cache)):
                fail(
                    "dangling_anchor", doc,
                    "line " + str(line) + ": links to " + href
                    + ", but " + rel + " has no heading with that anchor",
                )
        for match in AGENT_RE.finditer(body):
            if match.group(1) not in agents_set:
                fail(
                    "unknown_agent", doc,
                    "line " + str(line_of(match.start()))
                    + ": names subagent_type \"" + match.group(1)
                    + "\", which pstack/agents does not ship",
                )
        if setup_text is not None:
            for match in MODEL_ID_RE.finditer(body):
                if match.group(0) not in setup_text:
                    fail(
                        "unknown_model", doc,
                        "line " + str(line_of(match.start()))
                        + ": names model " + match.group(0)
                        + ", which setup-pstack does not use",
                    )
            for match in MODEL_PROSE_RE.finditer(body):
                family = match.group(1).lower()
                version = match.group(2)
                if family == "grok":
                    prefix = "grok-" + version
                else:
                    prefix = (
                        "claude-" + family + "-"
                        + version.replace(".", "-")
                    )
                if prefix not in setup_text:
                    fail(
                        "model_prose_mismatch", doc,
                        "line " + str(line_of(match.start()))
                        + ": says \"" + match.group(0)
                        + "\", but setup-pstack has no " + prefix
                        + " default",
                    )
    readme_text = texts.get("README.md")
    if readme_text is not None:
        for skill in skills:
            link = "(./skills/" + skill + "/SKILL.md)"
            if link not in readme_text:
                fail("skill_not_in_readme", "README.md",
                     "README.md does not list skill " + skill)
        for playbook in playbooks:
            link = ("(./skills/poteto-mode/playbooks/"
                    + playbook + ".md)")
            if link not in readme_text:
                fail("playbook_not_in_readme", "README.md",
                     "README.md does not list playbook " + playbook)
        for agent in agents:
            link = "(./agents/" + agent + ".md)"
            if link not in readme_text:
                fail("agent_not_in_readme", "README.md",
                     "README.md does not link agent " + agent)
    return _payload(findings)
def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


_CLEAN_README = (
    "# Pstack\n\n"
    "The 4 skills ship here, with the model `claude-opus-4-1`.\n\n"
    "- [alpha](./skills/alpha/SKILL.md)\n"
    "- [principle-one](./skills/principle-one/SKILL.md)\n"
    "- [poteto-mode](./skills/poteto-mode/SKILL.md)\n"
    "- [setup-pstack](./skills/setup-pstack/SKILL.md)\n"
    "- [playbook](./skills/poteto-mode/playbooks/one.md)\n"
    "- [bot](./agents/bot.md)\n\n"
    "See the [guide](docs/guide/guide.md#start-here) "
    "and run /alpha or /loop.\n"
)
_CLEAN_GUIDE = (
    "# Guide\n\n"
    "## Start here\n\n"
    "Run /alpha and /team-skill, then call "
    "subagent_type: \"bot\".\n\n"
    "All 1 agents ship.\n"
)


def _fixture(tmp: Path, name: str) -> Path:
    root = tmp / name
    base = "pstack/"
    _write(root, base + "README.md", _CLEAN_README)
    _write(root, base + "docs/guide/guide.md", _CLEAN_GUIDE)
    _write(root, base + "skills/alpha/SKILL.md", "# Alpha\n")
    _write(root, base + "skills/principle-one/SKILL.md", "# Principle\n")
    _write(root, base + "skills/poteto-mode/SKILL.md", "# Poteto\n")
    _write(
        root, base + "skills/poteto-mode/playbooks/one.md", "# Playbook\n"
    )
    _write(
        root, base + "skills/setup-pstack/SKILL.md",
        "# Setup\n\nDefault model: claude-opus-4-1.\n",
    )
    _write(root, base + "agents/bot.md", "# Bot\n")
    _write(
        root, "cursor-team-kit/skills/team-skill/SKILL.md", "# Team\n"
    )
    return root
def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: object, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as tmp_s:
        tmp = Path(tmp_s)
        clean = _fixture(tmp, "clean")
        result = check_docs(clean)
        expect(result["findings"] == [], "clean: no findings")
        expect(result["counts"] == {"by_id": {}}, "clean: empty by_id")
        expect(check_docs(clean / "pstack")["findings"] == [],
               "clean: pstack dir itself accepted as root")
        expect(check_docs(clean) == result, "clean: deterministic")

        dirty = _fixture(tmp, "dirty")
        _write(
            dirty, "pstack/docs/guide/guide.md",
            _CLEAN_GUIDE
            + "\nRun /ghost-command.\n\n"
            + "[ghost](./skills/ghost/SKILL.md)\n\n"
            + "The 99 skills are claimed.\n",
        )
        dirty_result = check_docs(dirty)
        dirty_ids = {f["id"] for f in dirty_result["findings"]}
        dirty_text = json.dumps(dirty_result["findings"])
        expect("dangling_link" in dirty_ids, "dirty: dangling_link fires")
        expect("unknown_slash_command" in dirty_ids,
               "dirty: unknown_slash_command fires")
        expect("count_claim_mismatch" in dirty_ids,
               "dirty: count_claim_mismatch fires")
        expect("./skills/ghost/SKILL.md" in dirty_text,
               "dirty: seeded dangling ref named")
        expect("ghost-command" in dirty_text,
               "dirty: seeded slash command named")

        def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [sys.executable, str(script), *args],
                capture_output=True, text=True, check=False,
            )

        ok = run_cli("--root", str(clean))
        expect(ok.returncode == 0, "cli-clean: exits 0")
        bad = run_cli("--root", str(dirty))
        expect(bad.returncode == 1, "cli-dirty: exits 1")
        expect(run_cli("--root", str(tmp / "nope")).returncode == 2,
               "cli-missing-root: exits 2")
        expect(run_cli().returncode == 2, "cli-no-root: exits 2")
    return 1 if failures else 0


def _usage_error(message: str) -> int:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only pstack docs/tree consistency check; "
        "prints JSON findings to stdout.",
        epilog="Exit codes: 0 = no findings, 1 = findings, "
        "2 = usage error. --self-test exits 0 on pass, 1 on failure.",
    )
    parser.add_argument("--root", default=None,
                        help="plugins root containing pstack/ "
                        "(or the pstack directory itself)")
    parser.add_argument("--self-test", action="store_true",
                        help="run the built-in tempfile-fixture self-test")
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if not args.root:
        parser.error("--root is required")
    root = Path(args.root)
    if not root.is_dir():
        return _usage_error(
            "root '" + root.as_posix()
            + "' does not exist or is not a directory"
        )
    result = check_docs(root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
