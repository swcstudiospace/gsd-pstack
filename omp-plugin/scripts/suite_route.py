#!/usr/bin/env python3
"""Deterministic autonomous suite router for the gsd-poteto skill.

The entry table below mirrors EXACTLY the Suite selection table in
``omp-plugin/skills/gsd-poteto/SKILL.md`` (section "Suite selection
(agent-autonomous)"), plus the ``ralph-milestone`` milestone-as-goal entry:
a task phrased as executing all remaining milestone phases autonomously
routes to ``ralph-milestone``. Entry contracts (workbook coupling and
done-checks) live in ``omp-plugin/docs/command-suite.md``; workbook
fallbacks live in ``omp-plugin/docs/workbook-routing.md``.

Usage:
    suite_route.py "task text here" [--json]
    suite_route.py --shape ralph-debug [--json]
    suite_route.py --self-test

Selection is by keyword scoring against patterns taken from the task
shapes in that table. Ties break by the fixed PRIORITY order below, which
encodes the watch-vs-land precedence from workbook-routing.md and
command-suite.md: a task that includes landing/merging wins ci-ship over
watch-only/phase-execution entries. Below the confidence threshold the
router reports the ``fallback`` entry.

Exit codes: 0 = entry selected, 1 = fallback / no confident match,
2 = usage error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any

# --------------------------------------------------------------------------
# Entry table: mirrors the Suite selection table in
# omp-plugin/skills/gsd-poteto/SKILL.md EXACTLY (task shape -> suite entry),
# in table order, with ralph-milestone inserted before lifecycle.
# Each entry: key, shape (SKILL.md row text), workbook, done_check,
# patterns = list of (regex, weight) scored case-insensitively.
# --------------------------------------------------------------------------

_ENTRIES = [
    {
        "entry": "ralph-exec",
        "shape": "Failing phase work unit, unattended run to completion",
        "workbook": "command-suite.md#ralph-exec (gsd-execute-phase unattended loop)",
        "done_check": "scratchpad shows terminal iteration; no incomplete plans remain (or only selected scope done, remainder reported open); promise emitted only on genuine completion",
        "patterns": [
            (r"failing phase work unit", 4),
            (r"unattended.*run to completion", 4),
            (r"execute every plan in one .*phase", 4),
            (r"phase execution.*unattended", 3),
            (r"\bunattended\b", 2),
            (r"run to completion", 2),
        ],
    },
    {
        "entry": "ralph-debug",
        "shape": "Root-cause debugging with persistent state",
        "workbook": "command-suite.md#ralph-debug (gsd-debug bounded loop)",
        "done_check": "root cause evidenced by a run; fix (unless --diagnose) re-proves the failing run now passes; interrogate findings each carry command + output or entry reports no verified findings",
        "patterns": [
            (r"root[-\s]?cause debugging", 5),
            (r"\bdebug(ging)?\b", 3),
            (r"persistent (debug|state)", 3),
            (r"repro.*(fail|bug|debug)", 2),
        ],
    },
    {
        "entry": "ci-ship",
        "shape": "PR checks red inside ship flow",
        "workbook": "command-suite.md#ci-ship (shipping playbook; watch-vs-land: landing wins)",
        "done_check": "gh pr checks shows the full attached set green; failure summary + fixes in iteration order reported; PR URL recorded",
        "patterns": [
            (r"pr checks? (are )?(red|failing|failed)", 5),
            (r"\bchecks? red\b", 4),
            (r"ship flow", 4),
            (r"watch.*(ci|pr).*and.*(land|merge|ship)", 5),
            (r"\bci\b.*\b(ship|land|merge|green)", 3),
            (r"\b(land|landing|merge|merging|ship)\b.*\b(pr|stack|branch)", 3),
            (r"\blanding\b|\bmerging\b", 2),
            (r"watch(ing)?\b.*\b(ci|checks?)\b", 1),
        ],
    },
    {
        "entry": "review-fix",
        "shape": "Review findings to fix",
        "workbook": "command-suite.md#review-fix (gsd-code-review)",
        "done_check": "{phase}-REVIEW.md written with severity findings; every kept finding run-proven; deletion/encoding/open-work counts reported; --auto loop terminated at cap or green with next action stated",
        "patterns": [
            (r"review findings", 5),
            (r"\breview\b.*\bfindings?\b", 4),
            (r"fix(ing)? (the )?review", 4),
            (r"code review.*(fix|findings)", 3),
            (r"comment debt", 2),
        ],
    },
    {
        "entry": "plan-forge",
        "shape": "Phase needs a detailed, verifiable plan before build",
        "workbook": "command-suite.md#plan-forge (gsd-plan-phase)",
        "done_check": "PLAN.md written with an explicit verification loop; architect sketches recorded and picked shape justified in one line; arena run only when contested; every unresolved question listed",
        "patterns": [
            (r"detailed,? verifiable plan", 5),
            (r"needs? a .*plan before build", 4),
            (r"\bplan[-\s]?phase\b", 4),
            (r"\bverifiable plan\b", 3),
            (r"\bplan\b.*\bbefore build\b", 3),
            (r"create .*plan for phase", 3),
        ],
    },
    {
        "entry": "spec-sharpen",
        "shape": "Ambiguous or untestable spec needing sharpened acceptance criteria",
        "workbook": "command-suite.md#spec-sharpen (gsd-spec-phase)",
        "done_check": "SPEC.md present with measurable done criteria and an external proof per criterion; ambiguity score before/after recorded; remaining unknowns named, none silently decided",
        "patterns": [
            (r"ambiguous.*spec", 5),
            (r"untestable spec", 5),
            (r"\bspec[-\s]?phase\b", 4),
            (r"sharpen.*(acceptance|spec|criteria)", 4),
            (r"acceptance criteria", 2),
            (r"\bambiguous\b", 2),
        ],
    },
    {
        "entry": "execute-wave",
        "shape": "Phase build as an ordered execution wave",
        "workbook": "command-suite.md#execute-wave (gsd-execute-phase wave)",
        "done_check": "every in-wave plan executed or explicitly reported open; lane conflicts listed with resolutions; aggregate report under .gsd/execute-wave/; verify-work handoff named",
        "patterns": [
            (r"ordered execution wave", 5),
            (r"phase build as .*wave", 4),
            (r"execution wave", 4),
            (r"execute.*wave", 3),
            (r"\bwave\b.*\bplan", 3),
        ],
    },
    {
        "entry": "verify-uat",
        "shape": "Built work needing end-to-end verification / UAT against the real artifact",
        "workbook": "command-suite.md#verify-uat (gsd-verify-work)",
        "done_check": "one verdict per claim, each backed by a rerun-able command or artifact; INCONCLUSIVE and human_needed items listed explicitly, never counted as passes; no claim verified by recap alone",
        "patterns": [
            (r"built work needing .*verification", 4),
            (r"verify.*against the real artifact", 4),
            (r"end-to-end verification", 4),
            (r"\bverif(y|ication)\b.*\breal artifact\b", 4),
            (r"verify[-\s]?work\b", 4),
            (r"\buat\b", 3),
        ],
    },
    {
        "entry": "audit-sweep",
        "shape": "Milestone or phase needing an audit sweep for gaps and unverified items",
        "workbook": "command-suite.md#audit-sweep (gsd-audit-milestone / gsd-audit-uat)",
        "done_check": "phase-by-phase UAT table with no item unclassified; every stale-doc or blast-radius claim run-proven or marked open; TSV log complete; human test plan ordered by risk",
        "patterns": [
            (r"audit sweep", 5),
            (r"\baudit[-\s]?uat\b", 5),
            (r"audit.*(gaps|unverified|outstanding)", 4),
            (r"milestone.*audit", 3),
        ],
    },
    {
        "entry": "secure-gate",
        "shape": "Security review gate before ship",
        "workbook": "command-suite.md#secure-gate (gsd-secure-phase)",
        "done_check": "every named mitigation has a verified/failed/open row with evidence; thermo findings each run-proven or dropped with reason; gate verdict (pass/blocked) stated, never waived by the worker",
        "patterns": [
            (r"security review gate", 5),
            (r"security.*gate before ship", 5),
            (r"secure[-\s]?phase", 4),
            (r"\bsecurity\b.*\bgate\b", 3),
            (r"threat mitigation", 3),
        ],
    },
    {
        "entry": "docs-verify",
        "shape": "Docs needing verification against implemented behavior",
        "workbook": "command-suite.md#docs-verify (gsd-docs-update)",
        "done_check": "claim table under .gsd/docs-verify/ accounts for every factual claim touched; no new unverified claim introduced; doc links resolve; --verify-only runs leave docs byte-identical",
        "patterns": [
            (r"\bdocs?\b.*\bverif", 4),
            (r"\bdocs?\b.*against implemented", 4),
            (r"docs[-\s]?update", 4),
            (r"verify.*\bdocs?\b", 3),
            (r"\bdocumentation\b.*\bverif", 3),
            (r"\bdocs?\b", 2),
        ],
    },
    {
        "entry": "ui-contract",
        "shape": "UI work needing a design contract before frontend build",
        "workbook": "command-suite.md#ui-contract (gsd-ui-phase)",
        "done_check": "UI-SPEC.md covers every in-scope surface and state; each claim either observed on the real surface or listed INCONCLUSIVE; accessibility requirements stated as checkable lines",
        "patterns": [
            (r"\bui\b.*\bdesign contract\b", 5),
            (r"design contract before .*frontend", 4),
            (r"ui[-\s]?phase", 4),
            (r"\bui[-\s]?spec\b", 4),
            (r"\bui\b.*\bfrontend build\b", 3),
            (r"\bui work\b", 3),
            (r"\bui\b", 2),
        ],
    },
    {
        "entry": "spike-prototype",
        "shape": "Throwaway spike or prototype to settle a fork in the road",
        "workbook": "command-suite.md#spike-prototype (gsd-spike) / playbooks/prototype.md",
        "done_check": "the named decision is answered with captured evidence (screenshots or run output), not opinion; recommendation stated; production tree untouched",
        "patterns": [
            (r"throwaway (spike|prototype)", 5),
            (r"fork in the road", 4),
            (r"\bprototype\b.*\bsettle", 3),
            (r"\bspike\b", 3),
            (r"\bprototype to\b", 2),
        ],
    },
    {
        "entry": "quick-fanout",
        "shape": "Small bounded task best fanned out to parallel workers",
        "workbook": "command-suite.md#quick-fanout (gsd-quick-batch)",
        "done_check": "every catalog task has an outcome row; merged result re-verified; failed or blocked tasks listed with next action; batch state resumable",
        "patterns": [
            (r"fanned out to parallel", 5),
            (r"quick[-\s]?batch", 4),
            (r"small bounded task", 3),
            (r"parallel workers", 2),
            (r"fan[-\s]?out", 2),
        ],
    },
    {
        "entry": "learn-close",
        "shape": "Phase or milestone closeout capturing learnings",
        "workbook": "command-suite.md#learn-close (gsd-extract-learnings)",
        "done_check": "every promoted learning names its edit target and status (applied or proposed); AGENTS.md edits by the single updater only; phase artifacts needed to audit each learning are cited",
        "patterns": [
            (r"capturing learnings", 5),
            (r"\bcloseout\b.*\blearnings?\b", 4),
            (r"extract[-\s]?learnings", 4),
            (r"milestone closeout", 3),
            (r"\blearnings?\b", 2),
            (r"phase closeout", 2),
        ],
    },
    {
        "entry": "resume-pickup",
        "shape": "Resuming interrupted work / session pickup",
        "workbook": "command-suite.md#resume-pickup (gsd-resume-work) / playbooks/session-pickup.md",
        "done_check": "every thread carries a live-verified status tag; the next action is named; pending operator calls are listed; no thread is reported done on history alone",
        "patterns": [
            (r"resuming interrupted", 5),
            (r"session pickup", 5),
            (r"pick up.*(interrupted|prior session|where.*left off)", 4),
            (r"interrupted work", 3),
            (r"continue interrupted", 3),
            (r"resume[-\s]?work", 3),
        ],
    },
    {
        "entry": "ui-review-loop",
        "shape": "Retroactive UI audit",
        "workbook": "command-suite.md#ui-review-loop (gsd-ui-review)",
        "done_check": "{phase}-UI-REVIEW.md carries a 1-4 grade per pillar; every in-scope surface/state covered or listed INCONCLUSIVE; each grade backed by a capture; contract divergences named line by line",
        "patterns": [
            (r"retroactive.*\bui\b.*\baudit\b", 5),
            (r"ui[-\s]?review", 5),
            (r"\b6-pillar\b", 4),
            (r"visual audit", 4),
            (r"retroactive.*visual", 3),
            (r"\bui\b.*\baudit\b", 3),
        ],
    },
    {
        "entry": "code-review-deep",
        "shape": "Deep maintainability review of phase diff",
        "workbook": "command-suite.md#code-review-deep (gsd-code-review --depth=deep)",
        "done_check": "{phase}-REVIEW.md with deep severity-classified findings; 1k-line/spaghetti/code-judo checks reported found-or-none; each finding names file/lines plus simpler structure; fix handoff to review-fix named, no edits made",
        "patterns": [
            (r"deep maintainability review", 5),
            (r"maintainability.*review", 4),
            (r"thermo[-\s]?nuclear", 5),
            (r"code[-\s]judo", 4),
            (r"deep code (quality|review)", 4),
            (r"code[-\s]?review.*\bdeep\b", 4),
            (r"\bmaintainability\b.*\bdeep\b", 3),
        ],
    },
    {
        "entry": "phase-undo",
        "shape": "Roll back a phase safely",
        "workbook": "command-suite.md#phase-undo (gsd-undo)",
        "done_check": "every listed commit reverted with its revert commit cited (or stop reason reported); dependency check recorded; tree clean or wip commit named; resume note present; no history rewritten, no force-push",
        "patterns": [
            (r"roll back a phase", 5),
            (r"\bphase[-\s]?undo\b", 5),
            (r"safe(ly)? revert.*phase", 4),
            (r"revert.*phase manifest", 4),
            (r"\bundo\b.*\bphase\b", 3),
            (r"roll back.*safely", 3),
        ],
    },
    {
        "entry": "eval-audit",
        "shape": "Audit AI phase eval coverage",
        "workbook": "command-suite.md#eval-audit (gsd-eval-review)",
        "done_check": "EVAL-REVIEW.md present with score and verdict; every AI-SPEC eval claim classified implemented-and-evidenced/implemented-unproven/missing; each gap has a remediation step; no eval counted as run without rerun-able evidence",
        "patterns": [
            (r"eval[-\s]?review", 5),
            (r"audit.*eval.*coverage", 5),
            (r"\beval\b.*\bcoverage\b", 4),
            (r"evaluation coverage", 4),
            (r"\bAI[-\s]?SPEC\b", 3),
            (r"audit.*AI phase", 3),
        ],
    },
    {
        "entry": "ralph-milestone",
        "shape": "Milestone-as-goal: execute all remaining milestone phases autonomously (discuss -> plan -> execute per phase)",
        "workbook": "command-suite.md#ralph-milestone (gsd-poteto: all remaining milestone phases)",
        "done_check": "every remaining milestone phase discussed, planned, executed and verified in order; milestone audit/complete/cleanup done or open items reported; STATE.md and ROADMAP.md updated per phase",
        "patterns": [
            (r"execute all remaining milestone", 5),
            (r"all remaining milestone phases", 5),
            (r"all remaining phases", 4),
            (r"remaining milestone phases?.*\b(autonomously|poteto|run|execute)", 4),
            (r"\bmilestone\b.*\bautonomously\b", 4),
            (r"run (the )?milestone\b.*\b(to completion|autonomously|all phases)", 4),
            (r"\bmilestone phases?\b.*\bdiscuss.*plan.*execute\b", 4),
            (r"\bmilestone\b.*\b(all phases|every phase|remaining)\b", 3),
            (r"\bpoteto\b.*\bmilestone\b", 3),
        ],
    },
    {
        "entry": "lifecycle",
        "shape": "Lifecycle status, run, resume, audit, or help operation",
        "workbook": "command-suite.md#Root lifecycle mapping (gsd-progress / gsd-stats / gsd-autonomous / gsd-resume-work / gsd-audit-milestone / gsd-help)",
        "done_check": "the named lifecycle operation is reported from live state (status/run/resume/audit/help) with no new user syntax introduced",
        "patterns": [
            (r"gsd-(progress|stats|autonomous|resume-work|audit-milestone|help)\b", 5),
            (r"lifecycle (status|operation|run|resume|audit|help)", 5),
            (r"\b(status|help|progress)\b.*\blifecycle\b", 4),
            (r"project status", 3),
            (r"help operation", 3),
        ],
    },
    {
        "entry": "fallback",
        "shape": "Anything else",
        "workbook": "workbook-routing.md Autonomous workbook selection (playbook by shape, else figure-it-out)",
        "done_check": "a workbook playbook is matched by task shape, or figure-it-out is used for large/cross-cutting/unattended work no playbook fits",
        "patterns": [],
    },
]

# Fixed tie-break priority (earlier wins). Encodes watch-vs-land precedence
# (landing/merging -> ci-ship beats watch-only and ralph-exec) and puts
# specific goal phrases (ralph-milestone) and gates ahead of the generic
# lifecycle words (status/resume/audit/help) that overlap them.
PRIORITY = [
    "ralph-milestone",
    "ci-ship",
    "ralph-debug",
    "secure-gate",
    "code-review-deep",
    "review-fix",
    "spec-sharpen",
    "plan-forge",
    "ui-review-loop",
    "ui-contract",
    "docs-verify",
    "spike-prototype",
    "eval-audit",
    "verify-uat",
    "audit-sweep",
    "execute-wave",
    "ralph-exec",
    "quick-fanout",
    "learn-close",
    "resume-pickup",
    "phase-undo",
    "lifecycle",
    "fallback",
]

CONFIDENCE_THRESHOLD = 2

_BY_ENTRY = {e["entry"]: e for e in _ENTRIES}
_PRIORITY_INDEX = {name: i for i, name in enumerate(PRIORITY)}
_COMPILED = {
    e["entry"]: [(re.compile(pat, re.IGNORECASE), w) for pat, w in e["patterns"]]
    for e in _ENTRIES
}
# The bare entry name in task text is the strongest literal signal.
for _name in _PRIORITY_INDEX:
    if _name != "fallback":
        _COMPILED[_name].append((re.compile(r"\b" + re.escape(_name) + r"\b"), 5))

ENTRY_KEYS = [e["entry"] for e in _ENTRIES]


def score_entry(text: str, entry: str) -> int:
    return sum(w for pat, w in _COMPILED[entry] if pat.search(text))


def route(text: str) -> tuple[dict[str, Any], int]:
    """Return (entry_dict, score) for task text; fallback when unconfident."""
    scored = [
        (score_entry(text, name), _PRIORITY_INDEX[name], name)
        for name in _PRIORITY_INDEX
        if name != "fallback"
    ]
    scored.sort(key=lambda t: (-t[0], t[1]))
    best_score, _idx, best_name = scored[0]
    if CONFIDENCE_THRESHOLD > best_score:
        return _BY_ENTRY["fallback"], best_score
    return _BY_ENTRY[best_name], best_score


def self_test() -> int:
    cases = [
        ("Execute all remaining milestone phases autonomously in Poteto style", "ralph-milestone"),
        ("Root-cause debugging with persistent state for this failing test", "ralph-debug"),
        ("debug this failing test with a reproduction", "ralph-debug"),
        ("Docs needing verification against implemented behavior", "docs-verify"),
        ("UI work needing a design contract before frontend build", "ui-contract"),
        ("PR checks are red inside the ship flow, land the stack", "ci-ship"),
        ("watch CI and land the PR", "ci-ship"),
        ("Ambiguous or untestable spec needing sharpened acceptance criteria", "spec-sharpen"),
        ("Retroactive UI audit of the implemented frontend against the UI-SPEC contract", "ui-review-loop"),
        ("Deep maintainability review of phase diff", "code-review-deep"),
        ("Roll back a phase safely", "phase-undo"),
        ("Audit AI phase eval coverage", "eval-audit"),
        ("write a haiku about autumn rain", "fallback"),
    ]
    failures = 0
    for text, expected in cases:
        entry, _score = route(text)
        ok = entry["entry"] == expected
        print(f"{'PASS' if ok else 'FAIL'}: {text!r} -> {entry['entry']} (expected {expected})")
        failures += 0 if ok else 1
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(allow_abbrev=False, description="Deterministic suite router mirroring the SKILL.md suite selection table.")
    parser.add_argument("task", nargs="*", help="task text to route")
    parser.add_argument("--shape", choices=ENTRY_KEYS, help="suite entry key directly")
    parser.add_argument("--json", action="store_true", dest="json_output", help="emit strict JSON")
    parser.add_argument("--self-test", action="store_true", help="run in-process fixture assertions")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.shape and args.task:
        parser.error("--shape and positional task text are mutually exclusive")
    if args.shape:
        entry, score = _BY_ENTRY[args.shape], None
    elif args.task and " ".join(args.task).strip():
        entry, score = route(" ".join(args.task))
    else:
        parser.error("task text or --shape KEY is required")
    matched = entry["entry"] != "fallback"
    if args.json_output:
        print(json.dumps({"entry": entry["entry"], "workbook": entry["workbook"], "done_check": entry["done_check"], "score": score, "matched": matched}, ensure_ascii=False))
    else:
        print(f"entry={entry['entry']}")
        print(f"workbook={entry['workbook']}")
        print(f"done_check={entry['done_check']}")
    return 0 if matched else 1


if __name__ == "__main__":
    sys.exit(main())