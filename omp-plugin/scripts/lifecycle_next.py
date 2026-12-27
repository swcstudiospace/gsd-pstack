#!/usr/bin/env python3
"""Lifecycle next-step selector for a ``.planning/`` tree (lifecycle-next).

Decides which /gsd-poteto lifecycle step runs next for a repo, as a
deterministic function of what is on disk. Three parts, kept apart:

* ``observe(root)``  -- read-only Observer. Builds a JSON-able snapshot
  from ``.planning/ROADMAP.md``, ``STATE.md`` and ``phases/*`` plus the
  sidecar markers under ``.gsd/_dispatch/``. Every list is sorted, so
  directory listing order never changes the snapshot.
* ``select(observation, args, registry_names)`` -- PURE decision
  function: no I/O, no clock, no mutation of its inputs.
* ``apply_decision(root, decision)`` -- Applier. Appends ONE JSON line
  to ``<root>/.gsd/_dispatch/lifecycle.jsonl`` (atomic replace, sidecar
  lock). Nothing under ``.planning/`` is ever written.

Parsing of ROADMAP / STATE is reused from progress_report.py. Text read
from planning files is data only: it is never executed or interpreted
as instructions, and it is escaped before it reaches any output.

States (exactly 8)
------------------
not_started -- the focus phase has no CONTEXT/PLAN/SUMMARY -> discuss.
discussing  -- CONTEXT only, no PLAN -> plan.
planned     -- PLAN files, no SUMMARY yet -> execute.
executing   -- PLAN files, some but not all summarized -> execute
               (missing plan ids listed).
phase_complete_remaining -- every plan summarized but the ROADMAP entry
               is unchecked -> complete-phase. Given --phase N for an
               already checked phase while later phases remain, the
               selector advances to the next incomplete phase and
               re-applies the table there.
all_complete -- every ROADMAP phase checked -> audit, then complete,
               then cleanup, driven by the marker files
               ``.gsd/_dispatch/milestone-{audit,complete,cleanup}.done``
               (written by whoever finishes the step; never by this
               script). All three present -> noop.
blocked     -- a STATE.md bullet under a heading containing "block" or
               "unresolved" -> await_hitl.
inconsistent -- an integrity check failed -> diagnose + hitl payload.

Integrity codes (stable; checked in this order; never mutate)
-------------------------------------------------------------
E_ROADMAP_MISSING, E_STATE_MISSING, E_BAD_FILENAME, E_DUP_PHASE,
E_PHASE_DIR_NO_ROADMAP, E_COMPLETE_NO_DIR, E_SUMMARY_WITHOUT_PLAN,
E_PLAN_WITHOUT_CONTEXT, E_MULTI_IN_PROGRESS.

Precedence
----------
1 validate args (subcommand regex + membership in the registry, phase)
2 integrity checks   3 blocked   4 explicit override   5 lifecycle table.
An explicit --subcommand is honoured (source=explicit) only after 2 and
3 pass, except the read-only DIAGNOSTIC names, which run in any state.
Auto steps come from STEP_SUBCOMMAND (not membership-checked: the
registry gates only what a caller may request explicitly).

Exit codes
----------
0 -- run / noop decision (or a passing --self-test).
1 -- diagnose / await_hitl decision (or a failing --self-test).
2 -- usage error: bad flags, unknown subcommand, unknown phase,
     unreadable registry or missing root.
3 -- not used (the script has no optional dependency).
Without --apply nothing is written.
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
from typing import TYPE_CHECKING, Any, Iterable

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import fsio  # noqa: E402

SCHEMA_VERSION = 1
SUBCOMMAND_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
DIAGNOSTIC = frozenset({"progress-report", "planning-health", "lifecycle-next", "poteto-explain"})
DIAGNOSE_SUBCOMMAND = "planning-health"
STEP_SUBCOMMAND = {
    "discuss": "discuss",
    "plan": "plan",
    "execute": "execute",
    "complete-phase": "complete-phase",
    "audit": "audit",
    "complete": "complete",
    "cleanup": "cleanup",
}
MARKERS = ("audit", "complete", "cleanup")
STATES = (
    "not_started",
    "discussing",
    "planned",
    "executing",
    "phase_complete_remaining",
    "all_complete",
    "blocked",
    "inconsistent",
)
INTEGRITY_ORDER = (
    "E_ROADMAP_MISSING",
    "E_STATE_MISSING",
    "E_BAD_FILENAME",
    "E_DUP_PHASE",
    "E_PHASE_DIR_NO_ROADMAP",
    "E_COMPLETE_NO_DIR",
    "E_SUMMARY_WITHOUT_PLAN",
    "E_PLAN_WITHOUT_CONTEXT",
    "E_MULTI_IN_PROGRESS",
)
SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
ROLE_TOKEN_RE = re.compile(r"(?i)(?<![A-Za-z0-9])(PLAN|SUMMARY)(?![A-Za-z0-9])")
EMPTY_BLOCKER_TEXTS = frozenset({"none", "none.", "n/a", "na", "no blockers", "no blockers.", "(none)"})
DETAIL_CAP = 10


if TYPE_CHECKING:
    import progress_report as PR
else:

    def _load_progress_report():
        path = Path(__file__).resolve().with_name("progress_report.py")
        spec = importlib.util.spec_from_file_location("_lifecycle_pr", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    PR = _load_progress_report()


# --------------------------------------------------------------- helpers
def _safe_text(value: object, limit: int = 80) -> str:
    """ASCII-escape untrusted text and cap its length."""
    text = str(value).encode("ascii", "backslashreplace").decode("ascii")
    text = re.sub(r"[\x00-\x1f\x7f]", "?", text)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _hash_input(observation: dict[str, Any], phase: int | None, subcommand: str | None) -> str:
    payload = {
        "observation": observation,
        "phase": phase,
        "subcommand": subcommand,
    }
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()


def _capped(items: Iterable[object]) -> str:
    items = list(items)
    shown = ", ".join(str(i) for i in items[:DETAIL_CAP])
    if len(items) > DETAIL_CAP:
        shown += f", ... (+{len(items) - DETAIL_CAP} more)"
    return shown


def _role_key(stem: str) -> str:
    """Plan/summary pairing key: the PLAN or SUMMARY token becomes '@'."""
    return ROLE_TOKEN_RE.sub("@", stem)


def _display_id(key: str) -> str:
    ident = re.sub(r"[-_]*@[-_]*", "", key)
    return ident or key


# -------------------------------------------------------------- Observer
def _repo_root(root: str | Path) -> Path:
    root = Path(root)
    return root.parent if root.name == ".planning" else root


def _bad_name(name: str, path: Path) -> bool:
    if name.startswith(".."):
        return True
    if name.startswith("."):
        return False  # ordinary dotfile (.gitkeep): ignored, not odd
    if ".." in name or not SAFE_NAME_RE.fullmatch(name):
        return True
    return path.is_symlink()


def _read_dir(path: Path) -> list[Path]:
    try:
        return sorted(path.iterdir(), key=lambda p: p.name)
    except OSError:
        return []


def _observe_phase_dir(entry: Path) -> tuple[dict[str, Any], list[str]]:
    """Classify one phase directory's files. Returns (info, bad_names)."""
    context = False
    plans: set[str]
    summaries: set[str]
    bad: list[str]
    plans, summaries, bad = set(), set(), []
    for child in _read_dir(entry):
        name = child.name
        if _bad_name(name, child):
            bad.append(_safe_text(f"{entry.name}/{name}"))
            continue
        if name.startswith(".") or not child.is_file():
            continue
        if child.suffix.lower() != ".md":
            continue
        tokens = PR._stem_tokens(child)
        if "SUMMARY" in tokens:
            summaries.add(_role_key(child.stem))
        elif "PLAN" in tokens:
            plans.add(_role_key(child.stem))
        elif "CONTEXT" in tokens:
            context = True
    info: dict[str, Any] = {
        "context": context,
        "plans": sorted(plans),
        "summaries": sorted(summaries),
    }
    return info, bad


