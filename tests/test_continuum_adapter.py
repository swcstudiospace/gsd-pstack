"""Stdlib unittest suite for the Core continuum adapter (Wave 3).

Covers omp-plugin/scripts/continuum_adapter.py: the C1 -> kernel
mapping tables (core.md), the kernel-event mapping per transition,
node-id derivation and sanitisation, and the verifying no-op. Pure
python: no plane, no bridge subprocess is touched (mirror calls that
would reach the bridge are not exercised here; CONTINUUM_MIRROR=0
guards the disabled path).

Run: python3 -m unittest tests.test_continuum_adapter
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


adapter = _load("continuum_adapter_under_test", SCRIPTS / "continuum_adapter.py")
runner = _load("runner_under_continuum_test", SCRIPTS / "runner.py")


class StateMapCase(unittest.TestCase):
    def test_c1_vocabulary_maps_exactly(self) -> None:
        self.assertEqual(
            adapter.STATE_MAP,
            {
                "selected": "proposed",
                "running": "active",
                "verifying": "active",
                "done": "landed",
                "blocked": "held",
                "failed": "held",
                "parked-hitl": "gated",
            },
        )

    def test_blocked_is_held_never_terminal(self) -> None:
        # The anti-pattern fix: C1 lists blocked in TERMINAL; the
        # kernel has exactly one terminal state, landed.
        self.assertEqual(adapter.STATE_MAP["blocked"], "held")
        self.assertNotIn("blocked", adapter.STATE_MAP.values())

    def test_c2_superseded_map(self) -> None:
        self.assertEqual(adapter.C2_STATE_MAP["planned"], "proposed")
        self.assertEqual(adapter.C2_STATE_MAP["done"], "landed")
        self.assertEqual(adapter.C2_STATE_MAP["failed"], "held")


class EventMapCase(unittest.TestCase):
    def test_activate(self) -> None:
        self.assertEqual(adapter.kernel_event_for("selected", "running"), {"event": "ACTIVATE"})

    def test_verifying_is_noop_inside_active(self) -> None:
        for before, after in (("running", "verifying"), ("verifying", "running")):
            mapping = adapter.kernel_event_for(before, after)
            self.assertTrue(mapping["noop"])
            self.assertEqual(mapping["why"], "verification is inside active")

    def test_done_is_land_needing_verdict(self) -> None:
        mapping = adapter.kernel_event_for("verifying", "done")
        self.assertEqual(mapping["event"], "LAND")
        self.assertTrue(mapping["needs_verdict"])

    def test_blocked_blocks_failed_holds(self) -> None:
        self.assertEqual(adapter.kernel_event_for("running", "blocked"), {"event": "BLOCK"})
        self.assertEqual(adapter.kernel_event_for("running", "failed"), {"event": "HOLD"})

    def test_park_and_unpark(self) -> None:
        self.assertEqual(adapter.kernel_event_for("running", "parked-hitl"), {"event": "GATE"})
        self.assertEqual(adapter.kernel_event_for("parked-hitl", "running"), {"event": "GATE_APPROVE"})

    def test_unknown_state_rejected(self) -> None:
        with self.assertRaises(ValueError):
            adapter.kernel_event_for("running", "exploded")


class NodeIdCase(unittest.TestCase):
    def test_default_graph_derivation(self) -> None:
        os.environ.pop("CONTINUUM_GRAPH", None)
        self.assertEqual(
            adapter.node_id_for("alpha-fix", "run-20261223T000000Z-ab12cd34"),
            "core-runs/alpha-fix-run-20261223T000000Z-ab12cd34",
        )

    def test_graph_override(self) -> None:
        self.assertEqual(
            adapter.node_id_for("alpha-fix", "run-1", graph="w3-core-conf-x"), "w3-core-conf-x/alpha-fix-run-1"
        )
        with unittest.mock.patch.dict(os.environ, {"CONTINUUM_GRAPH": "env-graph"}):
            self.assertEqual(adapter.node_id_for("t", "r"), "env-graph/t-r")

    def test_sanitisation_removes_dots_and_whitespace(self) -> None:
        self.assertEqual(adapter.sanitise("a.b c\td"), "a-b-c-d")
        node = adapter.node_id_for("my.tool", "run 1.5", graph="g")
        self.assertNotRegex(node, r"[.\s]")
        # Lossy slugs are disambiguated: ids differing only by dots,
        # whitespace or dash runs never collide onto one node.
        self.assertNotEqual(adapter.node_id_for("t", "run.1"), adapter.node_id_for("t", "run-1"))
        self.assertNotEqual(node, adapter.node_id_for("my-tool", "run-1-5", graph="g"))
        self.assertNotEqual(adapter.node_id_for("a/b", "r"), adapter.node_id_for("a-b", "r"))


class MirrorGuardCase(unittest.TestCase):
    def test_mirror_disabled_never_touches_plane(self) -> None:
        with unittest.mock.patch.dict(os.environ, {"CONTINUUM_MIRROR": "0"}):
            result = adapter.mirror_transition("running", "verifying", record={"tool": "t", "run_id": "r"})
            self.assertEqual(result, {"mirrored": False, "disabled": True})

    def test_verifying_mirror_is_noop_without_plane(self) -> None:
        result = adapter.mirror_transition("running", "verifying", record={"tool": "t", "run_id": "r"})
        self.assertFalse(result["mirrored"])
        self.assertTrue(result["noop"])
        self.assertEqual(result["why"], "verification is inside active")


class SlugCase(unittest.TestCase):
    def test_sanitise_strips_slashes_quotes_and_semicolons(self) -> None:
        self.assertEqual(adapter.sanitise("a/b'c;d\\e f.g"), "a-b-c-d-e-f-g")
        node = adapter.node_id_for("t/x", "r/1", graph="g.x y/z")
        self.assertRegex(node, r"^[A-Za-z0-9_-]+/[A-Za-z0-9_-]+$")
        self.assertNotEqual(node, "g-x-y-z/t-x-r-1")
        self.assertNotEqual(adapter.graph_id("bad.graph/x"), adapter.graph_id("bad-graph-x"))


class ParkRefusalCase(unittest.TestCase):
    def test_refused_gate_is_not_mirrored(self) -> None:
        with (
            unittest.mock.patch.object(adapter, "node_state", return_value={"exists": True, "state": "gated"}),
            unittest.mock.patch.object(
                adapter, "_bridge_step", return_value={"mirrored": False, "refused": True, "why": "already gated"}
            ),
        ):
            result = adapter.mirror_park({"run_id": "r1"}, "q?", node_id="g/n1")
        self.assertFalse(result["mirrored"])
        self.assertTrue(result["refused"])


class FlushCase(unittest.TestCase):
    def _write(self, repo: Path, lines: list[str]) -> Path:
        path = Path(repo) / str(adapter.OUTBOX_REL)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
        return path

    def test_torn_and_malformed_lines_do_not_block_later_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            path = self._write(
                repo,
                [
                    '{"op": "transition", "before": "run',
                    json.dumps({"op": "transition"}),
                    json.dumps(
                        {
                            "op": "transition",
                            "before": "running",
                            "after": "verifying",
                            "record": {"tool": "t", "run_id": "r"},
                        }
                    ),
                ],
            )
            result = adapter.flush_outbox(repo)
            self.assertEqual(result, {"replayed": 1, "remaining": 0})
            self.assertFalse(path.exists())

    def test_entry_appended_during_flush_is_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            entry = {
                "op": "transition",
                "before": "running",
                "after": "verifying",
                "record": {"tool": "t", "run_id": "r"},
            }
            path = self._write(repo, [json.dumps(entry)])

            def fake_replay(e: dict[str, Any], r: Path) -> dict[str, Any]:
                adapter._append_outbox(r, entry)
                return {"mirrored": True}

            with unittest.mock.patch.object(adapter, "_replay", fake_replay):
                result = adapter.flush_outbox(repo)
            self.assertEqual(result["remaining"], 1)
            self.assertEqual(path.read_text(encoding="utf-8").count("transition"), 1)

    def test_failed_head_stops_flush_and_preserves_successor(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            e1 = {"op": "transition", "before": "selected", "after": "running", "record": {"tool": "t", "run_id": "r"}}
            e2 = {"op": "transition", "before": "running", "after": "blocked", "record": {"tool": "t", "run_id": "r"}}
            path = self._write(repo, [json.dumps(e1), json.dumps(e2)])
            calls: list[dict[str, Any]] = []

            def fake_replay(e: dict[str, Any], r: Path) -> dict[str, Any]:
                calls.append(e)
                return {"mirrored": False, "error": "transient"}

            with unittest.mock.patch.object(adapter, "_replay", fake_replay):
                result = adapter.flush_outbox(repo)
            self.assertEqual(calls, [e1])
            self.assertEqual(result, {"replayed": 0, "remaining": 2})
            self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 2)


class ResumeAndDisabledCase(unittest.TestCase):
    def test_resume_bridge_failures_return_resumed_false(self) -> None:
        for exc in (adapter.BridgeError("boom"), OSError("no node"), subprocess.TimeoutExpired("node", 30)):
            with (
                self.subTest(exc=type(exc).__name__),
                unittest.mock.patch.object(
                    adapter, "continuum_state_for_run", return_value={"exists": True, "node_id": "g/n", "state": "held"}
                ),
                unittest.mock.patch.object(adapter, "_bridge_step", side_effect=exc),
            ):
                result = adapter.resume_blocked_run(Path("."), "r1")
            self.assertFalse(result["resumed"])

    def test_disabled_state_never_spawns_bridge(self) -> None:
        with (
            unittest.mock.patch.dict(os.environ, {"CONTINUUM_MIRROR": "0"}),
            unittest.mock.patch.object(adapter, "_bridge") as bridge,
        ):
            self.assertTrue(adapter.node_state("g/n").get("disabled"))
            self.assertTrue(adapter.continuum_state_for_run(Path("."), "r1").get("disabled"))
            bridge.assert_not_called()

    def test_unavailable_plane_is_not_outboxed(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            unittest.mock.patch.object(adapter, "_bridge_step", side_effect=adapter.UnavailableError("no plane")),
        ):
            result = adapter.mirror_transition(
                "running", "blocked", record={"tool": "t", "run_id": "r"}, repo=Path(tmp)
            )
        self.assertTrue(result.get("unavailable"))
        self.assertFalse((Path(tmp) / adapter.OUTBOX_REL).exists())


class LandVerdictCase(unittest.TestCase):
    RECORD = {"tool": "t", "run_id": "r1"}
    GOOD = {
        "leg": "leg.md",
        "result": "pass",
        "checks": [{"name": "c", "evidence": {"command": "true", "exit_code": 0}}],
    }

    def test_land_refuses_fail_missing_and_evidencefree_verdicts(self) -> None:
        bad = [
            None,
            {},
            {"leg": "l", "result": "fail", "checks": self.GOOD["checks"]},
            {"leg": "l", "checks": self.GOOD["checks"]},
            {"leg": "l", "result": "pass", "checks": []},
            {"leg": "l", "result": "pass", "checks": [{"name": "c", "evidence": {"command": "x", "exit_code": 1}}]},
            {"leg": "l", "result": "pass", "checks": [{"name": "c", "evidence": {"artefact": "nope.txt"}}]},
        ]
        with (
            unittest.mock.patch.object(adapter, "seed_receipt") as seed,
            unittest.mock.patch.object(adapter, "_bridge_step") as step,
        ):
            for verdict in bad:
                with tempfile.TemporaryDirectory() as tmp:
                    result = adapter.mirror_transition(
                        "verifying", "done", verdict=verdict, record=self.RECORD, repo=Path(tmp)
                    )
                self.assertFalse(result["mirrored"], verdict)
                self.assertTrue(result["refused"], verdict)
            seed.assert_not_called()
            step.assert_not_called()

    def test_land_passing_verdict_mirrors_with_distinct_receipt(self) -> None:
        with (
            unittest.mock.patch.object(adapter, "seed_receipt") as seed,
            unittest.mock.patch.object(adapter, "_bridge_step", return_value={"mirrored": True}),
        ):
            result = adapter.mirror_transition(
                "verifying", "done", verdict=self.GOOD, record=self.RECORD, repo=Path(".")
            )
        self.assertTrue(result["mirrored"])
        seed.assert_called_once()
        rid1 = seed.call_args[0][0]
        rid2, _ = adapter._verdict_receipt({"tool": "other", "run_id": "r1"}, self.GOOD)
        rid3, _ = adapter._verdict_receipt({"tool": "t", "run_id": "r.1"}, self.GOOD)
        self.assertNotEqual(rid1, rid2)
        self.assertNotEqual(rid1, rid3)
        self.assertEqual(seed.call_args[0][2], "pass")

    def test_replay_crafted_land_is_malformed(self) -> None:
        entry = {
            "op": "transition",
            "before": "verifying",
            "after": "done",
            "verdict": {"leg": "l", "result": "fail", "checks": []},
            "record": self.RECORD,
        }
        result = adapter._replay(entry, Path("."))
        self.assertTrue(result["malformed"])


class ContinuumStateLookupCase(unittest.TestCase):
    def _record(self, repo: str, tool: str, run_id: str) -> None:
        path = Path(repo) / ".gsd" / tool / "runs" / f"{run_id}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"tool": tool, "run_id": run_id}), encoding="utf-8")

    def test_glob_metachar_run_id_does_not_match_other_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self._record(tmp, "alpha-fix", "run-1")
            self.assertFalse(adapter.continuum_state_for_run(Path(tmp), "*")["exists"])

    def test_same_run_id_under_two_tools_is_ambiguous(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self._record(tmp, "alpha-fix", "run-1")
            self._record(tmp, "beta-build", "run-1")
            self.assertFalse(adapter.continuum_state_for_run(Path(tmp), "run-1")["exists"])


class RunnerMirrorReportCase(unittest.TestCase):
    """The runner reports the mirror only on a host that has a continuum plane."""

    def _reports(self, kernel_package: Path) -> tuple[dict[str, Any], dict[str, Any]]:
        """The dispatch and transition outputs; a missing bendsql keeps the bridge unspawned."""
        env = {
            "CONTINUUM_MIRROR": "1",
            "CONTINUUM_KERNEL_PACKAGE": str(kernel_package),
            "CONTINUUM_BENDSQL": str(kernel_package / "no-bendsql"),
        }
        registry = runner._fixture_registry()
        tool = registry["tools"][0]
        with tempfile.TemporaryDirectory() as tmp, unittest.mock.patch.dict(os.environ, env):
            repo = Path(tmp)
            for playbook in tool["verification"]["playbooks"]:
                (repo / playbook).parent.mkdir(parents=True, exist_ok=True)
                (repo / playbook).write_text("# leg\n", encoding="utf-8")
            code, dispatched = runner.dispatch(repo, registry, prompt="x", explicit=tool["name"])
            self.assertEqual(code, runner.EXIT_OK, dispatched)
            run_id = dispatched["work_order"]["run_id"]
            code, moved = runner.transition(repo, registry, run_id, "running")
            self.assertEqual(code, runner.EXIT_OK, moved)
        return dispatched, moved

    def test_a_host_without_a_plane_reports_nothing_of_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for out in self._reports(Path(tmp) / "absent"):
                self.assertNotIn("continuum", out)

    def test_a_host_with_a_broken_plane_says_so(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            entry = Path(tmp) / "dist" / "src" / "index.js"
            entry.parent.mkdir(parents=True)
            entry.write_text("", encoding="utf-8")
            for out in self._reports(Path(tmp)):
                self.assertTrue(out["continuum"]["unavailable"], out)


if __name__ == "__main__":
    unittest.main()
