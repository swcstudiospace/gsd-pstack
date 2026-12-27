"""v20 phase 83: core contract spine (exit table, envelope, routes, secret scan)."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "omp-plugin" / "scripts"


def load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"cc_{name}", SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    import core_contract as cc
else:
    cc = load("core_contract")

SECRET = "ghp_" + "A" * 30
CANARY = "CANARY-" + "B" * 12


class GoldenTableTests(unittest.TestCase):
    def test_exit_table_is_frozen(self) -> None:
        expected = {
            "preflight": {0: "ok", 1: "findings", 2: "usage"},
            "skill_chains": {
                0: "ok",
                1: "findings",
                2: "usage",
                3: "skill_failed",
                4: "workbook_failed",
                5: "verification_failed",
                6: "chain_error",
            },
            "agentic_verify": {0: "ok", 1: "findings", 2: "usage", 3: "blocked", 5: "verification_failed"},
            "issue_sync": {0: "ok", 1: "findings", 2: "usage", 3: "degraded"},
            "hitl_queue": {0: "ok", 1: "findings", 2: "usage", 3: "blocked"},
            "pr_merge": {0: "ok", 1: "findings", 2: "usage"},
            "phase_loop": {
                0: "ok",
                1: "findings",
                2: "usage",
                3: "skill_failed",
                4: "workbook_failed",
                5: "verification_failed",
                6: "chain_error",
            },
            "poteto_flow": {0: "ok", 1: "findings", 2: "usage", 3: "blocked", 5: "verification_failed"},
        }
        self.assertEqual(cc.MODULE_EXITS, expected)

    def test_every_module_has_ok_findings_usage(self) -> None:
        for name, table in cc.MODULE_EXITS.items():
            self.assertEqual((table.get(0), table.get(1), table.get(2)), ("ok", "findings", "usage"), name)

    def test_outcomes_routes_and_classes_are_complete(self) -> None:
        self.assertEqual(set(cc.ROUTES), set(cc.OUTCOMES))
        self.assertEqual(set(cc.OUTCOME_CLASS) | {"ok"}, set(cc.OUTCOMES))
        for outcome, failure_class in cc.OUTCOME_CLASS.items():
            self.assertIn(failure_class, cc.FAILURE_CLASSES, outcome)

    def test_module_outcome_and_envelope(self) -> None:
        self.assertEqual(cc.module_outcome("pr_merge", 1), "findings")
        env = cc.module_envelope("agentic_verify", 5, phase_key="83-x")
        self.assertEqual(env["outcome"], "verification_failed")
        self.assertEqual(env["error_class"], "deterministic")
        self.assertEqual(env["phase_key"], "83-x")
        with self.assertRaises(cc.ContractError):
            cc.module_outcome("pr_merge", 9)
        with self.assertRaises(cc.ContractError):
            cc.module_outcome("nope", 0)

    def test_module_envelopes_validate_for_every_code(self) -> None:
        for name, table in cc.MODULE_EXITS.items():
            for code in table:
                env = cc.module_envelope(name, code)
                self.assertEqual(cc.validate_envelope(env), [], (name, code))


class EnvelopeTests(unittest.TestCase):
    def test_ok_requires_zero_and_null_error_class(self) -> None:
        ok = cc.envelope("demo", 0, "ok")
        self.assertIsNone(ok["error_class"])
        self.assertEqual(cc.validate_envelope(ok), [])
        with self.assertRaises(cc.ContractError):
            cc.envelope("demo", 0, "ok", error_class="transient")
        with self.assertRaises(cc.ContractError):
            cc.envelope("demo", 1, "ok")

    def test_non_ok_requires_known_error_class(self) -> None:
        with self.assertRaises(cc.ContractError):
            cc.envelope("demo", 1, "findings")
        with self.assertRaises(cc.ContractError):
            cc.envelope("demo", 1, "findings", error_class="bogus")
        env = cc.envelope("demo", 5, "verification_failed", error_class="deterministic", claim_id="V-01")
        self.assertEqual(env["claim_id"], "V-01")

    def test_reserved_field_is_refused(self) -> None:
        with self.assertRaises(cc.ContractError):
            cc.envelope("demo", 0, "ok", schema_version=2)

    def test_validate_envelope_shape(self) -> None:
        self.assertEqual(cc.validate_envelope([]), ["envelope must be a JSON object"])
        findings = cc.validate_envelope(
            {"schema_version": 2, "command": "", "outcome": "nope", "exit_code": True, "error_class": "x"}
        )
        self.assertGreaterEqual(len(findings), 4)

    def test_unknown_outcome_failure_class_raises(self) -> None:
        with self.assertRaises(cc.ContractError):
            cc.failure_class_for_outcome("nope")
        self.assertIsNone(cc.failure_class_for_outcome("ok"))


class RouteTests(unittest.TestCase):
    def test_transient_retries_bounded(self) -> None:
        route = cc.route_for_failure("transient")
        self.assertEqual(route, {"failure_class": "transient", "route": "retry", "max_attempts": 3})

    def test_deterministic_escalates_with_evidence(self) -> None:
        route = cc.route_for_failure("deterministic")
        self.assertEqual(route["route"], "escalate")
        self.assertTrue(route["evidence_required"])

    def test_blocked_and_config(self) -> None:
        self.assertEqual(cc.route_for_failure("blocked_on_human")["route"], "hitl")
        self.assertEqual(cc.route_for_failure("config")["route"], "preflight_stop")

    def test_route_is_a_copy(self) -> None:
        route = cc.route_for_failure("transient")
        route["max_attempts"] = 99
        self.assertEqual(cc.FAILURE_CLASSES["transient"]["max_attempts"], 3)

    def test_unknown_class_raises(self) -> None:
        with self.assertRaises(cc.ContractError):
            cc.route_for_failure("nope")


class SecretScanTests(unittest.TestCase):
    def test_find_secrets_never_echoes_the_value(self) -> None:
        text = f"line one\ntoken {SECRET}\n"
        hits = cc.find_secrets(text)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["kind"], "github_token")
        self.assertEqual(hits[0]["offset"], text.index(SECRET))
        self.assertNotIn(SECRET, json.dumps(hits))

    def test_canary_hit_reports_each_occurrence(self) -> None:
        text = f"{CANARY} then {CANARY}"
        hits = cc.find_secrets(text, canary=CANARY)
        self.assertEqual([hit["kind"] for hit in hits], ["canary", "canary"])
        self.assertNotIn(CANARY, json.dumps(hits))

    def test_clean_text_has_no_hits(self) -> None:
        self.assertEqual(cc.find_secrets("nothing secret here"), [])

    def test_scan_paths_reports_file_kind_and_offset(self) -> None:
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

    def test_redact_masks_patterns_and_canary(self) -> None:
        text = f"a {SECRET} b {CANARY} c"
        out = cc.redact(text, canary=CANARY)
        self.assertNotIn(SECRET, out)
        self.assertNotIn(CANARY, out)
        self.assertIn("[redacted:github_token]", out)
        self.assertIn("[redacted:canary]", out)

    def test_find_secrets_rejects_non_text(self) -> None:
        with self.assertRaises(cc.ContractError):
            cc.find_secrets(123)  # type: ignore[arg-type]


class CliTests(unittest.TestCase):
    def test_table_command(self) -> None:
        import io
        from contextlib import redirect_stdout

        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cc.main(["table"])
        self.assertEqual(code, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["module_exits"]["poteto_flow"]["5"], "verification_failed")

    def test_envelope_command_and_usage_error(self) -> None:
        import io
        from contextlib import redirect_stdout

        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cc.main(["envelope", "--command", "preflight", "--exit", "0", "--outcome", "ok"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(buf.getvalue())["outcome"], "ok")
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cc.main(["envelope", "--command", "preflight", "--exit", "1", "--outcome", "ok"])
        self.assertEqual(code, 2)

    def test_scan_command_exit_codes(self) -> None:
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

    def test_no_command_is_usage_error(self) -> None:
        self.assertEqual(cc.main([]), 2)

    def test_self_test(self) -> None:
        import io
        from contextlib import redirect_stdout

        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cc.main(["--self-test"])
        self.assertEqual(code, 0)
        self.assertEqual(buf.getvalue().strip(), "ok")


class ReviewFixTests(unittest.TestCase):
    def test_error_class_must_pair_with_outcome(self) -> None:
        with self.assertRaises(cc.ContractError):
            cc.envelope("demo", 1, "blocked", error_class="transient")

    def test_module_exit_must_match_module_table(self) -> None:
        with self.assertRaises(cc.ContractError):
            cc.envelope("preflight", 3, "blocked", error_class="blocked_on_human")

    def test_schema_version_bool_is_rejected(self) -> None:
        env = cc.envelope("demo", 0, "ok")
        env["schema_version"] = True
        self.assertTrue(cc.validate_envelope(env))

    def test_unhashable_inputs_raise_contract_error(self) -> None:
        with self.assertRaises(cc.ContractError):
            cc.route_for_failure([])  # type: ignore[arg-type]
        with self.assertRaises(cc.ContractError):
            cc.module_outcome([], 0)  # type: ignore[arg-type]
        self.assertTrue(
            cc.validate_envelope(
                {"schema_version": 1, "command": "demo", "outcome": "findings", "exit_code": 1, "error_class": []}
            )
        )

    def test_empty_canary_is_rejected(self) -> None:
        with self.assertRaises(cc.ContractError):
            cc.find_secrets("text", canary="")
        with self.assertRaises(cc.ContractError):
            cc.redact("text", canary="")

    def test_private_key_block_is_redacted_whole(self) -> None:
        head = "-----BEGIN " + "RSA " + "PRIVATE KEY-----"
        tail = "-----END " + "RSA " + "PRIVATE KEY-----"
        block = head + "\nMIIEowIBAAKCAQEA1234567890secretbody\n" + tail
        out = cc.redact(f"key: {block}\n")
        self.assertNotIn("MIIEowIBAAKCAQEA1234567890secretbody", out)
        self.assertNotIn("END RSA PRIVATE KEY", out)
        self.assertIn("[redacted:private_key]", out)

    def test_pgp_private_key_block_is_redacted_whole(self) -> None:
        head = "-----BEGIN " + "PGP PRIVATE KEY BLOCK-----"
        tail = "-----END " + "PGP PRIVATE KEY BLOCK-----"
        out = cc.redact(f"key: {head}\nlQOYBGsecretbody\n{tail} after\n")
        self.assertEqual(out, "key: [redacted:private_key] after\n")

    def test_truncated_encrypted_and_short_final_keys_scrubbed_whole(self) -> None:
        dash = "-" * 5
        head = dash + "BEGIN " + "PRIVATE KEY" + dash
        body = "MIIEow" + "c" * 58
        encrypted = (
            f"{head}\nProc-Type: 4,ENCRYPTED\nDEK-Info: AES-256-CBC,0123456789ABCDEF\n\n{body}\n{body}\nabcd1234"
        )
        for text in (encrypted, f"{head}\nabcd1234", f"{head}\n{body}\n{body}"):
            with self.subTest(text=text[:40]):
                self.assertEqual(cc.scrub(f"before {text}"), "before [redacted]")
                self.assertEqual(cc.find_secrets(cc.scrub(text)), [])
                self.assertEqual(cc.find_secrets(cc.redact(text)), [])

    def test_truncated_json_escaped_key_body_does_not_survive(self) -> None:
        dash = "-" * 5
        head = dash + "BEGIN " + "PRIVATE KEY" + dash
        body = "MIIEow" + "c" * 58
        # json.dumps turns newlines into literal backslash-n; no END marker.
        text = json.dumps({"key": f"{head}\n{body}\n{body}\nabcd1234"})
        for out in (cc.scrub(text), cc.redact(text)):
            self.assertNotIn(body, out)
            self.assertNotIn("abcd1234", out)

    def test_jwt_short_and_empty_signature_and_boundaries(self) -> None:
        head_part = "eyJ" + "a" * 12
        payload = "b" * 12
        for token in (f"{head_part}.{payload}.", f"{head_part}.{payload}.abcd"):
            self.assertEqual([hit["kind"] for hit in cc.find_secrets(token)], ["jwt"])
        base = f"{head_part}.{payload}.cccc"
        for token in (f"{base}.extra", f"{base}..dddd.eeee"):
            with self.subTest(token=token):
                self.assertEqual(cc.scrub(f"before x{token}"), "before x[redacted]")

    def test_every_secret_kind_is_found_and_scrubbed(self) -> None:
        dash = "-" * 5
        head = dash + "BEGIN " + "PRIVATE KEY" + dash
        tail = dash + "END " + "PRIVATE KEY" + dash
        body = "MIIEow" + "c" * 40
        samples = [
            ("github_token", "ghp_" + "a" * 36),
            ("github_pat", "github_pat_" + "a" * 36),
            ("api_key_sk", "sk-" + "a" * 24),
            ("aws_access_key", "AKIA" + "A" * 16),
            ("aws_access_key", "ASIA" + "A" * 16),
            ("slack_token", "xox" + "b-" + "1" * 12),
            ("private_key", f"{head}\n{body}\n{body}\n{tail}"),
            ("private_key", f"{head}\n{body}\n{body}"),
            ("jwt", ".".join(["eyJ" + "a" * 12, "b" * 12, "c" * 12])),
            ("bearer_token", "Bearer " + "d" * 24),
        ]
        self.assertEqual({kind for kind, _ in samples}, {kind for kind, _ in cc.SECRET_PATTERNS})
        for kind, secret in samples:
            with self.subTest(kind=kind, lines=secret.count("\n") + 1):
                text = f"before {secret}"
                self.assertEqual([hit["kind"] for hit in cc.find_secrets(text)], [kind])
                self.assertEqual(cc.scrub(text), "before [redacted]")
                self.assertEqual(cc.scrub(text, "<x>"), "before <x>")

    def test_bearer_is_case_insensitive(self) -> None:
        text = "authorization: bearer " + "A" * 30
        hits = cc.find_secrets(text)
        self.assertTrue(any(hit["kind"] == "bearer_token" for hit in hits))
        self.assertNotIn("A" * 30, cc.redact(text))

    def test_bearer_boundary_is_ascii(self) -> None:
        token = "bearer " + "d" * 24
        self.assertEqual(cc.scrub("é" + token), "é[redacted]")
        self.assertEqual(cc.scrub("x_" + token), "x_" + token)

    def test_canary_overlap_reported_once(self) -> None:
        hits = cc.find_secrets("AAAA", canary="AA")
        self.assertEqual([hit["offset"] for hit in hits], [0, 2])

    def test_redact_masks_canary_formed_by_masking(self) -> None:
        canary = "t=[redacted:github_token]"
        self.assertEqual(cc.redact(f"a t={SECRET} b", canary=canary), "a [redacted:canary] b")

    def test_redact_withholds_text_when_the_marker_contains_the_canary(self) -> None:
        self.assertEqual(cc.redact("a canary", canary="a"), "[redacted:unstable]")

    def test_unstable_scrub_never_returns_the_caller_marker(self) -> None:
        secret = "Bearer " + "d" * 24
        # Every pass re-matches the marker's own prefix, so the text never settles.
        self.assertEqual(cc.scrub(secret, secret + " x"), "[redacted:unstable]")

    def test_redact_masks_canary_inside_a_secret(self) -> None:
        canary = "ghp_" + "A" * 30
        out = cc.redact(f"t={canary}", canary=canary)
        self.assertNotIn("A" * 30, out)


class SiblingDriftTests(unittest.TestCase):
    CONST_OUTCOME = {
        "EXIT_OK": "ok",
        "EXIT_FINDINGS": "findings",
        "EXIT_USAGE": "usage",
        "EXIT_SKILL": "skill_failed",
        "EXIT_WORKBOOK": "workbook_failed",
        "EXIT_VERIFICATION": "verification_failed",
        "EXIT_CHAIN": "chain_error",
        "EXIT_BLOCKED": "blocked",
        "EXIT_DEGRADED": "degraded",
        "EXIT_REFUSED": "findings",
    }

    def test_module_exits_match_sibling_exit_constants(self) -> None:
        for name in cc.MODULE_EXITS:
            module = load(name)
            seen = set()
            for const, outcome in self.CONST_OUTCOME.items():
                if hasattr(module, const):
                    code = getattr(module, const)
                    self.assertEqual(code, cc.MODULE_EXITS[name].get(code) and code, f"{name}.{const}")
                    self.assertEqual(cc.MODULE_EXITS[name].get(code), outcome, f"{name}.{const}={code}")
                    seen.add(outcome)
            self.assertEqual(seen, set(cc.MODULE_EXITS[name].values()), name)


if __name__ == "__main__":
    unittest.main()
