"""Stdlib unittest suite for omp-plugin/scripts/orchestrate_plan_check.py.

Subprocess pattern (mirrors tests/test_planning_health.py): every
test runs the script via ``[sys.executable, script, ...]`` against
tempfile fixtures, pinning exact exit codes (0/1/2), adapter
contracts, and finding ids. No network, no writes outside temp dirs.
Run: python3 -m unittest tests.test_orchestrate_plan_check
  or: python3 -m unittest discover -s tests -p 'test_orchestrate_plan_check.py'
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "orchestrate_plan_check.py"

ADAPTERS_REL = "skills/orchestrate/scripts/adapters"
BETA_SOURCE = (
    "const input = await Bun.stdin.text();\n"
    "process.stdout.write(input);\n"
    "process.exit(2);\n"
    "process.exit(0);\n"
    "process.exit(1);\n"
    "process.exit(1);\n"
)


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class OrchestratePlanCheckCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def build_clean(self, name: str = "tree") -> Path:
        root = self.tmp / name
        _write(
            root,
            f"{ADAPTERS_REL}/alpha/contract.json",
            json.dumps(
                {
                    "stdin": "json-lines on stdin",
                    "stdout": "json-lines on stdout",
                    "exit_codes": [2, 0, 1],
                }
            ),
        )
        _write(root, f"{ADAPTERS_REL}/alpha/index.ts", "export const alpha = true;\n")
        _write(root, f"{ADAPTERS_REL}/beta/index.ts", BETA_SOURCE)
        return root

    def build_dirty(self, name: str = "dirty") -> Path:
        root = self.build_clean(name)
        _write(root, f"{ADAPTERS_REL}/gamma/index.ts", 'console.log("hi");\n')
        _write(root, f"{ADAPTERS_REL}/delta/contract.json", "{not json")
        _write(
            root,
            f"{ADAPTERS_REL}/epsilon/contract.json",
            json.dumps(
                {
                    "stdin": "",
                    "stdout": "ok",
                    "exit_codes": [],
                }
            ),
        )
        return root

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def payload(self, proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
        data: dict[str, Any] = json.loads(proc.stdout)
        return data

    def contracts_by_name(self, payload: dict[str, Any]) -> dict[str, Any]:
        return {row["name"]: row["contract"] for row in payload["adapters"]}

    def finding_ids_by_adapter(self, payload: dict[str, Any]) -> dict[str, set[str]]:
        grouped: dict[str, set[str]] = {}
        for finding in payload["findings"]:
            parts = finding["path"].split("/")
            if parts[-1] == "contract.json":
                key = parts[-2]
            else:
                key = parts[-1]
            grouped.setdefault(key, set()).add(finding["id"])
        return grouped


class TestCleanTree(OrchestratePlanCheckCase):
    def test_clean_tree_contracts_and_shape(self) -> None:
        root = self.build_clean()
        proc = self.run_cli("--root", str(root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = self.payload(proc)
        self.assertEqual(payload["findings"], [])
        self.assertEqual([row["name"] for row in payload["adapters"]], ["alpha", "beta"])
        contracts = self.contracts_by_name(payload)
        self.assertEqual(
            contracts["alpha"],
            {
                "exit_codes": [0, 1, 2],
                "stdin": "json-lines on stdin",
                "stdout": "json-lines on stdout",
            },
        )
        self.assertEqual(
            contracts["beta"],
            {
                "exit_codes": [0, 1, 2],
                "stdin": "advertised",
                "stdout": "advertised",
            },
        )

    def test_output_is_sorted_deterministic_json(self) -> None:
        root = self.build_clean()
        first = self.run_cli("--root", str(root))
        second = self.run_cli("--root", str(root))
        self.assertEqual(first.stdout, second.stdout)
        payload = self.payload(first)
        self.assertEqual(
            first.stdout,
            json.dumps(payload, indent=2, sort_keys=True) + "\n",
        )

    def test_adapters_and_scripts_dirs_accepted_as_roots(self) -> None:
        root = self.build_clean()
        for target in (
            root / ADAPTERS_REL,
            root / "skills" / "orchestrate" / "scripts",
            root / "skills" / "orchestrate",
        ):
            proc = self.run_cli("--root", str(target))
            self.assertEqual(proc.returncode, 0, f"{target}: {proc.stderr}")
            self.assertEqual(self.payload(proc)["findings"], [])


class TestDirtyTree(OrchestratePlanCheckCase):
    def test_missing_and_malformed_contracts_named(self) -> None:
        root = self.build_dirty()
        proc = self.run_cli("--root", str(root))
        self.assertEqual(proc.returncode, 1)
        payload = self.payload(proc)
        self.assertEqual(
            [row["name"] for row in payload["adapters"]],
            ["alpha", "beta", "delta", "epsilon", "gamma"],
        )
        grouped = self.finding_ids_by_adapter(payload)
        self.assertEqual(
            grouped["gamma"],
            {
                "missing_contract_exit_codes",
                "missing_contract_stdin",
            },
        )
        self.assertEqual(grouped["delta"], {"malformed_contract"})
        self.assertEqual(grouped["epsilon"], {"malformed_contract"})
        self.assertNotIn("alpha", grouped)
        self.assertNotIn("beta", grouped)
        contracts = self.contracts_by_name(payload)
        self.assertEqual(
            contracts["gamma"],
            {
                "exit_codes": [],
                "stdin": None,
                "stdout": "advertised",
            },
        )
        self.assertEqual(
            contracts["delta"],
            {
                "exit_codes": [],
                "stdin": None,
                "stdout": None,
            },
        )
        self.assertEqual(
            contracts["epsilon"],
            {
                "exit_codes": [],
                "stdin": None,
                "stdout": "ok",
            },
        )
        details = " ".join(f["detail"] for f in payload["findings"])
        self.assertIn("stdin must be a non-empty string", details)
        self.assertIn("exit_codes must be a non-empty array", details)

    def test_finding_shape_and_sorting(self) -> None:
        root = self.build_dirty()
        payload = self.payload(self.run_cli("--root", str(root)))
        for finding in payload["findings"]:
            self.assertEqual(set(finding), {"detail", "id", "path"})
        keys = [(finding["id"], finding["path"], finding["detail"]) for finding in payload["findings"]]
        self.assertEqual(keys, sorted(keys))


class TestEmptyAndUsage(OrchestratePlanCheckCase):
    def test_root_without_adapters_dir_exits_1(self) -> None:
        empty = self.tmp / "empty"
        empty.mkdir()
        proc = self.run_cli("--root", str(empty))
        self.assertEqual(proc.returncode, 1)
        payload = self.payload(proc)
        self.assertEqual(payload["adapters"], [])
        self.assertEqual(payload["findings"][0]["id"], "missing_adapters_dir")

    def test_adapters_dir_without_adapters_exits_1(self) -> None:
        root = self.tmp / "bare"
        _write(root, "adapters/README.md", "no adapters here\n")
        proc = self.run_cli("--root", str(root))
        self.assertEqual(proc.returncode, 1)
        payload = self.payload(proc)
        self.assertEqual(payload["findings"][0]["id"], "no_adapters")

    def test_no_root_exits_2(self) -> None:
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--root is required", proc.stderr)

    def test_missing_root_dir_exits_2(self) -> None:
        proc = self.run_cli("--root", str(self.tmp / "nope"))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("does not exist", proc.stderr)

    def test_help_exits_0(self) -> None:
        proc = self.run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("--root", proc.stdout)


class TestManifestValidation(OrchestratePlanCheckCase):
    def test_out_of_range_and_duplicate_exit_codes_cleaned(self) -> None:
        root = self.tmp / "codes"
        _write(
            root,
            "adapters/alpha/contract.json",
            json.dumps(
                {
                    "stdin": "lines",
                    "stdout": "lines",
                    "exit_codes": [3, 3, 1],
                }
            ),
        )
        proc = self.run_cli("--root", str(root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        contract = self.contracts_by_name(self.payload(proc))["alpha"]
        self.assertEqual(contract["exit_codes"], [1, 3])

    def test_bad_exit_code_type_is_malformed(self) -> None:
        root = self.tmp / "badcodes"
        _write(
            root,
            "adapters/alpha/contract.json",
            json.dumps(
                {
                    "stdin": "lines",
                    "stdout": "lines",
                    "exit_codes": ["zero"],
                }
            ),
        )
        proc = self.run_cli("--root", str(root))
        self.assertEqual(proc.returncode, 1)
        grouped = self.finding_ids_by_adapter(self.payload(proc))
        self.assertEqual(grouped["alpha"], {"malformed_contract"})


class TestSelfTest(OrchestratePlanCheckCase):
    def test_self_test_exits_0(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)
        self.assertNotIn("FAIL ", proc.stdout)


if __name__ == "__main__":
    unittest.main()
