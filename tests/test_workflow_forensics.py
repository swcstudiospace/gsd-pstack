"""Stdlib unittest suite for omp-plugin/scripts/workflow_forensics.py.

Import by path via importlib. All fixtures live in TemporaryDirectory;
no network, no writes outside temp dirs.
Run: python3 -m unittest tests.test_workflow_forensics
  or: python3 -m unittest discover -s tests -p 'test_workflow_forensics.py'
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "workflow_forensics.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("forensics_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


forensics = _load()

CLEAN_FILES = {
    ".planning/ROADMAP.md": "# R\n\n- [x] Phase 1: Alpha\n- [x] Phase 2: Beta\n",
    ".planning/STATE.md": "# State\n\nCurrent: Phase 2 (`.planning/phases/02-beta/`)\n",
    ".planning/phases/01-alpha/01-01-PLAN.md": "plan\n",
    ".planning/phases/01-alpha/01-01-SUMMARY.md": "summary\n",
    ".planning/phases/02-beta/02-01-PLAN.md": "plan\n",
    ".planning/phases/02-beta/02-01-SUMMARY.md": "summary\n",
    ".planning/phases/02-beta/CONTEXT.md": "ctx\n",
}


class ForensicsCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_clean_tree(self) -> None:
        for rel, text in CLEAN_FILES.items():
            self.write(rel, text)

    def check(self, events_path: str | Path | None = None,
              label: str | None = None) -> dict[str, Any]:
        result: dict[str, Any] = forensics.check_root(self.root, events_path, label)
        return result

    def codes(self, result: Mapping[str, Any]) -> list[str]:
        return [a["code"] for a in result["anomalies"]]

    def assertPathsExist(self, result: Mapping[str, Any]) -> None:
        for anomaly in result["anomalies"]:
            self.assertIn(anomaly["code"], forensics.CODES)
            if anomaly["path"].startswith(".planning/"):
                self.assertTrue(
                    (self.root / anomaly["path"]).exists()
                    or anomaly["code"] == "stale_state",
                    f"reported path missing: {anomaly}",
                )

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, text=True, check=False,
        )


class TestCleanTree(ForensicsCase):
    def test_clean_tree_has_no_anomalies(self) -> None:
        self.write_clean_tree()
        result = self.check()
        self.assertEqual(result, {"anomalies": [], "diagnosis": []})

    def test_clean_tree_with_sequential_events(self) -> None:
        self.write_clean_tree()
        events = self.write("events.json", json.dumps(
            [{"seq": 1}, {"seq": 2}, {"seq": 3}]))
        result = self.check(events, "events.json")
        self.assertEqual(result["anomalies"], [])


class TestPlanWithoutSummary(ForensicsCase):
    def test_unpaired_plan_is_named(self) -> None:
        self.write_clean_tree()
        self.write(".planning/phases/03-gamma/03-01-PLAN.md", "plan\n")
        self.write(".planning/ROADMAP.md",
                   "# R\n\n- [x] Phase 1: Alpha\n- [x] Phase 2: Beta\n"
                   "- [x] Phase 3: Gamma\n")
        # Keep STATE current so only the pairing anomaly fires.
        self.write(".planning/STATE.md",
                   "# State\n\nCurrent: Phase 3 (`.planning/phases/03-gamma/`)\n")
        result = self.check()
        self.assertEqual(self.codes(result), ["plan_without_summary"])
        self.assertEqual(
            result["anomalies"][0]["path"],
            ".planning/phases/03-gamma/03-01-PLAN.md",
        )
        self.assertPathsExist(result)

    def test_bare_plan_pairs_with_bare_summary(self) -> None:
        self.write(".planning/ROADMAP.md", "# R\n\n- [x] Phase 1: Alpha\n")
        self.write(".planning/STATE.md",
                   "# State\n\nCurrent: Phase 1 (`.planning/phases/01-a/`)\n")
        self.write(".planning/phases/01-a/PLAN.md", "plan\n")
        self.write(".planning/phases/01-a/SUMMARY.md", "summary\n")
        self.assertEqual(self.check()["anomalies"], [])


class TestStaleState(ForensicsCase):
    def test_state_behind_phase_tree_is_stale(self) -> None:
        self.write_clean_tree()
        self.write(".planning/STATE.md",
                   "# State\n\nCurrent: Phase 1 (`.planning/phases/01-alpha/`)\n")
        result = self.check()
        self.assertEqual(self.codes(result), ["stale_state"])
        self.assertEqual(result["anomalies"][0]["path"], ".planning/STATE.md")
        self.assertPathsExist(result)

    def test_missing_state_with_phases_is_stale(self) -> None:
        self.write_clean_tree()
        (self.root / ".planning" / "STATE.md").unlink()
        result = self.check()
        self.assertEqual(self.codes(result), ["stale_state"])
        self.assertPathsExist(result)

    def test_state_referencing_missing_phase_dir_is_stale(self) -> None:
        self.write_clean_tree()
        self.write(".planning/STATE.md",
                   "# State\n\nCurrent: Phase 2 (`.planning/phases/02-beta/`)\n"
                   "Next: `.planning/phases/09-omega/`\n")
        result = self.check()
        self.assertIn("stale_state", self.codes(result))


class TestOrphanArtifact(ForensicsCase):
    def test_unknown_file_in_phase_dir_is_orphan(self) -> None:
        self.write_clean_tree()
        self.write(".planning/phases/01-alpha/stray-notes.md", "stray\n")
        result = self.check()
        self.assertEqual(self.codes(result), ["orphan_artifact"])
        self.assertEqual(
            result["anomalies"][0]["path"],
            ".planning/phases/01-alpha/stray-notes.md",
        )
        self.assertPathsExist(result)

    def test_summary_without_plan_is_orphan(self) -> None:
        self.write_clean_tree()
        self.write(".planning/phases/02-beta/02-02-SUMMARY.md", "summary\n")
        result = self.check()
        self.assertEqual(self.codes(result), ["orphan_artifact"])
        self.assertEqual(
            result["anomalies"][0]["path"],
            ".planning/phases/02-beta/02-02-SUMMARY.md",
        )


class TestEventGaps(ForensicsCase):
    def _events(self, payload: object) -> Path:
        return self.write("events.json", json.dumps(payload))

    def test_missing_seq_is_event_gap(self) -> None:
        self.write_clean_tree()
        events = self._events([{"seq": 1}, {"seq": 3}])
        result = self.check(events, "events.json")
        self.assertEqual(self.codes(result), ["event_gap"])
        self.assertEqual(result["anomalies"][0]["path"], "events.json")
        self.assertIn("2", result["anomalies"][0]["detail"])

    def test_duplicate_seq_is_event_gap(self) -> None:
        self.write_clean_tree()
        events = self._events([{"seq": 1}, {"seq": 1}, {"seq": 2}])
        result = self.check(events, "events.json")
        self.assertEqual(self.codes(result), ["event_gap"])
        self.assertIn("duplicate", result["anomalies"][0]["detail"])

    def test_wrapped_events_and_id_alias(self) -> None:
        self.write_clean_tree()
        events = self._events({"events": [{"id": 5}, {"id": 6}]})
        self.assertEqual(self.check(events, "events.json")["anomalies"], [])

    def test_malformed_payloads_raise(self) -> None:
        self.write_clean_tree()
        for payload in ("{nope", json.dumps({"nope": []}),
                        json.dumps([{"type": "x"}]),
                        json.dumps([{"seq": "1"}]),
                        json.dumps([1, 2])):
            events = self.write("events.json", payload)
            with self.assertRaises(forensics.ForensicsError, msg=payload):
                self.check(events, "events.json")


class TestCli(ForensicsCase):
    def test_clean_exits_0(self) -> None:
        self.write_clean_tree()
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload, {"anomalies": [], "diagnosis": []})

    def test_anomaly_exits_1_sorted(self) -> None:
        self.write_clean_tree()
        self.write(".planning/phases/03-gamma/03-01-PLAN.md", "plan\n")
        self.write(".planning/phases/01-alpha/stray.md", "stray\n")
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        payload = json.loads(proc.stdout)
        codes = [a["code"] for a in payload["anomalies"]]
        self.assertEqual(codes, sorted(codes))
        self.assertIn("orphan_artifact", codes)
        self.assertIn("plan_without_summary", codes)
        self.assertEqual(payload["diagnosis"], [])

    def test_missing_root_exits_2(self) -> None:
        proc = self.run_cli("--root", str(Path(self._tmp.name) / "nope"))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertIn("error", json.loads(proc.stderr))

    def test_missing_events_file_exits_2(self) -> None:
        self.write_clean_tree()
        proc = self.run_cli("--root", str(self.root),
                            "--events-file", str(self.root / "nope.json"))
        self.assertEqual(proc.returncode, 2)

    def test_malformed_events_exits_2(self) -> None:
        self.write_clean_tree()
        events = self.write("events.json", "{nope")
        proc = self.run_cli("--root", str(self.root),
                            "--events-file", str(events))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_help_exits_0(self) -> None:
        proc = self.run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("--events-file", proc.stdout)

    def test_output_is_deterministic(self) -> None:
        self.write_clean_tree()
        self.write(".planning/phases/01-alpha/stray.md", "stray\n")
        first = self.run_cli("--root", str(self.root))
        second = self.run_cli("--root", str(self.root))
        self.assertEqual(first.stdout, second.stdout)

    def test_self_test_exits_0(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(forensics._self_test(), 0)


if __name__ == "__main__":
    unittest.main()
