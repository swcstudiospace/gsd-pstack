#!/usr/bin/env python3
"""Review-gate shortfalls into the Substrate verdict graph (C2a, Substrate 40 F26 consumer, stdlib only).

review_gate.py scores a PR body against the 5/5 evidence checklist. A run short of 5/5 records what it lacks as one Substrate finding (``verdict_record``, node_kind finding), so the trail crosses loops and PRs. Findings a later run's evidence now answers are closed with a fix and a re-review (resolved or unresolved by item), so a 5/5 run records no new finding but does close what it satisfies. The gate does not record fixes or re-reviews: a finding stays ``open`` in the graph until a later fix and re-review close it, which this module does not do yet.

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

import substrate_client  # noqa: E402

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


_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_LACK_RE = re.compile(r"(missing|unchecked):([A-Za-z0-9][A-Za-z0-9_-]*)")


def _lacks_of(summary: object) -> set[str]:
    """The shortfall identifiers a recorded finding's summary names. A summary at the size cap may be truncated, so its last match is dropped."""
    if not isinstance(summary, str) or not summary:
        return set()
    hits = _LACK_RE.findall(summary)
    lacks = {f"{kind}:{item}" for kind, item in hits}
    if "checks:not-green" in summary:
        lacks.add("checks:not-green")
    if "head:not-live" in summary:
        lacks.add("head:not-live")
    if hits and len(summary) >= SUMMARY_MAX:
        lacks.discard(f"{hits[-1][0]}:{hits[-1][1]}")
    return lacks


def _ref_for(prefix: str, repo: str, pr: int, suffix: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "-", f"{prefix}-{repo}-{pr}-{suffix}")[:REF_MAX]


def record_run(
    result: Mapping[str, Any],
    *,
    repo: str | None,
    pr: int | None,
    head_sha: str | None = None,
    environ: Mapping[str, str] | None = None,
    client: Any = None,
) -> dict[str, Any]:
    """Records the run: the current shortfall as a finding, then a fix and re-review for the findings this run's evidence now answers. Never raises."""
    env = os.environ if environ is None else environ
    if not enabled(env):
        return {"status": "off"}
    if repo is None or pr is None:
        return {"status": "no-pr"}
    if client is None:
        client = substrate_client.SubstrateClient.from_env(dict(env))
    graph = (env.get(GRAPH_ENV) or "").strip() or None
    pr_url = f"https://github.com/{repo}/pull/{pr}"
    args = finding_args(result, repo, pr, graph)
    recorded_ref = None
    if args is not None:
        answer = client.degrade("verdict_record", args)
        if not answer.ok:
            return {"status": "unavailable", "reason": answer.reason, "ref": args["ref"]}
        recorded_ref = args["ref"]
    trace = client.degrade("verdict_trace", {"pr_url": pr_url})
    if not trace.ok:
        return {"status": "recorded" if recorded_ref else "clean", "ref": recorded_ref, "trace": "unavailable"}
    reply = trace.reply if isinstance(trace.reply, dict) else {}
    nodes = [node for node in reply.get("nodes") or [] if isinstance(node, dict)]
    findings = [node for node in nodes if node.get("node_kind") == "finding" and node.get("pr_url") == pr_url]
    current = set(shortfall(result))
    head_ok = isinstance(head_sha, str) and _SHA_RE.match(head_sha) is not None
    head12 = head_sha[:12] if head_ok and head_sha is not None else None

    def _satisfied(node: Mapping[str, Any]) -> bool:
        lacks = _lacks_of(node.get("summary"))
        return bool(lacks) and not (lacks & current)

    opens = [node for node in findings if node.get("status") == "open" and node.get("ref") != recorded_ref]
    awaiting = [node for node in findings if node.get("status") == "fixed"]
    fixable = [node for node in opens if _lacks_of(node.get("summary")) - current]
    fixed_refs: list[str] = []
    if fixable:
        suffix = (
            head12
            or hashlib.sha256("|".join(sorted(str(node.get("ref")) for node in fixable)).encode("utf-8")).hexdigest()[
                :12
            ]
        )
        fix_args: dict[str, Any] = {
            "node_kind": "fix",
            "ref": _ref_for("review-gate-fix", repo, pr, suffix),
            "pr_url": pr_url,
            "fixes": [str(node["ref"]) for node in fixable],
        }
        if head_ok:
            fix_args["change"] = head_sha
        if graph is not None:
            fix_args["graph_id"] = graph
        if client.degrade("verdict_record", fix_args).ok:
            fixed_refs = [str(node["ref"]) for node in fixable]
    judged = {str(node["ref"]): node for node in awaiting}
    judged.update({str(node["ref"]): node for node in fixable if str(node["ref"]) in fixed_refs})
    rereviewed: list[str] = []
    for outcome, refs in (
        ("resolved", sorted(ref for ref, node in judged.items() if _satisfied(node))),
        ("unresolved", sorted(ref for ref, node in judged.items() if not _satisfied(node))),
    ):
        if not refs:
            continue
        suffix = hashlib.sha256(("|".join(refs) + outcome + (head12 or "")).encode("utf-8")).hexdigest()[:12]
        rereview_args = {
            "node_kind": "rereview",
            "ref": _ref_for("review-gate-rereview", repo, pr, suffix),
            "pr_url": pr_url,
            "of": refs,
            "outcome": outcome,
        }
        if graph is not None:
            rereview_args["graph_id"] = graph
        if client.degrade("verdict_record", rereview_args).ok:
            rereviewed.extend(refs)
    return {
        "status": "recorded" if recorded_ref else "clean",
        "ref": recorded_ref,
        "fixed": fixed_refs,
        "rereviewed": rereviewed,
        "trace": "ok",
    }


