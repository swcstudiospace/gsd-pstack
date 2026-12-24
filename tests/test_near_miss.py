"""False-positive guard and designed hits for the near-miss first-token warning.

Phase 41 (v9). Contract C41 lives in
.planning/phases/41-near-miss-warning/PLAN.md: `runner.near_miss(by_name,
prompt)` warns only when the first token of a prompt looks like an attempt
to name a registered subcommand. Routing is never changed by a warning;
`strict_first_token=True` turns the warning into a RunnerError.

The guard replays every frozen prompt in tests/test_selection_corpus.py and
requires silence except for the two designed near-miss first-token cases.

Run: python3 -m unittest tests.test_near_miss
"""

import importlib.util
import json
import random
import sys
import tempfile
import unittest
from collections.abc import Container
from pathlib import Path
from types import ModuleType
from typing import Any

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


runner = _load("runner_near_miss_under_test", SCRIPTS / "runner.py")
corpus = _load("corpus_near_miss_under_test",
               REPO_ROOT / "tests" / "test_selection_corpus.py")

REGISTRY_DATA = json.loads(REGISTRY.read_text())
BY_NAME = runner.tool_registry.tools_by_name(REGISTRY_DATA)
NAMES = sorted(BY_NAME)

# Designed near-miss first-token cases inside the frozen corpus.
DESIGNED_NEAR_MISS = {"ft_unknown_name", "ft_underscore"}


def _corpus_prompts() -> list[tuple[str, str]]:
    """(case id, prompt) for every frozen corpus prompt."""
    items = []
    for case_id, prompt, _mode, _tool in corpus.SINGLE_TASK_CASES:
        items.append((case_id, prompt))
    for case_id, prompt, _mode, _tool in corpus.RESUME_CASES:
        items.append((case_id, prompt))
    for case_id, prompt, _mode, _tool in corpus.XFAIL_CASES:
        items.append((case_id, prompt))
    for case_id, prompt, _expected, _must_not in corpus.NEGATIVE_CASES:
        items.append((case_id, prompt))
    for case_id, prompt in corpus.PARKED_CASES:
        items.append((case_id, prompt))
    items.append(("programme_brief", corpus.PROGRAMME_BRIEF))
    for case_id, prompt, _explicit, _mode, _tool, _eff in \
            corpus.FIRST_TOKEN_CASES:
        items.append((case_id, prompt))
    return items


class TestRegistryShape(unittest.TestCase):
    def test_real_registry_is_loaded(self) -> None:
        self.assertEqual(len(NAMES), 79)
        for name in ("ci-ship", "plan-forge", "ralph-debug", "refactor"):
            self.assertIn(name, BY_NAME)


class TestDesignedHits(unittest.TestCase):
    def check(self, prompt: str, reasons: Container[str], first: str | None = None,
              includes: str | None = None) -> dict[str, Any]:
        result: dict[str, Any] = runner.near_miss(BY_NAME, prompt)
        self.assertIsNotNone(result, prompt)
        self.assertIn(result["reason"], reasons, prompt)
        self.assertLessEqual(len(result["suggestions"]), 3, prompt)
        for name in result["suggestions"]:
            self.assertIn(name, BY_NAME, prompt)
        if first is not None:
            self.assertEqual(result["suggestions"][0], first, prompt)
        if includes is not None:
            self.assertIn(includes, result["suggestions"], prompt)
        return result

    def test_trailing_typo(self) -> None:
        result = self.check("ci-ships land the pr", ("typo",),
                            first="ci-ship")
        self.assertEqual(result["token"], "ci-ships")

    def test_underscore_separator(self) -> None:
        result = self.check("ci_ship land the pr", ("separator",),
                            first="ci-ship")
        self.assertEqual(result["suggestions"], ["ci-ship"])
        self.assertEqual(result["token"], "ci_ship")

    def test_prefix(self) -> None:
        self.check("ci-sh land the pr", ("prefix",), includes="ci-ship")

    def test_slash_typo(self) -> None:
        self.check("/refactr fix the module", ("typo",),
                   includes="refactor")

    def test_slash_separator(self) -> None:
        self.check("/ci_ship now", ("separator",), first="ci-ship")

    def test_uppercase_separator(self) -> None:
        result = self.check("RALPH_DEBUG debug this", ("separator",),
                            first="ralph-debug")
        self.assertEqual(result["suggestions"], ["ralph-debug"])

    def test_truncated_name(self) -> None:
        self.check("plan-forg make a plan", ("typo", "prefix"),
                   includes="plan-forge")


