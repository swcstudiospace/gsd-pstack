"""Stdlib unittest suite for Core 40 F36 (deterministic replay).

Covers omp-plugin/scripts/run_replay.py. Import is by path via importlib,
mirroring the other suites.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "run_replay.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("run_replay_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


m = _load()


class TestReplay(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.runs = Path(self.tmp.name) / "runs"
        self.run_id = m._fixture_run(self.runs)
        m.seal(self.runs, self.run_id)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_identical_at_every_seam(self) -> None:
        report = m.replay(self.runs, self.run_id)
        self.assertTrue(report["identical"])
        self.assertIsNone(report["first_divergence"])
        self.assertEqual(report["seams_compared"], 4)
        self.assertTrue(all(s["match"] for s in report["seams"]))

    def test_tampered_verdict_diverges_at_terminal(self) -> None:
        other = Path(self.tmp.name) / "copy"
        shutil.copytree(self.runs, other)
        record = m.run_record.load_run(other, self.run_id)
        record["verdicts"] = [{"gate": "fixture", "verdict": "fail"}]
        m.run_record.save_run(record, other, now=1700000060)
        report = m.replay(other, self.run_id)
        self.assertFalse(report["identical"])
        self.assertEqual(report["first_divergence"], 3)

    def test_unsealed_run_refused(self) -> None:
        with self.assertRaises(m.ReplayError):
            m.replay(self.runs, "no-such-run")


class TestReviewRound1(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.runs = Path(self.tmp.name) / "runs"
        self.run_id = m._fixture_run(self.runs)
        m.seal(self.runs, self.run_id)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_reseal_over_changed_record_refused(self) -> None:
        record = m.run_record.load_run(self.runs, self.run_id)
        record["verdicts"] = [{"gate": "fixture", "verdict": "fail"}]
        m.run_record.save_run(record, self.runs, now=1700000060)
        with self.assertRaises(m.ReplayError):
            m.seal(self.runs, self.run_id)

    def test_malformed_manifest_refused_not_discarded(self) -> None:
        (self.runs / m.MANIFEST_NAME).write_text("{}\n", encoding="utf-8")
        with self.assertRaises(m.ReplayError):
            m.seal(self.runs, self.run_id)
        self.assertEqual((self.runs / m.MANIFEST_NAME).read_text(encoding="utf-8"), "{}\n")

    def test_missing_seal_log_fails_closed(self) -> None:
        # Round 3: F-18/F-23 (a deleted seal log is unanchored, never a match).
        (self.runs / m.SEAL_LOG_NAME).unlink()
        report = m.replay(self.runs, self.run_id)
        self.assertFalse(report["identical"])
        self.assertFalse(report["anchor_match"])

    def test_non_object_seal_log_line_refused(self) -> None:
        # Round 3: F-22 (seal-log lines must be objects).
        (self.runs / m.SEAL_LOG_NAME).write_text("[1, 2]\n", encoding="utf-8")
        with self.assertRaises(m.ReplayError):
            m.replay(self.runs, self.run_id)

    def test_anchor_binds_recomputed_final_digest(self) -> None:
        # Round 4: F-26 (forged seams + copied final_digest must not pass).
        import json as _json

        record = m.run_record.load_run(self.runs, self.run_id)
        record["verdicts"] = [{"gate": "fixture", "verdict": "fail"}]
        m.run_record.save_run(record, self.runs, now=1700000060)
        manifest_path = self.runs / m.MANIFEST_NAME
        manifest = _json.loads(manifest_path.read_text(encoding="utf-8"))
        forged = m.seams_for(record)
        manifest["runs"][self.run_id]["seams"] = forged
        # final_digest deliberately left at the anchored (original) value.
        manifest_path.write_text(_json.dumps(manifest), encoding="utf-8")
        report = m.replay(self.runs, self.run_id)
        self.assertFalse(report["identical"])
        self.assertFalse(report["anchor_match"])

    def test_seal_over_non_dict_entry_refused(self) -> None:
        # Round 4: F-28 (a non-dict manifest entry is refused, not crashed on).
        import json as _json

        manifest_path = self.runs / m.MANIFEST_NAME
        manifest = _json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["runs"][self.run_id] = "x"
        manifest_path.write_text(_json.dumps(manifest), encoding="utf-8")
        with self.assertRaises(m.ReplayError):
            m.seal(self.runs, self.run_id)

    def test_deleted_manifest_entry_cannot_reset_anchor(self) -> None:
        # Round 5: F-37 (the seal log itself guards re-sealing).
        import json as _json

        record = m.run_record.load_run(self.runs, self.run_id)
        record["verdicts"] = [{"gate": "fixture", "verdict": "fail"}]
        m.run_record.save_run(record, self.runs, now=1700000060)
        manifest_path = self.runs / m.MANIFEST_NAME
        manifest = _json.loads(manifest_path.read_text(encoding="utf-8"))
        del manifest["runs"][self.run_id]
        manifest_path.write_text(_json.dumps(manifest), encoding="utf-8")
        with self.assertRaises(m.ReplayError):
            m.seal(self.runs, self.run_id)

    def test_corrupt_seal_log_refuses_seal(self) -> None:
        # Round 5: F-34 (a corrupt seal log is refused, never restarted).
        import json as _json

        runs2 = Path(self.tmp.name) / "runs2"
        run_id2 = m._fixture_run(runs2)
        (runs2 / m.SEAL_LOG_NAME).write_text("not json\n", encoding="utf-8")
        with self.assertRaises(m.ReplayError):
            m.seal(runs2, run_id2)


if __name__ == "__main__":
    unittest.main()
