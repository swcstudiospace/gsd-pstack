#!/usr/bin/env python3
"""Declarative skill cross-reference chains for /gsd-poteto subcommands (v17 phase 71, stdlib only).

A subcommand may cross-reference skills from two sources -- the pinned
``superpowers`` pack (``superpowers:<skill-id>``) and the Cursor-plugin /
GSD-Core skill trees (``cursor:<name|path>``) -- and then call a pstack
workbook: ``skills -> workbook``. ``omp-plugin/registry/skill-chains.json``
declares those cross-references so a new skill is adopted by adding a
manifest entry; no control-flow edit is needed.

Data shape (named first)::

    {"schema_version": 1,
     "max_depth": int,                 # skill-to-skill chain hops allowed
     "entries": [{
        "id": kebab-case,              # unique across the manifest
        "subcommand": str,             # a registry tool name (tools.json)
        "invocation_point": "pre-discuss"|"post-plan"|"post-execute"|"phase-audit",
        "purpose": str,                # <= 200 chars
        "precedence": int 1..100,      # higher wins at (subcommand, point)
        "skills": ["superpowers:<id>" | "cursor:<name|path>", ...],  # 1..8
        "workbook": null | str,        # a pstack playbook path
        "expected_output": [str, ...], # result fields every skill must carry
        "failure_policy": "gate"|"fail_run"|"degrade",
        "verification_participating": bool,   # cannot be true with degrade
        "requires": ["goal"|"phase", ...],
        "chain": [<entry id>, ...]}]}  # entries invoked before this one

Rules (each violation is a finding naming the offending entry; never a guess):

* Strict schema: unknown keys rejected, every required field present.
* A dangling skill reference, an unknown corpus skill, a non-worker Superpowers
  skill, an ambiguous or escaping Cursor path, a missing workbook, a workbook
  that is not a pstack playbook, a duplicate id, an unresolvable invocation
  point, or a precedence tie at (subcommand, invocation_point) is a finding.
* ``expected_output`` names result fields (name, description, path, digest,
  iron_law, directives) that must be non-empty for every skill of the entry.
* ``chain`` is static-checked for cycles (``a -> b -> a``) and for hop depth
  over ``max_depth``; ``run`` re-checks cycle and depth at runtime (backstop).
* ``verification_participating: true`` with ``failure_policy: "degrade"`` is
  rejected: a verification-gated skill may never fail silently.

Resolution and execution (``resolve`` / ``run``): per (subcommand,
invocation_point) the highest precedence wins; the others are recorded as
skipped with the reason. ``run`` invokes each chosen entry's skills in order
(loads the SKILL.md, captures its structured result: name, description,
path, digest, iron_law, directives), asserts ``expected_output``, then invokes
the declared pstack workbook with the skill results as parameters. Structured
JSON goes to stdout, diagnostics to stderr.

Exit codes::

    0 EXIT_OK           chain ran (or resolved);  status may be "partial"
    1 EXIT_FINDINGS     manifest invalid (check findings; run refused)
    2 EXIT_USAGE        bad arguments, or an entry requires an input not given
    3 EXIT_SKILL        a skill could not be loaded / carried expected output
    4 EXIT_WORKBOOK     the declared workbook could not be invoked
    5 EXIT_VERIFICATION verification-participating entry failed (gate)
    6 EXIT_CHAIN        skill-to-skill cycle or depth exceeded at runtime

CLI::

    skill_chains.py check   [--repo R]
    skill_chains.py resolve --subcommand T [--point P] [--repo R]
    skill_chains.py run     --subcommand T [--goal G] [--phase N] [--point P] [--repo R]
    skill_chains.py --self-test
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
import tempfile
from pathlib import Path
from types import ModuleType
from typing import Any

MANIFEST_REL = "omp-plugin/registry/skill-chains.json"
REGISTRY_REL = "omp-plugin/registry/tools.json"

INVOCATION_POINTS = ("pre-discuss", "post-plan", "post-execute", "phase-audit")
FAILURE_POLICIES = ("gate", "fail_run", "degrade")
REQUIRED_INPUTS = ("goal", "phase")
RESULT_FIELDS = ("name", "description", "path", "digest", "iron_law", "directives")
REQUIRED_ENTRY_KEYS = frozenset({
    "id", "subcommand", "invocation_point", "purpose", "precedence", "skills",
    "workbook", "expected_output", "failure_policy",
    "verification_participating",
})
ENTRY_KEYS = REQUIRED_ENTRY_KEYS | frozenset({"requires", "chain"})
TOP_KEYS = frozenset({"schema_version", "max_depth", "entries"})
MAX_SKILLS = 8
MAX_PRECEDENCE = 100
MAX_PURPOSE_CHARS = 200
MAX_ID_CHARS = 64
_NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2
EXIT_SKILL = 3
EXIT_WORKBOOK = 4
EXIT_VERIFICATION = 5
EXIT_CHAIN = 6

_OVERLAY: ModuleType | None = None


class ChainError(Exception):
    """Invalid manifest, unresolvable reference or chain failure."""


# ---------------------------------------------------------------------------
# Loaders
# ---------------------------------------------------------------------------

def _overlay_module() -> ModuleType:
    global _OVERLAY
    if _OVERLAY is None:
        path = Path(__file__).resolve().parent / "superpowers_overlay.py"
        spec = importlib.util.spec_from_file_location(
            "skill_chains_superpowers_overlay", path)
        if spec is None or spec.loader is None:
            raise ChainError(f"superpowers_overlay.py not loadable from {path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        _OVERLAY = module
    return _OVERLAY


def _overlay(repo: Path) -> dict[str, Any] | None:
    mod = _overlay_module()
    overlay: dict[str, Any] | None
    try:
        overlay, _ = mod.load(repo, {})
    except mod.OverlayError as exc:
        raise ChainError(f"superpowers overlay: {exc}") from exc
    return overlay


def manifest_path(repo: Path) -> Path:
    return Path(repo) / MANIFEST_REL


def load(repo: Path) -> Any:
    """Parsed manifest, or None when the file is absent; ChainError if unreadable."""
    path = manifest_path(repo)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ChainError(f"{MANIFEST_REL}: unreadable: {exc}") from exc


def _tools(repo: Path) -> set[str] | None:
    try:
        data = json.loads((Path(repo) / REGISTRY_REL).read_text(encoding="utf-8"))
        names = {t["name"] for t in data["tools"]}
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return names if names else None


# ---------------------------------------------------------------------------
# Reference resolution
# ---------------------------------------------------------------------------

def _sha256(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _within(repo: Path, path: Path) -> bool:
    try:
        path.resolve().relative_to(Path(repo).resolve())
    except ValueError:
        return False
    return True


def _frontmatter(text: str) -> dict[str, Any]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    out: dict[str, Any] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        key, sep, value = line.partition(":")
        if not sep or not key.strip():
            continue
        raw = value.strip()
        if len(raw) >= 2 and raw[0] == raw[-1] == '"':
            try:
                raw = json.loads(raw)
            except ValueError:
                raw = raw[1:-1]
        elif len(raw) >= 2 and raw[0] == raw[-1] == "'":
            raw = raw[1:-1]
        out.setdefault(key.strip(), raw)
    return out


def _cursor_skill_file(repo: Path, target: str) -> Path:
    repo = Path(repo)
    if "/" in target:
        path = repo / target
        if path.is_dir():
            path = path / "SKILL.md"
        if not _within(repo, path):
            raise ChainError(f"cursor skill path escapes the repo: {target!r}")
        if not path.is_file():
            raise ChainError(f"cursor skill path does not resolve: {target!r}")
        return path
    if not _NAME_RE.match(target):
        raise ChainError(f"cursor skill name is not kebab-case: {target!r}")
    found = set()
    for pattern_root, pattern in (
            (repo / "plugins", f"*/skills/{target}/SKILL.md"),
            (repo / "gsd-core" / "skills", f"{target}/SKILL.md")):
        if pattern_root.is_dir():
            found |= {p for p in pattern_root.glob(pattern) if p.is_file()}
    ordered = sorted(found)
    if not ordered:
        raise ChainError(f"unknown cursor skill {target!r}")
    if len(ordered) > 1:
        rels = ", ".join(p.relative_to(repo).as_posix() for p in ordered)
        raise ChainError(f"ambiguous cursor skill {target!r}: {rels}")
    return ordered[0]


def _skill_result(repo: Path, ref: str, overlay: dict[str, Any] | None) -> dict[str, Any]:
    """Structured result of invoking one declared skill reference."""
    if not isinstance(ref, str) or ":" not in ref:
        raise ChainError(f"invalid skill reference {ref!r}")
    source, _, target = ref.partition(":")
    if source == "superpowers":
        if overlay is None:
            raise ChainError("superpowers overlay is not available")
        row = (overlay.get("skills") or {}).get(target)
        if row is None:
            raise ChainError(f"unknown superpowers skill {target!r}")
        if row.get("audience") != "worker":
            raise ChainError(
                f"superpowers skill {target!r} is not a worker skill")
        rel = f"superpowers/skills/{target}/SKILL.md"
        path = Path(repo) / rel
        if not path.is_file():
            raise ChainError(f"superpowers skill file missing: {rel}")
        raw = path.read_bytes()
        fm = _frontmatter(raw.decode("utf-8", errors="replace"))
        return {"ref": ref, "source": "superpowers", "id": target,
                "path": rel, "digest": _sha256(raw),
                "name": fm.get("name") or target,
                "description": fm.get("description", ""),
                "iron_law": row.get("iron_law"),
                "directives": list(row.get("directives") or [])}
    if source == "cursor":
        path = _cursor_skill_file(repo, target)
        rel = path.relative_to(Path(repo)).as_posix()
        raw = path.read_bytes()
        fm = _frontmatter(raw.decode("utf-8", errors="replace"))
        name = fm.get("name") or (
            path.parent.name if path.name == "SKILL.md" else path.name)
        return {"ref": ref, "source": "cursor", "id": name, "path": rel,
                "digest": _sha256(raw), "name": name,
                "description": fm.get("description", ""),
                "iron_law": None, "directives": []}
    raise ChainError(
        f"skill reference must be superpowers:<id> or cursor:<name|path>, "
        f"got {ref!r}")


def _non_empty(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, (str, list, dict)):
        return bool(value.strip() if isinstance(value, str) else value)
    return True


_HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*$")


def _first_heading(text: str) -> str:
    for line in text.splitlines():
        match = _HEADING_RE.match(line.strip())
        if match:
            return match.group(1)
    return ""


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def _chain_checks(chain_map: dict[str, Any], max_depth: int) -> tuple[list[str], list[str]]:
    cycles: list[str] = []
    depths: list[str] = []
    state: dict[str, Any] = {}
    depth: dict[str, Any] = {}
    reported: set[tuple[str, ...]] = set()

    def visit(node: str, stack: list[str]) -> int:
        state[node] = 1
        stack.append(node)
        longest = 0
        for child in chain_map.get(node, []):
            if child not in chain_map:
                continue
            if state.get(child) == 1:
                cycle = tuple(stack[stack.index(child):] + [child])
                if cycle not in reported:
                    reported.add(cycle)
                    cycles.append("chain cycle: " + " -> ".join(cycle))
                continue
            if state.get(child, 0) == 0:
                visit(child, stack)
            longest = max(longest, 1 + depth.get(child, 0))
        stack.pop()
        state[node] = 2
        depth[node] = longest
        return longest

    for node in sorted(chain_map):
        if state.get(node, 0) == 0:
            visit(node, [])
    for node in sorted(depth):
        if depth[node] > max_depth:
            depths.append(f"entry {node!r}: chain depth {depth[node]} exceeds "
                          f"max_depth {max_depth}")
    return cycles, depths


def validate(repo: Path, data: object) -> list[str]:
    """All findings for a parsed manifest ([] = valid); each names its entry."""
    repo = Path(repo)
    findings: list[str] = []
    if not isinstance(data, dict):
        return ["manifest: must be a JSON object"]
    for key in sorted(set(data) - TOP_KEYS):
        findings.append(f"manifest: unknown key {key!r}")
    sv = data.get("schema_version")
    if isinstance(sv, bool) or sv != 1:
        findings.append(f"schema_version: must be the integer 1, got {sv!r}")
    max_depth = data.get("max_depth")
    if isinstance(max_depth, bool) or not isinstance(max_depth, int) \
            or max_depth < 0:
        findings.append(f"max_depth: must be a non-negative integer, got "
                        f"{max_depth!r}")
        max_depth = None
    entries = data.get("entries")
    if not isinstance(entries, list):
        findings.append("entries: must be a list")
        return findings
    tools = _tools(repo)
    if tools is None:
        findings.append(f"{REGISTRY_REL}: unreadable")
    try:
        overlay = _overlay(repo)
    except ChainError as exc:
        findings.append(str(exc))
        overlay = None
    seen: dict[str, Any] = {}
    slots: dict[tuple[str, str], dict[int, str | None]] = {}
    chain_map: dict[str, Any] = {}
    for i, entry in enumerate(entries):
        where = f"entries[{i}]"
        if not isinstance(entry, dict):
            findings.append(f"{where}: must be a JSON object")
            continue
        eid = entry.get("id")
        label = f"entries[{i}] (id {eid!r})" if isinstance(eid, str) else where
        for key in sorted(set(entry) - ENTRY_KEYS):
            findings.append(f"{label}: unknown key {key!r}")
        missing = sorted(REQUIRED_ENTRY_KEYS - set(entry))
        if missing:
            findings.append(f"{label}: missing required field(s) "
                            f"{', '.join(missing)}")
        if not isinstance(eid, str) or not _NAME_RE.match(eid) \
                or len(eid) > MAX_ID_CHARS:
            findings.append(f"{label}: id must be kebab-case, at most "
                            f"{MAX_ID_CHARS} chars")
            eid = None
        elif eid in seen:
            findings.append(f"{label}: duplicate id {eid!r} "
                            f"(also entries[{seen[eid]}])")
            eid = None
        else:
            seen[eid] = i
        sub = entry.get("subcommand")
        if not isinstance(sub, str) or (tools is not None and sub not in tools):
            findings.append(f"{label}: subcommand {sub!r} is not a registry tool")
            sub = None
        point = entry.get("invocation_point")
        if not isinstance(point, str) or point not in INVOCATION_POINTS:
            findings.append(f"{label}: invocation_point {point!r} is not one of "
                            f"{', '.join(INVOCATION_POINTS)}")
            point = None
        purpose = entry.get("purpose")
        if not isinstance(purpose, str) or not purpose.strip() \
                or len(purpose) > MAX_PURPOSE_CHARS:
            findings.append(f"{label}: purpose must be a non-empty string of at "
                            f"most {MAX_PURPOSE_CHARS} chars")
        prec = entry.get("precedence")
        if isinstance(prec, bool) or not isinstance(prec, int) \
                or not 1 <= prec <= MAX_PRECEDENCE:
            findings.append(f"{label}: precedence must be an integer "
                            f"1..{MAX_PRECEDENCE}")
            prec = None
        skills = entry.get("skills")
        if not (isinstance(skills, list) and 1 <= len(skills) <= MAX_SKILLS
                and all(isinstance(s, str) for s in skills)):
            findings.append(f"{label}: skills must be a list of 1..{MAX_SKILLS} "
                            f"references")
        else:
            if len(set(skills)) != len(skills):
                findings.append(f"{label}: duplicate skill reference")
            for ref in skills:
                try:
                    _skill_result(repo, ref, overlay)
                except ChainError as exc:
                    findings.append(f"{label}: skill {ref!r}: {exc}")
        eo = entry.get("expected_output")
        if not (isinstance(eo, list) and eo
                and all(isinstance(f, str) for f in eo)):
            findings.append(f"{label}: expected_output must be a non-empty "
                            f"list of result fields")
        else:
            for field in eo:
                if field not in RESULT_FIELDS:
                    findings.append(f"{label}: expected_output field {field!r} "
                                    f"is not one of {', '.join(RESULT_FIELDS)}")
        wb = entry.get("workbook")
        if wb is not None:
            if not isinstance(wb, str) or not wb:
                findings.append(f"{label}: workbook must be null or a "
                                f"repo-relative path")
            elif not (wb.startswith("plugins/pstack/")
                      and "/playbooks/" in wb and wb.endswith(".md")):
                findings.append(f"{label}: workbook {wb!r} is not a pstack "
                                f"playbook path")
            elif not _within(repo, repo / wb) or not (repo / wb).is_file():
                findings.append(f"{label}: workbook {wb!r} does not resolve")
        policy = entry.get("failure_policy")
        if not isinstance(policy, str) or policy not in FAILURE_POLICIES:
            findings.append(f"{label}: failure_policy {policy!r} is not one of "
                            f"{', '.join(FAILURE_POLICIES)}")
        vp = entry.get("verification_participating")
        if not isinstance(vp, bool):
            findings.append(f"{label}: verification_participating must be a "
                            f"boolean")
        elif vp and policy == "degrade":
            findings.append(f"{label}: verification_participating cannot use "
                            f"failure_policy 'degrade'")
        req = entry.get("requires", [])
        if not (isinstance(req, list)
                and all(isinstance(r, str) and r in REQUIRED_INPUTS
                        for r in req)):
            findings.append(f"{label}: requires must list names from "
                            f"{', '.join(REQUIRED_INPUTS)}")
        elif len(set(req)) != len(req):
            findings.append(f"{label}: requires has duplicate entries")
        chain = entry.get("chain", [])
        if not (isinstance(chain, list)
                and all(isinstance(c, str) for c in chain)):
            findings.append(f"{label}: chain must be a list of entry ids")
        elif eid is not None:
            chain_map[eid] = list(chain)
        if sub is not None and point is not None and prec is not None:
            slot = slots.setdefault((sub, point), {})
            if prec in slot:
                findings.append(
                    f"entries ({sub}, {point}): precedence tie {prec} between "
                    f"{slot[prec]!r} and {eid!r}")
            else:
                slot[prec] = eid
    for eid in sorted(chain_map):
        for cid in chain_map[eid]:
            if cid not in seen:
                findings.append(f"entry {eid!r}: chain names unknown entry "
                                f"{cid!r}")
    if max_depth is not None:
        cycles, depths = _chain_checks(chain_map, max_depth)
        findings += cycles + depths
    return findings


def check(repo: Path) -> list[str]:
    """Strict validation of the manifest file ([] = valid)."""
    repo = Path(repo)
    path = manifest_path(repo)
    if not path.is_file():
        return [f"{MANIFEST_REL}: missing"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"{MANIFEST_REL}: unreadable: {exc}"]
    return validate(repo, data)


# ---------------------------------------------------------------------------
# Resolution and invocation
# ---------------------------------------------------------------------------

def _entry_base(entry: dict[str, Any]) -> dict[str, Any]:
    return {"id": entry["id"], "subcommand": entry["subcommand"],
            "invocation_point": entry["invocation_point"],
            "precedence": entry["precedence"], "purpose": entry["purpose"],
            "failure_policy": entry["failure_policy"],
            "verification_participating": entry["verification_participating"],
            "requires": list(entry.get("requires") or []),
            "chain": list(entry.get("chain") or []),
            "expected_output": list(entry["expected_output"])}


def chosen_entries(data: dict[str, Any], subcommand: str, point: str | None = None
                   ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Chosen entries for a subcommand (one per invocation point) + skipped."""
    if point is not None and point not in INVOCATION_POINTS:
        raise ChainError(f"point must be one of {', '.join(INVOCATION_POINTS)}")
    groups: dict[str, Any] = {}
    for entry in data.get("entries") or []:
        if not isinstance(entry, dict) or entry.get("subcommand") != subcommand:
            continue
        if point is not None and entry.get("invocation_point") != point:
            continue
        groups.setdefault(entry["invocation_point"], []).append(entry)
    chosen: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for p in INVOCATION_POINTS:
        grp = groups.get(p, [])
        if not grp:
            continue
        ordered = sorted(grp, key=lambda e: (-int(e["precedence"]),
                                              str(e["id"])))
        chosen.append(ordered[0])
        for other in ordered[1:]:
            skipped.append({
                "id": other["id"],
                "reason": f"lower precedence than {ordered[0]['id']!r} at {p}"})
    chosen.sort(key=lambda e: INVOCATION_POINTS.index(e["invocation_point"]))
    return chosen, skipped