class TestNonHits(unittest.TestCase):
    def assertSilent(self, prompt: str) -> None:
        self.assertIsNone(runner.near_miss(BY_NAME, prompt),
                          f"unexpected near-miss for {prompt!r}")

    def test_every_exact_name_is_silent(self) -> None:
        for name in NAMES:
            for prompt in (f"{name} do the thing", f"/{name} do the thing",
                           f"{name}: do the thing", name,
                           f"{name.upper()} do the thing"):
                self.assertSilent(prompt)

    def test_plain_english(self) -> None:
        for prompt in ("please run ci-ship now", "frobnicate the widget",
                       "review the diff", "refactoring the module",
                       "plan the phase", "investigating why", ""):
            self.assertSilent(prompt)

    def test_hyphenated_english(self) -> None:
        for prompt in ("state-of-the-art code", "well-known bug",
                       "pre-existing failure", "read-only audit",
                       "end-to-end test"):
            self.assertSilent(prompt)

    def test_punctuation_and_odd_tokens(self) -> None:
        for prompt in ("--tool x", "...", "/", "//x", "123-456"):
            self.assertSilent(prompt)


class TestCorpusFalsePositiveGuard(unittest.TestCase):
    def test_corpus_is_nonempty_and_complete(self) -> None:
        items = _corpus_prompts()
        ids = [case_id for case_id, _ in items]
        self.assertEqual(len(ids), len(set(ids)), "duplicate corpus ids")
        self.assertTrue(DESIGNED_NEAR_MISS <= set(ids))
        self.assertGreaterEqual(len(items), 100)

    def test_only_designed_cases_warn(self) -> None:
        for case_id, prompt in _corpus_prompts():
            with self.subTest(case=case_id):
                result = runner.near_miss(BY_NAME, prompt)
                if case_id in DESIGNED_NEAR_MISS:
                    self.assertIsNotNone(
                        result, f"{case_id}: designed near-miss is silent")
                    self.assertIn("ci-ship", result["suggestions"],
                                  case_id)
                else:
                    self.assertIsNone(
                        result,
                        f"{case_id}: false-positive near-miss for "
                        f"{prompt!r}: {result}")


class TestRoutingUnchanged(unittest.TestCase):
    def select(self, prompt: str, explicit: str | None = None) -> dict[str, Any]:
        selection: dict[str, Any] = runner.select_tool(REGISTRY_DATA, prompt, explicit)
        return selection

    def test_designed_near_misses_route_autonomously(self) -> None:
        for case_id, prompt, explicit, mode, tool, eff in \
                corpus.FIRST_TOKEN_CASES:
            if case_id not in DESIGNED_NEAR_MISS:
                continue
            with self.subTest(case=case_id):
                sel = self.select(prompt, explicit)
                self.assertEqual(sel["mode"], "autonomous")
                self.assertEqual(sel["tool"], "ci-ship")
                self.assertEqual((sel["mode"], sel["tool"]), (mode, tool))
                self.assertEqual(sel["effective_prompt"], eff)
                self.assertEqual(len(sel["warnings"]), 1)
                warning = sel["warnings"][0]
                self.assertIsInstance(warning, str)
                self.assertIn(prompt.split()[0], warning)
                self.assertIn("ci-ship", warning)
                self.assertEqual(sel["near_miss"],
                                 runner.near_miss(BY_NAME, prompt))

    def test_every_corpus_route_matches_its_design(self) -> None:
        for case_id, prompt, mode, tool in (
                list(corpus.SINGLE_TASK_CASES) + list(corpus.RESUME_CASES)
                + list(corpus.XFAIL_CASES)):
            with self.subTest(case=case_id):
                sel = self.select(prompt)
                self.assertEqual((sel["mode"], sel["tool"]), (mode, tool))
                self.assertNotIn("warnings", sel)
                self.assertNotIn("near_miss", sel)
        for case_id, prompt, expected, must_not in corpus.NEGATIVE_CASES:
            with self.subTest(case=case_id):
                sel = self.select(prompt)
                self.assertEqual(sel["tool"], expected)
                self.assertNotEqual(sel["tool"], must_not)
                self.assertNotIn("warnings", sel)
        for case_id, prompt in corpus.PARKED_CASES:
            with self.subTest(case=case_id):
                sel = self.select(prompt)
                self.assertEqual(sel["mode"], "parked")
                self.assertNotIn("warnings", sel)
        for case_id, prompt, explicit, mode, tool, eff in \
                corpus.FIRST_TOKEN_CASES:
            with self.subTest(case=case_id):
                sel = self.select(prompt, explicit)
                self.assertEqual((sel["mode"], sel["tool"]), (mode, tool))
                self.assertEqual(sel["effective_prompt"], eff)
                if case_id not in DESIGNED_NEAR_MISS:
                    self.assertNotIn("warnings", sel)
                    self.assertNotIn("near_miss", sel)

    def test_programme_brief_carries_no_warning(self) -> None:
        sel = self.select(corpus.PROGRAMME_BRIEF)
        self.assertNotIn("warnings", sel)
        self.assertNotIn("near_miss", sel)

    def test_explicit_tool_suppresses_warning(self) -> None:
        sel = self.select("ci-ships land the pr", "ci-ship")
        self.assertEqual(sel["mode"], "explicit")
        self.assertEqual(sel["tool"], "ci-ship")
        self.assertNotIn("warnings", sel)
        self.assertNotIn("near_miss", sel)


