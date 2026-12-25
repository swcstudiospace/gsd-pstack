#!/usr/bin/env python3
"""Record the workbook chosen for a phase in its CONTEXT.md (workbook-sync).

Resolves ONE workbook for ``--phase N`` and writes/replaces exactly one
marked block at the end of ``<root>/.planning/phases/<NN-*>/CONTEXT.md``::

    <!-- gsd:workbook:begin -->
    ## Workbook
    - chosen: <name|none>
    - stage_reached: <explicit|explicit-none|T1|T2|fallback|degraded>
    - reason: <one line>
    - eliminated: <entry:score, ...|none>
    - issues: <issue, ...|none>
    <!-- gsd:workbook:end -->

Rules
-----
Resolution (first that applies):
  --workbook none      chosen none, stage ``explicit-none`` (no registry read).
  --workbook NAME      NAME must match ``^[a-z0-9][a-z0-9_-]{0,40}$`` (else
                       exit 2, nothing written) and be a known workbook name:
                       the stem of any ``verification.playbooks[]`` path in
                       ``registry/tools.json`` or any ``playbooks/<name>.md``
                       path named in ``docs/workbook-routing.md``. Unknown
                       or unverifiable -> chosen none, issue recorded, exit 3.
  (neither)            autonomous: ``suite_route.route_with_selection`` is run
                       on ``--prompt`` or, when absent, on the CONTEXT.md text
                       outside the existing workbook block. The routed suite
                       entry's registry tool contributes its first playbook
                       leg (stage T1 for a bare entry name, T2 otherwise).
                       Ambiguous ties, fallback and entries with no playbook
                       leg choose none (exit 0, reason recorded). A missing or
                       malformed registry or router -> none, exit 3.
Block placement: the block is the LAST begin/end pair, and counts as the
  existing block only when the file (ignoring trailing whitespace) ends with
  the end marker, the begin marker starts a line, and no end marker lies
  between them. Otherwise a new block is appended after the whole file.
  Marker strings elsewhere in the file (hostile text) are ordinary bytes.
  Every byte before the block, and the whitespace after it, is preserved;
  the same inputs yield a byte-identical file (no write when unchanged).
Writes: CONTEXT.md only, atomically (temp file in the phase dir +
  os.replace). Never creates phase dirs; creates CONTEXT.md only when the
  phase dir exists. ``.planning``, ``phases``, the phase dir and CONTEXT.md
  must not be symlinks and must stay under --root. Text read from CONTEXT.md
  or --prompt is data only; it is scored, never executed or echoed.

Exit codes
----------
0 -- block written/unchanged (or a passing --self-test).
1 -- phase directory missing (or a failing --self-test).
2 -- usage error: bad --root/--phase/--workbook name, symlink or path
     escape, ambiguous phase dir.
3 -- degraded: registry/router unavailable or workbook unknown; the block
     still records chosen none and why.
Errors go to stderr as JSON; the result goes to stdout as JSON.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import fsio  # noqa: E402

BEGIN = "<!-- gsd:workbook:begin -->"
END = "<!-- gsd:workbook:end -->"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
PHASE_ARG_RE = re.compile(r"^[0-9]{1,6}$")
PHASE_DIR_RE = re.compile(r"^(\d+)(?:[-_].*)?$")
DOC_PLAYBOOK_RE = re.compile(r"playbooks/([a-z0-9][a-z0-9_-]{0,40})\.md")
ROUTE_TEXT_LIMIT = 20000
MAX_CONTEXT_BYTES = 8 * 1024 * 1024

SCRIPT_DIR = Path(__file__).resolve().parent
PLUGIN_DIR = SCRIPT_DIR.parent
DEFAULT_REGISTRY = PLUGIN_DIR / "registry" / "tools.json"
DEFAULT_DOC = PLUGIN_DIR / "docs" / "workbook-routing.md"


class Refusal(Exception):
    """A usage-class refusal (exit 2) or missing phase dir (exit 1)."""

    def __init__(self, message: str, code: int=2) -> None:
        super().__init__(message)
        self.code = code


# --------------------------------------------------------------------------
# Pure functions
# --------------------------------------------------------------------------

def _clean(value: object) -> str:
    """Single-line, marker-safe rendering of a value."""
    text = " ".join(str(value).split())
    return text.replace("<!--", "<!-").replace("-->", "->")


def playbook_stem(path: object) -> str | None:
    """Workbook name for a registry playbook path, or None if not allowlisted."""
    stem = Path(str(path)).stem
    return stem if NAME_RE.match(stem) else None


def load_registry(path: str | Path) -> tuple[list[dict[str, Any]] | None, str | None]:
    """Return (tools, issue). tools is a list of dicts; issue is a string/None."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None, "registry-unreadable"
    tools = data.get("tools") if isinstance(data, dict) else None
    if not isinstance(tools, list) or not all(isinstance(t, dict) for t in tools):
        return None, "registry-malformed"
    return tools, None


