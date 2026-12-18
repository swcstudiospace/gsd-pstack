"""Stdlib unittest suite for Core 40 F31 (bus-native lifecycle events).

Covers omp-plugin/scripts/lifecycle_events.py: transitions driven
through the module append provenance-bearing events to the lifecycle
bus, the hash chain verifies end to end, transition events and the
record's own transition notes both carry the F22 table pin, and a
tampered bus fails verification. Import is by path via importlib,
mirroring the other suites.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "lifecycle_events.py"


def _load():
    spec = importlib.util.spec_from_file_location("lifecycle_events_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


lifecycle_events = _load()
runner = lifecycle_events.runner
lifecycle_fsm = lifecycle_events.lifecycle_fsm


class TestBus(unittest.TestCase):
    def setUp(self):
        self.registry = runner._fixture_registry()
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        playbooks = self.repo / "plugins/pstack/skills/poteto-mode/playbooks"
        playbooks.mkdir(parents=True)
        (playbooks / "fix.md").write_text("# fix\n", encoding="utf-8")
        self.result = lifecycle_events.exercise(self.repo, self.registry)

    def tearDown(self):
        self.tmp.cleanup()

    def test_exercise_ok(self):
        self.assertTrue(self.result["ok"])
        self.assertEqual(self.result["final_status"], "done")
        self.assertEqual(len(self.result["events"]), 4)

    def test_transition_events_carry_path_and_pin(self):
        transitions = [
            e for e in self.result["events"] if e["type"] == "lifecycle.transition"
        ]
        self.assertEqual(
            [(e["from"], e["to"]) for e in transitions],
            [("selected", "running"), ("running", "verifying"), ("verifying", "done")],
        )
        for event in transitions:
            self.assertEqual(event["table"]["version"], lifecycle_fsm.TABLE_VERSION)
            self.assertEqual(event["table"]["digest"], lifecycle_fsm.table_digest())

    def test_chain_links_and_record_notes(self):
        events = self.result["events"]
        self.assertEqual(events[0]["prev_digest"], "GENESIS")
        for earlier, later in zip(events, events[1:]):
            self.assertEqual(later["prev_digest"], earlier["digest"])
        record, _ = runner.find_run(self.repo, self.result["run_id"])
        for transition in record["transitions"][1:]:
            self.assertIn("lifecycle-table", transition["note"])

    def test_tamper_breaks_chain(self):
        path = lifecycle_events.bus_path(self.repo)
        lines = path.read_text(encoding="utf-8").splitlines()
        event = json.loads(lines[1])
        event["note"] = "edited after the fact"
        lines[1] = json.dumps(event)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        chain = lifecycle_events.verify_chain(self.repo)
        self.assertFalse(chain["ok"])
        self.assertTrue(chain["problems"])


if __name__ == "__main__":
    unittest.main()
