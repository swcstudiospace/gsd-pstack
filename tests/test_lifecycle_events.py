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
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "lifecycle_events.py"


def _load() -> ModuleType:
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
    def setUp(self) -> None:
        self.registry = runner._fixture_registry()
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        playbooks = self.repo / "plugins/pstack/skills/poteto-mode/playbooks"
        playbooks.mkdir(parents=True)
        (playbooks / "fix.md").write_text("# fix\n", encoding="utf-8")
        self.result = lifecycle_events.exercise(self.repo, self.registry)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_exercise_ok(self) -> None:
        self.assertTrue(self.result["ok"])
        self.assertEqual(self.result["final_status"], "done")
        self.assertEqual(len(self.result["events"]), 4)

    def test_transition_events_carry_path_and_pin(self) -> None:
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

    def test_chain_links_and_record_notes(self) -> None:
        events = self.result["events"]
        self.assertEqual(events[0]["prev_digest"], "GENESIS")
        for earlier, later in zip(events, events[1:]):
            self.assertEqual(later["prev_digest"], earlier["digest"])
        record, _ = runner.find_run(self.repo, self.result["run_id"])
        for transition in record["transitions"][1:]:
            self.assertIn("lifecycle-table", transition["note"])

    def test_tamper_breaks_chain(self) -> None:
        path = lifecycle_events.bus_path(self.repo)
        lines = path.read_text(encoding="utf-8").splitlines()
        event = json.loads(lines[1])
        event["note"] = "edited after the fact"
        lines[1] = json.dumps(event)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        chain = lifecycle_events.verify_chain(self.repo)
        self.assertFalse(chain["ok"])
        self.assertTrue(chain["problems"])

    def _append_line(self, line: str) -> None:
        path = lifecycle_events.bus_path(self.repo)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")

    def test_a_line_that_is_not_an_event_is_reported(self) -> None:
        for line in ("null", "42", "{\"seq\": 5}"):
            with self.subTest(line=line):
                self._append_line(line)
                chain = lifecycle_events.verify_chain(self.repo)
                self.assertFalse(chain["ok"])
                self.assertIn("not a bus event", " ".join(chain["problems"]))

    def test_a_corrupt_bus_refuses_the_move_before_the_record_changes(self) -> None:
        _, out = runner.dispatch(self.repo, self.registry, prompt="alpha fix second run")
        run_id = out["work_order"]["run_id"]
        self._append_line("{truncated")
        with self.assertRaises(runner.GateRefused):
            lifecycle_events.drive_transition(self.repo, self.registry, run_id, "running")
        with self.assertRaises(runner.GateRefused):
            lifecycle_events.record_checkpoint(self.repo, run_id, "gather")
        record, _ = runner.find_run(self.repo, run_id)
        self.assertEqual(record["status"], "selected")

    def test_a_forged_event_with_a_valid_chain_fails(self) -> None:
        last = self.result["events"][-1]
        for claim, reason in (
            (("verifying", "done"), "records no verifying -> done"),
            (("done", "running"), "is not a move of the table"),
        ):
            with self.subTest(claim=claim):
                path = lifecycle_events.bus_path(self.repo)
                before = path.read_text(encoding="utf-8")
                forged = dict(last, seq=5, prev_digest=last["digest"])
                forged["from"], forged["to"] = claim
                forged["digest"] = lifecycle_events._digest(forged)
                self._append_line(json.dumps(forged))
                chain = lifecycle_events.verify_chain(self.repo)
                self.assertFalse(chain["ok"])
                self.assertEqual(len(chain["problems"]), 1, chain["problems"])
                self.assertIn(reason, chain["problems"][0])
                path.write_text(before, encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
