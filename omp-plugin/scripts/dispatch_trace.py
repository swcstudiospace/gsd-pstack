#!/usr/bin/env python3
"""Read-only dispatch trace for /gsd-poteto fan-outs (v9 dispatch visibility).

Answers "which subcommands and which workbooks did this run actually
call, and did N workers really get N subcommands and their workbooks?" from
the artefacts the dispatch chain already persists -- nothing new is
recorded and nothing is ever written except the optional ``--out`` file:

    .gsd/fanout-dispatch/<fanout_id>/manifest.json   (fanout_dispatch)
    .gsd/<tool>/runs/<run_id>.json                   (runner, single writer)
    .gsd/_dispatch/selections.jsonl                  (runner selection log)
    <manifest unit>.kickoff / .assignment            (worker briefs)

Data shape
----------
trace::

    {"schema_version": 1,
     "fanouts": [{"fanout_id", "goal", "source", "bound", "parked",
                  "invariants": {"distinct_subcommands": bool,
                                 "distinct_workbooks": bool,
                                 "runs_recorded": bool,
                                 "kickoff_contract": bool,
                                 "workbook_verbatim": bool,
                                 "steps_consistent": bool,
                                 "unique_unit_ids": bool},
                  "problems": [str],
                  "units": [{"id", "status", "tool", "workbook",
                             "workbooks", "run_id",
                             "selection_mode", "reason", "run_status",
                             "verdict": "pass"|"fail"|null,
                             "transitions": int|null,
                             "kickoff_ok": bool|null,
                             "workbook_in_brief": bool|null,
                             "event_status": str|null,
                             "steps": [{"workbook": str, "ok": bool}]|null}]}],
     "selections": [{"at", "tool", "mode", "score", "run_id", "prompt"}],
     "problems": [str], "totals": {...}}

``workbooks`` is the unit's ordered workbook list (one entry for a
single-workbook unit, K for a multi-workbook unit; ``workbook`` is set only
for K == 1). Historical manifests carry only ``workbook``. ``event_status``
and ``steps`` come from the fan-out's event log (``dispatch_events``) when it
records a per-workbook outcome; both are null otherwise.

Invariants (per fan-out, over BOUND units; parked units are reported, not
judged -- parking is the designed refusal, never a defect):

* distinct_subcommands -- no two bound units share a tool.
* distinct_workbooks   -- no two workbook legs are shared, within or across
  bound units (every claimed path counts, singular and listed).
* runs_recorded        -- every bound unit has a run record whose tool
  equals the unit's tool (record-before-work held).
* kickoff_contract     -- every kickoff's line 1 is the exact contract
  line (``fanout_dispatch.KICKOFF_LINE1``, imported, never copied).
* workbook_verbatim    -- a unit has one brief per workbook, and each brief
  names its workbook and contains that workbook file's text verbatim (exactly
  ONE workbook per brief: no other workbook text, of this unit or any other
  bound unit, appears in it). A manifest whose ``workbook`` and ``workbooks``
  disagree is a problem and fails this invariant.
* steps_consistent    -- when the event log records per-workbook ``steps``
  for a bound unit, they match the manifest workbooks one-for-one (length,
  order, str workbook, bool ok), are not recorded on a single-workbook unit,
  and a ``succeeded`` unit has no failed step. A failed unit may carry any
  steps; absent steps pass.

Manifest data is untrusted: tool names and run ids are allowlisted before
any path is built and every file read is confined under the repo root.
A malformed manifest becomes a problem entry, never a traceback.

Rendering: ``json`` (default), ``html`` (one self-contained file: inline
CSS, no script, no network, every value escaped) and ``tui`` (ANSI table;
plain when ``--no-color``, ``NO_COLOR`` is set or stdout is not a tty).
Output is deterministic: no clock, no uuid.

Usage
-----
    dispatch_trace.py [--repo ROOT] [--manifest FILE ...] [--limit N]
                      [--out FILE] [--no-color] {json,html,tui}
    dispatch_trace.py --self-test

Exit codes: 0 no problems / 1 any problem (invariant breach, unreadable
manifest) / 2 usage. --self-test 0 pass / 1 fail. Errors go to stderr as
JSON; the rendering goes to stdout (or ``--out``).
"""