def _expand(by_id: dict[str, Any], ids: list[str], max_depth: int) -> list[dict[str, Any]]:
    order: list[dict[str, Any]] = []
    done: set[str] = set()
    stack: list[str] = []

    def visit(eid: str) -> None:
        if eid in done:
            return
        if eid in stack:
            cycle = stack[stack.index(eid):] + [eid]
            raise ChainError("skill chain cycle: " + " -> ".join(cycle))
        if len(stack) >= max_depth + 1:
            raise ChainError(f"skill chain depth exceeds max_depth {max_depth} "
                             f"at {eid!r}")
        entry = by_id.get(eid)
        if entry is None:
            raise ChainError(f"chain names unknown entry {eid!r}")
        stack.append(eid)
        for child in entry.get("chain") or []:
            visit(child)
        stack.pop()
        done.add(eid)
        order.append(entry)

    for eid in ids:
        visit(eid)
    return order


def resolve(repo: Path, subcommand: str, point: str | None = None) -> dict[str, Any]:
    """Resolved chain for one subcommand (raises ChainError when invalid)."""
    repo = Path(repo)
    data = load(repo)
    if data is None:
        return {"schema_version": 1, "subcommand": subcommand,
                "entries": [], "skipped": []}
    findings = validate(repo, data)
    if findings:
        raise ChainError("; ".join(findings))
    overlay = _overlay(repo)
    chosen, skipped = chosen_entries(data, subcommand, point)
    entries = []
    for entry in chosen:
        view = _entry_base(entry)
        view["skills"] = [_skill_result(repo, ref, overlay)
                          for ref in entry["skills"]]
        wb = entry.get("workbook")
        if wb is None:
            view["workbook"] = None
        else:
            raw = (repo / wb).read_bytes()
            view["workbook"] = {
                "path": wb, "digest": _sha256(raw),
                "heading": _first_heading(raw.decode("utf-8",
                                                     errors="replace"))}
        entries.append(view)
    return {"schema_version": 1, "subcommand": subcommand,
            "entries": entries, "skipped": skipped}


