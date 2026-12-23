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
import os
import sys
import unittest
import unittest.mock
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


adapter = _load("continuum_adapter_under_test", SCRIPTS / "continuum_adapter.py")


class StateMapCase(unittest.TestCase):
    def test_c1_vocabulary_maps_exactly(self):
        self.assertEqual(adapter.STATE_MAP, {
            "selected": "proposed",
            "running": "active",
            "verifying": "active",
            "done": "landed",
            "blocked": "held",
            "failed": "held",
            "parked-hitl": "gated",
        })

    def test_blocked_is_held_never_terminal(self):
        # The anti-pattern fix: C1 lists blocked in TERMINAL; the
        # kernel has exactly one terminal state, landed.
        self.assertEqual(adapter.STATE_MAP["blocked"], "held")
        self.assertNotIn("blocked", adapter.STATE_MAP.values())

    def test_c2_superseded_map(self):
        self.assertEqual(adapter.C2_STATE_MAP["planned"], "proposed")
        self.assertEqual(adapter.C2_STATE_MAP["done"], "landed")
        self.assertEqual(adapter.C2_STATE_MAP["failed"], "held")


class EventMapCase(unittest.TestCase):
    def test_activate(self):
        self.assertEqual(adapter.kernel_event_for("selected", "running"),
                         {"event": "ACTIVATE"})

    def test_verifying_is_noop_inside_active(self):
        for before, after in (("running", "verifying"),
                              ("verifying", "running")):
            mapping = adapter.kernel_event_for(before, after)
            self.assertTrue(mapping["noop"])
            self.assertEqual(mapping["why"], "verification is inside active")

    def test_done_is_land_needing_verdict(self):
        mapping = adapter.kernel_event_for("verifying", "done")
        self.assertEqual(mapping["event"], "LAND")
        self.assertTrue(mapping["needs_verdict"])

    def test_blocked_blocks_failed_holds(self):
        self.assertEqual(adapter.kernel_event_for("running", "blocked"),
                         {"event": "BLOCK"})
        self.assertEqual(adapter.kernel_event_for("running", "failed"),
                         {"event": "HOLD"})

    def test_park_and_unpark(self):
        self.assertEqual(adapter.kernel_event_for("running", "parked-hitl"),
                         {"event": "GATE"})
        self.assertEqual(adapter.kernel_event_for("parked-hitl", "running"),
                         {"event": "GATE_APPROVE"})

    def test_unknown_state_rejected(self):
        with self.assertRaises(ValueError):
            adapter.kernel_event_for("running", "exploded")


class NodeIdCase(unittest.TestCase):
    def test_default_graph_derivation(self):
        os.environ.pop("CONTINUUM_GRAPH", None)
        self.assertEqual(adapter.node_id_for("alpha-fix", "run-20261223T000000Z-ab12cd34"),
                         "core-runs/alpha-fix-run-20261223T000000Z-ab12cd34")

    def test_graph_override(self):
        self.assertEqual(
            adapter.node_id_for("alpha-fix", "run-1", graph="w3-core-conf-x"),
            "w3-core-conf-x/alpha-fix-run-1")
        with unittest.mock.patch.dict(os.environ, {"CONTINUUM_GRAPH": "env-graph"}):
            self.assertEqual(adapter.node_id_for("t", "r"), "env-graph/t-r")

    def test_sanitisation_removes_dots_and_whitespace(self):
        self.assertEqual(adapter.sanitise("a.b c\td"), "a-b-c-d")
        node = adapter.node_id_for("my.tool", "run 1.5", graph="g")
        self.assertEqual(node, "g/my-tool-run-1-5")
        self.assertNotRegex(node, r"[.\s]")


class MirrorGuardCase(unittest.TestCase):
    def test_mirror_disabled_never_touches_plane(self):
        with unittest.mock.patch.dict(os.environ, {"CONTINUUM_MIRROR": "0"}):
            result = adapter.mirror_transition(
                "running", "verifying", record={"tool": "t", "run_id": "r"})
            self.assertEqual(result, {"mirrored": False, "disabled": True})

    def test_verifying_mirror_is_noop_without_plane(self):
        result = adapter.mirror_transition(
            "running", "verifying", record={"tool": "t", "run_id": "r"})
        self.assertFalse(result["mirrored"])
        self.assertTrue(result["noop"])
        self.assertEqual(result["why"], "verification is inside active")


if __name__ == "__main__":
    unittest.main()
