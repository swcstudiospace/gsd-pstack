"""Stdlib unittest suite for omp-plugin/scripts/loop_wrapper.py.

Covers the SPE-47139 P5 acceptance paths: completion at iteration k,
stall escalation after exactly stall_limit no-progress iterations,
progress resetting the stall counter, pre-loop judgement rejection,
body-error preservation, and the max_iterations bound. Deterministic;
no sleeping, no network, no filesystem writes.
"""

import contextlib
import importlib.util
import io
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "loop_wrapper.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("loop_wrapper_under_test", SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load loop_wrapper from {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


loop_wrapper = _load()
LoopError = loop_wrapper.LoopError
JudgementCriteriaError = loop_wrapper.JudgementCriteriaError
run_loop = loop_wrapper.run_loop
format_hitl_evidence = loop_wrapper.format_hitl_evidence


def _criterion(cid: str, predicate: Callable[[dict[str, Any]], object],
               evidence: Callable[[dict[str, Any]], str]) -> dict[str, Any]:
    return {
        "id": cid,
        "kind": "evidence",
        "evaluate": lambda ctx: (bool(predicate(ctx)), evidence(ctx)),
    }


class TestComplete(unittest.TestCase):
    def test_completes_when_criteria_met_at_iteration_k(self) -> None:
        ctx = {"n": 0}

        def body(c: dict[str, Any], _index: int) -> None:
            c["n"] += 1

        criteria = [
            _criterion("c1", lambda c: c["n"] >= 1, lambda c: f"c1 n={c['n']}"),
            _criterion("c2", lambda c: c["n"] >= 2, lambda c: f"c2 n={c['n']}"),
        ]
        result = run_loop(body, criteria, ctx)
        self.assertEqual(result["status"], "complete")
        self.assertIs(result["verdicts_ready"], True)
        self.assertEqual(len(result["iterations"]), 2)
        self.assertEqual(result["iterations"][0]["index"], 0)
        self.assertEqual(result["iterations"][0]["met_ids"], ["c1"])
        self.assertEqual(result["iterations"][0]["progress"], 1)
        self.assertEqual(result["iterations"][1]["index"], 1)
        self.assertEqual(result["iterations"][1]["met_ids"], ["c1", "c2"])
        self.assertEqual(result["iterations"][1]["progress"], 2)
        self.assertEqual(result["iterations"][1]["evidence"], ["c1 n=2", "c2 n=2"])

    def test_ctx_none_gives_body_a_mutable_dict(self) -> None:
        criteria = [
            _criterion("c1", lambda c: c.get("n", 0) >= 1, lambda c: "n reached 1")
        ]
        result = run_loop(lambda c, _i: c.update(n=c.get("n", 0) + 1), criteria)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["iterations"][0]["index"], 0)

    def test_on_iteration_called_per_iteration_including_terminal(self) -> None:
        seen: list[dict[str, Any]] = []
        ctx = {"n": 0}
        criteria = [
            _criterion("c1", lambda c: c["n"] >= 2, lambda c: f"n={c['n']}")
        ]
        result = run_loop(
            lambda c, _i: c.update(n=c["n"] + 1),
            criteria,
            ctx,
            on_iteration=seen.append,
        )
        self.assertEqual(result["status"], "complete")
        self.assertEqual([r["index"] for r in seen], [0, 1])
        self.assertEqual(seen, result["iterations"])


