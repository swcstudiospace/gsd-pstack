#!/usr/bin/env python3
"""Superpowers overlay for GSD-Core subcommands (v16 phase 68, stdlib only).

Layers the pinned ``superpowers`` skill pack (git submodule, never edited)
onto the suite: every registry subcommand can carry Superpowers discipline
(iron laws and short directives, source-attributed) next to its pstack
workbook, and ``/gsd-poteto`` gets a step -> skill flow. The overlay holds
skill *identifiers* and short directives only; the skill text stays in the
pack and is validated against it, so there is no second source of truth.

Data shape (``omp-plugin/registry/superpowers.json``)::

    {"schema_version": 1, "enabled": bool, "pack": "superpowers",
     "precedence": [str, ...],
     "excluded": {skill: reason},
     "skills": {skill: {"audience": "worker"|"orchestrator",
                        "iron_law": str|null, "directives": [str, ...]}},
     "always": [skill], "attach": {tool: [skill, ...]},
     "flow": [{"step", "tool", "skills": [skill, ...]}]}

Worker briefs only ever carry ``worker`` skills (``orchestrator`` skills
change how the dispatcher works: worktrees, subagent loops, review
requests, branch finishing). Every skill in the pack is either in
``skills`` or in ``excluded``; ``check`` fails on an unclassified one, so
bumping the pin forces a review.

Switch: ``"enabled": false`` in the registry or ``GSD_POTETO_SUPERPOWERS=off``
(also ``0``/``false``/``no``) disables the overlay; nothing else changes.
A missing registry file or a missing pack degrades to plain GSD-Core
(``load`` returns ``None`` plus a warning when the pack is expected but
absent). A malformed registry is a hard ``OverlayError`` naming the key.

CLI::

    superpowers_overlay.py check   [--repo R]          validate against pack+registry
    superpowers_overlay.py resolve --tool T [--repo R] skills a worker for T carries
    superpowers_overlay.py render  --tool T [--repo R] the brief section
    superpowers_overlay.py flow    [--repo R]          step -> skill map (JSON)
    superpowers_overlay.py --self-test

Exit: 0 ok, 1 check findings, 2 usage/malformed.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

OVERLAY_REL = "omp-plugin/registry/superpowers.json"
REGISTRY_REL = "omp-plugin/registry/tools.json"
SKILLS_SUBDIR = "skills"
ENV_SWITCH = "GSD_POTETO_SUPERPOWERS"
MARKER_PREFIX = "superpowers-applied:"
AUDIENCES = ("worker", "orchestrator")
MAX_DIRECTIVES, MAX_DIRECTIVE_CHARS = 6, 300
_NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_OFF = {"0", "off", "false", "no"}


class OverlayError(Exception):
    """Malformed overlay or usage error (exit 2)."""


def overlay_path(repo: Path) -> Path:
    return Path(repo) / OVERLAY_REL


def pack_skills_dir(repo: Path, pack: str) -> Path:
    return Path(repo) / pack / SKILLS_SUBDIR


def skill_rel(pack: str, skill: str) -> str:
    return f"{pack}/{SKILLS_SUBDIR}/{skill}/SKILL.md"


def _is_off(env: Mapping[str, str] | None) -> bool:
    return str((env if env is not None else os.environ).get(ENV_SWITCH, "")
               ).strip().lower() in _OFF


def validate_shape(data: Any) -> list[str]:
    """Structural errors only (no filesystem); each names its key."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["overlay: must be a JSON object"]
    if data.get("schema_version") != 1 or isinstance(
            data.get("schema_version"), bool):
        errors.append("schema_version: must be the integer 1")
    if not isinstance(data.get("enabled"), bool):
        errors.append("enabled: must be a boolean")
    pack = data.get("pack")
    if not isinstance(pack, str) or not _NAME.match(pack):
        errors.append("pack: must be a kebab-case directory name")
    prec = data.get("precedence")
    if not (isinstance(prec, list) and prec
            and all(isinstance(p, str) and p.strip() for p in prec)):
        errors.append("precedence: must be a non-empty list of strings")
    skills: Any = data.get("skills")
    excluded: Any = data.get("excluded")
    if not isinstance(excluded, dict) or not all(
            isinstance(k, str) and isinstance(v, str) and v.strip()
            for k, v in excluded.items()):
        errors.append("excluded: must map skill -> non-empty reason")
        excluded = {}
    if not isinstance(skills, dict) or not skills:
        errors.append("skills: must be a non-empty object")
        skills = {}
    for name, row in skills.items():
        where = f"skills.{name}"
        if not _NAME.match(str(name)):
            errors.append(f"{where}: name must be kebab-case")
        if name in excluded:
            errors.append(f"{where}: also listed under excluded")
        if not isinstance(row, dict):
            errors.append(f"{where}: must be an object")
            continue
        if row.get("audience") not in AUDIENCES:
            errors.append(f"{where}.audience: must be one of "
                          f"{', '.join(AUDIENCES)}")
        law = row.get("iron_law")
        if law is not None and not (isinstance(law, str) and law.strip()
                                    and "\n" not in law):
            errors.append(f"{where}.iron_law: must be null or one line")
        d = row.get("directives")
        if not (isinstance(d, list) and 1 <= len(d) <= MAX_DIRECTIVES
                and all(isinstance(x, str) and x.strip() and "\n" not in x
                        and len(x) <= MAX_DIRECTIVE_CHARS for x in d)):
            errors.append(f"{where}.directives: 1..{MAX_DIRECTIVES} one-line "
                          f"strings of at most {MAX_DIRECTIVE_CHARS} chars")

    def refs(label: str, names: object, audience: str | None = None) -> None:
        if not (isinstance(names, list) and names and all(
                isinstance(n, str) for n in names)):
            errors.append(f"{label}: must be a non-empty list of skill names")
            return
        if len(set(names)) != len(names):
            errors.append(f"{label}: duplicate skill")
        for n in names:
            if n not in skills:
                errors.append(f"{label}: unknown skill '{n}'")
            elif (audience and isinstance(skills[n], dict)
                    and skills[n].get("audience") != audience):
                errors.append(f"{label}: '{n}' is not a {audience} skill")

    always = data.get("always")
    if always != []:
        refs("always", always, "worker")
    attach = data.get("attach")
    if not isinstance(attach, dict):
        errors.append("attach: must map tool -> skills")
    else:
        for tool, names in attach.items():
            refs(f"attach.{tool}", names, "worker")
    flow = data.get("flow")
    if not (isinstance(flow, list) and flow):
        errors.append("flow: must be a non-empty list")
    else:
        seen = set()
        for i, row in enumerate(flow):
            where = f"flow[{i}]"
            if not isinstance(row, dict) or not all(
                    isinstance(row.get(k), str) and row.get(k)
                    for k in ("step", "tool")):
                errors.append(f"{where}: needs string 'step' and 'tool'")
                continue
            if row["step"] in seen:
                errors.append(f"{where}: duplicate step '{row['step']}'")
            seen.add(row["step"])
            refs(f"{where}.skills", row.get("skills"))
    return errors


