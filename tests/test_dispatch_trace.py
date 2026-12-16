"""Stdlib unittest suite for omp-plugin/scripts/dispatch_trace.py.

The fixtures are REAL fan-out artefacts: ``fanout_dispatch.dispatch`` runs
against a temp repo, so the trace is checked against exactly what the
dispatch chain persists (manifest, run records, kickoffs, briefs).
No network, no clock dependence, no writes outside temp dirs.

Run: python3 -m unittest tests.test_dispatch_trace
"""

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


dt = _load("dispatch_trace_under_test", "dispatch_trace.py")
fd = _load("fanout_dispatch_for_trace_tests", "fanout_dispatch.py")


def fixture_registry():
    def tool(name, playbook):
        return {
            "name": name, "kind": "task", "suite_entry": None,
            "workflow": f"{name} workflow", "subagent": "single worker",
            "skills": [], "cues": [[rf"\b{name.replace('-', ' ')}\b", 5]],
            "verification": {"playbooks": [playbook], "artefacts": [],
                             "done_check": f"{name} done", "ww_task": None},
            "termination": f"{name} terminates", "failure": f"{name} parks",
            "coverage": "covered",
            "entry_point": {"type": "contract",
                            "ref": "omp-plugin/docs/command-suite.md"},
            "state_dir": f".gsd/{name}",
        }
    pb = "plugins/pstack/skills/poteto-mode/playbooks/"
    return {"registry_version": 1, "tools": [
        tool("alpha-fix", pb + "bug-fix.md"),
        tool("beta-build", pb + "feature.md"),
        tool("gamma-watch", pb + "babysit.md"),
        tool("workbook-select", "omp-plugin/docs/workbook-routing.md"),
    ]}


class TraceCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name).resolve()
        for wb in ("bug-fix", "feature", "babysit"):
            p = self.repo / "plugins/pstack/skills/poteto-mode/playbooks" / f"{wb}.md"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f"### {wb}\n\n1. Do the {wb} step.\n", encoding="utf-8")
        code, self.out = fd.dispatch(self.repo, fixture_registry(), {
            "goal": "trace me", "units": [
                {"id": "u1", "task": "alpha fix the crash", "verify": "exit 0"},
                {"id": "u2", "task": "beta build the feature", "verify": "exit 0"},
                {"id": "u3", "task": "gamma watch the pr", "verify": "exit 0"},
                {"id": "u4", "task": "zzz nothing matches at all"},
            ]})
        self.manifest_path = (self.repo / ".gsd" / "fanout-dispatch"
                              / self.out["fanout_id"] / "manifest.json")

    def trace(self):
        return dt.collect(self.repo)


class TestInvariants(TraceCase):
    def test_real_fanout_is_clean_and_distinct(self):
        trace = self.trace()
        fan = trace["fanouts"][0]
        self.assertEqual(trace["problems"], [])
        self.assertTrue(all(fan["invariants"].values()))
        self.assertEqual(trace["totals"]["bound"], 3)
        self.assertEqual(trace["totals"]["subcommands"], 3)
        self.assertEqual(trace["totals"]["workbooks"], 3)
        self.assertEqual(fan["parked"], 1)
        self.assertEqual([u["run_status"] for u in fan["units"][:3]],
                         ["selected"] * 3)

    def test_join_outcome_is_visible(self):
        results = {"fanout_id": self.out["fanout_id"], "results": [
            {"id": u["id"], "verdict": {
                "leg": u["workbook"], "result": "pass",
                "checks": [{"name": "v", "evidence": {
                    "command": "exit 0", "exit_code": 0}}]}}
            for u in self.out["units"] if u["status"] == "bound"]}
        code, _ = fd.join(self.repo, fixture_registry(),
                          self.out["fanout_id"], results)
        self.assertEqual(code, 0)
        units = self.trace()["fanouts"][0]["units"]
        self.assertEqual([u["run_status"] for u in units[:3]], ["done"] * 3)
        self.assertEqual([u["verdict"] for u in units[:3]], ["pass"] * 3)
        self.assertEqual([u["transitions"] for u in units[:3]], [4] * 3)

    def test_missing_run_record_is_a_problem(self):
        run = self.out["units"][0]
        (self.repo / ".gsd" / run["tool"] / "runs" / f"{run['run_id']}.json").unlink()
        trace = self.trace()
        self.assertFalse(trace["fanouts"][0]["invariants"]["runs_recorded"])
        self.assertTrue(any("run record missing" in p for p in trace["problems"]))

    def test_broken_kickoff_contract_is_a_problem(self):
        kick = self.repo / self.out["units"][1]["kickoff"]
        kick.write_text("Do whatever.\n" + kick.read_text(encoding="utf-8"),
                        encoding="utf-8")
        fan = self.trace()["fanouts"][0]
        self.assertFalse(fan["invariants"]["kickoff_contract"])

    def test_brief_carrying_a_second_workbook_is_a_problem(self):
        brief = self.repo / self.out["units"][0]["assignment"]
        other = (self.repo / self.out["units"][1]["workbook"]).read_text(
            encoding="utf-8")
        brief.write_text(brief.read_text(encoding="utf-8") + "\n" + other,
                         encoding="utf-8")
        fan = self.trace()["fanouts"][0]
        self.assertFalse(fan["invariants"]["workbook_verbatim"])
        self.assertTrue(any("also carries workbook" in p for p in fan["problems"]))

    def test_shared_subcommand_and_workbook_are_flagged(self):
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        manifest["units"][1]["tool"] = manifest["units"][0]["tool"]
        manifest["units"][1]["workbook"] = manifest["units"][0]["workbook"]
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        inv = self.trace()["fanouts"][0]["invariants"]
        self.assertFalse(inv["distinct_subcommands"])
        self.assertFalse(inv["distinct_workbooks"])