from __future__ import annotations

import argparse
import html
import importlib.util
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any, Literal

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import fsio  # noqa: E402

SCHEMA_VERSION = 1
STATE_ROOT = ".gsd"
FANOUT_SUBDIR = "fanout-dispatch"
SELECTIONS_REL = Path(STATE_ROOT) / "_dispatch" / "selections.jsonl"
TOOL_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$")
DEFAULT_SELECTION_LIMIT = 20
PROMPT_CLIP = 120
INVARIANTS = (
    "distinct_subcommands",
    "distinct_workbooks",
    "runs_recorded",
    "kickoff_contract",
    "workbook_verbatim",
    "steps_consistent",
)


class TraceError(Exception):
    """A usage-class violation (exit 2)."""


def _load_sibling(name: str) -> ModuleType:
    path = Path(__file__).resolve().parent / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"trace_{name}", path)
    if spec is None or spec.loader is None:
        raise TraceError(f"sibling module {name}.py not loadable from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    # pyproject.toml already lists this directory in mypy_path, so the static
    # import resolves to the same file that runtime loads by path.
    import fanout_dispatch as _FANOUT
else:
    _FANOUT = _load_sibling("fanout_dispatch")
KICKOFF_LINE1 = _FANOUT.KICKOFF_LINE1
_EVENTS_MODULE: ModuleType | Literal[False] | None = None


# ---------------------------------------------------------------------------
# Collection (pure reads)
# ---------------------------------------------------------------------------


def _confined(repo: Path, rel: object) -> Path | None:
    """``repo/rel`` resolved, or None when rel is not a string / escapes."""
    if not isinstance(rel, str) or not rel or "\0" in rel:
        return None
    candidate = (repo / rel).resolve()
    try:
        candidate.relative_to(repo)
    except ValueError:
        return None
    return candidate


def _read_text(path: Path | None) -> str | None:
    if path is None or not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _read_json(path: Path | None) -> Any:
    text = _read_text(path)
    if text is None:
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None


def _event_units(repo: Path, fanout_id: object) -> dict[str, tuple[Any, Any]]:
    """Per-unit (event status, steps) from the fan-out's event log, or {}."""
    global _EVENTS_MODULE
    try:
        if not isinstance(fanout_id, str) or not fanout_id:
            return {}
        if _EVENTS_MODULE is None:
            try:
                _EVENTS_MODULE = _load_sibling("dispatch_events")
            except Exception:
                _EVENTS_MODULE = False
        events = _EVENTS_MODULE
        if not events:
            return {}
        data = events.read_log(repo, fanout_id)
        if data.get("error") or not data.get("exists"):
            return {}
        model = events.reduce_events(
            fanout_id, data["events"], invalid_lines=data.get("invalid_lines", 0), read_error=data.get("error")
        )
        return {
            unit["unit_id"]: (unit.get("status"), unit.get("steps"))
            for unit in model.get("units") or []
            if isinstance(unit, dict) and isinstance(unit.get("unit_id"), str)
        }
    except Exception:
        return {}


def _brief_rels(unit: dict[str, Any], count: int) -> list[Any]:
    """Brief paths: ``assignment`` for one workbook, ``assignments`` else."""
    if count == 1:
        return [unit.get("assignment")]
    rels = unit.get("assignments")
    return rels if isinstance(rels, list) else []


def _brief_has(repo: Path, rel: object, workbook: object, text: str | None) -> bool:
    """The brief at ``rel`` names ``workbook`` and carries its text verbatim."""
    brief = _read_text(_confined(repo, rel))
    return (
        brief is not None
        and text is not None
        and isinstance(workbook, str)
        and workbook in brief
        and text.strip() in brief
    )


def _claimed(unit: dict[str, Any]) -> list[Any]:
    """Every workbook path a unit claims: the list plus a distinct singular."""
    claimed = list(unit["workbooks"])
    single = unit.get("workbook")
    if isinstance(single, str) and single not in claimed:
        claimed.append(single)
    return claimed


def _wb_cell(unit: dict[str, Any]) -> str:
    return _cell(", ".join(unit["workbooks"]) or None)


def _run_record(repo: Path, tool: object, run_id: object) -> dict[str, Any] | None:
    if not (
        isinstance(tool, str) and TOOL_RE.fullmatch(tool) and isinstance(run_id, str) and RUN_ID_RE.fullmatch(run_id)
    ):
        return None
    record = _read_json(repo / STATE_ROOT / tool / "runs" / f"{run_id}.json")
    return record if isinstance(record, dict) else None


def _unit_view(repo: Path, unit: dict[str, Any]) -> dict[str, Any]:
    status = unit.get("status")
    view: dict[str, Any] = {
        "id": unit.get("id"),
        "status": status,
        "tool": unit.get("tool"),
        "workbook": unit.get("workbook"),
        "workbooks": _FANOUT.unit_workbooks(unit),
        "run_id": unit.get("run_id"),
        "selection_mode": unit.get("selection_mode"),
        "reason": unit.get("reason"),
        "run_status": None,
        "verdict": None,
        "transitions": None,
        "kickoff_ok": None,
        "workbook_in_brief": None,
        "steps": None,
        "event_status": None,
    }
    if status != "bound":
        return view
    record = _run_record(repo, unit.get("tool"), unit.get("run_id"))
    if record is None:
        view["run_status"] = "missing"
    else:
        view["run_status"] = record.get("status") if record.get("tool") == unit.get("tool") else "tool-mismatch"
        verdict = record.get("verdict")
        if isinstance(verdict, dict):
            view["verdict"] = verdict.get("result")
        transitions = record.get("transitions")
        if isinstance(transitions, list):
            view["transitions"] = len(transitions)
    kickoff = _read_text(_confined(repo, unit.get("kickoff")))
    view["kickoff_ok"] = kickoff is not None and kickoff.splitlines()[:1] == [KICKOFF_LINE1]
    workbooks = view["workbooks"]
    briefs = _brief_rels(unit, len(workbooks))
    texts = [_read_text(_confined(repo, w)) for w in workbooks]
    view["workbook_in_brief"] = (
        bool(workbooks)
        and len(briefs) == len(workbooks)
        and all(_brief_has(repo, rel, wb, text) for rel, wb, text in zip(briefs, workbooks, texts))
    )
    return view


def _single_workbook(units: list[dict[str, Any]], repo: Path) -> list[str]:
    """Problems for briefs that carry a workbook other than their own."""
    problems = []
    bound = [u for u in units if u["status"] == "bound"]
    # Keyed by object identity, never by the manifest-controlled unit id:
    # a manifest that reuses one id must not mask another unit's workbook.
    texts = {id(u): [_read_text(_confined(repo, w)) for w in u["workbooks"]] for u in bound}
    for unit in bound:
        count = len(unit["workbooks"])
        for index, rel in enumerate(unit["assignment_rels"]):
            brief = _read_text(_confined(repo, rel))
            if brief is None:
                continue
            own = unit["workbooks"][index] if index < count else None
            label = f"brief {index + 1}/{count}" if count > 1 else "brief"
            for other in bound:
                for j, other_wb in enumerate(other["workbooks"]):
                    if (other is unit and j == index) or other_wb == own:
                        continue
                    text = texts[id(other)][j]
                    if text and text.strip() in brief:
                        problems.append(
                            f"unit {unit['id']}: {label} also carries workbook of unit {other['id']} ({other_wb})"
                        )
    return problems


def _fanout_view(repo: Path, manifest: dict[str, Any], source: str) -> dict[str, Any]:
    raw_units = manifest.get("units")
    raw_units = raw_units if isinstance(raw_units, list) else []
    units = []
    for raw in raw_units:
        if not isinstance(raw, dict):
            continue
        view = _unit_view(repo, raw)
        view["assignment_rels"] = _brief_rels(raw, len(view["workbooks"]))
        units.append(view)
    event_units = _event_units(repo, manifest.get("fanout_id"))
    for view in units:
        uid = view.get("id")
        if isinstance(uid, str) and uid in event_units:
            view["event_status"], view["steps"] = event_units[uid]
    bound = [u for u in units if u["status"] == "bound"]
    problems: list[str] = []
    tools = [u["tool"] for u in bound]
    workbooks = [w for u in bound for w in _claimed(u)]
    inv = {
        "distinct_subcommands": len(set(tools)) == len(tools),
        "distinct_workbooks": len(set(workbooks)) == len(workbooks),
        "runs_recorded": all(u["run_status"] not in ("missing", "tool-mismatch") for u in bound),
        "kickoff_contract": all(u["kickoff_ok"] for u in bound),
        "workbook_verbatim": all(u["workbook_in_brief"] for u in bound),
    }
    steps_consistent = True
    for u in bound:
        steps = u.get("steps")
        if steps is None:
            continue
        workbooks = u["workbooks"]
        aligned = (
            isinstance(steps, list)
            and len(steps) == len(workbooks)
            and all(
                isinstance(step, dict)
                and isinstance(step.get("workbook"), str)
                and isinstance(step.get("ok"), bool)
                and step["workbook"] == workbooks[i]
                for i, step in enumerate(steps)
            )
        )
        if not aligned:
            steps_consistent = False
            problems.append(f"unit {u['id']}: steps do not align with the manifest workbooks")
            continue
        if len(workbooks) == 1:
            steps_consistent = False
            problems.append(f"unit {u['id']}: steps recorded for a single-workbook unit")
            continue
        if u.get("event_status") == "succeeded" and any(not step["ok"] for step in steps):
            steps_consistent = False
            problems.append(f"unit {u['id']}: succeeded with a failed step")
    inv["steps_consistent"] = steps_consistent
    ids = [u["id"] for u in units]
    inv["unique_unit_ids"] = len(set(ids)) == len(ids)
    if not inv["unique_unit_ids"]:
        problems.append("manifest reuses a unit id")
    if not inv["distinct_subcommands"]:
        problems.append("two bound units share a subcommand")
    if not inv["distinct_workbooks"]:
        problems.append("two bound units share a workbook")
    for u in bound:
        if u["run_status"] in ("missing", "tool-mismatch"):
            problems.append(f"unit {u['id']}: run record {u['run_status']}")
        if not u["kickoff_ok"]:
            problems.append(f"unit {u['id']}: kickoff line 1 breaks the contract")
        if not u["workbook_in_brief"]:
            problems.append(f"unit {u['id']}: brief lacks its workbook verbatim")
    extra = _single_workbook(units, repo)
    for u in bound:
        if isinstance(u["workbook"], str) and u["workbooks"] != [u["workbook"]]:
            extra.append(f"unit {u['id']}: workbook and workbooks disagree")
    if extra:
        inv["workbook_verbatim"] = False
        problems.extend(extra)
    for u in units:
        u.pop("assignment_rels", None)
    return {
        "fanout_id": manifest.get("fanout_id"),
        "goal": manifest.get("goal"),
        "source": source,
        "bound": len(bound),
        "parked": sum(1 for u in units if u["status"] == "parked"),
        "invariants": inv,
        "problems": problems,
        "units": units,
    }


def _selections(repo: Path, limit: int) -> list[dict[str, Any]]:
    text = _read_text(repo / SELECTIONS_REL)
    if text is None:
        return []
    rows = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        prompt = row.get("prompt")
        prompt = prompt if isinstance(prompt, str) else ""
        rows.append(
            {
                "at": row.get("at"),
                "tool": row.get("tool"),
                "mode": row.get("mode"),
                "score": row.get("score"),
                "run_id": row.get("run_id"),
                "prompt": prompt if len(prompt) <= PROMPT_CLIP else prompt[: PROMPT_CLIP - 1] + "…",
            }
        )
    return rows[-limit:] if limit > 0 else []


def collect(repo: Path, manifests: list[Path] | None = None, limit: int = DEFAULT_SELECTION_LIMIT) -> dict[str, Any]:
    repo = repo.resolve()
    paths = sorted((repo / STATE_ROOT / FANOUT_SUBDIR).glob("*/manifest.json"))
    paths += [Path(p) for p in (manifests or [])]
    fanouts: list[dict[str, Any]] = []
    problems: list[str] = []
    for path in paths:
        manifest = _read_json(path)
        try:
            source = path.resolve().relative_to(repo).as_posix()
        except ValueError:
            source = str(path)
        if not isinstance(manifest, dict):
            problems.append(f"{source}: manifest unreadable or not an object")
            continue
        view = _fanout_view(repo, manifest, source)
        fanouts.append(view)
        problems.extend(f"{view['fanout_id']}: {p}" for p in view["problems"])
    units = [u for f in fanouts for u in f["units"]]
    return {
        "schema_version": SCHEMA_VERSION,
        "fanouts": fanouts,
        "selections": _selections(repo, limit),
        "problems": problems,
        "totals": {
            "fanouts": len(fanouts),
            "units": len(units),
            "bound": sum(1 for u in units if u["status"] == "bound"),
            "parked": sum(1 for u in units if u["status"] == "parked"),
            "subcommands": len({u["tool"] for u in units if u["status"] == "bound"}),
            "workbooks": len({w for u in units if u["status"] == "bound" for w in u["workbooks"]}),
        },
    }


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

# Every cell comes from an untrusted manifest / selection log: C0/C1 controls
# (ESC, CSI/OSC introducers, BEL, CR, ...) would let a value spoof or hide
# marks in an operator's terminal, so they are neutralised for every renderer.
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def _cell(value: object) -> str:
    return "—" if value is None else _CONTROL.sub("?", str(value))


def _mark(value: object) -> str:
    return "—" if value is None else ("✓" if value else "✗")


def render_json(trace: dict[str, Any]) -> str:
    return json.dumps(trace, indent=2, sort_keys=True) + "\n"


_CSS = """
:root{color-scheme:light dark;--bg:#fff;--fg:#1b1f24;--mut:#656d76;
--bd:#d0d7de;--ok:#1a7f37;--bad:#cf222e;--warn:#9a6700;--sf:#f6f8fa}
@media(prefers-color-scheme:dark){:root{--bg:#0d1117;--fg:#e6edf3;
--mut:#8b949e;--bd:#30363d;--ok:#3fb950;--bad:#f85149;--warn:#d29922;
--sf:#161b22}}
body{margin:0;padding:24px;background:var(--bg);color:var(--fg);
font:14px/1.5 system-ui,sans-serif}
h1{font-size:20px;margin:0 0 4px}h2{font-size:16px;margin:28px 0 8px}
.mut{color:var(--mut)}.stats{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}
.stat{background:var(--sf);border:1px solid var(--bd);border-radius:6px;
padding:8px 14px}.stat b{display:block;font-size:20px}
table{border-collapse:collapse;width:100%;margin:8px 0}
th,td{border:1px solid var(--bd);padding:4px 8px;text-align:left;
vertical-align:top}th{background:var(--sf)}code{font:12px ui-monospace,monospace}
.ok{color:var(--ok)}.bad{color:var(--bad);font-weight:600}.warn{color:var(--warn)}
"""


def _badge(value: object) -> str:
    esc = html.escape(_cell(value))
    if value in ("done", "pass", "bound", True):
        cls = "ok"
    elif value in ("failed", "fail", "missing", "tool-mismatch", False):
        cls = "bad"
    elif value in ("parked", "blocked", "parked-hitl"):
        cls = "warn"
    else:
        cls = "mut"
    return f'<span class="{cls}">{esc}</span>'


def render_html(trace: dict[str, Any]) -> str:
    t = trace["totals"]
    out = [
        "<!doctype html>",
        '<html lang="en"><head><meta charset="utf-8">',
        "<title>gsd-poteto dispatch trace</title>",
        f"<style>{_CSS}</style></head><body>",
        "<h1>gsd-poteto dispatch trace</h1>",
        '<div class="mut">Which subcommand and which workbook each fan-out '
        "worker was bound to, from the persisted run records.</div>",
        '<div class="stats">',
    ]
    for label, key in (
        ("fan-outs", "fanouts"),
        ("units", "units"),
        ("bound", "bound"),
        ("parked", "parked"),
        ("subcommands", "subcommands"),
        ("workbooks", "workbooks"),
    ):
        out.append(f'<div class="stat"><b>{t[key]}</b>{label}</div>')
    out.append(f'<div class="stat"><b>{len(trace["problems"])}</b>problems</div>')
    out.append("</div>")
    for fan in trace["fanouts"]:
        out.append(f"<h2>{html.escape(_cell(fan['fanout_id']))}</h2>")
        out.append(
            f'<div class="mut">{html.escape(_cell(fan["goal"]))} '
            f"· <code>{html.escape(_cell(fan['source']))}</code></div>"
        )
        out.append(
            "<table><tr>"
            + "".join(f"<th>{html.escape(n)}</th>" for n in INVARIANTS)
            + "</tr><tr>"
            + "".join(f"<td>{_badge(fan['invariants'][n])}</td>" for n in INVARIANTS)
            + "</tr></table>"
        )
        out.append(
            "<table><tr><th>unit</th><th>status</th><th>subcommand</th>"
            "<th>workbook</th><th>run</th><th>run state</th>"
            "<th>verdict</th><th>transitions</th><th>kickoff</th>"
            "<th>brief</th><th>reason</th></tr>"
        )
        for u in fan["units"]:
            out.append(
                "<tr>"
                f"<td>{html.escape(_cell(u['id']))}</td>"
                f"<td>{_badge(u['status'])}</td>"
                f"<td><code>{html.escape(_cell(u['tool']))}</code></td>"
                f"<td><code>{html.escape(_wb_cell(u))}</code></td>"
                f"<td><code>{html.escape(_cell(u['run_id']))}</code></td>"
                f"<td>{_badge(u['run_status'])}</td>"
                f"<td>{_badge(u['verdict'])}</td>"
                f"<td>{html.escape(_cell(u['transitions']))}</td>"
                f"<td>{_badge(u['kickoff_ok'])}</td>"
                f"<td>{_badge(u['workbook_in_brief'])}</td>"
                f'<td class="mut">{html.escape(_cell(u["reason"]))}</td></tr>'
            )
        out.append("</table>")
    if trace["problems"]:
        out.append("<h2>Problems</h2><ul>")
        out.extend(f'<li class="bad">{html.escape(p)}</li>' for p in trace["problems"])
        out.append("</ul>")
    out.append(
        "<h2>Recent selections</h2><table><tr><th>at</th><th>mode</th>"
        "<th>subcommand</th><th>score</th><th>run</th>"
        "<th>prompt</th></tr>"
    )
    for s in trace["selections"]:
        out.append(
            f"<tr><td>{html.escape(_cell(s['at']))}</td>"
            f"<td>{html.escape(_cell(s['mode']))}</td>"
            f"<td><code>{html.escape(_cell(s['tool']))}</code></td>"
            f"<td>{html.escape(_cell(s['score']))}</td>"
            f"<td><code>{html.escape(_cell(s['run_id']))}</code></td>"
            f'<td class="mut">{html.escape(_cell(s["prompt"]))}</td></tr>'
        )
    out.append("</table></body></html>")
    return "\n".join(out) + "\n"


_ANSI = {"ok": "\x1b[32m", "bad": "\x1b[31m", "warn": "\x1b[33m", "dim": "\x1b[2m", "bold": "\x1b[1m", "off": "\x1b[0m"}


def _paint(text: str, style: str, color: bool) -> str:
    return f"{_ANSI[style]}{text}{_ANSI['off']}" if color else text


def _status_style(value: object) -> str:
    if value in ("done", "pass", "bound", True):
        return "ok"
    if value in ("failed", "fail", "missing", "tool-mismatch", False):
        return "bad"
    if value in ("parked", "blocked", "parked-hitl"):
        return "warn"
    return "dim"


def _table(headers: list[str], rows: list[list[str]], styles: list[list[str | None]], color: bool) -> list[str]:
    widths = [max(len(h), *(len(r[i]) for r in rows)) if rows else len(h) for i, h in enumerate(headers)]
    lines = ["  ".join(_paint(h.ljust(w), "bold", color) for h, w in zip(headers, widths))]
    for row, row_styles in zip(rows, styles):
        cells = []
        for text, style, width in zip(row, row_styles, widths):
            padded = text.ljust(width)
            cells.append(_paint(padded, style, color) if style else padded)
        lines.append("  ".join(cells))
    return lines


def render_tui(trace: dict[str, Any], color: bool = False) -> str:
    t = trace["totals"]
    lines = [
        _paint("gsd-poteto dispatch trace", "bold", color),
        f"fan-outs {t['fanouts']} · units {t['units']} "
        f"(bound {t['bound']}, parked {t['parked']}) · "
        f"subcommands {t['subcommands']} · workbooks {t['workbooks']} · "
        f"problems {len(trace['problems'])}",
        "",
    ]
    for fan in trace["fanouts"]:
        lines.append(_paint(f"{_cell(fan['fanout_id'])}  {_cell(fan['goal'])}", "bold", color))
        lines.append(
            "  "
            + "  ".join(
                _paint(f"{_mark(fan['invariants'][n])} {n}", _status_style(fan["invariants"][n]), color)
                for n in INVARIANTS
            )
        )
        rows, styles = [], []
        for u in fan["units"]:
            rows.append(
                [
                    _cell(u["id"]),
                    _cell(u["status"]),
                    _cell(u["tool"]),
                    _wb_cell(u),
                    _cell(u["run_status"]),
                    _cell(u["verdict"]),
                    _mark(u["kickoff_ok"]),
                    _mark(u["workbook_in_brief"]),
                ]
            )
            styles.append(
                [
                    None,
                    _status_style(u["status"]),
                    None,
                    None,
                    _status_style(u["run_status"]),
                    _status_style(u["verdict"]),
                    _status_style(u["kickoff_ok"]),
                    _status_style(u["workbook_in_brief"]),
                ]
            )
        lines.extend(
            _table(["unit", "status", "subcommand", "workbook", "run", "verdict", "kick", "brief"], rows, styles, color)
        )
        lines.append("")
    for problem in trace["problems"]:
        lines.append(_paint(f"! {problem}", "bad", color))
    if trace["selections"]:
        lines.append(_paint("recent selections", "bold", color))
        rows = [[_cell(s["at"]), _cell(s["mode"]), _cell(s["tool"]), _cell(s["run_id"])] for s in trace["selections"]]
        lines.extend(_table(["at", "mode", "subcommand", "run"], rows, [[None] * 4 for _ in rows], color))
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _fixture(repo: Path, *, shared_workbook: bool = False) -> None:
    fid = "fanout-20261216T000000Z-aaaaaaaa"
    fdir = repo / STATE_ROOT / FANOUT_SUBDIR / fid
    units: list[dict[str, str | None]] = []
    for i, tool in enumerate(("alpha", "beta"), start=1):
        wb = "pb/shared.md" if shared_workbook else f"pb/{tool}.md"
        wb_text = f"### {tool}\n1. do {tool}\n"
        _write(repo / wb, wb_text)
        run_id = f"run-{i}"
        _write(
            repo / STATE_ROOT / tool / "runs" / f"{run_id}.json",
            json.dumps(
                {
                    "run_id": run_id,
                    "tool": tool,
                    "status": "done",
                    "verdict": {"result": "pass"},
                    "transitions": [{}, {}, {}, {}],
                }
            ),
        )
        kick = f"{FANOUT_SUBDIR}/{fid}/u{i}.kickoff.txt"
        brief = f"{FANOUT_SUBDIR}/{fid}/u{i}.assignment.md"
        _write(repo / STATE_ROOT / kick, f"{KICKOFF_LINE1}\n\nTask: t\n")
        _write(repo / STATE_ROOT / brief, f"Workbook: {wb}\n\n{wb_text}\n")
        units.append(
            {
                "id": f"u{i}",
                "status": "bound",
                "tool": tool,
                "workbook": wb,
                "run_id": run_id,
                "selection_mode": "explicit",
                "reason": "r",
                "kickoff": f"{STATE_ROOT}/{kick}",
                "assignment": f"{STATE_ROOT}/{brief}",
            }
        )
    units.append(
        {"id": "u3", "status": "parked", "tool": None, "workbook": None, "run_id": None, "reason": "ambiguous"}
    )
    _write(fdir / "manifest.json", json.dumps({"fanout_id": fid, "goal": "g", "units": units}))
    _write(
        repo / SELECTIONS_REL,
        json.dumps({"at": "t", "tool": "alpha", "mode": "explicit", "score": None, "run_id": "run-1", "prompt": "p"})
        + "\n",
    )


def self_test() -> int:
    failures: list[str] = []

    def expect(cond: object, label: str) -> None:
        print(f"{'PASS' if cond else 'FAIL'}: {label}")
        if not cond:
            failures.append(label)

    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        _fixture(repo)
        trace = collect(repo)
        expect(not trace["problems"], "clean fan-out has no problems")
        expect(trace["totals"]["subcommands"] == 2 and trace["totals"]["workbooks"] == 2, "2 subcommands, 2 workbooks")
        expect(collect(repo) == trace, "collect is deterministic")
        expect("<script" not in render_html(trace), "html has no script")
        expect("\x1b[" not in render_tui(trace, color=False), "plain tui has no ansi")
        expect("\x1b[" in render_tui(trace, color=True), "color tui has ansi")
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        _fixture(repo, shared_workbook=True)
        trace = collect(repo)
        expect(
            not trace["fanouts"][0]["invariants"]["distinct_workbooks"], "shared workbook breaches distinct_workbooks"
        )
    return 1 if failures else 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _error(message: str) -> None:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only trace of which subcommands and workbooks each /gsd-poteto fan-out worker was bound to.",
        epilog="Exit codes: 0 no problems, 1 any problem, 2 usage. --self-test 0/1.",
    )
    parser.add_argument("--repo", default=".", help="repo root")
    parser.add_argument("--manifest", action="append", default=[], help="extra fan-out manifest file (repeatable)")
    parser.add_argument("--limit", type=int, default=DEFAULT_SELECTION_LIMIT, help="recent selections to include")
    parser.add_argument("--out", help="write the rendering here, not stdout")
    parser.add_argument("--no-color", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("format", nargs="?", default="json", choices=("json", "html", "tui"))
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    repo = Path(args.repo).resolve()
    if not repo.is_dir():
        _error(f"repo is not a directory: {args.repo}")
        return 2
    if args.limit < 0:
        _error("--limit must be >= 0")
        return 2
    trace = collect(repo, [Path(m) for m in args.manifest], args.limit)
    if args.format == "html":
        text = render_html(trace)
    elif args.format == "tui":
        color = not args.no_color and not args.out and "NO_COLOR" not in os.environ and sys.stdout.isatty()
        text = render_tui(trace, color)
    else:
        text = render_json(trace)
    if args.out:
        try:
            fsio.atomic_write(Path(args.out), text, mode=0o644)
        except OSError as exc:
            _error(f"cannot write {args.out}: {exc}")
            return 2
    else:
        sys.stdout.write(text)
    return 1 if trace["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
