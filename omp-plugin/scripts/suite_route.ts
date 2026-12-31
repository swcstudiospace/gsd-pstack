#!/usr/bin/env node
/**
 * Deterministic autonomous suite router for the gsd-poteto skill.
 *
 * Zero-dependency TypeScript twin of suite_route.py: mirrors its entry
 * table, keyword scoring, tie-break priority, confidence threshold and
 * fallback behavior so the shared self-test cases agree. Chains of two or
 * more ".*" are written ^(?=(.*?A))\1(?=(.*?B))\2.*?C: each lookahead is
 * atomic, so a long line cannot backtrack polynomially.
 * Lookarounds ARE atomic in both JS RegExp and Python re: once one succeeds,
 * the engine never backtracks into it. Do not "simplify" these chains back to
 * A.*B.*C: on an 8 KB line that version took 44 s (Python twin), this one
 * 0.33 s. ^ with the "m" flag anchors at every line start, and the leading
 * .*? still lets a chain begin mid-line. Committing each cue to its first
 * occurrence on the line loses no match: a later occurrence leaves only a
 * subset of that same suffix for the cues after it. Runs under
 * Node >= 22 type-stripping with no package.json and no build step:
 *
 *   node omp-plugin/scripts/suite_route.ts "task text here" [--json]
 *   node omp-plugin/scripts/suite_route.ts --shape ralph-debug [--json]
 *   node omp-plugin/scripts/suite_route.ts --self-test
 *   node omp-plugin/scripts/suite_route.ts --help
 *
 * Exit codes: 0 = entry selected, 1 = fallback / no confident match,
 * 2 = usage error.
 */

interface SuiteEntry {
  entry: string;
  shape: string;
  workbook: string;
  done_check: string;
  patterns: Array<[string, number]>;
}

interface RouteResult {
  entry: SuiteEntry;
  score: number;
}

const CONFIDENCE_THRESHOLD = 2;
// Cue patterns score only this much of the text: the remaining single-".*"
// cues are quadratic over it (30 KB took 6 s; this bound keeps the worst case
// near 0.1 s), and routing only needs the opening of a prompt. Bare entry
// names are literal, linear searches and see the whole text. This twin has no
// routeWithSelection or separate explicit-name search (that lives in the
// Python CLI and runner.py): every match here goes through scoreEntry.
const MAX_CUE_CHARS = 4096;
// Counts code points, as Python slicing does, not UTF-16 units.
const CUE_HEAD = new RegExp("^[\\s\\S]{0," + MAX_CUE_CHARS + "}", "u");

