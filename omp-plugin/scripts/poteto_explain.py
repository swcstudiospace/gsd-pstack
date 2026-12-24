#!/usr/bin/env python3
"""Read-only explain command for /gsd-poteto selection decisions.

    poteto_explain.py --root R [--phase N] [--tool NAME] PROMPT...

Prints ONE JSON object answering "what would /gsd-poteto do with this
prompt, and why?" without doing it:

    {schema_version: 1,
     selection: <runner.dispatch(dry_run=True) decision>,
     workbook:  <suite_route routing decision for the effective prompt>,
     lifecycle: null | <lifecycle_next observe/select decision>,
     would_write: [], notes: [...], problems: [...]}

Rules:
  * Zero writes. ``would_write`` is always ``[]``. The selection uses
    ``runner.dispatch(..., dry_run=True)`` (no run record, no claim, no
    selection log); the workbook decision uses ``suite_route``'s pure
    routing functions; the lifecycle decision (when
    ``lifecycle_next.py`` exists beside this script) uses its read-only
    ``observe``/``select`` only, never its applier. Bytecode writing is
    disabled so importing siblings leaves no ``__pycache__`` either.
  * Nothing is ever created under ``<root>/.gsd``.
  * ``--tool`` and ``--phase`` are allowlisted (tool: ^[a-z0-9][a-z0-9_-]{0,40}$
    and a registry member; phase: digits with an optional ``.digits``
    decimal part). Anything else is a usage error.
  * PROMPT text is data: it is scored, never executed or interpolated
    into a path or command. Prompts that start with ``-`` need ``--``.
  * Output is deterministic (sorted keys, no timestamps minted here).
  * Lifecycle is optional: when ``lifecycle_next.py`` cannot be loaded
    the ``lifecycle`` value is null with a note; ``--require-lifecycle``
    turns that into exit 3.

Exit codes:
  0  explained; selection is a clean pick (a router fallback counts)
  1  selection parks for HITL, or selection/workbook/lifecycle disagree
     (inconsistent); the JSON still explains why
  2  usage error (empty prompt, bad --root/--phase/--tool, unknown tool)
  3  degraded: lifecycle unavailable and --require-lifecycle given, or
     lifecycle_next.py exists but failed; a result is still printed
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import importlib.util  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import tempfile  # noqa: E402
from pathlib import Path  # noqa: E402
from types import ModuleType, SimpleNamespace  # noqa: E402
from typing import Any  # noqa: E402

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2
EXIT_DEGRADED = 3

SCHEMA_VERSION = 1
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
PHASE_RE = re.compile(r"^[0-9]{1,3}(\.[0-9]{1,3})?$")
MAX_PROMPT_CHARS = 4000
LIFECYCLE_UNAVAILABLE_NOTE = "lifecycle-next unavailable"

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]


class UsageError(Exception):
    """Bad arguments; maps to exit 2."""


def _load_sibling(name: str, alias: str) -> ModuleType:
    path = SCRIPT_DIR / f"{name}.py"
    spec = importlib.util.spec_from_file_location(alias, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"{name}.py not loadable from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[alias] = module
    spec.loader.exec_module(module)
    return module


runner = _load_sibling("runner", "poteto_explain_runner")
tool_registry = runner.tool_registry
suite_route = runner.suite_route


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------

class _Args(SimpleNamespace):
    """Attribute-style args that also answer item access and .get()."""

    def __getitem__(self, key: str) -> object:
        return getattr(self, key)

    def get(self, key: str, default: object = None) -> object:
        return getattr(self, key, default)


def validate_name(value: str | None, label: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not NAME_RE.fullmatch(value):
        raise UsageError(f"{label} must match {NAME_RE.pattern}")
    return value


def validate_phase(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not PHASE_RE.fullmatch(value):
        raise UsageError(f"--phase must match {PHASE_RE.pattern}")
    return value


def validate_prompt(tokens: list[str]) -> str:
    prompt = " ".join(tokens)
    if "\x00" in prompt:
        raise UsageError("prompt must not contain NUL")
    if not prompt.strip():
        raise UsageError("a non-empty PROMPT is required")
    if len(prompt) > MAX_PROMPT_CHARS:
        raise UsageError(f"prompt exceeds {MAX_PROMPT_CHARS} characters")
    return prompt


def workbook_decision(prompt: str, selection: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Routing decision from suite_route for the effective prompt."""
    text = selection.get("effective_prompt") or prompt
    routed = suite_route.route_with_selection(text)
    entry_key = routed["entry"]
    entry = suite_route._BY_ENTRY.get(entry_key) if entry_key else None
    problems: list[str] = []
    sel_entry = selection.get("entry")
    agrees = None
    if sel_entry and entry_key and entry_key != "fallback":
        agrees = sel_entry == entry_key
        if selection["mode"] == "autonomous" and not agrees:
            problems.append(
                f"selection entry {sel_entry!r} disagrees with workbook "
                f"route {entry_key!r}"
            )
    decision = {
        "agrees_with_selection": agrees,
        "candidates": list(routed.get("candidates") or []),
        "done_check": entry["done_check"] if entry else None,
        "entry": entry_key,
        "mode": routed["mode"],
        "rationale": routed["rationale"],
        "scores": routed["scores"],
        "workbook": entry["workbook"] if entry else None,
    }
    return decision, problems


