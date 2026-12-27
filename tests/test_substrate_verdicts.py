"""Stdlib unittest suite for the review-gate to Substrate verdict recorder (Substrate 40 Phase 6, C2a + F26 fix cycle).

Covers omp-plugin/scripts/substrate_verdicts.py: the flag, the PR requirement, a 5/5 run recording no new finding, a shortfall as one finding with a stable ref, the summary naming checklist ids only, the graph binding, a refused recording reported not raised, and the fix cycle (a satisfying run fixes then re-reviews resolved; partial progress re-reviews unresolved under a new finding; an awaiting fix is judged without a new fix; a degraded trace records the finding only)rted rather than raised. No socket is opened: a fake client answers verdict_record.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import unittest
from pathlib import Path
from typing import Any

SCRIPTS = Path(__file__).resolve().parent.parent / "omp-plugin" / "scripts"
spec = importlib.util.spec_from_file_location("substrate_verdicts", SCRIPTS / "substrate_verdicts.py")
assert spec is not None and spec.loader is not None
sv = importlib.util.module_from_spec(spec)
sys.modules["substrate_verdicts"] = sv
spec.loader.exec_module(sv)
sc = sv.substrate_client

SHORT = {"score": 3, "missing": ["tests"], "unchecked": ["lint"], "checks_green": None, "head_sha_ok": None}
CLEAN = {"score": 5, "missing": [], "unchecked": [], "checks_green": True, "head_sha_ok": True}
ON = {"GSD_SUBSTRATE_VERDICTS": "on", "GSD_SUBSTRATE_GRAPH_ID": "ut-1"}


class FakeClient:
    def __init__(self, ok: bool = True, trace_nodes: list[dict[str, Any]] | None = None, trace_ok: bool = True) -> None:
        self.ok = ok
        self.trace_nodes = trace_nodes or []
        self.trace_ok = trace_ok
        self.calls: list[tuple[str, Any]] = []

    def degrade(self, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        self.calls.append((tool, arguments))
        if not self.ok:
            return sc.Answer(False, None, True, "tool-disabled")
        if tool == "verdict_trace":
            if not self.trace_ok:
                return sc.Answer(False, None, True, "trace-down")
            return sc.Answer(True, {"nodes": self.trace_nodes}, False, None)
        return sc.Answer(True, {"ok": True}, False, None)

    def records(self) -> list[dict[str, Any]]:
        return [args for tool, args in self.calls if tool == "verdict_record"]


class Recording(unittest.TestCase):
    def test_flag_off_makes_no_call(self) -> None:
        client = FakeClient()
        self.assertEqual(sv.record_run(SHORT, repo="o/r", pr=1, environ={}, client=client), {"status": "off"})
        self.assertEqual(client.calls, [])

    def test_no_pr_makes_no_call(self) -> None:
        client = FakeClient()
        self.assertEqual(sv.record_run(SHORT, repo=None, pr=None, environ=ON, client=client)["status"], "no-pr")
        self.assertEqual(client.calls, [])

    def test_a_5_of_5_run_records_no_finding(self) -> None:
        client = FakeClient()
        self.assertEqual(sv.record_run(CLEAN, repo="o/r", pr=1, environ=ON, client=client)["status"], "clean")
        self.assertEqual(client.records(), [])

    def test_a_shortfall_is_one_finding_with_a_stable_ref(self) -> None:
        client = FakeClient()
        first = sv.record_run(SHORT, repo="o/r", pr=7, environ=ON, client=client)
        again = sv.record_run(SHORT, repo="o/r", pr=7, environ=ON, client=client)
        self.assertEqual(first["status"], "recorded")
        self.assertEqual(again["ref"], first["ref"])
        tool, args = client.calls[0]
        self.assertEqual(tool, "verdict_record")
        self.assertEqual(
            (args["node_kind"], args["severity"], args["pr_url"]),
            ("finding", "medium", "https://github.com/o/r/pull/7"),
        )

    def test_the_summary_names_checklist_ids_and_never_text(self) -> None:
        client = FakeClient()
        sv.record_run(SHORT, repo="o/r", pr=1, environ=ON, client=client)
        summary = client.calls[0][1]["summary"]
        self.assertIn("missing:tests", summary)
        self.assertIn("unchecked:lint", summary)
        self.assertLessEqual(len(summary), 200)

    def test_the_bound_graph_is_attached(self) -> None:
        client = FakeClient()
        sv.record_run(SHORT, repo="o/r", pr=1, environ=ON, client=client)
        self.assertEqual(client.calls[0][1]["graph_id"], "ut-1")

    def test_a_refused_recording_is_reported_not_raised(self) -> None:
        result = sv.record_run(SHORT, repo="o/r", pr=1, environ=ON, client=FakeClient(ok=False))
        self.assertEqual((result["status"], result["reason"]), ("unavailable", "tool-disabled"))


def finding(ref: str, status: str, lacks: list[str], pr: int = 7) -> dict[str, Any]:
    return {
        "node_kind": "finding",
        "ref": ref,
        "status": status,
        "pr_url": f"https://github.com/o/r/pull/{pr}",
        "summary": f"review-evidence gate scored 3/5: {', '.join(lacks)}",
    }


class FixCycle(unittest.TestCase):
    SHA = "a" * 40

    def test_a_satisfying_run_fixes_then_reviews_resolved(self) -> None:
        old = finding("review-gate-o-r-7-old", "open", ["missing:tests", "unchecked:lint"])
        client = FakeClient(trace_nodes=[old])
        result = sv.record_run(CLEAN, repo="o/r", pr=7, head_sha=self.SHA, environ=ON, client=client)
        self.assertEqual(
            (result["status"], result["fixed"], result["rereviewed"]),
            ("clean", ["review-gate-o-r-7-old"], ["review-gate-o-r-7-old"]),
        )
        kinds = [args["node_kind"] for args in client.records()]
        self.assertEqual(kinds, ["fix", "rereview"])
        fix, rereview = client.records()
        self.assertEqual((fix["fixes"], fix["change"]), (["review-gate-o-r-7-old"], self.SHA))
        self.assertEqual((rereview["of"], rereview["outcome"]), (["review-gate-o-r-7-old"], "resolved"))

    def test_partial_progress_reviews_unresolved_and_records_the_new_shortfall(self) -> None:
        old = finding("review-gate-o-r-7-old", "open", ["missing:tests", "unchecked:lint"])
        client = FakeClient(trace_nodes=[old])
        partial = {"score": 4, "missing": ["tests"], "unchecked": [], "checks_green": None, "head_sha_ok": None}
        result = sv.record_run(partial, repo="o/r", pr=7, head_sha=self.SHA, environ=ON, client=client)
        self.assertEqual(result["status"], "recorded")
        self.assertEqual(result["rereviewed"], ["review-gate-o-r-7-old"])
        rereview = [args for args in client.records() if args["node_kind"] == "rereview"][0]
        self.assertEqual(rereview["outcome"], "unresolved")

    def test_an_awaiting_fix_is_judged_without_a_new_fix(self) -> None:
        old = finding("review-gate-o-r-7-old", "fixed", ["missing:tests"])
        client = FakeClient(trace_nodes=[old])
        result = sv.record_run(CLEAN, repo="o/r", pr=7, head_sha=self.SHA, environ=ON, client=client)
        self.assertEqual(result["fixed"], [])
        self.assertEqual([args["node_kind"] for args in client.records()], ["rereview"])

    def test_a_degraded_trace_records_the_finding_only(self) -> None:
        client = FakeClient(trace_ok=False)
        result = sv.record_run(SHORT, repo="o/r", pr=7, environ=ON, client=client)
        self.assertEqual((result["status"], result["trace"]), ("recorded", "unavailable"))
        self.assertEqual([args["node_kind"] for args in client.records()], ["finding"])

    def test_no_head_records_no_change_but_still_reviews(self) -> None:
        old = finding("review-gate-o-r-7-old", "open", ["missing:tests"])
        client = FakeClient(trace_nodes=[old])
        result = sv.record_run(CLEAN, repo="o/r", pr=7, environ=ON, client=client)
        self.assertEqual(result["rereviewed"], ["review-gate-o-r-7-old"])
        self.assertNotIn("change", client.records()[0])


if __name__ == "__main__":
    unittest.main()