const ENTRIES: SuiteEntry[] = [
  {
    entry: "ralph-exec",
    shape: "Failing phase work unit, unattended run to completion",
    workbook: "command-suite.md#ralph-exec (gsd-execute-phase unattended loop)",
    done_check: "scratchpad shows terminal iteration; no incomplete plans remain (or only selected scope done, remainder reported open); promise emitted only on genuine completion",
    patterns: [
      ["failing phase work unit", 4],
      ["unattended.*run to completion", 4],
      ["execute every plan in one .*phase", 4],
      ["phase execution.*unattended", 3],
      ["\\bunattended\\b", 2],
      ["run to completion", 2],
    ],
  },
  {
    entry: "ralph-debug",
    shape: "Root-cause debugging with persistent state",
    workbook: "command-suite.md#ralph-debug (gsd-debug bounded loop)",
    done_check: "root cause evidenced by a run; fix (unless --diagnose) re-proves the failing run now passes; interrogate findings each carry command + output or entry reports no verified findings",
    patterns: [
      ["root[-\\s]?cause debugging", 5],
      ["\\bdebug(ging)?\\b", 3],
      ["persistent (debug|state)", 3],
      ["repro.*(fail|bug|debug)", 2],
    ],
  },
  {
    entry: "ci-ship",
    shape: "PR checks red inside ship flow",
    workbook: "command-suite.md#ci-ship (shipping playbook; watch-vs-land: landing wins)",
    done_check: "gh pr checks shows the full attached set green; failure summary + fixes in iteration order reported; PR URL recorded",
    patterns: [
      ["pr checks? (are )?(red|failing|failed)", 5],
      ["\\bchecks? red\\b", 4],
      ["ship flow", 4],
      ["^(?=(.*?watch))\\1(?=(.*?\\b(?:ci|prs?)\\b))\\2(?=(.*?\\band\\b))\\3.*?(?:land|merge|ship)", 5],
      ["\\bci\\b.*\\b(ship|land|merge|green)", 3],
      ["\\b(land|landing|merge|merging|ship)\\b.*\\b(prs?\\b|stack|branch)", 3],
      ["\\blanding\\b|\\bmerging\\b", 2],
      ["watch(ing)?\\b.*\\b(ci|checks?)\\b", 1],
      ["\\b(land|merge|ship)\\b.*\\b(pull request|to main|into main)\\b", 4],
      ["\\bpull request\\b.*\\bchecks? (are )?(passing|green)\\b", 3],
    ],
  },
  {
    entry: "watch-pr",
    shape: "Watch a PR/CI and report status without landing it",
    workbook: "command-suite.md#watch-pr (babysit playbook; watch-only, never merges)",
    done_check: "babysit mode declared first line; CI/PR status and merge-readiness reported from live checks; no merge performed",
    patterns: [
      ["^(?=(.*?watch))\\1(?=(.*?\\b(?:ci|prs?|checks?)\\b))\\2.*?(?:green|status)", 5],
      ["(babysit|watch-only)", 4],
      ["^(?=(.*?check))\\1(?=(.*?\\bpr status\\b))\\2.*?report", 3],
      ["threads-only", 4],
    ],
  },
  {
    entry: "review-fix",
    shape: "Review findings to fix",
    workbook: "command-suite.md#review-fix (gsd-code-review)",
    done_check: "{phase}-REVIEW.md written with severity findings; every kept finding run-proven; deletion/encoding/open-work counts reported; --auto loop terminated at cap or green with next action stated",
    patterns: [
      ["review findings", 5],
      ["\\breview\\b.*\\bfindings?\\b", 4],
      ["fix(ing)? (the )?review", 4],
      ["code review.*(fix|findings)", 3],
      ["comment debt", 2],
    ],
  },
  {
    entry: "plan-forge",
    shape: "Phase needs a detailed, verifiable plan before build",
    workbook: "command-suite.md#plan-forge (gsd-plan-phase)",
    done_check: "PLAN.md written with an explicit verification loop; architect sketches recorded and picked shape justified in one line; arena run only when contested; every unresolved question listed",
    patterns: [
      ["detailed,? verifiable plan", 5],
      ["needs? a .*plan before build", 4],
      ["\\bplan[-\\s]?phase\\b", 4],
      ["\\bverifiable plan\\b", 3],
      ["\\bplan\\b.*\\bbefore build\\b", 3],
      ["create .*plan for phase", 3],
      ["\\bforge\\b[^\\n.]{0,60}\\bplan\\b", 4],
      ["\\bbreak\\b.*\\b(phases|tasks)\\b", 3],
    ],
  },
  {
    entry: "spec-sharpen",
    shape: "Ambiguous or untestable spec needing sharpened acceptance criteria",
    workbook: "command-suite.md#spec-sharpen (gsd-spec-phase)",
    done_check: "SPEC.md present with measurable done criteria and an external proof per criterion; ambiguity score before/after recorded; remaining unknowns named, none silently decided",
    patterns: [
      ["ambiguous.*spec", 5],
      ["untestable spec", 5],
      ["\\bspec[-\\s]?phase\\b", 4],
      ["sharpen.*(acceptance|spec|criteria)", 4],
      ["acceptance criteria", 2],
      ["\\bambiguous\\b", 2],
    ],
  },
  {
    entry: "discuss-forge",
    shape: "Gather phase context through adaptive questioning before planning",
    workbook: "command-suite.md#discuss-forge (gsd-discuss-phase)",
    done_check: "CONTEXT.md exists for the named phase and names its decisions/open questions",
    patterns: [
      ["\\bdiscuss[-\\s]?phase\\b", 5],
      ["\\bdiscuss\\b.*\\bphase\\b", 4],
      ["gather (the )?(phase )?context", 5],
      ["\\bcontext\\b.*\\bbefore planning\\b", 4],
      ["adaptive questioning", 4],
      ["\\bphase context\\b", 3],
      ["\\bdiscuss\\b.*\\bbefore planning\\b", 4],
    ],
  },
  {
    entry: "execute-wave",
    shape: "Phase build as an ordered execution wave",
    workbook: "command-suite.md#execute-wave (gsd-execute-phase wave)",
    done_check: "every in-wave plan executed or explicitly reported open; lane conflicts listed with resolutions; aggregate report under .gsd/execute-wave/; verify-work handoff named",
    patterns: [
      ["ordered execution wave", 5],
      ["phase build as .*wave", 4],
      ["execution wave", 4],
      ["execute.*wave", 3],
      ["\\bwave\\b.*\\bplan", 3],
    ],
  },
  {
    entry: "verify-uat",
    shape: "Built work needing end-to-end verification / UAT against the real artifact",
    workbook: "command-suite.md#verify-uat (gsd-verify-work)",
    done_check: "one verdict per claim, each backed by a rerun-able command or artifact; INCONCLUSIVE and human_needed items listed explicitly, never counted as passes; no claim verified by recap alone",
    patterns: [
      ["built work needing .*verification", 4],
      ["verify.*against the real artifact", 4],
      ["end-to-end verification", 4],
      ["\\bverif(y|ication)\\b.*\\breal artifact\\b", 4],
      ["verify[-\\s]?work\\b", 4],
      ["\\buat\\b", 3],
    ],
  },
  {
    entry: "audit-sweep",
    shape: "Milestone or phase needing an audit sweep for gaps and unverified items",
    workbook: "command-suite.md#audit-sweep (gsd-audit-milestone / gsd-audit-uat)",
    done_check: "phase-by-phase UAT table with no item unclassified; every stale-doc or blast-radius claim run-proven or marked open; TSV log complete; human test plan ordered by risk",
    patterns: [
      ["audit sweep", 5],
      ["\\baudit[-\\s]?uat\\b", 5],
      ["audit.*(gaps|unverified|outstanding)", 4],
      ["milestone.*audit", 3],
    ],
  },
  {
    entry: "secure-gate",
    shape: "Security review gate before ship",
    workbook: "command-suite.md#secure-gate (gsd-secure-phase)",
    done_check: "every named mitigation has a verified/failed/open row with evidence; thermo findings each run-proven or dropped with reason; gate verdict (pass/blocked) stated, never waived by the worker",
    patterns: [
      ["security review gate", 5],
      ["security.*gate before ship", 5],
      ["secure[-\\s]?phase", 4],
      ["\\bsecurity\\b.*\\bgate\\b", 3],
      ["threat mitigation", 3],
      ["\\bsecurity audit\\b", 4],
      ["\\b(security|auth)\\b[^\\n.]{0,80}\\b(vulnerabilit\\w*|threats?)\\b", 3],
    ],
  },
  {
    entry: "docs-verify",
    shape: "Docs needing verification against implemented behavior",
    workbook: "command-suite.md#docs-verify (gsd-docs-update)",
    done_check: "claim table under .gsd/docs-verify/ accounts for every factual claim touched; no new unverified claim introduced; doc links resolve; --verify-only runs leave docs byte-identical",
    patterns: [
      ["\\bdocs?\\b.*\\bverif", 4],
      ["\\bdocs?\\b.*against implemented", 4],
      ["docs[-\\s]?update", 4],
      ["verify.*\\bdocs?\\b", 3],
      ["\\bdocumentation\\b.*\\bverif", 3],
      ["\\bdocs?\\b", 2],
    ],
  },
  {
    entry: "ui-contract",
    shape: "UI work needing a design contract before frontend build",
    workbook: "command-suite.md#ui-contract (gsd-ui-phase)",
    done_check: "UI-SPEC.md covers every in-scope surface and state; each claim either observed on the real surface or listed INCONCLUSIVE; accessibility requirements stated as checkable lines",
    patterns: [
      ["\\bui\\b.*\\bdesign contract\\b", 5],
      ["design contract before .*frontend", 4],
      ["ui[-\\s]?phase", 4],
      ["\\bui[-\\s]?spec\\b", 4],
      ["\\bui\\b.*\\bfrontend build\\b", 3],
      ["\\bui work\\b", 3],
      ["\\bui\\b", 2],
    ],
  },
  {
    entry: "spike-prototype",
    shape: "Throwaway spike or prototype to settle a fork in the road",
    workbook: "command-suite.md#spike-prototype (gsd-spike) / playbooks/prototype.md",
    done_check: "the named decision is answered with captured evidence (screenshots or run output), not opinion; recommendation stated; production tree untouched",
    patterns: [
      ["throwaway (spike|prototype)", 5],
      ["fork in the road", 4],
      ["\\bprototype\\b.*\\bsettle", 3],
      ["\\bspike\\b", 3],
      ["\\bprototype to\\b", 2],
    ],
  },
  {
    entry: "quick-fanout",
    shape: "Small bounded task best fanned out to parallel workers",
    workbook: "command-suite.md#quick-fanout (gsd-quick-batch)",
    done_check: "every catalog task has an outcome row; merged result re-verified; failed or blocked tasks listed with next action; batch state resumable",
    patterns: [
      ["fanned out to parallel", 5],
      ["quick[-\\s]?batch", 4],
      ["small bounded task", 3],
      ["parallel workers", 2],
      ["fan[-\\s]?out", 2],
    ],
  },
  {
    entry: "learn-close",
    shape: "Phase or milestone closeout capturing learnings",
    workbook: "command-suite.md#learn-close (gsd-extract-learnings)",
    done_check: "every promoted learning names its edit target and status (applied or proposed); AGENTS.md edits by the single updater only; phase artifacts needed to audit each learning are cited",
    patterns: [
      ["capturing learnings", 5],
      ["\\bcloseout\\b.*\\blearnings?\\b", 4],
      ["extract[-\\s]?learnings", 4],
      ["milestone closeout", 3],
      ["\\blearnings?\\b", 2],
      ["phase closeout", 2],
    ],
  },
  {
    entry: "resume-pickup",
    shape: "Resuming interrupted work / session pickup",
    workbook: "command-suite.md#resume-pickup (gsd-resume-work) / playbooks/session-pickup.md",
    done_check: "every thread carries a live-verified status tag; the next action is named; pending operator calls are listed; no thread is reported done on history alone",
    patterns: [
      ["resuming interrupted", 5],
      ["session pickup", 5],
      ["pick up.*(interrupted|prior session|where.*left off)", 4],
      ["interrupted work", 3],
      ["continue interrupted", 3],
      ["resume[-\\s]?work", 3],
    ],
  },
  {
    entry: "ui-review-loop",
    shape: "Retroactive UI audit",
    workbook: "command-suite.md#ui-review-loop (gsd-ui-review)",
    done_check: "{phase}-UI-REVIEW.md carries a 1-4 grade per pillar; every in-scope surface/state covered or listed INCONCLUSIVE; each grade backed by a capture; contract divergences named line by line",
    patterns: [
      ["^(?=(.*?retroactive))\\1(?=(.*?\\bui\\b))\\2.*?\\baudit\\b", 5],
      ["ui[-\\s]?review", 5],
      ["\\b6-pillar\\b", 4],
      ["visual audit", 4],
      ["retroactive.*visual", 3],
      ["\\bui\\b.*\\baudit\\b", 3],
    ],
  },
  {
    entry: "code-review-deep",
    shape: "Deep maintainability review of phase diff",
    workbook: "command-suite.md#code-review-deep (gsd-code-review --depth=deep)",
    done_check: "{phase}-REVIEW.md with deep severity-classified findings; 1k-line/spaghetti/code-judo checks reported found-or-none; each finding names file/lines plus simpler structure; fix handoff to review-fix named, no edits made",
    patterns: [
      ["deep maintainability review", 5],
      ["maintainability.*review", 4],
      ["thermo[-\\s]?nuclear", 5],
      ["code[-\\s]judo", 4],
      ["deep code (quality|review)", 4],
      ["code[-\\s]?review.*\\bdeep\\b", 4],
      ["\\bmaintainability\\b.*\\bdeep\\b", 3],
    ],
  },
  {
    entry: "phase-undo",
    shape: "Roll back a phase safely",
    workbook: "command-suite.md#phase-undo (gsd-undo)",
    done_check: "every listed commit reverted with its revert commit cited (or stop reason reported); dependency check recorded; tree clean or wip commit named; resume note present; no history rewritten, no force-push",
    patterns: [
      ["roll back a phase", 5],
      ["\\bphase[-\\s]?undo\\b", 5],
      ["safe(ly)? revert.*phase", 4],
      ["revert.*phase manifest", 4],
      ["\\bundo\\b.*\\bphase\\b", 3],
      ["roll back.*safely", 3],
    ],
  },
  {
    entry: "eval-audit",
    shape: "Audit AI phase eval coverage",
    workbook: "command-suite.md#eval-audit (gsd-eval-review)",
    done_check: "EVAL-REVIEW.md present with score and verdict; every AI-SPEC eval claim classified implemented-and-evidenced/implemented-unproven/missing; each gap has a remediation step; no eval counted as run without rerun-able evidence",
    patterns: [
      ["eval[-\\s]?review", 5],
      ["^(?=(.*?audit))\\1(?=(.*?eval))\\2.*?coverage", 5],
      ["\\beval\\b.*\\bcoverage\\b", 4],
      ["evaluation coverage", 4],
      ["\\bAI[-\\s]?SPEC\\b", 3],
      ["audit.*AI phase", 3],
    ],
  },
  {
    entry: "ralph-milestone",
    shape: "Milestone-as-goal: execute all remaining milestone phases autonomously (discuss -> plan -> execute per phase)",
    workbook: "command-suite.md#ralph-milestone (gsd-poteto: all remaining milestone phases)",
    done_check: "every remaining milestone phase discussed, planned, executed and verified in order; milestone audit/complete/cleanup done or open items reported; STATE.md and ROADMAP.md updated per phase",
    patterns: [
      ["execute all remaining milestone", 5],
      ["all remaining milestone phases", 5],
      ["all remaining phases", 4],
      ["remaining milestone phases?.*\\b(autonomously|poteto|run|execute)", 4],
      ["\\bmilestone\\b.*\\bautonomously\\b", 4],
      ["run (the )?milestone\\b.*\\b(to completion|autonomously|all phases)", 4],
      ["^(?=(.*?\\bmilestone phases?\\b))\\1(?=(.*?\\bdiscuss))\\2(?=(.*?plan))\\3.*?execute\\b", 4],
      ["\\bmilestone\\b.*\\b(all phases|every phase|remaining)\\b", 3],
      ["\\bpoteto\\b.*\\bmilestone\\b", 3],
    ],
  },
  {
    entry: "perf-issue",
    shape: "Measured performance regression fix (latency/throughput vs baseline)",
    workbook: "command-suite.md#perf-issue / plugins/pstack/skills/poteto-mode/playbooks/perf-issue.md",
    done_check: "baseline number, post-fix number, delta and artifact path cited; every number vetted against the baseline trace; inconclusive or wrong-surface results flagged, not passed",
    patterns: [
      ["latency.*regress", 5],
      ["throughput.*regress", 4],
      ["slower than baseline", 4],
      ["performance (issue|regression|problem)", 4],
      ["slow quer", 3],
      ["profile.*(slow|performance|latency|throughput)", 3],
    ],
  },
  {
    entry: "refactor",
    shape: "Behavior-preserving restructure / cleanup with no behavior change",
    workbook: "command-suite.md#refactor / plugins/pstack/skills/poteto-mode/playbooks/refactoring.md",
    done_check: "behavior contract pinned before the move (characterization test, snapshot or equivalence harness) and green after; no behavior change; old API deleted with every caller migrated, no shims",
    patterns: [
      ["behavior-preserving.*restructur", 5],
      ["refactor.*without changing behavior", 5],
      ["cleanup.*no behavior change", 3],
      ["refactor\\w*.*preserv\\w* behavior", 4],
      ["\\brefactor\\w*\\b", 3],
    ],
  },
  {
    entry: "investigate",
    shape: "Open question needing a cited explanation, no code change",
    workbook: "command-suite.md#investigate / plugins/pstack/skills/poteto-mode/playbooks/investigation.md",
    done_check: "cited explanation or recommendation delivered read-only (Overview/Key Concepts/How It Works/Where Things Live/Gotchas, or a tradeoffs table for a decision); no code change; throughput checkpoint stated",
    patterns: [
      ["^(?=(.*?open question))\\1(?=(.*?\\bhow\\b))\\2.*?behav", 4],
      ["investigate whether", 4],
      ["investigate.*\\bhow\\b", 4],
      ["explain how", 3],
      ["\\binvestigate\\b", 2],
    ],
  },
  {
    entry: "visual-parity",
    shape: "Pixel-exact visual parity against a reference rendering",
    workbook: "command-suite.md#visual-parity / plugins/pstack/skills/poteto-mode/playbooks/visual-parity.md",
    done_check: "baseline harness established before migration and unmodified; per-component image diff zero against the baseline (nonzero is a fail); components migrated and anything left listed",
    patterns: [
      ["pixel[-\\s]?exact", 5],
      ["match.*reference rendering", 4],
      ["visual parity", 4],
      ["visual regression.*migrat", 3],
    ],
  },
  {
    entry: "trace-forensics",
    shape: "Diagnosis from an existing trace/capture artifact",
    workbook: "command-suite.md#trace-forensics / plugins/pstack/skills/poteto-mode/playbooks/trace-forensics.md",
    done_check: "diagnosis derived from the existing artifact only (format identified, transformed to a queryable shape, hot frame/retainer attributed to file:symbol:line or plainly unmapped); cited hand-back, no fix unless asked; read-only checkpoint stated",
    patterns: [
      ["post-hoc.*trace", 5],
      ["cpuprofile", 4],
      ["existing (trace|capture|profile).*analy", 4],
      ["analy.*existing (trace|capture)", 3],
    ],
  },
  {
    entry: "runtime-forensics",
    shape: "Diagnosis by instrumenting a live process",
    workbook: "command-suite.md#runtime-forensics / plugins/pstack/skills/poteto-mode/playbooks/runtime-forensics.md",
    done_check: "live signal captured on the real surface and reduced to the smoking gun; mechanism proven by instrumentation on the running process; finding mapped to file:symbol:line; cited diagnosis, no fix unless asked",
    patterns: [
      ["live process.*diagnos", 5],
      ["diagnos.*live process", 4],
      ["production.*(leak|spin)", 4],
      ["instrument.*live", 4],
      ["\\blive process\\b", 3],
    ],
  },
  {
    entry: "design-eval",
    shape: "Designing a scored, blinded evaluation experiment",
    workbook: "command-suite.md#design-eval / plugins/pstack/skills/poteto-mode/playbooks/eval.md",
    done_check: "evaluation preregistered and blinded (no eval/judge/experiment cues visible to candidates); deterministic grading first, blinded judge only when needed; manipulation adherence and per-candidate notes recorded; synthesis and recommendation stated",
    patterns: [
      ["design\\w*.*scored evaluation", 5],
      ["preregister", 4],
      ["blind.*evaluat", 3],
      ["scored evaluation", 3],
    ],
  },
  {
    entry: "author-skill",
    shape: "Authoring or modifying a reusable skill",
    workbook: "command-suite.md#author-skill / plugins/pstack/skills/poteto-mode/playbooks/authoring-a-skill.md",
    done_check: "skill frontmatter (name/description) valid, referenced files exist and cross-skill links resolve; summary, key design decisions and validation notes recorded",
    patterns: [
      ["drafting a new reusable skill", 5],
      ["author.*skill", 4],
      ["modify.*skill", 3],
      ["(draft|write|create).*reusable skill", 4],
    ],
  },
  {
    entry: "workflow-stack",
    shape: "Chaining registered suite entries in order as a workflow stack with a circuit breaker",
    workbook: "command-suite.md#workflow-stack (workflow_stack.py)",
    done_check: "workflow_stack.py validate/list/plan resolved the stack; check admitted the run (exit 3 refuses); each step ran in order through its own suite entry, stopping at the first failing gate; the outcome was recorded with workflow_stack.py record",
    patterns: [
      ["\\bworkflow[- ]stacks?\\b", 5],
      ["\\bstack (the |these |our |multiple )?workflows?\\b", 5],
      ["\\bstack (them|these|the workflows?) (together|in order)\\b", 5],
      ["\\b(plan-build-ship|review-ladder|debug-to-proof|ui-deliver|milestone-run)\\b", 6],
      ["\\bcircuit[- ]breaker\\b", 4],
      ["\\bchain\\b.*\\b(workflows?|suite entries)\\b", 4],
      ["\\bcompose\\b.*\\b(workflows?|suite entries)\\b", 4],
      ["\\bregistered suite entries\\b.*\\border\\b", 3],
    ],
  },
  {
    entry: "lifecycle",
    shape: "Lifecycle status, run, resume, audit, or help operation",
    workbook: "command-suite.md#Root lifecycle mapping (gsd-progress / gsd-stats / gsd-autonomous / gsd-resume-work / gsd-audit-milestone / gsd-help)",
    done_check: "the named lifecycle operation is reported from live state (status/run/resume/audit/help) with no new user syntax introduced",
    patterns: [
      ["gsd-(progress|stats|autonomous|resume-work|audit-milestone|help)\\b", 5],
      ["lifecycle (status|operation|run|resume|audit|help)", 5],
      ["\\b(status|help|progress)\\b.*\\blifecycle\\b", 4],
      ["project status", 3],
      ["help operation", 3],
    ],
  },
  {
    entry: "fallback",
    shape: "Anything else",
    workbook: "workbook-routing.md Autonomous workbook selection (playbook by shape, else figure-it-out)",
    done_check: "a workbook playbook is matched by task shape, or figure-it-out is used for large/cross-cutting/unattended work no playbook fits",
    patterns: [],
  },
];