def selection_view(code: int, result: dict[str, Any]) -> dict[str, Any]:
    view = dict(result["selection"])
    view["dispatch_exit"] = code
    for key in ("hitl", "lock_holders", "work_order_preview"):
        if key in result:
            view[key] = result[key]
    view["would_persist"] = False
    return view


def lifecycle_decision(
    root: Path, phase: str | None, selection: dict[str, Any], registry_names: list[str]
) -> tuple[dict[str, Any] | None, list[str], bool]:
    """(decision|None, notes, degraded) via lifecycle_next's read-only API."""
    path = SCRIPT_DIR / "lifecycle_next.py"
    if not path.is_file():
        return None, [LIFECYCLE_UNAVAILABLE_NOTE], True
    try:
        module = _load_sibling("lifecycle_next", "poteto_explain_lifecycle_next")
    except ImportError:
        return None, [LIFECYCLE_UNAVAILABLE_NOTE], True
    except Exception as exc:  # noqa: BLE001 - a broken sibling degrades, never crashes
        return None, [f"lifecycle-next failed to load: {type(exc).__name__}"], True
    observe = getattr(module, "observe", None)
    select = getattr(module, "select", None)
    if not callable(observe) or not callable(select):
        return None, ["lifecycle-next lacks observe/select"], True
    explicit = selection["mode"] in ("explicit", "explicit_first_token")
    # lifecycle_next.select requires an int phase (or None); --phase arrives
    # as a string. A decimal sub-phase (e.g. "2.1") focuses its ROADMAP
    # parent phase (2). Without this conversion every --phase yielded an
    # UnknownPhase error decision instead of the next-step decision.
    phase_int = int(phase.split(".", 1)[0]) if phase is not None else None
    args = _Args(
        phase=phase_int,
        subcommand=selection["tool"] if explicit else None,
        root=str(root),
    )
    try:
        decision = select(observe(root), args, list(registry_names))
    except Exception as exc:  # noqa: BLE001
        return None, [f"lifecycle-next failed: {type(exc).__name__}"], True
    return decision, [], False