def observe(root: str | Path) -> dict[str, Any]:
    """Build the frozen, JSON-able snapshot for one repo root (read-only)."""
    planning = PR._planning_dir(Path(root))
    repo = _repo_root(root)

    roadmap_text = PR._read_text(planning / "ROADMAP.md")
    total: set[int]
    complete: set[int]
    if roadmap_text is None:
        total, complete = set(), set()
    else:
        total, complete = PR.parse_roadmap(roadmap_text)

    state_text = PR._read_text(planning / "STATE.md")
    blockers: list[str] = []
    if state_text is not None:
        for bullet in PR.parse_state_blocker_bullets(state_text):
            if bullet.strip().lower() not in EMPTY_BLOCKER_TEXTS:
                blockers.append(_safe_text(bullet, 200))

    dirs: list[dict[str, Any]]
    bad_names: list[str]
    dirs, bad_names = [], []
    phases_root = planning / "phases"
    for entry in _read_dir(phases_root) if phases_root.is_dir() else []:
        name = entry.name
        if _bad_name(name, entry):
            bad_names.append(_safe_text(name))
            continue
        match = PR.PHASE_DIR_RE.match(name)
        if not match or not entry.is_dir():
            continue
        info, bad = _observe_phase_dir(entry)
        bad_names.extend(bad)
        info.update({"name": name, "num": int(match.group(1))})
        dirs.append(info)
    dirs.sort(key=lambda d: (d["num"], d["name"]))

    dispatch = repo / ".gsd" / "_dispatch"
    markers: dict[str, bool] = {}
    for step in MARKERS:
        marker = dispatch / f"milestone-{step}.done"
        markers[step] = marker.is_file() and not marker.is_symlink()

    return {
        "bad_names": sorted(bad_names),
        "blockers": sorted(blockers),
        "complete": sorted(complete),
        "dirs": dirs,
        "markers": markers,
        "roadmap_present": roadmap_text is not None,
        "state_present": state_text is not None,
        "total": sorted(total),
    }


