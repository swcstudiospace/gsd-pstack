#!/usr/bin/env python3
"""Subcommand dispatch and enforcement core for /gsd-poteto tools.

Phase 4 of the gsd-poteto Core upgrade programme (P-SPE-19, SPE-47136
to SPE-47138). The Phase 1 forensic found the orchestration layer
absent: /gsd-poteto took flags only and the suite entries were prose
contracts for a host LLM. This runner is the enforcement core the
Phase 5 primitives and the Phase 6/7 tool implementations plug into.
It does not execute tools itself; it resolves a subcommand (explicitly
named or autonomously selected), records the run, gates its state
transitions, and hands the caller a work order describing the tool's
contract (entry point, subagent, skills, verification leg).

Four mechanisms, each with conformance coverage in the self-test and
in tests/test_runner.py:

1. Selection with recorded rationale (SPE-47137). An explicit tool
   name always wins. Autonomous selection scores the prompt with the
   suite router's own patterns (suite_route.score_entry) for
   suite-linked tools and with the registry's declared cues for the
   estate-derived tools. Below the router's confidence threshold the
   run falls back to workbook-select, exactly like the router. When
   two materially different tools (different kind or different
   declared subagent) score within AMBIGUITY_MARGIN of each other, the
   runner refuses to guess: it parks the selection for HITL (exit 3,
   a yield object, and a line in .gsd/_dispatch/selections.jsonl).
   Every selection — explicit, autonomous, fallback, parked — records
   mode, score, cues matched and rationale.

2. Single-writer state (SPE-47136). The runner (with its gsd-run port)
   is the only writer of its run records, .gsd/<tool>/runs/<id>.json
   (run_record.py's .gsd/runs/ is a separate domain). It writes only
   under <repo>/.gsd/ — the
   Core-owned run-record area the Phase 3 boundary map assigns to
   Core. Any state path outside .gsd/ (a tool attempting its own
   state file, a write aimed at .planning/, a submodule path) is
   refused. Lifecycle truth in .planning/ continues to be written by
   GSD-Core's own workflows and CLI writers; the runner never writes
   there, and a tool's done verdict must cite GSD-produced artefacts
   or workbook checks — the runner mints neither.

3. Verdict-gated completion (SPE-47136). A run reaches `done` only
   through the verifying state and only with a verdict: the leg must
   be one the tool's registry record declares (a Workbook playbook, a
   declared artefact, or the named WW task covering the leg), the
   result must be "pass", and every check must carry evidence — either
   a command with exit_code 0, or an artefact path that exists under
   the target repo. A completion
   attempt without a verdict, with a failing result, or with
   evidence-free checks is refused and the record is left unchanged.

   Run ids match ``[A-Za-z0-9][A-Za-z0-9._-]*``, a transition holds the
   record's ``<run_id>.lock`` flock (shared with gsd-run) from re-read to
   claim release, and secret-shaped values in the prompt, notes and
   verdict are replaced with ``[REDACTED]`` before they are persisted. A check's
   artefact path is kept as given: it names a validated path in the repository.

4. Run records and resumability (SPE-47138). Every transition is
   persisted (atomic write, the ralph_milestone.py pattern) BEFORE
   the work order for that state is returned, so a killed run leaves
   a record whose last transition is the last thing that was actually
   authorised. `resume` reads the record and reports honestly what
   state the run stopped in and what is owed; it never invents
   progress.

Run states: selected -> running -> verifying -> done, with blocked,
failed and parked-hitl reachable as the contract specifies. Terminal:
done, blocked, failed.

Usage:
    runner.py [--repo ROOT] dispatch  [--tool NAME] [--prompt TEXT] [--dry-run] [--json]
    runner.py [--repo ROOT] transition --run ID --to STATE
                            [--verdict FILE] [--note TEXT] [--json]
    runner.py [--repo ROOT] resume    --run ID [--json]
    runner.py [--repo ROOT] status    --run ID [--json]
    runner.py --self-test

Exit codes: 0 ok, 1 fallback selection, 2 usage error,
3 blocked / parked for HITL / gate refusal, 4 run complete. A crash
exits 2, never the fallback code.
Standard library only, like the rest of the Core tooling.
"""

from __future__ import annotations

import argparse
import contextlib
import difflib
import fcntl
import importlib.util
import json
import os
import re
import sys
import tempfile
import traceback
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any, cast

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import core_contract  # noqa: E402
import fsio  # noqa: E402
import substrate_receipt  # noqa: E402

EXIT_OK = 0
EXIT_FALLBACK = 1
EXIT_USAGE = 2
EXIT_BLOCKED = 3
EXIT_COMPLETE = 4

STATE_ROOT = ".gsd"
DISPATCH_DIR = "_dispatch"
ACTIVE_CLAIM_NAME = "active.json"
AMBIGUITY_MARGIN = 1
FALLBACK_TOOL = "workbook-select"
RUN_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
REDACTED = "[REDACTED]"

# Programme-shape guard (SPE-48090): a prompt that commissions a
# programme of work -- materialising tracked phases, expanding a
# catalogue, running a multi-phase programme through a tracker -- is
# not a single-tool task, no matter how much task vocabulary (merge,
# PR, ship) it contains.
#
# Parking requires BOTH signals, so ordinary single-tool prompts that
# merely mention tracker or tooling vocabulary never false-park:
#   - at least one PROGRAMME_SCOPE_MARKERS match naming the
#     commissioning action itself, and
#   - at least PROGRAMME_MARKER_THRESHOLD distinct markers in total
#     (the scope marker plus supporting commissioning markers:
#     tracker mechanics, HITL process, catalogue/subcommand scope).
# Every marker names the commissioning shape, never a tool.
PROGRAMME_SCOPE_MARKERS = [
    r"\bprogram\s+(our|the)\s+codebases?\b",
    r"\bphases?\s+on\s+outstanding\s+milestones?\b",
]
PROGRAMME_MARKERS = [
    r"\blinear\s+issues?\b",
    r"\bsub[- ]issues?\b",
    r"\bnotion\b",
    r"\bhitl\b",
    r"\bblocking\s+questions?\b",
    r"\bcatalogue\b|\bcatalog\b",
    r"\bslash\s+command\b",
    r"\bsubcommands?\b",
]
PROGRAMME_MARKER_THRESHOLD = 3


def _programme_markers(text: str) -> list[str]:
    """Matched commissioning markers when the prompt is programme-shaped.

    Returns [] unless a programme-scope marker matched AND the total
    distinct marker count (scope plus supporting markers) reaches
    PROGRAMME_MARKER_THRESHOLD. Matches are reported as
    'programme:<pattern>' in cues_matched.
    """
    scope = [pat for pat in PROGRAMME_SCOPE_MARKERS if re.search(pat, text, re.IGNORECASE)]
    support = [pat for pat in PROGRAMME_MARKERS if re.search(pat, text, re.IGNORECASE)]
    if not scope or len(scope) + len(support) < PROGRAMME_MARKER_THRESHOLD:
        return []
    return scope + support


TERMINAL = ("done", "blocked", "failed")
TRANSITIONS = {
    "selected": ("running", "blocked", "failed", "parked-hitl"),
    "running": ("verifying", "blocked", "failed", "parked-hitl"),
    "verifying": ("done", "running", "blocked", "failed"),
    "parked-hitl": ("running", "blocked", "failed"),
    "done": (),
    "blocked": (),
    "failed": (),
}


class RunnerError(Exception):
    """Usage-level failure (bad run id, unknown tool, corrupt record)."""


class GateRefused(Exception):
    """The enforcement core refused the requested write or transition."""


