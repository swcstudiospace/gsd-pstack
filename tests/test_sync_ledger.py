"""Stdlib unittest suite for omp-plugin/scripts/sync_ledger.py.

Library tests drive the module in-process with a fake client and an
injected ``sleep`` (no real sleeping); CLI tests run the script via
``[sys.executable, script, ...]`` against tempfile fixtures.  No network,
no writes outside temp dirs.
Run: python3 -m unittest tests.test_sync_ledger
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import TYPE_CHECKING, Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "sync_ledger.py"
REPO_SYNC_MAP = REPO_ROOT / ".planning" / "run-ledger" / "sync-map.json"

if TYPE_CHECKING:
    import sync_ledger as sl
else:
    _spec = importlib.util.spec_from_file_location("sync_ledger_under_test", SCRIPT)
    sl = importlib.util.module_from_spec(_spec)
    sys.modules["sync_ledger_under_test"] = sl
    _spec.loader.exec_module(sl)

SECRET = "ghp_" + "SUPERSECRETTOKENVALUE1234567890"


class SimulatedCrash(BaseException):
    """Process death: not an Exception, so apply_sync cannot swallow it."""


class FakeClient:
    def __init__(self) -> None:
        self.remote: dict[str, tuple[str, dict[str, Any]]] = {}
        self.calls: list[str] = []
        self.create_failures: list[BaseException] = []  # exceptions raised before creating
        self.crash_after_create = False
        self.auth_fail = False

    def lookup(self, key: str) -> str | None:
        self.calls.append("lookup")
        if self.auth_fail:
            raise sl.AuthError()
        for rid, (k, _p) in self.remote.items():
            if k == key:
                return rid
        return None

    def create(self, key: str, payload: dict[str, Any]) -> str:
        self.calls.append("create")
        if self.auth_fail:
            raise sl.AuthError()
        if self.create_failures:
            raise self.create_failures.pop(0)
        rid = f"R{len(self.remote) + 1}"
        self.remote[rid] = (key, json.loads(json.dumps(payload)))
        if self.crash_after_create:
            raise SimulatedCrash()
        return rid

    def update(self, remote_id: str, payload: dict[str, Any]) -> None:
        self.calls.append("update")
        if self.auth_fail:
            raise sl.AuthError()
        self.remote[remote_id] = (self.remote[remote_id][0],
                                  json.loads(json.dumps(payload)))


def live_map(null_live: bool=False) -> dict[str, Any]:
    doc: dict[str, Any] = json.loads(REPO_SYNC_MAP.read_text(encoding="utf-8"))
    if null_live:
        # Explicitly null-live regardless of the shipped map's state (the
        # shipped map carries an H-4 confirmation since v8 phase 37).
        doc["h4_resume"] = None
    else:
        doc["h4_resume"] = {"recorded_by": "parent", "recorded_at": "2026-12-15",
                            "note": "live read done"}
    return doc


class LedgerCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / ".planning" / "run-ledger").mkdir(parents=True)
        self.sleeps: list[float] = []
        self.client = FakeClient()

    def write_map(self, doc: dict[str, Any]) -> None:
        (self.root / ".planning" / "run-ledger" / "sync-map.json").write_text(
            json.dumps(doc), encoding="utf-8")

    def items(self, title: str="one", key: str="m1:p2:s3") -> list[dict[str, Any]]:
        return [{"key": key, "payload": {"title": title, "token": SECRET}}]

    def plan(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        actions: list[dict[str, Any]] = sl.plan_sync(items, sl.read_ledger(self.root))
        return actions

    def apply(self, items: list[dict[str, Any]], **kw: Any) -> dict[str, Any]:
        out: dict[str, Any] = sl.apply_sync(self.plan(items), self.client, root=self.root,
                                            dry_run=False, sleep=self.sleeps.append, **kw)
        return out

    def ledger_path(self) -> Path:
        return self.root / ".gsd" / "_sync" / "ledger.jsonl"


class TestIdempotence(LedgerCase):
    def test_double_apply_leaves_identical_remote_state(self) -> None:
        self.write_map(live_map())
        items = self.items()
        first = self.apply(items)
        remote_after_first = dict(self.client.remote)
        ledger_after_first = self.ledger_path().read_bytes()
        second = self.apply(items)
        self.assertEqual(first["exit_code"], 0)
        self.assertEqual(second["exit_code"], 0)
        self.assertEqual(second["results"][0]["status"], "noop")
        self.assertEqual(self.client.remote, remote_after_first)
        self.assertEqual(self.client.calls, ["create"])
        self.assertEqual(self.ledger_path().read_bytes(), ledger_after_first)

    def test_changed_payload_updates_in_place_without_second_create(self) -> None:
        self.write_map(live_map())
        self.apply(self.items("one"))
        res = self.apply(self.items("two"))
        self.assertEqual(res["results"][0]["status"], "updated")
        self.assertEqual(len(self.client.remote), 1)
        self.assertEqual(self.client.remote["R1"][1]["title"], "two")
        self.assertEqual(self.plan(self.items("two"))[0]["action"], "noop")

    def test_plan_sync_is_pure_and_orders_by_input(self) -> None:
        items = self.items() + self.items(key="m1:p2:s4")
        actions = sl.plan_sync(items, [])
        self.assertEqual([a["key"] for a in actions], ["m1:p2:s3", "m1:p2:s4"])
        self.assertEqual({a["action"] for a in actions}, {"create"})
        self.assertFalse((self.root / ".gsd").exists())


class TestCrashReconcile(LedgerCase):
    def test_crash_between_intent_and_confirm_never_duplicates(self) -> None:
        self.write_map(live_map())
        items = self.items()
        self.client.crash_after_create = True
        with self.assertRaises(SimulatedCrash):
            self.apply(items)
        self.assertEqual(len(self.client.remote), 1)
        kinds = [r["kind"] for r in sl.read_ledger(self.root)]
        self.assertEqual(kinds, ["intent"])
        # recovery
        self.client.crash_after_create = False
        self.client.calls.clear()
        self.assertEqual(self.plan(items)[0]["action"], "reconcile")
        res = self.apply(items)
        self.assertEqual(res["exit_code"], 0)
        self.assertEqual(len(self.client.remote), 1)
        self.assertEqual(self.client.calls, ["lookup"])
        self.assertEqual(self.plan(items)[0]["action"], "noop")
        # the lock is released after the crash too
        self.assertEqual(self.apply(items)["results"][0]["status"], "noop")

    def test_reconcile_looks_up_before_creating_when_remote_is_absent(self) -> None:
        self.write_map(live_map())
        items = self.items()
        self.client.create_failures = [SimulatedCrash()]
        with self.assertRaises(SimulatedCrash):
            self.apply(items)
        self.assertEqual(self.client.remote, {})
        self.client.calls.clear()
        res = self.apply(items)
        self.assertEqual(res["exit_code"], 0)
        self.assertEqual(self.client.calls, ["lookup", "create"])
        self.assertEqual(len(self.client.remote), 1)

    def test_reconcile_after_crashed_update_resends_update(self) -> None:
        self.write_map(live_map())
        self.apply(self.items("one"))
        self.client.remote["R1"] = ("m1:p2:s3", {"title": "stale"})
        sl.append_intent(self.root, "m1:p2:s3", "update",
                         sl.payload_hash(self.items("two")[0]["payload"]))
        self.assertEqual(self.plan(self.items("two"))[0]["action"], "reconcile")
        res = self.apply(self.items("two"))
        self.assertEqual(res["results"][0]["status"], "reconciled_updated")
        self.assertEqual(self.client.remote["R1"][1]["title"], "two")
        self.assertEqual(len(self.client.remote), 1)


class TestRetryAndDegrade(LedgerCase):
    def test_rate_limited_is_retried_with_backoff_then_succeeds(self) -> None:
        self.write_map(live_map())
        self.client.create_failures = [sl.RateLimited(), sl.RateLimited()]
        res = self.apply(self.items())
        self.assertEqual(res["exit_code"], 0)
        self.assertEqual(self.client.calls, ["create"] * 3)
        self.assertEqual(self.sleeps, [0.5, 1.0])
        self.assertEqual(len(self.client.remote), 1)

    def test_retries_exhausted_exits_1_and_preserves_intent(self) -> None:
        self.write_map(live_map())
        self.client.create_failures = [sl.RateLimited() for _ in range(10)]
        res = self.apply(self.items())
        self.assertEqual(res["exit_code"], 1)
        self.assertEqual(res["reason"], "retries_exhausted")
        self.assertEqual(self.client.calls, ["create"] * 4)
        self.assertEqual(len(self.sleeps), 3)
        self.assertLessEqual(max(self.sleeps), sl.BACKOFF_CAP)
        kinds = [r["kind"] for r in sl.read_ledger(self.root)]
        self.assertEqual(kinds, ["intent"])
        self.assertEqual(self.plan(self.items())[0]["action"], "reconcile")

    def test_auth_error_degrades_with_gap_line_exit_3(self) -> None:
        self.write_map(live_map())
        self.client.auth_fail = True
        items = self.items() + self.items(key="m1:p2:s4")
        res = self.apply(items)
        self.assertEqual(res["exit_code"], 3)
        self.assertEqual(res["status"], "degraded")
        self.assertEqual([r["status"] for r in res["results"]],
                         ["auth_error", "skipped"])
        self.assertEqual(self.client.calls, ["create"])
        gaps = (self.root / ".gsd" / "_sync" / "gaps.jsonl").read_text().splitlines()
        self.assertEqual([json.loads(g)["key"] for g in gaps],
                         ["m1:p2:s3", "m1:p2:s4"])
        self.assertEqual({json.loads(g)["reason"] for g in gaps}, {"auth_error"})

    def test_unexpected_client_error_reports_type_only(self) -> None:
        self.write_map(live_map())
        self.client.create_failures = [RuntimeError(SECRET)]
        res = self.apply(self.items())
        self.assertEqual(res["exit_code"], 1)
        self.assertEqual(res["reason"], "client_error:RuntimeError")
        self.assertNotIn(SECRET, json.dumps(res))

    def test_invalid_remote_id_from_client_is_not_persisted(self) -> None:
        self.write_map(live_map())

        class BadId(FakeClient):
            def create(self, key: str, payload: dict[str, Any]) -> str:
                return "bad id with spaces\n" + SECRET

        self.client = BadId()
        res = self.apply(self.items())
        self.assertEqual(res["exit_code"], 1)
        self.assertEqual([r["kind"] for r in sl.read_ledger(self.root)],
                         ["intent"])
        self.assertNotIn(SECRET.encode(), self.ledger_path().read_bytes())


class TestGates(LedgerCase):
    def test_dry_run_is_default_and_touches_nothing(self) -> None:
        self.write_map(live_map())
        res = sl.apply_sync(self.plan(self.items()), self.client, root=self.root)
        self.assertEqual(res["exit_code"], 0)
        self.assertEqual(res["mode"], "dry-run")
        self.assertEqual(self.client.calls, [])
        self.assertFalse((self.root / ".gsd").exists())

    def test_live_refused_while_sync_map_is_null_live(self) -> None:
        self.write_map(live_map(null_live=True))
        res = self.apply(self.items())
        self.assertEqual(res["exit_code"], 1)
        self.assertEqual(res["reason"], "projection_only")
        self.assertEqual(res["detail"], "h4_resume_null")
        self.assertEqual(self.client.calls, [])
        self.assertFalse((self.root / ".gsd").exists())

    def test_live_refused_when_sync_map_missing_or_invalid(self) -> None:
        res = self.apply(self.items())
        self.assertEqual((res["reason"], res["detail"]),
                         ("projection_only", "sync_map_missing"))
        bad = live_map()
        bad["unexpected"] = 1
        self.write_map(bad)
        res = self.apply(self.items())
        self.assertEqual((res["reason"], res["detail"]),
                         ("projection_only", "sync_map_invalid"))
        self.assertEqual(self.client.calls, [])

    def test_sync_map_is_never_modified(self) -> None:
        self.write_map(live_map())
        path = self.root / ".planning" / "run-ledger" / "sync-map.json"
        before = path.read_bytes()
        self.apply(self.items())
        self.assertEqual(path.read_bytes(), before)

    def test_concurrent_apply_is_refused(self) -> None:
        self.write_map(live_map())
        with sl._ApplyLock(self.root):
            res = self.apply(self.items())
        self.assertEqual((res["exit_code"], res["reason"]), (1, "apply_locked"))
        self.assertEqual(self.client.calls, [])

    def test_symlinked_apply_lock_is_refused_as_syncerror(self) -> None:
        # Regression (Muse F-3, PR #71): a symlinked apply.lock must be
        # refused as SyncError (JSON outcome), not an escaping OSError.
        self.write_map(live_map())
        sdir = self.root / ".gsd" / "_sync"
        sdir.mkdir(parents=True)
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        target = Path(outside.name) / "lock"
        target.write_text("")
        (sdir / "apply.lock").symlink_to(target)
        res = self.apply(self.items())
        self.assertEqual((res["exit_code"], res["reason"]),
                         (1, "apply_lock_unopenable"))
        self.assertEqual(self.client.calls, [])


class TestValidation(LedgerCase):
    def test_bad_keys_are_rejected(self) -> None:
        for key in ["", "a:b", "a:b:c:d", "A:b:c", "a:b:", "../x:y:z",
                    "a:b:c\x00", "a:/b:c", "-a:b:c", "a:b:" + "c" * 42,
                    "a b:c:d", 7]:
            with self.assertRaises(sl.SyncError, msg=repr(key)):
                sl.validate_key(key)
        self.assertEqual(sl.validate_key("v6:29:u3c"), "v6:29:u3c")
        with self.assertRaises(sl.SyncError):
            sl.append_intent(self.root, "../../etc:x:y", "create", "0" * 64)
        self.assertFalse((self.root / ".gsd").exists())

    def test_duplicate_and_malformed_items_rejected(self) -> None:
        with self.assertRaises(sl.SyncError):
            sl.normalize_items(self.items() + self.items())
        with self.assertRaises(sl.SyncError):
            sl.normalize_items([{"key": "a:b:c", "payload": "text"}])
        with self.assertRaises(sl.SyncError):
            sl.normalize_items([{"key": "a:b:c", "payload": {"x": float("nan")}}])

    def test_secret_payload_value_never_reaches_state_files(self) -> None:
        self.write_map(live_map())
        self.apply(self.items())
        self.client.auth_fail = True
        self.apply(self.items("changed"))
        for path in (self.root / ".gsd").rglob("*"):
            if path.is_file():
                self.assertNotIn(SECRET.encode(), path.read_bytes(), str(path))
        rec = json.loads(self.ledger_path().read_text().splitlines()[0])
        self.assertEqual(set(rec), {"kind", "key", "op", "payload_hash", "seq"})

    def test_seq_is_monotonic(self) -> None:
        self.write_map(live_map())
        self.apply(self.items("a"))
        self.apply(self.items("b"))
        seqs = [r["seq"] for r in sl.read_ledger(self.root)]
        self.assertEqual(seqs, list(range(1, len(seqs) + 1)))
        self.assertEqual(len(seqs), 4)

    def test_symlinked_state_dir_is_refused(self) -> None:
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        os.symlink(outside.name, self.root / ".gsd")
        with self.assertRaises(sl.SyncError):
            sl.append_intent(self.root, "a:b:c", "create", "0" * 64)
        self.assertEqual(list(Path(outside.name).iterdir()), [])

    def test_corrupt_ledger_fails_closed(self) -> None:
        sdir = self.root / ".gsd" / "_sync"
        sdir.mkdir(parents=True)
        (sdir / "ledger.jsonl").write_text('{"kind": "intent"}\n')
        with self.assertRaises(sl.SyncError):
            sl.read_ledger(self.root)

    def test_confirm_record_requires_string_remote_id(self) -> None:
        # Regression (Muse F-4, PR #71): a confirm record with a missing or
        # non-string remote_id must fail closed, not validate via
        # str(None) == "None" matching REMOTE_ID_RE.
        base = {"kind": "confirm", "key": "a:b:c", "seq": 1}
        for bad in ({}, {"remote_id": None}, {"remote_id": 7},
                    {"remote_id": ["x"]}):
            with self.subTest(bad=bad):
                with self.assertRaises(sl.SyncError):
                    sl._validate_record(dict(base, **bad))
        ok = dict(base, remote_id="SPE-1")
        self.assertEqual(sl._validate_record(ok), ok)

    def test_non_python_client_file_is_a_usage_error(self) -> None:
        client = self.root / "client.txt"
        client.write_text("x\n", encoding="utf-8")
        with self.assertRaisesRegex(sl.SyncError, "client_file_invalid"):
            sl._load_client(client)

    def test_abandon_clears_pending_without_remote_confirmation(self) -> None:
        sl.append_intent(self.root, "a:b:c", "create", "1" * 64)
        sl.abandon(self.root, "a:b:c", "operator-cancelled")
        state = sl.ledger_state(sl.read_ledger(self.root))["a:b:c"]
        self.assertIsNone(state["pending"])
        # still reconciled (lookup first) because a create may have landed
        item = [{"key": "a:b:c", "payload": {"t": 1}}]
        self.assertEqual(self.plan(item)[0]["action"], "reconcile")


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT), *args],
                          capture_output=True, text=True, check=False)


CLIENT_SRC = '''
import json, os

class Client:
    path = os.environ["SYNC_TEST_REMOTE"]
    def _load(self):
        try:
            return json.load(open(self.path))
        except FileNotFoundError:
            return {}
    def _save(self, d):
        json.dump(d, open(self.path, "w"))
    def lookup(self, key):
        for rid, v in self._load().items():
            if v["key"] == key:
                return rid
        return None
    def create(self, key, payload):
        d = self._load()
        rid = "R%d" % (len(d) + 1)
        d[rid] = {"key": key, "payload": payload}
        self._save(d)
        return rid
    def update(self, remote_id, payload):
        d = self._load()
        d[remote_id]["payload"] = payload
        self._save(d)

def make_client():
    return Client()
'''


class TestCli(LedgerCase):
    def setUp(self) -> None:
        super().setUp()
        self.items_file = self.root / "items.json"
        self.items_file.write_text(json.dumps({"items": self.items()}))

    def test_plan_prints_hash_not_payload(self) -> None:
        proc = run_cli("--root", str(self.root), "plan", "--items",
                       str(self.items_file))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(out["actions"][0]["action"], "create")
        self.assertNotIn(SECRET, proc.stdout)
        self.assertFalse((self.root / ".gsd").exists())

    def test_status_exit_codes(self) -> None:
        proc = run_cli("--root", str(self.root), "status")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stdout)["pending_intents"], [])
        sl.append_intent(self.root, "m1:p2:s3", "create", "0" * 64)
        proc = run_cli("--root", str(self.root), "status")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(json.loads(proc.stdout)["pending_intents"], ["m1:p2:s3"])

    def test_apply_defaults_to_dry_run(self) -> None:
        self.write_map(live_map())
        proc = run_cli("--root", str(self.root), "apply", "--items",
                       str(self.items_file))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["mode"], "dry-run")
        self.assertFalse((self.root / ".gsd").exists())

    def test_confirm_live_refused_on_null_live_map(self) -> None:
        self.write_map(live_map(null_live=True))
        proc = run_cli("--root", str(self.root), "apply", "--items",
                       str(self.items_file), "--confirm-live")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(json.loads(proc.stdout)["reason"], "projection_only")

    def test_confirm_live_without_client_is_degraded(self) -> None:
        self.write_map(live_map())
        proc = run_cli("--root", str(self.root), "apply", "--items",
                       str(self.items_file), "--confirm-live")
        self.assertEqual(proc.returncode, 3)
        self.assertEqual(json.loads(proc.stdout)["reason"], "client_unavailable")

    def test_live_apply_with_client_file_is_idempotent(self) -> None:
        self.write_map(live_map())
        client_file = self.root / "client.py"
        client_file.write_text(CLIENT_SRC)
        remote = self.root / "remote.json"
        env = dict(os.environ, SYNC_TEST_REMOTE=str(remote))
        cmd = [sys.executable, str(SCRIPT), "--root", str(self.root), "apply",
               "--items", str(self.items_file), "--confirm-live",
               "--client", str(client_file)]
        first = subprocess.run(cmd, capture_output=True, text=True, env=env)
        snapshot = remote.read_text()
        second = subprocess.run(cmd, capture_output=True, text=True, env=env)
        self.assertEqual((first.returncode, second.returncode), (0, 0),
                         first.stderr + second.stderr)
        self.assertEqual(remote.read_text(), snapshot)
        self.assertEqual(len(json.loads(snapshot)), 1)
        status = run_cli("--root", str(self.root), "status", "--items",
                         str(self.items_file))
        self.assertEqual(status.returncode, 0)

    def test_bad_key_in_items_exits_2(self) -> None:
        self.items_file.write_text(json.dumps(
            [{"key": "../../x:y:z", "payload": {}}]))
        proc = run_cli("--root", str(self.root), "plan", "--items",
                       str(self.items_file))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("invalid_key", proc.stderr)

    def test_usage_errors_exit_2(self) -> None:
        self.assertEqual(run_cli().returncode, 2)
        self.assertEqual(run_cli("--root", str(self.root)).returncode, 2)
        self.assertEqual(run_cli("--root", str(self.root / "nope"), "status")
                         .returncode, 2)
        self.assertEqual(run_cli("--root", str(self.root), "plan").returncode, 2)

    def test_self_test_exits_0(self) -> None:
        proc = run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)


if __name__ == "__main__":
    unittest.main()