class TestStallEscalation(unittest.TestCase):
    def test_stall_escalates_after_exactly_stall_limit_iterations(self) -> None:
        criteria = [
            _criterion("never", lambda c: False, lambda c: "still not met")
        ]
        result = run_loop(lambda c, _i: None, criteria, {}, stall_limit=3)
        self.assertEqual(result["status"], "escalated_hitl")
        self.assertEqual(len(result["iterations"]), 3)
        self.assertEqual([r["index"] for r in result["iterations"]], [0, 1, 2])
        for record in result["iterations"]:
            self.assertEqual(record["met_ids"], [])
            self.assertEqual(record["progress"], 0)
            self.assertEqual(record["evidence"], ["still not met"])
        self.assertIn("3 consecutive", result["reason"])
        packet = format_hitl_evidence(result)
        self.assertIn("escalated_hitl", packet)
        self.assertIn("Iteration 2", packet)
        self.assertIn("still not met", packet)

    def test_progress_at_iter2_then_stall_escalates_at_index_5(self) -> None:
        ctx = {"n": 0}

        def body(c: dict[str, Any], index: int) -> None:
            if index == 2:
                c["n"] = 1

        criteria = [
            _criterion("c1", lambda c: c["n"] >= 1, lambda c: f"c1 n={c['n']}"),
            _criterion("c2", lambda c: c["n"] >= 99, lambda c: "c2 unreachable"),
        ]
        result = run_loop(body, criteria, ctx, max_iterations=10, stall_limit=3)
        self.assertEqual(result["status"], "escalated_hitl")
        self.assertEqual(
            [r["progress"] for r in result["iterations"]], [0, 0, 1, 1, 1, 1]
        )
        self.assertEqual(result["iterations"][-1]["index"], 5)
        self.assertEqual(len(result["iterations"]), 6)
        self.assertEqual(result["iterations"][2]["met_ids"], ["c1"])

    def test_repeated_progress_resets_stall_counter(self) -> None:
        ctx = {"n": 0}
        criteria = [
            _criterion("c1", lambda c: c["n"] >= 1, lambda c: "c1"),
            _criterion("c2", lambda c: c["n"] >= 2, lambda c: "c2"),
            _criterion("c3", lambda c: c["n"] >= 99, lambda c: "c3 unreachable"),
        ]

        def body(c: dict[str, Any], index: int) -> None:
            if index in (2, 5):
                c["n"] += 1

        result = run_loop(body, criteria, ctx, max_iterations=20, stall_limit=3)
        self.assertEqual(result["status"], "escalated_hitl")
        self.assertEqual(
            [r["progress"] for r in result["iterations"]],
            [0, 0, 1, 1, 1, 2, 2, 2, 2],
        )
        self.assertEqual(result["iterations"][-1]["index"], 8)

    def test_stall_limit_one_escalates_on_first_no_progress_iteration(self) -> None:
        criteria = [_criterion("never", lambda c: False, lambda c: "nope")]
        result = run_loop(lambda c, _i: None, criteria, {}, stall_limit=1)
        self.assertEqual(result["status"], "escalated_hitl")
        self.assertEqual(len(result["iterations"]), 1)

    def test_stall_on_final_iteration_precedes_bound(self) -> None:
        criteria = [_criterion("never", lambda c: False, lambda c: "nope")]
        result = run_loop(
            lambda c, _i: None, criteria, {}, max_iterations=3, stall_limit=3
        )
        self.assertEqual(result["status"], "escalated_hitl")
        self.assertEqual(len(result["iterations"]), 3)


class TestJudgementRejected(unittest.TestCase):
    def test_judgement_criterion_rejected_pre_loop_body_never_called(self) -> None:
        calls = []
        criteria = [
            {
                "id": "looks-good",
                "kind": "judgement",
                "evaluate": lambda c: (True, "subjective impression"),
            }
        ]
        with self.assertRaises(JudgementCriteriaError):
            run_loop(lambda c, i: calls.append(i), criteria, {})
        self.assertEqual(calls, [])

    def test_mixed_evidence_and_judgement_rejected_pre_loop(self) -> None:
        calls = []
        criteria = [
            _criterion("c1", lambda c: True, lambda c: "objective"),
            {
                "id": "feels-right",
                "kind": "judgement",
                "evaluate": lambda c: (True, "subjective impression"),
            },
        ]
        with self.assertRaises(JudgementCriteriaError) as caught:
            run_loop(lambda c, i: calls.append(i), criteria, {})
        self.assertIsInstance(caught.exception, LoopError)
        self.assertEqual(calls, [])

    def test_judgement_error_is_a_loop_error(self) -> None:
        self.assertTrue(issubclass(JudgementCriteriaError, LoopError))


class TestErrorPaths(unittest.TestCase):
    def test_body_exception_returns_error_and_preserves_iterations(self) -> None:
        ctx = {"tried": False}

        def body(c: dict[str, Any], index: int) -> None:
            if index == 1:
                raise RuntimeError("boom")
            c["tried"] = True

        criteria = [_criterion("never", lambda c: False, lambda c: "not yet")]
        result = run_loop(body, criteria, ctx)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "boom")
        self.assertEqual(len(result["iterations"]), 1)
        self.assertEqual(result["iterations"][0]["index"], 0)
        self.assertEqual(result["iterations"][0]["evidence"], ["not yet"])

    def test_evaluate_exception_returns_error_with_prior_iterations(self) -> None:
        state = {"calls": 0}

        def flaky_evaluate(_ctx: object) -> tuple[bool, str]:
            state["calls"] += 1
            if state["calls"] == 2:
                raise ValueError("evaluator broke")
            return (False, "first pass")

        criteria = [{"id": "c1", "kind": "evidence", "evaluate": flaky_evaluate}]
        result = run_loop(lambda c, _i: None, criteria, {})
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "evaluator broke")
        self.assertEqual(len(result["iterations"]), 1)
        self.assertEqual(result["iterations"][0]["evidence"], ["first pass"])

    def test_on_iteration_exception_returns_error(self) -> None:
        def bad_observer(_record: object) -> None:
            raise KeyError("observer failed")

        criteria = [_criterion("c1", lambda c: True, lambda c: "met")]
        result = run_loop(
            lambda c, _i: None, criteria, {}, on_iteration=bad_observer
        )
        self.assertEqual(result["status"], "error")
        self.assertIn("observer failed", result["error"])
        self.assertEqual(len(result["iterations"]), 1)