# ---------------------------------------------------------------- select
def _missing_plans(info: dict[str, Any]) -> list[str]:
    done = set(info["summaries"])
    return [_display_id(k) for k in info["plans"] if k not in done]


def _has_artifacts(info: dict[str, Any]) -> bool:
    return bool(info["context"] or info["plans"] or info["summaries"])


def _artifact_complete(info: dict[str, Any]) -> bool:
    return bool(info["plans"]) and not _missing_plans(info)


def integrity_findings(obs: dict[str, Any]) -> list[dict[str, str]]:
    """Return [{'code','detail'}] in INTEGRITY_ORDER; [] when consistent."""
    total, complete = set(obs["total"]), set(obs["complete"])
    dirs = obs["dirs"]
    by_num: dict[int, list[dict[str, Any]]] = {}
    for info in dirs:
        by_num.setdefault(info["num"], []).append(info)
    found: dict[str, str] = {}

    if not obs["roadmap_present"]:
        found["E_ROADMAP_MISSING"] = ".planning/ROADMAP.md missing or unreadable"
    elif not total:
        found["E_ROADMAP_MISSING"] = "ROADMAP.md lists no phase entries"
    if not obs["state_present"]:
        found["E_STATE_MISSING"] = ".planning/STATE.md missing or unreadable"
    if obs["bad_names"]:
        found["E_BAD_FILENAME"] = "unsafe names: " + _capped(obs["bad_names"])
    dup = sorted(n for n, group in by_num.items() if len(group) > 1)
    if dup:
        found["E_DUP_PHASE"] = "several directories for phase " + _capped(dup)
    if total:
        orphan = [i["name"] for i in dirs if i["num"] not in total]
        if orphan:
            found["E_PHASE_DIR_NO_ROADMAP"] = "phase directories without ROADMAP entry: " + _capped(orphan)
        nodir = sorted(n for n in complete if n not in by_num)
        if nodir:
            found["E_COMPLETE_NO_DIR"] = "checked phases without directory: " + _capped(nodir)
    orphan_sum = [i["name"] for i in dirs if set(i["summaries"]) - set(i["plans"])]
    if orphan_sum:
        found["E_SUMMARY_WITHOUT_PLAN"] = "SUMMARY without matching PLAN in: " + _capped(orphan_sum)
    no_ctx = [i["name"] for i in dirs if i["plans"] and not i["context"]]
    if no_ctx:
        found["E_PLAN_WITHOUT_CONTEXT"] = "PLAN without CONTEXT in: " + _capped(no_ctx)
    active = [
        i["name"]
        for i in dirs
        if i["num"] in total and i["num"] not in complete and _has_artifacts(i) and not _artifact_complete(i)
    ]
    if len(active) > 1:
        found["E_MULTI_IN_PROGRESS"] = "several phases in progress: " + _capped(active)
    return [{"code": c, "detail": found[c]} for c in INTEGRITY_ORDER if c in found]


