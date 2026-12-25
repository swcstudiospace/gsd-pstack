"""Stdlib unittest suite for omp-plugin/scripts/review_gate.py.

Subprocess pattern (mirrors tests/test_progress_report.py): every test
runs the script via ``[sys.executable, script, ...]`` against tempfile
fixtures, pinning exact exit codes (0/1/2/3) and key JSON fields.  The
live leg uses a fake ``gh`` shim on a private PATH; nothing touches the
network or writes outside temp dirs.
Run: python3 -m unittest tests.test_review_gate
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Sequence
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "review_gate.py"

IDS = [
    "tests_all_selector_states",
    "override_and_unknown",
    "fixture_dry_runs",
    "workbook_cases",
    "golden_parity",
    "security_tests",
    "tornado_tests",
    "ci_green_on_head_sha",
    "no_open_review_or_hitl",
    "limitations_listed",
]
SHA = "a" * 40
OTHER_SHA = "b" * 40
GH_TOKEN = "ghp_" + "Z9" * 12


def checklist(
    skip: tuple[str, ...] = (),
    unticked: tuple[str, ...] = (),
    literal: Sequence[str] = (),
) -> str:
    lines = ["## Review evidence", ""]
    for item in IDS:
        if item in skip:
            continue
        box = "[ ]" if item in unticked else "[x]"
        label = item if item in literal else f"`{item}`"
        lines.append(f"- {box} {label} - evidence text")
    return "\n".join(lines) + "\n"


class ReviewGateCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def write(self, name: str, text: str) -> str:
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def run_gate(
        self, *args: str, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        run_env = dict(os.environ)
        if env:
            run_env.update(env)
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, text=True, env=run_env,
        )

    def run_json(
        self, *args: str, env: dict[str, str] | None = None
    ) -> tuple[subprocess.CompletedProcess[str], Any]:
        proc = self.run_gate(*args, env=env)
        return proc, json.loads(proc.stdout)

    def checks(self, entries: list[dict[str, str]]) -> str:
        return self.write("checks.json", json.dumps(entries))


class TestOfflineChecklist(ReviewGateCase):
    def test_full_checklist_scores_5(self) -> None:
        body = self.write("body.md", checklist())
        proc, out = self.run_json("--body", body)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(out["score"], 5)
        self.assertEqual(out["missing"], [])
        self.assertEqual(out["unchecked"], [])
        self.assertIsNone(out["head_sha_ok"])

    def test_literal_label_form_is_recognised(self) -> None:
        body = self.write("body.md", checklist(literal=IDS))
        proc, out = self.run_json("--body", body)
        self.assertEqual((proc.returncode, out["score"]), (0, 5))

    def test_one_missing_item_blocks_5(self) -> None:
        body = self.write("body.md", checklist(skip=("golden_parity",)))
        proc, out = self.run_json("--body", body)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(out["missing"], ["golden_parity"])
        self.assertEqual(out["score"], 4)

    def test_unchecked_item_is_reported_and_blocks_5(self) -> None:
        body = self.write("body.md", checklist(unticked=("security_tests",)))
        proc, out = self.run_json("--body", body)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(out["unchecked"], ["security_tests"])
        self.assertEqual(out["missing"], [])
        self.assertLess(out["score"], 5)

    def test_score_is_floor_of_checked_fraction(self) -> None:
        body = self.write("body.md", "- [x] `workbook_cases`\n- [x] `golden_parity`\n"
                          "- [x] `security_tests`\n- [x] `tornado_tests`\n")
        proc, out = self.run_json("--body", body)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(out["score"], 2)
        self.assertEqual(len(out["missing"]), 6)

    def test_summary_can_supply_missing_items(self) -> None:
        body = self.write("body.md", checklist(skip=("limitations_listed",)))
        summary = self.write("SUMMARY.md", "- [x] `limitations_listed`\n")
        proc, out = self.run_json("--body", body, "--summary", summary)
        self.assertEqual((proc.returncode, out["score"]), (0, 5))

    def test_unchecked_in_one_source_wins_over_checked_in_other(self) -> None:
        body = self.write("body.md", checklist())
        summary = self.write("SUMMARY.md", "- [ ] `tornado_tests`\n")
        proc, out = self.run_json("--body", body, "--summary", summary)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(out["unchecked"], ["tornado_tests"])

    def test_non_checkbox_mentions_do_not_count(self) -> None:
        body = self.write("body.md", "\n".join(f"`{i}` done" for i in IDS))
        proc, out = self.run_json("--body", body)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(out["score"], 0)
        self.assertEqual(out["missing"], IDS)


class TestChecksJson(ReviewGateCase):
    def green(self, **over: str) -> dict[str, str]:
        entry = {"name": "ci", "conclusion": "success", "headSha": SHA}
        entry.update(over)
        return entry

    def test_all_success_on_one_sha_scores_5(self) -> None:
        body = self.write("body.md", checklist())
        checks = self.checks([self.green(), self.green(name="lint", status="success")])
        proc, out = self.run_json("--body", body, "--checks-json", checks)
        self.assertEqual((proc.returncode, out["score"]), (0, 5))
        self.assertIs(out["head_sha_ok"], True)
        self.assertIs(out["checks_green"], True)

    def test_skipped_required_check_is_not_green(self) -> None:
        body = self.write("body.md", checklist())
        checks = self.checks([self.green(), self.green(name="e2e", conclusion="skipped")])
        proc, out = self.run_json("--body", body, "--checks-json", checks)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(out["score"], 4)
        self.assertIs(out["checks_green"], False)

    def test_neutral_and_pending_are_not_green(self) -> None:
        body = self.write("body.md", checklist())
        for state in ("neutral", "pending", "in_progress", "failure"):
            with self.subTest(state=state):
                checks = self.checks([self.green(conclusion=state)])
                proc, out = self.run_json("--body", body, "--checks-json", checks)
                self.assertEqual(proc.returncode, 1)
                self.assertLess(out["score"], 5)

    def test_mixed_head_shas_are_not_green(self) -> None:
        body = self.write("body.md", checklist())
        checks = self.checks([self.green(), self.green(name="lint", headSha=OTHER_SHA)])
        proc, out = self.run_json("--body", body, "--checks-json", checks)
        self.assertEqual(proc.returncode, 1)
        self.assertIs(out["head_sha_ok"], False)
        self.assertEqual(out["score"], 4)

    def test_missing_head_sha_is_not_green(self) -> None:
        body = self.write("body.md", checklist())
        entry = {"name": "ci", "conclusion": "success"}
        proc, out = self.run_json("--body", body, "--checks-json", self.checks([entry]))
        self.assertEqual(proc.returncode, 1)
        self.assertIs(out["head_sha_ok"], False)

    def test_empty_checks_array_is_not_green(self) -> None:
        body = self.write("body.md", checklist())
        proc, out = self.run_json("--body", body, "--checks-json", self.checks([]))
        self.assertEqual(proc.returncode, 1)
        self.assertIs(out["checks_green"], False)

    def test_required_filter_ignores_other_checks_but_needs_presence(self) -> None:
        body = self.write("body.md", checklist())
        checks = self.checks([self.green(), self.green(name="docs", conclusion="skipped")])
        proc, out = self.run_json("--body", body, "--checks-json", checks,
                                  "--required", "ci")
        self.assertEqual((proc.returncode, out["score"]), (0, 5))
        proc, out = self.run_json("--body", body, "--checks-json", checks,
                                  "--required", "nope")
        self.assertEqual(proc.returncode, 1)

    def test_green_checks_do_not_rescue_incomplete_checklist(self) -> None:
        body = self.write("body.md", checklist(skip=("tornado_tests",)))
        proc, out = self.run_json("--body", body, "--checks-json",
                                  self.checks([self.green()]))
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(out["score"], 4)

    def test_malformed_checks_json_is_usage_error(self) -> None:
        body = self.write("body.md", checklist())
        for text in ("{not json", '{"a": 1}', '[1, 2]', '[{"conclusion": "success"}]'):
            with self.subTest(text=text):
                proc = self.run_gate("--body", body,
                                     "--checks-json", self.write("bad.json", text))
                self.assertEqual(proc.returncode, 2)
                self.assertEqual(proc.stdout, "")
                self.assertIn("error", proc.stderr)


class TestRedaction(ReviewGateCase):
    def test_secret_in_body_never_reaches_output(self) -> None:
        text = (checklist() + f"\ntoken {GH_TOKEN}\nAuthorization: Bearer abcdef123456789\n"
                "github_pat_" + "Q" * 30 + "\n")
        body = self.write("body.md", text)
        proc, out = self.run_json("--body", body)
        self.assertEqual(proc.returncode, 0)
        for leaked in (GH_TOKEN, "abcdef123456789", "github_pat_" + "Q" * 30):
            self.assertNotIn(leaked, proc.stdout)
            self.assertNotIn(leaked, proc.stderr)
        self.assertTrue(any("secret" in w for w in out["warnings"]))


class TestGhDecoding(ReviewGateCase):
    def test_non_utf8_gh_output_degrades_instead_of_crashing(self) -> None:
        shim = self.tmp / "gh"
        shim.write_text("#!/bin/sh\nprintf '\\377\\376'\n", encoding="utf-8")
        shim.chmod(0o755)
        body = self.write("body.md", checklist())
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--body", body, "--live-pr", "1",
             "--repo", "o/r"],
            capture_output=True, text=True, check=False,
            env={**os.environ, "PATH": str(self.tmp)},
        )
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertTrue(json.loads(proc.stdout)["degraded"])


class TestUsage(ReviewGateCase):
    def test_missing_body_is_usage_error(self) -> None:
        self.assertEqual(self.run_gate().returncode, 2)

    def test_unreadable_body_is_usage_error(self) -> None:
        proc = self.run_gate("--body", str(self.tmp / "absent.md"))
        self.assertEqual(proc.returncode, 2)

    def test_live_pr_requires_valid_repo(self) -> None:
        body = self.write("body.md", checklist())
        self.assertEqual(self.run_gate("--body", body, "--live-pr", "7").returncode, 2)
        self.assertEqual(self.run_gate("--body", body, "--live-pr", "7",
                                       "--repo", "../etc").returncode, 2)
        self.assertEqual(self.run_gate("--body", body, "--live-pr", "x",
                                       "--repo", "o/r").returncode, 2)
        self.assertEqual(self.run_gate("--body", body, "--repo", "o/r").returncode, 2)


class TestLiveLeg(ReviewGateCase):
    def shim_dir(
        self, view_out: str, checks_out: str, exit_code: int = 0
    ) -> tuple[Path, Path]:
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir(exist_ok=True)
        log = self.tmp / "gh.log"
        script = (
            "#!/bin/sh\n"
            f'printf "%s\\n" "$*" >> "{log}"\n'
            f"if [ {exit_code} -ne 0 ]; then echo 'auth required {GH_TOKEN}' >&2; "
            f"exit {exit_code}; fi\n"
            'case "$2" in\n'
            f"  view) printf '%s' '{view_out}' ;;\n"
            f"  checks) printf '%s' '{checks_out}' ;;\n"
            "esac\n"
        )
        shim = bin_dir / "gh"
        shim.write_text(script, encoding="utf-8")
        shim.chmod(0o755)
        return bin_dir, log

    def env_with(self, bin_dir: Path) -> dict[str, str]:
        return {"PATH": f"{bin_dir}{os.pathsep}/usr/bin{os.pathsep}/bin"}

    def test_live_green_on_head_scores_5(self) -> None:
        body = self.write("body.md", checklist())
        bin_dir, log = self.shim_dir(
            json.dumps({"headRefOid": SHA}),
            json.dumps([{"name": "ci", "state": "SUCCESS"}]),
        )
        proc, out = self.run_json("--body", body, "--live-pr", "12",
                                  "--repo", "o/r", env=self.env_with(bin_dir))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(out["score"], 5)
        self.assertIs(out["head_sha_ok"], True)
        self.assertFalse(out["degraded"])
        calls = log.read_text().splitlines()
        self.assertTrue(any(c.startswith("pr view 12") for c in calls))
        self.assertTrue(any(c.startswith("pr checks 12") for c in calls))

    def test_live_pending_check_is_not_green(self) -> None:
        body = self.write("body.md", checklist())
        bin_dir, _ = self.shim_dir(
            json.dumps({"headRefOid": SHA}),
            json.dumps([{"name": "ci", "state": "SUCCESS"},
                        {"name": "e2e", "state": "PENDING"}]),
        )
        proc, out = self.run_json("--body", body, "--live-pr", "12",
                                  "--repo", "o/r", env=self.env_with(bin_dir))
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(out["score"], 4)

    def test_checks_json_sha_must_match_live_head(self) -> None:
        body = self.write("body.md", checklist())
        bin_dir, _ = self.shim_dir(
            json.dumps({"headRefOid": OTHER_SHA}),
            json.dumps([{"name": "ci", "state": "SUCCESS"}]),
        )
        checks = self.checks([{"name": "ci", "conclusion": "success", "headSha": SHA}])
        proc, out = self.run_json("--body", body, "--checks-json", checks,
                                  "--live-pr", "12", "--repo", "o/r",
                                  env=self.env_with(bin_dir))
        self.assertEqual(proc.returncode, 1)
        self.assertIs(out["head_sha_ok"], False)

    def test_unauthenticated_gh_degrades_to_offline_exit_3(self) -> None:
        body = self.write("body.md", checklist())
        bin_dir, _ = self.shim_dir("", "", exit_code=4)
        proc, out = self.run_json("--body", body, "--live-pr", "12",
                                  "--repo", "o/r", env=self.env_with(bin_dir))
        self.assertEqual(proc.returncode, 3)
        self.assertTrue(out["degraded"])
        self.assertEqual(out["score"], 5)  # offline checklist result still emitted
        self.assertTrue(any("live PR leg" in w for w in out["warnings"]))
        self.assertNotIn(GH_TOKEN, proc.stdout + proc.stderr)

    def test_garbage_gh_output_degrades(self) -> None:
        body = self.write("body.md", checklist())
        bin_dir, _ = self.shim_dir("not json", "not json")
        proc, out = self.run_json("--body", body, "--live-pr", "12",
                                  "--repo", "o/r", env=self.env_with(bin_dir))
        self.assertEqual(proc.returncode, 3)
        self.assertTrue(out["degraded"])

    def test_gh_absent_degrades_to_offline_exit_3(self) -> None:
        body = self.write("body.md", checklist(skip=("golden_parity",)))
        empty = self.tmp / "empty-bin"
        empty.mkdir()
        proc, out = self.run_json("--body", body, "--live-pr", "12",
                                  "--repo", "o/r", env={"PATH": str(empty)})
        self.assertEqual(proc.returncode, 3)
        self.assertTrue(out["degraded"])
        self.assertEqual(out["missing"], ["golden_parity"])
        self.assertTrue(any("gh is not installed" in w for w in out["warnings"]))

    def test_gh_is_not_invoked_without_live_pr(self) -> None:
        body = self.write("body.md", checklist())
        bin_dir, log = self.shim_dir("{}", "[]")
        proc, _ = self.run_json("--body", body, env=self.env_with(bin_dir))
        self.assertEqual(proc.returncode, 0)
        self.assertFalse(log.exists())


class TestSelfTest(ReviewGateCase):
    def test_self_test_exits_0(self) -> None:
        proc = self.run_gate("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)


if __name__ == "__main__":
    unittest.main()