const PRIORITY: string[] = [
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
];

const ENTRY_KEYS: string[] = ENTRIES.map((e: SuiteEntry): string => e.entry);
const BY_ENTRY = new Map<string, SuiteEntry>(
  ENTRIES.map((e: SuiteEntry): [string, SuiteEntry] => [e.entry, e]),
);
const PRIORITY_INDEX = new Map<string, number>(
  PRIORITY.map((name: string, i: number): [string, number] => [name, i]),
);

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

const COMPILED = new Map<string, Array<[RegExp, number]>>();
for (const entry of ENTRIES) {
  COMPILED.set(
    entry.entry,
    entry.patterns.map(
      (pair: [string, number]): [RegExp, number] => [
        new RegExp(pair[0], pair[0].startsWith("^") ? "im" : "i"),
        pair[1],
      ],
    ),
  );
}
// The bare entry name in task text is the strongest literal signal.
// Names are matched literally: a hyphen does not also match a space or "_".
const BARE_NAMES = new Map<string, RegExp>();
for (const name of PRIORITY_INDEX.keys()) {
  if (name !== "fallback") {
    const list = COMPILED.get(name);
    if (list !== undefined) {
      const bare = new RegExp("\\b" + escapeRegExp(name) + "\\b", "i");
      BARE_NAMES.set(name, bare);
      list.push([bare, 5]);
    }
  }
}

