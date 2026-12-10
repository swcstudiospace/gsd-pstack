"""Stdlib unittest conformance suite over the REAL tool catalogue.

Drills omp-plugin/registry/tools.json (21 entries, read-only) against
the P4/P5 primitives as a whole-of-catalogue contract:

1. Registry: exactly 21 uniquely named entries, each passing
   registry_lint per-entry validation, the full registry validating
   clean, and registry names matching suite_route.py _ENTRIES keys
   (lifecycle/fallback excluded, mirroring registry_lint).
2. Workbook resolution: for every covered entry, every listed
   workbook resolves via workbook_verifier.resolve_workbook_path
   under the repo root derived from this file's location.
3. Runner shape: every entry's declared subagent_kind + skills run
   through subagent_runner.run_subagent with a fake executor and
   return the exact frozen Common Result key set.
4. Verdict gating: per entry, a run_record.create_run record driven
   through workbook_verifier.verify_and_complete with the entry's
   first workbook completes to done on a passing probe check and is
   refused (VerdictError, record untouched) on a failing one.
5. Termination / failure_behaviour fields are non-empty per entry.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"
REGISTRY = REPO_ROOT / "omp-plugin" / "registry" / "tools.json"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


registry_lint = _load("catalogue_conformance_registry_lint", SCRIPTS / "registry_lint.py")
workbook_verifier = _load(
    "catalogue_conformance_workbook_verifier", SCRIPTS / "workbook_verifier.py"
)
runner = _load("catalogue_conformance_subagent_runner", SCRIPTS / "subagent_runner.py")
run_record = _load("catalogue_conformance_run_record", SCRIPTS / "run_record.py")
suite_route = _load("catalogue_conformance_suite_route", SCRIPTS / "suite_route.py")

VerdictError = workbook_verifier.VerdictError

REGISTRY_DATA = json.loads(REGISTRY.read_text(encoding="utf-8"))
ENTRIES = REGISTRY_DATA["tools"]

# The frozen Common Result shape (subagent_runner contract), pinned
# literally here so a shape change in the runner fails this suite.
COMMON_KEYS = {
    "kind",
    "status",
    "output",
    "evidence",
    "error",
    "duration_s",
    "skills",
    "run_id",
}


def _route_entry_names():
    """suite_route _ENTRIES keys minus registry_lint's excluded infra."""
    names = [entry["entry"] for entry in suite_route._ENTRIES]
    return {name for name in names if name not in registry_lint.ROUTE_EXCLUDED}


class TestRegistryConformance(unittest.TestCase):
    def test_exactly_21_entries_with_unique_names(self):
        self.assertEqual(len(ENTRIES), 21)
        names = [entry["name"] for entry in ENTRIES]
        self.assertEqual(len(names), len(set(names)))

    def test_each_entry_passes_per_entry_validation(self):
        for entry in ENTRIES:
            with self.subTest(entry=entry["name"]):
                violations = registry_lint.validate_data(
                    {"version": 1, "tools": [entry]}
                )
                self.assertEqual(violations, [])

    def test_full_registry_validates_and_lints_clean(self):
        violations = registry_lint.validate_data(REGISTRY_DATA, _route_entry_names())
        self.assertEqual(violations, [])
        code, out = registry_lint.lint_repo(REPO_ROOT)
        self.assertEqual(code, 0, out)
        self.assertIn("21 entries", out)

    def test_names_match_suite_route_entries_import(self):
        registry_names = {entry["name"] for entry in ENTRIES}
        self.assertEqual(registry_names, _route_entry_names())
        # The excluded router infrastructure really is present in
        # _ENTRIES, so the subtraction above is doing real work.
        route_names = {entry["entry"] for entry in suite_route._ENTRIES}
        self.assertTrue(registry_lint.ROUTE_EXCLUDED <= route_names)
        self.assertEqual(route_names - registry_names, registry_lint.ROUTE_EXCLUDED)
        # Textual parse (what lint_repo uses) agrees with the import.
        route_text = (SCRIPTS / "suite_route.py").read_text(encoding="utf-8")
        self.assertEqual(registry_lint.parse_route_keys(route_text), registry_names)


class TestWorkbookResolution(unittest.TestCase):
    def test_covered_entries_every_workbook_resolves(self):
        for entry in ENTRIES:
            with self.subTest(entry=entry["name"]):
                self.assertEqual(
                    workbook_verifier.discover_workbooks(entry),
                    list(entry["workbooks"]),
                )
            if entry["coverage_status"] != "covered":
                continue
            for workbook_id in entry["workbooks"]:
                with self.subTest(entry=entry["name"], workbook=workbook_id):
                    resolved = workbook_verifier.resolve_workbook_path(
                        workbook_id, REPO_ROOT
                    )
                    self.assertTrue(
                        resolved.exists(),
                        f"{workbook_id} resolved to missing {resolved}",
                    )


class TestTerminationFailureFields(unittest.TestCase):
    def test_termination_and_failure_behaviour_non_empty_per_entry(self):
        for entry in ENTRIES:
            with self.subTest(entry=entry["name"]):
                for field in ("termination", "failure_behaviour"):
                    value = entry[field]
                    self.assertIsInstance(value, str)
                    self.assertTrue(value.strip(), f"{entry['name']}: {field} is blank")


