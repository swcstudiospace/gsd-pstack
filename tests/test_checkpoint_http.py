"""Stdlib unittest suite for the phase-19 checkpoint HTTP routes.

Proves the frozen HTTP contract wired into ``core_app.app``:

- ``POST /checkpoints/capture`` with
  ``{trigger_pr{repo,number,sha,url}, projects[{name,path}], sessions?,
  store_dir?}`` -> 200 manifest dict persisted under the store;
  missing/invalid ``trigger_pr`` or ``projects`` -> 400.
- ``POST /checkpoints/rollback`` with ``{checkpoint_id, store_dir?}`` ->
  200 rollback result restoring every project byte-for-byte;
  unknown ``checkpoint_id`` -> 404; missing ``checkpoint_id`` -> 400.
- Phase-18 ``GET /health`` behaviour is unchanged.

Runs against real temporary git repositories (only the shutdown test stubs
the capture leg) with every checkpoint credential env var
(``CORE_*``, ``SOLANA_*``, ``*_DSN``) removed, so each substrate and
Solana leg must report its simulated status, never ``live``. Git ignores the
developer's global and system config.

Run: python3 -m unittest tests.test_checkpoint_http
"""

import asyncio
import contextlib
import hashlib
import json
import os
import stat
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from tornado.httpclient import HTTPResponse
from tornado.testing import AsyncHTTPTestCase, gen_test
from tornado.web import Application

from core_app.app import make_app
from core_app.config import Config
from core_app.server import shutdown

_EXPECTED_SUBSTRATE = {
    "databend",
    "timescale",
    "greptime",
    "dragonfly",
    "hindsight",
    "lightrag",
    "anda",
}

_GIT_ENV = {
    "GIT_AUTHOR_NAME": "Checkpoint Test",
    "GIT_AUTHOR_EMAIL": "checkpoint-test@example.invalid",
    "GIT_COMMITTER_NAME": "Checkpoint Test",
    "GIT_COMMITTER_EMAIL": "checkpoint-test@example.invalid",
    "GIT_TERMINAL_PROMPT": "0",
}


