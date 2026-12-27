#!/usr/bin/env python3
"""Diff-risk advice and recording in the Core flow (C2d, Substrate 40 F33 consumer, stdlib only).

At the post-execute seam the runner asks Substrate what changes of this shape have drawn at the phase-audit gate before (``diff_risk`` over the actual changed files), and records the summary. After the audit dispatch it records the outcome against the same shape (``diff_risk_record``), so the memory learns from this run. Paths are reduced to a coarse shape on the Substrate side and never stored there.

Opt-in, default off::

    GSD_SUBSTRATE_DIFF_RISK  ``on`` (trimmed, case-insensitive) enables both directions; any other value makes no call and runs no git command.
    GSD_SUBSTRATE_REPO       optional ``owner/name`` attached to a recording when set.
    SUBSTRATE_MCP_URL, bearer: read by substrate_client. Unconfigured is a degraded answer.

Substrate serves the tools only when its own ``SUBSTRATE_DIFF_RISK`` flag is on. Neither direction changes a phase's course: the advice is recorded, and strictness routing from it is a later change.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterator, Mapping

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import substrate_client  # noqa: E402

DIFF_RISK_ENV = "GSD_SUBSTRATE_DIFF_RISK"
REPO_ENV = "GSD_SUBSTRATE_REPO"
GATE = "phase-audit"
FILES_MAX = 500
_FILE_BYTES_MAX = 1_000_000


def enabled(environ: Mapping[str, str] | None = None) -> bool:
    env = os.environ if environ is None else environ
    return (env.get(DIFF_RISK_ENV) or "").strip().lower() == "on"


def _numstat_rows(output: str) -> Iterator[dict[str, Any]]:
    """Rows of ``git diff --numstat -z``: ``added\tdeleted\tpath\0``, or ``added\tdeleted\t\0old\0new\0`` for a rename."""
    fields = iter(output.split("\0"))
    for field in fields:
        parts = field.split("\t", 2)
        if len(parts) < 3:
            continue
        path = parts[2]
        if not path:
            next(fields, "")
            path = next(fields, "")
        additions = int(parts[0]) if parts[0].isdigit() else 0
        deletions = int(parts[1]) if parts[1].isdigit() else 0
        yield {"path": path, "additions": additions, "deletions": deletions}


def _untracked_paths(output: str) -> Iterator[str]:
    """The ``??`` paths of ``git status --porcelain -z``."""
    fields = iter(output.split("\0"))
    for field in fields:
        if field.startswith("?? "):
            yield field[3:]
        elif "R" in field[:2] or "C" in field[:2]:
            next(fields, "")  # the original path of a rename or copy


def _untracked_additions(root: Path, path: str) -> int:
    try:
        data = (root / path).read_bytes()[:_FILE_BYTES_MAX]
    except OSError:
        return 0
    return data.count(b"\n") or (1 if data else 0)


def changed_files(root: Path) -> list[dict[str, Any]]:
    """The worktree's changes against HEAD (tracked) plus untracked files, as diff_risk inputs. Never raises."""

    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}

    def run(*args: str) -> str:
        try:
            completed = subprocess.run(
                ["git", *args], cwd=str(root), env=env, capture_output=True, timeout=30, check=False
            )
        except (OSError, subprocess.SubprocessError):
            return ""
        # Lossless, so names differing only in non-UTF-8 bytes (or CR/LF) stay distinct files.
        return completed.stdout.decode("utf-8", "surrogateescape") if completed.returncode == 0 else ""

    files: dict[str, dict[str, Any]] = {
        row["path"]: row for row in _numstat_rows(run("diff", "--numstat", "-z", "HEAD"))
    }
    for path in _untracked_paths(run("status", "--porcelain", "-z", "--untracked-files=normal")):
        if path not in files:
            files[path] = {"path": path, "additions": _untracked_additions(root, path), "deletions": 0}
    return [
        {**files[path], "path": path.encode("utf-8", "surrogateescape").decode("utf-8", "backslashreplace")}
        for path in sorted(files)[:FILES_MAX]
    ]


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def advise(client: Any, files: list[dict[str, Any]], gate: str = GATE) -> dict[str, Any]:
    """Asks what this change shape has drawn at a gate. Never raises."""
    answer = client.degrade("diff_risk", {"files": files, "gate": gate})
    if not answer.ok:
        return {"status": "unavailable", "reason": answer.reason}
    reply = _dict(answer.reply)
    return {
        "status": "ok",
        "strictness": reply.get("strictness"),
        "basis": reply.get("basis"),
        "exact": _dict(reply.get("exact")),
        "baseline": _dict(reply.get("baseline")),
    }


