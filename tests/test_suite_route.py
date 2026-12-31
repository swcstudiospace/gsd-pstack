"""Stdlib unittest suite for omp-plugin/scripts/suite_route.py.

Import is by path via importlib (no package needed). Deterministic,
no network, no repo writes.
Run: python3 -m unittest discover -s tests
"""

import contextlib
import importlib.util
import io
import json
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "suite_route.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("suite_route_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


suite_route = _load()


def _load_runner() -> ModuleType:
    path = SCRIPT.with_name("runner.py")
    spec = importlib.util.spec_from_file_location("runner_under_suite_route_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


_TS_RUNTIME_CACHE: dict[str, str | None] = {}


def _ts_runtime(twin: Path) -> str | None:
    """A runtime that can execute the TypeScript twin, or None (cached)."""
    cache_key = str(twin)
    if cache_key in _TS_RUNTIME_CACHE:
        return _TS_RUNTIME_CACHE[cache_key]
    result: str | None = None
    for name in ("bun", "node"):
        path = shutil.which(name)
        if path is None:
            continue
        try:
            probe = subprocess.run([path, str(twin), "--self-test"], capture_output=True, timeout=60, check=False)
        except subprocess.TimeoutExpired:
            continue
        if probe.returncode == 0:
            result = path
            break
    _TS_RUNTIME_CACHE[cache_key] = result
    return result


class TestKnownShapes(unittest.TestCase):
    def test_self_test_cases_route_as_expected(self) -> None:
        cases = [
            ("Execute all remaining milestone phases autonomously in Poteto style", "ralph-milestone"),
            ("Root-cause debugging with persistent state for this failing test", "ralph-debug"),
            ("debug this failing test with a reproduction", "ralph-debug"),
            ("Docs needing verification against implemented behavior", "docs-verify"),
            ("UI work needing a design contract before frontend build", "ui-contract"),
            ("PR checks are red inside the ship flow, land the stack", "ci-ship"),
            ("watch CI and land the PR", "ci-ship"),
            ("watch CI and report status", "watch-pr"),
            ("babysit this PR watch-only and report status", "watch-pr"),
            ("Ambiguous or untestable spec needing sharpened acceptance criteria", "spec-sharpen"),
            ("Discuss phase 5 and gather context before planning", "discuss-forge"),
            ("gather context before planning phase 3", "discuss-forge"),
            ("discuss-phase 4 through adaptive questioning", "discuss-forge"),
            ("Retroactive UI audit of the implemented frontend against the UI-SPEC contract", "ui-review-loop"),
            ("Deep maintainability review of phase diff", "code-review-deep"),
            ("Roll back a phase safely", "phase-undo"),
            ("Audit AI phase eval coverage", "eval-audit"),
            ("stack the workflows together with a circuit breaker", "workflow-stack"),
            ("run the plan-build-ship workflow stack", "workflow-stack"),
            ("write a haiku about autumn rain", "fallback"),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                entry, score = suite_route.route(text)
                self.assertEqual(entry["entry"], expected)
                self.assertIsInstance(score, int)

    def test_watch_pr_routable_and_watch_and_land_stays_ci_ship(self) -> None:
        # AC-WB-4: watch-only routes to watch-pr; watch-and-land is
        # ci-ship (landing wins), never watch-pr alone.
        result = suite_route.route_with_selection("watch CI and report status")
        self.assertEqual(result["mode"], "autonomous")
        self.assertEqual(result["entry"], "watch-pr")
        entry, _score = suite_route.route("watch CI and land the PR")
        self.assertEqual(entry["entry"], "ci-ship")
        self.assertNotEqual(entry["entry"], "watch-pr")
        # Bare-name routability for the new entry, stated explicitly
        # (the ENTRY_KEYS loop below exercises it generically).
        self.assertIn("watch-pr", suite_route.ENTRY_KEYS)
        entry, score = suite_route.route("please run watch-pr now")
        self.assertEqual(entry["entry"], "watch-pr")
        self.assertGreaterEqual(score, 5)
        self.assertGreaterEqual(suite_route.score_entry("watch-pr", "watch-pr"), 5)

    def test_workflow_stack_routes_and_respects_rivals(self) -> None:
        for text in (
            "stack the workflows together with a circuit breaker",
            "run the plan-build-ship workflow stack",
            "run the review-ladder stack",
            "run the debug-to-proof stack",
            "run the ui-deliver stack",
            "run the milestone-run workflow stack",
        ):
            with self.subTest(text=text):
                entry, score = suite_route.route(text)
                self.assertEqual(entry["entry"], "workflow-stack")
                self.assertIsInstance(score, int)
        for text, expected in [
            ("PR checks are red inside the ship flow, land the stack", "ci-ship"),
            ("debug this failing test with a reproduction", "ralph-debug"),
            ("watch CI and land the PR", "ci-ship"),
        ]:
            with self.subTest(text=text):
                entry, _score = suite_route.route(text)
                self.assertEqual(entry["entry"], expected)
                self.assertNotEqual(entry["entry"], "workflow-stack")
        # The generic word "stack" alone never selects workflow-stack
        # (no bare \bstack\b pattern): a ship/land prompt keeps ci-ship.
        self.assertEqual(
            suite_route.score_entry("PR checks are red inside the ship flow, land the stack", "workflow-stack"), 0
        )
        self.assertLess(suite_route.score_entry("land the stack", "workflow-stack"), suite_route.CONFIDENCE_THRESHOLD)

    def test_each_entry_key_is_routable_by_bare_name(self) -> None:
        for key in suite_route.ENTRY_KEYS:
            if key == "fallback":
                continue
            with self.subTest(key=key):
                entry, score = suite_route.route(f"please run {key} now")
                self.assertEqual(entry["entry"], key)
                self.assertGreaterEqual(score, 5)

    def test_discuss_forge_does_not_steal_plan_or_spec_intents(self) -> None:
        for text, expected in [
            ("Phase needs a detailed, verifiable plan before build", "plan-forge"),
            ("create a detailed verifiable plan for phase 3 before build", "plan-forge"),
            ("Ambiguous or untestable spec needing sharpened acceptance criteria", "spec-sharpen"),
        ]:
            with self.subTest(text=text):
                entry, _ = suite_route.route(text)
                self.assertEqual(entry["entry"], expected)
                self.assertLess(
                    suite_route.score_entry(text, "discuss-forge"),
                    suite_route.score_entry(text, expected),
                )

    def test_discuss_forge_entry_contract(self) -> None:
        entry, score = suite_route.route("Discuss phase 5")
        self.assertEqual(entry["entry"], "discuss-forge")
        self.assertGreaterEqual(score, suite_route.CONFIDENCE_THRESHOLD)
        self.assertEqual(entry["workbook"], "command-suite.md#discuss-forge (gsd-discuss-phase)")
        self.assertIn("CONTEXT.md", entry["done_check"])

    def test_entry_dict_shape(self) -> None:
        entry, _ = suite_route.route("Root-cause debugging with persistent state")
        self.assertEqual(set(entry), {"entry", "shape", "workbook", "done_check", "patterns"})
        self.assertTrue(entry["workbook"])
        self.assertTrue(entry["done_check"])
        self.assertTrue(entry["shape"])


class TestFallbackAndEdges(unittest.TestCase):
    def test_unknown_text_falls_back_below_threshold(self) -> None:
        entry, score = suite_route.route("write a haiku about autumn rain")
        self.assertEqual(entry["entry"], "fallback")
        self.assertLess(score, suite_route.CONFIDENCE_THRESHOLD)

    def test_empty_and_whitespace_fall_back_with_zero_score(self) -> None:
        for text in ("", "   ", "\n\t "):
            with self.subTest(text=repr(text)):
                entry, score = suite_route.route(text)
                self.assertEqual(entry["entry"], "fallback")
                self.assertEqual(score, 0)

    def test_case_insensitive_scoring(self) -> None:
        entry, _ = suite_route.route("ROOT-CAUSE DEBUGGING WITH PERSISTENT STATE")
        self.assertEqual(entry["entry"], "ralph-debug")

    def test_watch_and_land_prefers_ci_ship(self) -> None:
        entry, _ = suite_route.route("watch CI and land the PR")
        self.assertEqual(entry["entry"], "ci-ship")

    def test_priority_and_keys_agree_without_duplicates(self) -> None:
        self.assertEqual(suite_route.PRIORITY[0], "ralph-milestone")
        self.assertEqual(set(suite_route.PRIORITY), set(suite_route.ENTRY_KEYS))
        self.assertEqual(len(suite_route.PRIORITY), len(set(suite_route.PRIORITY)))
        self.assertEqual(len(suite_route.ENTRY_KEYS), len(set(suite_route.ENTRY_KEYS)))


class TestExplicitFailures(unittest.TestCase):
    def test_score_entry_unknown_entry_raises_key_error(self) -> None:
        with self.assertRaises(KeyError):
            suite_route.score_entry("anything", "no-such-entry")

    def test_route_rejects_non_string_input_with_type_error(self) -> None:
        with self.assertRaises(TypeError):
            suite_route.route(None)
        with self.assertRaises(TypeError):
            suite_route.route(123)

    def test_score_entry_zero_for_unrelated_text(self) -> None:
        self.assertEqual(suite_route.score_entry("completely unrelated", "ralph-debug"), 0)
        self.assertGreater(suite_route.score_entry("root-cause debugging", "ralph-debug"), 0)

    def test_main_exits_2_on_mutually_exclusive_shape_and_task(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                suite_route.main(["--shape", "ralph-debug", "some task text"])
        self.assertEqual(ctx.exception.code, 2)

    def test_main_exits_2_without_task_or_shape(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                suite_route.main([])
        self.assertEqual(ctx.exception.code, 2)

    def test_main_exits_2_on_unknown_shape(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                suite_route.main(["--shape", "no-such-entry"])
        self.assertEqual(ctx.exception.code, 2)


class TestChainCues(unittest.TestCase):
    def test_capitalised_bare_names_route_like_lowercase(self) -> None:
        # Isolate the bare-name pattern: the title-cased key alone must
        # score >=5 for its own entry and route to it, not merely equal
        # whatever the lowercase form does.
        for key in suite_route.ENTRY_KEYS:
            if key == "fallback":
                continue
            with self.subTest(key=key):
                titled = key.title()
                self.assertGreaterEqual(suite_route.score_entry(titled, key), 5)
                entry, score = suite_route.route(f"Please {titled} now")
                self.assertEqual(entry["entry"], key)
                self.assertGreaterEqual(score, 5)
                self.assertEqual(
                    suite_route.route(f"Please {titled} now"),
                    suite_route.route(f"Please {key} now"),
                )

    def test_ci_and_pr_cues_ignore_substrings_of_ordinary_words(self) -> None:
        for text in (
            "watch the process status",
            "watch my decision and ship it",
            "watch the print job and merge the notes",
            "check the expr status report",
        ):
            with self.subTest(text=text):
                entry, _ = suite_route.route(text)
                self.assertNotIn(entry["entry"], ("watch-pr", "ci-ship"))

    def test_hyphenated_and_slashed_ci_phrasing_still_routes_to_ci_ship(self) -> None:
        for text in (
            "watch ci-status and merge",
            "watch CI/CD and merge",
            "watch pr-checks and land",
            "watch ci,pr and ship",
            "ship pr-bot",
            "merge pr-template",
        ):
            with self.subTest(text=text):
                entry, _ = suite_route.route(text)
                self.assertEqual(entry["entry"], "ci-ship")

    def test_bare_names_are_literal_about_hyphens(self) -> None:
        self.assertGreaterEqual(suite_route.score_entry("please ci-ship now", "ci-ship"), 5)
        for text in ("please ci ship now", "please ci_ship now"):
            with self.subTest(text=text):
                self.assertLess(suite_route.score_entry(text, "ci-ship"), 5)

    def test_chain_cues_match_within_one_line_of_multiline_text(self) -> None:
        entry, _ = suite_route.route("notes\nwatch the PRs and then merge\nthanks")
        self.assertEqual(entry["entry"], "ci-ship")
        self.assertEqual(suite_route.score_entry("watch the\nCI status", "watch-pr"), 0)

    def test_chain_cues_match_mid_line_not_only_at_line_start(self) -> None:
        # A chain starting after other words on the same line (first line
        # or a later line) must still match despite the ^ anchor.
        for text, expected in [
            ("please watch the CI status", "watch-pr"),
            ("foo watch ci and merge", "ci-ship"),
            ("notes please watch the PRs and then merge", "ci-ship"),
            ("watching CI and land it", "ci-ship"),
        ]:
            with self.subTest(text=text):
                entry, _ = suite_route.route(text)
                self.assertEqual(entry["entry"], expected)
        for text, entry_key, minimum in [
            ("x audit eval coverage", "eval-audit", 5),
            ("x retroactive ui audit", "ui-review-loop", 5),
            ("x open question about how retries behave", "investigate", 4),
            ("x milestone phases discuss plan execute", "ralph-milestone", 4),
            ("notes\nplease watch the CI status", "watch-pr", 5),
        ]:
            with self.subTest(text=text, entry=entry_key):
                self.assertGreaterEqual(suite_route.score_entry(text, entry_key), minimum)

    def test_repeated_intermediate_cue_still_matches_chain(self) -> None:
        # Only the chain cue scores here; each middle cue occurs twice.
        text = "milestone phases: discuss, discuss again, plan, replan, then execute"
        self.assertEqual(suite_route.score_entry(text, "ralph-milestone"), 4)

    def test_long_single_line_prompt_routes_quickly(self) -> None:
        # Generous bound: this is a smoke guard against polynomial
        # blowup on loaded runners, not a precise performance proof.
        for chunk in ("watch the ci pr ", "milestone phases discuss plan ", "audit eval retroactive ui "):
            text = chunk * (suite_route.MAX_CUE_CHARS // len(chunk))
            with self.subTest(chunk=chunk):
                start = time.perf_counter()
                suite_route.route(text)
                self.assertLess(time.perf_counter() - start, 5.0)

    def test_chain_patterns_fail_quickly_without_their_final_cue(self) -> None:
        # The patterns are searched directly, past MAX_CUE_CHARS: with every
        # leading cue repeated and no final one, a backtracking A.*B.*C form
        # takes minutes at this size; the atomic form takes milliseconds.
        chains = [
            pattern
            for compiled in suite_route._COMPILED.values()
            for pattern, _weight in compiled
            if pattern.pattern.startswith("^")
        ]
        self.assertTrue(chains)
        for chunk in (
            "watch ci and ",
            "check pr status ",
            "retroactive ui ",
            "audit eval ",
            "milestone phases discuss plan ",
            "open question how ",
        ):
            text = chunk * (32 * 1024 // len(chunk))
            with self.subTest(chunk=chunk):
                start = time.perf_counter()
                for pattern in chains:
                    self.assertIsNone(pattern.search(text), pattern.pattern)
                self.assertLess(time.perf_counter() - start, 5.0)

    def test_cues_after_max_cue_chars_are_ignored(self) -> None:
        padding = "x" * suite_route.MAX_CUE_CHARS
        entry, _ = suite_route.route("root-cause debugging " + padding)
        self.assertEqual(entry["entry"], "ralph-debug")
        entry, score = suite_route.route(padding + " root-cause debugging")
        self.assertEqual((entry["entry"], score), ("fallback", 0))

    def test_entry_names_after_max_cue_chars_still_route(self) -> None:
        text = "x" * suite_route.MAX_CUE_CHARS + " run ci-ship"
        entry, score = suite_route.route(text)
        self.assertEqual((entry["entry"], score), ("ci-ship", 5))
        result = suite_route.route_with_selection(text)
        self.assertEqual((result["mode"], result["entry"]), ("explicit", "ci-ship"))
        runner = _load_runner()
        score, _cues = runner.score_tool(text, {"name": "ci-ship", "suite_entry": "ci-ship"})
        self.assertEqual(score, 5)

    def test_runner_scores_a_capitalised_bare_name_like_lowercase(self) -> None:
        runner = _load_runner()
        tool = {"name": "ci-ship", "suite_entry": "ci-ship"}
        lower = runner.score_tool("please run ci-ship now", tool)
        self.assertEqual(lower[0], 5)
        self.assertEqual(runner.score_tool("please run CI-Ship now", tool), lower)

    def test_token_cut_by_the_cue_bound_does_not_match_as_a_word(self) -> None:
        # The bound falls right after "debug" inside "debugger".
        text = "y " * ((suite_route.MAX_CUE_CHARS - 6) // 2) + " debugger"
        self.assertEqual(text[: suite_route.MAX_CUE_CHARS][-5:], "debug")
        self.assertEqual(suite_route.score_entry(text, "ralph-debug"), 0)

    def test_long_repeated_cue_prefix_routes_quickly(self) -> None:
        text = ("milestone " * 3277)[: 32 * 1024]
        start = time.perf_counter()
        suite_route.route(text)
        # Unbounded cues take about 6 s on 30 KB; loaded runners add slack.
        self.assertLess(time.perf_counter() - start, 5.0)

    def test_typescript_twin_routes_identically(self) -> None:
        twin = SCRIPT.with_suffix(".ts")
        runtime = _ts_runtime(twin)
        if runtime is None:
            self.skipTest("no bun, and node cannot strip TypeScript types")
        for text in (
            "Please Lifecycle",
            "please watch the CI status",
            "watch the process status",
            "notes\nwatch the PRs and then merge",
            "Milestone phases: discuss, plan and execute each",
            "open question about how retries behave",
            "milestone phases: discuss, discuss again, plan, replan, then execute",
            # The cue limit counts code points in both twins: this is under
            # it in code points but over it in UTF-16 units.
            "\U0001f600" * (suite_route.MAX_CUE_CHARS * 3 // 4) + " root-cause debugging",
            "x" * suite_route.MAX_CUE_CHARS + " root-cause debugging",
            # Bare entry names are found past the cue limit.
            "x" * suite_route.MAX_CUE_CHARS + " ci-ship",
            # A token cut by the limit is dropped, not matched as a prefix.
            "y " * ((suite_route.MAX_CUE_CHARS - 6) // 2) + " debugger",
            # The same cut before a character outside the BMP.
            "y " * ((suite_route.MAX_CUE_CHARS - 6) // 2) + " debug\U0001f600",
        ):
            with self.subTest(text=text):
                proc = subprocess.run(
                    [runtime, str(twin), "--json", text],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
                entry, score = suite_route.route(text)
                payload = json.loads(proc.stdout)
                self.assertEqual((payload["entry"], payload["score"]), (entry["entry"], score))

    def test_typescript_twin_agrees_on_bounded_span_texts(self) -> None:
        """PR #331: the bounded forge/security cues ([^\\n.!?]*) must
        route identically in the TS twin on the boundary texts pinned
        in tests/test_suite_route_bounds.py."""
        twin = SCRIPT.with_suffix(".ts")
        runtime = _ts_runtime(twin)
        if runtime is None:
            self.skipTest("no bun, and node cannot strip TypeScript types")
        for text in (
            "forge a plan for the new feature",
            "the forge is where the smith works. our plan is to ship on friday",
            "forge the new component\nplan the rollout afterwards",
            "forge ahead with the migration of the legacy billing platform "
            "and every one of its tangled dependencies before we plan the rollout",
            "run a security audit of the auth flow, check for vulnerabilities and threats",
            "security is everyones job here. we track threats in the risk register",
            "security review notes\nknown threats are listed below",
            "security posture across the whole estate and all of its services "
            "and data flows and access paths needs work before threats are assessed",
            "is the forge hot? plan the rollout for tomorrow",
            "the forge is lit! plan the next phase now",
            "security done? threats remain on the register",
            "auth shipped! vulnerabilities are tracked elsewhere",
        ):
            with self.subTest(text=text):
                proc = subprocess.run(
                    [runtime, str(twin), "--json", text],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
                entry, score = suite_route.route(text)
                payload = json.loads(proc.stdout)
                self.assertEqual((payload["entry"], payload["score"]), (entry["entry"], score))


class TestMainCli(unittest.TestCase):
    def _run_json(self, argv: list[str]) -> tuple[int, Any]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = suite_route.main(argv)
        return code, json.loads(out.getvalue())

    def test_shape_json_exit_0_with_null_score(self) -> None:
        code, payload = self._run_json(["--shape", "ralph-debug", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(payload["entry"], "ralph-debug")
        self.assertIsNone(payload["score"])
        self.assertTrue(payload["matched"])
        self.assertIn("ralph-debug", payload["workbook"])

    def test_task_json_fallback_exit_1(self) -> None:
        code, payload = self._run_json(["write", "a", "haiku", "--json"])
        self.assertEqual(code, 1)
        self.assertEqual(payload["entry"], "fallback")
        self.assertFalse(payload["matched"])
        self.assertIsInstance(payload["score"], int)

    def test_task_text_plain_output_exit_0(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = suite_route.main(["Root-cause debugging with persistent state"])
        self.assertEqual(code, 0)
        self.assertIn("entry=ralph-debug", out.getvalue())

    def test_non_utf8_input_is_logged_with_replacement(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "selections.jsonl"
            for argv in (["--explain", "caf\udce9 refactor"], ["caf\udce9", "refactor"]):
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(suite_route.main([*argv, "--log", str(log)]), 0)
            self.assertEqual(len(suite_route.read_selection_log(log)), 2)

    def test_non_utf8_input_routes_and_prints_like_replaced_text(self) -> None:
        code, payload = self._run_json(["debug", "caf\udce9", "--json"])
        self.assertEqual((code, payload["entry"]), (0, "ralph-debug"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            suite_route.main(["--explain", "debug caf\udce9"])
        out.getvalue().encode("utf-8")

    def test_self_test_returns_0(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = suite_route.self_test()
        self.assertEqual(code, 0)
        self.assertIn("PASS", out.getvalue())


if __name__ == "__main__":
    unittest.main()
