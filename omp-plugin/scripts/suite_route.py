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
    suite_route.py --explain "task text" [--log PATH]
    suite_route.py --shape ralph-debug --log PATH

Selection is by keyword scoring against patterns taken from the task
shapes in that table. Ties break by the fixed PRIORITY order below, which
encodes the watch-vs-land precedence from workbook-routing.md and
command-suite.md: a task that includes landing/merging wins ci-ship over
watch-only/phase-execution entries. Below the confidence threshold the
router reports the ``fallback`` entry.

``route_with_selection`` is the P4 selection API layered on the same
scoring: a bare entry name wins explicitly, a clear cue winner is
``autonomous``, an exact top-score tie is ``ambiguous`` (never
auto-picked), and a below-threshold top score is ``fallback``.
``append_selection_log`` appends each selection as one JSONL line; this
module is the sanctioned writer for the append-only
``.gsd/_dispatch/selections.jsonl`` ledger, which is distinct from the
single-writer ``.gsd/runs/<run_id>.json`` run records.

Exit codes: 0 = entry selected, 1 = fallback / no confident match,
2 = usage error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

# --------------------------------------------------------------------------
# Entry table: mirrors the Suite selection table in
# omp-plugin/skills/gsd-poteto/SKILL.md EXACTLY (task shape -> suite entry),
# in table order, with ralph-milestone inserted before lifecycle.
# Each entry: key, shape (SKILL.md row text), workbook, done_check,
# patterns = list of (regex, weight) scored case-insensitively, multiline.
# Chains of two or more ".*" are written ^(?=(.*?A))\1(?=(.*?B))\2.*?C:
# each lookahead is atomic, so a long line cannot backtrack polynomially.
# Lookarounds ARE atomic in both Python re and JS RegExp: once one succeeds,
# the engine never backtracks into it. Do not "simplify" these chains back to
# A.*B.*C: on an 8 KB line that version took 44 s, this one 0.33 s.
# ^ with MULTILINE anchors at every line start, and the leading .*? still
# lets a chain begin mid-line.
# Committing each cue to its first occurrence on the line loses no match: a
# later occurrence leaves only a subset of that same suffix for the cues
# after it.
# --------------------------------------------------------------------------

