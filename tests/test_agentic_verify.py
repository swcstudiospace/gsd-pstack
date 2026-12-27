"""Agentic Verification gate state machine (v18 phase 74): claims, evidence, gate."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING, Any
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "omp-plugin" / "scripts" / "agentic_verify.py"
if TYPE_CHECKING:
    import agentic_verify as av
else:
    spec = importlib.util.spec_from_file_location("agentic_verify_ut", SCRIPT)
    av = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = av
    spec.loader.exec_module(av)

HEX = "a" * 64
PHASE = "74-demo"


def claim(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "claim_id": "V-01",
        "kind": "checks_pass",
        "statement": "tests pass",
        "verifier_ref": "python -m unittest",
        "verifier_kind": "command",
        "fatal": True,
        "expected": {"exit_code": 0},
    }
    base.update(over)
    return base


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        pdir = self.root / ".planning" / "phases" / PHASE
        pdir.mkdir(parents=True)
        (pdir / "CONTEXT.md").write_text("# ctx\n", encoding="utf-8")
        (pdir / "PLAN.md").write_text("# plan\n", encoding="utf-8")
        (self.root / "src.txt").write_text("v1\n", encoding="utf-8")
        self.claims = [claim(), claim(claim_id="V-02", fatal=False)]

    def init(
        self, claims: list[dict[str, Any]] | None = None, changed: tuple[str, ...] = ("src.txt",), budget: int = 3
    ) -> tuple[int, dict[str, Any]]:
        result: tuple[int, dict[str, Any]] = av.init_phase(
            self.root, PHASE, "v18", "worker-1", self.claims if claims is None else claims, changed, budget
        )
        return result

    def verifying(self, claims: list[dict[str, Any]] | None = None, budget: int = 3) -> None:
        code, _ = self.init(claims=claims, budget=budget)
        self.assertEqual(code, av.EXIT_OK)
        self.assertEqual(av.begin(self.root, PHASE)[0], av.EXIT_OK)
        self.assertEqual(av.enter_verification(self.root, PHASE)[0], av.EXIT_OK)

    def record(
        self, cid: str = "V-01", classification: str = "pass", vid: str = "verifier-1", kind: str = "command", **kw: Any
    ) -> tuple[int, dict[str, Any]]:
        result: tuple[int, dict[str, Any]] = av.record_evidence(self.root, PHASE, cid, classification, vid, kind, **kw)
        return result

    def state(self) -> dict[str, Any]:
        state = av.load_state(self.root, PHASE)
        assert state is not None
        return state


class ValidationTests(Base):
    def test_claim_validation_names_the_claim(self) -> None:
        errs = av.validate_claims([claim(kind="nope")])
        self.assertTrue(any("claim V-01" in e and "'nope'" in e for e in errs), errs)
        errs = av.validate_claims([claim(bogus=1)])
        self.assertTrue(any("unknown key 'bogus'" in e for e in errs), errs)
        bad = claim()
        del bad["statement"]
        errs = av.validate_claims([bad])
        self.assertTrue(any("missing required field 'statement'" in e for e in errs), errs)
        errs = av.validate_claims([claim(), claim()])
        self.assertTrue(any("duplicate claim_id" in e for e in errs), errs)
        errs = av.validate_claims([claim(depends_on=["V-99"])])
        self.assertTrue(any("depends_on unknown claim 'V-99'" in e for e in errs), errs)
        errs = av.validate_claims([claim(independent=False)])
        self.assertTrue(any("independent must be true" in e for e in errs), errs)
        errs = av.validate_claims([claim(depends_on=["V-01"])])
        self.assertTrue(any("depends_on names itself" in e for e in errs), errs)

    def test_init_rejects_bad_keys_paths_and_budget(self) -> None:
        code, p = av.init_phase(self.root, "Bad Key", "v18", "w", [claim()])
        self.assertEqual(code, av.EXIT_FINDINGS)
        self.assertTrue(any("phase_key" in f for f in p["findings"]), p)
        code, p = self.init(changed=("../escape",))
        self.assertEqual(code, av.EXIT_FINDINGS)
        self.assertTrue(any("escapes or is absolute" in f for f in p["findings"]), p)
        code, p = self.init(budget=0)
        self.assertEqual(code, av.EXIT_FINDINGS)
        self.assertTrue(any("budget" in f for f in p["findings"]), p)

    def test_init_refuses_existing_state(self) -> None:
        self.assertEqual(self.init()[0], av.EXIT_OK)
        code, p = self.init()
        self.assertEqual(code, av.EXIT_FINDINGS)
        self.assertTrue(any("state exists" in f for f in p["findings"]), p)

    def test_escaping_or_newline_phase_key_is_rejected(self) -> None:
        for bad in ("../escape", "/abs", "74-demo\n"):
            with self.assertRaises(av.VerifyError):
                av.load_state(self.root, bad)
        code, p = av.init_phase(self.root, "74-demo\n", "v18", "w", [claim()])
        self.assertEqual(code, av.EXIT_FINDINGS)
        errs = av.validate_claims([claim(claim_id="V-01\n")])
        self.assertTrue(any("claim_id" in e for e in errs), errs)


class DigestTests(Base):
    def test_digest_deterministic_and_sensitive(self) -> None:
        d1 = av.compute_digest(self.root, PHASE, ["src.txt"])
        self.assertEqual(len(d1), 64)
        self.assertEqual(d1, av.compute_digest(self.root, PHASE, ["src.txt"]))
        (self.root / "src.txt").write_text("v2\n", encoding="utf-8")
        d2 = av.compute_digest(self.root, PHASE, ["src.txt"])
        self.assertNotEqual(d1, d2)
        (self.root / ".planning" / "phases" / PHASE / "PLAN.md").write_text("# plan 2\n", encoding="utf-8")
        d3 = av.compute_digest(self.root, PHASE, ["src.txt"])
        self.assertNotEqual(d2, d3)
        (self.root / ".planning" / "phases" / PHASE / "CONTEXT.md").write_text("# ctx 2\n", encoding="utf-8")
        d4 = av.compute_digest(self.root, PHASE, ["src.txt"])
        self.assertNotEqual(d3, d4)

    def test_digest_rejects_path_escape(self) -> None:
        with self.assertRaises(av.VerifyError):
            av.compute_digest(self.root, PHASE, ["../outside"])
        with self.assertRaises(av.VerifyError):
            av.compute_digest(self.root, PHASE, ["/etc/passwd"])


class GateTests(Base):
    def test_gate_requires_verifying_state(self) -> None:
        self.init()
        self.assertEqual(av.gate(self.root, PHASE)[0], av.EXIT_FINDINGS)
        self.assertEqual(av.begin(self.root, PHASE)[0], av.EXIT_OK)
        self.assertEqual(av.gate(self.root, PHASE)[0], av.EXIT_FINDINGS)
        self.assertEqual(av.enter_verification(self.root, PHASE)[0], av.EXIT_OK)
        code, p = av.gate(self.root, PHASE)
        self.assertEqual(code, av.EXIT_VERIFICATION)
        self.assertEqual(p["status"], "verification_failed")

    def test_self_asserted_evidence_refused(self) -> None:
        self.verifying()
        code, p = self.record(vid="worker-1")
        self.assertEqual(code, av.EXIT_FINDINGS)
        self.assertTrue(any("self_asserted" in f for f in p["findings"]), p)
        self.assertEqual(self.state()["evidence"], [])

    def test_pass_evidence_completes_and_marks_partial(self) -> None:
        self.verifying()
        code, p = self.record()
        self.assertEqual(code, av.EXIT_OK)
        self.assertEqual(p["evidence"]["evidence_id"], "VE-74-demo-V-01-a1")
        code, p = av.gate(self.root, PHASE)
        self.assertEqual(code, av.EXIT_OK)
        self.assertEqual(p["status"], "complete")
        self.assertEqual(p["partial"], ["V-02"])
        self.assertEqual(self.state()["status"], "complete")
        code, p = av.gate(self.root, PHASE)
        self.assertEqual((code, p["status"]), (av.EXIT_OK, "complete"))

    def test_missing_fatal_pass_refuses_gate(self) -> None:
        self.verifying(claims=[claim(), claim(claim_id="V-03")])
        self.record()
        code, p = av.gate(self.root, PHASE)
        self.assertEqual(code, av.EXIT_VERIFICATION)
        self.assertEqual(p["status"], "verification_failed")
        self.assertEqual([b["claim_id"] for b in p["blockers"]], ["V-03"])
        self.assertEqual(self.state()["status"], "verification_failed")

    def test_digest_change_invalidates_prior_pass(self) -> None:
        self.verifying()
        self.record()
        (self.root / ".planning" / "phases" / PHASE / "PLAN.md").write_text("# changed\n", encoding="utf-8")
        code, p = av.gate(self.root, PHASE)
        self.assertEqual(code, av.EXIT_VERIFICATION)
        self.assertTrue(any(b["claim_id"] == "V-01" for b in p["blockers"]), p)

    def test_complete_gate_rechecks_the_digest(self) -> None:
        self.verifying()
        self.record()
        self.assertEqual(av.gate(self.root, PHASE)[0], av.EXIT_OK)
        (self.root / ".planning" / "phases" / PHASE / "PLAN.md").write_text(
            "# changed after complete\n", encoding="utf-8"
        )
        code, p = av.gate(self.root, PHASE)
        self.assertEqual(code, av.EXIT_VERIFICATION)
        self.assertEqual(p["status"], "verification_failed")

    def test_self_asserted_with_whitespace_is_refused(self) -> None:
        self.verifying()
        code, p = self.record(vid="worker-1 ")
        self.assertEqual(code, av.EXIT_FINDINGS)
        self.assertTrue(any("self_asserted" in f for f in p["findings"]), p)

    def test_unknown_claim_and_bad_classification(self) -> None:
        self.verifying()
        code, p = self.record(cid="V-99")
        self.assertEqual(code, av.EXIT_FINDINGS)
        code, p = self.record(classification="maybe")
        self.assertEqual(code, av.EXIT_USAGE)
        code, p = self.record(kind="artifact_inspection")
        self.assertEqual(code, av.EXIT_FINDINGS)
        code, p = self.record(artifact_refs=[{"path": "../x", "digest": HEX}])
        self.assertEqual(code, av.EXIT_FINDINGS)


class RetryTests(Base):
    def test_transient_retries_then_escalates_with_batched_question(self) -> None:
        self.verifying(budget=3)
        for _ in range(2):
            code, p = self.record(classification="fail_transient", logical_ref="logs/a")
            self.assertEqual(code, av.EXIT_OK)
            self.assertTrue(p["retry"])
            self.assertFalse(p["escalated"])
            self.assertEqual(p["phase_status"], "verifying")
        code, p = self.record(classification="fail_transient", logical_ref="logs/b")
        self.assertEqual(code, av.EXIT_OK)
        self.assertFalse(p["retry"])
        self.assertTrue(p["escalated"])
        self.assertEqual(p["phase_status"], "blocked_hitl")
        question = self.state()["hitl"][0]
        self.assertEqual(question["scope"], f"phase:{PHASE}")
        self.assertIn("VE-74-demo-V-01-a3", question["evidence_ids"])
        self.assertEqual(question["logical_refs"], ["logs/a", "logs/b"])
        code, p = av.gate(self.root, PHASE)
        self.assertEqual(code, av.EXIT_BLOCKED)

    def test_failing_claims_share_one_batched_question(self) -> None:
        claims = [claim(), claim(claim_id="V-02", fatal=True)]
        self.verifying(claims=claims)
        self.record(cid="V-01", classification="fail_transient", logical_ref="logs/one")
        self.record(cid="V-02", classification="fail_deterministic", logical_ref="logs/two")
        state = self.state()
        self.assertEqual(len(state["hitl"]), 1)
        question = state["hitl"][0]
        self.assertEqual(question["scope"], f"phase:{PHASE}")
        self.assertEqual(question["claims"], ["V-01", "V-02"])
        self.assertEqual(len(question["evidence_ids"]), 2)
        self.assertEqual(question["logical_refs"], ["logs/one", "logs/two"])

    def test_deterministic_unverifiable_and_human_escalate_immediately(self) -> None:
        for cls in ("fail_deterministic", "unverifiable", "blocked_on_human"):
            with self.subTest(classification=cls):
                root = Path(self._tmp.name) / cls
                pdir = root / ".planning" / "phases" / PHASE
                pdir.mkdir(parents=True)
                (pdir / "CONTEXT.md").write_text("# c\n", encoding="utf-8")
                self.assertEqual(av.init_phase(root, PHASE, "v18", "w", [claim()])[0], av.EXIT_OK)
                av.begin(root, PHASE)
                av.enter_verification(root, PHASE)
                code, p = av.record_evidence(root, PHASE, "V-01", cls, "verifier-1", "command")
                self.assertEqual(code, av.EXIT_OK)
                self.assertTrue(p["escalated"])
                self.assertEqual(p["phase_status"], "blocked_hitl")

    def test_resume_clears_hitl_and_completes_after_pass(self) -> None:
        self.verifying(budget=2)
        self.record(classification="fail_transient")
        self.record(classification="fail_transient")
        self.assertEqual(self.state()["status"], "blocked_hitl")
        code, p = av.resume(self.root, PHASE, note="approved", extra_attempts=1)
        self.assertEqual(code, av.EXIT_OK)
        self.assertEqual(p["phase_status"], "verifying")
        self.assertEqual(p["budget"], 3)
        self.assertEqual(self.state()["hitl"], [])
        self.assertIn("approved", self.state()["notes"])
        self.assertEqual(self.record()[0], av.EXIT_OK)
        code, p = av.gate(self.root, PHASE)
        self.assertEqual(code, av.EXIT_OK)
        self.assertEqual(p["status"], "complete")

    def test_resume_refused_from_other_states(self) -> None:
        self.verifying()
        self.assertEqual(av.resume(self.root, PHASE)[0], av.EXIT_FINDINGS)


class IdempotencyTests(Base):
    def test_concurrent_records_are_not_lost(self) -> None:
        claims = [claim(claim_id=f"V-{n:02d}") for n in range(1, 7)]
        self.verifying(claims=claims)
        load = av.load_state

        def slow_load(*args: Any) -> Any:
            state = load(*args)
            time.sleep(0.02)  # widen the read-modify-write window
            return state

        with mock.patch.object(av, "load_state", slow_load), ThreadPoolExecutor(len(claims)) as pool:
            # map re-raises anything a worker raised
            codes = [code for code, _ in pool.map(self.record, [c["claim_id"] for c in claims])]
        self.assertEqual(codes, [av.EXIT_OK] * len(claims))
        self.assertEqual(len(self.state()["evidence"]), len(claims))

    def test_same_pass_recorded_twice_is_idempotent(self) -> None:
        self.verifying()
        self.assertEqual(self.record()[0], av.EXIT_OK)
        code, p = self.record()
        self.assertEqual(code, av.EXIT_OK)
        self.assertTrue(p["idempotent"])
        self.assertEqual(len(self.state()["evidence"]), 1)
        stored = sorted(p.name for p in (self.root / ".gsd" / "_verify").iterdir())
        self.assertEqual(stored, [f"{PHASE}.json", f"{PHASE}.lock"])  # no temp left


class CliTests(Base):
    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False)

    def test_cli_walk_and_exit_codes(self) -> None:
        claims_file = self.root / "claims.json"
        claims_file.write_text(json.dumps([claim(), claim(claim_id="V-02", fatal=False)]), encoding="utf-8")
        base = ["--repo", str(self.root)]
        proc = self.run_cli(
            "init",
            "--phase",
            PHASE,
            "--milestone",
            "v18",
            "--executor-id",
            "worker-1",
            "--claims",
            str(claims_file),
            "--changed-file",
            "src.txt",
            *base,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["status"], "ok")
        self.assertEqual(self.run_cli("begin", "--phase", PHASE, *base).returncode, 0)
        self.assertEqual(self.run_cli("verify", "--phase", PHASE, *base).returncode, 0)
        proc = self.run_cli(
            "record",
            "--phase",
            PHASE,
            "--claim",
            "V-01",
            "--classification",
            "pass",
            "--verifier-id",
            "worker-1",
            "--verifier-kind",
            "command",
            *base,
        )
        self.assertEqual(proc.returncode, 1)
        proc = self.run_cli(
            "record",
            "--phase",
            PHASE,
            "--claim",
            "V-01",
            "--classification",
            "pass",
            "--verifier-id",
            "verifier-1",
            "--verifier-kind",
            "command",
            "--output-digest",
            HEX,
            *base,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout)
        proc = self.run_cli("gate", "--phase", PHASE, *base)
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertEqual(json.loads(proc.stdout)["status"], "complete")
        proc = self.run_cli("state", "--phase", PHASE, *base)
        self.assertEqual(json.loads(proc.stdout)["phase_status"], "complete")
        proc = self.run_cli("digest", "--phase", PHASE, "--changed-file", "src.txt", *base)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(len(json.loads(proc.stdout)["phase_digest"]), 64)
        proc = self.run_cli(
            "record",
            "--phase",
            PHASE,
            "--claim",
            "V-01",
            "--classification",
            "nope",
            "--verifier-id",
            "v",
            "--verifier-kind",
            "command",
            *base,
        )
        self.assertEqual(proc.returncode, 2)

    def test_self_test_cli(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("ok", proc.stdout)


if __name__ == "__main__":
    unittest.main()
