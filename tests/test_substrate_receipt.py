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

FIXTURE = runner._fixture_registry()
PROMPT = "please alpha fix the zanzibar ledger"
VERDICT = {
    "leg": "plugins/pstack/skills/poteto-mode/playbooks/fix.md",
    "result": "pass",
    "checks": [{"name": "tests", "evidence": {"command": "pytest -q", "exit_code": 0}}],
}
ON = {"SUBSTRATE_CAPTURE_TOOLS": "on", "SUBSTRATE_TOKEN": "t", "SUBSTRATE_SESSION_ID": "s-1"}


class _Reply:
    def __init__(self, request: Any, text: str = "{}") -> None:
        rpc_id = json.loads(request.data)["id"]
        self.body = json.dumps({"jsonrpc": "2.0", "id": rpc_id, "result": {"content": [{"text": text}]}}).encode()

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

    def finish(self, env: dict[str, str], opener: Any) -> tuple[str, Any]:
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(substrate_client, "_urlopen", opener):
            _, out = runner.dispatch(self.repo, FIXTURE, prompt=PROMPT)
            run_id = out["work_order"]["run_id"]
            runner.transition(self.repo, FIXTURE, run_id, "running")
            runner.transition(self.repo, FIXTURE, run_id, "verifying")
            return run_id, runner.transition(self.repo, FIXTURE, run_id, "done", verdict=VERDICT)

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

    def test_flag_off_sends_nothing(self) -> None:
        self.finish({"SUBSTRATE_TOKEN": "t"}, self.opener)
        self.assertEqual(self.sent, [])

    def test_unstored_receipt_warns(self) -> None:
        refused = mock.Mock(side_effect=lambda request, _timeout: _Reply(request, '{"stored": false}'))
        with mock.patch.object(sys, "stderr", io.StringIO()) as stderr:
            self.finish(ON, refused)
        self.assertIn("did not store it", stderr.getvalue())

    def test_failing_substrate_does_not_fail_the_run(self) -> None:
        for error in (urllib.error.URLError("down"), RuntimeError("unexpected")):
            with self.subTest(error=type(error).__name__), mock.patch.object(sys, "stderr", io.StringIO()) as stderr:
                _, (code, out) = self.finish(ON, mock.Mock(side_effect=error))
                self.assertEqual((code, out["status"]), (runner.EXIT_COMPLETE, "done"))
                self.assertIn("WARNING: tool.receipt not recorded", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
