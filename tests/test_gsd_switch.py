#!/usr/bin/env python3
"""Phase 101 switch-over tests: registry gsd bindings + resolution.

Covers the registry side of the switch (validation of the `gsd`
binding, the fallback matrix of `resolve_entry_point`, and the
cross-check between tools.json, the canonical subcommand list and —
when a build is present — the binary's own help). The behavioural
identity of the ports themselves is the parity corpus's job
(test_rust_parity.py / test_rattle_parity.py); this file proves the
suite passes with and without a gsd binary present.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any, cast

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPTS = ROOT / "omp-plugin" / "scripts"


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


tool_registry = _load("gsd_switch_tool_registry", SCRIPTS / "tool_registry.py")


def registry() -> dict[str, Any]:
    return cast(
        "dict[str, Any]",
        tool_registry.load_registry(ROOT / "omp-plugin" / "registry" / "tools.json"),
    )


def code_tools() -> list[dict[str, Any]]:
    return [t for t in registry()["tools"] if t["entry_point"]["type"] == "code"]


class BindingValidation(unittest.TestCase):
    def test_every_code_entry_point_is_bound(self) -> None:
        unbound = [t["name"] for t in code_tools() if "gsd" not in t["entry_point"]]
        self.assertEqual(unbound, [])

    def test_binding_is_the_tools_own_name(self) -> None:
        for tool in code_tools():
            self.assertEqual(tool["entry_point"]["gsd"], tool["name"])

    def test_no_contract_entry_point_is_bound(self) -> None:
        bound = [
            t["name"] for t in registry()["tools"] if t["entry_point"]["type"] != "code" and "gsd" in t["entry_point"]
        ]
        self.assertEqual(bound, [])

    def test_bindings_are_known_subcommands(self) -> None:
        for tool in code_tools():
            self.assertIn(tool["entry_point"]["gsd"], tool_registry.GSD_SUBCOMMANDS)

    def test_registry_validates(self) -> None:
        self.assertEqual(tool_registry.validate_registry(registry()), [])


class BinaryCrossCheck(unittest.TestCase):
    def test_subcommand_list_matches_binary_help(self) -> None:
        binary = tool_registry.find_gsd_binary(ROOT)
        if binary is None:
            self.skipTest("no gsd build present; the canonical list is not cross-checked")
        out = subprocess.run([str(binary), "--help"], capture_output=True, text=True, check=False)
        help_text = out.stdout + out.stderr
        if "subcommands:" not in help_text:
            out = subprocess.run([str(binary)], capture_output=True, text=True, check=False)
            help_text = out.stdout + out.stderr
        listed = set()
        in_list = False
        for line in help_text.splitlines():
            if line.strip() == "subcommands:":
                in_list = True
                continue
            if in_list:
                parts = line.split()
                if len(parts) >= 2 and line.startswith("  "):
                    listed.add(parts[0])
                elif line.strip():
                    in_list = False
        self.assertEqual(listed, set(tool_registry.GSD_SUBCOMMANDS))


class ResolutionMatrix(unittest.TestCase):
    def setUp(self) -> None:
        self.tool = next(t for t in code_tools() if t["name"] == "harness-drift")
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        self.binary = self.repo / tool_registry.GSD_BIN_REL
        self.binary.parent.mkdir(parents=True)
        self.binary.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        self.binary.chmod(0o755)
        self.switched = {
            "parity": "fixture parity corpus reference",
            "measured_commit": "fixture-commit",
            "entries": {"harness-drift": {"switched": True, "python_ms": 120, "gsd_ms": 12}},
        }
        self.unswitched = {"entries": {"harness-drift": {"switched": False, "python_ms": 90, "gsd_ms": 120}}}

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def resolve(self, **kw: Any) -> dict[str, Any]:
        kw.setdefault("env", {})
        kw.setdefault("system", "Linux")
        kw.setdefault("machine", "x86_64")
        kw.setdefault("args", [])
        return cast("dict[str, Any]", tool_registry.resolve_entry_point(self.tool, self.repo, **kw))

    def test_switched_with_binary_resolves_to_gsd(self) -> None:
        resolved = self.resolve(switch=self.switched)
        self.assertEqual(resolved["via"], "gsd")
        self.assertEqual(resolved["command"], [str(self.binary), "harness-drift"])

    def test_unswitched_stays_python(self) -> None:
        resolved = self.resolve(switch=self.unswitched)
        self.assertEqual(resolved["via"], "python")
        self.assertEqual(resolved["command"], ["python3", "omp-plugin/scripts/harness_drift.py"])

    def test_missing_binary_falls_back(self) -> None:
        self.binary.unlink()
        self.assertEqual(self.resolve(switch=self.switched)["via"], "python")

    def test_other_platforms_fall_back(self) -> None:
        self.assertEqual(self.resolve(switch=self.switched, system="Darwin", machine="arm64")["via"], "python")
        self.assertEqual(self.resolve(switch=self.switched, system="Linux", machine="aarch64")["via"], "python")

    def test_no_switch_data_switches_nothing(self) -> None:
        resolved = tool_registry.resolve_entry_point(self.tool, self.repo, env={}, system="Linux", machine="x86_64")
        self.assertEqual(resolved["via"], "python")

    def test_gsd_bin_env_names_the_binary(self) -> None:
        elsewhere_dir = self.repo / "elsewhere"
        elsewhere_dir.mkdir()
        elsewhere = elsewhere_dir / "gsd"
        elsewhere.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        elsewhere.chmod(0o755)
        resolved = self.resolve(switch=self.switched, env={"GSD_BIN": str(elsewhere)})
        self.assertEqual(resolved["command"], [str(elsewhere), "harness-drift"])
        resolved = self.resolve(switch=self.switched, env={"GSD_BIN": str(self.repo / "absent")})
        self.assertEqual(resolved["via"], "python")

    def test_gsd_bin_must_name_a_gsd_file(self) -> None:
        impostor = self.repo / "not-gsd"
        impostor.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        impostor.chmod(0o755)
        resolved = self.resolve(switch=self.switched, env={"GSD_BIN": str(impostor)})
        self.assertEqual(resolved["via"], "python")

    def test_switch_data_from_another_host_switches_nothing(self) -> None:
        host_bound = {**self.switched, "host": "measure-host"}
        resolved = self.resolve(switch=host_bound, hostname="other-host")
        self.assertEqual(resolved["via"], "python")
        resolved = self.resolve(switch=host_bound, hostname="measure-host")
        self.assertEqual(resolved["via"], "gsd")

    def test_python_only_args_fall_back(self) -> None:
        resolved = self.resolve(switch=self.switched, args=["--self-test"])
        self.assertEqual(resolved["via"], "python")
        planning_health = next(t for t in code_tools() if t["name"] == "planning-health")
        evidence = {"parity": "fixture parity corpus reference", "measured_commit": "fixture-commit"}
        resolved = tool_registry.resolve_entry_point(
            planning_health,
            self.repo,
            switch={**evidence, "entries": {"planning-health": {"switched": True}}},
            env={},
            system="Linux",
            machine="x86_64",
            args=["--write-consolidation-map"],
        )
        self.assertEqual(resolved["via"], "python")
        resolved = tool_registry.resolve_entry_point(
            planning_health,
            self.repo,
            switch={**evidence, "entries": {"planning-health": {"switched": True}}},
            env={},
            system="Linux",
            machine="x86_64",
            args=["--write-consolidation-map=/tmp/map.json"],
        )
        self.assertEqual(resolved["via"], "python")

    def test_unknown_arguments_fall_back(self) -> None:
        resolved = self.resolve(switch=self.switched, args=None)
        self.assertEqual(resolved["via"], "python")

    def test_switch_data_without_equivalence_evidence_switches_nothing(self) -> None:
        bare = {"entries": self.switched["entries"]}
        resolved = self.resolve(switch=bare)
        self.assertEqual(resolved["via"], "python")

    def test_unbound_tool_always_python(self) -> None:
        contract = next(t for t in registry()["tools"] if t["entry_point"]["type"] == "contract")
        resolved = tool_registry.resolve_entry_point(
            contract, self.repo, switch=self.switched, env={}, system="Linux", machine="x86_64"
        )
        self.assertEqual(resolved["via"], "python")


class SwitchData(unittest.TestCase):
    def test_committed_switch_data_is_well_formed(self) -> None:
        data = tool_registry.load_switch_data(ROOT / tool_registry.SWITCH_REL)
        self.assertIn("entries", data)
        # The evidence the resolver depends on must be on record (F-9/F-4/F-1).
        self.assertTrue(data.get("parity"))
        self.assertTrue(data.get("measured_commit"))
        self.assertTrue((data.get("host") or {}).get("hostname"))
        known = set(tool_registry.GSD_SUBCOMMANDS)
        for name, entry in data["entries"].items():
            self.assertIn(name, known)
            self.assertIsInstance(entry["switched"], bool)
            if entry["switched"]:
                self.assertLess(entry["gsd_ms"], entry["python_ms"])


class MalformedSwitchData(unittest.TestCase):
    def test_resolve_cli_reports_a_malformed_switch_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            switch_dir = repo / "omp-plugin" / "registry"
            switch_dir.mkdir(parents=True)
            (switch_dir / "gsd-switch.json").write_text("{not json", encoding="utf-8")
            out = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "tool_registry.py"),
                    "--repo",
                    str(repo),
                    "--resolve",
                    "harness-drift",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
            self.assertNotIn("Traceback", out.stderr)


class SuiteWithoutBinary(unittest.TestCase):
    def test_resolution_falls_back_for_every_tool(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            for tool in registry()["tools"]:
                resolved = tool_registry.resolve_entry_point(
                    tool, repo, switch={"entries": {}}, env={}, system="Linux", machine="x86_64"
                )
                self.assertEqual(resolved["via"], "python", tool["name"])


if __name__ == "__main__":
    unittest.main()
