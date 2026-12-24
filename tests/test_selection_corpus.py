"""Frozen selection corpus for /gsd-poteto autonomous routing.

Wave 2 of the Core catalogue expansion programme (P-SPE-25,
SPE-48086 / SPE-48087). The corpus freezes prompt shapes with their
DESIGNED expected routes, designed against the runner contract in
omp-plugin/scripts/runner.py (explicit name wins; autonomous scoring
at or above the router threshold; material ambiguity parks for HITL
with exit 3 and NO run record; below threshold falls back to
workbook-select with exit 1).

Cases whose designed route the current scorer does not yet produce
are marked xfail with the fixing wave as the reason. A case may only
move from xfail to strict when the scorer change that fixes it
lands in the same PR. That same-PR rule is enforced, not just
stated: TestXfailSequencingGuard below fails if a listed xfail
case starts routing as designed while it is still listed (the
fixing PR must promote it in the same change), and fails if a
listed case loses its expectedFailure marker without promotion.

Wave 3 (SPE-48090) promoted the last xfail case strict: the
programme brief parks via the runner's programme-shape guard, and
XFAIL_CASES is empty; the guard machinery stays as the enforcement
mechanism for any future xfail case.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import json
import sys
import tempfile
import unittest
from collections.abc import Callable, Iterable
from pathlib import Path
from types import ModuleType
from typing import Any, TYPE_CHECKING

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"
REGISTRY = REPO_ROOT / "omp-plugin" / "registry" / "tools.json"


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load("runner_corpus_under_test", SCRIPTS / "runner.py")
REGISTRY_DATA = json.loads(REGISTRY.read_text())

WAVE3 = "Wave 3 selection hardening (SPE-48090) owns this fix"

# The expansion programme's commissioning brief, verbatim (the
# recorded 2026-12-11 mis-selection: it selected ci-ship at score 3
# on the single suite cue (land|merge|ship)...(pr|stack|branch)).
PROGRAMME_BRIEF = (
    "/gsd-poteto ultrathink orchestrate workflowz Program our "
    "codebases code quality and programming patterns "
    "State-of-the-Art, Best-in-Class, Production-Grade and "
    "Enterprise-Ready. Please program our Linear Issues and Sub "
    "Issues through Notion for GSD-Cores Phases on outstanding "
    "Milestones. Please ask our blocking questions using HITL Cards "
    "and merge our code to the Main branch via PR's using Code "
    "Review with all Green CI's. So we're expanding our Core "
    "(gsd-pstack) with more Tools which are cross-project "
    "resources. So we have a lot of powerful GSD-Core features "
    "which we can leverage into Workflows written in Python for "
    "Cursor plugins which are predominantly skills. Please keep "
    "expanding our catalogue and ensure these are autonomously run "
    "as subcommand modules next to our /gsd-poteto based on the "
    "prompt so we only have to run the 1 slash command to access "
    "all of our new logic intelligently"
)

# P31 U2.D workbook tools (AC-WB-2/3/6, AC-CORPUS-1): the eight
# entries added before lifecycle, each with a canonical-phrase
# positive in SINGLE_TASK_CASES below.
P31_WORKBOOK_TOOLS = (
    "perf-issue",
    "refactor",
    "investigate",
    "visual-parity",
    "trace-forensics",
    "runtime-forensics",
    "design-eval",
    "author-skill",
)

# P35 (v8 AC-WIRE): the six prior-session tools registered after the
# eight P31 workbook tools, each with a canonical-phrase positive in
# SINGLE_TASK_CASES below.
P35_ORPHAN_TOOLS = (
    "workbook-sync",
    "cursor-brief",
    "lifecycle-next",
    "poteto-explain",
    "review-gate",
    "sync-ledger",
)

# P36 (v8 AC-FANOUT): the fan-out binding tool registered after the six
# P35 prior-session tools, with a canonical-phrase positive below.
P36_FANOUT_TOOL = "fanout-dispatch"

# (id, prompt, designed mode, designed tool)
SINGLE_TASK_CASES = [
    ("ship_green_pr",
     "merge the PR once CI is green and ship this branch",
     "autonomous", "ci-ship"),
    ("debug_crash",
     "debug this crash: the worker throws a stack trace on startup, "
     "find the bug",
     "autonomous", "ralph-debug"),
    ("run_milestone",
     "run the milestone: execute all phases of milestone v3 until "
     "every completion criterion passes",
     "autonomous", "ralph-milestone"),
    ("verify_docs",
     "verify the documentation matches the code and fix any stale "
     "docs",
     "autonomous", "docs-verify"),
    ("compat_check",
     "check compatibility between the two agents and their interop "
     "surface",
     "autonomous", "compat-pass"),
    ("statechart_check",
     "verify the statechart for this state machine with formal "
     "methods",
     "autonomous", "statechart-verify"),
    ("scaffold_plugin",
     "scaffold a new plugin for the catalogue",
     "autonomous", "plugin-forge"),
    ("review_feedback_fix",
     "fix the review comments on this PR and address the code "
     "review feedback",
     "autonomous", "review-fix"),
    ("uat_signoff",
     "verify the UAT criteria for phase 2 and sign off user "
     "acceptance",
     "autonomous", "verify-uat"),
    ("execute_wave",
     "execute the next wave of the plan, run the planned tasks in "
     "order",
     "autonomous", "execute-wave"),
    ("full_lifecycle",
     "take this project through its lifecycle stages from discuss "
     "to verify",
     "autonomous", "lifecycle"),
    ("undo_phase",
     "undo the last phase and roll back its changes",
     "autonomous", "phase-undo"),
    ("spike_prototype",
     "build a quick spike prototype to test whether this approach "
     "works",
     "autonomous", "spike-prototype"),
    ("sharpen_spec",
     "sharpen this vague spec into clear requirements",
     "autonomous", "spec-sharpen"),
    # P30 watch-pr (AC-WB-4): watch-only prompts route to watch-pr,
    # never ci-ship; the complementary watch-and-land case is frozen
    # beside ship_green_pr above (its route stays ci-ship).
    ("watch_pr_status",
     "watch CI and report status",
     "autonomous", "watch-pr"),
    ("babysit_pr",
     "babysit this PR watch-only and report status",
     "autonomous", "watch-pr"),
    # P31 U2.D (AC-CORPUS-1): canonical phrases for the eight new
    # workbook tools (design-n4 section 5 seed patterns). Each must
    # route to its tool with margin >= 2 over the best rival (see
    # TestCoverageSet's score_tool recompute below).
    ("profile_slow_query_perf",
     "profile and fix the slow query performance issue",
     "autonomous", "perf-issue"),
    ("behavior_preserving_refactor",
     "behavior-preserving restructure of the parser",
     "autonomous", "refactor"),
    ("open_question_cache_behaves",
     "open question how the cache behaves",
     "autonomous", "investigate"),
    ("pixel_exact_visual_parity",
     "pixel-exact match against the reference rendering",
     "autonomous", "visual-parity"),
    ("diagnose_cpuprofile_trace",
     "diagnose the existing cpuprofile trace",
     "autonomous", "trace-forensics"),
    ("instrument_live_process",
     "instrument the live production process",
     "autonomous", "runtime-forensics"),
    ("design_scored_eval_preregistration",
     "designing a scored evaluation with preregistration",
     "autonomous", "design-eval"),
    ("draft_new_reusable_skill",
     "drafting a new reusable skill",
     "autonomous", "author-skill"),
    # P32 U3.A (n3 section 5): promoted from XFAIL_CASES alongside
    # the six synonym pattern appends in suite_route.py/.ts.
    ("ship_synonym_land_pr",
     "land this pull request, the checks are passing, merge it "
     "to main",
     "autonomous", "ci-ship"),
    ("security_audit",
     "run a security audit of the auth flow, check for "
     "vulnerabilities and threats",
     "autonomous", "secure-gate"),
    ("forge_plan",
     "forge a plan for the new feature: break it into phases "
     "with tasks",
     "autonomous", "plan-forge"),
    # P35 (v8 AC-WIRE-2): canonical positives for the six registered
    # prior-session tools. Each must route to its tool with margin
    # >= 2 over the best rival (TestCoverageSet recompute below).
    ("workbook_sync_record",
     "run workbook sync to record the chosen workbook for this "
     "phase",
     "autonomous", "workbook-sync"),
    ("cursor_brief_handoff",
     "build a cursor brief from the phase plan for the cursor "
     "agent",
     "autonomous", "cursor-brief"),
    ("lifecycle_next_step",
     "ask lifecycle next which step runs next for this repo",
     "autonomous", "lifecycle-next"),
    ("poteto_explain_selection",
     "poteto explain this selection: what would poteto do with "
     "the prompt",
     "autonomous", "poteto-explain"),
    ("review_gate_evidence",
     "run the review gate on the 5/5 review evidence checklist",
     "autonomous", "review-gate"),
    ("sync_ledger_tracker",
     "use the sync ledger for tracker sync of the linear issues",
     "autonomous", "sync-ledger"),
    # P36 (v8 AC-FANOUT): canonical positive for the fan-out binding
    # tool (margin >= 2 over quick-fanout, the best rival).
    ("fanout_dispatch_wave",
     "fanout dispatch the wave to bound workers",
     "autonomous", "fanout-dispatch"),
    # P50 (v12): workflow-stack first-class suite entry; its canonical
    # phrase names the stack shape and the circuit breaker.
    ("workflow_stack_circuit",
     "run the plan-build-ship workflow stack with a circuit breaker",
     "autonomous", "workflow-stack"),
]

RESUME_CASES = [
    ("resume_yesterday",
     "resume the run we started yesterday and pick up where we "
     "left off",
     "autonomous", "resume-pickup"),
    ("resume_previous_session",
     "continue the previous session, pick up where we left off",
     "autonomous", "resume-pickup"),
]

# (id, prompt, designed mode, designed tool, xfail reason)
# P32 U3.A emptied this list: all three former xfails promoted to
# strict above. The programme-brief case (TestProgrammeShape) is the
# sole remaining xfail and stays marked (n3 section 5 non-goal).
XFAIL_CASES: list[tuple[str, str, str, str, str]] = []

# P32 U3.A (AC-CORPUS-2/3, n3 sections 6.2-6.4): per-tool negatives,
# designed parked ties, and first-token dispatch cases.
#
# NEGATIVE_CASES entries: (id, prompt, expected_tool, must_not_tool).
# Compact generation, not a 79-row hand table: every registry tool
# (79, live order) gets exactly one negative whose prompt is a rival
# tool's canonical positive phrase (rotated through the autonomous
# SINGLE_TASK_CASES pool, skipping the target itself). The prompt
# must autonomously select its designed rival tool and must NOT
# select the target tool. TestNegativeCoverage pins the target set
# to the live registry so a new tool without a negative fails here.
_POSITIVE_POOL = [
    (prompt, tool) for _cid, prompt, mode, tool in SINGLE_TASK_CASES
    if mode == "autonomous"
]
NEGATIVE_CASES = []
for _idx, _tool in enumerate(REGISTRY_DATA["tools"]):
    _target = _tool["name"]
    for _step in range(len(_POSITIVE_POOL)):
        _prompt, _designed = _POSITIVE_POOL[
            (_idx + _step) % len(_POSITIVE_POOL)]
        if _designed != _target:
            break
    NEGATIVE_CASES.append(
        (f"neg_{_target}", _prompt, _designed, _target))
del _idx, _tool, _target, _step, _prompt, _designed

# (id, prompt): designed material-difference ties that must park
# (exit 3, mode parked, no run record). The plugin pair is the
# pre-existing frozen case; the rest are cross-kind pairs (task vs
# gsd) plus a same-kind/different-subagent pair built on the new
# section-5 synonym patterns.
PARKED_CASES = [
    ("park_plugin_pair",
     "review this plugin submission and scaffold a new plugin "
     "like it"),
    ("park_stats_digest",
     "show gsd stats and tell me what did i get done"),
    ("park_statechart_planning_health",
     "formal methods statechart and planning health"),
    ("park_secure_planforge",
     "run a security audit and forge a plan for phase 2"),
]

# (id, prompt, explicit, designed mode, designed tool,
#  designed effective_prompt). `explicit` models the CLI --tool
# flag (dispatch explicit=); it must beat a first-token hit.
FIRST_TOKEN_CASES = [
    ("ft_hit", "ci-ship land this pull request", None,
     "explicit_first_token", "ci-ship", "land this pull request"),
    ("ft_hit_colon", "plan-forge: forge a plan for phase 2", None,
     "explicit_first_token", "plan-forge",
     "forge a plan for phase 2"),
    ("ft_hit_slash", "/secure-gate run a security audit", None,
     "explicit_first_token", "secure-gate", "run a security audit"),
    ("ft_hit_case", "RALPH-DEBUG debug this crash", None,
     "explicit_first_token", "ralph-debug", "debug this crash"),
    ("ft_workbook", "workbook-select pick a workbook", None,
     "explicit_first_token", "workbook-select", "pick a workbook"),
    ("ft_unknown_name", "ci-ships land the pr", None,
     "autonomous", "ci-ship", "ci-ships land the pr"),
    ("ft_unknown_word", "frobnicate the widget", None,
     "fallback", "workbook-select", "frobnicate the widget"),
    ("ft_not_first", "please run ci-ship now", None,
     "autonomous", "ci-ship", "please run ci-ship now"),
    ("ft_underscore", "ci_ship land the pr", None,
     "autonomous", "ci-ship", "ci_ship land the pr"),
    ("ft_tool_precedence", "ralph-debug debug this crash",
     "ci-ship", "explicit", "ci-ship",
     "ralph-debug debug this crash"),
]

EXIT_BY_MODE = {
    "autonomous": runner.EXIT_OK,
    "explicit": runner.EXIT_OK,
    "explicit_first_token": runner.EXIT_OK,
    "fallback": runner.EXIT_FALLBACK,
    "parked": runner.EXIT_BLOCKED,
}


if TYPE_CHECKING:
    _CorpusBase = unittest.TestCase
else:
    _CorpusBase = object


class CorpusMixin(_CorpusBase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)

    def check_route(self, prompt: str, mode: str, tool: str, explicit: str | None = None) -> dict[str, Any]:
        code, out = runner.dispatch(
            self.repo, REGISTRY_DATA, prompt=prompt, explicit=explicit)
        selection = out["selection"]
        self.assertEqual(selection["mode"], mode)
        self.assertEqual(selection["tool"], tool)
        self.assertEqual(code, EXIT_BY_MODE[mode])
        # Symmetric with check_parked's no-records assertion: a routed
        # selection must persist exactly one run record, for the
        # designed tool, in the designed mode. A route that stopped
        # recording -- or recorded a different tool -- fails here, not
        # just on the selection dict.
        records = list((self.repo / ".gsd").rglob("runs/*.json"))
        self.assertEqual(len(records), 1,
                         "a routed selection must record exactly "
                         "one run")
        record = json.loads(records[0].read_text())
        self.assertEqual(record["tool"], tool)
        self.assertEqual(record["selection"]["mode"], mode)
        self.assertEqual(record["status"], "selected")
        result: dict[str, Any] = out
        return result

    def check_parked(self, prompt: str) -> dict[str, Any]:
        code, out = runner.dispatch(
            self.repo, REGISTRY_DATA, prompt=prompt)
        self.assertEqual(code, runner.EXIT_BLOCKED)
        self.assertEqual(out["selection"]["mode"], "parked")
        self.assertEqual(out["hitl"]["action"], "yield")
        records = list((self.repo / ".gsd").rglob("runs/*.json"))
        self.assertEqual(records, [],
                         "a parked selection must record no run")
        result: dict[str, Any] = out
        return result


def _make_single(case_id: str, prompt: str, mode: str, tool: str) -> Callable[[CorpusMixin], None]:
    def test(self: CorpusMixin) -> None:
        self.check_route(prompt, mode, tool)
    test.__name__ = f"test_single_{case_id}"
    return test


def _make_resume(case_id: str, prompt: str, mode: str, tool: str) -> Callable[[CorpusMixin], None]:
    def test(self: CorpusMixin) -> None:
        self.check_route(prompt, mode, tool)
    test.__name__ = f"test_resume_{case_id}"
    return test


def _make_xfail(case_id: str, prompt: str, mode: str, tool: str, reason: str) -> Callable[[CorpusMixin], None]:
    @unittest.expectedFailure
    def test(self: CorpusMixin) -> None:
        self.check_route(prompt, mode, tool)
    test.__name__ = f"test_xfail_{case_id}"
    test.__doc__ = reason
    return test


class TestDesignedRoutes(CorpusMixin, unittest.TestCase):
    """One generated test per frozen corpus case."""


for _cid, _p, _m, _t in SINGLE_TASK_CASES:
    setattr(TestDesignedRoutes, f"test_single_{_cid}",
            _make_single(_cid, _p, _m, _t))
for _cid, _p, _m, _t in RESUME_CASES:
    setattr(TestDesignedRoutes, f"test_resume_{_cid}",
            _make_resume(_cid, _p, _m, _t))
for _cid, _p, _m, _t, _r in XFAIL_CASES:
    setattr(TestDesignedRoutes, f"test_xfail_{_cid}",
            _make_xfail(_cid, _p, _m, _t, _r))


def _make_negative(case_id: str, prompt: str, expected_tool: str, must_not_tool: str) -> Callable[[CorpusMixin], None]:
    def test(self: CorpusMixin) -> None:
        out = self.check_route(prompt, "autonomous", expected_tool)
        self.assertNotEqual(
            out["selection"]["tool"], must_not_tool,
            f"{must_not_tool} must not be selected by a rival "
            f"tool's canonical prompt {prompt!r}")
    test.__name__ = f"test_negative_{case_id}"
    return test


def _make_parked(case_id: str, prompt: str) -> Callable[[CorpusMixin], None]:
    def test(self: CorpusMixin) -> None:
        self.check_parked(prompt)
    test.__name__ = f"test_parked_{case_id}"
    return test


def _make_first_token(case_id: str, prompt: str, explicit: str | None, mode: str, tool: str,
                      effective_prompt: str) -> Callable[[CorpusMixin], None]:
    def test(self: CorpusMixin) -> None:
        code, out = runner.dispatch(
            self.repo, REGISTRY_DATA, prompt=prompt, explicit=explicit)
        selection = out["selection"]
        self.assertEqual(selection["mode"], mode)
        self.assertEqual(selection["tool"], tool)
        self.assertEqual(code, EXIT_BY_MODE[mode])
        self.assertEqual(selection["effective_prompt"],
                         effective_prompt)
    test.__name__ = f"test_first_token_{case_id}"
    return test


class TestNegativeCases(CorpusMixin, unittest.TestCase):
    """One generated must-NOT-select test per registry tool."""


class TestParkedCases(CorpusMixin, unittest.TestCase):
    """One generated exit-3 park test per designed tie."""


class TestFirstTokenCases(CorpusMixin, unittest.TestCase):
    """One generated first-token dispatch test per case."""


for _cid, _p, _exp, _must_not in NEGATIVE_CASES:
    setattr(TestNegativeCases, f"test_negative_{_cid}",
            _make_negative(_cid, _p, _exp, _must_not))
for _cid, _p in PARKED_CASES:
    setattr(TestParkedCases, f"test_parked_{_cid}",
            _make_parked(_cid, _p))
for _case in FIRST_TOKEN_CASES:
    setattr(TestFirstTokenCases, f"test_first_token_{_case[0]}",
            _make_first_token(*_case))


class TestNegativeCoverage(CorpusMixin, unittest.TestCase):
    """Meta-pin: the negative set covers the live registry exactly."""

    def test_every_registry_tool_has_exactly_one_negative(self) -> None:
        registry_names = [tool["name"] for tool in REGISTRY_DATA["tools"]]
        targets = [must_not for _cid, _p, _exp, must_not
                   in NEGATIVE_CASES]
        self.assertEqual(len(registry_names), 79)
        self.assertEqual(targets, registry_names,
                         "NEGATIVE_CASES must carry one negative per "
                         "live registry tool, in registry order")
        for _cid, _prompt, expected, must_not in NEGATIVE_CASES:
            self.assertNotEqual(expected, must_not)


class TestProgrammeShape(CorpusMixin, unittest.TestCase):
    def test_programme_brief_must_not_select_ci_ship(self) -> None:
        # Designed route: a programme-commissioning prompt is not a
        # single-tool task; it must park for HITL, never autonomously
        # select ci-ship on merge vocabulary. Promoted strict in
        # Wave 3 (SPE-48090): the runner's programme-shape guard
        # parks it before scoring, and the park carries the guard's
        # own reason -- not an ambiguity park.
        out = self.check_parked(PROGRAMME_BRIEF)
        self.assertEqual(out["hitl"]["reason"],
                         "programme-shaped-prompt")
        self.assertNotEqual(out["selection"]["tool"], "ci-ship")

    def test_tracker_vocabulary_without_programme_scope_does_not_park(self) -> None:
        # F-1: tracker/tooling vocabulary alone (notion, catalogue,
        # slash command, subcommand, blocking questions, HITL) never
        # parks: no programme-scope marker is present.
        selection = runner.select_tool(
            REGISTRY_DATA,
            "update the Notion catalogue entry for the slash command, "
            "subcommands and blocking questions in the HITL guide",
            None)
        self.assertNotEqual(selection.get("reason"),
                            "programme-shaped-prompt")

    def test_programme_scope_without_supporting_markers_does_not_park(self) -> None:
        selection = runner.select_tool(
            REGISTRY_DATA, "program our codebases cleanly", None)
        self.assertNotEqual(selection.get("reason"),
                            "programme-shaped-prompt")

    def test_scope_plus_one_marker_below_threshold_does_not_park(self) -> None:
        selection = runner.select_tool(
            REGISTRY_DATA,
            "program our codebases and update the linear issues", None)
        self.assertNotEqual(selection.get("reason"),
                            "programme-shaped-prompt")

    def test_scope_plus_two_markers_parks_for_programme(self) -> None:
        code, out = runner.dispatch(
            self.repo, REGISTRY_DATA,
            prompt="program our codebases, file linear issues and "
                   "sub-issues")
        self.assertEqual(code, runner.EXIT_BLOCKED)
        self.assertEqual(out["selection"]["mode"], "parked")
        self.assertEqual(out["hitl"]["reason"],
                         "programme-shaped-prompt")
        self.assertEqual(
            list((self.repo / ".gsd").rglob("runs/*.json")), [])


class TestXfailSequencingGuard(CorpusMixin, unittest.TestCase):
    """Enforce the xfail -> strict same-PR rule (STATE decision 23).

    Two directions, both mechanical rather than prose:

    - A case still listed in XFAIL_CASES must still FAIL its
      designed-route check today. If a scorer fix lands and the
      case starts routing as designed while it is still listed and
      marked, this guard fails and names the promotion the fixing
      PR must make in that same change.
    - Every listed case must still carry its expectedFailure marker.
      Removing a marker without promoting the case out of the list
      fails here, as well as in the now-strict case test itself.

    XFAIL_CASES is empty since Wave 3 (SPE-48090) promoted the last
    xfail case strict; both tests then pass vacuously and stand
    ready for the next xfail case.
    """

    def test_xfail_cases_still_fail_as_designed(self) -> None:
        for case_id, prompt, mode, tool, _reason in XFAIL_CASES:
            with self.subTest(case=case_id):
                with self.assertRaises(
                        AssertionError,
                        msg=(f"xfail case {case_id!r} now routes as "
                             "designed: promote it to a strict case "
                             "in this same PR (move it out of "
                             "XFAIL_CASES) alongside the scorer fix")):
                    self.check_route(prompt, mode, tool)

    def test_xfail_markers_match_the_listed_cases(self) -> None:
        marked = {
            name for name in dir(TestDesignedRoutes)
            if name.startswith("test_xfail_")
            and getattr(getattr(TestDesignedRoutes, name),
                        "__unittest_expecting_failure__", False)
        }
        listed = {f"test_xfail_{case_id}"
                  for case_id, *_rest in XFAIL_CASES}
        self.assertEqual(
            marked, listed,
            "expectedFailure markers and XFAIL_CASES disagree: a "
            "marker was removed or added without the matching "
            "promotion/scorer change in the same PR")


class TestCoverageSet(CorpusMixin, unittest.TestCase):
    """Coverage pins against the LIVE registry (no hardcoded tool list
    beyond the frozen count row): P31 took the registry 63 -> 71
    tools by adding the eight workbook tools before lifecycle, and
    P35 took it 71 -> 77 with the six registered prior-session tools,
    P36 took it 77 -> 78 with the fan-out binding tool, and
    P47 took it 78 -> 79 with the workflow-stack tool;
    every designed corpus route must name a tool that exists in
    that registry."""

    def test_live_registry_is_79_tools_including_watch_pr(self) -> None:
        names = [tool["name"] for tool in REGISTRY_DATA["tools"]]
        # Frozen count row (REQUIREMENTS section A, AC-COUNT-1):
        # 63 (incl. watch-pr) + the eight P31 workbook tools + the
        # six P35 prior-session tools + the P36 fan-out binding tool
        # + the P47 workflow-stack tool.
        self.assertEqual(len(names), 79)
        self.assertEqual(len(names), len(set(names)))
        self.assertIn("watch-pr", names)
        self.assertIn("ci-ship", names)
        for tool_name in P31_WORKBOOK_TOOLS:
            self.assertIn(tool_name, names)
        for tool_name in P35_ORPHAN_TOOLS:
            self.assertIn(tool_name, names)
        self.assertIn(P36_FANOUT_TOOL, names)

    def test_watch_pr_has_a_positive_case_and_all_designed_tools_exist(self) -> None:
        registry_names = {tool["name"] for tool in REGISTRY_DATA["tools"]}
        designed = (
            {tool for _id, _p, _m, tool in SINGLE_TASK_CASES}
            | {tool for _id, _p, _m, tool in RESUME_CASES}
            | {tool for _id, _p, _m, tool, _r in XFAIL_CASES}
        )
        self.assertLessEqual(designed, registry_names)
        positives = {tool for _id, _p, _m, tool in SINGLE_TASK_CASES}
        self.assertIn("watch-pr", positives)
        self.assertIn("ci-ship", positives)

    def test_p31_eight_have_positive_cases(self) -> None:
        positives = {tool for _id, _p, _m, tool in SINGLE_TASK_CASES}
        for tool_name in P31_WORKBOOK_TOOLS:
            self.assertIn(tool_name, positives)

    def test_p31_canonical_phrases_route_with_margin_at_least_two(self) -> None:
        # Recompute the runner's own scores (runner.score_tool over
        # the live registry, fallback excluded as in select_tool):
        # each canonical phrase's designed tool must clear the
        # confidence threshold and beat the best rival by >= 2, so
        # the route is a scored win, never a tie or a thin margin.
        cases = [
            case for case in SINGLE_TASK_CASES
            if case[3] in P31_WORKBOOK_TOOLS
        ]
        self.assertEqual(
            {tool for _id, _p, _m, tool in cases},
            set(P31_WORKBOOK_TOOLS),
        )
        threshold = runner.suite_route.CONFIDENCE_THRESHOLD
        for case_id, prompt, _mode, target in cases:
            with self.subTest(case=case_id, tool=target):
                scores = {
                    tool["name"]: runner.score_tool(prompt, tool)[0]
                    for tool in REGISTRY_DATA["tools"]
                    if tool["name"] != runner.FALLBACK_TOOL
                }
                best_other_name, best_other = max(
                    ((name, score) for name, score
                     in scores.items() if name != target),
                    key=lambda item: item[1],
                )
                self.assertGreaterEqual(scores[target], threshold)
                self.assertGreaterEqual(
                    scores[target] - best_other, 2,
                    f"{target} scores {scores[target]} vs best other "
                    f"{best_other_name} {best_other} on {prompt!r}: "
                    "margin below 2")

    def test_p35_six_have_positive_cases(self) -> None:
        positives = {tool for _id, _p, _m, tool in SINGLE_TASK_CASES}
        for tool_name in P35_ORPHAN_TOOLS:
            self.assertIn(tool_name, positives)

    def test_p35_canonical_phrases_route_with_margin_at_least_two(self) -> None:
        # Same recompute as the P31 margin test: each canonical
        # phrase's designed tool must clear the confidence threshold
        # and beat the best rival by >= 2 (v8 AC-WIRE-2).
        cases = [
            case for case in SINGLE_TASK_CASES
            if case[3] in P35_ORPHAN_TOOLS
        ]
        self.assertEqual(
            {tool for _id, _p, _m, tool in cases},
            set(P35_ORPHAN_TOOLS),
        )
        threshold = runner.suite_route.CONFIDENCE_THRESHOLD
        for case_id, prompt, _mode, target in cases:
            with self.subTest(case=case_id, tool=target):
                scores = {
                    tool["name"]: runner.score_tool(prompt, tool)[0]
                    for tool in REGISTRY_DATA["tools"]
                    if tool["name"] != runner.FALLBACK_TOOL
                }
                best_other_name, best_other = max(
                    ((name, score) for name, score
                     in scores.items() if name != target),
                    key=lambda item: item[1],
                )
                self.assertGreaterEqual(scores[target], threshold)
                self.assertGreaterEqual(
                    scores[target] - best_other, 2,
                    f"{target} scores {scores[target]} vs best other "
                    f"{best_other_name} {best_other} on {prompt!r}: "
                    "margin below 2")

    def test_p36_fanout_has_a_positive_case(self) -> None:
        positives = {tool for _id, _p, _m, tool in SINGLE_TASK_CASES}
        self.assertIn(P36_FANOUT_TOOL, positives)

    def test_p36_canonical_phrase_routes_with_margin_at_least_two(self) -> None:
        # The fan-out binding tool's canonical phrase must clear the
        # threshold and beat the best rival (quick-fanout) by >= 2
        # (v8 AC-FANOUT, corpus contract).
        cases = [
            case for case in SINGLE_TASK_CASES
            if case[3] == P36_FANOUT_TOOL
        ]
        self.assertEqual(len(cases), 1)
        threshold = runner.suite_route.CONFIDENCE_THRESHOLD
        for case_id, prompt, _mode, target in cases:
            with self.subTest(case=case_id, tool=target):
                scores = {
                    tool["name"]: runner.score_tool(prompt, tool)[0]
                    for tool in REGISTRY_DATA["tools"]
                    if tool["name"] != runner.FALLBACK_TOOL
                }
                best_other_name, best_other = max(
                    ((name, score) for name, score
                     in scores.items() if name != target),
                    key=lambda item: item[1],
                )
                self.assertGreaterEqual(scores[target], threshold)
                self.assertGreaterEqual(
                    scores[target] - best_other, 2,
                    f"{target} scores {scores[target]} vs best other "
                    f"{best_other_name} {best_other} on {prompt!r}: "
                    "margin below 2")


class TestAmbiguousShape(CorpusMixin, unittest.TestCase):
    def test_plugin_review_vs_forge_parks(self) -> None:
        # plugin-review and plugin-forge are materially different
        # tools scoring within the ambiguity margin: park, exit 3,
        # no run recorded.
        self.check_parked(
            "review this plugin submission and scaffold a new "
            "plugin like it")

    def test_underspecified_falls_back(self) -> None:
        # No tool scores at threshold: the designed route is the
        # router's own fallback, workbook-select at exit 1.
        self.check_route("make it better", "fallback",
                         "workbook-select")


class TestExplicitShape(CorpusMixin, unittest.TestCase):
    def test_explicit_name_wins(self) -> None:
        self.check_route("beta build everything", "explicit",
                         "ci-ship", explicit="ci-ship")

    def test_explicit_name_wins_over_programme_text(self) -> None:
        # Even the programme brief routes explicitly when a tool is
        # named in the prompt text itself. The name is detected from
        # the text (suite_route.route_with_selection -- the
        # prompt-based explicit detection), and the detected name is
        # what the host hands to dispatch as explicit=. The target
        # tool is derived from the live registry -- the first
        # suite-covered tool the brief does not already name -- never
        # hardcoded, so a registry rename does not break this test
        # and the win is attributable to the prepended name alone.
        suite_route = runner.suite_route
        # Pin the target derivation to a stable order independent of
        # registry order: the alphabetically first suite-covered tool
        # the brief does not already name. Recomputing over the
        # reversed registry must name the same target.
        def _derive(tools: Iterable[dict[str, Any]]) -> list[str]:
            return sorted(
                tool["name"] for tool in tools
                if tool["name"] in suite_route.ENTRY_KEYS
                and tool["name"] not in PROGRAMME_BRIEF.lower())
        candidates = _derive(REGISTRY_DATA["tools"])
        self.assertEqual(candidates,
                         _derive(reversed(REGISTRY_DATA["tools"])))
        target = candidates[0]
        prompt = f"{target}: {PROGRAMME_BRIEF}"
        detected = suite_route.route_with_selection(prompt)
        self.assertEqual(detected["mode"], "explicit")
        self.assertEqual(detected["entry"], target)
        self.check_route(prompt, "explicit", target,
                         explicit=detected["entry"])

    def test_unknown_explicit_name_refused(self) -> None:
        with self.assertRaises(runner.RunnerError):
            runner.dispatch(self.repo, REGISTRY_DATA,
                            prompt="anything", explicit="no-such-tool")


if __name__ == "__main__":
    unittest.main()
