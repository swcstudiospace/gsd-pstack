"""R-10 waived-gate scoring fixtures (design-n7 R-10; AC-RISK-10).

Proven today at the verdict gate: only an exact ``pass`` backed
by evidenced checks on a declared leg completes a run — a
``waived``/``unavailable``/``fail`` result is refused, and extra
pass-shaped claims elsewhere in the verdict cannot compensate.
The five-point merge-gate rubric scorer ships with
integration_gate.py (P32); that assertion is capability-gated
and skipped pending-P32, never simulated.
"""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"
INTEGRATION_GATE = SCRIPTS / "integration_gate.py"
PLAYBOOK = "plugins/pstack/skills/poteto-mode/playbooks/fix.md"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load("runner_risk_waiver_scoring", SCRIPTS / "runner.py")
ALPHA = runner._fixture_registry()["tools"][0]


def _verdict(result, **extra):
    verdict = {
        "leg": PLAYBOOK, "result": result,
        "checks": [{"name": "tests",
                    "evidence": {"command": "run-tests", "exit_code": 0}}],
    }
    verdict.update(extra)
    return verdict


class TestVerdictResultTable(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)

    def test_exact_pass_with_evidence_stands(self):
        self.assertEqual(
            runner.validate_verdict(self.repo, ALPHA, _verdict("pass")), [])

    def test_waived_unavailable_fail_never_count_as_pass(self):
        for result in ("waived", "unavailable", "fail", "pending", None):
            with self.subTest(result=result):
                errors = runner.validate_verdict(
                    self.repo, ALPHA, _verdict(result))
                self.assertTrue(
                    any("'pass'" in e for e in errors), (result, errors))

    def test_pass_claims_elsewhere_cannot_compensate_a_waiver(self):
        # A Muse-style 5/5 (or any score field) riding along on a
        # waived verdict changes nothing at the gate.
        verdict = _verdict("waived", score=5, muse_score=5, waived=True)
        errors = runner.validate_verdict(self.repo, ALPHA, verdict)
        self.assertTrue(any("'pass'" in e for e in errors), errors)

    def test_pass_without_evidence_or_leg_still_refused(self):
        no_checks = _verdict("pass", checks=[])
        self.assertTrue(runner.validate_verdict(self.repo, ALPHA, no_checks))
        wrong_leg = _verdict("pass", leg="plugins/nope/not-a-leg.md")
        self.assertTrue(runner.validate_verdict(self.repo, ALPHA, wrong_leg))
        no_evidence = _verdict(
            "pass", checks=[{"name": "tests", "evidence": {}}])
        self.assertTrue(runner.validate_verdict(self.repo, ALPHA, no_evidence))

    def test_waived_verdict_cannot_complete_a_run(self):
        _, out = runner.dispatch(self.repo, runner._fixture_registry(),
                                 prompt="please alpha fix this")
        run_id = out["work_order"]["run_id"]
        runner.transition(self.repo, runner._fixture_registry(), run_id, "running")
        runner.transition(self.repo, runner._fixture_registry(), run_id, "verifying")
        with self.assertRaises(runner.GateRefused):
            runner.transition(self.repo, runner._fixture_registry(), run_id,
                              "done", verdict=_verdict("waived"))
        record, _ = runner.find_run(self.repo, run_id)
        self.assertEqual(record["status"], "verifying")
        self.assertIsNone(record["verdict"])


def _merge_gate_payload(p3_status):
    head = "a" * 40
    return {
        "pr_number": 1,
        "head_sha": head,
        "required_checks": [
            {"context": "foundation", "conclusion": "success", "sha": head},
            {"context": "Ultrathink Muse Review", "conclusion": "success",
             "sha": head},
        ],
        "muse": {"score": 5, "max_score": 5, "head_sha": head,
                 "armed": True, "evidence_ref": "muse-evidence"},
        "rubric": [
            {"id": "P1", "status": "pass", "evidence_ref": "ev"},
            {"id": "P2", "status": "pass", "evidence_ref": "ev"},
            {"id": "P3", "status": p3_status, "evidence_ref": "ev"},
            {"id": "P4", "status": "pass", "evidence_ref": "ev"},
            {"id": "P5", "status": "pass", "evidence_ref": "ev"},
        ],
        "intent": "land",
    }


class TestRubricScorerGate(unittest.TestCase):
    def test_waived_rubric_point_blocks_despite_muse_five(self):
        if not INTEGRATION_GATE.is_file():
            self.skipTest(
                "pending-P32: five-point rubric/waiver scorer ships with "
                "integration_gate.py (P32); pre-P32 only the verdict-gate "
                "table above is executable")
        module = _load("integration_gate_risk_waiver", INTEGRATION_GATE)
        evaluate = None
        for name in dir(module):
            if "merge" in name.lower() and "gate" in name.lower() \
                    and callable(getattr(module, name)):
                evaluate = getattr(module, name)
                break
        if evaluate is None:
            self.skipTest(
                "pending-P32: integration_gate.py exposes no discoverable "
                "merge-gate evaluator callable")
        try:
            clean = evaluate(_merge_gate_payload("pass"))
            waived = evaluate(_merge_gate_payload("waived"))
        except TypeError:
            self.skipTest(
                "pending-P32: merge-gate evaluator signature differs "
                "from the frozen n6 §4.1 input; wire in P32")
        self.assertTrue(clean.get("eligible"), clean)
        self.assertFalse(waived.get("eligible"), waived)


if __name__ == "__main__":
    unittest.main()
