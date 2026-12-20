#!/usr/bin/env python3
"""Review-gate shortfalls into the Substrate verdict graph (C2a, Substrate 40 F26 consumer, stdlib only).

review_gate.py scores a PR body against the 5/5 evidence checklist. A run short of 5/5 records what it lacks as one Substrate finding (``verdict_record``, node_kind finding), so the trail crosses loops and PRs. A 5/5 run records nothing. The gate does not record fixes or re-reviews: a finding stays ``open`` in the graph until a later fix and re-review close it, which this module does not do yet.

Opt-in, default off::

    GSD_SUBSTRATE_VERDICTS  ``on`` (trimmed, case-insensitive) enables recording; any other value makes no call.
    GSD_SUBSTRATE_GRAPH_ID  optional: the Substrate loop graph the PR belongs to; attached to the finding when set.
    SUBSTRATE_MCP_URL, bearer: as substrate_client. A failed recording never changes the gate's result or exit code.

Only a PR can carry a finding: the run needs --live-pr and --repo. The finding's ref is derived from the repository, the PR number and a hash of the shortfall, so the same shortfall recorded twice is one finding (the graph treats a repeated ref as a no-op). The summary names checklist item ids and counts, never PR text.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
from pathlib import Path
from typing import Any, Mapping

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import substrate_client

VERDICTS_ENV = "GSD_SUBSTRATE_VERDICTS"
GRAPH_ENV = "GSD_SUBSTRATE_GRAPH_ID"
SEVERITY = "medium"
SUMMARY_MAX = 200
REF_MAX = 120


def enabled(environ: Mapping[str, str] | None = None) -> bool:
    env = os.environ if environ is None else environ
    return (env.get(VERDICTS_ENV) or "").strip().lower() == "on"


def shortfall(result: Mapping[str, Any]) -> list[str]:
    """What a run lacks, as fixed identifiers: checklist item ids and the two gate flags. Never text from the PR."""
    lacks = [f"missing:{item}" for item in result.get("missing") or []]
    lacks += [f"unchecked:{item}" for item in result.get("unchecked") or []]
    if result.get("checks_green") is False:
        lacks.append("checks:not-green")
    if result.get("head_sha_ok") is False:
        lacks.append("head:not-live")
    return lacks


def finding_args(result: Mapping[str, Any], repo: str, pr: int, graph: str | None) -> dict[str, Any] | None:
    """The verdict_record arguments for a shortfall, or None when the run is 5/5 with nothing lacking."""
    lacks = shortfall(result)
    if not lacks:
        return None
    digest = hashlib.sha256("|".join(sorted(lacks)).encode("utf-8")).hexdigest()[:12]
    ref = re.sub(r"[^A-Za-z0-9._-]", "-", f"review-gate-{repo}-{pr}-{digest}")[:REF_MAX]
    args: dict[str, Any] = {
        "node_kind": "finding",
        "ref": ref,
        "pr_url": f"https://github.com/{repo}/pull/{pr}",
        "severity": SEVERITY,
        "summary": f"review-evidence gate scored {result.get('score')}/5: {', '.join(lacks)}"[:SUMMARY_MAX],
    }
    if graph is not None:
        args["graph_id"] = graph
    return args


def record_run(result: Mapping[str, Any], *, repo: str | None, pr: int | None, environ: Mapping[str, str] | None = None, client: Any = None) -> dict[str, Any]:
    """Records the run's shortfall as a finding when enabled, and says what happened. Never raises."""
    env = os.environ if environ is None else environ
    if not enabled(env):
        return {"status": "off"}
    if repo is None or pr is None:
        return {"status": "no-pr"}
    args = finding_args(result, repo, pr, (env.get(GRAPH_ENV) or "").strip() or None)
    if args is None:
        return {"status": "clean"}
    if client is None:
        client = substrate_client.SubstrateClient.from_env(dict(env))
    answer = client.degrade("verdict_record", args)
    if answer.ok:
        return {"status": "recorded", "ref": args["ref"]}
    return {"status": "unavailable", "reason": answer.reason, "ref": args["ref"]}


class _Recording:
    def __init__(self, ok: bool) -> None:
        self.ok = ok
        self.calls: list[dict[str, Any]] = []

    def degrade(self, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        self.calls.append(arguments or {})
        return substrate_client.Answer(self.ok, {"ok": True} if self.ok else None, not self.ok, None if self.ok else "tool-disabled")


_SHORT = {"score": 3, "missing": ["tests"], "unchecked": ["lint"], "checks_green": None, "head_sha_ok": None}
_CLEAN = {"score": 5, "missing": [], "unchecked": [], "checks_green": True, "head_sha_ok": True}
_ON = {VERDICTS_ENV: "on", GRAPH_ENV: "ut-1"}


def _self_test() -> int:
    failures: list[str] = []

    def check(name: str, condition: bool) -> None:
        print(("PASS " if condition else "FAIL ") + name)
        if not condition:
            failures.append(name)

    off = _Recording(True)
    check("flag off makes no call", record_run(_SHORT, repo="o/r", pr=1, environ={}, client=off) == {"status": "off"} and off.calls == [])
    clean = _Recording(True)
    check("a 5/5 run records nothing", record_run(_CLEAN, repo="o/r", pr=1, environ=_ON, client=clean)["status"] == "clean" and clean.calls == [])
    rec = _Recording(True)
    first = record_run(_SHORT, repo="o/r", pr=1, environ=_ON, client=rec)
    again = record_run(_SHORT, repo="o/r", pr=1, environ=_ON, client=rec)
    check("a shortfall is one finding with a stable ref", first["status"] == "recorded" and again["ref"] == first["ref"])
    check("the finding names checklist ids, not PR text", "missing:tests" in rec.calls[0]["summary"] and rec.calls[0]["node_kind"] == "finding")
    check("the bound graph is attached", rec.calls[0].get("graph_id") == "ut-1")
    down = record_run(_SHORT, repo="o/r", pr=1, environ=_ON, client=_Recording(False))
    check("a refused recording is reported, not raised", down["status"] == "unavailable" and down["reason"] == "tool-disabled")
    check("no PR means no call", record_run(_SHORT, repo=None, pr=None, environ=_ON, client=rec)["status"] == "no-pr")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Review-gate shortfalls into the Substrate verdict graph")
    parser.add_argument("--self-test", action="store_true")
    options = parser.parse_args(argv)
    if options.self_test:
        return _self_test()
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
