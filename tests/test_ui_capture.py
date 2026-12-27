"""Stdlib unittest suite for omp-plugin/scripts/ui_capture.py (E-L1/E-L2).

Import by path via importlib. Unit paths (absent-browser refusal, pillar
record builder) run everywhere including CI; the live capture is
``skipUnless`` Playwright Chromium is importable *and* downloaded — CI
installs no browser, so the live leg skips there by design and is never
silently passed. All fixtures live in TemporaryDirectory; the only
network-shaped target is the local fixture file served over file://.
Run: python3 -m unittest discover -s tests
"""

import importlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "ui_capture.py"
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "ui_surface.html"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ui_capture_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


ui_capture = _load()


def _playwright_chromium_available() -> bool:
    """True only when Playwright imports AND its Chromium is downloaded."""
    if importlib.util.find_spec("playwright") is None:
        return False
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            return Path(playwright.chromium.executable_path).exists()
    except Exception:
        return False


LIVE_CAPTURE_AVAILABLE = _playwright_chromium_available()


class UiCaptureCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"
        self.root.mkdir()

    def run_cli(self, *args: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        env = dict(os.environ)
        env.pop(ui_capture.ENV_FORCE_ABSENT, None)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            text=True,
            check=False,
            env=env,
            cwd=str(REPO_ROOT),
        )


