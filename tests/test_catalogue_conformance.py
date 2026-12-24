"""Stdlib unittest conformance suite over the REAL tool catalogue.

Drills omp-plugin/registry/tools.json (79 entries, read-only) against
the Phase 4 contract and the primitives as a whole-of-catalogue
contract:

1. Registry: exactly 79 uniquely named entries, the full registry
   validating clean under tool_registry.validate_registry (the one
   schema validator; catalog_lint guards it in CI), and every
   suite_route.py _ENTRIES key claimed by exactly one entry's
   suite_entry (lifecycle/fallback included -- they are registry
   tools in the Phase 4 contract).
2. Workbook resolution: for every covered entry, every declared
   verification playbook resolves under the repo root.
3. Runner shape: every entry's declared kind (mapped to the
   subagent_runner kind vocabulary) + skills run through
   subagent_runner.run_subagent with a fake executor and return the
   exact frozen Common Result key set.
4. Verdict gating, both lanes, per entry:
   - the dispatch lane (runner.py): an explicitly dispatched run
     driven to verifying completes to done on an evidenced pass
     verdict citing a declared leg, and is refused (GateRefused,
     record untouched) on a failing one;
   - the record-store lane (run_record + workbook_verifier): a
     create_run record driven through verify_and_complete with the
     entry's first declared leg completes to done on a passing probe
     check and is refused (VerdictError, record untouched) on a
     failing one.
5. Termination / failure fields are non-empty per entry.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import json
import sys
import tempfile
import unittest
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"
REGISTRY = REPO_ROOT / "omp-plugin" / "registry" / "tools.json"


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


tool_registry = _load("catalogue_conformance_tool_registry", SCRIPTS / "tool_registry.py")
verdict_gate = _load("catalogue_conformance_verdict_gate", SCRIPTS / "verdict_gate.py")
workbook_verifier = _load(
    "catalogue_conformance_workbook_verifier", SCRIPTS / "workbook_verifier.py"
)
subagent_runner = _load("catalogue_conformance_subagent_runner", SCRIPTS / "subagent_runner.py")
run_record = _load("catalogue_conformance_run_record", SCRIPTS / "run_record.py")
suite_route = _load("catalogue_conformance_suite_route", SCRIPTS / "suite_route.py")
dispatch_runner = _load("catalogue_conformance_runner", SCRIPTS / "runner.py")

VerdictError = workbook_verifier.VerdictError
GateRefused = dispatch_runner.GateRefused

REGISTRY_DATA = json.loads(REGISTRY.read_text(encoding="utf-8"))
ENTRIES: list[dict[str, Any]] = REGISTRY_DATA["tools"]

# The registry contract's kind vocabulary mapped to the subagent
# runner's kind vocabulary (the runner predates the contract; "gsd"
# tools are executed by the gsd-core kind).
KIND_MAP = {"gsd": "gsd-core", "swarm": "swarm", "task": "task"}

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


def _first_leg(entry: dict[str, Any]) -> str:
    legs: list[str] = verdict_gate.entry_workbooks(entry)
    assert legs, f"{entry['name']}: no declared verification leg"
    return legs[0]


class TestRegistryConformance(unittest.TestCase):
    def test_exactly_79_entries_with_unique_names(self) -> None:
        self.assertEqual(len(ENTRIES), 79)
        names = [entry["name"] for entry in ENTRIES]
        self.assertEqual(len(names), len(set(names)))

    def test_full_registry_validates_clean(self) -> None:
        self.assertEqual(tool_registry.validate_registry(REGISTRY_DATA), [])
        loaded = tool_registry.load_registry(REGISTRY)
        self.assertEqual(len(loaded["tools"]), 79)

    def test_every_router_entry_claimed_exactly_once(self) -> None:
        route_keys = {entry["entry"] for entry in suite_route._ENTRIES}
        claimed: dict[str, list[str]] = {}
        for entry in ENTRIES:
            if entry.get("suite_entry") is not None:
                claimed.setdefault(entry["suite_entry"], []).append(entry["name"])
        self.assertEqual(set(claimed), route_keys)
        for suite_entry, tools in claimed.items():
            self.assertEqual(len(tools), 1, f"{suite_entry} claimed by {tools}")


class TestWorkbookResolution(unittest.TestCase):
    def test_covered_entries_every_playbook_resolves(self) -> None:
        for entry in ENTRIES:
            if entry["coverage"] != "covered":
                continue
            for playbook in entry["verification"]["playbooks"]:
                with self.subTest(entry=entry["name"], playbook=playbook):
                    self.assertTrue(
                        (REPO_ROOT / playbook).is_file(),
                        f"{playbook} does not resolve under {REPO_ROOT}",
                    )


class TestTerminationFailureFields(unittest.TestCase):
    def test_termination_and_failure_non_empty_per_entry(self) -> None:
        for entry in ENTRIES:
            with self.subTest(entry=entry["name"]):
                for field in ("termination", "failure"):
                    value = entry[field]
                    self.assertIsInstance(value, str)
                    self.assertTrue(value.strip(), f"{entry['name']}: {field} is blank")


class TestRunnerShapePerEntry(unittest.TestCase):
    def assert_common_shape(self, result: Mapping[str, Any]) -> None:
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

    def test_each_entry_declared_kind_and_skills_return_common_shape(self) -> None:
        seen: dict[str, Any] = {}

        def fake_executor(prompt: str, skills: list[str], timeout_s: float) -> dict[str, Any]:
            seen["prompt"] = prompt
            seen["skills"] = list(skills)
            seen["timeout_s"] = timeout_s
            return {"output": f"did: {prompt}", "evidence": ["ev-1.txt"]}

        for entry in ENTRIES:
            kind = KIND_MAP[entry["kind"]]
            with self.subTest(entry=entry["name"], kind=kind):
                seen.clear()
                prompt = f"catalogue conformance drill for {entry['name']}"
                result = subagent_runner.run_subagent(
                    kind,
                    prompt,
                    skills=list(entry["skills"]),
                    timeout_s=5.0,
                    executor=fake_executor,
                    run_id=f"conf-{entry['name']}",
                )
                self.assert_common_shape(result)
                self.assertEqual(result["kind"], kind)
                self.assertEqual(result["status"], "ok")
                self.assertEqual(result["output"], f"did: {prompt}")
                self.assertEqual(result["evidence"], ["ev-1.txt"])
                self.assertEqual(result["skills"], list(entry["skills"]))
                self.assertEqual(result["run_id"], f"conf-{entry['name']}")
                self.assertEqual(seen["skills"], list(entry["skills"]))
                self.assertEqual(seen["prompt"], prompt)

    def test_each_distinct_kind_present_returns_common_shape(self) -> None:
        def fake_executor(prompt: str, skills: list[str], timeout_s: float) -> dict[str, Any]:
            return {"output": f"did: {prompt}", "evidence": []}

        kinds = sorted({KIND_MAP[entry["kind"]] for entry in ENTRIES})
        self.assertTrue(kinds)
        for kind in kinds:
            with self.subTest(kind=kind):
                self.assertIn(kind, subagent_runner.KINDS)
                result = subagent_runner.run_subagent(
                    kind,
                    f"catalogue drill for kind {kind}",
                    skills=["alpha-skill"],
                    timeout_s=5.0,
                    executor=fake_executor,
                    run_id=f"conf-kind-{kind}",
                )
                self.assert_common_shape(result)
                self.assertEqual(result["kind"], kind)
                self.assertEqual(result["status"], "ok")
                self.assertEqual(result["skills"], ["alpha-skill"])


class TestVerdictGatingPerEntry(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.runs_dir = self.base / "runs"
        self.evidence = self.base / "evidence.txt"
        self.evidence.write_bytes(b"catalogue conformance evidence\n")
        self.registry = tool_registry.load_registry(REGISTRY)

    def _record(self, entry: Mapping[str, Any], variant: str) -> dict[str, Any]:
        record: dict[str, Any] = run_record.create_run(
            self.runs_dir,
            run_id=f"conf-{entry['name']}-{variant}",
            tool=entry["name"],
            selection={
                "mode": "explicit",
                "rationale": "catalogue conformance verdict drill",
            },
        )
        return record

    def test_passing_probe_completes_done_for_each_entry(self) -> None:
        for entry in ENTRIES:
            with self.subTest(entry=entry["name"]):
                record = self._record(entry, "pass")
                first_leg = _first_leg(entry)
                done = workbook_verifier.verify_and_complete(
                    record,
                    entry,
                    first_leg,
                    self.evidence,
                    [("probe-check", lambda: True)],
                )
                self.assertEqual(done["state"], "done")
                self.assertEqual(done["tool"], entry["name"])
                self.assertEqual(done["selection"]["mode"], "explicit")
                self.assertEqual(len(done["verdicts"]), 1)
                verdict = done["verdicts"][0]
                self.assertEqual(verdict["workbook_id"], first_leg)
                self.assertEqual(verdict["status"], "pass")
                self.assertIn("probe-check", verdict["checks"])
                self.assertTrue(verdict["evidence_digest"])
                # verify_and_complete returns a copy: the created
                # record itself is never mutated to done.
                self.assertNotEqual(record["state"], "done")
                self.assertEqual(record["verdicts"], [])

    def test_failing_probe_blocks_completion_for_each_entry(self) -> None:
        for entry in ENTRIES:
            with self.subTest(entry=entry["name"]):
                record = self._record(entry, "fail")
                before = json.loads(json.dumps(record))
                with self.assertRaises(VerdictError):
                    workbook_verifier.verify_and_complete(
                        record,
                        entry,
                        _first_leg(entry),
                        self.evidence,
                        [("probe-check", lambda: False)],
                    )
                # Blocked: no done record is produced and the
                # original record is left exactly as created.
                self.assertEqual(record, before)
                self.assertNotEqual(record["state"], "done")

    def test_dispatch_lane_gates_completion_for_each_entry(self) -> None:
        repo = self.base / "dispatch-repo"
        repo.mkdir()
        for entry in ENTRIES:
            with self.subTest(entry=entry["name"]):
                leg = _first_leg(entry)
                code, out = dispatch_runner.dispatch(
                    repo, self.registry, prompt="", explicit=entry["name"]
                )
                self.assertEqual(code, dispatch_runner.EXIT_OK)
                run_id = out["work_order"]["run_id"]
                dispatch_runner.transition(repo, self.registry, run_id, "running")
                dispatch_runner.transition(repo, self.registry, run_id, "verifying")
                bad_verdict = {
                    "leg": leg,
                    "result": "fail",
                    "checks": [
                        {"name": "probe", "evidence": {"command": "true", "exit_code": 0}}
                    ],
                }
                with self.assertRaises(GateRefused):
                    dispatch_runner.transition(
                        repo, self.registry, run_id, "done", verdict=bad_verdict
                    )
                record, _ = dispatch_runner.find_run(repo, run_id)
                self.assertEqual(record["status"], "verifying")
                good_verdict = {
                    "leg": leg,
                    "result": "pass",
                    "checks": [
                        {"name": "probe", "evidence": {"command": "true", "exit_code": 0}}
                    ],
                }
                code, out = dispatch_runner.transition(
                    repo, self.registry, run_id, "done", verdict=good_verdict
                )
                self.assertEqual(code, dispatch_runner.EXIT_COMPLETE)
                self.assertEqual(out["status"], "done")


class TestRemediatedWorkbookCoverage(unittest.TestCase):
    """P7 remediation (SPE-47149): the two workbooks the Phase 3 inventory
    named -- verify-forge's forge-acceptance workbook and plugin-review's
    readiness workbook -- are authored, declared as the tools' citable
    legs, and carry their source skills' verification contracts. Decision
    19 records the coverage end-state for the five estate tools."""

    REMEDIATED = {
        "verify-forge": (
            "omp-plugin/docs/forge-acceptance-workbook.md",
            ("known-good", "Procedure", "Verdict", "PASS", "FAIL", "PARKED"),
        ),
        "plugin-review": (
            "omp-plugin/docs/readiness-workbook.md",
            (
                "Manifest validity",
                "Component discoverability",
                "Component metadata",
                "Repository integration",
                "Documentation quality",
                "unreviewed",
                "READY",
                "NOT READY",
            ),
        ),
    }

    def _entry(self, name: str) -> dict[str, Any]:
        for entry in ENTRIES:
            if entry["name"] == name:
                return entry
        self.fail(f"registry entry {name!r} missing")

    def test_remediated_tools_are_workbook_covered(self) -> None:
        for name, (playbook, _anchors) in self.REMEDIATED.items():
            with self.subTest(entry=name):
                entry = self._entry(name)
                self.assertEqual(entry["coverage"], "covered")
                self.assertEqual(entry["verification"]["playbooks"], [playbook])
                self.assertIsNone(entry["verification"]["ww_task"])
                # The gate derives exactly this one citable leg.
                self.assertEqual(verdict_gate.entry_workbooks(entry), [playbook])
                # Discovery through the verifier returns the same leg --
                # the coupling is real, not a registry-only claim.
                self.assertEqual(
                    workbook_verifier.discover_workbooks(entry), [playbook]
                )
                self.assertTrue(
                    workbook_verifier.resolve_workbook_path(playbook, REPO_ROOT).is_file()
                )

    def test_workbooks_carry_their_contracts(self) -> None:
        for name, (playbook, anchors) in self.REMEDIATED.items():
            text = (REPO_ROOT / playbook).read_text(encoding="utf-8")
            for anchor in anchors:
                with self.subTest(entry=name, anchor=anchor):
                    self.assertIn(anchor, text)



if __name__ == "__main__":
    unittest.main()