def explain(
    root: Path,
    registry: dict[str, Any],
    prompt: str,
    phase: str | None = None,
    tool: str | None = None,
    require_lifecycle: bool = False,
) -> tuple[int, dict[str, Any]]:
    """Build the explain payload and its exit code. Performs no writes."""
    code, result = runner.dispatch(root, registry, prompt=prompt, explicit=tool, dry_run=True)
    selection = selection_view(code, result)
    workbook, problems = workbook_decision(prompt, selection)
    names = sorted(tool_registry.tools_by_name(registry))
    lifecycle, notes, degraded = lifecycle_decision(root, phase, selection, names)
    if selection["mode"] == "parked":
        problems.append("selection parks for HITL: ambiguous between materially different tools")
    if isinstance(lifecycle, dict) and lifecycle.get("state") == "inconsistent":
        problems.append("lifecycle state is inconsistent")
    payload = {
        "lifecycle": lifecycle,
        "notes": notes,
        "phase": phase,
        "problems": problems,
        "schema_version": SCHEMA_VERSION,
        "selection": selection,
        "tool_flag": tool,
        "would_write": [],
        "workbook": workbook,
    }
    if problems:
        return EXIT_FINDINGS, payload
    if degraded and (require_lifecycle or notes != [LIFECYCLE_UNAVAILABLE_NOTE]):
        return EXIT_DEGRADED, payload
    return EXIT_OK, payload


def dumps(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=2, sort_keys=True, default=str)


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------

def _tree_listing(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


def self_test() -> int:
    registry = tool_registry.load_registry(REPO_ROOT / tool_registry.REGISTRY_REL)
    failures: list[str] = []

    def check(label: str, ok: bool) -> None:
        print(f"{'PASS' if ok else 'FAIL'} {label}")
        if not ok:
            failures.append(label)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        before = _tree_listing(root)
        _code, out = explain(root, registry, "ci-ship land this pull request")
        check("explicit first token selects ci-ship",
              out["selection"]["mode"] == "explicit_first_token"
              and out["selection"]["tool"] == "ci-ship")
        code, out = explain(root, registry, "show gsd stats and tell me what did i get done")
        check("tie parks with exit 1", code == 1 and out["selection"]["mode"] == "parked")
        _code, out = explain(root, registry, "ci-ships land the pr")
        check("unknown first token falls to autonomous",
              out["selection"]["mode"] == "autonomous")
        check("no files created", _tree_listing(root) == before)
        check("would_write empty", out["would_write"] == [])
        for bad in ("../x", "UP", ";rm", ""):
            try:
                validate_name(bad, "--tool")
                check(f"reject tool {bad!r}", False)
            except UsageError:
                check(f"reject tool {bad!r}", True)
        try:
            validate_phase("1; rm")
            check("reject phase", False)
        except UsageError:
            check("reject phase", True)
    return 1 if failures else 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Explain, read-only, which /gsd-poteto tool and workbook a prompt would select.",
        epilog="exit codes: 0 explained; 1 parked for HITL or inconsistent; "
               "2 usage error; 3 degraded (lifecycle unavailable)",
    )
    parser.add_argument("--root", type=Path, help="target repo root (holds .planning/)")
    parser.add_argument("--phase", help="phase number for the lifecycle decision, e.g. 3 or 2.1")
    parser.add_argument("--tool", help="explicit tool name (wins over first-token and autonomous selection)")
    parser.add_argument("--require-lifecycle", action="store_true",
                        help="exit 3 when lifecycle-next is unavailable")
    parser.add_argument("--self-test", action="store_true", help="run built-in fixtures; exit 0 pass / 1 fail")
    parser.add_argument("prompt", nargs="*", metavar="PROMPT", help="the prompt to explain")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    try:
        if args.root is None:
            raise UsageError("--root is required")
        if not args.root.is_dir():
            raise UsageError(f"--root is not a directory: {args.root}")
        root = args.root.resolve()
        phase = validate_phase(args.phase)
        tool = validate_name(args.tool, "--tool")
        prompt = validate_prompt(args.prompt)
        registry = tool_registry.load_registry(REPO_ROOT / tool_registry.REGISTRY_REL)
        if tool is not None and tool not in tool_registry.tools_by_name(registry):
            raise UsageError(
                f"unknown tool {tool!r}; registry has: "
                + ", ".join(sorted(tool_registry.tools_by_name(registry)))
            )
    except UsageError as exc:
        print(f"usage error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except ValueError as exc:
        print(f"usage error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    code, payload = explain(root, registry, prompt, phase=phase, tool=tool,
                            require_lifecycle=args.require_lifecycle)
    print(dumps(payload))
    return code


if __name__ == "__main__":
    sys.exit(main())