class _Recording:
    def __init__(self, ok: bool, replies: dict[str, Any] | None = None) -> None:
        self.ok = ok
        self.replies = replies or {}
        self.calls: list[dict[str, Any]] = []

    def degrade(self, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        self.calls.append(arguments or {})
        reply = self.replies.get(tool, {"ok": True})
        return substrate_client.Answer(
            self.ok, reply if self.ok else None, not self.ok, None if self.ok else "tool-disabled"
        )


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
    check(
        "flag off makes no call",
        record_run(_SHORT, repo="o/r", pr=1, environ={}, client=off) == {"status": "off"} and off.calls == [],
    )
    clean = _Recording(True)
    clean_run = record_run(_CLEAN, repo="o/r", pr=1, environ=_ON, client=clean)
    check(
        "a 5/5 run with no open findings records no finding",
        clean_run["status"] == "clean" and all("node_kind" not in call for call in clean.calls),
    )
    old = {
        "node_kind": "finding",
        "ref": "review-gate-o-r-1-old",
        "status": "open",
        "pr_url": "https://github.com/o/r/pull/1",
        "summary": "review-evidence gate scored 3/5: missing:tests, unchecked:lint",
    }
    closing = _Recording(True, {"verdict_trace": {"nodes": [old]}})
    closed = record_run(_CLEAN, repo="o/r", pr=1, head_sha="a" * 40, environ=_ON, client=closing)
    kinds = [call.get("node_kind") for call in closing.calls]
    check(
        "a satisfying run fixes then re-reviews resolved",
        closed["fixed"] == ["review-gate-o-r-1-old"]
        and closed["rereviewed"] == ["review-gate-o-r-1-old"]
        and kinds[-2:] == ["fix", "rereview"]
        and closing.calls[-1].get("outcome") == "resolved",
    )
    rec = _Recording(True)
    first = record_run(_SHORT, repo="o/r", pr=1, environ=_ON, client=rec)
    again = record_run(_SHORT, repo="o/r", pr=1, environ=_ON, client=rec)
    check(
        "a shortfall is one finding with a stable ref", first["status"] == "recorded" and again["ref"] == first["ref"]
    )
    check(
        "the finding names checklist ids, not PR text",
        "missing:tests" in rec.calls[0]["summary"] and rec.calls[0]["node_kind"] == "finding",
    )
    check("the bound graph is attached", rec.calls[0].get("graph_id") == "ut-1")
    down = record_run(_SHORT, repo="o/r", pr=1, environ=_ON, client=_Recording(False))
    check(
        "a refused recording is reported, not raised",
        down["status"] == "unavailable" and down["reason"] == "tool-disabled",
    )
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
