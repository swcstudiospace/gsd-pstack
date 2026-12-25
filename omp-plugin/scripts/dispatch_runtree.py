#!/usr/bin/env python3
"""Read-only run-tree views (TUI + HTML) over the dispatch event log.

Shows which subagent (unit) was bound to which subcommand and workbooks,
and what state each is in, from the reducer model that
``dispatch_events.load_model`` builds out of ``.gsd/_events/<run_id>.jsonl``
(emitted by ``fanout_dispatch.py dispatch`` / ``join``). Nothing is
recorded; nothing is written except the optional ``--out`` file.

Data shape
----------
Input is the reducer model (see Phase 39 PLAN.md)::

    {"schema_version": 1, "run_id": str,
     "state": "empty"|"live"|"complete"|"partial"|"error",
     "problems": [str], "unsupported_version": bool, "gaps": [[from, to]],
     "events_seen": int, "duplicates": int, "invalid_lines": int,
     "last_seq": int, "started": bool, "finished": bool,
     "counts": {"pending", "running", "succeeded", "failed", "parked"},
     "units": [{"unit_id", "status", "subcommand", "workbook", "workbooks",
                "steps", "record_id", "error": {"code", "summary"} | None,
                "started_at", "ended_at", "duration_ms", "last_seq",
                "orphan"}]}

Tree (``build_tree``): ``[run]`` with nodes
``{"id", "kind", "label", "status", "detail", "depth", "children"}``;
hierarchy run -> unit -> subcommand -> workbook(s). Node ids are ``run``,
``unit:<id>``, ``unit:<id>/subcommand`` and ``unit:<id>/workbook``; a unit
with K > 1 workbooks has K workbook nodes ``unit:<id>/workbook/<i>`` (1-based,
in workbook order) instead. Workbook nodes carry "succeeded" or "failed" from
the unit's ``steps`` when ``steps`` is a list that aligns with ``workbooks``
(same length and order; each entry a dict with that workbook string and a
bool ``ok``). Otherwise -- and always for unit and subcommand nodes -- they
carry the unit's status.

UI states (``view_state``): loading, empty, live, complete, partial, error.
"large" is a layout flag: above ``LARGE_THRESHOLD`` units, units start
collapsed, a per-status summary is shown, failed then running units are
listed first and the TUI lists at most ``ROW_CAP`` units.

Keyboard model (``handle_key``, pure): ``ui`` is
``{"cursor", "expanded", "filter", "quit", "index"}``; ``index`` (built by
``initial_ui``) carries the node order, parent, status and children maps so
navigation works from ``ui`` alone.

Accessibility: status is always glyph plus text, never colour alone; ANSI
colour is decoration only (``color=True``). The HTML is one self-contained
file: inline CSS, no script, no network, native ``<details>`` for
keyboard-operable expand/collapse. Every model value is control- and
Unicode-format-character (bidi, zero-width) neutralised, clipped, and (HTML) escaped before output.

Exit codes: 0 empty/live/complete, 1 partial/error, 2 usage.
``--self-test`` 0/1. Errors are JSON on stderr, never a traceback.
"""

import argparse
import html
import importlib.util
import json
import os
import re
import shutil
import sys
import textwrap
import time
import unicodedata
from collections.abc import Iterable, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any, cast

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import fsio  # noqa: E402

UI_STATES = ("loading", "empty", "live", "complete", "partial", "error")
LARGE_THRESHOLD = 50
ROW_CAP = 200
VALUE_CLIP = 300
STATUSES = ("pending", "running", "succeeded", "failed", "parked")
GLYPHS = {"succeeded": "✓", "failed": "✗", "running": "…",
          "pending": "○", "parked": "⊘"}
FILTER_CYCLE = (None, "failed", "running", "pending", "parked", "succeeded")
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_RANK = {"failed": 0, "running": 1}
_ANSI = {"failed": "31", "succeeded": "32", "running": "33",
         "pending": "2", "parked": "35"}
LEGEND = ("keys: j/k move  l/h expand/collapse  enter toggle  "
          "f filter  g/G ends  q quit")
EMPTY_HINT = ("Events are emitted by `fanout_dispatch.py dispatch`.",
              "They are written to .gsd/_events/<run_id>.jsonl")
ERROR_HINT = "Recoverable: check the log path, then retry."
LIVE_BANNER = "LIVE — waiting for more events (re-run or use --watch)"


class RuntreeError(Exception):
    """A usage-class violation (exit 2)."""