// The part of text that cue patterns see. Unless a space or newline follows
// the bound, the head ends at its last space or newline, so a cut word cannot
// match by its prefix.
function cueHead(text: string): string {
  if (text.length <= MAX_CUE_CHARS) {
    return text;
  }
  const head = CUE_HEAD.exec(text)?.[0] ?? text;
  const next = text.charAt(head.length);
  if (next === "" || next === " " || next === "\n") {
    return head;
  }
  return head.slice(0, Math.max(head.lastIndexOf(" "), head.lastIndexOf("\n"), 0));
}

function scoreEntry(text: string, entry: string): number {
  const compiled = COMPILED.get(entry);
  if (compiled === undefined) {
    throw new Error("unknown entry: " + entry);
  }
  const head = cueHead(text);
  const bare = BARE_NAMES.get(entry);
  let total = 0;
  for (const pair of compiled) {
    if (pair[0].test(pair[0] === bare ? text : head)) {
      total += pair[1];
    }
  }
  return total;
}

function route(text: string): RouteResult {
  let bestName = "fallback";
  let bestScore = -1;
  let bestIndex = PRIORITY.length;
  for (const name of PRIORITY_INDEX.keys()) {
    if (name === "fallback") {
      continue;
    }
    const score = scoreEntry(text, name);
    const index = PRIORITY_INDEX.get(name) ?? PRIORITY.length;
    if (score > bestScore || (score === bestScore && index < bestIndex)) {
      bestScore = score;
      bestIndex = index;
      bestName = name;
    }
  }
  if (CONFIDENCE_THRESHOLD > bestScore) {
    const fallback = BY_ENTRY.get("fallback");
    if (fallback === undefined) {
      throw new Error("missing fallback entry");
    }
    return { entry: fallback, score: bestScore };
  }
  const best = BY_ENTRY.get(bestName);
  if (best === undefined) {
    throw new Error("unknown entry: " + bestName);
  }
  return { entry: best, score: bestScore };
}