def record(
    client: Any, files: list[dict[str, Any]], ref: str, outcome: str, environ: Mapping[str, str], gate: str = GATE
) -> dict[str, Any]:
    """Records one gate outcome on one change shape. Never raises."""
    arguments: dict[str, Any] = {"ref": ref, "gate": gate, "outcome": outcome, "files": files}
    repo = (environ.get(REPO_ENV) or "").strip()
    if repo:
        arguments["repo"] = repo
    answer = client.degrade("diff_risk_record", arguments)
    if answer.ok:
        return {
            "status": "recorded",
            "shape": _dict(answer.reply).get("shape"),
            "deduplicated": _dict(answer.reply).get("deduplicated"),
        }
    return {"status": "unavailable", "reason": answer.reason}


def advice_seam(
    point: str, root: Path, ref: str, environ: Mapping[str, str] | None = None, client: Any = None
) -> dict[str, Any] | None:
    """The advice verdict for one seam, or None when the feature is off (no git command, no call)."""
    env = os.environ if environ is None else environ
    if not enabled(env):
        return None
    files = changed_files(root)
    if not files:
        return {"point": point, "status": "no-changes"}
    if client is None:
        client = substrate_client.SubstrateClient.from_env(dict(env))
    return {"point": point, "files": len(files), **advise(client, files)}


def record_seam(
    point: str, outcome: str, root: Path, ref: str, environ: Mapping[str, str] | None = None, client: Any = None
) -> dict[str, Any] | None:
    """Records the audit outcome for one seam, or None when the feature is off. ``ref`` identifies the change (one observation per gate)."""
    env = os.environ if environ is None else environ
    if not enabled(env):
        return None
    files = changed_files(root)
    if not files:
        return {"point": point, "status": "no-changes"}
    if client is None:
        client = substrate_client.SubstrateClient.from_env(dict(env))
    return {"point": point, "outcome": outcome, **record(client, files, ref, outcome, env)}


class _Recording:
    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers
        self.calls: list[tuple[str, Any]] = []

    def degrade(self, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        self.calls.append((tool, arguments))
        return self.answers[tool]


_FILES = [{"path": "docs/a.md", "additions": 3, "deletions": 1}]


def _self_test() -> int:
    failures: list[str] = []

    def check(name: str, condition: bool) -> None:
        print(("PASS " if condition else "FAIL ") + name)
        if not condition:
            failures.append(name)

    rows = list(_numstat_rows("3\t1\tdocs/a.md\x001\t1\t\x00src/old.py\x00src/new.py\x00-\t-\timg.png\x00"))
    check("a numstat row parses", rows[0] == {"path": "docs/a.md", "additions": 3, "deletions": 1})
    check("a rename numstat row names the new path", rows[1]["path"] == "src/new.py")
    check("a binary numstat row counts as zero lines", rows[2] == {"path": "img.png", "additions": 0, "deletions": 0})
    on = {DIFF_RISK_ENV: "on"}
    rec = _Recording(
        {
            "diff_risk": substrate_client.Answer(
                True,
                {
                    "strictness": "strict",
                    "basis": "exact",
                    "exact": {"samples": 10, "rate": 0.7},
                    "baseline": {"samples": 50, "rate": 0.18},
                },
                False,
                None,
            )
        }
    )
    got = advise(rec, _FILES)
    check("advice is summarised", got["strictness"] == "strict" and got["exact"]["samples"] == 10)
    off = _Recording(
        {
            "diff_risk_record": substrate_client.Answer(
                True, {"shape": "xs|1|docs-only", "deduplicated": False}, False, None
            )
        }
    )
    check(
        "flag off records nothing",
        record_seam("phase-audit", "pass", Path("."), "core-phase-1", environ={}, client=off) is None
        and off.calls == [],
    )
    recorded = record(off, _FILES, "core-phase-1", "pass", on)
    check(
        "a recording carries ref, gate, outcome and files",
        recorded["status"] == "recorded" and off.calls[0][1]["gate"] == GATE and off.calls[0][1]["outcome"] == "pass",
    )
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Diff-risk advice and recording in the Core flow")
    parser.add_argument("--self-test", action="store_true")
    options = parser.parse_args(argv)
    if options.self_test:
        return _self_test()
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