def _load_sibling(name: str) -> ModuleType:
    path = Path(__file__).resolve().parent / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntreeError(f"sibling module {name}.py not loadable from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# Model access (the model is data, never trusted)
# ---------------------------------------------------------------------------

def _m(model: object) -> dict[str, Any]:
    return model if isinstance(model, dict) else {}


def _text(value: object, limit: int = VALUE_CLIP) -> str:
    """Neutralise control and Unicode format (Cf) characters to ``?``.

    Cf covers bidi overrides/isolates and zero-width characters that could
    spoof or hide text in a terminal. The mapping is one character to one
    character, so clipping first (to keep huge values cheap) gives the same
    result and widths as neutralising first.
    """
    text = "" if value is None else str(value)
    if len(text) > limit:
        text = text[:limit - 1] + "…"
    text = _CONTROL.sub("?", text)
    return "".join("?" if unicodedata.category(ch) == "Cf" else ch
                   for ch in text)


def _int(value: object) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return 0


def _units(model: object) -> list[dict[str, Any]]:
    units = _m(model).get("units")
    if not isinstance(units, list):
        return []
    return [unit for unit in units if isinstance(unit, dict)]


def _is_large(model: object) -> bool:
    return len(_units(model)) > LARGE_THRESHOLD


def _counts(model: object) -> dict[str, int]:
    raw = _m(model).get("counts")
    if isinstance(raw, dict):
        return {status: _int(raw.get(status)) for status in STATUSES}
    counts = {status: 0 for status in STATUSES}
    for unit in _units(model):
        if unit.get("status") in counts:
            counts[unit["status"]] += 1
    return counts


def _problems(model: object) -> list[str]:
    raw = _m(model).get("problems")
    if not isinstance(raw, list):
        return []
    return [_text(item) for item in raw]


def _gap_text(model: object) -> str:
    raw = _m(model).get("gaps")
    if not isinstance(raw, list):
        return ""
    parts = []
    for gap in raw:
        if isinstance(gap, (list, tuple)) and len(gap) == 2:
            low, high = _int(gap[0]), _int(gap[1])
            parts.append(str(low) if low == high else f"{low}-{high}")
    return ", ".join(parts)


def _status_label(status: object) -> str:
    """Glyph plus text; never colour alone."""
    if not isinstance(status, str) or not status:
        return ""
    return f"{GLYPHS.get(status, '?')} {_text(status, 40)}"


def _run_id(model: object) -> str:
    return _text(_m(model).get("run_id") or "(none)", 100)


def view_state(model: object, *, loading: bool = False) -> str:
    if loading:
        return "loading"
    state = _m(model).get("state")
    if state in UI_STATES and state != "loading":
        return cast("str", state)
    return "error"


# ---------------------------------------------------------------------------
# Tree
# ---------------------------------------------------------------------------

def _node(node_id: str, kind: str, label: str, status: str | None, depth: int,
          children: list[dict[str, Any]], detail: str="") -> dict[str, Any]:
    return {"id": node_id, "kind": kind, "label": label, "status": status,
            "detail": detail, "depth": depth, "children": children}


def _run_status(model: object) -> str | None:
    state = view_state(model)
    if state in ("empty", "error"):
        return None
    counts = _counts(model)
    if counts["failed"]:
        return "failed"
    if state == "complete":
        return "succeeded"
    if state == "live":
        return "running"
    return None if _m(model).get("finished") else "running"


def _unit_detail(unit: dict[str, Any]) -> str:
    bits = []
    error = unit.get("error")
    if isinstance(error, dict):
        code = _text(error.get("code"), 60)
        summary = _text(error.get("summary"), 200)
        bits.append(f"{code}: {summary}" if summary else code)
    if unit.get("orphan") is True:
        bits.append("orphan (no bind event)")
    return "; ".join(bits)


def build_tree(model: object) -> list[dict[str, Any]]:
    """``[run]``: run -> unit -> subcommand -> workbook."""
    units = _units(model)
    if len(units) > LARGE_THRESHOLD:
        units = sorted(units, key=lambda u: _RANK.get(cast(str, u.get("status")), 2))
    unit_nodes = []
    for unit in units:
        uid = _text(unit.get("unit_id"), 100)
        raw_status = unit.get("status")
        status = _text(raw_status, 40) if isinstance(raw_status, str) else None
        base = f"unit:{uid}"
        children = []
        workbooks = unit.get("workbooks")
        if not isinstance(workbooks, list) or not workbooks:
            single = unit.get("workbook")
            workbooks = [single] if single is not None else []
        steps = unit.get("steps")
        aligned = (
            isinstance(steps, list) and len(steps) == len(workbooks)
            and all(isinstance(step, dict)
                    and step.get("workbook") == workbooks[i]
                    and isinstance(step.get("ok"), bool)
                    for i, step in enumerate(steps)))
        subcommand = unit.get("subcommand")
        workbook_nodes = []
        parent_depth = 3 if subcommand is not None else 2
        for index, workbook in enumerate(workbooks, start=1):
            node_id = (f"{base}/workbook" if len(workbooks) == 1
                       else f"{base}/workbook/{index}")
            wb_status = (("succeeded" if cast(list[dict[str, Any]], steps)[index - 1]["ok"] else "failed")
                         if aligned else status)
            workbook_nodes.append(_node(node_id, "workbook", _text(workbook, 200),
                                        wb_status, parent_depth, []))
        if subcommand is not None:
            children.append(_node(
                f"{base}/subcommand", "subcommand", _text(subcommand, 100),
                status, 2, workbook_nodes))
        elif workbook_nodes:
            children.extend(workbook_nodes)
        unit_nodes.append(_node(base, "unit", uid, status, 1, children,
                                _unit_detail(unit)))
    run = _node("run", "run", f"run {_run_id(model)}", _run_status(model), 0,
                unit_nodes)
    return [run]


def _index(tree: list[dict[str, Any]]) -> dict[str, Any]:
    order: list[str] = []
    parent: dict[str, str | None] = {}
    status: dict[str, str | None] = {}
    children: dict[str, list[str]] = {}

    def walk(node: dict[str, Any], parent_id: str | None) -> None:
        order.append(node["id"])
        parent[node["id"]] = parent_id
        status[node["id"]] = node["status"]
        children[node["id"]] = [child["id"] for child in node["children"]]
        for child in node["children"]:
            walk(child, node["id"])

    for root in tree:
        walk(root, None)
    return {"order": order, "parent": parent, "status": status,
            "children": children}


def _nodes_by_id(tree: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    nodes: dict[str, dict[str, Any]] = {}

    def walk(node: dict[str, Any]) -> None:
        nodes[node["id"]] = node
        for child in node["children"]:
            walk(child)

    for root in tree:
        walk(root)
    return nodes


def _default_expanded(tree: list[dict[str, Any]], large: bool) -> list[str]:
    """Run always; units iff not large; subcommands always (they only show
    once their unit is open)."""
    expanded: list[str] = []

    def walk(node: dict[str, Any]) -> None:
        kind = node["kind"]
        if node["children"] and (kind in ("run", "subcommand")
                                 or (kind == "unit" and not large)):
            expanded.append(node["id"])
        for child in node["children"]:
            walk(child)

    for root in tree:
        walk(root)
    return expanded


def initial_ui(model: object) -> dict[str, Any]:
    tree = build_tree(model)
    return {"cursor": tree[0]["id"],
            "expanded": _default_expanded(tree, _is_large(model)),
            "filter": None, "quit": False, "index": _index(tree)}


# ---------------------------------------------------------------------------
# Keyboard (pure)
# ---------------------------------------------------------------------------

def _shown(index: dict[str, Any], status_filter: str | None) -> set[str] | None:
    """None (everything) or the set of nodes matching the filter plus their
    ancestors; roots are always kept."""
    if status_filter is None:
        return None
    parent, status = index["parent"], index["status"]
    shown: set[str] = set()
    for node_id in index["order"]:
        if status.get(node_id) == status_filter:
            current = node_id
            while current is not None and current not in shown:
                shown.add(current)
                current = parent.get(current)
    for node_id in index["order"]:
        if parent.get(node_id) is None:
            shown.add(node_id)
    return shown


def _visible_ids(index: dict[str, Any], expanded: set[str],
                 status_filter: str | None) -> list[str]:
    shown = _shown(index, status_filter)
    children, parent = index["children"], index["parent"]
    out: list[str] = []

    def walk(node_id: str) -> None:
        out.append(node_id)
        if node_id in expanded:
            for child in children.get(node_id, ()):
                if shown is None or child in shown:
                    walk(child)

    for node_id in index["order"]:
        if parent.get(node_id) is None:
            walk(node_id)
    return out


def _shown_children(index: dict[str, Any], node_id: str,
                    status_filter: str | None) -> list[str]:
    shown = _shown(index, status_filter)
    return [child for child in index["children"].get(node_id, ())
            if shown is None or child in shown]


def _snap(index: dict[str, Any], visible: list[str],
          cursor: str | None) -> str | None:
    """The cursor if visible, else its nearest visible ancestor."""
    seen = set(visible)
    parent = index["parent"]
    while cursor is not None and cursor not in seen:
        cursor = parent.get(cursor)
    return cursor if cursor is not None else (visible[0] if visible else None)


def handle_key(ui: dict[str, Any], key: object) -> dict[str, Any]:
    """Pure: returns a new ui dict; unknown keys leave it unchanged."""
    new = dict(ui)
    if isinstance(ui.get("expanded"), list):
        new["expanded"] = list(ui["expanded"])
    if not isinstance(key, str):
        return new
    if key in ("q", "esc", "\x1b"):
        new["quit"] = True
        return new
    index = ui.get("index")
    if not isinstance(index, dict):
        return new
    expanded = set(ui.get("expanded") or ())
    status_filter = ui.get("filter")
    if key == "f":
        position = (FILTER_CYCLE.index(status_filter) + 1
                    if status_filter in FILTER_CYCLE else 0)
        status_filter = FILTER_CYCLE[position % len(FILTER_CYCLE)]
        new["filter"] = status_filter
        visible = _visible_ids(index, expanded, status_filter)
        new["cursor"] = _snap(index, visible, ui.get("cursor"))
        return new
    nav = {"up": "up", "k": "up", "down": "down", "j": "down",
           "right": "right", "l": "right", "left": "left", "h": "left",
           "home": "home", "g": "home", "end": "end", "G": "end",
           "enter": "toggle", "space": "toggle", " ": "toggle",
           "\n": "toggle", "\r": "toggle"}
    action = nav.get(key)
    if action is None:
        return new
    visible = _visible_ids(index, expanded, status_filter)
    if not visible:
        return new
    cursor = cast("str", _snap(index, visible, ui.get("cursor")))
    position = visible.index(cursor)
    kids = _shown_children(index, cursor, status_filter)
    if action == "up":
        cursor = visible[max(position - 1, 0)]
    elif action == "down":
        cursor = visible[min(position + 1, len(visible) - 1)]
    elif action == "home":
        cursor = visible[0]
    elif action == "end":
        cursor = visible[-1]
    elif action == "right":
        if kids and cursor not in expanded:
            expanded.add(cursor)
        elif kids:
            cursor = kids[0]
    elif action == "left":
        if kids and cursor in expanded:
            expanded.discard(cursor)
        elif index["parent"].get(cursor) is not None:
            cursor = index["parent"][cursor]
    elif action == "toggle":
        if kids:
            if cursor in expanded:
                expanded.discard(cursor)
            else:
                expanded.add(cursor)
    new["cursor"] = cursor
    if expanded != set(ui.get("expanded") or ()):
        new["expanded"] = sorted(expanded)
    return new


# ---------------------------------------------------------------------------
# TUI
# ---------------------------------------------------------------------------

def _paint(text: str, codes: str, color: bool) -> str:
    if not color or not codes:
        return text
    return f"\x1b[{codes}m{text}\x1b[0m"


def _clip(text: str, width: int) -> str:
    return text if len(text) <= width else text[:width - 1] + "…"


def _wrap(text: str, width: int) -> list[str]:
    """Wrap (never clip) ``text``; continuation lines get two more spaces."""
    body = text.lstrip(" ")
    lead = " " * (len(text) - len(body))
    lines = textwrap.wrap(body, width, initial_indent=lead,
                          subsequent_indent=lead + "  ",
                          break_on_hyphens=False)
    return lines or [""]


def _header(model: object, state: str, status_filter: str | None) -> list[str]:
    if state == "loading":
        return ["gsd dispatch run-tree | state loading"]
    counts = _counts(model)
    bits = [f"run {_run_id(model)}", f"state {state}"]
    if status_filter:
        bits.append(f"filter: {_text(status_filter, 20)}")
    bits.append(f"{len(_units(model))} units")
    return [" | ".join(bits),
            " · ".join(f"{status} {counts[status]}" for status in
                       ("succeeded", "failed", "running", "pending",
                        "parked"))]


def _row(node: dict[str, Any], is_cursor: bool, has_children: bool,
         expanded: bool) -> tuple[str, Any]:
    marker = ("▾ " if expanded else "▸ ") if has_children else "  "
    kind = node["kind"]
    if kind == "run":
        text = node["label"]
    else:
        text = f"{kind} {node['label']}"
    label = _status_label(node["status"]) if kind in ("run", "unit") else ""
    if label:
        text += f"  {label}"
    if kind == "unit" and node["detail"]:
        text += f"  — {node['detail']}"
    prefix = "> " if is_cursor else "  "
    return prefix + "  " * node["depth"] + marker + text, node["status"]


def _tui_parts(model: object, *, color: bool, width: int,
               expanded: Iterable[str] | None, cursor: str | None,
               loading: bool, status_filter: str | None) -> dict[str, Any]:
    width = max(20, int(width))
    state = view_state(model, loading=loading)
    header = [_paint(wrapped, "1", color)
              for line in _header(model, state, status_filter)
              for wrapped in _wrap(line, width)]
    body: list[str] = []
    footer: list[str] = []
    cursor_line: int | None = None

    def plain(text: str, codes: str="") -> None:
        body.extend(_paint(line, codes, color) for line in _wrap(text, width))

    banner = plain

    if state == "loading":
        plain("Loading run events…", "2")
    elif state == "empty":
        plain("No events are recorded for this run yet.")
        for line in EMPTY_HINT:
            plain(line)
        plain("Run a dispatch, then re-run this view (or use --watch).")
    elif state == "error":
        banner("ERROR — the run events could not be read or are unsupported.",
               "1;31")
        for problem in _problems(model) or ["no detail was reported"]:
            plain(f"  - {problem}")
        plain(ERROR_HINT)
    else:
        if state == "live":
            banner(LIVE_BANNER, "33")
        elif state == "partial":
            banner("PARTIAL — the event log is incomplete or inconsistent; "
                   "showing what was recovered", "33")
            for problem in _problems(model):
                plain(f"  - {problem}")
            gaps = _gap_text(model)
            if gaps:
                plain(f"  gaps (missing seq): {gaps}")
        tree = build_tree(model)
        large = _is_large(model)
        if large:
            counts = _counts(model)
            summary = ", ".join(f"{status} {counts[status]}"
                                for status in ("failed", "running", "pending",
                                               "parked", "succeeded"))
            plain(f"large run: {len(_units(model))} units collapsed — "
                  f"{summary} (failed and running first)")
        nodes = _nodes_by_id(tree)
        index = _index(tree)
        expanded_set = set(_default_expanded(tree, large)
                           if expanded is None else expanded)
        visible = _visible_ids(index, expanded_set, status_filter)
        shown_units = 0
        hidden_units = 0
        skipping = False
        for node_id in visible:
            node = nodes[node_id]
            if node["kind"] == "unit":
                shown_units += 1
                skipping = shown_units > ROW_CAP
                if skipping:
                    hidden_units += 1
            if skipping and node["kind"] != "run":
                continue
            if status_filter:
                has_children = bool(_shown_children(index, node_id,
                                                    status_filter))
            else:
                has_children = bool(node["children"])
            is_cursor = cursor is not None and node_id == cursor
            text, status = _row(node, is_cursor, has_children,
                                node_id in expanded_set)
            codes = _ANSI.get(status, "") if node["kind"] in ("run", "unit") \
                else ""
            if is_cursor:
                codes = "7" + (";" + codes if codes else "")
                cursor_line = len(body)
            body.append(_paint(_clip(text, width), codes, color))
        if hidden_units:
            plain("  " + f"... {hidden_units} more units "
                  "(use --interactive or json)")
        if state == "complete":
            counts = _counts(model)
            plain(f"Complete — {len(_units(model))} units: "
                  f"{counts['succeeded']} succeeded, {counts['failed']} "
                  f"failed, {counts['parked']} parked, {counts['pending']} "
                  f"pending, {counts['running']} running.", "32")
        footer.extend(_wrap(LEGEND, width))
    return {"header": header, "body": body, "footer": footer,
            "cursor_line": cursor_line}


def render_tui(model: object, *, color: bool, width: int=100,
               expanded: Iterable[str] | None=None, cursor: str | None=None,
               loading: bool=False, status_filter: str | None=None) -> str:
    parts = _tui_parts(model, color=color, width=width, expanded=expanded,
                       cursor=cursor, loading=loading,
                       status_filter=status_filter)
    lines = parts["header"] + parts["body"]
    if parts["footer"]:
        lines += [""] + parts["footer"]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------

_CSS = """
:root{color-scheme:light dark;--fg:#1b1b1b;--bg:#ffffff;--muted:#555555;
--ok:#0b6b2e;--bad:#a30000;--run:#7a4f00;--park:#5b2a86;--line:#c8c8c8;
--focus:#0b57d0}
@media (prefers-color-scheme: dark){:root{--fg:#ececec;--bg:#141414;
--muted:#b0b0b0;--ok:#5fd18a;--bad:#ff8a80;--run:#ffd166;--park:#d0a8ff;
--line:#3a3a3a;--focus:#8ab4ff}}
body{margin:0;padding:1rem;background:var(--bg);color:var(--fg);
font:16px/1.5 system-ui,sans-serif}
main{max-width:70rem;margin:0 auto}
h1{font-size:1.25rem;margin:0 0 .25rem}
.meta,.hint{color:var(--muted);margin:.25rem 0}
.banner{border:2px solid var(--line);padding:.5rem .75rem;margin:.75rem 0}
.banner.alert{border-color:var(--bad)}
.banner.warn{border-color:var(--run)}
ul.tree,ul.tree ul{list-style:none;margin:0;padding-left:1.25rem}
ul.tree{padding-left:0}
li.node{margin:.15rem 0}
summary{cursor:pointer;padding:.1rem .25rem}
summary:focus-visible,details:focus-visible{outline:3px solid var(--focus);
outline-offset:2px}
.leaf{padding:.1rem .25rem}
.kind{color:var(--muted);font-size:.85em;text-transform:uppercase}
.detail{color:var(--muted)}
.status{font-weight:600}
.st-succeeded>details>summary .status,.st-succeeded>.leaf .status{color:var(--ok)}
.st-failed>details>summary .status,.st-failed>.leaf .status{color:var(--bad)}
.st-running>details>summary .status,.st-running>.leaf .status{color:var(--run)}
.st-parked>details>summary .status,.st-parked>.leaf .status{color:var(--park)}
@media (prefers-reduced-motion: no-preference){
.st-running>details>summary .status{animation:pulse 1.6s ease-in-out infinite}}
@keyframes pulse{50%{opacity:.6}}
@media (prefers-reduced-motion: reduce){
*{animation:none!important;transition:none!important}}
"""


def _h(value: object, limit: int = VALUE_CLIP) -> str:
    return html.escape(_text(value, limit), quote=True)


def _html_node(node: dict[str, Any], large: bool) -> str:
    kind = node["kind"]
    status = node["status"]
    classes = f"node kind-{kind}"
    if status in STATUSES:
        classes += f" st-{status}"
    bits = []
    if kind != "run":
        bits.append(f'<span class="kind">{kind}</span>')
    bits.append(f'<span class="label">{_h(node["label"], 200)}</span>')
    if kind in ("run", "unit"):
        label = _status_label(status)
        if label:
            bits.append(f'<span class="status">{_h(label)}</span>')
    if kind == "unit" and node["detail"]:
        bits.append(f'<span class="detail">{_h(node["detail"], 260)}</span>')
    content = " ".join(bits)
    if not node["children"]:
        return f'<li class="{classes}"><span class="leaf">{content}</span></li>'
    is_open = kind != "unit" or not large
    inner = "".join(_html_node(child, large) for child in node["children"])
    return (f'<li class="{classes}"><details{" open" if is_open else ""}>'
            f"<summary>{content}</summary><ul>{inner}</ul></details></li>")


def render_html(model: object, *, loading: bool=False) -> str:
    state = view_state(model, loading=loading)
    run_id = _h(_run_id(model), 100)
    counts = _counts(model)
    total = len(_units(model))
    title = ("gsd dispatch run-tree — loading" if state == "loading"
             else f"gsd dispatch run-tree — {run_id} — {state}")
    body = []
    if state == "loading":
        body.append('<h1>gsd dispatch run-tree</h1>')
        body.append('<p class="banner" role="status">Loading run events…</p>')
    else:
        body.append(f"<h1>Run-tree <code>{run_id}</code></h1>")
        summary = ", ".join(f"{status} {counts[status]}" for status in
                            ("succeeded", "failed", "running", "pending",
                             "parked"))
        body.append(f'<p class="meta">state: {_h(state)} · {total} units · '
                    f"{_h(summary)}</p>")
    if state == "empty":
        body.append('<p class="banner">No events are recorded for this run '
                    "yet.</p>")
        body.append(f"<p>{_h(' '.join(EMPTY_HINT), 200)}</p>")
        body.append("<p>Run a dispatch, then reload this file (or re-run "
                    "<code>dispatch_runtree.py html</code>).</p>")
    elif state == "error":
        items = "".join(f"<li>{_h(problem)}</li>" for problem in
                        _problems(model) or ["no detail was reported"])
        body.append('<section class="banner alert" role="alert"><p><strong>'
                    "ERROR — the run events could not be read or are "
                    f"unsupported.</strong></p><ul>{items}</ul>"
                    f"<p>{_h(ERROR_HINT)}</p></section>")
    elif state in ("live", "partial", "complete"):
        if state == "live":
            body.append(f'<p class="banner warn" role="status">'
                        f"{_h(LIVE_BANNER)}</p>")
        elif state == "partial":
            items = "".join(f"<li>{_h(problem)}</li>"
                            for problem in _problems(model))
            gaps = _gap_text(model)
            gap_html = (f"<p>Gaps (missing seq): {_h(gaps)}</p>"
                        if gaps else "")
            body.append('<section class="banner warn"><p><strong>PARTIAL — '
                        "the event log is incomplete or inconsistent; "
                        "showing what was recovered.</strong></p>"
                        f"<ul>{items}</ul>{gap_html}</section>")
        large = _is_large(model)
        if large:
            summary = ", ".join(f"{status} {counts[status]}" for status in
                                ("failed", "running", "pending", "parked",
                                 "succeeded"))
            body.append(f'<p class="meta">Large run: {total} units collapsed'
                        f" — {_h(summary)} (failed and running first)</p>")
        tree = build_tree(model)
        body.append('<ul class="tree">'
                    + "".join(_html_node(root, large) for root in tree)
                    + "</ul>")
        if state == "complete":
            body.append('<p class="meta">Complete — '
                        f"{total} units: {counts['succeeded']} succeeded, "
                        f"{counts['failed']} failed, {counts['parked']} "
                        f"parked, {counts['pending']} pending, "
                        f"{counts['running']} running.</p>")
        body.append('<p class="hint">Tab moves between nodes; Enter or '
                    "Space expands and collapses.</p>")
    return ("<!DOCTYPE html>\n"
            '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, '
            'initial-scale=1">\n'
            f"<title>{title}</title>\n<style>{_CSS}</style>\n</head>\n"
            "<body>\n<main>\n" + "\n".join(body) + "\n</main>\n</body>\n"
            "</html>\n")


def render_json(model: object) -> str:
    return json.dumps(model, sort_keys=True, indent=2) + "\n"


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------

def _make_unit(unit_id: str, status: str, *, subcommand: str="tool-a",
               workbook: str | None="wb/a.md",
               workbooks: list[str] | None=None,
               steps: list[dict[str, Any]] | None=None,
               error: dict[str, str] | None=None,
               orphan: bool=False) -> dict[str, Any]:
    return {"unit_id": unit_id, "status": status, "subcommand": subcommand,
            "workbook": workbook, "workbooks": workbooks, "steps": steps,
            "record_id": None, "error": error,
            "started_at": None, "ended_at": None, "duration_ms": None,
            "last_seq": 1, "orphan": orphan}


def _make_model(units: list[dict[str, Any]], *, state: str="live",
                run_id: str="run-1", problems: Sequence[str]=(),
                gaps: Sequence[Sequence[int]]=(),
                finished: bool=False) -> dict[str, Any]:
    counts = {status: 0 for status in STATUSES}
    for unit in units:
        counts[unit["status"]] += 1
    return {"schema_version": 1, "run_id": run_id, "state": state,
            "problems": list(problems), "unsupported_version": False,
            "gaps": [list(gap) for gap in gaps], "events_seen": len(units),
            "duplicates": 0, "invalid_lines": 0, "last_seq": len(units),
            "started": True, "finished": finished, "counts": counts,
            "units": list(units)}


def self_test() -> int:
    failures = []

    def check(condition: object, message: str) -> None:
        if not condition:
            failures.append(message)

    try:
        statuses = ("succeeded", "failed", "running", "pending", "parked")
        units = [_make_unit(f"u{i}", status, subcommand=f"tool-{i}",
                            workbook=f"wb/{i}.md")
                 for i, status in enumerate(statuses)]
        hostile = _make_unit("hostile", "failed",
                             subcommand="<img onerror=x>",
                             workbook="\x1b[31mred", error={
                                 "code": "boom",
                                 "summary": "<script>x</script>" + "A" * (1 << 20)})
        models = {
            "loading": _make_model([], state="empty"),
            "empty": _make_model([], state="empty"),
            "live": _make_model(units),
            "complete": _make_model(units, state="complete", finished=True),
            "partial": _make_model(units, state="partial",
                                   problems=["gap in seq"], gaps=[(3, 4)]),
            "error": _make_model([], state="error",
                                 problems=["log is not a regular file"]),
        }
        for name, model in models.items():
            loading = name == "loading"
            check(view_state(model, loading=loading) == name,
                  f"view_state {name}")
            plain = render_tui(model, color=False, loading=loading)
            check(bool(plain.strip()), f"tui {name} empty")
            check("\x1b" not in plain, f"tui {name} has ESC without color")
            page = render_html(model, loading=loading)
            check("<script" not in page.lower(), f"html {name} has script")
            check("\x1b" not in page, f"html {name} has ESC")
        full = render_tui(models["live"], color=False)
        for status in statuses:
            check(f"{GLYPHS[status]} {status}" in full, f"glyph {status}")
        check("\x1b" in render_tui(models["live"], color=True),
              "color=True emits no ANSI")
        check(LIVE_BANNER in full, "live banner")
        check("Loading run events…" in render_tui(models["loading"],
                                                    color=False, loading=True),
              "loading block")
        check("check the log path, then retry" in render_tui(
            models["error"], color=False), "error hint")
        evil = _make_model(units + [hostile], run_id="r<b>1")
        text = render_tui(evil, color=False, width=80)
        check("\x1b" not in text, "hostile ESC leaked into TUI")
        head = render_tui(models["live"], color=False).splitlines()[:2]
        check(head[0].startswith("run run-1 | state live | ")
              and head[1].startswith("succeeded ")
              and " · parked " in head[1], "two-line header")
        long_id = render_tui(_make_model(units, run_id="r" * 81),
                             color=False).splitlines()
        check(all(len(line) <= 100 for line in long_id)
              and not any(line.endswith("…") for line in long_id[:3]),
              "header clipped instead of wrapped")
        check(all(len(line) <= 80 for line in text.splitlines()),
              "TUI line not clipped")
        page = render_html(evil)
        check("<img" not in page and "<script" not in page,
              "hostile HTML unescaped")
        check("&lt;img" in page, "hostile value not escaped")
        check(len(page) < 200_000, "1 MiB value not clipped")
        check("\x1b" not in page, "hostile ESC leaked into HTML")
        bidi = _make_model(
            [_make_unit("b\u202e1", "failed", subcommand="s\u2066c",
                        workbook="w\u200bb", error={
                            "code": "c\u2060d", "summary": "x\u202ey\ufeffz"})],
            run_id="r\u2069id")
        for label, out in (("TUI", render_tui(bidi, color=False)),
                           ("HTML", render_html(bidi))):
            check(not any(c in out for c in
                          "\u202e\u2066\u2069\u200b\u2060\ufeff"),
                  f"hostile bidi/zero-width leaked into {label}")
            check("x?y?z" in out, f"bidi not neutralised to ? in {label}")
        big = _make_model([_make_unit(f"u{i:03d}",
                                      "failed" if i == 119 else "succeeded")
                           for i in range(120)])
        ui = initial_ui(big)
        check("unit:u000" not in ui["expanded"], "large units not collapsed")
        check(build_tree(big)[0]["children"][0]["status"] == "failed",
              "failed unit not first in large layout")
        check("large run" in render_tui(big, color=False), "no large summary")
        small = initial_ui(models["live"])
        check("unit:u0" in small["expanded"], "small units not expanded")
        multi = _make_unit(
            "multi", "failed", workbook=None,
            workbooks=["wb/a.md", "wb/b.md"],
            steps=[{"workbook": "wb/a.md", "ok": True},
                   {"workbook": "wb/b.md", "ok": False}])
        mtree = _nodes_by_id(build_tree(_make_model([multi])))
        check(mtree["unit:multi"]["status"] == "failed"
              and mtree["unit:multi/subcommand"]["status"] == "failed",
              "unit/subcommand keep unit status")
        check(mtree["unit:multi/workbook/1"]["status"] == "succeeded"
              and mtree["unit:multi/workbook/2"]["status"] == "failed",
              "aligned steps set workbook status")
        misaligned = _make_unit(
            "mis", "running", workbook=None,
            workbooks=["wb/a.md", "wb/b.md"],
            steps=[{"workbook": "wb/b.md", "ok": True},
                   {"workbook": "wb/a.md", "ok": True}])
        btree = _nodes_by_id(build_tree(_make_model([misaligned])))
        check(btree["unit:mis/workbook/1"]["status"] == "running"
              and btree["unit:mis/workbook/2"]["status"] == "running",
              "misaligned steps fall back to unit status")
        ui = initial_ui(models["live"])
        snapshot = json.dumps(ui, sort_keys=True)
        down = handle_key(ui, "down")
        check(json.dumps(ui, sort_keys=True) == snapshot, "handle_key mutated")
        check(down["cursor"] == "unit:u0", "down did not move to first unit")
        back = handle_key(down, "up")
        check(back["cursor"] == "run", "up round trip")
        check(handle_key(ui, "nonsense") == ui, "unknown key not a no-op")
        check(handle_key(ui, "q")["quit"] is True, "q did not quit")
        collapsed = handle_key(ui, "enter")
        check("run" not in collapsed["expanded"], "enter did not collapse run")
        check(sorted(handle_key(collapsed, "space")["expanded"])
              == sorted(ui["expanded"]), "toggle round trip")
    except Exception as exc:  # self-test must report, never trace
        failures.append(f"exception: {exc!r}")
    if failures:
        print(json.dumps({"error": "self-test failed", "failures": failures},
                         sort_keys=True), file=sys.stderr)
        return 1
    print("dispatch_runtree self-test ok")
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _error(message: str) -> None:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)


def _empty_model() -> dict[str, Any]:
    return _make_model([], state="empty", run_id="(none)")


def _load_model(events: ModuleType, repo: Path, run_arg: str) -> dict[str, Any]:
    run_id = run_arg
    if run_arg == "latest":
        run_id = events.latest_run_id(repo)
        if run_id is None:
            return _empty_model()
    return cast("dict[str, Any]", events.load_model(repo, run_id))


def _exit_code(model: object) -> int:
    return 1 if view_state(model) in ("partial", "error") else 0


def _render(fmt: str, model: object, color: bool, width: int = 100) -> str:
    if fmt == "json":
        return render_json(model)
    if fmt == "html":
        return render_html(model)
    return render_tui(model, color=color, width=width)


def _curses_key(code: int, curses: ModuleType) -> str | None:
    named = {curses.KEY_UP: "up", curses.KEY_DOWN: "down",
             curses.KEY_LEFT: "left", curses.KEY_RIGHT: "right",
             curses.KEY_HOME: "home", curses.KEY_END: "end",
             curses.KEY_ENTER: "enter", 10: "enter", 13: "enter",
             32: "space", 27: "esc"}
    if code in named:
        return named[code]
    if 32 < code < 127:
        return chr(code)
    return None


def _rebind(ui: dict[str, Any], model: object) -> dict[str, Any]:
    """Carry the user's cursor/expansion/filter over a reloaded model."""
    fresh = initial_ui(model)
    old_ids = set(ui["index"]["order"])
    new_ids = set(fresh["index"]["order"])
    expanded = [node_id for node_id in fresh["expanded"]
                if node_id not in old_ids]
    expanded += [node_id for node_id in ui["expanded"] if node_id in new_ids]
    fresh["expanded"] = sorted(set(expanded))
    fresh["filter"] = ui["filter"]
    if ui["cursor"] in new_ids:
        fresh["cursor"] = ui["cursor"]
    return fresh


def _interactive(events: ModuleType, repo: Path, run_arg: str, interval: float,
                 watch: bool) -> dict[str, Any]:
    import curses
    import locale

    locale.setlocale(locale.LC_ALL, "")
    os.environ.setdefault("ESCDELAY", "25")
    state: dict[str, dict[str, Any]] = {}

    def session(screen: "curses.window") -> None:
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        screen.keypad(True)
        screen.timeout(int(interval * 1000) if watch else -1)
        model = _load_model(events, repo, run_arg)
        ui = initial_ui(model)
        while True:
            height, width = screen.getmaxyx()
            parts = _tui_parts(model, color=False, width=max(20, width - 1),
                               expanded=ui["expanded"], cursor=ui["cursor"],
                               loading=False, status_filter=ui["filter"])
            header, body, footer = (parts["header"], parts["body"],
                                    parts["footer"])
            room = max(1, height - len(header) - len(footer))
            top = 0
            cursor_line = parts["cursor_line"]
            if cursor_line is not None and len(body) > room:
                top = min(max(0, cursor_line - room // 2), len(body) - room)
            screen.erase()
            rows = [(line, 0) for line in header]
            rows += [(line, curses.A_REVERSE if line.startswith("> ") else 0)
                     for line in body[top:top + room]]
            for y, (line, attr) in enumerate(rows):
                try:
                    screen.addnstr(y, 0, line, max(1, width - 1), attr)
                except curses.error:
                    pass
            for offset, line in enumerate(footer):
                try:
                    screen.addnstr(height - len(footer) + offset, 0, line,
                                   max(1, width - 1))
                except curses.error:
                    pass
            screen.refresh()
            code = screen.getch()
            if code == -1:
                if watch and _m(model).get("finished") is not True:
                    model = _load_model(events, repo, run_arg)
                    ui = _rebind(ui, model)
                continue
            if code == curses.KEY_RESIZE:
                continue
            name = _curses_key(code, curses)
            if name is None:
                continue
            ui = handle_key(ui, name)
            if ui["quit"]:
                break
        state["model"] = model

    curses.wrapper(session)
    return state["model"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only run-tree (TUI / HTML / JSON) over the "
        "dispatch event log: run -> unit -> subcommand -> workbook.",
        epilog="Exit codes: 0 empty/live/complete, 1 partial/error, "
        "2 usage. --self-test 0/1.")
    parser.add_argument("--repo", default=".", help="repo root")
    parser.add_argument("--run-id", default="latest",
                        help="fan-out run id, or 'latest' (default)")
    parser.add_argument("--watch", action="store_true",
                        help="re-read the log until the run is finished")
    parser.add_argument("--interval", type=float, default=2.0,
                        help="seconds between --watch polls (min 0.1)")
    parser.add_argument("--max-polls", type=int, default=None,
                        help="stop --watch after N polls")
    parser.add_argument("--interactive", action="store_true",
                        help="curses viewer (needs a tty)")
    parser.add_argument("--no-color", action="store_true")
    parser.add_argument("--out", help="write the rendering here, not stdout")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("format", nargs="?", default="tui",
                        choices=("tui", "html", "json"))
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    repo = Path(args.repo).resolve()
    if not repo.is_dir():
        _error(f"repo is not a directory: {args.repo}")
        return 2
    if args.run_id != "latest" and RUN_ID_RE.fullmatch(args.run_id) is None:
        _error(f"invalid --run-id: {_text(args.run_id, 80)!r}")
        return 2
    if args.max_polls is not None and args.max_polls < 1:
        _error("--max-polls must be >= 1")
        return 2
    interval = max(0.1, args.interval)
    if args.interactive:
        if args.format != "tui" or args.out:
            _error("--interactive renders the tui to a terminal: no "
                   "html/json format and no --out")
            return 2
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            _error("--interactive needs a tty on stdin and stdout")
            return 2
    try:
        events = _load_sibling("dispatch_events")
    except (RuntreeError, OSError, SyntaxError) as exc:
        _error(f"cannot load dispatch_events: {exc}")
        return 2
    try:
        if args.interactive:
            return _exit_code(_interactive(events, repo, args.run_id,
                                           interval, args.watch))
        tty = sys.stdout.isatty()
        color = (tty and not args.out and not args.no_color
                 and os.environ.get("NO_COLOR") is None)
        width = 100
        if tty and not args.out:
            width = max(40, shutil.get_terminal_size().columns)
        polls = 0
        model = None
        try:
            while True:
                model = _load_model(events, repo, args.run_id)
                frame = _render(args.format, model, color, width)
                if args.out:
                    fsio.atomic_write(Path(args.out), frame, mode=0o644)
                else:
                    if args.watch and tty:
                        sys.stdout.write("\x1b[H\x1b[2J")
                    sys.stdout.write(frame)
                    sys.stdout.flush()
                polls += 1
                if not args.watch or _m(model).get("finished") is True:
                    break
                if args.max_polls is not None and polls >= args.max_polls:
                    break
                time.sleep(interval)
        except KeyboardInterrupt:
            pass
        return _exit_code(model)
    except (OSError, ValueError) as exc:
        _error(f"{type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
