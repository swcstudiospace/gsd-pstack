"""Stdlib unittest suite for Core 40 F5 (run reaper).

Covers omp-plugin/scripts/run_reaper.py: a seeded orphan (stale,
non-terminal) is collected to failed through the runner with the
reap reason on the record and its tool claim released; a live run
and an unrecognised file in the same store stay byte-identical.
Import is by path via importlib, mirroring the other suites.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "run_reaper.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("run_reaper_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


run_reaper = _load()
runner = run_reaper.runner


class TestReaperDrill(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = runner._fixture_registry()
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        playbooks = self.repo / "plugins/pstack/skills/poteto-mode/playbooks"
        playbooks.mkdir(parents=True)
        (playbooks / "fix.md").write_text("# fix\n", encoding="utf-8")
        (playbooks / "build.md").write_text("# build\n", encoding="utf-8")
        self.result = run_reaper.exercise(self.repo, self.registry)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_orphan_collected_with_reason_and_claim_released(self) -> None:
        self.assertEqual(self.result["orphan_after"]["status"], "failed")
        self.assertIn("reaped", self.result["orphan_after"]["last_transition_note"])
        self.assertIsNone(self.result["claim_after"].get("run_id"))

    def test_live_and_unrecognised_untouched(self) -> None:
        self.assertTrue(self.result["live_unchanged"])
        self.assertTrue(self.result["unrecognised_unchanged"])
        report = self.result["report"]
        self.assertEqual(len(report["reaped"]), 1)
        self.assertEqual(len(report["live"]), 1)
        self.assertEqual(len(report["unrecognised"]), 1)

    def test_a_recent_checkpoint_keeps_a_quiet_run_alive(self) -> None:
        _, out = runner.dispatch(self.repo, self.registry, prompt="delta fix heartbeat")
        run_id = out["work_order"]["run_id"]
        runner.transition(self.repo, self.registry, run_id, "running")
        record, path = runner.find_run(self.repo, run_id)
        record["transitions"][-1]["at"] = "2000-01-01T00:00:00Z"
        path.write_text(json.dumps(record), encoding="utf-8")

        def classes() -> dict[str, str]:
            return {e.get("run_id"): e["class"] for e in run_reaper.scan(self.repo)}

        self.assertEqual(classes()[run_id], "orphan")
        lifecycle_events = importlib.import_module("lifecycle_events")
        lifecycle_events.record_checkpoint(self.repo, run_id, "gather")
        self.assertEqual(classes()[run_id], "live")
        reaped = run_reaper.reap(self.repo, self.registry)["reaped"]
        self.assertNotIn(run_id, [entry["run_id"] for entry in reaped])

    def test_dry_run_reaps_nothing(self) -> None:
        entries = run_reaper.scan(self.repo, ttl=10**9)
        classes = {entry["class"] for entry in entries}
        self.assertIn("terminal", classes)  # the reaped orphan is terminal now
        report = run_reaper.reap(self.repo, self.registry, ttl=0, dry_run=True)
        self.assertTrue(all(e.get("dry_run") for e in report["reaped"]))
        live_id = report["reaped"][0]["run_id"] if report["reaped"] else None
        if live_id is not None:
            record, _ = runner.find_run(self.repo, live_id)
            self.assertEqual(record["status"], "running")  # reported, not collected

    def test_exercise_ok(self) -> None:
        self.assertTrue(self.result["ok"])


class TestReaperCli(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.registry = self.repo / "registry.json"
        fixture = runner._fixture_registry()
        self.registry.write_text(json.dumps(fixture), encoding="utf-8")
        _, out = runner.dispatch(self.repo, fixture, prompt="alpha fix abandoned")
        self.run_id = out["work_order"]["run_id"]
        _, self.path = runner.find_run(self.repo, self.run_id)
        record = json.loads(self.path.read_text(encoding="utf-8"))
        record["transitions"][-1]["at"] = "2000-01-01T00:00:00Z"
        self.path.write_text(json.dumps(record), encoding="utf-8")

    def cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--repo", str(self.repo), "--registry", str(self.registry), *args],
            capture_output=True,
            text=True,
            timeout=60,
        )

    def test_reap_dry_run_reports_the_orphan_and_writes_nothing(self) -> None:
        before = self.path.read_bytes()
        proc = self.cli("reap", "--dry-run")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertTrue(report["dry_run"])
        self.assertEqual([e["run_id"] for e in report["reaped"]], [self.run_id])
        self.assertEqual(self.path.read_bytes(), before)

    def test_scan_classifies_without_reaping(self) -> None:
        proc = self.cli("scan")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        entries = json.loads(proc.stdout)
        self.assertEqual([(e["run_id"], e["class"]) for e in entries], [(self.run_id, "orphan")])
        self.assertEqual(runner.find_run(self.repo, self.run_id)[0]["status"], "selected")

    def test_non_string_status_is_unrecognised_not_a_crash(self) -> None:
        stray = self.path.parent / "stray.json"
        stray.write_text(
            json.dumps({"run_id": "stray", "tool": "alpha-fix", "status": [], "transitions": []}), encoding="utf-8"
        )
        for args in (("scan",), ("reap", "--dry-run")):
            with self.subTest(args=args):
                proc = self.cli(*args)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                report = json.loads(proc.stdout)
                entries = report if args == ("scan",) else report["unrecognised"]
                self.assertIn((str(stray), "unrecognised"), [(e["path"], e["class"]) for e in entries])

    def test_unreadable_registry_is_exit_2(self) -> None:
        self.registry.unlink()
        self.assertEqual(self.cli("reap").returncode, 2)


if __name__ == "__main__":
    unittest.main()
