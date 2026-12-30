"""Stdlib unittest suite for Core 40 F14/F15 (OTel tracing + SLOs).

Covers omp-plugin/scripts/otel_trace.py: one trace spans a whole
multi-tool run, and injected errors fire the error-budget burn
alert. Import is by path via importlib, mirroring the other suites.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "otel_trace.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("otel_trace_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


otel = _load()
runner = otel.runner
sys.path.insert(0, str(REPO_ROOT / "omp-plugin" / "scripts"))
import lifecycle_fsm  # noqa: E402


class TestOtelTrace(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = runner._fixture_registry()
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        playbooks = self.repo / "plugins/pstack/skills/poteto-mode/playbooks"
        playbooks.mkdir(parents=True)
        (playbooks / "fix.md").write_text("# fix\n", encoding="utf-8")
        (playbooks / "build.md").write_text("# build\n", encoding="utf-8")
        self.ids: list[str] = []
        legs = {
            "alpha fix trace suite": lifecycle_fsm.FIXTURE_LEG,
            "beta build trace suite": "plugins/pstack/skills/poteto-mode/playbooks/build.md",
        }
        for prompt, leg in legs.items():
            _, out = runner.dispatch(self.repo, self.registry, prompt=prompt)
            rid = out["work_order"]["run_id"]
            self.ids.append(rid)
            runner.transition(self.repo, self.registry, rid, "running")
            runner.transition(self.repo, self.registry, rid, "verifying")
            verdict = {
                "leg": leg,
                "result": "pass",
                "checks": [{"name": "tests", "evidence": {"command": "pytest -q", "exit_code": 0}}],
            }
            runner.transition(self.repo, self.registry, rid, "done", verdict=verdict)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_one_trace_spans_multi_tool_run(self) -> None:
        trace = otel.build_trace(self.repo, self.ids)
        self.assertEqual(len({s["trace_id"] for s in trace["spans"]}), 1)
        roots = [s for s in trace["spans"] if s["parent_span_id"] is None]
        self.assertEqual(len(roots), 1)
        span_ids = {s["span_id"] for s in trace["spans"]}
        for span in trace["spans"]:
            if span["parent_span_id"] is not None:
                self.assertIn(span["parent_span_id"], span_ids)
        self.assertTrue(trace["traceparent"].startswith(f"00-{trace['trace_id']}-"))

    def test_trace_is_deterministic(self) -> None:
        self.assertEqual(
            otel.build_trace(self.repo, self.ids)["trace_id"],
            otel.build_trace(self.repo, list(reversed(self.ids)))["trace_id"],
        )

    def test_healthy_store_no_alert(self) -> None:
        report = otel.slo_report(self.repo)
        self.assertFalse(report["alert"])
        self.assertEqual(report["terminal_runs"], 2)

    def test_injected_errors_fire_burn_alert(self) -> None:
        for prompt in ("alpha fix injected failure one", "alpha fix injected failure two"):
            _, out = runner.dispatch(self.repo, self.registry, prompt=prompt)
            rid = out["work_order"]["run_id"]
            runner.transition(self.repo, self.registry, rid, "running")
            runner.transition(self.repo, self.registry, rid, "failed")
        report = otel.slo_report(self.repo)
        self.assertTrue(report["alert"])
        self.assertGreater(report["burn_rate"], 1.0)


if __name__ == "__main__":
    unittest.main()