def _phase_step(num: int, info: dict[str, Any] | None) -> tuple[str, str, str, str, list[str]]:
    """Lifecycle row for one incomplete phase -> (state, step, code, text, extra)."""
    if info is not None and info["plans"]:
        missing = _missing_plans(info)
        if not missing:
            return (
                "phase_complete_remaining",
                "complete-phase",
                "PHASE_ARTIFACTS_COMPLETE",
                f"phase {num}: all plans summarized but ROADMAP entry is unchecked",
                [],
            )
        state = "planned" if not info["summaries"] else "executing"
        code = "PLANS_NOT_EXECUTED" if state == "planned" else "PLANS_PARTIAL"
        return (state, "execute", code, f"phase {num}: plans without SUMMARY: {_capped(missing)}", missing)
    if info is not None and info["context"]:
        return ("discussing", "plan", "CONTEXT_ONLY", f"phase {num}: CONTEXT present, no PLAN yet", [])
    return ("not_started", "discuss", "NO_ARTIFACTS", f"phase {num}: no CONTEXT/PLAN/SUMMARY artifacts", [])


def _lifecycle(obs: dict[str, Any], phase_arg: int | None) -> dict[str, Any]:
    """Table lookup for a consistent repo. Returns a partial decision dict."""
    total, complete = set(obs["total"]), set(obs["complete"])
    incomplete = sorted(total - complete)
    info_by_num = {i["num"]: i for i in obs["dirs"]}
    advanced = False
    if phase_arg is not None and phase_arg in complete:
        later = [n for n in incomplete if n > phase_arg] or incomplete
        if later:
            focus, advanced = later[0], True
        else:
            focus = None
    elif phase_arg is not None:
        focus = phase_arg
    else:
        focus = incomplete[0] if incomplete else None

    if focus is None:  # every phase checked: milestone close-out
        for step in MARKERS:
            if not obs["markers"][step]:
                return {
                    "state": "all_complete",
                    "phase": None,
                    "step": step,
                    "action": "run",
                    "reason_code": "MILESTONE_" + step.upper(),
                    "reason_text": f"all phases checked; milestone {step} marker absent",
                }
        return {
            "state": "all_complete",
            "phase": None,
            "step": None,
            "action": "noop",
            "reason_code": "MILESTONE_DONE",
            "reason_text": "all phases checked and audit/complete/cleanup markers present",
        }

    state, step, code, text, missing = _phase_step(focus, info_by_num.get(focus))
    if advanced:
        state = "phase_complete_remaining"
        code = "ADVANCED_" + code
        text = f"phase {phase_arg} already complete; advanced -> " + text
    return {
        "state": state,
        "phase": focus,
        "step": step,
        "action": "run",
        "reason_code": code,
        "reason_text": text,
        "missing_plans": missing,
    }


def _hitl_integrity(findings: list[dict[str, str]]) -> dict[str, Any]:
    codes = [f["code"] for f in findings]
    return {
        "decision": "planning artifacts are inconsistent (" + ", ".join(codes) + "); choose how to proceed",
        "options": ["fix-artifacts-then-rerun", "run-planning-health", "abort"],
        "default": "run-planning-health",
        "consequences": {
            "abort": "stop; nothing is changed",
            "fix-artifacts-then-rerun": "edit .planning by hand, then rerun lifecycle-next",
            "run-planning-health": "read-only diagnosis; no files change",
        },
    }