def _tool_playbooks(tool: dict[str, Any]) -> list[str]:
    verification = tool.get("verification")
    items = verification.get("playbooks") if isinstance(verification, dict) else None
    if not isinstance(items, list):
        return []
    return [p for p in items if isinstance(p, str)]


def known_workbooks(tools: list[dict[str, Any]], doc_text: str="") -> set[str]:
    """Allowlisted workbook names known to the registry and routing doc."""
    names: set[str] = set()
    for tool in tools:
        for path in _tool_playbooks(tool):
            stem = playbook_stem(path)
            if stem:
                names.add(stem)
    names.update(DOC_PLAYBOOK_RE.findall(doc_text))
    return names


def entry_workbook(tools: list[dict[str, Any]], entry: str) -> str | None:
    """First upstream-playbook leg of the registry tool for a suite entry."""
    for tool in tools:
        if tool.get("suite_entry") != entry:
            continue
        for path in _tool_playbooks(tool):
            if "/playbooks/" in path:
                stem = playbook_stem(path)
                if stem:
                    return stem
    return None


def find_block(text: str) -> tuple[int, int] | None:
    """Return (start, end_stop) of the trailing block, or None.

    The block is the last begin marker when the text, ignoring trailing
    whitespace, ends with the end marker; begin must start a line and no
    end marker may sit between them.
    """
    stripped_len = len(text.rstrip())
    if not text[:stripped_len].endswith(END):
        return None
    end_start = stripped_len - len(END)
    begin = text.rfind(BEGIN, 0, end_start)
    if begin < 0 or (begin > 0 and text[begin - 1] != "\n"):
        return None
    if END in text[begin + len(BEGIN):end_start]:
        return None
    return begin, stripped_len


def strip_block(text: str) -> str:
    """Text without its trailing workbook block (routing input)."""
    found = find_block(text)
    return text if found is None else text[:found[0]]


def render_block(result: Mapping[str, Any]) -> str:
    eliminated = result["eliminated"]
    issues = result["issues"]
    lines = [
        BEGIN,
        "## Workbook",
        f"- chosen: {_clean(result['chosen'])}",
        f"- stage_reached: {_clean(result['stage_reached'])}",
        f"- reason: {_clean(result['reason'])}",
        "- eliminated: " + (", ".join(_clean(e) for e in eliminated) or "none"),
        "- issues: " + (", ".join(_clean(i) for i in issues) or "none"),
        END,
    ]
    return "\n".join(lines)


def apply_block(text: str, block: str) -> str:
    """Replace the trailing block or append one; every other byte is kept."""
    found = find_block(text)
    if found is not None:
        start, stop = found
        return text[:start] + block + text[stop:]
    if not text:
        return block + "\n"
    out = text
    if not out.endswith("\n"):
        out += "\n"
    if not out.endswith("\n\n"):
        out += "\n"
    return out + block + "\n"


def resolve(workbook: str | None, prompt: str | None, context_text: str,
            tools: list[dict[str, Any]] | None, registry_issue: str | None,
            doc_text: str,
            router: Callable[[str], dict[str, Any]] | None = None
            ) -> tuple[dict[str, Any], bool]:
    """Pure workbook resolution. Returns (result dict, degraded bool)."""
    result: dict[str, Any] = {
        "chosen": "none", "stage_reached": "explicit-none", "reason": "",
        "eliminated": [], "issues": []}
    if workbook == "none":
        result["reason"] = "explicit --workbook none"
        return result, False
    if workbook is not None:
        result["stage_reached"] = "degraded"
        if tools is None:
            result["issues"].append(registry_issue)
            result["reason"] = "registry unavailable; workbook name cannot be verified"
            return result, True
        if workbook not in known_workbooks(tools, doc_text):
            result["issues"].append(f"unknown-workbook:{workbook}")
            result["reason"] = "workbook name is not in the registry or routing doc"
            return result, True
        result.update(chosen=workbook, stage_reached="explicit",
                      reason="explicit --workbook name verified against registry")
        return result, False

    result["stage_reached"] = "degraded"
    if tools is None:
        result["issues"].append(registry_issue)
        result["reason"] = "registry unavailable; autonomous routing skipped"
        return result, True
    if router is None:
        result["issues"].append("router-unavailable")
        result["reason"] = "suite_route unavailable; autonomous routing skipped"
        return result, True
    text = (prompt if prompt else strip_block(context_text))[:ROUTE_TEXT_LIMIT]
    selection = router(text)
    entry, mode = selection.get("entry"), selection.get("mode")
    scored = [f"{s['entry']}:{s['score']}" for s in selection.get("scores", [])
              if s.get("score", 0) > 0]
    if mode == "ambiguous":
        result.update(stage_reached="fallback",
                      reason="ambiguous suite entries tied: "
                      + ", ".join(selection.get("candidates", [])),
                      eliminated=scored)
        return result, False
    if mode == "fallback" or entry is None:
        result.update(stage_reached="fallback",
                      reason="no confident suite entry; use workbook-routing "
                      "shape table or figure-it-out",
                      eliminated=scored)
        return result, False
    workbook_name = entry_workbook(tools, entry)
    stage = "T1" if mode == "explicit" else "T2"
    result["eliminated"] = [s for s in scored if not s.startswith(entry + ":")]
    if workbook_name is None:
        result.update(stage_reached="fallback",
                      reason=f"suite entry {entry} has no playbook leg in registry")
        return result, False
    result.update(chosen=workbook_name, stage_reached=stage,
                  reason=f"suite entry {entry} ({mode}) registry playbook leg")
    return result, False