class TestUntrustedManifest(TraceCase):
    def test_duplicate_unit_ids_are_a_breach_and_cannot_mask_a_workbook(self):
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        for unit in manifest["units"]:
            unit["id"] = "same"
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        brief = self.repo / self.out["units"][0]["assignment"]
        other = (self.repo / self.out["units"][1]["workbook"]).read_text(
            encoding="utf-8")
        brief.write_text(brief.read_text(encoding="utf-8") + "\n" + other,
                         encoding="utf-8")
        fan = self.trace()["fanouts"][0]
        self.assertFalse(fan["invariants"]["unique_unit_ids"])
        self.assertFalse(fan["invariants"]["workbook_verbatim"])
        self.assertTrue(any("reuses a unit id" in p for p in fan["problems"]))
        self.assertTrue(any("also carries workbook" in p for p in fan["problems"]))

    def test_path_escape_and_bad_ids_never_read_outside_repo(self):
        secret = self.repo.parent / "outside-secret.txt"
        secret.write_text(dt.KICKOFF_LINE1 + "\n", encoding="utf-8")
        self.addCleanup(lambda: secret.unlink())
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        manifest["units"][0]["kickoff"] = "../outside-secret.txt"
        manifest["units"][0]["run_id"] = "../../../etc/passwd"
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        unit = self.trace()["fanouts"][0]["units"][0]
        self.assertFalse(unit["kickoff_ok"])
        self.assertEqual(unit["run_status"], "missing")

    def test_corrupt_manifest_is_a_problem_not_a_traceback(self):
        self.manifest_path.write_text("{not json", encoding="utf-8")
        trace = self.trace()
        self.assertEqual(trace["fanouts"], [])
        self.assertEqual(len(trace["problems"]), 1)


class TestRendering(TraceCase):
    def test_html_escapes_untrusted_values_and_has_no_script(self):
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        manifest["goal"] = "<script>alert(1)</script>"
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        page = dt.render_html(self.trace())
        self.assertNotIn("<script", page)
        self.assertIn("&lt;script&gt;", page)
        for tool in ("alpha-fix", "beta-build", "gamma-watch"):
            self.assertIn(tool, page)

    def test_control_sequences_never_reach_the_terminal_or_page(self):
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        manifest["goal"] = "\x1b[2J\x1b]8;;http://x\x07spoof\r"
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        trace = self.trace()
        for text in (dt.render_tui(trace, color=False), dt.render_html(trace)):
            for ch in ("\x1b", "\x07", "\r"):
                self.assertNotIn(ch, text)
        self.assertIn("spoof", dt.render_tui(trace, color=False))

    def test_tui_lists_each_subcommand_and_workbook(self):
        text = dt.render_tui(self.trace(), color=False)
        self.assertNotIn("\x1b[", text)
        for tool in ("alpha-fix", "beta-build", "gamma-watch"):
            self.assertIn(tool, text)
        self.assertIn("bug-fix.md", text)
        self.assertIn("parked", text)


class TestCli(TraceCase):
    def run_cli(self, *argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = dt.main(["--repo", str(self.repo), *argv])
        return code, buf.getvalue()

    def test_clean_trace_exits_zero_with_json(self):
        code, text = self.run_cli("json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(text)["totals"]["bound"], 3)

    def test_breach_exits_one(self):
        run = self.out["units"][0]
        (self.repo / ".gsd" / run["tool"] / "runs" / f"{run['run_id']}.json").unlink()
        code, _ = self.run_cli("tui", "--no-color")
        self.assertEqual(code, 1)

    def test_out_writes_file_and_leaves_state_untouched(self):
        before = sorted(str(p) for p in (self.repo / ".gsd").rglob("*"))
        out = self.repo / "report" / "trace.html"
        code, text = self.run_cli("html", "--out", str(out))
        self.assertEqual(code, 0)
        self.assertEqual(text, "")
        self.assertTrue(out.read_text(encoding="utf-8").startswith("<!doctype html>"))
        self.assertEqual(before,
                         sorted(str(p) for p in (self.repo / ".gsd").rglob("*")))

    def test_self_test_passes(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(dt.main(["--self-test"]), 0)


if __name__ == "__main__":
    unittest.main()