def load(
    repo: Path | str, env: Mapping[str, str] | None = None
) -> tuple[dict[str, Any] | None, list[str]]:
    """Return ``(overlay | None, warnings)``.

    ``None`` means plain GSD-Core: no registry file, switched off, or the
    pack absent (warned). Skills whose SKILL.md is missing are dropped with
    a warning. A malformed registry raises OverlayError.
    """
    repo = Path(repo)
    path = overlay_path(repo)
    if not path.is_file():
        return None, []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise OverlayError(f"{OVERLAY_REL}: unreadable: {exc}") from exc
    errors = validate_shape(data)
    if errors:
        raise OverlayError(f"{OVERLAY_REL}: " + "; ".join(errors))
    if not data["enabled"] or _is_off(env):
        return None, []
    pack = data["pack"]
    if not pack_skills_dir(repo, pack).is_dir():
        return None, [f"superpowers pack not found at {pack}/{SKILLS_SUBDIR}; "
                      "continuing with plain GSD-Core"]
    warnings: list[str] = []
    missing = {n for n in data["skills"]
               if not (repo / skill_rel(pack, n)).is_file()}
    for name in sorted(missing):
        warnings.append(f"superpowers skill '{name}' missing from the pack; "
                        "dropped from the overlay")
    if missing:
        data = dict(data)
        data["skills"] = {n: r for n, r in data["skills"].items()
                          if n not in missing}
        data["always"] = [n for n in data["always"] if n not in missing]
        data["attach"] = {t: [n for n in ns if n not in missing]
                          for t, ns in data["attach"].items()}
        data["flow"] = [dict(r, skills=[n for n in r["skills"]
                                        if n not in missing])
                        for r in data["flow"]]
    return data, warnings