def _hitl_blocked(blockers: list[str]) -> dict[str, Any]:
    return {
        "decision": "STATE.md records unresolved blockers: " + _capped(blockers),
        "options": ["resolve-blocker", "defer", "abort"],
        "default": "resolve-blocker",
        "consequences": {
            "abort": "stop; nothing is changed",
            "defer": "leave blockers recorded; lifecycle stays parked",
            "resolve-blocker": "clear the STATE.md blocker, then rerun lifecycle-next",
        },
    }


def _decision(**fields: object) -> dict[str, Any]:
    base: dict[str, Any] = {
        "action": None,
        "checks_failed": [],
        "findings": [],
        "hitl": None,
        "input_hash": None,
        "missing_plans": [],
        "phase": None,
        "reason_code": None,
        "reason_text": None,
        "source": "auto",
        "state": None,
        "step": None,
        "subcommand": None,
        "workbook": None,
    }
    base.update(fields)
    return base


def _error(code: str, text: str, **extra: object) -> dict[str, Any]:
    return _decision(
        action="error",
        error=code,
        reason_code=code,
        reason_text=text,
        **extra,
    )


def select(
    observation: dict[str, Any],
    args: dict[str, Any],
    registry_names: Iterable[str],
) -> dict[str, Any]:
    """PURE: (observation, args, registry_names) -> decision dict.

    ``args`` carries ``phase`` (int|None) and ``subcommand`` (str|None).
    """
    obs = observation
    phase_arg = args.get("phase")
    sub = args.get("subcommand")
    valid = sorted(registry_names)

    # 1. argument validation
    if sub is not None and not (isinstance(sub, str) and SUBCOMMAND_RE.fullmatch(sub) and sub in valid):
        return _error(
            "UnknownSubcommand",
            f"subcommand {_safe_text(sub, 48)!r} is not a registered tool "
            "name; valid names are listed in valid_subcommands",
            valid_subcommands=valid,
        )
    if phase_arg is not None:
        if isinstance(phase_arg, bool) or not isinstance(phase_arg, int) or phase_arg < 1:
            return _error("UnknownPhase", "phase must be a positive integer")
        if obs["total"] and phase_arg not in obs["total"]:
            return _error(
                "UnknownPhase",
                f"phase {phase_arg} is not in ROADMAP.md",
                valid_phases=list(obs["total"]),
            )

    input_hash = _hash_input(obs, phase_arg, sub)
    explicit_diag = sub in DIAGNOSTIC

    def explicit_run(state: str, phase: int | None, code: str, text: str, **extra: object) -> dict[str, Any]:
        return _decision(
            action="run",
            state=state,
            phase=phase,
            step="explicit",
            subcommand=sub,
            source="explicit",
            input_hash=input_hash,
            reason_code=code,
            reason_text=text,
            **extra,
        )

    # 2. integrity
    findings = integrity_findings(obs)
    if findings:
        codes = [f["code"] for f in findings]
        if explicit_diag:
            return explicit_run(
                "inconsistent",
                phase_arg,
                "EXPLICIT_DIAGNOSTIC",
                f"diagnostic subcommand {sub} runs despite integrity failures",
                checks_failed=codes,
                findings=findings,
            )
        text = "; ".join(f"{f['code']}: {f['detail']}" for f in findings)
        if sub is not None:
            text = f"explicit {sub} refused; " + text
        return _decision(
            action="diagnose",
            state="inconsistent",
            phase=phase_arg,
            step="diagnose",
            subcommand=DIAGNOSE_SUBCOMMAND,
            input_hash=input_hash,
            checks_failed=codes,
            findings=findings,
            reason_code=codes[0],
            reason_text=text,
            hitl=_hitl_integrity(findings),
        )

    # 3. blocked
    if obs["blockers"]:
        if explicit_diag:
            return explicit_run(
                "blocked",
                phase_arg,
                "EXPLICIT_DIAGNOSTIC",
                f"diagnostic subcommand {sub} runs while blocked",
            )
        text = "STATE.md blockers: " + _capped(obs["blockers"])
        if sub is not None:
            text = f"explicit {sub} refused; " + text
        return _decision(
            action="await_hitl",
            state="blocked",
            phase=phase_arg,
            step="await_hitl",
            input_hash=input_hash,
            reason_code="BLOCKED_STATE",
            reason_text=text,
            hitl=_hitl_blocked(obs["blockers"]),
        )

    row = _lifecycle(obs, phase_arg)

    # 4. explicit override
    if sub is not None:
        return explicit_run(
            row["state"],
            row["phase"],
            "EXPLICIT_OVERRIDE",
            f"explicit subcommand {sub} requested; lifecycle would {row['step'] or 'noop'}",
        )

    # 5. lifecycle table
    step = row["step"]
    return _decision(
        action=row["action"],
        state=row["state"],
        phase=row["phase"],
        step=step,
        subcommand=STEP_SUBCOMMAND.get(step),
        input_hash=input_hash,
        reason_code=row["reason_code"],
        reason_text=row["reason_text"],
        missing_plans=row.get("missing_plans", []),
    )