# --------------------------------------------------------------------------
# I/O
# --------------------------------------------------------------------------

def _load_router() -> Callable[[str], dict[str, Any]] | None:
    sys.path.insert(0, str(SCRIPT_DIR))
    try:
        import suite_route
        return suite_route.route_with_selection
    except Exception:  # noqa: BLE001 - any import failure means degraded
        return None
    finally:
        try:
            sys.path.remove(str(SCRIPT_DIR))
        except ValueError:
            pass


def locate_context(root: str | Path, phase: int) -> tuple[Path, Path]:
    """Return (phase_dir, context_path); raises Refusal on any violation."""
    root = Path(os.path.realpath(root))
    planning = root / ".planning"
    phases = planning / "phases"
    for part in (planning, phases):
        if os.path.islink(part):
            raise Refusal(f"refusing symlinked '{part.name}'")
    if not phases.is_dir():
        raise Refusal(f"phase {phase} directory missing", code=1)
    matches: list[os.DirEntry[str]] = []
    with os.scandir(phases) as it:
        for entry in it:
            m = PHASE_DIR_RE.match(entry.name)
            if m and int(m.group(1)) == phase:
                matches.append(entry)
    matches.sort(key=lambda e: e.name)
    if not matches:
        raise Refusal(f"phase {phase} directory missing", code=1)
    if len(matches) > 1:
        raise Refusal(f"phase {phase} is ambiguous: "
                      + ", ".join(e.name for e in matches))
    entry = matches[0]
    if entry.is_symlink():
        raise Refusal(f"refusing symlinked phase dir '{entry.name}'")
    if not entry.is_dir(follow_symlinks=False):
        raise Refusal(f"phase {phase} directory missing", code=1)
    phase_dir = Path(entry.path)
    real = Path(os.path.realpath(phase_dir))
    if real.parent != Path(os.path.realpath(phases)) or root not in real.parents:
        raise Refusal("phase dir escapes root")
    context = phase_dir / "CONTEXT.md"
    if os.path.islink(context):
        raise Refusal("refusing symlinked CONTEXT.md")
    if os.path.lexists(context) and not stat.S_ISREG(
            os.lstat(context).st_mode):
        raise Refusal("CONTEXT.md is not a regular file")
    return phase_dir, context


def read_context(context: Path) -> str:
    if not os.path.lexists(context):
        return ""
    if os.lstat(context).st_size > MAX_CONTEXT_BYTES:
        raise Refusal("CONTEXT.md exceeds size limit")
    return context.read_bytes().decode("utf-8", errors="surrogateescape")


def write_atomic(path: Path, text: str) -> bool:
    """Atomic replace; returns True when bytes changed, False when identical."""
    data = text.encode("utf-8", errors="surrogateescape")
    mode = None
    if os.path.lexists(path):
        if path.read_bytes() == data:
            return False
        mode = stat.S_IMODE(os.lstat(path).st_mode)
    fsio.atomic_write(path, data, mode=mode if mode is not None else 0o644)
    return True


