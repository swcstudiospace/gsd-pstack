"""Stdlib unittest suite for the review-gate to Substrate verdict recorder (Substrate 40 Phase 6, C2a).

Covers omp-plugin/scripts/substrate_verdicts.py: the flag, the PR requirement, a 5/5 run recording nothing, a shortfall as one finding with a stable ref, the summary naming checklist ids only, the graph binding, and a refused recording reported rather than raised. No socket is opened: a fake client answers verdict_record.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "omp-plugin" / "scripts"
spec = importlib.util.spec_from_file_location("substrate_verdicts", SCRIPTS / "substrate_verdicts.py")
sv = importlib.util.module_from_spec(spec)
sys.modules["substrate_verdicts"] = sv
spec.loader.exec_module(sv)
sc = sv.substrate_client

SHORT = {"score": 3, "missing": ["tests"], "unchecked": ["lint"], "checks_green": None, "head_sha_ok": None}
CLEAN = {"score": 5, "missing": [], "unchecked": [], "checks_green": True, "head_sha_ok": True}
ON = {"GSD_SUBSTRATE_VERDICTS": "on", "GSD_SUBSTRATE_GRAPH_ID": "ut-1"}


class FakeClient:
    def __init__(self, ok=True):
        self.ok = ok
        self.calls = []

    def degrade(self, tool, arguments=None):
        self.calls.append((tool, arguments))
        if self.ok:
            return sc.Answer(True, {"ok": True}, False, None)
        return sc.Answer(False, None, True, "tool-disabled")


class Recording(unittest.TestCase):
    def test_flag_off_makes_no_call(self):
        client = FakeClient()
        self.assertEqual(sv.record_run(SHORT, repo="o/r", pr=1, environ={}, client=client), {"status": "off"})
        self.assertEqual(client.calls, [])

    def test_no_pr_makes_no_call(self):
        client = FakeClient()
        self.assertEqual(sv.record_run(SHORT, repo=None, pr=None, environ=ON, client=client)["status"], "no-pr")
        self.assertEqual(client.calls, [])

    def test_a_5_of_5_run_records_nothing(self):
        client = FakeClient()
        self.assertEqual(sv.record_run(CLEAN, repo="o/r", pr=1, environ=ON, client=client)["status"], "clean")
        self.assertEqual(client.calls, [])

    def test_a_shortfall_is_one_finding_with_a_stable_ref(self):
        client = FakeClient()
        first = sv.record_run(SHORT, repo="o/r", pr=7, environ=ON, client=client)
        again = sv.record_run(SHORT, repo="o/r", pr=7, environ=ON, client=client)
        self.assertEqual(first["status"], "recorded")
        self.assertEqual(again["ref"], first["ref"])
        tool, args = client.calls[0]
        self.assertEqual(tool, "verdict_record")
        self.assertEqual((args["node_kind"], args["severity"], args["pr_url"]), ("finding", "medium", "https://github.com/o/r/pull/7"))

    def test_the_summary_names_checklist_ids_and_never_text(self):
        client = FakeClient()
        sv.record_run(SHORT, repo="o/r", pr=1, environ=ON, client=client)
        summary = client.calls[0][1]["summary"]
        self.assertIn("missing:tests", summary)
        self.assertIn("unchecked:lint", summary)
        self.assertLessEqual(len(summary), 200)

    def test_the_bound_graph_is_attached(self):
        client = FakeClient()
        sv.record_run(SHORT, repo="o/r", pr=1, environ=ON, client=client)
        self.assertEqual(client.calls[0][1]["graph_id"], "ut-1")

    def test_a_refused_recording_is_reported_not_raised(self):
        result = sv.record_run(SHORT, repo="o/r", pr=1, environ=ON, client=FakeClient(ok=False))
        self.assertEqual((result["status"], result["reason"]), ("unavailable", "tool-disabled"))


if __name__ == "__main__":
    unittest.main()
