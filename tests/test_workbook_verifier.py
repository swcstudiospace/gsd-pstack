"""Stdlib unittest suite for omp-plugin/scripts/workbook_verifier.py.

Covers registry discovery (including the real shipped registry),
workbook path resolution, check execution through the real verdict
gate, completion gating, and the discover CLI. The verifier returns
record copies in memory only: nothing here writes run records.
"""

import contextlib
import hashlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "workbook_verifier.py"
REGISTRY = REPO_ROOT / "omp-plugin" / "registry" / "tools.json"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("workbook_verifier_under_test", SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load workbook_verifier from {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["workbook_verifier_under_test"] = module
    spec.loader.exec_module(module)
    return module


workbook_verifier = _load()
WorkbookError = workbook_verifier.WorkbookError
# Re-exported from verdict_gate by the verifier: identical class object,
# so refusals through the verifier are catchable as this type.
VerdictError = workbook_verifier.VerdictError


class WorkbookVerifierCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.evidence_bytes = b"evidence v1\n"
        self.evidence = self.base / "evidence.txt"
        self.evidence.write_bytes(self.evidence_bytes)
        self.entry = {"name": "demo-entry", "workbooks": ["wb-demo", "wb-extra"]}
        self.record = {
            "run_id": "run-1",
            "tool": "demo-entry",
            "state": "running",
            "verdicts": [],
        }

    def write_registry(self, entries: list[dict[str, Any]]) -> Path:
        path = self.base / "tools.json"
        path.write_text(
            json.dumps({"version": 1, "tools": entries}), encoding="utf-8"
        )
        return path

    def run_main(self, args: list[str]) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = workbook_verifier.main(args)
        return code, out.getvalue()


class TestDiscoverWorkbooks(WorkbookVerifierCase):
    def test_from_entry_dict_returns_workbooks_copy(self) -> None:
        found = workbook_verifier.discover_workbooks(self.entry)
        self.assertEqual(found, ["wb-demo", "wb-extra"])
        found.append("wb-mutated")
        self.assertEqual(self.entry["workbooks"], ["wb-demo", "wb-extra"])

    def test_from_registry_file_by_name(self) -> None:
        registry = self.write_registry([self.entry])
        found = workbook_verifier.discover_workbooks("demo-entry", registry)
        self.assertEqual(found, ["wb-demo", "wb-extra"])

    def test_unknown_entry_name_refused(self) -> None:
        registry = self.write_registry([self.entry])
        with self.assertRaises(WorkbookError) as ctx:
            workbook_verifier.discover_workbooks("no-such-entry", registry)
        self.assertIn("no-such-entry", str(ctx.exception))

    def test_missing_registry_file_refused(self) -> None:
        with self.assertRaises(WorkbookError):
            workbook_verifier.discover_workbooks("demo-entry", self.base / "absent.json")

    def test_empty_or_missing_workbooks_refused(self) -> None:
        for bad_entry in (
            {"name": "x", "workbooks": []},
            {"name": "x"},
            {"name": "x", "workbooks": "wb-demo"},
            {"name": "x", "workbooks": [""]},
            {"name": "x", "workbooks": ["wb-demo", 7]},
        ):
            with self.assertRaises(WorkbookError):
                workbook_verifier.discover_workbooks(bad_entry)

    def test_non_entry_input_refused(self) -> None:
        for bad in (None, 7, ["demo-entry"]):
            with self.assertRaises(WorkbookError):
                workbook_verifier.discover_workbooks(bad)

    def test_watch_pr_sole_leg_is_babysit_and_ci_ship_leg_is_shipping_only(self) -> None:
        # AC-WB-4 leg pin: watch-pr's sole leg is the babysit playbook
        # (it never merges); ci-ship's legs were trimmed to shipping.md
        # only. Both legs resolve to shipped files.
        babysit = "plugins/pstack/skills/poteto-mode/playbooks/babysit.md"
        shipping = "plugins/pstack/skills/poteto-mode/playbooks/shipping.md"
        self.assertEqual(
            workbook_verifier.discover_workbooks("watch-pr", REGISTRY),
            [babysit],
        )
        self.assertEqual(
            workbook_verifier.discover_workbooks("ci-ship", REGISTRY),
            [shipping],
        )
        for workbook in (babysit, shipping):
            resolved = workbook_verifier.resolve_workbook_path(workbook, REPO_ROOT)
            self.assertTrue(resolved.is_file(), f"{workbook} -> {resolved}")

    def test_p31_eight_tools_sole_legs_are_their_playbooks(self) -> None:
        # AC-WB-2/3 (P31 U2.D): each of the eight new workbook tools
        # declares exactly one playbook leg, and leg discovery
        # returns precisely that playbook (no artefacts, no ww_task).
        data = json.loads(REGISTRY.read_text(encoding="utf-8"))
        by_name = {tool["name"]: tool for tool in data["tools"]}
        for name in (
            "perf-issue", "refactor", "investigate", "visual-parity",
            "trace-forensics", "runtime-forensics", "design-eval",
            "author-skill",
        ):
            with self.subTest(tool=name):
                playbooks = by_name[name]["verification"]["playbooks"]
                self.assertEqual(len(playbooks), 1)
                self.assertEqual(
                    workbook_verifier.discover_workbooks(name, REGISTRY),
                    playbooks,
                )

    def test_lifecycle_legs_are_suite_route_artefact_with_no_playbooks(self) -> None:
        # Parent ruling (P31 U2.D leg fix): lifecycle keeps
        # playbooks=[] and gains tests/test_suite_route.py as its
        # sole artefact leg -- the router tests are its evidence.
        data = json.loads(REGISTRY.read_text(encoding="utf-8"))
        by_name = {tool["name"]: tool for tool in data["tools"]}
        entry = by_name["lifecycle"]
        self.assertEqual(entry["verification"]["playbooks"], [])
        self.assertIn(
            "tests/test_suite_route.py",
            entry["verification"]["artefacts"],
        )
        self.assertEqual(
            workbook_verifier.discover_workbooks("lifecycle", REGISTRY),
            ["tests/test_suite_route.py"],
        )
        resolved = workbook_verifier.resolve_workbook_path(
            "tests/test_suite_route.py", REPO_ROOT)
        self.assertTrue(
            resolved.is_file(), f"tests/test_suite_route.py -> {resolved}")

    def test_feature_and_session_pickup_legs_have_sole_holders(self) -> None:
        # feature.md is an execute-wave leg across the whole
        # registry (no other entry may claim it); session-pickup.md
        # is resume-pickup's sole playbook leg and no other entry
        # may claim it.
        data = json.loads(REGISTRY.read_text(encoding="utf-8"))
        by_name = {tool["name"]: tool for tool in data["tools"]}
        feature_holders = []
        session_holders = []
        for tool in data["tools"]:
            try:
                legs = workbook_verifier.discover_workbooks(tool)
            except WorkbookError:
                continue
            stripped = [leg.split("#", 1)[0] for leg in legs]
            if any(leg.endswith("/feature.md") for leg in stripped):
                feature_holders.append(tool["name"])
            if any(leg.endswith("/session-pickup.md") for leg in stripped):
                session_holders.append(tool["name"])
        self.assertEqual(feature_holders, ["execute-wave"])
        self.assertEqual(session_holders, ["resume-pickup"])
        self.assertEqual(
            by_name["resume-pickup"]["verification"]["playbooks"],
            ["plugins/pstack/skills/poteto-mode/playbooks/session-pickup.md"],
        )

    def test_real_registry_entry_discovers_and_resolves_or_names_gap(self) -> None:
        data = json.loads(REGISTRY.read_text(encoding="utf-8"))
        by_name = {
            tool["name"]: tool
            for tool in data["tools"]
            if isinstance(tool, dict) and isinstance(tool.get("name"), str)
        }
        self.assertIn("ralph-exec", by_name)
        workbooks = workbook_verifier.discover_workbooks("ralph-exec", REGISTRY)
        self.assertEqual(
            workbooks, workbook_verifier.discover_workbooks(by_name["ralph-exec"])
        )
        self.assertTrue(workbooks)
        # Every real workbook either resolves under the repo root or the
        # error names the missing path (coverage gap surfaced, not hidden).
        for workbook in workbooks:
            try:
                resolved = workbook_verifier.resolve_workbook_path(workbook, REPO_ROOT)
            except WorkbookError as exc:
                self.assertIn(workbook.split("#", 1)[0], str(exc))
            else:
                self.assertTrue(resolved.exists(), f"{workbook} -> {resolved}")
        # The first declared leg for ralph-exec resolves to a real file.
        anchor = workbook_verifier.resolve_workbook_path(workbooks[0], REPO_ROOT)
        self.assertTrue(anchor.is_file())
        # At least one shipped entry has every workbook present.
        fully_resolving = []
        for name, tool in by_name.items():
            try:
                entry_workbooks = workbook_verifier.discover_workbooks(tool)
            except WorkbookError:
                continue
            if not entry_workbooks:
                continue
            try:
                for workbook in entry_workbooks:
                    workbook_verifier.resolve_workbook_path(workbook, REPO_ROOT)
            except WorkbookError:
                continue
            fully_resolving.append(name)
        self.assertTrue(
            fully_resolving,
            "no shipped registry entry has all workbooks present",
        )


class TestResolveWorkbookPath(WorkbookVerifierCase):
    def test_relative_file_resolves_under_repo_root(self) -> None:
        target = self.base / "wb-demo.md"
        target.write_text("# demo\n", encoding="utf-8")
        resolved = workbook_verifier.resolve_workbook_path("wb-demo.md", self.base)
        self.assertEqual(resolved, target)

    def test_fragment_is_stripped_before_resolution(self) -> None:
        target = self.base / "docs" / "suite.md"
        target.parent.mkdir()
        target.write_text("# suite\n", encoding="utf-8")
        resolved = workbook_verifier.resolve_workbook_path("docs/suite.md#demo", self.base)
        self.assertEqual(resolved, target)

    def test_directory_workbook_resolves(self) -> None:
        directory = self.base / "wb-dir"
        directory.mkdir()
        resolved = workbook_verifier.resolve_workbook_path("wb-dir", self.base)
        self.assertEqual(resolved, directory)

    def test_absolute_path_resolves_as_is(self) -> None:
        target = self.base / "wb-abs.md"
        target.write_text("# abs\n", encoding="utf-8")
        resolved = workbook_verifier.resolve_workbook_path(str(target), self.base / "elsewhere")
        self.assertEqual(resolved, target)

    def test_missing_path_names_the_missing_path(self) -> None:
        with self.assertRaises(WorkbookError) as ctx:
            workbook_verifier.resolve_workbook_path("wb-absent.md#demo", self.base)
        message = str(ctx.exception)
        self.assertIn("wb-absent.md", message)
        self.assertIn(str(self.base / "wb-absent.md"), message)

    def test_invalid_workbook_ids_refused(self) -> None:
        for bad in ("", "   ", "#anchor-only", None, 7):
            with self.assertRaises(WorkbookError):
                workbook_verifier.resolve_workbook_path(bad, self.base)


class TestRunWorkbookChecks(WorkbookVerifierCase):
    def test_all_pass_produces_pass_verdict_with_gate_digest(self) -> None:
        verdict = workbook_verifier.run_workbook_checks(
            "wb-demo",
            self.evidence,
            [("check-a", lambda: True), ("check-b", lambda: True)],
        )
        self.assertEqual(verdict["workbook_id"], "wb-demo")
        self.assertEqual(verdict["status"], "pass")
        self.assertEqual(verdict["checks"], ["check-a", "check-b"])
        self.assertEqual(
            verdict["evidence_digest"],
            hashlib.sha256(self.evidence_bytes).hexdigest(),
        )

    def test_failing_check_fails_verdict_and_all_checks_still_run(self) -> None:
        ran = []

        def make(name: str, outcome: bool) -> Callable[[], bool]:
            def check() -> bool:
                ran.append(name)
                return outcome

            return check

        verdict = workbook_verifier.run_workbook_checks(
            "wb-demo",
            self.evidence,
            [
                ("first-fails", make("first-fails", False)),
                ("second-passes", make("second-passes", True)),
                ("third-fails", make("third-fails", False)),
            ],
        )
        self.assertEqual(verdict["status"], "fail")
        self.assertEqual(
            verdict["checks"], ["first-fails", "second-passes", "third-fails"]
        )
        self.assertEqual(ran, ["first-fails", "second-passes", "third-fails"])

    def test_crashing_check_counts_as_failure_and_run_continues(self) -> None:
        ran = []

        def crashing() -> bool:
            ran.append("crashing")
            raise RuntimeError("boom")

        def passing() -> bool:
            ran.append("passing")
            return True

        verdict = workbook_verifier.run_workbook_checks(
            "wb-demo", self.evidence, [("crashing", crashing), ("passing", passing)]
        )
        self.assertEqual(verdict["status"], "fail")
        self.assertEqual(ran, ["crashing", "passing"])

    def test_missing_evidence_errors_before_checks_run(self) -> None:
        ran: list[str] = []

        def probe() -> bool:
            ran.append("probe")
            return True

        with self.assertRaises(WorkbookError) as ctx:
            workbook_verifier.run_workbook_checks(
                "wb-demo",
                self.base / "absent-evidence.txt",
                [("probe", probe)],
            )
        self.assertIn("absent-evidence.txt", str(ctx.exception))
        self.assertEqual(ran, [])

    def test_empty_checks_refused(self) -> None:
        with self.assertRaises(WorkbookError) as ctx:
            workbook_verifier.run_workbook_checks("wb-demo", self.evidence, [])
        self.assertIn("checks", str(ctx.exception))

    def test_malformed_checks_refused(self) -> None:
        bad_check_lists = [
            "not-a-list",
            ["just-a-name"],
            [("name-only",)],
            [("", lambda: True)],
            [("   ", lambda: True)],
            [("not-callable", True)],
            [(7, lambda: True)],
        ]
        for bad in bad_check_lists:
            with self.assertRaises(WorkbookError):
                workbook_verifier.run_workbook_checks("wb-demo", self.evidence, bad)

    def test_blank_workbook_id_refused(self) -> None:
        for bad in ("", "   ", None):
            with self.assertRaises(WorkbookError):
                workbook_verifier.run_workbook_checks(
                    bad, self.evidence, [("c1", lambda: True)]
                )


class TestVerifyAndComplete(WorkbookVerifierCase):
    def test_all_pass_completes_copy_and_leaves_record_untouched(self) -> None:
        done = workbook_verifier.verify_and_complete(
            self.record,
            self.entry,
            "wb-demo",
            self.evidence,
            [("check-a", lambda: True)],
        )
        self.assertEqual(done["state"], "done")
        self.assertEqual(len(done["verdicts"]), 1)
        self.assertEqual(done["verdicts"][0]["workbook_id"], "wb-demo")
        self.assertEqual(done["verdicts"][0]["status"], "pass")
        self.assertEqual(self.record["state"], "running")
        self.assertEqual(self.record["verdicts"], [])

    def test_failing_check_blocks_completion_and_record_unchanged(self) -> None:
        before = json.loads(json.dumps(self.record))
        with self.assertRaises(VerdictError):
            workbook_verifier.verify_and_complete(
                self.record,
                self.entry,
                "wb-demo",
                self.evidence,
                [("will-fail", lambda: False)],
            )
        self.assertEqual(self.record, before)

    def test_unknown_workbook_is_refused_by_the_gate(self) -> None:
        before = json.loads(json.dumps(self.record))
        with self.assertRaises(VerdictError) as ctx:
            workbook_verifier.verify_and_complete(
                self.record,
                self.entry,
                "wb-not-on-entry",
                self.evidence,
                [("check-a", lambda: True)],
            )
        self.assertIn("wb-not-on-entry", str(ctx.exception))
        self.assertEqual(self.record, before)

    def test_missing_evidence_errors_and_record_unchanged(self) -> None:
        before = json.loads(json.dumps(self.record))
        with self.assertRaises(WorkbookError):
            workbook_verifier.verify_and_complete(
                self.record,
                self.entry,
                "wb-demo",
                self.base / "absent-evidence.txt",
                [("check-a", lambda: True)],
            )
        self.assertEqual(self.record, before)

    def test_empty_checks_error_and_record_unchanged(self) -> None:
        before = json.loads(json.dumps(self.record))
        with self.assertRaises(WorkbookError):
            workbook_verifier.verify_and_complete(
                self.record, self.entry, "wb-demo", self.evidence, []
            )
        self.assertEqual(self.record, before)

    def test_verify_writes_no_files(self) -> None:
        def tree() -> list[str]:
            return sorted(
                str(path.relative_to(self.base))
                for path in self.base.rglob("*")
                if path.is_file()
            )

        before = tree()
        workbook_verifier.verify_and_complete(
            self.record,
            self.entry,
            "wb-demo",
            self.evidence,
            [("check-a", lambda: True)],
        )
        self.assertEqual(tree(), before)


class TestCli(WorkbookVerifierCase):
    def test_discover_cli_exit0_when_all_workbooks_resolve(self) -> None:
        (self.base / "wb-demo.md").write_text("# demo\n", encoding="utf-8")
        (self.base / "wb-extra.txt").write_text("extra\n", encoding="utf-8")
        registry = self.write_registry(
            [
                {
                    "name": "demo-entry",
                    "workbooks": ["wb-demo.md#demo", "wb-extra.txt"],
                }
            ]
        )
        code, out = self.run_main(
            [
                "discover",
                "demo-entry",
                "--registry",
                str(registry),
                "--repo-root",
                str(self.base),
            ]
        )
        self.assertEqual(code, 0)
        self.assertIn("OK: wb-demo.md#demo", out)
        self.assertIn("OK: wb-extra.txt", out)

    def test_discover_cli_exit1_names_missing_workbook(self) -> None:
        (self.base / "wb-demo.md").write_text("# demo\n", encoding="utf-8")
        registry = self.write_registry(
            [{"name": "demo-entry", "workbooks": ["wb-demo.md", "wb-absent.md"]}]
        )
        code, out = self.run_main(
            [
                "discover",
                "demo-entry",
                "--registry",
                str(registry),
                "--repo-root",
                str(self.base),
            ]
        )
        self.assertEqual(code, 1)
        self.assertIn("MISSING: wb-absent.md", out)
        self.assertIn("wb-absent.md", out)

    def test_discover_cli_exit1_for_unknown_entry(self) -> None:
        registry = self.write_registry([self.entry])
        code, _out = self.run_main(
            ["discover", "no-such-entry", "--registry", str(registry)]
        )
        self.assertEqual(code, 1)

    def test_self_test_cli_passes(self) -> None:
        code, out = self.run_main(["--self-test"])
        self.assertEqual(code, 0)
        self.assertIn("PASS:", out)
        self.assertNotIn("FAIL:", out)


if __name__ == "__main__":
    unittest.main()