class TestBound(unittest.TestCase):
    def test_max_iterations_bound_path(self) -> None:
        criteria = [_criterion("never", lambda c: False, lambda c: "nope")]
        result = run_loop(
            lambda c, _i: None, criteria, {}, max_iterations=2, stall_limit=10
        )
        self.assertEqual(result["status"], "bound_exhausted")
        self.assertEqual(len(result["iterations"]), 2)
        self.assertEqual([r["index"] for r in result["iterations"]], [0, 1])


class TestValidation(unittest.TestCase):
    def setUp(self) -> None:
        self.criteria = [_criterion("c1", lambda c: True, lambda c: "met")]
        self.calls: list[int] = []

    def _body(self, c: dict[str, Any], i: int) -> None:
        self.calls.append(i)

    def test_max_iterations_must_be_at_least_one(self) -> None:
        with self.assertRaises(LoopError):
            run_loop(self._body, self.criteria, {}, max_iterations=0)
        self.assertEqual(self.calls, [])

    def test_stall_limit_must_be_at_least_one(self) -> None:
        with self.assertRaises(LoopError):
            run_loop(self._body, self.criteria, {}, stall_limit=0)
        self.assertEqual(self.calls, [])

    def test_bool_bounds_rejected(self) -> None:
        with self.assertRaises(LoopError):
            run_loop(self._body, self.criteria, {}, max_iterations=True)
        self.assertEqual(self.calls, [])

    def test_empty_criteria_rejected(self) -> None:
        with self.assertRaises(LoopError):
            run_loop(self._body, [], {})
        self.assertEqual(self.calls, [])

    def test_non_callable_body_rejected(self) -> None:
        with self.assertRaises(LoopError):
            run_loop(None, self.criteria, {})

    def test_unknown_kind_rejected(self) -> None:
        criteria = [
            {"id": "c1", "kind": "vibes", "evaluate": lambda c: (True, "x")}
        ]
        with self.assertRaises(LoopError):
            run_loop(self._body, criteria, {})
        self.assertEqual(self.calls, [])

    def test_non_callable_evaluate_rejected(self) -> None:
        criteria = [{"id": "c1", "kind": "evidence", "evaluate": "yes"}]
        with self.assertRaises(LoopError):
            run_loop(self._body, criteria, {})
        self.assertEqual(self.calls, [])

    def test_duplicate_ids_rejected(self) -> None:
        criteria = [
            _criterion("c1", lambda c: True, lambda c: "a"),
            _criterion("c1", lambda c: True, lambda c: "b"),
        ]
        with self.assertRaises(LoopError):
            run_loop(self._body, criteria, {})
        self.assertEqual(self.calls, [])


class TestFormatHitlEvidence(unittest.TestCase):
    def test_packet_carries_iterations_met_and_last_evidence(self) -> None:
        ctx = {"n": 0}
        criteria = [
            _criterion("c1", lambda c: c["n"] >= 1, lambda c: f"c1 ev n={c['n']}"),
            _criterion("c2", lambda c: False, lambda c: "c2 ev pending"),
        ]
        result = run_loop(
            lambda c, _i: c.update(n=1), criteria, ctx, stall_limit=2
        )
        self.assertEqual(result["status"], "escalated_hitl")
        packet = format_hitl_evidence(result)
        self.assertIn("Iteration 0", packet)
        self.assertIn("c1", packet)
        self.assertIn("Last evidence:", packet)
        self.assertIn("c2 ev pending", packet)
        self.assertIn(result["reason"], packet)

    def test_malformed_result_rejected(self) -> None:
        with self.assertRaises(LoopError):
            format_hitl_evidence("not a result")
        with self.assertRaises(LoopError):
            format_hitl_evidence({"status": "complete"})


class TestCli(unittest.TestCase):
    def test_self_test_passes_all_paths(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = loop_wrapper.main(["--self-test"])
        text = out.getvalue()
        self.assertEqual(code, 0)
        for label in (
            "complete path",
            "stall-escalate path",
            "bound-exhausted path",
            "error path",
            "judgement-reject path",
        ):
            self.assertIn(f"PASS: {label}", text)

    def test_no_flag_is_a_usage_error(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                loop_wrapper.main([])
        self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
