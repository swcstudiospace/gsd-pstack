"""R-8 stale-green SHA fixtures (design-n7 R-8; AC-RISK-8).

The SHA-bound checker lives in integration_gate.py, which does
not exist yet, so its gate assertion is skipped pending-P32 —
never faked. The observable piece that exists today is the same
binding at evidence level: verdict_gate digests the evidence
bytes at verdict time and refuses completion when the bytes
have changed since (a green recorded against yesterday's
evidence is not evidence for today's tree), and the runner
re-validates artefact evidence against the current repo.
"""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"
INTEGRATION_GATE = SCRIPTS / "integration_gate.py"

HEAD_SHA = "a" * 40
OTHER_SHA = "b" * 40
MERGE_SHA = "c" * 40


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load("runner_risk_stale_sha", SCRIPTS / "runner.py")
verdict_gate = _load("verdict_gate_risk_stale_sha", SCRIPTS / "verdict_gate.py")


class TestEvidenceDigestBinding(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)
        self.evidence = self.repo / "evidence.txt"
        self.evidence.write_text("green on seed bytes\n", encoding="utf-8")
        self.verdict = verdict_gate.make_verdict(
            "wb-x", "pass", self.evidence, ["seed check"])
        self.record = {"verdicts": [self.verdict]}
        self.entry = {"workbooks": ["wb-x"]}

    def test_exact_bytes_accepted(self):
        self.assertIsNone(
            verdict_gate.assert_completable(self.record, self.entry))

    def test_changed_evidence_refused_as_stale(self):
        self.evidence.write_text("different bytes under the same name\n",
                                 encoding="utf-8")
        with self.assertRaises(verdict_gate.VerdictError) as ctx:
            verdict_gate.assert_completable(self.record, self.entry)
        self.assertIn("stale digest", str(ctx.exception))

    def test_missing_evidence_refused_as_stale(self):
        self.evidence.unlink()
        with self.assertRaises(verdict_gate.VerdictError) as ctx:
            verdict_gate.assert_completable(self.record, self.entry)
        self.assertIn("stale digest", str(ctx.exception))

    def test_restored_bytes_accepted_again(self):
        original = self.evidence.read_bytes()
        self.evidence.write_text("tampered\n", encoding="utf-8")
        self.evidence.write_bytes(original)
        self.assertIsNone(
            verdict_gate.assert_completable(self.record, self.entry))


class TestRunnerArtefactRevalidation(unittest.TestCase):
    def test_artefact_evidence_rechecked_against_current_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "evidence.txt").write_text("seed\n", encoding="utf-8")
            tool = runner._fixture_registry()["tools"][0]
            verdict = {
                "leg": tool["verification"]["playbooks"][0], "result": "pass",
                "checks": [{"name": "artefact",
                            "evidence": {"artefact": "evidence.txt"}}],
            }
            self.assertEqual(runner.validate_verdict(repo, tool, verdict), [])
            (repo / "evidence.txt").unlink()
            errors = runner.validate_verdict(repo, tool, verdict)
            self.assertTrue(any("artefact" in e for e in errors), errors)


def _merge_gate_payload(head_sha=HEAD_SHA, check_sha=HEAD_SHA,
                        muse_sha=HEAD_SHA, p3_status="pass"):
    return {
        "pr_number": 1,
        "head_sha": head_sha,
        "required_checks": [
            {"context": "foundation", "conclusion": "success", "sha": check_sha},
            {"context": "Ultrathink Muse Review", "conclusion": "success",
             "sha": check_sha},
        ],
        "muse": {"score": 5, "max_score": 5, "head_sha": muse_sha,
                 "armed": True, "evidence_ref": "muse-evidence"},
        "rubric": [
            {"id": "P1", "status": "pass", "evidence_ref": "ev"},
            {"id": "P2", "status": "pass", "evidence_ref": "ev"},
            {"id": "P3", "status": p3_status, "evidence_ref": "ev"},
            {"id": "P4", "status": "pending_post_merge", "evidence_ref": "ev"},
            {"id": "P5", "status": "pass", "evidence_ref": "ev"},
        ],
        "intent": "land",
    }


def _find_merge_gate_evaluator(module):
    for name in dir(module):
        lowered = name.lower()
        if "merge" in lowered and "gate" in lowered and callable(getattr(module, name)):
            return getattr(module, name)
    return None


class TestShaCheckerGate(unittest.TestCase):
    def test_sha_bound_checker_pending_p32(self):
        if not INTEGRATION_GATE.is_file():
            self.skipTest(
                "pending-P32: integration_gate.py SHA checker (R-8) does "
                "not exist yet; only the evidence-digest binding above is "
                "executable pre-P32")
        module = _load("integration_gate_risk_stale_sha", INTEGRATION_GATE)
        evaluate = _find_merge_gate_evaluator(module)
        if evaluate is None:
            self.skipTest(
                "pending-P32: integration_gate.py exists but exposes no "
                "discoverable merge-gate evaluator callable")
        try:
            baseline = evaluate(_merge_gate_payload())
        except TypeError:
            self.skipTest(
                "pending-P32: merge-gate evaluator signature differs from "
                "the frozen n6 §4.1 input document; wire this fixture to "
                "its real signature in P32")
        self.assertTrue(baseline.get("eligible"), baseline)
        for label, payload in (
            ("check on other SHA", _merge_gate_payload(check_sha=OTHER_SHA)),
            ("muse on other SHA", _merge_gate_payload(muse_sha=OTHER_SHA)),
            ("branch green vs merge SHA",
             _merge_gate_payload(head_sha=MERGE_SHA, check_sha=HEAD_SHA,
                                 muse_sha=HEAD_SHA)),
        ):
            with self.subTest(case=label):
                result = evaluate(payload)
                self.assertFalse(
                    result.get("eligible"), (label, result))
                self.assertIn("sha", " ".join(result.get("blockers") or []).lower())


if __name__ == "__main__":
    unittest.main()