class TestAbsentBrowserRefusal(UiCaptureCase):
    """(a) Absent-browser path: exit 2 + INCONCLUSIVE record, never a pass."""

    def test_env_forced_absence_exit_2_inconclusive_record(self) -> None:
        proc = self.run_cli(
            "--repo",
            str(self.root),
            "--tool",
            "ui-contract",
            "--run-id",
            "absent-env",
            "--surface",
            f"default={FIXTURE}",
            extra_env={ui_capture.ENV_FORCE_ABSENT: "1"},
        )
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        record = json.loads(proc.stdout)
        self.assertEqual(record["status"], "INCONCLUSIVE")
        self.assertEqual(record["run_dir"], ".gsd/ui-contract/runs/absent-env")
        surface = record["surfaces"][0]
        self.assertEqual(surface["status"], "INCONCLUSIVE")
        self.assertIsNone(surface["screenshot"])
        self.assertIn("forced absent", surface["reason"])
        on_disk = (self.root / ".gsd/ui-contract/runs/absent-env/record.json").read_text(encoding="utf-8")
        self.assertEqual(json.loads(on_disk), record)
        self.assertNotIn('"CAPTURED"', proc.stdout)
        self.assertNotIn("pass", proc.stdout.lower())

    def test_flag_forced_absence_exit_2_inconclusive_record(self) -> None:
        proc = self.run_cli(
            "--repo",
            str(self.root),
            "--tool",
            "ui-review-loop",
            "--run-id",
            "absent-flag",
            "--force-absent",
            "--surface",
            f"default={FIXTURE}#default-state",
            "--surface",
            f"empty={FIXTURE}#empty-state",
        )
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        record = json.loads(proc.stdout)
        self.assertEqual(record["status"], "INCONCLUSIVE")
        self.assertEqual([s["name"] for s in record["surfaces"]], ["default", "empty"])
        for surface in record["surfaces"]:
            self.assertEqual(surface["status"], "INCONCLUSIVE")
            self.assertIsNone(surface["screenshot"])
            self.assertIsNone(surface["accessibility_snapshot"])
            self.assertTrue(surface["reason"])
        self.assertNotIn("pass", proc.stdout.lower())

    def test_module_capture_surfaces_forced_absence(self) -> None:
        record, code = ui_capture.capture_surfaces(
            self.root,
            "ui-contract",
            [("default", str(FIXTURE))],
            run_id="absent-module",
            force_absent=True,
        )
        self.assertEqual(code, 2)
        self.assertEqual(record["status"], "INCONCLUSIVE")
        self.assertIsNone(record["surfaces"][0]["screenshot"])

    def test_self_test_passes_with_no_browser(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotIn("FAIL", proc.stdout)


class TestPathTraversal(UiCaptureCase):
    def test_tool_and_run_id_cannot_leave_the_gsd_tree(self) -> None:
        outside = Path(self._tmp.name) / "outside"
        for tool, run_id in (
            ("../../outside", "r"),
            (str(outside), "r"),
            ("ui", "../../../../outside"),
            ("ui", str(outside)),
            ("ui", ".."),
        ):
            with self.subTest(tool=tool, run_id=run_id):
                proc = self.run_cli(
                    "--repo",
                    str(self.root),
                    "--tool",
                    tool,
                    "--run-id",
                    run_id,
                    "--force-absent",
                    "--surface",
                    f"default={FIXTURE}",
                )
                self.assertEqual(proc.returncode, ui_capture.EXIT_USAGE, proc.stdout + proc.stderr)
                with self.assertRaises(ValueError):
                    ui_capture.capture_surfaces(
                        self.root, tool, [("default", str(FIXTURE))], run_id=run_id, force_absent=True
                    )
        for name in ("../../../../outside", str(outside), "a\n"):
            with self.subTest(surface=name), self.assertRaises(ValueError):
                ui_capture.capture_surfaces(self.root, "ui", [(name, str(FIXTURE))], force_absent=True)
        self.assertFalse(outside.exists())
        self.assertFalse((self.root / ".gsd").exists())


class TestPillarRecordBuilder(UiCaptureCase):
    """(b) A pillar grade without a capture pointer is normalised away."""

    def test_grade_without_capture_normalised_to_inconclusive(self) -> None:
        review = ui_capture.build_review_record("r1", {"Visuals": {"grade": 3}})
        visuals = {p["pillar"]: p for p in review["pillars"]}["Visuals"]
        self.assertEqual(visuals["status"], "INCONCLUSIVE")
        self.assertIsNone(visuals["grade"])
        self.assertIsNone(visuals["capture"])
        self.assertIn("capture pointer", visuals["reason"])

    def test_grade_with_capture_pointer_retained(self) -> None:
        pointer = ".gsd/ui-review-loop/runs/r1/default/screenshot.png"
        review = ui_capture.build_review_record(
            "r1",
            {
                "Color": {
                    "grade": 2,
                    "capture": pointer,
                    "contract_line": "UI-SPEC: one accent only",
                }
            },
        )
        color = {p["pillar"]: p for p in review["pillars"]}["Color"]
        self.assertEqual(color["status"], "GRADED")
        self.assertEqual(color["grade"], 2)
        self.assertEqual(color["capture"], pointer)
        self.assertEqual(color["contract_line"], "UI-SPEC: one accent only")

    def test_all_six_pillars_present_and_unsupplied_inconclusive(self) -> None:
        review = ui_capture.build_review_record("r1", {})
        self.assertEqual([p["pillar"] for p in review["pillars"]], list(ui_capture.PILLARS))
        self.assertEqual(len(ui_capture.PILLARS), 6)
        for pillar in review["pillars"]:
            self.assertEqual(pillar["status"], "INCONCLUSIVE")
            self.assertIsNone(pillar["grade"])
            self.assertTrue(pillar["reason"])
        self.assertEqual(review["summary"], {"graded": 0, "inconclusive": 6})

    def test_invalid_grades_normalised_to_inconclusive(self) -> None:
        review = ui_capture.build_review_record(
            "r1",
            {
                "Spacing": {"grade": 9, "capture": "x.png"},
                "Typography": {"grade": "high", "capture": "y.png"},
                "Copywriting": {"grade": True, "capture": "z.png"},
            },
        )
        by_name = {p["pillar"]: p for p in review["pillars"]}
        for name in ("Spacing", "Typography", "Copywriting"):
            self.assertEqual(by_name[name]["status"], "INCONCLUSIVE", name)
            self.assertIsNone(by_name[name]["grade"], name)

    def test_unknown_pillar_carried_as_inconclusive_not_graded(self) -> None:
        review = ui_capture.build_review_record("r1", {"Motion": {"grade": 4, "capture": "m.png"}})
        motion = {p["pillar"]: p for p in review["pillars"]}["Motion"]
        self.assertEqual(motion["status"], "INCONCLUSIVE")
        self.assertIn("unknown pillar", motion["reason"])


class TestSurfaceAndTargetUnits(UiCaptureCase):
    def test_parse_surface_rejects_malformed_specs(self) -> None:
        for bad in ("no-equals", "=target", "../escape=target", "ok=", "a/b=t"):
            with self.assertRaises(ValueError, msg=bad):
                ui_capture.parse_surface(bad)

    def test_missing_local_target_is_named(self) -> None:
        _url, missing = ui_capture.target_to_url("nope.html", self.root)
        self.assertTrue(missing.startswith("local target not found"))


@unittest.skipUnless(
    LIVE_CAPTURE_AVAILABLE,
    "Playwright Chromium not importable/downloaded on this host; live capture is host-proved, CI-skipped-by-design",
)
class TestLiveFixtureCapture(UiCaptureCase):
    """(c) Live capture of the fixture: one bundle per named surface."""

    def test_live_capture_files_screenshot_snapshot_and_log(self) -> None:
        proc = self.run_cli(
            "--repo",
            str(self.root),
            "--tool",
            "ui-review-loop",
            "--run-id",
            "live-1",
            "--surface",
            f"default={FIXTURE}",
            "--surface",
            f"empty={FIXTURE}#empty-state",
            "--surface",
            f"error={FIXTURE}#error-state",
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        record = json.loads(proc.stdout)
        self.assertEqual(record["status"], "CAPTURED")
        self.assertEqual(
            [s["name"] for s in record["surfaces"]],
            ["default", "empty", "error"],
        )
        run_dir = self.root / ".gsd/ui-review-loop/runs/live-1"
        for surface in record["surfaces"]:
            self.assertEqual(surface["status"], "CAPTURED", surface)
            screenshot = run_dir / surface["screenshot"]
            self.assertTrue(screenshot.is_file(), screenshot)
            self.assertGreater(screenshot.stat().st_size, 0)
            self.assertEqual(
                screenshot.read_bytes()[:8],
                b"\x89PNG\r\n\x1a\n",
                "screenshot is a real PNG",
            )
            snapshot = run_dir / surface["accessibility_snapshot"]
            self.assertTrue(snapshot.is_file(), snapshot)
            self.assertGreater(snapshot.stat().st_size, 0)
            log = run_dir / surface["console_network_log"]
            self.assertTrue(log.is_file(), log)
            self.assertIsInstance(json.loads(log.read_text(encoding="utf-8")), list)
        # The accessibility evidence carries the fixture's labelled control
        # by its accessible name, and the DOM control summary agrees.
        default = record["surfaces"][0]
        snapshot_text = (run_dir / default["accessibility_snapshot"]).read_text(encoding="utf-8")
        self.assertIn("Save draft", snapshot_text)
        self.assertIn("Full name", snapshot_text)
        labels = {c["label"] for c in default["controls"]}
        self.assertIn("Save draft", labels)


class TestFixturePage(unittest.TestCase):
    def test_fixture_exercises_default_empty_error_and_labelled_control(self) -> None:
        html = FIXTURE.read_text(encoding="utf-8")
        for marker in (
            'id="default-state"',
            'id="empty-state"',
            'id="error-state"',
            'id="labelled-control"',
            'aria-label="Save draft"',
            'for="name-input"',
        ):
            self.assertIn(marker, html)


if __name__ == "__main__":
    unittest.main()
