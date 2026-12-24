#!/usr/bin/env python3
"""Emit a thermo-review slot plan from a branch scope; inventory only.

Slot planning only (E-P7, ``plugins/thermos/``): this script never runs
a review, never consults a model, and never fabricates a verdict.  It
books the parallel-subagent slots a thermo review needs, as a portable
plan a later worker task can execute:

    {"slots": [{"rubric": "correctness" | "security" | "maintainability",
                "surface": str, "assignee_kind": str,
                "packet_ref": str}, ...],
     "verdict_tsv_ref": str}

Rubric to surface mapping follows the two thermos skills:

* ``correctness`` and ``security`` -> ``thermo-nuclear-review``
  (bugs, breakages, security audit), assignee
  ``thermo-nuclear-review-subagent``;
* ``maintainability`` -> ``thermo-nuclear-code-quality-review``
  (structure, file-size growth, codebase health), assignee
  ``thermo-nuclear-code-quality-review-subagent``.

A valid scope yields exactly one slot per rubric -- three slots, each
rubric once.  A scope path that does not resolve to a regular file
under ``--repo`` (or an empty scope) fails closed: ``slots`` is empty,
``verdict_tsv_ref`` is ``null``, a ``thermo/scope-missing`` finding
names the unresolved paths (sorted), and the exit code is 1.  There is
never a bare "reviewed" claim: no slot plan exists unless every scope
path resolved.  Malformed input exits 2 with an error object on
stderr and no plan emitted.

Input is ``{branch_ref, scope_paths[]}`` from ``--input-file`` or the
``--branch-ref`` / ``--scope-path`` flags (not both).  Scope paths are
repo-relative regular files; the script inventories them only (no file
contents are read), de-duplicates them sorted, and derives every ref
from a SHA-256 of the canonical request, so output is deterministic:
JSON with sorted keys, no timestamps.  ``packet_ref`` names one slot's
packet (``thermo-slots/<rubric>:<digest12>``); ``verdict_tsv_ref``
names the one-TSV verdict file the planned review will produce
(``thermo-verdict:<digest12>.tsv``, shape per the ``show-me-your-work``
one-TSV convention).  Without ``--out`` the plan goes to stdout;
nothing else is written.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, TypeGuard

REQUEST_KEYS = {"branch_ref", "scope_paths"}
SCOPE_MISSING = "thermo/scope-missing"

# Fixed rubric order; each rubric is booked exactly once per valid plan.
RUBRIC_SLOTS = (
    (
        "correctness",
        "plugins/thermos/skills/thermo-nuclear-review/SKILL.md",
        "thermo-nuclear-review-subagent",
    ),
    (
        "security",
        "plugins/thermos/skills/thermo-nuclear-review/SKILL.md",
        "thermo-nuclear-review-subagent",
    ),
    (
        "maintainability",
        "plugins/thermos/skills/thermo-nuclear-code-quality-review/SKILL.md",
        "thermo-nuclear-code-quality-review-subagent",
    ),
)
RUBRICS = tuple(rubric for rubric, _surface, _assignee in RUBRIC_SLOTS)


def _is_str_list(value: object) -> TypeGuard[list[str]]:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def validate_request(data: object) -> dict[str, Any]:
    """Return a normalised request dict, or raise ValueError.

    ``branch_ref`` (non-empty str) and ``scope_paths`` (list of
    non-empty str) are required.  Unknown keys are rejected so no
    caller-supplied field is silently dropped.  An empty
    ``scope_paths`` list is well-formed but not a valid scope: it
    fails closed in :func:`build_slot_plan`, not here.
    """
    if not isinstance(data, dict):
        raise ValueError("request must be a JSON object")
    unknown = sorted(set(data) - REQUEST_KEYS)
    if unknown:
        raise ValueError(f"request has unknown keys: {', '.join(unknown)}")
    branch_ref = data.get("branch_ref")
    if not isinstance(branch_ref, str) or not branch_ref.strip():
        raise ValueError("request.branch_ref must be a non-empty string")
    scope_paths = data.get("scope_paths")
    if not _is_str_list(scope_paths) or any(not p.strip() for p in scope_paths):
        raise ValueError(
            "request.scope_paths must be a list of non-empty strings"
        )
    return {"branch_ref": branch_ref, "scope_paths": list(scope_paths)}


def _digest12(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]


def _resolve_scope(repo: Path, scope_paths: list[str]) -> tuple[list[str], list[str]]:
    """Split scope paths into (resolved, missing) repo-relative refs.

    A path resolves when it names a regular file inside ``repo``
    (relative refs resolve against ``repo``; refs escaping the repo,
    directories, and absent paths are missing).  Both lists hold
    sorted, de-duplicated repo-relative POSIX refs; missing refs keep
    the caller-supplied spelling so the finding names what was asked.
    """
    repo = repo.resolve()
    resolved: set[str] = set()
    missing: set[str] = set()
    for raw in scope_paths:
        candidate = Path(raw)
        path = candidate if candidate.is_absolute() else repo / candidate
        try:
            path.resolve(strict=False).relative_to(repo)
        except ValueError:
            missing.add(raw)
            continue
        if path.is_file():
            resolved.add(path.resolve().relative_to(repo).as_posix())
        else:
            missing.add(raw)
    return sorted(resolved), sorted(missing)


def build_slot_plan(data: object, repo: Path) -> dict[str, Any]:
    """Build the slot plan for a validated request against ``repo``.

    Valid scope: three slots (one per rubric, fixed order) plus a
    deterministic ``verdict_tsv_ref``.  Any unresolved scope path --
    or an empty scope -- fails closed: empty slots, ``null`` verdict
    ref, and one ``thermo/scope-missing`` finding.
    """
    request = validate_request(data)
    inventory, missing = _resolve_scope(repo, request["scope_paths"])

    if missing or not inventory:
        if missing:
            summary = "scope path does not resolve to a file: " + ", ".join(missing)
        else:
            summary = "scope_paths is empty"
        return {
            "slots": [],
            "verdict_tsv_ref": None,
            "findings": [
                {"id": SCOPE_MISSING, "summary": summary, "refs": missing}
            ],
        }

    slots = []
    for rubric, surface, assignee_kind in RUBRIC_SLOTS:
        packet_ref = "thermo-slots/{}:{}".format(
            rubric,
            _digest12(
                {
                    "branch_ref": request["branch_ref"],
                    "rubric": rubric,
                    "surface": surface,
                    "assignee_kind": assignee_kind,
                    "scope_paths": inventory,
                }
            ),
        )
        slots.append(
            {
                "rubric": rubric,
                "surface": surface,
                "assignee_kind": assignee_kind,
                "packet_ref": packet_ref,
            }
        )
    verdict_tsv_ref = "thermo-verdict:{}.tsv".format(
        _digest12(
            {
                "branch_ref": request["branch_ref"],
                "scope_paths": inventory,
            }
        )
    )
    return {"slots": slots, "verdict_tsv_ref": verdict_tsv_ref}


def _request_from_file(path: Path) -> dict[str, Any]:
    return validate_request(json.loads(path.read_text(encoding="utf-8")))


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "repo"
        (root / "src").mkdir(parents=True)
        (root / "src" / "a.py").write_text("a = 1\n", encoding="utf-8")
        (root / "src" / "b.py").write_text("b = 2\n", encoding="utf-8")
        request = {
            "branch_ref": "feat/fixture",
            "scope_paths": ["src/b.py", "src/a.py"],
        }

        plan = build_slot_plan(request, root)
        expect(
            [slot["rubric"] for slot in plan["slots"]] == list(RUBRICS)
            and len({slot["rubric"] for slot in plan["slots"]}) == 3,
            "valid: all three rubrics exactly once",
        )
        expect(
            all(
                slot["surface"] and slot["assignee_kind"] and slot["packet_ref"]
                for slot in plan["slots"]
            )
            and len({slot["packet_ref"] for slot in plan["slots"]}) == 3,
            "valid: every slot carries surface, assignee, distinct packet_ref",
        )
        expect(
            plan["verdict_tsv_ref"].endswith(".tsv"),
            "valid: verdict_tsv_ref names the verdict TSV",
        )
        expect(
            build_slot_plan(request, root) == plan
            and build_slot_plan(
                dict(request, scope_paths=["src/a.py", "src/a.py", "src/b.py"]),
                root,
            )
            == plan,
            "valid: deterministic, scope order and duplicates ignored",
        )
        expect(
            json.loads(json.dumps(plan)) == plan,
            "valid: json round-trip unchanged",
        )

        dangling = {
            "branch_ref": "feat/fixture",
            "scope_paths": ["src/a.py", "src/gone.py"],
        }
        failed = build_slot_plan(dangling, root)
        expect(
            failed["slots"] == [] and failed["verdict_tsv_ref"] is None,
            "missing: fails closed with empty slots and no verdict ref",
        )
        expect(
            failed["findings"]
            == [
                {
                    "id": SCOPE_MISSING,
                    "summary": (
                        "scope path does not resolve to a file: src/gone.py"
                    ),
                    "refs": ["src/gone.py"],
                }
            ],
            "missing: thermo/scope-missing finding names the path",
        )
        empty = build_slot_plan(
            {"branch_ref": "feat/fixture", "scope_paths": []}, root
        )
        expect(
            empty["slots"] == []
            and empty["findings"][0]["id"] == SCOPE_MISSING,
            "empty scope: fails closed with finding",
        )

        request_path = root / "request.json"
        request_path.write_text(json.dumps(request), encoding="utf-8")
        ok_proc = subprocess.run(
            [
                sys.executable,
                str(script),
                "--repo",
                str(root),
                "--input-file",
                str(request_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(ok_proc.returncode == 0, "cli-valid: exits 0")
        expect(
            json.loads(ok_proc.stdout) == plan,
            "cli-valid: stdout plan matches build_slot_plan",
        )

        dangling_path = root / "dangling.json"
        dangling_path.write_text(json.dumps(dangling), encoding="utf-8")
        fail_proc = subprocess.run(
            [
                sys.executable,
                str(script),
                "--repo",
                str(root),
                "--input-file",
                str(dangling_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(fail_proc.returncode == 1, "cli-missing: exits 1")
        expect(
            json.loads(fail_proc.stdout)["slots"] == [],
            "cli-missing: stdout slots empty, never a reviewed claim",
        )

    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Emit a thermo-review slot plan from a branch scope.",
    )
    parser.add_argument(
        "--repo",
        default=".",
        help="repository root scope paths resolve against (default: cwd)",
    )
    parser.add_argument(
        "--input-file",
        default=None,
        help="JSON request file {branch_ref, scope_paths[]}",
    )
    parser.add_argument("--branch-ref", default=None)
    parser.add_argument("--scope-path", action="append", default=[])
    parser.add_argument(
        "--out",
        default=None,
        help="write the plan to this file instead of stdout",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run the built-in tempfile-fixture self-test",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    try:
        flag_request = args.branch_ref is not None or bool(args.scope_path)
        if flag_request and args.input_file:
            raise ValueError(
                "pass either --input-file or request flags, not both"
            )
        if flag_request:
            data: object = {
                "branch_ref": args.branch_ref,
                "scope_paths": args.scope_path,
            }
        elif args.input_file:
            data = _request_from_file(Path(args.input_file))
        else:
            raise ValueError(
                "pass --input-file or request flags (--branch-ref, "
                "--scope-path, ...)"
            )
        plan = build_slot_plan(data, Path(args.repo))
    except (OSError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}, sort_keys=True), file=sys.stderr)
        return 2

    text = json.dumps(plan, indent=2, sort_keys=True) + "\n"
    if args.out:
        out_path = Path(args.out)
        if out_path.parent != Path(""):
            out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(text)
    return 1 if plan.get("findings") else 0


if __name__ == "__main__":
    sys.exit(main())
