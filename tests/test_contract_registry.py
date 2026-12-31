"""Stdlib unittest suite for Core 40 F27 (cross-tool contract registry).

Covers omp-plugin/scripts/contract_registry.py: contracts derived from
the tool registry validate ok against the live tree shape, a missing
entry point is broken and named, external surfaces validate against a
snapshot (tool presence + declared inputs), and a surface with no
snapshot is unverifiable rather than claimed either way.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "contract_registry.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("contract_registry_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


cr = _load()


def _repo(tmp: str) -> Path:
    repo = Path(tmp)
    (repo / "omp-plugin/scripts").mkdir(parents=True)
    (repo / "omp-plugin/scripts/alpha.py").write_text("# alpha\n", encoding="utf-8")
    (repo / "playbooks").mkdir()
    (repo / "playbooks/alpha.md").write_text("# alpha\n", encoding="utf-8")
    return repo


def _contract(tool: str, surface: str, **kw: Any) -> dict[str, Any]:
    return {
        "tool": tool,
        "surface": surface,
        "entry_point": kw.get("entry_point"),
        "state_dir": None,
        "playbooks": kw.get("playbooks", []),
        "required_inputs": kw.get("required_inputs", []),
    }


class TestCoreSurface(unittest.TestCase):
    def test_ok_and_broken(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _repo(tmp)
            ok = cr.validate_contract(
                repo,
                _contract(
                    "alpha", "core", entry_point="omp-plugin/scripts/alpha.py#frag", playbooks=["playbooks/alpha.md"]
                ),
                {},
                registered={"alpha", "beta"},
            )
            self.assertEqual(ok["verdict"], "ok")
            broken = cr.validate_contract(
                repo, _contract("beta", "core", entry_point="omp-plugin/scripts/gone.py"), {}, registered={"beta"}
            )
            self.assertEqual(broken["verdict"], "broken")
            self.assertIn("gone.py", broken["defects"][0])


class TestExternalSurfaces(unittest.TestCase):
    SURFACES = {"substrate": {"tools": [{"name": "steering_list", "inputSchema": {"properties": {"repo_id": {}}}}]}}

    def test_snapshot_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _repo(tmp)
            ok = cr.validate_contract(
                repo,
                _contract("steering_list", "substrate", required_inputs=["repo_id"]),
                self.SURFACES,
            )
            self.assertEqual(ok["verdict"], "ok")
            bad_input = cr.validate_contract(
                repo,
                _contract("steering_list", "substrate", required_inputs=["nope"]),
                self.SURFACES,
            )
            self.assertEqual(bad_input["verdict"], "broken")
            absent = cr.validate_contract(repo, _contract("ghost", "substrate"), self.SURFACES)
            self.assertEqual(absent["verdict"], "broken")

    def test_no_snapshot_is_unverifiable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            row = cr.validate_contract(_repo(tmp), _contract("x", "ultrathink"), {})
            self.assertEqual(row["verdict"], "unverifiable")
            self.assertEqual(row["defects"], [])


class TestCoreGateHardening(unittest.TestCase):
    def test_unregistered_and_escaping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _repo(tmp)
            ghost = cr.validate_contract(repo, _contract("ghost", "core"), {}, registered={"alpha"})
            self.assertEqual(ghost["verdict"], "broken")
            escape = cr.validate_contract(
                repo,
                _contract("alpha", "core", entry_point="../outside.py"),
                {},
                registered={"alpha"},
            )
            self.assertEqual(escape["verdict"], "broken")
            absolute = cr.validate_contract(
                repo,
                _contract("alpha", "core", entry_point="/etc/passwd"),
                {},
                registered={"alpha"},
            )
            self.assertEqual(absolute["verdict"], "broken")

    def test_core_without_registered_set_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _repo(tmp)
            row = cr.validate_contract(repo, _contract("alpha", "core", entry_point="omp-plugin/scripts/alpha.py"), {})
            self.assertEqual(row["verdict"], "broken")
            self.assertIn("registration not verified", row["defects"][0])

    def test_noncore_paths_checked_when_present(self) -> None:
        surfaces = {"swarm": {"tools": [{"name": "gamma", "inputSchema": {"properties": {}}}]}}
        with tempfile.TemporaryDirectory() as tmp:
            repo = _repo(tmp)
            bad = cr.validate_contract(
                repo,
                _contract("gamma", "swarm", entry_point="omp-plugin/scripts/gone.py"),
                surfaces,
            )
            self.assertEqual(bad["verdict"], "broken")
            good = cr.validate_contract(
                repo,
                _contract("gamma", "swarm", entry_point="omp-plugin/scripts/alpha.py"),
                surfaces,
            )
            self.assertEqual(good["verdict"], "ok")

    def test_schemaless_snapshot_entry_is_unverifiable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _repo(tmp)
            row = cr.validate_contract(repo, _contract("bare", "swarm"), {"swarm": {"tools": [{"name": "bare"}]}})
            self.assertEqual(row["verdict"], "unverifiable")

    def test_state_dir_symlink_escape_is_broken(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _repo(tmp)
            with tempfile.TemporaryDirectory() as out_tmp:
                (repo / "linkdir").symlink_to(Path(out_tmp), target_is_directory=True)
                row_in = _contract("alpha", "core", entry_point="omp-plugin/scripts/alpha.py")
                row_in["state_dir"] = "linkdir/state"
                row = cr.validate_contract(repo, row_in, {}, registered={"alpha"})
                self.assertEqual(row["verdict"], "broken")

    def test_registry_string_playbooks_refused(self) -> None:
        with self.assertRaises(cr.ContractError):
            cr.contracts_from_registry(
                {"tools": [{"name": "x", "kind": "gsd", "verification": {"playbooks": "playbooks/a.md"}}]}
            )

    def test_unknown_kind_refused(self) -> None:
        with self.assertRaises(cr.ContractError):
            cr.contracts_from_registry({"tools": [{"name": "x", "kind": "mcp"}]})


class TestRegistryDerivation(unittest.TestCase):
    def test_kinds_map_to_surfaces(self) -> None:
        contracts = cr.contracts_from_registry(cr._fixture_registry())
        by_tool = {c["tool"]: c for c in contracts}
        self.assertEqual(by_tool["alpha"]["surface"], "core")
        self.assertEqual(by_tool["gamma"]["surface"], "swarm")
        with tempfile.TemporaryDirectory() as tmp:
            repo = _repo(tmp)
            result = cr.validate_all(repo, contracts, {}, registered={"alpha", "beta", "gamma"})
            self.assertEqual(result["summary"]["unverifiable"], 1)


if __name__ == "__main__":
    unittest.main()