# --------------------------------------------------------------- Applier
RECORD_FIELDS = (
    "phase",
    "step",
    "state",
    "subcommand",
    "source",
    "input_hash",
    "checks_failed",
    "reason_code",
    "reason_text",
    "workbook",
    "hitl",
)


class ApplyRefused(Exception):
    pass


def _dispatch_dir(repo: Path) -> Path:
    gsd = repo / ".gsd"
    dispatch = gsd / "_dispatch"
    for part in (gsd, dispatch):
        if part.is_symlink():
            raise ApplyRefused(f"{part.name} is a symlink; refusing to write")
    base = repo.resolve() / ".gsd"
    resolved = dispatch.resolve()
    if resolved != base / "_dispatch":
        raise ApplyRefused("dispatch dir resolves outside <root>/.gsd/")
    return dispatch


def _last_record(text: str) -> dict[str, Any] | None:
    for line in reversed(text.splitlines()):
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            return record
    return None


def apply_decision(root: str | Path, decision: dict[str, Any]) -> dict[str, Any]:
    """Append one record; dedupe on (input_hash, subcommand) of the last one."""
    repo = _repo_root(root)
    dispatch = _dispatch_dir(repo)
    dispatch.mkdir(parents=True, exist_ok=True)
    log = dispatch / "lifecycle.jsonl"
    if log.is_symlink():
        raise ApplyRefused("lifecycle.jsonl is a symlink; refusing to write")
    with fsio.locked(dispatch / "lifecycle.lock"):
        try:
            existing = log.read_text(encoding="utf-8")
        except FileNotFoundError:
            existing = ""
        last = _last_record(existing)
        if (
            last
            and last.get("input_hash") == decision["input_hash"]
            and last.get("subcommand") == decision["subcommand"]
        ):
            return {"written": False, "deduped": True, "seq": last.get("seq"), "path": ".gsd/_dispatch/lifecycle.jsonl"}
        previous = last.get("seq") if last else None
        seq = (previous if isinstance(previous, int) else 0) + 1
        record = {k: decision[k] for k in RECORD_FIELDS}
        record.update({"schema_version": SCHEMA_VERSION, "seq": seq})
        line = json.dumps(record, sort_keys=True, separators=(",", ":"))
        if existing and not existing.endswith("\n"):
            existing += "\n"
        fsio.atomic_write(log, existing + line + "\n", mode=0o600)
    return {"written": True, "deduped": False, "seq": seq, "path": ".gsd/_dispatch/lifecycle.jsonl"}


# ------------------------------------------------------------------- CLI
def load_registry_names(path: str | Path) -> list[str]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    tools = data["tools"]
    return sorted({t["name"] for t in tools})


def exit_code(decision: dict[str, Any]) -> int:
    action = decision["action"]
    if action in ("run", "noop"):
        return 0
    if action in ("diagnose", "await_hitl"):
        return 1
    return 2


def _usage_error(message: str) -> int:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)
    return 2