def skills_for(overlay: dict[str, Any] | None, tool: str) -> list[str]:
    """Worker skills for a tool: its attachments then the always set."""
    if not overlay:
        return []
    out: list[str] = []
    for name in list(overlay["attach"].get(tool, [])) + list(overlay["always"]):
        if name in overlay["skills"] and name not in out:
            out.append(name)
    return out


def _frontmatter(text: str) -> dict[str, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    out: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        key, sep, value = line.partition(":")
        if sep:
            out[key.strip()] = value.strip().strip('"').strip("'")
    return out


def has_marker(text: str) -> bool:
    return MARKER_PREFIX in text


def render(repo: Path | str, overlay: dict[str, Any] | None, tool: str) -> str:
    """The brief section for a tool; empty when nothing applies."""
    names = skills_for(overlay, tool)
    if not overlay or not names:
        return ""
    pack = overlay["pack"]
    lines = ["## Superpowers discipline", "",
             f"{MARKER_PREFIX} {tool}", ""]
    lines += [f"- {rule}" for rule in overlay["precedence"]]
    for name in names:
        row = overlay["skills"][name]
        text = (Path(repo) / skill_rel(pack, name)).read_text(encoding="utf-8")
        use = re.sub(r"^use when\s+", "",
                     _frontmatter(text).get("description", ""), flags=re.I)
        lines += ["", f"### {name}",
                  f"Source: {skill_rel(pack, name)} (read it in full when the "
                  "step applies)"]
        if use:
            lines.append(f"Use when: {use}")
        if row["iron_law"]:
            lines.append(f"Iron law: {row['iron_law']}")
        lines += [f"- {d}" for d in row["directives"]]
    return "\n".join(lines) + "\n"


def check(repo: Path | str) -> list[str]:
    """Strict validation against the pack and the tool registry."""
    repo = Path(repo)
    path = overlay_path(repo)
    if not path.is_file():
        return [f"{OVERLAY_REL}: missing"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"{OVERLAY_REL}: unreadable: {exc}"]
    errors = validate_shape(data)
    if errors:
        return errors
    pack = data["pack"]
    sdir = pack_skills_dir(repo, pack)
    if not sdir.is_dir():
        return [f"{pack}/{SKILLS_SUBDIR}: pack not checked out"]
    present = {p.name for p in sdir.iterdir() if (p / "SKILL.md").is_file()}
    declared = set(data["skills"]) | set(data["excluded"])
    for name in sorted(present - declared):
        errors.append(f"pack skill '{name}' is neither in skills nor excluded")
    for name in sorted(declared - present):
        errors.append(f"declared skill '{name}' is not in the pack")
    for name, row in data["skills"].items():
        file = repo / skill_rel(pack, name)
        if not file.is_file():
            continue
        text = file.read_text(encoding="utf-8")
        if _frontmatter(text).get("name") != name:
            errors.append(f"skills.{name}: SKILL.md frontmatter name differs")
        if row["iron_law"] and row["iron_law"] not in text:
            errors.append(f"skills.{name}.iron_law: not found verbatim in "
                          f"{skill_rel(pack, name)}")
    try:
        tools = {t["name"] for t in json.loads(
            (repo / REGISTRY_REL).read_text(encoding="utf-8"))["tools"]}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return errors + [f"{REGISTRY_REL}: unreadable: {exc}"]
    for tool in data["attach"]:
        if tool not in tools:
            errors.append(f"attach.{tool}: not a registry tool")
    for i, row in enumerate(data["flow"]):
        if row["tool"] not in tools:
            errors.append(f"flow[{i}].tool: '{row['tool']}' not a registry tool")
    return errors


def flow(overlay: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not overlay:
        return []
    return [{"step": r["step"], "tool": r["tool"], "skills": [
        {"name": n, "audience": overlay["skills"][n]["audience"],
         "source": skill_rel(overlay["pack"], n)} for n in r["skills"]]}
        for r in overlay["flow"]]


def _repo(arg: str | None) -> Path:
    return Path(arg).resolve() if arg else Path(__file__).resolve().parents[2]


def _self_test() -> int:
    repo = Path(__file__).resolve().parents[2]
    failures: list[str] = []

    def expect(label: str, ok: bool) -> None:
        print(("PASS " if ok else "FAIL ") + label)
        if not ok:
            failures.append(label)

    good = json.loads(overlay_path(repo).read_text(encoding="utf-8"))
    expect("shipped registry has a valid shape", validate_shape(good) == [])
    bad = dict(good, enabled="yes")
    expect("non-boolean enabled is named", any(
        e.startswith("enabled:") for e in validate_shape(bad)))
    bad = json.loads(json.dumps(good))
    bad["attach"]["execute-wave"] = ["nope"]
    expect("unknown attached skill is named", any(
        "unknown skill 'nope'" in e for e in validate_shape(bad)))
    bad = json.loads(json.dumps(good))
    bad["attach"]["execute-wave"] = ["brainstorming"]
    expect("orchestrator skill cannot be attached to a worker", any(
        "not a worker skill" in e for e in validate_shape(bad)))
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        (root / "omp-plugin" / "registry").mkdir(parents=True)
        overlay_path(root).write_text(json.dumps(good), encoding="utf-8")
        overlay, warns = load(root)
        expect("missing pack degrades with one warning",
               overlay is None and len(warns) == 1)
        overlay_path(root).write_text("{", encoding="utf-8")
        try:
            load(root)
            expect("malformed registry raises", False)
        except OverlayError:
            expect("malformed registry raises", True)
    expect("empty overlay renders nothing", render(repo, None, "x") == "")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="superpowers_overlay.py")
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="cmd")
    for name in ("check", "resolve", "render", "flow"):
        p = sub.add_parser(name)
        p.add_argument("--repo")
        if name in ("resolve", "render"):
            p.add_argument("--tool", required=True)
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if not args.cmd:
        parser.print_usage(sys.stderr)
        return 2
    repo = _repo(args.repo)
    if args.cmd == "check":
        findings = check(repo)
        for line in findings:
            print(line)
        print("superpowers overlay: " + ("ok" if not findings else
                                         f"{len(findings)} finding(s)"))
        return 1 if findings else 0
    try:
        overlay, warns = load(repo)
    except OverlayError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for w in warns:
        print(f"WARNING: {w}", file=sys.stderr)
    if args.cmd == "resolve":
        print(json.dumps({"tool": args.tool,
                          "skills": skills_for(overlay, args.tool)}, indent=2))
    elif args.cmd == "render":
        sys.stdout.write(render(repo, overlay, args.tool))
    else:
        print(json.dumps(flow(overlay), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