def _failure(entry: dict[str, Any], code: int) -> tuple[int, str]:
    if entry.get("verification_participating"):
        return EXIT_VERIFICATION, "verification_failed"
    if code == EXIT_WORKBOOK:
        return EXIT_WORKBOOK, "workbook_failed"
    return EXIT_SKILL, "skill_failed"


def run_chain(repo: Path, subcommand: str, *, goal: str | None = None,
              phase: int | None = None,
              point: str | None = None) -> tuple[int, dict[str, Any]]:
    """Invoke the chosen skills then their pstack workbooks.

    Returns ``(exit_code, envelope)``. The envelope is deterministic JSON;
    diagnostics are the caller's to print on stderr.
    """
    repo = Path(repo)
    envelope: dict[str, Any] = {"schema_version": 1, "subcommand": subcommand,
                      "goal": goal, "phase": phase, "status": "ok",
                      "entries": [], "skipped": []}
    try:
        data = load(repo)
    except ChainError as exc:
        envelope.update({"status": "invalid_manifest",
                         "findings": [str(exc)]})
        return EXIT_FINDINGS, envelope
    if data is None:
        envelope["status"] = "no_chains"
        return EXIT_OK, envelope
    findings = validate(repo, data)
    if findings:
        envelope.update({"status": "invalid_manifest", "findings": findings})
        return EXIT_FINDINGS, envelope
    try:
        overlay = _overlay(repo)
        chosen, skipped = chosen_entries(data, subcommand, point)
    except ChainError as exc:
        envelope.update({"status": "invalid_manifest",
                         "findings": [str(exc)]})
        return EXIT_FINDINGS, envelope
    envelope["skipped"] = skipped
    by_id = {e["id"]: e for e in data["entries"]}
    try:
        order = _expand(by_id, [e["id"] for e in chosen], int(data["max_depth"]))
    except ChainError as exc:
        envelope.update({"status": "chain_error", "error": str(exc)})
        return EXIT_CHAIN, envelope
    if not order:
        envelope["status"] = "no_chain_for_subcommand"
        return EXIT_OK, envelope
    degraded: list[str] = []
    for entry in order:
        missing = [r for r in (entry.get("requires") or [])
                   if (r == "goal" and not goal)
                   or (r == "phase" and phase is None)]
        if missing:
            envelope.update({"status": "usage_error",
                             "error": f"entry {entry['id']!r} requires "
                                      f"{', '.join(missing)}"})
            return EXIT_USAGE, envelope
        record = _entry_base(entry)
        skills: list[dict[str, Any]] = []
        failed = False
        for ref in entry["skills"]:
            try:
                res = _skill_result(repo, ref, overlay)
            except ChainError as exc:
                record.update({"skills": skills, "failed": f"skill {ref!r}: {exc}"})
                failed = True
                break
            empty = [f for f in entry["expected_output"]
                     if not _non_empty(res.get(f))]
            if empty:
                record.update({"skills": skills + [res],
                               "failed": f"skill {ref!r} produced no "
                                         f"{', '.join(empty)}"})
                failed = True
                break
            skills.append(res)
        if failed:
            if entry["failure_policy"] == "degrade" \
                    and not entry["verification_participating"]:
                degraded.append(entry["id"])
                envelope["entries"].append({
                    "id": entry["id"], "degraded": record["failed"]})
                continue
            code, status = _failure(entry, EXIT_SKILL)
            envelope.update({"status": status, "failed_entry": entry["id"],
                             "error": record["failed"]})
            return code, envelope
        record["skills"] = skills
        wb = entry.get("workbook")
        if wb is None:
            record["workbook"] = None
            record["workbook_call"] = None
        else:
            raw = (repo / wb).read_bytes()
            text = raw.decode("utf-8", errors="replace")
            reason = None
            if not text.strip():
                reason = f"workbook {wb!r} is empty"
            if reason is not None:
                if entry["failure_policy"] == "degrade" \
                        and not entry["verification_participating"]:
                    degraded.append(entry["id"])
                    envelope["entries"].append(
                        {"id": entry["id"], "degraded": reason})
                    continue
                code, status = _failure(entry, EXIT_WORKBOOK)
                envelope.update({"status": status, "failed_entry": entry["id"],
                                 "error": reason})
                return code, envelope
            digest = _sha256(raw)
            record["workbook"] = {"path": wb, "digest": digest,
                                  "heading": _first_heading(text)}
            record["workbook_call"] = {
                "path": wb, "digest": digest,
                "params": {"goal": goal, "phase": phase,
                           "skill_results": [
                               {"id": s["id"], "path": s["path"],
                                "digest": s["digest"]} for s in skills]}}
        envelope["entries"].append(record)
    if degraded:
        envelope["status"] = "partial"
        envelope["degraded"] = degraded
    return EXIT_OK, envelope


