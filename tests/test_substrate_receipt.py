"""The Core ``tool.receipt`` (CDP-158-05): one per finished run, off by default, never able to fail a run.

Run: python3 -m unittest discover -s tests
"""

import hashlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "omp-plugin" / "scripts"


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load("runner_receipt_under_test", SCRIPTS / "runner.py")
import substrate_client  # noqa: E402 - runner.py put the scripts directory on sys.path
import substrate_receipt  # noqa: E402

FIXTURE = runner._fixture_registry()
PROMPT = "please alpha fix the zanzibar ledger"
VERDICT = {
    "leg": "plugins/pstack/skills/poteto-mode/playbooks/fix.md",
    "result": "pass",
    "checks": [{"name": "tests", "evidence": {"command": "pytest -q", "exit_code": 0}}],
}
ON = {"SUBSTRATE_CAPTURE_TOOLS": "on", "SUBSTRATE_TOKEN": "t", "SUBSTRATE_SESSION_ID": "s-1"}


def _record(**overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "run_id": "run-1",
        "tool": "alpha-fix",
        "status": "done",
        "prompt": PROMPT,
        "selection": {"mode": "autonomous"},
        "transitions": [
            {"at": "2026-01-01T00:00:00Z"},
            {"at": "2026-01-01T00:00:02Z"},
        ],
    }
    record.update(overrides)
    return record


class _Reply:
    def __init__(self, request: Any) -> None:
        rpc_id = json.loads(request.data)["id"]
        self.body = json.dumps({"jsonrpc": "2.0", "id": rpc_id, "result": {"content": [{"text": "{}"}]}}).encode()

    def __enter__(self) -> "_Reply":
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def read(self, _limit: int) -> bytes:
        return self.body


class ReceiptTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.sent: list[dict[str, Any]] = []

    def opener(self, request: Any, _timeout: float) -> Any:
        self.sent.append(json.loads(request.data)["params"])
        return _Reply(request)

    def finish(self, env: dict[str, str], opener: Any, to: str = "done", explicit: str | None = None) -> tuple[str, Any]:
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(substrate_client, "_urlopen", opener):
            _, out = runner.dispatch(self.repo, FIXTURE, prompt=PROMPT, explicit=explicit)
            run_id = out["work_order"]["run_id"]
            runner.transition(self.repo, FIXTURE, run_id, "running")
            if to == "done":
                runner.transition(self.repo, FIXTURE, run_id, "verifying")
                return run_id, runner.transition(self.repo, FIXTURE, run_id, "done", verdict=VERDICT)
            return run_id, runner.transition(self.repo, FIXTURE, run_id, to)

    def payload(self) -> dict[str, Any]:
        [call] = self.sent
        return call["arguments"]["payload"]

    def test_finished_run_sends_one_receipt(self) -> None:
        run_id, _ = self.finish(ON, self.opener)
        [call] = self.sent
        self.assertEqual(call["name"], "events_emit")
        self.assertEqual(call["arguments"]["kind"], "tool.call")
        self.assertEqual(call["arguments"]["session_id"], "s-1")
        payload = call["arguments"]["payload"]
        record, _ = runner.find_run(self.repo, run_id)
        self.assertEqual(payload["action"], "tool.receipt")
        self.assertEqual(payload["call_id"], run_id)
        self.assertEqual(payload["tool"], "gsd_alpha-fix")  # the gsd_ prefix is what names Core
        self.assertEqual(payload["outcome"], "ok")
        self.assertEqual(payload["started_at"], record["transitions"][0]["at"])
        self.assertGreaterEqual(payload["duration_ms"], 0)
        canonical = '{"prompt":"%s"}' % PROMPT
        self.assertEqual(payload["args_digest"], hashlib.sha256(canonical.encode()).hexdigest())
        self.assertEqual(payload["args_keys"], ["prompt"])
        self.assertNotIn("zanzibar", json.dumps(call))

    def test_blocked_and_failed_outcomes(self) -> None:
        for to, outcome in (("blocked", "denied"), ("failed", "error")):
            with self.subTest(to=to):
                self.sent.clear()
                self.finish(ON, self.opener, to=to)
                self.assertEqual(self.payload()["outcome"], outcome)

    def test_explicit_dispatch_includes_tool_in_digest(self) -> None:
        self.finish(ON, self.opener, explicit="alpha-fix")
        canonical = '{"prompt":"%s","tool":"alpha-fix"}' % PROMPT
        self.assertEqual(self.payload()["args_digest"], hashlib.sha256(canonical.encode()).hexdigest())
        self.assertEqual(self.payload()["args_keys"], ["prompt", "tool"])

    def test_session_falls_back_to_run_id(self) -> None:
        env = {"SUBSTRATE_CAPTURE_TOOLS": "on", "SUBSTRATE_TOKEN": "t"}
        run_id, _ = self.finish(env, self.opener)
        [call] = self.sent
        self.assertEqual(call["arguments"]["session_id"], run_id)

    def test_flag_variants(self) -> None:
        for value, expected in [
            ("1", True), ("true", True), ("TRUE", True), ("yes", True), ("On", True), (" on ", True),
            ("", False), ("off", False), ("0", False), ("no", False), ("enabled", False),
        ]:
            with self.subTest(value=value):
                self.assertEqual(substrate_receipt.enabled({"SUBSTRATE_CAPTURE_TOOLS": value}), expected)
        self.assertFalse(substrate_receipt.enabled({}))

    def test_flag_off_sends_nothing(self) -> None:
        self.finish({"SUBSTRATE_TOKEN": "t"}, self.opener)
        self.assertEqual(self.sent, [])

    def test_failing_substrate_does_not_fail_the_run(self) -> None:
        for error in (urllib.error.URLError("down"), RuntimeError("unexpected")):
            with self.subTest(error=type(error).__name__):
                self.sent.clear()
                err = io.StringIO()
                with mock.patch.object(sys, "stderr", err):
                    _, (code, out) = self.finish(ON, mock.Mock(side_effect=error))
                self.assertEqual((code, out["status"]), (runner.EXIT_COMPLETE, "done"))
                self.assertIn("WARNING: tool.receipt not recorded:", err.getvalue())

    def test_slow_substrate_times_out_with_warning(self) -> None:
        seen_timeout: list[float] = []

        def slow(request: Any, timeout: float) -> Any:
            seen_timeout.append(timeout)
            self.sent.append(json.loads(request.data)["params"])
            time.sleep(0.6)
            return _Reply(request)

        err = io.StringIO()
        started = time.monotonic()
        with mock.patch.object(substrate_receipt, "TIMEOUT_S", 0.15), mock.patch.object(sys, "stderr", err):
            _, (code, out) = self.finish(ON, slow)
        self.assertLess(time.monotonic() - started, 0.55)
        self.assertEqual((code, out["status"]), (runner.EXIT_COMPLETE, "done"))
        self.assertIn("WARNING: tool.receipt not recorded:", err.getvalue())
        self.assertLessEqual(seen_timeout[0], 0.15)

    def test_capture_timestamp_formats_and_clamping(self) -> None:
        record = _record(transitions=[{"at": "2026-01-01T00:00:00.500+00:00"}, {"at": "2026-01-01T03:00:02.500+03:00"}])
        got = substrate_receipt.capture(record)
        self.assertEqual(got["started_at"], "2026-01-01T00:00:00.500000Z")
        self.assertEqual(got["duration_ms"], 2000)
        long = _record(transitions=[{"at": "2026-01-01T00:00:00Z"}, {"at": "2026-01-20T00:00:00Z"}])
        self.assertEqual(substrate_receipt.capture(long)["duration_ms"], substrate_receipt.MAX_DURATION_MS)
        skewed = _record(transitions=[{"at": "2026-01-02T00:00:00Z"}, {"at": "2026-01-01T00:00:00Z"}])
        self.assertEqual(substrate_receipt.capture(skewed)["duration_ms"], 0)

    def test_capture_canonical_escaping(self) -> None:
        record = _record(prompt='café "x" a/b')
        expected = hashlib.sha256('{"prompt":"café \\"x\\" a/b"}'.encode()).hexdigest()
        self.assertEqual(substrate_receipt.capture(record)["args_digest"], expected)

    def test_capture_rejects_malformed_records(self) -> None:
        bad = [
            _record(prompt=None),
            _record(selection=None),
            _record(transitions=[]),
            _record(transitions=[{"to": "selected"}]),
            _record(transitions=[{"at": "not-a-time"}, {"at": "2026-01-01T00:00:00Z"}]),
            _record(status="parked-hitl"),
            _record(run_id=None),
        ]
        for record in bad:
            with self.subTest(record=record):
                with self.assertRaises(ValueError):
                    substrate_receipt.capture(record)

    def test_report_warns_instead_of_silently_dropping_malformed(self) -> None:
        err = io.StringIO()
        with mock.patch.object(sys, "stderr", err), mock.patch.object(substrate_client, "_urlopen", self.opener):
            substrate_receipt.report(_record(transitions=[]), ON)
        self.assertEqual(self.sent, [])
        self.assertIn("WARNING: tool.receipt not recorded:", err.getvalue())


if __name__ == "__main__":
    unittest.main()