class TestStrictFirstToken(unittest.TestCase):
    def test_strict_raises_on_near_miss(self) -> None:
        for prompt in ("ci-ships land the pr", "ci_ship land the pr",
                       "/refactr fix the module", "ci-sh land the pr"):
            with self.subTest(prompt=prompt):
                with self.assertRaises(runner.RunnerError):
                    runner.select_tool(REGISTRY_DATA, prompt, None,
                                       strict_first_token=True)

    def test_strict_error_names_token_and_suggestion(self) -> None:
        with self.assertRaises(runner.RunnerError) as ctx:
            runner.select_tool(REGISTRY_DATA, "ci-ships land the pr", None,
                               strict_first_token=True)
        self.assertIn("ci-ships", str(ctx.exception))
        self.assertIn("ci-ship", str(ctx.exception))

    def test_strict_allows_exact_free_text_and_explicit(self) -> None:
        exact = runner.select_tool(REGISTRY_DATA, "ci-ship land the pr",
                                   None, strict_first_token=True)
        self.assertEqual(exact["mode"], "explicit_first_token")
        self.assertEqual(exact["tool"], "ci-ship")
        free = runner.select_tool(
            REGISTRY_DATA, "merge the PR once CI is green and ship this "
            "branch", None, strict_first_token=True)
        self.assertEqual(free["tool"], "ci-ship")
        explicit = runner.select_tool(
            REGISTRY_DATA, "ci-ships land the pr", "ci-ship",
            strict_first_token=True)
        self.assertEqual(explicit["mode"], "explicit")

    def test_strict_dispatch_records_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            with self.assertRaises(runner.RunnerError):
                runner.dispatch(repo, REGISTRY_DATA,
                                prompt="ci_ship land the pr",
                                strict_first_token=True)
            self.assertFalse((repo / ".gsd").exists())
            self.assertEqual(list(repo.iterdir()), [])

    def test_default_dispatch_warns_and_still_routes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            code, out = runner.dispatch(
                repo, REGISTRY_DATA, prompt="ci_ship land the pr",
                dry_run=True)
            self.assertEqual(code, runner.EXIT_OK)
            self.assertEqual(out["selection"]["mode"], "autonomous")
            self.assertEqual(out["selection"]["tool"], "ci-ship")
            self.assertEqual(len(out["selection"]["warnings"]), 1)


class TestDeterminism(unittest.TestCase):
    PROMPTS = ("ci-ships land the pr", "ci_ship land the pr",
               "ci-sh land the pr", "/refactr fix the module",
               "RALPH_DEBUG debug this", "plan-forg make a plan",
               "state-of-the-art code", "frobnicate the widget")

    def test_repeated_calls_are_identical(self) -> None:
        for prompt in self.PROMPTS:
            first = runner.near_miss(BY_NAME, prompt)
            for _ in range(20):
                self.assertEqual(runner.near_miss(BY_NAME, prompt), first,
                                 prompt)

    def test_independent_of_registry_order(self) -> None:
        rng = random.Random(1)
        items = list(BY_NAME.items())
        for _ in range(5):
            rng.shuffle(items)
            shuffled = dict(items)
            for prompt in self.PROMPTS:
                self.assertEqual(runner.near_miss(shuffled, prompt),
                                 runner.near_miss(BY_NAME, prompt), prompt)


if __name__ == "__main__":
    unittest.main()