_ENTRIES: list[dict[str, Any]] = [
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
            (r"^(?=(.*?watch))\1(?=(.*?\b(?:ci|prs?)\b))\2(?=(.*?\band\b))\3.*?(?:land|merge|ship)", 5),
            (r"\bci\b.*\b(ship|land|merge|green)", 3),
            (r"\b(land|landing|merge|merging|ship)\b.*\b(prs?\b|stack|branch)", 3),
            (r"\blanding\b|\bmerging\b", 2),
            (r"watch(ing)?\b.*\b(ci|checks?)\b", 1),
            (r"\b(land|merge|ship)\b.*\b(pull request|to main|into main)\b", 4),
            (r"\bpull request\b.*\bchecks? (are )?(passing|green)\b", 3),
        ],
    },
    {
        "entry": "watch-pr",
        "shape": "Watch a PR/CI and report status without landing it",
        "workbook": "command-suite.md#watch-pr (babysit playbook; watch-only, never merges)",
        "done_check": "babysit mode declared first line; CI/PR status and merge-readiness reported from live checks; no merge performed",
        "patterns": [
            (r"^(?=(.*?watch))\1(?=(.*?\b(?:ci|prs?|checks?)\b))\2.*?(?:green|status)", 5),
            (r"(babysit|watch-only)", 4),
            (r"^(?=(.*?check))\1(?=(.*?\bpr status\b))\2.*?report", 3),
            (r"threads-only", 4),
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
            (r"\bforge\b[^\n.]{0,60}\bplan\b", 4),
            (r"\bbreak\b.*\b(phases|tasks)\b", 3),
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
        "entry": "discuss-forge",
        "shape": "Gather phase context through adaptive questioning before planning",
        "workbook": "command-suite.md#discuss-forge (gsd-discuss-phase)",
        "done_check": "CONTEXT.md exists for the named phase and names its decisions/open questions",
        "patterns": [
            (r"\bdiscuss[-\s]?phase\b", 5),
            (r"\bdiscuss\b.*\bphase\b", 4),
            (r"gather (the )?(phase )?context", 5),
            (r"\bcontext\b.*\bbefore planning\b", 4),
            (r"adaptive questioning", 4),
            (r"\bphase context\b", 3),
            (r"\bdiscuss\b.*\bbefore planning\b", 4),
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
            (r"\bsecurity audit\b", 4),
            (r"\b(security|auth)\b[^\n.]{0,80}\b(vulnerabilit\w*|threats?)\b", 3),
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
            (r"^(?=(.*?retroactive))\1(?=(.*?\bui\b))\2.*?\baudit\b", 5),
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
            (r"^(?=(.*?audit))\1(?=(.*?eval))\2.*?coverage", 5),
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
            (r"^(?=(.*?\bmilestone phases?\b))\1(?=(.*?\bdiscuss))\2(?=(.*?plan))\3.*?execute\b", 4),
            (r"\bmilestone\b.*\b(all phases|every phase|remaining)\b", 3),
            (r"\bpoteto\b.*\bmilestone\b", 3),
        ],
    },
    {
        "entry": "perf-issue",
        "shape": "Measured performance regression fix (latency/throughput vs baseline)",
        "workbook": "command-suite.md#perf-issue / plugins/pstack/skills/poteto-mode/playbooks/perf-issue.md",
        "done_check": "baseline number, post-fix number, delta and artifact path cited; every number vetted against the baseline trace; inconclusive or wrong-surface results flagged, not passed",
        "patterns": [
            (r"latency.*regress", 5),
            (r"throughput.*regress", 4),
            (r"slower than baseline", 4),
            (r"performance (issue|regression|problem)", 4),
            (r"slow quer", 3),
            (r"profile.*(slow|performance|latency|throughput)", 3),
        ],
    },
    {
        "entry": "refactor",
        "shape": "Behavior-preserving restructure / cleanup with no behavior change",
        "workbook": "command-suite.md#refactor / plugins/pstack/skills/poteto-mode/playbooks/refactoring.md",
        "done_check": "behavior contract pinned before the move (characterization test, snapshot or equivalence harness) and green after; no behavior change; old API deleted with every caller migrated, no shims",
        "patterns": [
            (r"behavior-preserving.*restructur", 5),
            (r"refactor.*without changing behavior", 5),
            (r"cleanup.*no behavior change", 3),
            (r"refactor\w*.*preserv\w* behavior", 4),
            (r"\brefactor\w*\b", 3),
        ],
    },
    {
        "entry": "investigate",
        "shape": "Open question needing a cited explanation, no code change",
        "workbook": "command-suite.md#investigate / plugins/pstack/skills/poteto-mode/playbooks/investigation.md",
        "done_check": "cited explanation or recommendation delivered read-only (Overview/Key Concepts/How It Works/Where Things Live/Gotchas, or a tradeoffs table for a decision); no code change; throughput checkpoint stated",
        "patterns": [
            (r"^(?=(.*?open question))\1(?=(.*?\bhow\b))\2.*?behav", 4),
            (r"investigate whether", 4),
            (r"investigate.*\bhow\b", 4),
            (r"explain how", 3),
            (r"\binvestigate\b", 2),
        ],
    },
    {
        "entry": "visual-parity",
        "shape": "Pixel-exact visual parity against a reference rendering",
        "workbook": "command-suite.md#visual-parity / plugins/pstack/skills/poteto-mode/playbooks/visual-parity.md",
        "done_check": "baseline harness established before migration and unmodified; per-component image diff zero against the baseline (nonzero is a fail); components migrated and anything left listed",
        "patterns": [
            (r"pixel[-\s]?exact", 5),
            (r"match.*reference rendering", 4),
            (r"visual parity", 4),
            (r"visual regression.*migrat", 3),
        ],
    },
    {
        "entry": "trace-forensics",
        "shape": "Diagnosis from an existing trace/capture artifact",
        "workbook": "command-suite.md#trace-forensics / plugins/pstack/skills/poteto-mode/playbooks/trace-forensics.md",
        "done_check": "diagnosis derived from the existing artifact only (format identified, transformed to a queryable shape, hot frame/retainer attributed to file:symbol:line or plainly unmapped); cited hand-back, no fix unless asked; read-only checkpoint stated",
        "patterns": [
            (r"post-hoc.*trace", 5),
            (r"cpuprofile", 4),
            (r"existing (trace|capture|profile).*analy", 4),
            (r"analy.*existing (trace|capture)", 3),
        ],
    },
    {
        "entry": "runtime-forensics",
        "shape": "Diagnosis by instrumenting a live process",
        "workbook": "command-suite.md#runtime-forensics / plugins/pstack/skills/poteto-mode/playbooks/runtime-forensics.md",
        "done_check": "live signal captured on the real surface and reduced to the smoking gun; mechanism proven by instrumentation on the running process; finding mapped to file:symbol:line; cited diagnosis, no fix unless asked",
        "patterns": [
            (r"live process.*diagnos", 5),
            (r"diagnos.*live process", 4),
            (r"production.*(leak|spin)", 4),
            (r"instrument.*live", 4),
            (r"\blive process\b", 3),
        ],
    },
    {
        "entry": "design-eval",
        "shape": "Designing a scored, blinded evaluation experiment",
        "workbook": "command-suite.md#design-eval / plugins/pstack/skills/poteto-mode/playbooks/eval.md",
        "done_check": "evaluation preregistered and blinded (no eval/judge/experiment cues visible to candidates); deterministic grading first, blinded judge only when needed; manipulation adherence and per-candidate notes recorded; synthesis and recommendation stated",
        "patterns": [
            (r"design\w*.*scored evaluation", 5),
            (r"preregister", 4),
            (r"blind.*evaluat", 3),
            (r"scored evaluation", 3),
        ],
    },
    {
        "entry": "author-skill",
        "shape": "Authoring or modifying a reusable skill",
        "workbook": "command-suite.md#author-skill / plugins/pstack/skills/poteto-mode/playbooks/authoring-a-skill.md",
        "done_check": "skill frontmatter (name/description) valid, referenced files exist and cross-skill links resolve; summary, key design decisions and validation notes recorded",
        "patterns": [
            (r"drafting a new reusable skill", 5),
            (r"author.*skill", 4),
            (r"modify.*skill", 3),
            (r"(draft|write|create).*reusable skill", 4),
        ],
    },
    {
        "entry": "workflow-stack",
        "shape": "Chaining registered suite entries in order as a workflow stack with a circuit breaker",
        "workbook": "command-suite.md#workflow-stack (workflow_stack.py)",
        "done_check": "workflow_stack.py validate/list/plan resolved the stack; check admitted the run (exit 3 refuses); each step ran in order through its own suite entry, stopping at the first failing gate; the outcome was recorded with workflow_stack.py record",
        "patterns": [
            (r"\bworkflow[- ]stacks?\b", 5),
            (r"\bstack (the |these |our |multiple )?workflows?\b", 5),
            (r"\bstack (them|these|the workflows?) (together|in order)\b", 5),
            (r"\b(plan-build-ship|review-ladder|debug-to-proof|ui-deliver|milestone-run)\b", 6),
            (r"\bcircuit[- ]breaker\b", 4),
            (r"\bchain\b.*\b(workflows?|suite entries)\b", 4),
            (r"\bcompose\b.*\b(workflows?|suite entries)\b", 4),
            (r"\bregistered suite entries\b.*\border\b", 3),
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
    "watch-pr",
    "ralph-debug",
    "secure-gate",
    "code-review-deep",
    "review-fix",
    "spec-sharpen",
    "discuss-forge",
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
    "perf-issue",
    "refactor",
    "investigate",
    "visual-parity",
    "trace-forensics",
    "runtime-forensics",
    "design-eval",
    "author-skill",
    "workflow-stack",
    "lifecycle",
    "fallback",
]

CONFIDENCE_THRESHOLD = 2
# Cue patterns score only this much of the text: the remaining single-".*"
# cues are quadratic over it (30 KB took 6 s; this bound keeps the worst case
# near 0.1 s), and routing only needs the opening of a prompt. Bare entry
# names are literal, linear searches, so an entry named anywhere in the text
# still counts. score_entry, route_with_selection and runner.score_tool all
# follow this rule.
MAX_CUE_CHARS = 4096

_BY_ENTRY = {e["entry"]: e for e in _ENTRIES}
_PRIORITY_INDEX = {name: i for i, name in enumerate(PRIORITY)}
_COMPILED = {
    e["entry"]: [
        (re.compile(pat, re.IGNORECASE | (re.MULTILINE if pat.startswith("^") else 0)), w) for pat, w in e["patterns"]
    ]
    for e in _ENTRIES
}
# The bare entry name in task text is the strongest literal signal.
# Names are matched literally: a hyphen does not also match a space or "_".
# Case is ignored, as in explicit mode: "Please Investigate now" routes to
# investigate, as it already did through explicit mode.
_EXPLICIT_PATTERNS = {
    name: re.compile(r"\b" + re.escape(name) + r"\b", re.IGNORECASE) for name in _PRIORITY_INDEX if name != "fallback"
}
for _name, _pattern in _EXPLICIT_PATTERNS.items():
    _COMPILED[_name].append((_pattern, 5))

ENTRY_KEYS = [e["entry"] for e in _ENTRIES]


def cue_head(text: str) -> str:
    """The part of text that cue patterns see: at most MAX_CUE_CHARS.

    Unless a space or newline follows the bound, the head ends at its last
    space or newline, so a cut word cannot match by its prefix ("debugger"
    cut after "debug").
    """
    head = text[:MAX_CUE_CHARS]
    if len(text) <= MAX_CUE_CHARS or text[MAX_CUE_CHARS] in " \n":
        return head
    return head[: max(head.rfind(" "), head.rfind("\n"), 0)]


def entry_hits(text: str, entry: str) -> Iterator[tuple[re.Pattern[str], int, re.Match[str]]]:
    """Yield (pattern, weight, match) for each pattern of entry found in text."""
    head = cue_head(text)
    bare = _EXPLICIT_PATTERNS.get(entry)
    for pat, weight in _COMPILED[entry]:
        hit = pat.search(text if pat is bare else head)
        if hit is not None:
            yield pat, weight, hit


def score_entry(text: str, entry: str) -> int:
    return sum(weight for _pat, weight, _hit in entry_hits(text, entry))


def route(text: str) -> tuple[dict[str, Any], int]:
    """Return (entry_dict, score) for task text; fallback when unconfident."""
    scored = [(score_entry(text, name), _PRIORITY_INDEX[name], name) for name in _PRIORITY_INDEX if name != "fallback"]
    scored.sort(key=lambda t: (-t[0], t[1]))
    best_score, _idx, best_name = scored[0]
    if CONFIDENCE_THRESHOLD > best_score:
        return _BY_ENTRY["fallback"], best_score
    return _BY_ENTRY[best_name], best_score


def route_with_selection(text: str) -> dict[str, Any]:
    """Return a selection record for task text without auto-picking ties.

    Modes: ``explicit`` when a bare entry name is present (case-insensitive
    exact key match; explicit-name-wins over cue scoring), ``ambiguous``
    when the top score is tied at or above ``CONFIDENCE_THRESHOLD``
    (``entry`` is None and ``candidates`` lists the tied entries),
    ``autonomous`` for a clear winner, and ``fallback`` when the top score
    is below the threshold (same threshold as :func:`route`). ``scores``
    holds the top-3 entries by score descending, then PRIORITY order.
    Existing :func:`route` behaviour is unchanged.
    """
    if not isinstance(text, str):
        raise TypeError("text must be str")
    scored = sorted(
        ((score_entry(text, name), _PRIORITY_INDEX[name], name) for name in _PRIORITY_INDEX if name != "fallback"),
        key=lambda t: (-t[0], t[1]),
    )
    scores = [{"entry": name, "score": score} for score, _idx, name in scored[:3]]
    explicit_hits = []
    for name, pattern in _EXPLICIT_PATTERNS.items():
        match = pattern.search(text)
        if match is not None:
            explicit_hits.append((match.start(), _PRIORITY_INDEX[name], name))
    if explicit_hits:
        explicit_hits.sort()
        name = explicit_hits[0][2]
        return {
            "entry": name,
            "mode": "explicit",
            "rationale": f"explicit-name-wins: bare entry name '{name}' present in task text",
            "scores": scores,
            "candidates": [],
        }
    top_score, _top_idx, top_name = scored[0]
    if CONFIDENCE_THRESHOLD > top_score:
        return {
            "entry": "fallback",
            "mode": "fallback",
            "rationale": (
                f"fallback: top score {top_score} for '{top_name}' is below confidence threshold {CONFIDENCE_THRESHOLD}"
            ),
            "scores": scores,
            "candidates": [],
        }
    tied = [name for score, _idx, name in scored if score == top_score]
    if len(tied) > 1:
        return {
            "entry": None,
            "mode": "ambiguous",
            "rationale": (
                f"ambiguous: tied top score {top_score} for {', '.join(tied)} "
                f"at or above threshold {CONFIDENCE_THRESHOLD}; "
                "no entry auto-picked"
            ),
            "scores": scores,
            "candidates": tied,
        }
    runner_score, _runner_idx, runner_name = scored[1]
    margin = top_score - runner_score
    cues = [pat.pattern for pat, _w, _hit in entry_hits(text, top_name)]
    rationale = (
        f"autonomous winner '{top_name}' score {top_score} "
        f"margin {margin} over runner-up '{runner_name}' ({runner_score})"
    )
    if cues:
        rationale += f" via cues: {', '.join(cues[:3])}"
    return {
        "entry": top_name,
        "mode": "autonomous",
        "rationale": rationale,
        "scores": scores,
        "candidates": [],
    }


SELECTION_LOG_KEYS = [
    "schema_version",
    "ts",
    "at",
    "tool",
    "entry",
    "workbook",
    "mode",
    "prompt",
    "effective_prompt",
    "score",
    "cues_matched",
    "rivals",
    "scores",
    "rationale",
    "run_id",
]


def _at_from_ts(ts: Any) -> str | None:
    if isinstance(ts, bool):
        return None
    if isinstance(ts, (int, float)):
        try:
            return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(ts, str):
        return ts
    return None


def append_selection_log(path: str | Path, selection_record: dict[str, Any], now: Any = None) -> dict[str, Any]:
    """Append one selection record as a single JSON line to ``path``.

    This module is the sole sanctioned writer for the append-only
    ``.gsd/_dispatch/selections.jsonl`` ledger (runner dispatch delegates
    here). That ledger is distinct from ``.gsd/runs/<run_id>.json`` run
    records, which are single-writer: the selection log is append-only,
    one JSON object per line. The writer emits the canonical v2 shape
    (D-LOG 15-key union, schema_version=2) in SELECTION_LOG_KEYS order.
    ``now`` may be a fixed timestamp (tests inject one for
    byte-identical lines) or a zero-argument callable such as
    ``time.time``; the default is ``time.time()``. ``at`` is the ISO-8601
    ``...Z`` string derived from ``ts`` at second precision. Parent
    directories are created. Returns the record written.
    """
    if not isinstance(selection_record, dict):
        raise TypeError("selection_record must be a dict")
    if now is None:
        ts: Any = time.time()
    elif callable(now):
        ts = now()
    else:
        ts = now
    entry = selection_record.get("entry")
    tool = selection_record.get("tool") or entry
    if "workbook" in selection_record:
        workbook = selection_record.get("workbook")
    elif entry in _BY_ENTRY:
        workbook = _BY_ENTRY[entry]["workbook"]
    else:
        workbook = None
    scores: list[dict[str, Any]] = []
    for item in selection_record.get("scores") or []:
        if not isinstance(item, dict):
            raise TypeError("selection_record scores entries must be dicts")
        scores.append({"entry": item.get("entry"), "score": item.get("score")})
    rivals: list[dict[str, Any]] = []
    for item in selection_record.get("rivals") or []:
        if not isinstance(item, dict):
            raise TypeError("selection_record rivals entries must be dicts")
        rivals.append(
            {
                "tool": item.get("tool"),
                "score": item.get("score"),
                "cues_matched": list(item.get("cues_matched") or []),
            }
        )
    record: dict[str, Any] = {
        "schema_version": 2,
        "ts": ts,
        "at": _at_from_ts(ts),
        "tool": tool,
        "entry": entry,
        "workbook": workbook,
        "mode": selection_record.get("mode"),
        "prompt": selection_record.get("prompt") or "",
        "effective_prompt": selection_record.get("effective_prompt"),
        "score": selection_record.get("score"),
        "cues_matched": list(selection_record.get("cues_matched") or []),
        "rivals": rivals,
        "scores": scores,
        "rationale": selection_record.get("rationale") or "",
        "run_id": selection_record.get("run_id"),
    }
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def read_selection_log(path: str | Path) -> list[dict[str, Any]]:
    """Read a selections log, normalising every line to the canonical shape.

    v2 lines (schema_version present) pass through; v1 runner lines
    (``at,prompt,...``) and v1 suite lines (``tool,entry,...,ts``) gain
    the missing canonical fields (null/empty; legacy suite ``ts``
    surfaces as ``at``). Blank lines are skipped. A malformed line is
    a named ``ValueError`` carrying its 1-based line number, never a
    silent skip. Unknown keys are preserved after the canonical keys.
    """
    records: list[dict[str, Any]] = []
    with Path(path).open(encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, start=1):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except ValueError as exc:
                raise ValueError(f"malformed selection log line {lineno} in {path}: {exc}") from exc
            if not isinstance(obj, dict):
                raise ValueError(f"malformed selection log line {lineno} in {path}: not a JSON object")
            ts = obj.get("ts")
            record: dict[str, Any] = {
                "schema_version": obj.get("schema_version", 1),
                "ts": ts,
                "at": obj.get("at") if "at" in obj else _at_from_ts(ts),
                "tool": obj.get("tool") or obj.get("entry"),
                "entry": obj.get("entry"),
                "workbook": obj.get("workbook"),
                "mode": obj.get("mode"),
                "prompt": obj.get("prompt") or "",
                "effective_prompt": obj.get("effective_prompt"),
                "score": obj.get("score"),
                "cues_matched": obj.get("cues_matched") or [],
                "rivals": obj.get("rivals") or [],
                "scores": obj.get("scores") or [],
                "rationale": obj.get("rationale") or "",
                "run_id": obj.get("run_id"),
            }
            for key, value in obj.items():
                if key not in record:
                    record[key] = value
            records.append(record)
    return records


def self_test() -> int:
    cases = [
        ("Execute all remaining milestone phases autonomously in Poteto style", "ralph-milestone"),
        ("Root-cause debugging with persistent state for this failing test", "ralph-debug"),
        ("debug this failing test with a reproduction", "ralph-debug"),
        ("Docs needing verification against implemented behavior", "docs-verify"),
        ("UI work needing a design contract before frontend build", "ui-contract"),
        ("PR checks are red inside the ship flow, land the stack", "ci-ship"),
        ("watch CI and land the PR", "ci-ship"),
        ("watch CI and report status", "watch-pr"),
        ("Ambiguous or untestable spec needing sharpened acceptance criteria", "spec-sharpen"),
        ("Discuss phase 5 and gather context before planning", "discuss-forge"),
        ("Retroactive UI audit of the implemented frontend against the UI-SPEC contract", "ui-review-loop"),
        ("Deep maintainability review of phase diff", "code-review-deep"),
        ("Roll back a phase safely", "phase-undo"),
        ("Audit AI phase eval coverage", "eval-audit"),
        ("stack the workflows together with a circuit breaker", "workflow-stack"),
        ("run the plan-build-ship workflow stack", "workflow-stack"),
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
    parser = argparse.ArgumentParser(
        allow_abbrev=False, description="Deterministic suite router mirroring the SKILL.md suite selection table."
    )
    parser.add_argument("task", nargs="*", help="task text to route")
    # --shape is limited to ENTRY_KEYS and --log is a filesystem path
    # (surrogateescape round-trips it), so only free text needs surrogate cleanup.
    parser.add_argument("--shape", choices=ENTRY_KEYS, help="suite entry key directly")
    parser.add_argument("--json", action="store_true", dest="json_output", help="emit strict JSON")
    parser.add_argument("--self-test", action="store_true", help="run in-process fixture assertions")
    parser.add_argument("--explain", metavar="TEXT", help="print route_with_selection JSON for TEXT")
    parser.add_argument(
        "--log", metavar="PATH", help="append selection as JSONL to PATH (with --explain, --shape, or task text)"
    )
    args = parser.parse_args(argv)
    # Non-UTF-8 argv bytes arrive as surrogates, which the log cannot encode.
    args.task = [word.encode("utf-8", "replace").decode("utf-8") for word in args.task]
    if args.explain is not None:
        args.explain = args.explain.encode("utf-8", "replace").decode("utf-8")
    if args.self_test:
        return self_test()
    if args.explain is not None and args.task:
        parser.error("--explain and positional task text are mutually exclusive")
    if args.explain is not None and args.shape:
        parser.error("--explain and --shape are mutually exclusive")
    if args.shape and args.task:
        parser.error("--shape and positional task text are mutually exclusive")
    selection: dict[str, Any] | None = None
    if args.shape:
        entry, score = _BY_ENTRY[args.shape], None
        if args.log:
            selection = route_with_selection(args.shape)
    elif args.explain is not None:
        selection = route_with_selection(args.explain)
        if args.log:
            append_selection_log(args.log, selection)
        print(json.dumps(selection, ensure_ascii=False))
        return 0 if selection["entry"] not in (None, "fallback") else 1
    elif args.task and " ".join(args.task).strip():
        entry, score = route(" ".join(args.task))
        if args.log:
            selection = route_with_selection(" ".join(args.task))
    else:
        parser.error("task text, --shape KEY, or --explain TEXT is required")
    if args.log and selection is not None:
        append_selection_log(args.log, selection)
    matched = entry["entry"] != "fallback"
    if args.json_output:
        print(
            json.dumps(
                {
                    "entry": entry["entry"],
                    "workbook": entry["workbook"],
                    "done_check": entry["done_check"],
                    "score": score,
                    "matched": matched,
                },
                ensure_ascii=False,
            )
        )
    else:
        print(f"entry={entry['entry']}")
        print(f"workbook={entry['workbook']}")
        print(f"done_check={entry['done_check']}")
    return 0 if matched else 1


if __name__ == "__main__":
    sys.exit(main())