# ---------------------------------------------------------------------------
# Brief rendering
# ---------------------------------------------------------------------------

def render_tool_refs(repo: Path, tool: dict[str, Any]) -> str:
    """Worker-brief section for the tool's Cursor-plugin skill cross-references."""
    refs = tool.get("skills") or []
    if not refs:
        return ""
    repo = Path(repo)
    lines = ["## Cross-referenced skills", "",
             "Cross-referenced by this subcommand; read each skill in full "
             "when the step applies.", ""]
    for entry in refs:
        try:
            res = _skill_result(repo, f"cursor:{entry}", None)
        except ChainError:
            lines.append(f"- {entry}")
            continue
        desc = " ".join(str(res.get("description") or "").split())
        lines.append(f"- {res['id']}: {res['path']}"
                     + (f" - {desc}" if desc else ""))
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _repo(arg: str | None) -> Path:
    return Path(arg).resolve() if arg else Path(__file__).resolve().parents[2]


def _print(json_out: object, *stream_args: object) -> None:
    print(json.dumps(json_out, indent=2, sort_keys=True))


def _self_test() -> int:
    failures: list[str] = []

    def expect(label: str, ok: bool) -> None:
        print(("PASS " if ok else "FAIL ") + label)
        if not ok:
            failures.append(label)

    real = Path(__file__).resolve().parents[2]
    expect("shipped manifest validates against the real repo",
           check(real) == [])
    expect("shipped manifest resolves ralph-debug to skills + workbook",
           [s["id"] for s in resolve(real, "ralph-debug")["entries"][0]["skills"]]
           == ["systematic-debugging", "test-driven-development"])
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        (root / "omp-plugin" / "registry").mkdir(parents=True)
        (root / "omp-plugin" / "registry" / "tools.json").write_text(
            json.dumps({"tools": [{"name": "alpha"}]}), encoding="utf-8")
        (root / "omp-plugin" / "registry" / "superpowers.json").write_text(
            json.dumps({"schema_version": 1, "enabled": True, "pack": "superpowers",
                        "precedence": ["p"], "excluded": {},
                        "skills": {"tdd": {"audience": "worker",
                                           "iron_law": "LAW",
                                           "directives": ["d"]}},
                        "always": [], "attach": {},
                        "flow": [{"step": "s", "tool": "alpha", "skills": ["tdd"]}]}),
            encoding="utf-8")
        skill = root / "superpowers" / "skills" / "tdd"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(
            "---\nname: tdd\ndescription: Use when testing\n---\nLAW\n",
            encoding="utf-8")
        pb = root / "plugins/pstack/skills/poteto-mode/playbooks"
        pb.mkdir(parents=True)
        (pb / "x.md").write_text("# Workbook\n\n1. step\n", encoding="utf-8")
        good: dict[str, Any] = {"schema_version": 1, "max_depth": 2, "entries": [{
            "id": "alpha", "subcommand": "alpha", "invocation_point": "post-plan",
            "purpose": "do the thing", "precedence": 10,
            "skills": ["superpowers:tdd"],
            "workbook": "plugins/pstack/skills/poteto-mode/playbooks/x.md",
            "expected_output": ["name", "iron_law"], "failure_policy": "fail_run",
            "verification_participating": False, "requires": ["goal"],
            "chain": []}]}
        (root / "omp-plugin" / "registry" / "skill-chains.json").write_text(
            json.dumps(good), encoding="utf-8")
        expect("fixture manifest is valid", check(root) == [])
        code, env = run_chain(root, "alpha", goal="g")
        expect("run invokes the skill then the pstack workbook",
               code == EXIT_OK and env["status"] == "ok"
               and env["entries"][0]["skills"][0]["iron_law"] == "LAW"
               and env["entries"][0]["workbook"]["heading"] == "Workbook"
               and env["entries"][0]["workbook_call"]["params"]["skill_results"][0]["id"] == "tdd")
        bad = json.loads(json.dumps(good))
        bad["entries"][0]["skills"] = ["superpowers:nope"]
        expect("dangling superpowers ref named by entry",
               any("alpha" in f and "nope" in f
                   for f in validate(root, bad)))
        bad = json.loads(json.dumps(good))
        bad["entries"][0]["verification_participating"] = True
        bad["entries"][0]["failure_policy"] = "degrade"
        expect("verification-participating degrade rejected",
               any("degrade" in f for f in validate(root, bad)))
        bad = json.loads(json.dumps(good))
        bad["entries"].append(dict(good["entries"][0], id="beta"))
        expect("duplicate precedence tie named",
               any("precedence tie" in f for f in validate(root, bad)))
        cyc = json.loads(json.dumps(good))
        cyc["entries"][0]["chain"] = ["alpha"]
        expect("self cycle detected with path",
               any("cycle" in f and "alpha -> alpha" in f
                   for f in validate(root, cyc)))
        deep = json.loads(json.dumps(good))
        deep["max_depth"] = 0
        deep["entries"].append(dict(good["entries"][0], id="beta",
                                    chain=["alpha"]))
        expect("chain depth over max_depth flagged",
               any("chain depth" in f for f in validate(root, deep)))
        (root / "plugins/pstack/skills/poteto-mode/playbooks/bad.md").write_text(
            "", encoding="utf-8")
        empty = json.loads(json.dumps(good))
        empty["entries"][0]["workbook"] = (
            "plugins/pstack/skills/poteto-mode/playbooks/bad.md")
        (root / "omp-plugin" / "registry" / "skill-chains.json").write_text(
            json.dumps(empty), encoding="utf-8")
        code, env = run_chain(root, "alpha", goal="g")
        expect("empty workbook is EXIT_WORKBOOK",
               code == EXIT_WORKBOOK and env["status"] == "workbook_failed")
        (root / "omp-plugin" / "registry" / "skill-chains.json").write_text(
            json.dumps(good), encoding="utf-8")
        code, env = run_chain(root, "alpha")
        expect("missing required goal is EXIT_USAGE",
               code == EXIT_USAGE and env["status"] == "usage_error")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="skill_chains.py")
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="cmd")
    for name in ("check", "resolve", "run"):
        p = sub.add_parser(name)
        p.add_argument("--repo")
        if name in ("resolve", "run"):
            p.add_argument("--subcommand", required=True)
            p.add_argument("--point")
        if name == "run":
            p.add_argument("--goal")
            p.add_argument("--phase", type=int)
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if not args.cmd:
        parser.print_usage(sys.stderr)
        return EXIT_USAGE
    repo = _repo(args.repo)
    if args.cmd == "check":
        findings = check(repo)
        for line in findings:
            print(line)
        print("skill chains: " + (
            "ok" if not findings else f"{len(findings)} finding(s)"))
        return EXIT_FINDINGS if findings else EXIT_OK
    if getattr(args, "point", None) is not None \
            and args.point not in INVOCATION_POINTS:
        print(f"error: --point must be one of {', '.join(INVOCATION_POINTS)}",
              file=sys.stderr)
        return EXIT_USAGE
    if args.cmd == "resolve":
        try:
            out = resolve(repo, args.subcommand, args.point)
        except ChainError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_FINDINGS
        _print(out)
        return EXIT_OK
    if args.phase is not None and args.phase < 1:
        print("error: --phase must be a positive integer", file=sys.stderr)
        return EXIT_USAGE
    try:
        code, out = run_chain(repo, args.subcommand, goal=args.goal,
                              phase=args.phase, point=args.point)
    except ChainError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_FINDINGS
    _print(out)
    if code == EXIT_OK and out["entries"]:
        names = ", ".join(e.get("id", "?") for e in out["entries"])
        print(f"skill_chains: {args.subcommand} -> {names}", file=sys.stderr)
    elif code != EXIT_OK:
        print(f"error: {out.get('status')}: {out.get('error', '')}",
              file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