class TestRunnerShapePerEntry(unittest.TestCase):
    def assert_common_shape(self, result):
        self.assertEqual(set(result), COMMON_KEYS)
        self.assertIsInstance(result["output"], str)
        self.assertIsInstance(result["evidence"], list)
        self.assertTrue(all(isinstance(p, str) for p in result["evidence"]))
        self.assertIsInstance(result["duration_s"], float)
        self.assertGreaterEqual(result["duration_s"], 0.0)
        self.assertIsInstance(result["skills"], list)
        if result["status"] == "ok":
            self.assertIsNone(result["error"])
        else:
            self.assertIsInstance(result["error"], str)
            self.assertTrue(result["error"])

    def test_each_entry_declared_kind_and_skills_return_common_shape(self):
        seen = {}

        def fake_executor(prompt, skills, timeout_s):
            seen["prompt"] = prompt
            seen["skills"] = list(skills)
            seen["timeout_s"] = timeout_s
            return {"output": f"did: {prompt}", "evidence": ["ev-1.txt"]}

        for entry in ENTRIES:
            with self.subTest(entry=entry["name"], kind=entry["subagent_kind"]):
                seen.clear()
                prompt = f"catalogue conformance drill for {entry['name']}"
                result = runner.run_subagent(
                    entry["subagent_kind"],
                    prompt,
                    skills=list(entry["skills"]),
                    timeout_s=5.0,
                    executor=fake_executor,
                    run_id=f"conf-{entry['name']}",
                )
                self.assert_common_shape(result)
                self.assertEqual(result["kind"], entry["subagent_kind"])
                self.assertEqual(result["status"], "ok")
                self.assertEqual(result["output"], f"did: {prompt}")
                self.assertEqual(result["evidence"], ["ev-1.txt"])
                self.assertEqual(result["skills"], list(entry["skills"]))
                self.assertEqual(result["run_id"], f"conf-{entry['name']}")
                self.assertEqual(seen["skills"], list(entry["skills"]))
                self.assertEqual(seen["prompt"], prompt)

    def test_each_distinct_kind_present_returns_common_shape(self):
        def fake_executor(prompt, skills, timeout_s):
            return {"output": f"did: {prompt}", "evidence": []}

        kinds = sorted({entry["subagent_kind"] for entry in ENTRIES})
        self.assertTrue(kinds)
        for kind in kinds:
            with self.subTest(kind=kind):
                self.assertIn(kind, runner.KINDS)
                self.assertIn(kind, registry_lint.SUBAGENT_KINDS)
                result = runner.run_subagent(
                    kind,
                    f"catalogue drill for kind {kind}",
                    skills=["alpha-skill"],
                    timeout_s=5.0,
                    executor=fake_executor,
                    run_id=f"conf-kind-{kind}",
                )
                self.assert_common_shape(result)
                self.assertEqual(set(result), COMMON_KEYS)
                self.assertEqual(result["kind"], kind)
                self.assertEqual(result["status"], "ok")
                self.assertEqual(result["skills"], ["alpha-skill"])


class TestVerdictGatingPerEntry(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.runs_dir = self.base / "runs"
        self.evidence = self.base / "evidence.txt"
        self.evidence.write_bytes(b"catalogue conformance evidence\n")

    def _record(self, entry, variant):
        return run_record.create_run(
            self.runs_dir,
            run_id=f"conf-{entry['name']}-{variant}",
            tool=entry["name"],
            selection={
                "mode": "explicit",
                "rationale": "catalogue conformance verdict drill",
            },
        )

    def test_passing_probe_completes_done_for_each_entry(self):
        for entry in ENTRIES:
            with self.subTest(entry=entry["name"]):
                record = self._record(entry, "pass")
                first_workbook = entry["workbooks"][0]
                done = workbook_verifier.verify_and_complete(
                    record,
                    entry,
                    first_workbook,
                    self.evidence,
                    [("probe-check", lambda: True)],
                )
                self.assertEqual(done["state"], "done")
                self.assertEqual(done["tool"], entry["name"])
                self.assertEqual(done["selection"]["mode"], "explicit")
                self.assertEqual(len(done["verdicts"]), 1)
                verdict = done["verdicts"][0]
                self.assertEqual(verdict["workbook_id"], first_workbook)
                self.assertEqual(verdict["status"], "pass")
                self.assertIn("probe-check", verdict["checks"])
                self.assertTrue(verdict["evidence_digest"])
                # verify_and_complete returns a copy: the created
                # record itself is never mutated to done.
                self.assertNotEqual(record["state"], "done")
                self.assertEqual(record["verdicts"], [])

    def test_failing_probe_blocks_completion_for_each_entry(self):
        for entry in ENTRIES:
            with self.subTest(entry=entry["name"]):
                record = self._record(entry, "fail")
                before = json.loads(json.dumps(record))
                with self.assertRaises(VerdictError):
                    workbook_verifier.verify_and_complete(
                        record,
                        entry,
                        entry["workbooks"][0],
                        self.evidence,
                        [("probe-check", lambda: False)],
                    )
                # Blocked: no done record is produced and the
                # original record is left exactly as created.
                self.assertEqual(record, before)
                self.assertNotEqual(record["state"], "done")


if __name__ == "__main__":
    unittest.main()