function selfTest(): number {
  const cases: Array<[string, string]> = [
    ["Execute all remaining milestone phases autonomously in Poteto style", "ralph-milestone"],
    ["Root-cause debugging with persistent state for this failing test", "ralph-debug"],
    ["debug this failing test with a reproduction", "ralph-debug"],
    ["Docs needing verification against implemented behavior", "docs-verify"],
    ["UI work needing a design contract before frontend build", "ui-contract"],
    ["PR checks are red inside the ship flow, land the stack", "ci-ship"],
    ["watch CI and land the PR", "ci-ship"],
    ["watch the PR until checks are green and report status", "watch-pr"],
    ["Ambiguous or untestable spec needing sharpened acceptance criteria", "spec-sharpen"],
    ["Discuss phase 5 and gather context before planning", "discuss-forge"],
    ["Retroactive UI audit of the implemented frontend against the UI-SPEC contract", "ui-review-loop"],
    ["Deep maintainability review of phase diff", "code-review-deep"],
    ["Roll back a phase safely", "phase-undo"],
    ["Audit AI phase eval coverage", "eval-audit"],
    ["stack the workflows together with a circuit breaker", "workflow-stack"],
    ["run the plan-build-ship workflow stack", "workflow-stack"],
    ["write a haiku about autumn rain", "fallback"],
  ];
  let failures = 0;
  for (const testCase of cases) {
    const text = testCase[0];
    const expected = testCase[1];
    const actual = route(text).entry.entry;
    const ok = actual === expected;
    console.log(
      (ok ? "PASS" : "FAIL") + ": " + JSON.stringify(text) + " -> " + actual + " (expected " + expected + ")",
    );
    if (!ok) {
      failures += 1;
    }
  }
  return failures > 0 ? 1 : 0;
}