def _write(root: Path, rel: str, text: str = "") -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: object, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    names = ["lifecycle", "plan-forge", "planning-health", "progress-report"]
    roadmap = "# Roadmap\n\n- [ ] Phase 1: A\n- [ ] Phase 2: B\n\n### Phase 1: A\n\n### Phase 2: B\n"
    state = "# State\n\n## Phase 1: A\n"

    def build(
        tmp: Path,
        name: str,
        files: list[str],
        road: str = roadmap,
        with_state: bool = True,
    ) -> Path:
        repo = tmp / name
        _write(repo, ".planning/ROADMAP.md", road)
        if with_state:
            _write(repo, ".planning/STATE.md", state)
        for rel in files:
            _write(repo, ".planning/phases/" + rel, "x\n")
        return repo

    def run(repo: Path, phase: int | None = None, sub: str | None = None) -> dict[str, Any]:
        return select(observe(repo), {"phase": phase, "subcommand": sub}, names)

    with tempfile.TemporaryDirectory() as tmp_s:
        tmp = Path(tmp_s)
        d = run(build(tmp, "ns", []))
        expect(d["state"] == "not_started" and d["step"] == "discuss", "empty phase -> not_started/discuss")
        d = run(build(tmp, "ctx", ["01-a/01-CONTEXT.md"]))
        expect(d["state"] == "discussing" and d["step"] == "plan", "context only -> discussing/plan")
        d = run(build(tmp, "pl", ["01-a/01-CONTEXT.md", "01-a/01-01-PLAN.md"]))
        expect(d["state"] == "planned" and d["step"] == "execute", "plan only -> planned/execute")
        d = run(
            build(
                tmp, "ex", ["01-a/01-CONTEXT.md", "01-a/01-01-PLAN.md", "01-a/01-02-PLAN.md", "01-a/01-01-SUMMARY.md"]
            )
        )
        expect(
            d["state"] == "executing" and d["missing_plans"] == ["01-02"],
            "partial summaries -> executing with missing ids",
        )
        d = run(build(tmp, "pc", ["01-a/01-CONTEXT.md", "01-a/01-01-PLAN.md", "01-a/01-01-SUMMARY.md"]))
        expect(
            d["state"] == "phase_complete_remaining" and d["step"] == "complete-phase",
            "all summarized -> complete-phase",
        )
        d = run(build(tmp, "bl", []))
        d = run(build(tmp, "nostate", [], with_state=False))
        expect(d["state"] == "inconsistent" and d["reason_code"] == "E_STATE_MISSING", "missing state")
        d = run(build(tmp, "ex2", []), sub="nope")
        expect(d["action"] == "error", "unknown subcommand is an error")
        before = _canonical(observe(build(tmp, "pure", [])))
        obs = observe(tmp / "pure")
        select(obs, {"phase": None, "subcommand": None}, names)
        expect(_canonical(obs) == before, "select does not mutate observation")

    print("self-test: " + ("FAIL" if failures else "PASS"))
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Select the next lifecycle step for a .planning/ tree.",
        epilog=(
            "exit codes: 0 run/noop decision; 1 diagnose/await_hitl "
            "decision; 2 usage error or unknown subcommand/phase; "
            "3 unused. Without --apply nothing is written."
        ),
        allow_abbrev=False,
    )
    parser.add_argument("--root", help="repo root (contains .planning/)")
    parser.add_argument("--phase", type=int, default=None, help="focus phase number (default: first incomplete)")
    parser.add_argument("--subcommand", default=None, help="explicit registry tool name to run")
    parser.add_argument(
        "--registry",
        default=str(Path(__file__).resolve().parent.parent / "registry" / "tools.json"),
        help="tools.json supplying valid subcommand names",
    )
    parser.add_argument("--apply", action="store_true", help="append the decision to .gsd/_dispatch/lifecycle.jsonl")
    parser.add_argument("--self-test", action="store_true", help="run built-in checks against temp fixtures")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if not args.root:
        return _usage_error("--root is required")
    root = Path(args.root)
    if not root.is_dir():
        return _usage_error(f"--root is not a directory: {_safe_text(args.root)}")
    try:
        names = load_registry_names(args.registry)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return _usage_error(f"cannot read registry: {_safe_text(exc)}")

    decision = select(
        observe(root),
        {"phase": args.phase, "subcommand": args.subcommand},
        names,
    )
    code = exit_code(decision)
    output = dict(decision)
    if args.apply and code != 2:
        try:
            output["apply"] = apply_decision(root, decision)
        except (ApplyRefused, OSError) as exc:
            return _usage_error(f"apply failed: {_safe_text(exc)}")
    print(json.dumps(output, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
