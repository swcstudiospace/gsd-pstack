"""v20 phase 83: core contract spine (exit table, envelope, routes, secret scan)."""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "omp-plugin" / "scripts"


def load(name):
    spec = importlib.util.spec_from_file_location(f"cc_{name}", SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


cc = load("core_contract")

SECRET = "ghp_" + "A" * 30
CANARY = "CANARY-" + "B" * 12


class GoldenTableTests(unittest.TestCase):
    def test_exit_table_is_frozen(self):
        expected = {
            "preflight": {0: "ok", 1: "findings", 2: "usage"},
            "skill_chains": {0: "ok", 1: "findings", 2: "usage",
                             3: "skill_failed", 4: "workbook_failed",
                             5: "verification_failed", 6: "chain_error"},
            "agentic_verify": {0: "ok", 1: "findings", 2: "usage",
                               3: "blocked", 5: "verification_failed"},
            "issue_sync": {0: "ok", 1: "findings", 2: "usage", 3: "degraded"},
            "hitl_queue": {0: "ok", 1: "findings", 2: "usage", 3: "blocked"},
            "pr_merge": {0: "ok", 1: "findings", 2: "usage"},
            "phase_loop": {0: "ok", 1: "findings", 2: "usage",
                           3: "skill_failed", 4: "workbook_failed",
                           5: "verification_failed", 6: "chain_error"},
            "poteto_flow": {0: "ok", 1: "findings", 2: "usage",
                            3: "blocked", 5: "verification_failed"},
        }
        self.assertEqual(cc.MODULE_EXITS, expected)

    def test_every_module_has_ok_findings_usage(self):
        for name, table in cc.MODULE_EXITS.items():
            self.assertEqual((table.get(0), table.get(1), table.get(2)),
                             ("ok", "findings", "usage"), name)

    def test_outcomes_routes_and_classes_are_complete(self):
        self.assertEqual(set(cc.ROUTES), set(cc.OUTCOMES))
        self.assertEqual(set(cc.OUTCOME_CLASS) | {"ok"}, set(cc.OUTCOMES))
        for outcome, failure_class in cc.OUTCOME_CLASS.items():
            self.assertIn(failure_class, cc.FAILURE_CLASSES, outcome)

    def test_module_outcome_and_envelope(self):
        self.assertEqual(cc.module_outcome("pr_merge", 1), "findings")
        env = cc.module_envelope("agentic_verify", 5, phase_key="83-x")
        self.assertEqual(env["outcome"], "verification_failed")
        self.assertEqual(env["error_class"], "deterministic")
        self.assertEqual(env["phase_key"], "83-x")
        with self.assertRaises(cc.ContractError):
            cc.module_outcome("pr_merge", 9)
        with self.assertRaises(cc.ContractError):
            cc.module_outcome("nope", 0)

    def test_module_envelopes_validate_for_every_code(self):
        for name, table in cc.MODULE_EXITS.items():
            for code in table:
                env = cc.module_envelope(name, code)
                self.assertEqual(cc.validate_envelope(env), [], (name, code))


class EnvelopeTests(unittest.TestCase):
    def test_ok_requires_zero_and_null_error_class(self):
        ok = cc.envelope("demo", 0, "ok")
        self.assertIsNone(ok["error_class"])
        self.assertEqual(cc.validate_envelope(ok), [])
        with self.assertRaises(cc.ContractError):
            cc.envelope("demo", 0, "ok", error_class="transient")
        with self.assertRaises(cc.ContractError):
            cc.envelope("demo", 1, "ok")

    def test_non_ok_requires_known_error_class(self):
        with self.assertRaises(cc.ContractError):
            cc.envelope("demo", 1, "findings")
        with self.assertRaises(cc.ContractError):
            cc.envelope("demo", 1, "findings", error_class="bogus")
        env = cc.envelope("demo", 5, "verification_failed",
                          error_class="deterministic", claim_id="V-01")
        self.assertEqual(env["claim_id"], "V-01")

    def test_reserved_field_is_refused(self):
        with self.assertRaises(cc.ContractError):
            cc.envelope("demo", 0, "ok", schema_version=2)

    def test_validate_envelope_shape(self):
        self.assertEqual(cc.validate_envelope([]), ["envelope must be a JSON object"])
        findings = cc.validate_envelope({"schema_version": 2, "command": "",
                                         "outcome": "nope", "exit_code": True,
                                         "error_class": "x"})
        self.assertGreaterEqual(len(findings), 4)

    def test_unknown_outcome_failure_class_raises(self):
        with self.assertRaises(cc.ContractError):
            cc.failure_class_for_outcome("nope")
        self.assertIsNone(cc.failure_class_for_outcome("ok"))


class RouteTests(unittest.TestCase):
    def test_transient_retries_bounded(self):
        route = cc.route_for_failure("transient")
        self.assertEqual(route, {"failure_class": "transient", "route": "retry",
                                 "max_attempts": 3})

    def test_deterministic_escalates_with_evidence(self):
        route = cc.route_for_failure("deterministic")
        self.assertEqual(route["route"], "escalate")
        self.assertTrue(route["evidence_required"])

    def test_blocked_and_config(self):
        self.assertEqual(cc.route_for_failure("blocked_on_human")["route"], "hitl")
        self.assertEqual(cc.route_for_failure("config")["route"], "preflight_stop")

    def test_route_is_a_copy(self):
        route = cc.route_for_failure("transient")
        route["max_attempts"] = 99
        self.assertEqual(cc.FAILURE_CLASSES["transient"]["max_attempts"], 3)

    def test_unknown_class_raises(self):
        with self.assertRaises(cc.ContractError):
            cc.route_for_failure("nope")


class SecretScanTests(unittest.TestCase):
    def test_find_secrets_never_echoes_the_value(self):
        text = f"line one\ntoken {SECRET}\n"
        hits = cc.find_secrets(text)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["kind"], "github_token")
        self.assertEqual(hits[0]["offset"], text.index(SECRET))
        self.assertNotIn(SECRET, json.dumps(hits))

    def test_canary_hit_reports_each_occurrence(self):
        text = f"{CANARY} then {CANARY}"
        hits = cc.find_secrets(text, canary=CANARY)
        self.assertEqual([hit["kind"] for hit in hits], ["canary", "canary"])
        self.assertNotIn(CANARY, json.dumps(hits))

    def test_clean_text_has_no_hits(self):
        self.assertEqual(cc.find_secrets("nothing secret here"), [])

    def test_scan_paths_reports_file_kind_and_offset(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dirty = root / "dirty.txt"
            dirty.write_text(f"x {SECRET} {CANARY}\n", encoding="utf-8")
            clean = root / "clean.txt"
            clean.write_text("ok\n", encoding="utf-8")
            findings = cc.scan_paths([dirty, clean], canary=CANARY)
            self.assertEqual(len(findings), 2)
            self.assertTrue(all(str(dirty) in line for line in findings))
            self.assertTrue(any("github_token" in line for line in findings))
            self.assertTrue(any("canary" in line for line in findings))
            for line in findings:
                self.assertNotIn(SECRET, line)
                self.assertNotIn(CANARY, line)
            missing = cc.scan_paths([root / "nope.txt"])
            self.assertEqual(len(missing), 1)
            self.assertIn("not a readable file", missing[0])

    def test_redact_masks_patterns_and_canary(self):
        text = f"a {SECRET} b {CANARY} c"
        out = cc.redact(text, canary=CANARY)
        self.assertNotIn(SECRET, out)
        self.assertNotIn(CANARY, out)
        self.assertIn("[redacted:github_token]", out)
        self.assertIn("[redacted:canary]", out)

    def test_find_secrets_rejects_non_text(self):
        with self.assertRaises(cc.ContractError):
            cc.find_secrets(123)  # type: ignore[arg-type]


class CliTests(unittest.TestCase):
    def test_table_command(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cc.main(["table"])
        self.assertEqual(code, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["module_exits"]["poteto_flow"]["5"],
                         "verification_failed")

    def test_envelope_command_and_usage_error(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cc.main(["envelope", "--command", "preflight", "--exit", "0",
                            "--outcome", "ok"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(buf.getvalue())["outcome"], "ok")
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cc.main(["envelope", "--command", "preflight", "--exit", "1",
                            "--outcome", "ok"])
        self.assertEqual(code, 2)

    def test_scan_command_exit_codes(self):
        import io
        from contextlib import redirect_stdout
        with tempfile.TemporaryDirectory() as tmp:
            dirty = Path(tmp) / "dirty.txt"
            dirty.write_text(f"{SECRET}\n", encoding="utf-8")
            clean = Path(tmp) / "clean.txt"
            clean.write_text("ok\n", encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = cc.main(["scan", str(dirty)])
            self.assertEqual(code, 1)
            self.assertNotIn(SECRET, buf.getvalue())
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = cc.main(["scan", str(clean)])
            self.assertEqual(code, 0)
            self.assertTrue(json.loads(buf.getvalue())["clean"])

    def test_no_command_is_usage_error(self):
        self.assertEqual(cc.main([]), 2)

    def test_self_test(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cc.main(["--self-test"])
        self.assertEqual(code, 0)
        self.assertEqual(buf.getvalue().strip(), "ok")


if __name__ == "__main__":
    unittest.main()