const USAGE = [
  "Usage:",
  "  suite_route.ts \"task text here\" [--json]",
  "  suite_route.ts --shape <entry-key> [--json]",
  "  suite_route.ts --self-test",
  "  suite_route.ts --help",
  "",
  "Deterministic suite router mirroring the SKILL.md suite selection table.",
  "Entries: " + ENTRY_KEYS.join(", "),
].join("\n");

function usageError(message: string): number {
  console.error(message);
  console.error(USAGE);
  return 2;
}

function main(argv: string[]): number {
  let jsonOutput = false;
  let selfTestFlag = false;
  let shape: string | null = null;
  const taskWords: string[] = [];

  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "--help" || arg === "-h") {
      console.log(USAGE);
      return 0;
    } else if (arg === "--self-test") {
      selfTestFlag = true;
    } else if (arg === "--json") {
      jsonOutput = true;
    } else if (arg === "--shape") {
      const value = argv[i + 1];
      if (value === undefined) {
        return usageError("suite_route.ts: --shape requires a value");
      }
      shape = value;
      i += 1;
    } else if (arg.startsWith("--shape=")) {
      shape = arg.slice("--shape=".length);
    } else if (arg.startsWith("--")) {
      return usageError("suite_route.ts: unknown option " + arg);
    } else {
      // The selection log is written only by the Python twin (no --log here).
      // Node already decodes invalid UTF-8 argv bytes to U+FFFD, so task text
      // needs no surrogate clean-up and would be valid UTF-8 in a log.
      taskWords.push(arg);
    }
  }

  if (selfTestFlag) {
    return selfTest();
  }
  const taskText = taskWords.join(" ");
  if (shape !== null && taskText.trim() !== "") {
    return usageError("suite_route.ts: --shape and positional task text are mutually exclusive");
  }

  let entry: SuiteEntry;
  let score: number | null;
  if (shape !== null) {
    if (!BY_ENTRY.has(shape)) {
      return usageError("suite_route.ts: invalid --shape entry: " + shape);
    }
    const found = BY_ENTRY.get(shape);
    if (found === undefined) {
      return usageError("suite_route.ts: invalid --shape entry: " + shape);
    }
    entry = found;
    score = null;
  } else if (taskText.trim() !== "") {
    const result = route(taskText);
    entry = result.entry;
    score = result.score;
  } else {
    return usageError("suite_route.ts: task text or --shape KEY is required");
  }

  const matched = entry.entry !== "fallback";
  if (jsonOutput) {
    console.log(
      JSON.stringify({
        entry: entry.entry,
        workbook: entry.workbook,
        done_check: entry.done_check,
        score: score,
        matched: matched,
      }),
    );
  } else {
    console.log("entry=" + entry.entry);
    console.log("workbook=" + entry.workbook);
    console.log("done_check=" + entry.done_check);
  }
  return matched ? 0 : 1;
}

process.exitCode = main(process.argv.slice(2));