def sync(root: str | Path, phase: int, workbook: str | None,
         prompt: str | None, registry: str | Path = DEFAULT_REGISTRY,
         doc: str | Path = DEFAULT_DOC) -> tuple[dict[str, Any], int]:
    """Run one sync. Returns (payload dict, exit code); raises Refusal."""
    phase_dir, context = locate_context(root, phase)
    text = read_context(context)
    tools, issue = (None, None)
    doc_text = ""
    router = None
    if workbook != "none":
        tools, issue = load_registry(registry)
        try:
            doc_text = Path(doc).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            doc_text = ""
        if workbook is None:
            router = _load_router()
    result, degraded = resolve(workbook, prompt, text, tools, issue, doc_text,
                               router)
    block = render_block(result)
    written = write_atomic(context, apply_block(text, block))
    payload: dict[str, Any] = dict(result)
    payload.update(
        context=str(context.relative_to(Path(os.path.realpath(root)))),
        degraded=degraded, phase=phase, written=written)
    return payload, (3 if degraded else 0)


def _error(message: str) -> None:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Write/replace the marked workbook block in a phase's "
        "CONTEXT.md; prints JSON to stdout.",
        epilog="Exit codes: 0 = block written or unchanged, 1 = phase dir "
        "missing, 2 = usage error / invalid name / symlink or path escape, "
        "3 = degraded (chosen none, reason recorded). "
        "--self-test exits 0 on pass, 1 on failure.",
    )
    parser.add_argument("--root", help="repo root containing .planning/")
    parser.add_argument("--phase", help="phase number (integer)")
    parser.add_argument("--workbook", default=None,
                        help="workbook NAME, or 'none'; omit for autonomous routing")
    parser.add_argument("--prompt", default=None,
                        help="task text for autonomous routing "
                        "(default: phase CONTEXT.md text)")
    parser.add_argument("--registry", default=str(DEFAULT_REGISTRY),
                        help="registry tools.json override (testing)")
    parser.add_argument("--self-test", action="store_true",
                        help="run the built-in tempfile-fixture self-test")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if not args.root or args.phase is None:
        parser.error("--root and --phase are required")
    if not PHASE_ARG_RE.match(args.phase):
        _error("phase must be a non-negative integer")
        return 2
    if args.workbook is not None and args.workbook != "none" \
            and not NAME_RE.match(args.workbook):
        _error("workbook name must match ^[a-z0-9][a-z0-9_-]{0,40}$ or be 'none'")
        return 2
    if "\x00" in args.root or not os.path.isdir(args.root):
        _error("root does not exist or is not a directory")
        return 2
    try:
        payload, code = sync(args.root, int(args.phase), args.workbook,
                             args.prompt, registry=args.registry)
    except Refusal as exc:
        _error(str(exc))
        return exc.code
    except OSError as exc:
        _error(f"I/O error: {exc.strerror or exc.__class__.__name__}")
        return 2
    print(json.dumps(payload, indent=2, sort_keys=True))
    return code


# --------------------------------------------------------------------------
# Self-test
# --------------------------------------------------------------------------

def _self_test() -> int:
    failures: list[str] = []

    def expect(cond: object, label: str) -> None:
        if not cond:
            failures.append(label)
            print(f"FAIL: {label}", file=sys.stderr)

    block = render_block({"chosen": "feature", "stage_reached": "explicit",
                          "reason": "r", "eliminated": [], "issues": []})
    one = apply_block("# Ctx\nbody", block)
    expect(one.startswith("# Ctx\nbody\n\n" + BEGIN), "append keeps prefix")
    expect(apply_block(one, block) == one, "idempotent apply")
    hostile = f"x {BEGIN} y\n{END}\n"
    expect(find_block(hostile) is None, "mid-file markers are not a block")
    expect(apply_block(hostile, block).startswith(hostile), "hostile preserved")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        phase = root / ".planning" / "phases" / "02-beta"
        phase.mkdir(parents=True)
        script = Path(__file__).resolve()

        def run(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run([sys.executable, str(script), *args],
                                  capture_output=True, text=True, check=False)

        base = ["--root", str(root), "--phase", "2"]
        first = run(*base, "--workbook", "feature")
        expect(first.returncode == 0, "explicit workbook exits 0")
        content = (phase / "CONTEXT.md").read_bytes()
        second = run(*base, "--workbook", "feature")
        expect(second.returncode == 0 and (phase / "CONTEXT.md").read_bytes()
               == content, "second run byte-identical")
        expect(run(*base, "--workbook", "../x").returncode == 2, "bad name exits 2")
        expect(run(*base, "--workbook", "no-such-book").returncode == 3,
               "unknown name exits 3")
        expect(run("--root", str(root), "--phase", "9",
                   "--workbook", "none").returncode == 1, "missing phase exits 1")
        expect(run(*base, "--workbook", "none").returncode == 0, "none exits 0")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