def _git(path: Path, *args: str) -> None:
    env = dict(os.environ)
    env.update(_GIT_ENV)
    subprocess.run(
        ["git", "-C", str(path), *args],
        check=True,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _is_credential_env(key: str) -> bool:
    return (
        key.startswith("CORE_")
        or key.startswith("SOLANA_")
        or key.endswith("_DSN")
        or key in {"DATABEND_DSN", "BENDSQL_PATH"}
    )


_OMIT = object()

class TestCheckpointHTTP(AsyncHTTPTestCase):
    """Checkpoint capture/rollback routes over real git repositories."""

    _TOKEN = "test-checkpoint-token"
    _OMIT = _OMIT

    def setUp(self) -> None:
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        for key in list(os.environ):
            if _is_credential_env(key):
                del os.environ[key]
        os.environ["GIT_CONFIG_GLOBAL"] = os.devnull
        os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        os.environ["CORE_CHECKPOINT_ROOTS"] = str(self.root)
        os.environ["CORE_CHECKPOINT_TOKEN"] = self._TOKEN
        self.store_dir = str(self.root / "store")
        self.alpha = self._make_project(
            "alpha",
            {"alpha.txt": "alpha-v1\n", "sub/beta.txt": "beta-v1\n"},
        )
        self.beta = self._make_project("beta", {"gamma.txt": "gamma-v1\n"})
        self.trigger_pr = {
            "repo": "owner/repo",
            "number": 52,
            "sha": "a1" * 20,
            "url": "https://example.invalid/owner/repo/pull/52",
        }
        super().setUp()

    def tearDown(self) -> None:
        super().tearDown()
        self._tmp.cleanup()

    def get_app(self) -> Application:
        return make_app(Config.from_env())

    # -- helpers ---------------------------------------------------------

    def _make_project(self, name: str, files: dict[str, str]) -> Path:
        path = self.root / name
        path.mkdir(parents=True)
        _git(path, "init", "-q")
        _git(path, "config", "user.email", "checkpoint-test@example.invalid")
        _git(path, "config", "user.name", "Checkpoint Test")
        _git(path, "config", "commit.gpgsign", "false")
        for rel, content in files.items():
            target = path / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        _git(path, "add", "-A")
        _git(path, "commit", "-q", "-m", "initial")
        return path

    def _head_sha(self, path: Path) -> str:
        env = dict(os.environ)
        env.update(_GIT_ENV)
        return subprocess.run(
            ["git", "-C", str(path), "rev-parse", "HEAD"],
            check=True,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ).stdout.strip()

    def fetch_json(
        self, method: str, path: str, payload: object = None, token: object = _OMIT
    ) -> tuple[HTTPResponse, Any]:
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"}
        auth_token = self._TOKEN if token is _OMIT else token
        if auth_token is not None:
            headers["Authorization"] = f"Bearer {auth_token}"
        response = self.fetch(
            path,
            method=method,
            body=body,
            headers=headers,
            raise_error=False,
        )
        parsed = (
            json.loads(response.body.decode("utf-8")) if response.body else None
        )
        return response, parsed

    def _capture_payload(self) -> dict[str, Any]:
        return {
            "trigger_pr": dict(self.trigger_pr),
            "projects": [
                {"name": "alpha", "path": str(self.alpha)},
                {"name": "beta", "path": str(self.beta)},
            ],
            "sessions": {"alpha": ["s-1", "s-2"]},
            "store_dir": self.store_dir,
        }

    def _capture_ok(self) -> dict[str, Any]:
        manifest: dict[str, Any]
        response, manifest = self.fetch_json(
            "POST", "/checkpoints/capture", self._capture_payload()
        )
        self.assertEqual(response.code, 200, manifest)
        return manifest

    # -- capture ---------------------------------------------------------

    def test_capture_route_manifest_fields_and_store_files(self) -> None:
        manifest = self._capture_ok()

        self.assertTrue(manifest["checkpoint_id"].startswith("ckpt-"))
        self.assertTrue(manifest["created_at"])
        self.assertEqual(manifest["trigger_pr"], self.trigger_pr)

        self.assertEqual(
            [p["name"] for p in manifest["projects"]], ["alpha", "beta"]
        )
        by_name = {p["name"]: p for p in manifest["projects"]}
        self.assertEqual(by_name["alpha"]["path"], str(self.alpha))
        self.assertEqual(by_name["beta"]["path"], str(self.beta))
        self.assertEqual(
            by_name["alpha"]["head_sha"], self._head_sha(self.alpha)
        )
        self.assertEqual(by_name["beta"]["head_sha"], self._head_sha(self.beta))
        self.assertFalse(by_name["alpha"]["dirty"])
        self.assertFalse(by_name["beta"]["dirty"])
        self.assertEqual(by_name["alpha"]["session_ids"], ["s-1", "s-2"])
        self.assertEqual(by_name["beta"]["session_ids"], [])
        for entry in by_name.values():
            self.assertEqual(len(entry["manifest_digest"]), 64)

        anchor = manifest["anchors"]["solana"]
        self.assertEqual(anchor["network"], "devnet")
        self.assertEqual(anchor["status"], "simulated")
        self.assertIsNone(anchor["signature"])
        self.assertIsNone(anchor["slot"])

        self.assertEqual(set(manifest["substrate"]), _EXPECTED_SUBSTRATE)
        for entry in manifest["substrate"].values():
            self.assertIn(entry["status"], {"simulated", "unavailable"})
            self.assertNotEqual(entry["status"], "live")
            self.assertEqual(len(entry["digest"]), 64)

        # Persisted manifest and per-project snapshots/blobs.
        ckpt_dir = Path(self.store_dir) / manifest["checkpoint_id"]
        stored = json.loads(
            (ckpt_dir / "manifest.json").read_text(encoding="utf-8")
        )
        self.assertEqual(stored, manifest)
        alpha_snapshot = json.loads(
            (ckpt_dir / "alpha.json").read_text(encoding="utf-8")
        )
        self.assertTrue((ckpt_dir / "beta.json").is_file())
        files = {f["path"]: f["sha256"] for f in alpha_snapshot["files"]}
        expected_sha = hashlib.sha256(b"alpha-v1\n").hexdigest()
        self.assertEqual(files["alpha.txt"], expected_sha)
        blob = Path(self.store_dir) / "blobs" / expected_sha
        self.assertEqual(blob.read_bytes(), b"alpha-v1\n")

    def test_capture_missing_trigger_or_projects_400(self) -> None:
        projects = [{"name": "alpha", "path": str(self.alpha)}]
        bad_payloads = [
            {},
            {"projects": projects},
            {"trigger_pr": dict(self.trigger_pr)},
            {
                "trigger_pr": {
                    k: v
                    for k, v in self.trigger_pr.items()
                    if k != "url"
                },
                "projects": projects,
                "store_dir": self.store_dir,
            },
            {"trigger_pr": dict(self.trigger_pr), "projects": []},
            {
                "trigger_pr": dict(self.trigger_pr),
                "projects": [{"name": "alpha"}],
                "store_dir": self.store_dir,
            },
        ]
        for payload in bad_payloads:
            response, body = self.fetch_json(
                "POST", "/checkpoints/capture", payload
            )
            self.assertEqual(response.code, 400, (payload, body))

    # -- rollback ----------------------------------------------------------

    def test_rollback_route_restores_bytes(self) -> None:
        manifest = self._capture_ok()

        (self.alpha / "alpha.txt").write_text("mutated\n", encoding="utf-8")
        (self.alpha / "sub" / "beta.txt").unlink()
        (self.alpha / "stray.txt").write_text("stray\n", encoding="utf-8")
        (self.beta / "gamma.txt").write_text("tampered\n", encoding="utf-8")

        response, result = self.fetch_json(
            "POST",
            "/checkpoints/rollback",
            {
                "checkpoint_id": manifest["checkpoint_id"],
                "store_dir": self.store_dir,
            },
        )
        self.assertEqual(response.code, 200, result)
        self.assertEqual(result["checkpoint_id"], manifest["checkpoint_id"])
        self.assertTrue(result["success"], result)
        self.assertIsNone(result["error"])
        self.assertEqual(set(result["restored"]), {"alpha", "beta"})

        self.assertEqual(
            (self.alpha / "alpha.txt").read_bytes(), b"alpha-v1\n"
        )
        self.assertEqual(
            (self.alpha / "sub" / "beta.txt").read_bytes(), b"beta-v1\n"
        )
        self.assertFalse((self.alpha / "stray.txt").exists())
        self.assertEqual(
            (self.beta / "gamma.txt").read_bytes(), b"gamma-v1\n"
        )

    def test_rollback_unknown_checkpoint_404(self) -> None:
        response, body = self.fetch_json(
            "POST",
            "/checkpoints/rollback",
            {
                "checkpoint_id": "ckpt-doesnotexist",
                "store_dir": self.store_dir,
            },
        )
        self.assertEqual(response.code, 404, body)

    def test_rollback_missing_checkpoint_id_400(self) -> None:
        response, body = self.fetch_json(
            "POST", "/checkpoints/rollback", {"store_dir": self.store_dir}
        )
        self.assertEqual(response.code, 400, body)

    # -- auth -------------------------------------------------------------

    def test_unauthorized_capture_and_rollback_401(self) -> None:
        for path, payload in [
            ("/checkpoints/capture", self._capture_payload()),
            (
                "/checkpoints/rollback",
                {"checkpoint_id": "ckpt-nope", "store_dir": self.store_dir},
            ),
        ]:
            for tok in (None, "wrong-token"):
                response, body = self.fetch_json(
                    "POST", path, payload, token=tok
                )
                self.assertEqual(response.code, 401, (path, tok, body))
                self.assertEqual(body.get("error"), "unauthorized", body)

    def test_api_token_reads_but_cannot_touch_checkpoints(self) -> None:
        os.environ["CORE_API_TOKEN"] = "test-read-token"
        for path, payload in (
            ("/checkpoints/capture", self._capture_payload()),
            ("/checkpoints/rollback",
             {"checkpoint_id": "ckpt-nope", "store_dir": self.store_dir}),
        ):
            response, _ = self.fetch_json("POST", path, payload, token="test-read-token")
            self.assertEqual(response.code, 401, path)
        for token in ("test-read-token", self._TOKEN):
            response = self.fetch(
                "/metrics", headers={"Authorization": "Bearer " + token})
            self.assertEqual(response.code, 200, token)

    def test_a_lone_api_token_still_authorizes_checkpoints(self) -> None:
        del os.environ["CORE_CHECKPOINT_TOKEN"]
        os.environ["CORE_API_TOKEN"] = self._TOKEN
        self._capture_ok()

    def test_non_ascii_bearer_token_is_401(self) -> None:
        for path in ("/checkpoints/capture", "/stream/ticket"):
            response, body = self.fetch_json("POST", path, {}, token="wr\xe9ng")
            self.assertEqual((response.code, body), (401, {"error": "unauthorized"}), path)

    def test_deeply_nested_json_is_400(self) -> None:
        body = b"[" * 200_000
        for path in ("/checkpoints/capture", "/checkpoints/rollback", "/dispatch"):
            response = self.fetch(
                path, method="POST", body=body,
                headers={"Authorization": "Bearer " + self._TOKEN})
            self.assertEqual(response.code, 400, path)

    # -- confinement ------------------------------------------------------

    def test_paths_outside_the_roots_are_400_and_untouched(self) -> None:
        outside_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(outside_tmp.cleanup)
        outside = Path(outside_tmp.name) / "victim"
        outside.mkdir()
        (outside / "keep.txt").write_text("keep\n", encoding="utf-8")

        def tree() -> dict[str, bytes | None]:
            return {
                str(p.relative_to(outside.parent)): p.read_bytes() if p.is_file() else None
                for p in outside.parent.rglob("*")
            }

        before = tree()
        manifest = self._capture_ok()
        rollback = {"checkpoint_id": manifest["checkpoint_id"],
                    "store_dir": self.store_dir}
        outside_store = str(outside.parent / "store")
        cases = [
            ("capture", dict(self._capture_payload(),
                             projects=[{"name": "v", "path": str(outside)}])),
            ("capture", dict(self._capture_payload(),
                             projects=[{"name": "v", "path": str(self.root)}])),
            ("capture", dict(self._capture_payload(), store_dir=outside_store)),
            ("rollback", dict(rollback, store_dir=outside_store)),
        ]
        for route, payload in cases:
            response, body = self.fetch_json("POST", "/checkpoints/" + route, payload)
            self.assertEqual((response.code, body), (400, {"error": "invalid_request"}),
                             (route, payload))

        stored = Path(self.store_dir) / manifest["checkpoint_id"] / "manifest.json"
        manifest["projects"][0]["path"] = str(outside)
        stored.write_text(json.dumps(manifest), encoding="utf-8")
        response, body = self.fetch_json("POST", "/checkpoints/rollback", rollback)
        self.assertEqual((response.code, body), (400, {"error": "invalid_request"}))
        self.assertEqual(tree(), before)

    def test_without_roots_a_server_started_in_or_above_home_refuses(self) -> None:
        del os.environ["CORE_CHECKPOINT_ROOTS"]
        home = self.root / "home"
        home.mkdir()
        os.environ["HOME"] = str(home)
        for cwd in ("/", str(self.root), str(home)):
            with contextlib.chdir(cwd):
                response, body = self.fetch_json(
                    "POST", "/checkpoints/capture", self._capture_payload())
            self.assertEqual(response.code, 400, (cwd, body))
        self.assertFalse(Path(self.store_dir).exists())

    def test_roots_naming_no_directory_do_not_fall_back_to_the_cwd(self) -> None:
        os.environ["CORE_CHECKPOINT_ROOTS"] = os.pathsep
        work = self.root / "work"
        work.mkdir()
        payload = dict(self._capture_payload(), store_dir=str(work / "store"),
                       projects=[{"name": "p", "path": str(work / "p")}])
        (work / "p").mkdir()
        with contextlib.chdir(self.root):
            response, body = self.fetch_json("POST", "/checkpoints/capture", payload)
        self.assertEqual(response.code, 400, body)
        self.assertFalse((work / "store").exists())

    # -- logging and state ------------------------------------------------

    def test_databend_mirror_lives_in_the_store_owner_only(self) -> None:
        self._capture_ok()
        database = Path(self.store_dir) / "databend.sqlite3"
        self.assertEqual(stat.S_IMODE(database.stat().st_mode), 0o600)

    def test_a_failed_rollback_is_logged_as_an_error(self) -> None:
        manifest = self._capture_ok()
        for blob in (Path(self.store_dir) / "blobs").iterdir():
            blob.unlink()
        with self.assertLogs("core_app.app", level="ERROR") as logs:
            response, result = self.fetch_json(
                "POST", "/checkpoints/rollback",
                {"checkpoint_id": manifest["checkpoint_id"],
                 "store_dir": self.store_dir})
        self.assertEqual((response.code, result["success"]), (200, False))
        self.assertIn(manifest["checkpoint_id"], logs.output[0])
        self.assertIn("missing blob", logs.output[0])

    # -- shutdown ---------------------------------------------------------

    @gen_test
    async def test_shutdown_finishes_the_running_capture_and_cancels_queued_ones(self) -> None:
        release = threading.Event()
        self.addCleanup(release.set)
        calls: list[object] = []

        def slow_capture(**kwargs: object) -> dict[str, str]:
            calls.append(kwargs["store_dir"])
            release.wait(10)
            return {"checkpoint_id": "ckpt-slow"}

        def post() -> asyncio.Future[HTTPResponse]:
            return asyncio.ensure_future(self.http_client.fetch(
                self.get_url("/checkpoints/capture"), method="POST",
                body=json.dumps(self._capture_payload()),
                headers={"Authorization": "Bearer " + self._TOKEN},
                raise_error=False))

        lifecycle = self._app.settings["lifecycle"]
        with mock.patch("core_app.checkpoint.capture_checkpoint", slow_capture):
            running = post()
            while not calls:
                await asyncio.sleep(0.01)
            queued = post()
            while lifecycle.checkpoints_pending < 2:
                await asyncio.sleep(0.01)
            closing = asyncio.ensure_future(
                shutdown(self._app, self.http_server, 0))
            refused = await queued
            self.assertEqual((refused.code, json.loads(refused.body)),
                             (503, {"error": "shutting_down"}))
            self.assertFalse(closing.done())  # timeout 0, job still running
            release.set()
            self.assertEqual((await running).code, 200)
            await closing
        self.assertEqual(len(calls), 1)

    @gen_test
    async def test_shutdown_abandons_a_capture_that_never_finishes(self) -> None:
        release = threading.Event()
        self.addCleanup(release.set)
        started = threading.Event()

        def hung_capture(**kwargs: object) -> dict[str, str]:
            started.set()
            release.wait(10)
            return {"checkpoint_id": "ckpt-hung"}

        lifecycle = self._app.settings["lifecycle"]
        with mock.patch("core_app.checkpoint.capture_checkpoint", hung_capture), \
                mock.patch("core_app.server._CHECKPOINT_TIMEOUT_S", 0.0):
            running = asyncio.ensure_future(self.http_client.fetch(
                self.get_url("/checkpoints/capture"), method="POST",
                body=json.dumps(self._capture_payload()),
                headers={"Authorization": "Bearer " + self._TOKEN},
                raise_error=False))
            while not started.is_set():
                await asyncio.sleep(0.01)
            self.assertFalse(await shutdown(self._app, self.http_server, 0))
            release.set()
            while lifecycle.checkpoints_pending:
                await asyncio.sleep(0.01)
            await asyncio.gather(running, return_exceptions=True)

    def test_requests_after_shutdown_began_are_503(self) -> None:
        self._app.settings["lifecycle"].drain()
        response, body = self.fetch_json("GET", "/ready")
        self.assertEqual((response.code, body["status"]), (503, "not_ready"))
        for path, payload in (
            ("/checkpoints/capture", self._capture_payload()),
            ("/checkpoints/rollback", {"checkpoint_id": "ckpt-x"}),
            ("/dispatch", {"subcommand": "help"}),
        ):
            response, body = self.fetch_json("POST", path, payload)
            self.assertEqual((response.code, body),
                             (503, {"error": "shutting_down"}), path)

    # -- phase-18 surface untouched ----------------------------------------

    def test_health_still_ok(self) -> None:
        response, body = self.fetch_json("GET", "/health")
        self.assertEqual(response.code, 200, body)
        self.assertEqual(body["status"], "ok")


if __name__ == "__main__":
    unittest.main()