def _load_sibling(name: str) -> ModuleType:
    path = Path(__file__).resolve().parent / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"runner_{name}", path)
    if spec is None or spec.loader is None:
        raise RunnerError(f"sibling module {name}.py not loadable from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    import suite_route as suite_route
    import superpowers_overlay as superpowers_overlay
    import tool_registry as tool_registry
else:
    tool_registry = _load_sibling("tool_registry")
    suite_route = _load_sibling("suite_route")
    superpowers_overlay = _load_sibling("superpowers_overlay")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _run_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"run-{stamp}-{uuid.uuid4().hex[:8]}"


def clean_text(text: str) -> str:
    """Text safe to persist: valid UTF-8 with secret-shaped values redacted.

    Redaction is by token shape (``core_contract.SECRET_PATTERNS``): an encoded
    or split secret is not recognised.
    """
    valid = text.encode("utf-8", "replace").decode("utf-8")
    return str(core_contract.scrub(valid, REDACTED))


def _cleaned(value: Any) -> Any:
    """``clean_text`` applied to every string ``json.dumps`` would write, keys included."""
    if isinstance(value, str):
        return clean_text(value)
    if isinstance(value, dict):
        return {_cleaned(key): _cleaned(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):  # json.dumps writes a tuple as an array
        return [_cleaned(item) for item in value]
    return value


def _cleaned_verdict(verdict: dict[str, Any]) -> dict[str, Any]:
    """``_cleaned`` for a validated verdict, leaving artefact paths unredacted so they still resolve."""
    cleaned: dict[str, Any] = _cleaned(verdict)
    for check, kept in zip(verdict["checks"], cleaned["checks"]):
        if "artefact" in check["evidence"]:
            path = check["evidence"]["artefact"]
            kept["evidence"]["artefact"] = path.encode("utf-8", "replace").decode("utf-8")
    return cleaned


# ---------------------------------------------------------------------------
# Single-writer state (SPE-47136)
# ---------------------------------------------------------------------------


def assert_state_path(repo: Path, path: Path) -> Path:
    """Resolve `path` and refuse anything outside <repo>/.gsd/.

    This is the single-writer gate: run state exists only under the
    Core-owned .gsd/ tree. A tool (or caller) aiming a state write at
    .planning/, a submodule, or anywhere else is refused, never
    redirected.
    """
    root = (repo / STATE_ROOT).resolve()
    resolved = path if path.is_absolute() else (repo / path)
    resolved = resolved.resolve()
    if resolved != root and root not in resolved.parents:
        raise GateRefused(
            f"state write refused: {path} resolves outside {STATE_ROOT}/ "
            "(run state is Core-owned under .gsd/ only; .planning/ is "
            "written by GSD-Core's own writers)"
        )
    return resolved


def atomic_write_json(path: Path, data: object) -> None:
    """Atomic replace; record order is kept (gsd-run writes the same bytes)."""
    fsio.atomic_write(path, json.dumps(data, indent=2) + "\n", mode=0o600)


def run_record_path(repo: Path, tool_name: str, run_id: str) -> Path:
    return assert_state_path(repo, Path(STATE_ROOT) / tool_name / "runs" / f"{run_id}.json")


def _record_problem(record: object) -> str | None:
    """Why a parsed file is not a run record (gsd-run words it the same)."""
    if not isinstance(record, dict):
        return "not an object"
    if not isinstance(record.get("status"), str) or record["status"] not in TRANSITIONS:
        return "no known status"
    transitions = record.get("transitions")
    if not isinstance(transitions, list) or not all(isinstance(t, dict) for t in transitions):
        return "no transitions"
    for key in ("tool", "run_id"):
        if not isinstance(record.get(key), str):
            return f"no {key}"
    return None


def find_run(repo: Path, run_id: str) -> tuple[dict[str, Any], Path]:
    if not isinstance(run_id, str) or not RUN_ID_RE.fullmatch(run_id):
        raise RunnerError(f"invalid run id {run_id!r}")
    base = assert_state_path(repo, Path(STATE_ROOT))
    # Exact filename match, never a glob over the unsanitised run_id:
    # glob metacharacters in run_id must not match another run's record.
    matches = [p for p in sorted(base.glob("*/runs/*.json")) if p.name == f"{run_id}.json"]
    if not matches:
        raise RunnerError(f"no run record for {run_id!r} under {STATE_ROOT}/")
    if len(matches) > 1:
        raise RunnerError(f"run id {run_id!r} is ambiguous: {len(matches)} records")
    path = matches[0]
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise RunnerError(f"run record {path} is corrupt: {exc}") from exc
    problem = _record_problem(record)
    # _persist writes where the record says it lives: one naming another file
    # would be copied there while this file kept its old state.
    if not problem and (record["run_id"], record["tool"]) != (run_id, path.parent.parent.name):
        problem = "run_id or tool does not match its path"
    if problem:
        raise RunnerError(f"run record {path} is corrupt: {problem}")
    return record, path


def _persist(repo: Path, record: dict[str, Any]) -> Path:
    path = run_record_path(repo, record["tool"], record["run_id"])
    atomic_write_json(path, record)
    return path


def _create_record(repo: Path, record: dict[str, Any]) -> Path:
    """Initial run-record creation via O_EXCL: never overwrites an
    existing record file (later transitions use atomic replace)."""
    path = run_record_path(repo, record["tool"], record["run_id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(record, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        try:
            path.unlink()
        except OSError:
            pass
        raise
    return path


def _active_claim_path(repo: Path, tool_name: str) -> Path:
    return assert_state_path(repo, Path(STATE_ROOT) / tool_name / ACTIVE_CLAIM_NAME)


def _claim_holder_locked(repo: Path, fd: int) -> dict[str, Any] | None:
    """Live holder named by the claim file, read under its flock.

    The claim names the holder run; the holder is live only while its
    record exists in a non-terminal state. Empty, corrupt, released,
    terminal-holder and missing-holder claims are all stale (None):
    every write to the claim happens under the flock, so a reader
    holding the flock never observes a claim mid-write."""
    try:
        raw = os.pread(fd, 65536, 0)
        holder_id = json.loads(raw.decode("utf-8"))["run_id"]
    except (OSError, ValueError, KeyError, TypeError, UnicodeDecodeError):
        return None
    if not holder_id:
        return None
    try:
        record, _ = find_run(repo, holder_id)
    except RunnerError:
        return None
    if record.get("status") in TERMINAL:
        return None
    return _holder_info(record)


def _write_claim_locked(fd: int, payload: dict[str, Any]) -> None:
    data = (json.dumps(payload, indent=2) + "\n").encode("utf-8")
    os.lseek(fd, 0, os.SEEK_SET)
    os.write(fd, data)
    os.ftruncate(fd, len(data))
    os.fsync(fd)


def _claim_active(repo: Path, tool_name: str, run_id: str) -> dict[str, Any] | None:
    """Claim the tool's active slot for ``run_id`` under flock.

    Returns None when claimed. When a live holder owns the slot,
    returns its holder info and the caller refuses (deleting its own
    just-created record). The check-and-write is serialized by an
    exclusive flock on the claim file, so exactly one concurrent
    dispatcher claims the slot; a stale claim (holder terminal or
    record missing) is overwritten under the same flock. Callers
    create their run record (O_EXCL) BEFORE claiming, so a live
    holder named by the claim always has a readable record."""
    path = _active_claim_path(repo, tool_name)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        holder = _claim_holder_locked(repo, fd)
        if holder is not None:
            return holder
        _write_claim_locked(fd, {"run_id": run_id, "tool": tool_name, "status": "selected"})
        return None
    finally:
        os.close(fd)


def _release_active(repo: Path, record: dict[str, Any]) -> None:
    """Best-effort release of the active claim owned by this run:
    under the claim flock, replace it with a released marker naming
    no holder (the file itself stays as evidence)."""
    try:
        path = _active_claim_path(repo, record["tool"])
        fd = os.open(path, os.O_RDWR)
    except (OSError, GateRefused):
        return
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            claim = json.loads(os.pread(fd, 65536, 0).decode("utf-8"))
        except (OSError, ValueError, UnicodeDecodeError):
            return
        if claim.get("run_id") == record["run_id"]:
            _write_claim_locked(
                fd,
                {"run_id": None, "tool": record["tool"], "status": "terminal"},
            )
    except (OSError, AttributeError):
        pass
    finally:
        os.close(fd)


def _log_selection(repo: Path, record: dict[str, Any]) -> None:
    """Append a selection record via the sole writer, suite_route."""
    path = assert_state_path(repo, Path(STATE_ROOT) / DISPATCH_DIR / "selections.jsonl")
    suite_route.append_selection_log(path, record)


# ---------------------------------------------------------------------------
# Selection with recorded rationale (SPE-47137)
# ---------------------------------------------------------------------------


def _tool_workbook(tool: dict[str, Any] | None) -> str | None:
    """The one workbook bound for a tool: its sole registry leg, else None."""
    if not tool:
        return None
    playbooks = (tool.get("verification") or {}).get("playbooks") or []
    return playbooks[0] if len(playbooks) == 1 else None


def _collapsed_name_text(text: str) -> str:
    return re.sub(r"[-\s]+", "-", text.lower())


def _bare_name_hits(text: str, name: str) -> tuple[bool, bool]:
    """(extended_hit, hyphen_hit) bare-name tests for a tool name."""
    parts = name.lower().split("-")
    extended = r"(?<![\w-])" + r"[- ]".join(re.escape(p) for p in parts) + r"(?![\w-])"
    extended_hit = re.search(extended, text.lower()) is not None
    hyphen_hit = re.search(r"\b" + re.escape(name) + r"\b", text, re.IGNORECASE) is not None
    return extended_hit, hyphen_hit


def score_tool(text: str, tool: dict[str, Any]) -> tuple[int, list[str]]:
    """Score one tool against a prompt; return (score, cues matched).

    Single +5 bare-name bonus: suite-linked tools already earn +5 from
    the bare-entry pattern inside score_entry, so the runner adds +5
    only when the extended (space-or-hyphen) test hits and the
    hyphen-only pattern misses. Any other pattern/cue whose matched
    text is only the bare name itself is suppressed, so the name
    contributes exactly +5 in total. Null-suite tools earn +5 iff the
    extended test hits, with name-literal cue matches suppressed.
    """
    # Cue regexes see the suite router's bounded head (quadratic on long
    # lines); bare names are linear and searched in the whole text.
    head = suite_route.cue_head(text)
    score = 0
    matched: list[str] = []
    name = tool["name"]
    extended_hit, hyphen_hit = _bare_name_hits(text, name)
    name_hit = extended_hit or hyphen_hit
    suite_entry = tool.get("suite_entry")
    if suite_entry and suite_entry in suite_route.ENTRY_KEYS:
        bare = suite_route._EXPLICIT_PATTERNS.get(suite_entry)
        for pat, weight, entry_hit in suite_route.entry_hits(text, suite_entry):
            if name_hit and pat is not bare and _collapsed_name_text(entry_hit.group(0)) == name.lower():
                continue
            score += int(weight)
            matched.append(f"suite:{pat.pattern}")
        if extended_hit and not hyphen_hit:
            score += 5
            matched.append(f"name:{name}")
    elif extended_hit:
        score += 5
        matched.append(f"name:{name}")
    for pattern, weight, family in tool.get("cues") or []:
        hit = re.search(pattern, head, re.IGNORECASE)
        if hit is None:
            continue
        if extended_hit and _collapsed_name_text(hit.group(0)) == name.lower():
            continue
        score += int(weight)
        matched.append(f"cue:{family}:{pattern}")
    return score, matched


def _first_token_hit(by_name: dict[str, Any], prompt: str) -> tuple[dict[str, Any], str] | None:
    """First-token explicit hit: (tool, effective_prompt) or None.

    Exact registry-name match on the first whitespace-delimited field
    after dropping one leading ``/``, lowercasing, and stripping
    trailing ``:;,`` repeatedly. Unknown tokens are never an error.
    """
    raw = (prompt or "").lstrip()
    if not raw:
        return None
    fields = raw.split(None, 1)
    token = fields[0]
    if token.startswith("/"):
        token = token[1:]
    token = token.lower().rstrip(":;,")
    tool = by_name.get(token)
    if tool is None:
        return None
    remainder = fields[1].lstrip() if len(fields) > 1 else ""
    if remainder.startswith(":"):
        remainder = remainder[1:].lstrip()
    return tool, remainder


def _materially_different(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return bool(a["kind"] != b["kind"] or a["subagent"] != b["subagent"])


NEAR_MISS_CUTOFF = 0.8
NEAR_MISS_MAX_SUGGESTIONS = 3
_NEAR_MISS_SLUG = re.compile(r"^[a-z0-9]+(?:[-_][a-z0-9]+)+$")
_NEAR_MISS_SLASH_SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def near_miss(by_name: dict[str, Any], prompt: str) -> dict[str, Any] | None:
    """Detect a first token that looks like a mistyped registered name.

    Same token normalisation as ``_first_token_hit``. Returns None for an
    empty prompt, an exact registry name, or anything that is not
    name-shaped (plain words never warn). Otherwise
    ``{"token", "reason": "separator"|"prefix"|"typo", "suggestions"}``.
    """
    raw = (prompt or "").lstrip()
    if not raw:
        return None
    token = raw.split(None, 1)[0]
    slashed = token.startswith("/")
    if slashed:
        token = token[1:]
    token = token.lower().rstrip(":;,")
    if not token or token in by_name:
        return None
    if not (_NEAR_MISS_SLUG.match(token) or (slashed and _NEAR_MISS_SLASH_SLUG.match(token))):
        return None
    norm = token.replace("_", "-")
    if norm != token and norm in by_name:
        return {"token": token, "reason": "separator", "suggestions": [norm]}
    names = sorted(by_name)
    if len(norm) >= 4:
        prefixed = [name for name in names if name.startswith(norm) and name != norm]
        if prefixed:
            return {"token": token, "reason": "prefix", "suggestions": prefixed[:NEAR_MISS_MAX_SUGGESTIONS]}
    close = difflib.get_close_matches(norm, names, n=len(names), cutoff=NEAR_MISS_CUTOFF)
    if not close:
        return None

    def _ratio(name: str) -> float:
        matcher = difflib.SequenceMatcher()
        matcher.set_seq2(norm)
        matcher.set_seq1(name)
        return matcher.ratio()

    close.sort(key=lambda name: (-_ratio(name), name))
    return {"token": token, "reason": "typo", "suggestions": close[:NEAR_MISS_MAX_SUGGESTIONS]}


def select_tool(
    registry: dict[str, Any], prompt: str, explicit: str | None, strict_first_token: bool = False
) -> dict[str, Any]:
    """Resolve a tool for a prompt. Never guesses through ambiguity.

    A first token that nearly names a registered subcommand (separator
    variant, prefix, close typo) adds ``warnings`` and ``near_miss`` to
    the selection; ``strict_first_token`` raises RunnerError instead.
    Selection itself is otherwise unchanged.
    """
    selection = _select_tool(registry, prompt, explicit)
    if explicit is not None or selection["mode"] == "explicit_first_token":
        return selection
    near = near_miss(tool_registry.tools_by_name(registry), prompt)
    if near is None:
        return selection
    head = (
        f"first token '{near['token']}' is not a registered subcommand; did you mean {', '.join(near['suggestions'])}? "
    )
    if strict_first_token:
        raise RunnerError(head + "Nothing was recorded; use the exact name, or pass --tool NAME to be explicit.")
    selection["warnings"] = [
        head + f"Routing continued autonomously (mode {selection['mode']}); "
        "pass --tool NAME to be explicit, or --strict-first-token to make this an error."
    ]
    selection["near_miss"] = near
    return selection


def _select_tool(registry: dict[str, Any], prompt: str, explicit: str | None) -> dict[str, Any]:
    by_name = tool_registry.tools_by_name(registry)
    if explicit is not None:
        tool = by_name.get(explicit)
        if tool is None:
            raise RunnerError(f"unknown tool {explicit!r}; registry has: " + ", ".join(sorted(by_name)))
        return {
            "mode": "explicit",
            "tool": tool["name"],
            "score": None,
            "cues_matched": [f"name:{tool['name']}"],
            "rivals": [],
            "rationale": f"explicitly named subcommand {tool['name']!r} always wins over autonomous selection",
            "effective_prompt": prompt or "",
            "entry": tool.get("suite_entry"),
            "workbook": _tool_workbook(tool),
        }
    hit = _first_token_hit(by_name, prompt)
    if hit is not None:
        tool, remainder = hit
        return {
            "mode": "explicit_first_token",
            "tool": tool["name"],
            "score": None,
            "cues_matched": [f"first_token:{tool['name']}"],
            "rivals": [],
            "rationale": f"first token names subcommand {tool['name']!r}; explicit first token always wins",
            "effective_prompt": remainder,
            "entry": tool.get("suite_entry"),
            "workbook": _tool_workbook(tool),
        }
    text = prompt or ""
    markers = _programme_markers(text)
    if markers:
        return {
            "mode": "parked",
            "tool": None,
            "score": None,
            "cues_matched": [f"programme:{pat}" for pat in markers],
            "rivals": [],
            "candidates": [],
            "reason": "programme-shaped-prompt",
            "question": (
                "This prompt commissions a programme of work "
                "(tracked phases, catalogue scope, multi-step "
                "mechanics), not a single tool run. How should it "
                "be handled -- as a programme, or narrowed to one "
                "named tool?"
            ),
            "rationale": (
                f"programme-shaped prompt: {len(markers)} distinct "
                f"commissioning markers at or above the threshold "
                f"{PROGRAMME_MARKER_THRESHOLD} with a programme-scope "
                "marker; parking for a human decision instead of "
                "letting task vocabulary pick a single tool"
            ),
        }
    scored = []
    for idx, tool in enumerate(registry["tools"]):
        if tool["name"] == FALLBACK_TOOL:
            continue  # the fallback target is never a scored candidate
        score, matched = score_tool(text, tool)
        scored.append((-score, idx, tool, matched))
    scored.sort(key=lambda item: (item[0], item[1]))
    threshold = suite_route.CONFIDENCE_THRESHOLD
    if not scored or -scored[0][0] < threshold:
        best = -scored[0][0] if scored else 0
        fallback_tool = by_name.get(FALLBACK_TOOL) or {}
        return {
            "mode": "fallback",
            "tool": FALLBACK_TOOL,
            "score": best,
            "cues_matched": scored[0][3] if scored else [],
            "rivals": [],
            "rationale": (
                f"best autonomous score {best} is below the router confidence "
                f"threshold {threshold}; falling back to {FALLBACK_TOOL} "
                "(workbook selection), as the suite router does"
            ),
            "effective_prompt": text,
            "entry": fallback_tool.get("suite_entry"),
            "workbook": _tool_workbook(fallback_tool or None),
        }
    best_score, best_tool, best_matched = -scored[0][0], scored[0][2], scored[0][3]
    rivals = []
    for neg, _idx, tool, matched in scored[1:]:
        score = -neg
        if score >= threshold and best_score - score <= AMBIGUITY_MARGIN and _materially_different(best_tool, tool):
            rivals.append({"tool": tool["name"], "score": score, "cues_matched": matched})
    if rivals:
        candidates = [{"tool": best_tool["name"], "score": best_score, "cues_matched": best_matched}] + rivals
        return {
            "mode": "parked",
            "tool": None,
            "score": best_score,
            "cues_matched": best_matched,
            "rivals": rivals,
            "candidates": candidates,
            "reason": "ambiguous-selection",
            "question": (
                "Which tool should run? Candidates scored within "
                f"{AMBIGUITY_MARGIN} of each other and differ materially."
            ),
            "rationale": (
                "materially different tools scored within "
                f"{AMBIGUITY_MARGIN} of each other; parking for a human "
                "decision instead of guessing"
            ),
            "effective_prompt": text,
            "entry": None,
            "workbook": None,
        }
    return {
        "mode": "autonomous",
        "tool": best_tool["name"],
        "score": best_score,
        "cues_matched": best_matched,
        "rivals": rivals,
        "rationale": (
            f"highest router/cue score {best_score} at or above threshold "
            f"{threshold}, with no materially different rival within "
            f"{AMBIGUITY_MARGIN}"
        ),
        "effective_prompt": text,
        "entry": best_tool.get("suite_entry"),
        "workbook": _tool_workbook(best_tool),
    }


# ---------------------------------------------------------------------------
# Verdict gate (SPE-47136)
# ---------------------------------------------------------------------------


def _artefact_in_repo(repo: Path, artefact: object) -> bool:
    """An artefact is evidence only if it names something inside the repository."""
    if not isinstance(artefact, str):
        return False
    path = repo / artefact
    return path.exists() and repo.resolve() in path.resolve().parents


def validate_verdict(repo: Path, tool: dict[str, Any], verdict: object) -> list[str]:
    """Evidence rules for a completion verdict ([] = verdict stands)."""
    errors: list[str] = []
    if not isinstance(verdict, dict):
        return ["verdict must be a JSON object produced by the tool's verification leg"]
    verification = tool["verification"]
    legs = list(verification.get("playbooks") or []) + list(verification.get("artefacts") or [])
    if verification.get("ww_task"):
        legs.append(verification["ww_task"])
    leg = verdict.get("leg")
    if leg not in legs:
        errors.append(
            f"verdict leg {leg!r} is not a leg this tool declares "
            f"(declared: {legs or 'none'}); a run may only be completed by "
            "its own workbook/artefact leg"
        )
    if verdict.get("result") != "pass":
        errors.append(f"verdict result must be 'pass' (got {verdict.get('result')!r})")
    checks = verdict.get("checks")
    if not isinstance(checks, list) or not checks:
        errors.append("verdict must carry at least one check")
        checks = []
    for i, check in enumerate(checks):
        if not isinstance(check, dict) or not check.get("name"):
            errors.append(f"check {i}: missing name")
            continue
        evidence = check.get("evidence")
        if not isinstance(evidence, dict):
            errors.append(f"check {check['name']!r}: no evidence object")
            continue
        has_command = "command" in evidence
        has_artefact = "artefact" in evidence
        if has_command == has_artefact:
            errors.append(
                f"check {check['name']!r}: evidence must be exactly one of {{command, exit_code}} or {{artefact}}"
            )
            continue
        if has_command:
            # An exit status is the integer 0; `false == 0` in Python, so compare the type too.
            if type(evidence.get("exit_code")) is not int or evidence["exit_code"] != 0:
                errors.append(
                    f"check {check['name']!r}: command evidence exit_code must be 0 (got {evidence.get('exit_code')!r})"
                )
        else:
            artefact = evidence["artefact"]
            if not _artefact_in_repo(repo, artefact):
                errors.append(f"check {check['name']!r}: artefact evidence {artefact!r} does not exist under the repo")
    return errors


# ---------------------------------------------------------------------------
# Dispatch, transitions, resume (SPE-47137 / SPE-47138)
# ---------------------------------------------------------------------------


def _work_order(tool: dict[str, Any], record: dict[str, Any], superpowers: list[str] | None = None) -> dict[str, Any]:
    return {
        "run_id": record["run_id"],
        "tool": tool["name"],
        "workbook": _tool_workbook(tool),
        "kind": tool["kind"],
        "workflow": tool["workflow"],
        "subagent": tool["subagent"],
        "skills": tool["skills"],
        "superpowers": list(superpowers or []),
        "entry_point": tool["entry_point"],
        "verification": tool["verification"],
        "termination": tool["termination"],
        "failure": tool["failure"],
        "state_dir": tool["state_dir"],
        "record_path": record["record_path"],
    }


def _holder_info(record: dict[str, Any]) -> dict[str, Any]:
    # The holder scan reads records unchecked: a damaged one that still names
    # its tool keeps holding it.
    transitions = record.get("transitions")
    if not isinstance(transitions, list):
        transitions = []
    status = record.get("status")
    return {
        "run_id": record.get("run_id"),
        "tool": record.get("tool"),
        "status": status,
        "last_transition": transitions[-1] if transitions else None,
        "next_allowed": list(TRANSITIONS.get(status, ())) if isinstance(status, str) else [],
    }


def _lock_holders(repo: Path, tool_names: set[str]) -> list[dict[str, Any]]:
    """Scan: non-terminal records for the given tools (holder info)."""
    holders: list[dict[str, Any]] = []
    try:
        base = assert_state_path(repo, Path(STATE_ROOT))
    except GateRefused:
        return holders
    if not base.exists():
        return holders
    for path in sorted(base.glob("*/runs/*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict) or not isinstance(record.get("tool"), str):
            continue
        if record["tool"] in tool_names and record.get("status") not in TERMINAL:
            holders.append(_holder_info(record))
    return holders


def _concurrency_refusal(selection: dict[str, Any], holders: list[dict[str, Any]]) -> tuple[int, dict[str, Any]]:
    first = holders[0]
    return EXIT_BLOCKED, {
        "selection": selection,
        "lock_holders": holders,
        "existing_run": first,
        "refusal": {
            "reason": "same-tool-non-terminal-run",
            "existing_run_id": first["run_id"],
            "tool": first["tool"],
            "status": first["status"],
            "last_transition": first["last_transition"],
            "next_allowed": first["next_allowed"],
        },
    }


def _work_order_preview(tool: dict[str, Any], superpowers: list[str] | None = None) -> dict[str, Any]:
    order = _work_order(tool, {"run_id": None, "record_path": None}, superpowers)
    order.pop("run_id", None)
    order.pop("record_path", None)
    return order


def _superpowers_skills(repo: Path, tool: dict[str, Any]) -> list[str]:
    """Worker Superpowers skills a subcommand's brief carries (overlay)."""
    try:
        overlay, _ = superpowers_overlay.load(repo)
    except superpowers_overlay.OverlayError:
        return []
    return superpowers_overlay.skills_for(overlay, tool.get("name", ""))


def _continuum_plane_installed() -> bool:
    """Whether this host has the built continuum kernel package. Asked without loading the adapter, so a
    host with no plane reports nothing of it, whatever state the adapter is in. Never raises:
    ``os.path`` leaves an unknown home as ``~`` and answers False for what it cannot look at."""
    default = os.path.expanduser("~/src/wave3/continuum-kernel/package")
    package = os.environ.get("CONTINUUM_KERNEL_PACKAGE") or default
    return os.path.isfile(os.path.join(package, "dist", "src", "index.js"))  # what the bridge imports


def _continuum_mirror_timeout() -> int:
    try:
        return int(os.environ.get("CONTINUUM_MIRROR_TIMEOUT_S", "10"))
    except ValueError:
        return 10


def dispatch(
    repo: Path,
    registry: dict[str, Any],
    prompt: str = "",
    explicit: str | None = None,
    dry_run: bool = False,
    strict_first_token: bool = False,
) -> tuple[int, dict[str, Any]]:
    """Resolve a tool and record the run BEFORE any work is described.

    With ``dry_run=True`` nothing is persisted or logged (parked
    included), no run_id/record_path is minted, and exit codes mirror
    real dispatch (0/1/3); the lock scan is advisory only. Real
    dispatch refuses (EXIT_BLOCKED, holder named) while a same-tool
    non-terminal record is live: a pre-dispatch scan, then O_EXCL
    run-record creation plus a per-tool active claim (flock-serialized
    check-and-write) claimed after the record exists, so exactly one
    concurrent dispatch wins. The claim is released when the holder
    reaches a terminal state. If anything raises once the record exists,
    the run is moved to failed (releasing the claim) before the exception
    propagates: the caller never learned its run_id and could not close it.

    ``strict_first_token=True`` turns a near-miss first token into a
    RunnerError raised before anything is recorded or logged.
    """
    prompt = prompt.encode("utf-8", "replace").decode("utf-8")
    selection = select_tool(registry, prompt, explicit, strict_first_token)
    log_record = {
        "prompt": prompt,
        "effective_prompt": (selection["effective_prompt"] if selection["mode"] == "explicit_first_token" else None),
        "mode": selection["mode"],
        "tool": selection["tool"],
        "entry": selection.get("entry"),
        "workbook": selection.get("workbook"),
        "score": selection["score"],
        "cues_matched": selection["cues_matched"],
        "rivals": selection["rivals"],
        "rationale": selection["rationale"],
    }
    if selection["mode"] == "parked":
        hitl = {
            "action": "yield",
            "needs": "human-decision",
            "reason": selection.get("reason", "ambiguous-selection"),
            "prompt": prompt,
            "candidates": selection["candidates"],
            "question": selection.get(
                "question",
                "Which tool should run? Candidates scored within "
                f"{AMBIGUITY_MARGIN} of each other and differ materially.",
            ),
        }
        if dry_run:
            holders = _lock_holders(repo, {c["tool"] for c in selection["candidates"]})
            return EXIT_BLOCKED, {"selection": selection, "hitl": hitl, "would_persist": False, "lock_holders": holders}
        _log_selection(repo, _cleaned({**log_record, "run_id": None}))
        return EXIT_BLOCKED, {"selection": selection, "hitl": hitl}
    tool = tool_registry.tools_by_name(registry)[selection["tool"]]
    sp_skills = _superpowers_skills(repo, tool)
    if dry_run:
        code = EXIT_FALLBACK if selection["mode"] == "fallback" else EXIT_OK
        return code, {
            "selection": selection,
            "work_order_preview": _work_order_preview(tool, sp_skills),
            "would_persist": False,
            "lock_holders": _lock_holders(repo, {tool["name"]}),
        }
    holders = _lock_holders(repo, {tool["name"]})
    if holders:
        return _concurrency_refusal(selection, holders)
    record = None
    path = None
    root = repo.resolve()
    for _attempt in range(5):
        record = _cleaned(
            {
                "run_id": _run_id(),
                "tool": tool["name"],
                "status": "selected",
                "prompt": selection["effective_prompt"],
                "selection": {
                    k: selection[k]
                    for k in (
                        "mode",
                        "tool",
                        "score",
                        "cues_matched",
                        "rivals",
                        "rationale",
                        "effective_prompt",
                        "entry",
                        "workbook",
                    )
                },
                "verdict": None,
                "transitions": [
                    {
                        "seq": 1,
                        "from": None,
                        "to": "selected",
                        "at": _now(),
                        "note": "record created before work; selection rationale attached",
                    }
                ],
            }
        )
        path = run_record_path(repo, tool["name"], record["run_id"])
        # Written once: a second write here could undo a transition that
        # another process made after the record appeared.
        record["record_path"] = str(path.relative_to(root)) if path.is_relative_to(root) else str(path)
        try:
            _create_record(repo, record)
            break
        except FileExistsError:
            path = None
    if path is None or record is None:
        raise RunnerError("could not mint a unique run id")
    # Only a killed process leaves a selected record behind (it stays resumable).
    try:
        holder = _claim_active(repo, tool["name"], record["run_id"])
        if holder is not None:
            path.unlink(missing_ok=True)
            return _concurrency_refusal(selection, [holder])
        _log_selection(repo, _cleaned({**log_record, "run_id": record["run_id"]}))
        # Continuum mirror (Wave 3): create the node at proposed now, so a
        # dispatched-but-never-transitioned run exists in the continuum and
        # a first transition that is illegal from proposed is not refused
        # against a bridge-auto-created node and lost. Never raises into
        # dispatch: failures are outboxed/unavailable by the adapter. A host
        # without a plane is skipped before the adapter is loaded.
        continuum_report: dict[str, Any] | None = None
        if os.environ.get("CONTINUUM_MIRROR", "1") != "0" and _continuum_plane_installed():
            try:
                _continuum = _load_sibling("continuum_adapter")
                _result = _continuum.mirror_dispatch(record, repo=repo, timeout=_continuum_mirror_timeout())
                continuum_report = {"continuum": _result}
            except Exception as exc:
                continuum_report = {"continuum": {"mirrored": False, "error": str(exc)}}
        code = EXIT_FALLBACK if selection["mode"] == "fallback" else EXIT_OK
        out = {"selection": selection, "work_order": _work_order(tool, record, sp_skills)}
        if continuum_report:
            out.update(continuum_report)
        return code, out
    except BaseException:
        # Best effort: a failure to close the run must not replace the original error.
        with contextlib.suppress(Exception):
            transition(
                repo, registry, record["run_id"], "failed", note="dispatch raised before returning the work order"
            )
        raise


def transition(
    repo: Path,
    registry: dict[str, Any],
    run_id: str,
    to: str,
    verdict: dict[str, Any] | None = None,
    note: str = "",
    *,
    expect_transitions: int | None = None,
) -> tuple[int, dict[str, Any]]:
    """Move a run to a new state, persisting the transition first.

    The record's lock is held from re-read to claim release, so of two
    conflicting moves only one is judged against any given state.
    ``expect_transitions`` refuses a run that has moved since the caller
    read that many transitions.
    """
    _, path = find_run(repo, run_id)
    # with_suffix swaps only the trailing ".json" (run-1.2.json -> run-1.2.lock), so dotted
    # ids never share a lock. The sidecar is only flocked, never written through, and whoever
    # can plant one here can already rewrite the record beside it.
    with fsio.locked(path.with_suffix(".lock")):
        record, _ = find_run(repo, run_id)
        current = record["status"]
        if to not in TRANSITIONS:
            raise RunnerError(f"unknown state {to!r}; states: {', '.join(TRANSITIONS)}")
        if expect_transitions is not None and len(record["transitions"]) != expect_transitions:
            raise GateRefused(f"run {run_id} has moved on (now {current})")
        if to not in TRANSITIONS[current]:
            raise GateRefused(
                f"transition {current} -> {to} is not allowed "
                f"(from {current}: {', '.join(TRANSITIONS[current]) or 'terminal'})"
            )
        if to == "done":
            tool = tool_registry.tools_by_name(registry).get(record["tool"])
            if tool is None:
                raise RunnerError(f"run record {path} is corrupt: unknown tool")
            errors = validate_verdict(repo, tool, verdict)
            if errors:
                raise GateRefused("completion refused: " + "; ".join(errors))
            record["verdict"] = _cleaned_verdict(cast("dict[str, Any]", verdict))  # validated above
        record["status"] = to
        record["transitions"].append(
            {
                "seq": len(record["transitions"]) + 1,
                "from": current,
                "to": to,
                "at": _now(),
                "note": clean_text(note) or f"{current} -> {to}",
            }
        )
        _persist(repo, record)
        if to in TERMINAL:
            _release_active(repo, record)
    # Outside the run's lock: a slow Substrate must not hold up another writer.
    if to in TERMINAL:
        substrate_receipt.report(record)
    # Continuum mirror (Wave 3, adapter spec strangler step 1): dual-write
    # the transition to the continuum ledger through continuum_adapter.
    # The hook sits here — after the record is persisted — because this
    # is the one point where a *validated* verdict exists for a ->done
    # transition (validate_verdict ran above, before the persist; the
    # adapter seeds the LAND evidence receipt from that verdict). The
    # import is lazy and guarded: a missing adapter module never breaks
    # the runner, and adapter errors are outboxed by the adapter itself,
    # never raised here.
    continuum_report: dict[str, Any] | None = None
    if os.environ.get("CONTINUUM_MIRROR", "1") != "0" and _continuum_plane_installed():
        try:
            _continuum = _load_sibling("continuum_adapter")
            _mirror_timeout = _continuum_mirror_timeout()
            _result = _continuum.mirror_transition(
                current,
                to,
                verdict=verdict if to == "done" else None,
                record=record,
                repo=repo,
                note=note,
                timeout=_mirror_timeout,
            )
            # Report every refusal/noop/why/error here, always: a
            # why-only result previously vanished unless a flush
            # happened to replay something, leaving local and
            # continuum state diverging with no trace. Flush only on
            # mirrored/refused (never noop, so verifying transitions
            # do not re-trigger it), with the runner timeout, and the
            # adapter stops at the first failed entry, so one local
            # transition blocks for at most one bridge timeout.
            _reportable = (
                _result.get("mirrored")
                or _result.get("refused")
                or _result.get("noop")
                or _result.get("why")
                or _result.get("error")
                or _result.get("unavailable")
                or "outboxed" in _result
            )
            if _reportable:
                continuum_report = {"continuum": _result}
                if _result.get("mirrored") or _result.get("refused"):
                    try:
                        continuum_report["continuum_flush"] = _continuum.flush_outbox(repo, timeout=_mirror_timeout)
                    except Exception as exc:
                        continuum_report["continuum_flush_error"] = str(exc)
        except Exception as exc:
            continuum_report = {"continuum": {"mirrored": False, "error": str(exc)}}
    code = EXIT_COMPLETE if to == "done" else EXIT_BLOCKED if to in ("blocked", "parked-hitl") else EXIT_OK
    out = {"run_id": run_id, "tool": record["tool"], "status": to, "transitions": len(record["transitions"])}
    if continuum_report:
        out.update(continuum_report)
    return code, out


def resume(repo: Path, run_id: str) -> dict[str, Any]:
    """Honest read of a run record: what state it stopped in, what is owed."""
    record, path = find_run(repo, run_id)
    status = record["status"]
    last = record["transitions"][-1] if record["transitions"] else None
    owed = {
        "selected": "dispatch was recorded but the run never started; start it (selected -> running) or mark it failed",
        "running": "work was in progress when the record stopped; verify the work's real state before transitioning to verifying",
        "verifying": "verification was in progress; re-run the tool's declared leg and submit its verdict",
        "parked-hitl": "a human decision is owed (see the selection rationale) before the run can proceed",
        "done": "nothing; the run completed with a recorded verdict",
        "blocked": "nothing automatic; the blocking reason is in the transition notes",
        "failed": "nothing; the run failed and the record is its report",
    }[status]
    report = {
        "run_id": run_id,
        "tool": record["tool"],
        "status": status,
        "terminal": status in TERMINAL,
        "interrupted": status not in TERMINAL,
        "last_transition": last,
        "transitions_recorded": len(record["transitions"]),
        "verdict_recorded": record.get("verdict") is not None,
        "owed": owed,
        "next_allowed": list(TRANSITIONS[status]),
        "record_path": str(path),
    }
    # Continuum (Wave 3, adapter spec strangler step 3): a blocked run
    # is not a dead end — in the continuum it is `held`, waiting in
    # place with its origin recorded, and it resumes in place via
    # continuum_adapter.resume_blocked_run. Consult the adapter when
    # the node exists; any adapter/plane failure leaves the honest
    # local report above untouched.
    if status == "blocked" and _continuum_plane_installed():
        try:
            _continuum = _load_sibling("continuum_adapter")
            _node = _continuum.continuum_state_for_run(repo, run_id)
            if _node.get("exists"):
                report["continuum"] = _node
                if _node.get("state") == "held":
                    report["owed"] = (
                        "the run is held in the continuum "
                        f"(node {_node.get('node_id')}, origin "
                        f"{_node.get('hold_origin')}: "
                        f"{_node.get('hold_reason') or 'no reason recorded'}) "
                        "and can be resumed in place via "
                        "continuum_adapter.resume_blocked_run — the local "
                        "record still reads blocked (its table is "
                        "terminal) until a later wave retires it; the "
                        "ledger is the phase truth"
                    )
        except Exception:  # code-quality: allow[swallowed-exception] the local report stands without the plane
            pass
    return report


# ---------------------------------------------------------------------------
# Self-test (conformance fixtures; the unittest suite mirrors these)
# ---------------------------------------------------------------------------


def _fixture_registry() -> dict[str, Any]:
    def tool(name: str, kind: str, subagent: str, cues: list[list[object]], playbooks: list[str]) -> dict[str, Any]:
        return {
            "name": name,
            "kind": kind,
            "suite_entry": None,
            "workflow": f"{name} workflow",
            "subagent": subagent,
            "skills": [],
            "cues": cues,
            "verification": {
                "playbooks": playbooks,
                "artefacts": [],
                "done_check": f"{name} done-check",
                "ww_task": None,
            },
            "termination": f"{name} terminates",
            "failure": f"{name} parks",
            "coverage": "covered",
            "entry_point": {"type": "contract", "ref": "omp-plugin/docs/command-suite.md#fixture"},
            "state_dir": f".gsd/{name}",
        }

    return {
        "registry_version": 1,
        "cue_namespace": {
            "version": 1,
            "governed_by": "fixture",
            "families": {
                "capability": {
                    "description": "fixture capability cues",
                    "weights": [2, 3, 4, 5],
                },
            },
        },
        "tools": [
            tool(
                "alpha-fix",
                "task",
                "single worker",
                [[r"\balpha fix\b", 5, "capability"]],
                ["plugins/pstack/skills/poteto-mode/playbooks/fix.md"],
            ),
            tool(
                "beta-build",
                "swarm",
                "workpool",
                [[r"\bbeta build\b", 5, "capability"]],
                ["plugins/pstack/skills/poteto-mode/playbooks/build.md"],
            ),
            tool(
                "workbook-select", "task", "single worker", [], ["plugins/pstack/skills/poteto-mode/playbooks/quick.md"]
            ),
        ],
    }


def self_test() -> int:
    checks = 0
    failures: list[str] = []

    def check(cond: bool, label: str) -> None:
        nonlocal checks
        checks += 1
        if not cond:
            failures.append(label)

    registry = _fixture_registry()
    check(tool_registry.validate_registry(registry) == [], "fixture registry validates")

    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / "plugins/pstack/skills/poteto-mode/playbooks").mkdir(parents=True)
        (repo / "plugins/pstack/skills/poteto-mode/playbooks/fix.md").write_text("# fix\n", encoding="utf-8")

        # explicit cue selection + record-before-work + rationale recorded
        code, out = dispatch(repo, registry, prompt="please alpha fix this")
        check(code == EXIT_OK and out["work_order"]["tool"] == "alpha-fix", "autonomous cue selection")
        record, _ = find_run(repo, out["work_order"]["run_id"])
        check(
            record["status"] == "selected" and record["transitions"][0]["to"] == "selected",
            "record exists before work, first transition is the selection",
        )
        check(
            record["selection"]["mode"] == "autonomous" and record["selection"]["cues_matched"],
            "selection rationale + cues recorded",
        )
        first_run = out["work_order"]["run_id"]
        code2, out2 = dispatch(repo, registry, prompt="please alpha fix this again")
        check(
            code2 == EXIT_BLOCKED
            and out2["refusal"]["existing_run_id"] == first_run
            and "running" in out2["refusal"]["next_allowed"],
            "live same-tool dispatch refused naming holder + next_allowed",
        )
        transition(repo, registry, first_run, "blocked")

        # explicit naming always wins
        code, out = dispatch(repo, registry, prompt="beta build everything", explicit="alpha-fix")
        check(
            code == EXIT_OK and out["work_order"]["tool"] == "alpha-fix" and out["selection"]["mode"] == "explicit",
            "explicit name wins over cues",
        )
        transition(repo, registry, out["work_order"]["run_id"], "blocked")

        # first-token naming wins without the flag; remainder is the prompt
        code, out = dispatch(repo, registry, prompt="alpha-fix do the thing")
        check(
            code == EXIT_OK
            and out["selection"]["mode"] == "explicit_first_token"
            and out["selection"]["effective_prompt"] == "do the thing"
            and out["selection"]["workbook"] == "plugins/pstack/skills/poteto-mode/playbooks/fix.md"
            and out["work_order"]["workbook"] == out["selection"]["workbook"],
            "first-token explicit selection",
        )
        record, _ = find_run(repo, out["work_order"]["run_id"])
        check(record["prompt"] == "do the thing", "run record prompt is the effective prompt")
        transition(repo, registry, out["work_order"]["run_id"], "blocked")

        # single +5 bare-name bonus (space form, name-literal cue suppressed)
        check(score_tool("alpha fix", registry["tools"][0])[0] == 5, "bare name contributes exactly +5")

        # near-miss first token: warn (never reroute); strict mode errors unrecorded
        by_name = tool_registry.tools_by_name(registry)
        near = near_miss(by_name, "alpha_fix do it")
        check(
            near is not None and near["reason"] == "separator" and near["suggestions"] == ["alpha-fix"],
            "near-miss separator variant",
        )
        near = near_miss(by_name, "alpha-f")
        check(
            near is not None and near["reason"] == "prefix" and near["suggestions"] == ["alpha-fix"], "near-miss prefix"
        )
        near = near_miss(by_name, "alpha-fx")
        check(near is not None and near["reason"] == "typo" and near["suggestions"] == ["alpha-fix"], "near-miss typo")
        check(near_miss(by_name, "alpha-fix do it") is None, "exact first token is not a near miss")
        check(near_miss(by_name, "please alpha fix this") is None, "plain word is not a near miss")
        warned = select_tool(registry, "alpha_fix do it", None)
        check(
            warned["warnings"]
            and warned["near_miss"]["suggestions"] == ["alpha-fix"]
            and warned["mode"] == _select_tool(registry, "alpha_fix do it", None)["mode"],
            "near miss warns without changing the selection",
        )
        try:
            dispatch(repo, registry, prompt="alpha_fix do it", strict_first_token=True)
            check(False, "strict first token refused")
        except RunnerError:
            check(True, "strict first token refused")

        # materially ambiguous selection parks for HITL
        code, out = dispatch(repo, registry, prompt="alpha fix and beta build together")
        check(
            code == EXIT_BLOCKED and out["hitl"]["reason"] == "ambiguous-selection",
            "ambiguous selection parks for HITL",
        )
        log = (repo / ".gsd/_dispatch/selections.jsonl").read_text(encoding="utf-8")
        check("parked" in log, "parked selection is logged")

        # dry-run: zero persist/log on every path, exits mirror dispatch
        records_before = sorted((repo / ".gsd").glob("*/runs/*.json"))
        code, out = dispatch(repo, registry, prompt="alpha fix and beta build together", dry_run=True)
        check(
            code == EXIT_BLOCKED and out["selection"]["mode"] == "parked" and out["would_persist"] is False,
            "dry-run parked mirrors exit 3",
        )
        code, out = dispatch(repo, registry, prompt="please alpha fix this", dry_run=True)
        check(
            code == EXIT_OK
            and out["work_order_preview"]["tool"] == "alpha-fix"
            and "run_id" not in out["work_order_preview"]
            and "record_path" not in out["work_order_preview"],
            "dry-run preview mints no run",
        )
        code, out = dispatch(repo, registry, prompt="write a haiku about autumn rain", dry_run=True)
        check(
            code == EXIT_FALLBACK and out["work_order_preview"]["tool"] == "workbook-select",
            "dry-run fallback mirrors exit 1",
        )
        check(
            sorted((repo / ".gsd").glob("*/runs/*.json")) == records_before
            and (repo / ".gsd/_dispatch/selections.jsonl").read_text(encoding="utf-8") == log,
            "dry-run mutates nothing",
        )

        # verdict gate: no done without an evidenced pass verdict
        code, out = dispatch(repo, registry, prompt="alpha fix the thing")
        run_id = out["work_order"]["run_id"]
        transition(repo, registry, run_id, "running")
        transition(repo, registry, run_id, "verifying")
        try:
            transition(repo, registry, run_id, "done")
            check(False, "done without verdict refused")
        except GateRefused:
            check(True, "done without verdict refused")
        record, _ = find_run(repo, run_id)
        check(record["status"] == "verifying", "refused completion leaves the record unchanged")
        bad_verdict = {
            "leg": "plugins/pstack/skills/poteto-mode/playbooks/fix.md",
            "result": "pass",
            "checks": [{"name": "tests", "evidence": {}}],
        }
        try:
            transition(repo, registry, run_id, "done", verdict=bad_verdict)
            check(False, "evidence-free verdict refused")
        except GateRefused:
            check(True, "evidence-free verdict refused")
        good_verdict = {
            "leg": "plugins/pstack/skills/poteto-mode/playbooks/fix.md",
            "result": "pass",
            "checks": [{"name": "tests", "evidence": {"command": "pytest -q", "exit_code": 0}}],
        }
        code, out = transition(repo, registry, run_id, "done", verdict=good_verdict)
        check(code == EXIT_COMPLETE and out["status"] == "done", "evidenced pass verdict completes the run")

        # killed run: record supports an honest resume/report
        code, out = dispatch(repo, registry, prompt="alpha fix again")
        run_id = out["work_order"]["run_id"]
        transition(repo, registry, run_id, "running")
        report = resume(repo, run_id)
        check(
            report["interrupted"] and report["status"] == "running" and "verifying" in report["next_allowed"],
            "killed run resumes honestly",
        )

        # single-writer: a state write outside .gsd/ is refused
        try:
            assert_state_path(repo, Path(".planning/STATE.md"))
            check(False, ".planning write refused")
        except GateRefused:
            check(True, ".planning write refused")
        try:
            run_record_path(repo, "../evil", "run-x")
            check(False, "path escape refused")
        except GateRefused:
            check(True, "path escape refused")

    if failures:
        print("SELF-TEST FAIL")
        for failure in failures:
            print(f"  {failure}")
        return 1
    print(f"SELF-TEST OK ({checks} checks)")
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _print(payload: dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2))
        return
    if "work_order" in payload:
        order = payload["work_order"]
        print(f"selected: {order['tool']} (run {order['run_id']})")
        print(f"  mode: {payload['selection']['mode']}  rationale: {payload['selection']['rationale']}")
        print(f"  entry point: {order['entry_point']['type']}: {order['entry_point']['ref']}")
        print(f"  subagent: {order['subagent']}  skills: {', '.join(order['skills']) or '-'}")
        print(f"  superpowers: {', '.join(order['superpowers']) or '-'}")
        print(f"  record: {order['record_path']}")
    elif "work_order_preview" in payload:
        order = payload["work_order_preview"]
        print(f"selected (dry-run): {order['tool']}")
        print(f"  mode: {payload['selection']['mode']}  rationale: {payload['selection']['rationale']}")
        print(f"  entry point: {order['entry_point']['type']}: {order['entry_point']['ref']}")
        print(f"  subagent: {order['subagent']}  skills: {', '.join(order['skills']) or '-'}")
        print(f"  superpowers: {', '.join(order['superpowers']) or '-'}")
        print(f"  would_persist: {payload.get('would_persist')}")
    elif "hitl" in payload:
        hitl = payload["hitl"]
        print(f"PARKED for HITL: {hitl['reason']}")
        for cand in hitl["candidates"]:
            print(f"  candidate: {cand['tool']} score={cand['score']} cues={cand['cues_matched']}")
        print(f"  question: {hitl['question']}")
    elif "refusal" in payload:
        refusal = payload["refusal"]
        print(
            f"REFUSED: tool {refusal['tool']} already has live run {refusal['existing_run_id']} ({refusal['status']})"
        )
        print(f"  next_allowed: {', '.join(refusal['next_allowed']) or 'none'}")
    else:
        for key, value in payload.items():
            print(f"{key}: {value}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."), help="target repo root (holds .gsd/ and .planning/)")
    parser.add_argument(
        "--registry",
        type=Path,
        default=None,
        help="registry file (default: this repo's omp-plugin/registry/tools.json)",
    )
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")

    p_dispatch = sub.add_parser("dispatch", help="resolve a tool and record the run")
    p_dispatch.add_argument("--tool", default=None, help="explicit subcommand name (always wins)")
    p_dispatch.add_argument("--prompt", default="", help="free-text task for autonomous selection")
    p_dispatch.add_argument("--dry-run", action="store_true", help="select only; persist and log nothing")
    p_dispatch.add_argument(
        "--strict-first-token",
        action="store_true",
        help="error (exit 2, nothing recorded) when the first token nearly names a subcommand",
    )
    p_dispatch.add_argument("--json", action="store_true")

    p_transition = sub.add_parser("transition", help="move a run to a new state (recorded first)")
    p_transition.add_argument("--run", required=True)
    p_transition.add_argument("--to", required=True)
    p_transition.add_argument("--verdict", type=Path, default=None, help="verdict JSON file (required for --to done)")
    p_transition.add_argument("--note", default="")
    p_transition.add_argument("--json", action="store_true")

    p_resume = sub.add_parser("resume", help="report a run's recorded state and what is owed")
    p_resume.add_argument("--run", required=True)
    p_resume.add_argument("--json", action="store_true")

    p_status = sub.add_parser("status", help="same read as resume")
    p_status.add_argument("--run", required=True)
    p_status.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if not args.command:
        parser.print_usage(sys.stderr)
        return EXIT_USAGE
    repo = args.repo.resolve()
    registry_path = args.registry or (Path(__file__).resolve().parents[2] / tool_registry.REGISTRY_REL)
    try:
        registry = tool_registry.load_registry(registry_path)
        if args.command == "dispatch":
            code, payload = dispatch(
                repo,
                registry,
                prompt=args.prompt,
                explicit=args.tool,
                dry_run=args.dry_run,
                strict_first_token=args.strict_first_token,
            )
            _print(payload, args.json)
            for warning in payload.get("selection", {}).get("warnings", []):
                print(f"WARNING: {warning}", file=sys.stderr)
            return code
        if args.command == "transition":
            verdict = None
            if args.verdict is not None:
                verdict = json.loads(args.verdict.read_text(encoding="utf-8"))
            code, payload = transition(repo, registry, args.run, args.to, verdict=verdict, note=args.note)
            _print(payload, args.json)
            return code
        if args.command in ("resume", "status"):
            payload = resume(repo, args.run)
            _print(payload, args.json)
            return EXIT_OK
    except GateRefused as exc:
        print(f"REFUSED: {exc}")
        return EXIT_BLOCKED
    except (RunnerError, ValueError, OSError) as exc:
        # On stdout like every refusal; callers tell it from a payload by the exit code,
        # never by parsing the text (which can quote paths).
        print(f"ERROR: {exc}")
        return EXIT_USAGE
    return EXIT_USAGE


def run_cli(entry: Callable[[], int]) -> int:
    """Run a CLI's main. Exit 1 means "fallback selection"; a crash must not read as one."""
    try:
        return entry()
    except Exception:
        traceback.print_exc()
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(run_cli(main))
