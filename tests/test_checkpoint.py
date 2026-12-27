"""Checkpoint capture/rollback tests (phase 19, AC-CKPT-1/2/4/6/7/8).

Real tempdir git repositories, deterministic, no network, no sleeps.
"""

import copy
import hashlib
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any
from unittest import mock

from core_app import checkpoint
from core_app.adapters import DatabendAdapter, default_adapters
from core_app.checkpoint import (
    _restore_tracked_excluded,
    _restore_tree,
    capture_checkpoint,
    rollback_checkpoint,
    validate_manifest,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
TRIGGER_PR = {
    "repo": "owner/core",
    "number": 52,
    "sha": "a" * 40,
    "url": "https://example.invalid/owner/core/pull/52",
}
SECRET = "fake-secret-value-do-not-leak-12345"
# No git subprocess, the module's under test included, reads the developer's
# config, or the ignore and attributes files under XDG_CONFIG_HOME.
_GIT_CONFIG = mock.patch.dict(
    os.environ,
    {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "XDG_CONFIG_HOME": os.devnull,
    },
)


def setUpModule() -> None:
    _GIT_CONFIG.start()
    unittest.addModuleCleanup(_GIT_CONFIG.stop)


def _git(path: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(path), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(
            "git %s failed in %s: %s" % (" ".join(args), path, result.stderr)
        )
    return result.stdout.strip()


def _make_repo(root: Path, files: dict[str, bytes]) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "init", "-q", str(root)], capture_output=True, text=True, check=True
    )
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    _git(root, "add", "-A")
    _git(root, "-c", "user.name=Checkpoint Test", "-c", "user.email=ckpt@example.invalid",
         "commit", "-q", "-m", "initial")
    return root


def _canonical_digest(obj: object) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


class CheckpointTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.store = self.base / "store"
        self.proj_a = _make_repo(
            self.base / "alpha",
            {"a.txt": b"alpha\n", "sub/b.txt": b"beta\n"},
        )
        self.proj_b = _make_repo(
            self.base / "beta",
            {"main.txt": b"main\n", "data/c.txt": b"gamma\n"},
        )
        self.projects = [
            {"name": "alpha", "path": str(self.proj_a)},
            {"name": "beta", "path": str(self.proj_b)},
        ]
        self.manifest = capture_checkpoint(
            projects=self.projects,
            trigger_pr=dict(TRIGGER_PR),
            store_dir=str(self.store),
            sessions={"alpha": ["sess-alpha-1"]},
        )

    # AC-CKPT-1: field population from actual project state.
    def test_capture_populates_every_project_field(self) -> None:
        manifest = self.manifest
        self.assertTrue(manifest["checkpoint_id"].startswith("ckpt-"))
        self.assertTrue(manifest["created_at"])
        self.assertEqual(manifest["trigger_pr"], TRIGGER_PR)
        self.assertEqual(len(manifest["projects"]), 2)
        by_name = {p["name"]: p for p in manifest["projects"]}
        self.assertEqual(set(by_name), {"alpha", "beta"})
        for name, root in (("alpha", self.proj_a), ("beta", self.proj_b)):
            entry = by_name[name]
            self.assertEqual(entry["path"], str(root))
            self.assertEqual(entry["head_sha"], _git(root, "rev-parse", "HEAD"))
            self.assertFalse(entry["dirty"])
            self.assertEqual(len(entry["manifest_digest"]), 64)
        self.assertEqual(by_name["alpha"]["session_ids"], ["sess-alpha-1"])
        self.assertEqual(by_name["beta"]["session_ids"], [])
        self.assertEqual(
            manifest["anchors"]["solana"],
            {
                "network": "devnet",
                "signature": None,
                "slot": None,
                "status": "simulated",
            },
        )
        # Persisted manifest + snapshots exist and agree with the return value.
        ckpt_dir = self.store / manifest["checkpoint_id"]
        persisted = json.loads((ckpt_dir / "manifest.json").read_text())
        self.assertEqual(persisted, manifest)
        for entry in manifest["projects"]:
            snapshot = json.loads(
                (ckpt_dir / ("%s.json" % entry["name"])).read_text()
            )
            self.assertEqual(
                _canonical_digest(snapshot), entry["manifest_digest"]
            )
            self.assertTrue(snapshot["files"])

    # AC-CKPT-2: produced manifest validates; missing fields fail loudly.
    def test_validate_ok_and_missing_field_raises(self) -> None:
        validate_manifest(self.manifest)  # must not raise
        for field in ("checkpoint_id", "created_at", "trigger_pr", "projects",
                      "anchors", "substrate"):
            broken = copy.deepcopy(self.manifest)
            del broken[field]
            with self.assertRaises(ValueError) as ctx:
                validate_manifest(broken)
            self.assertIn(field, str(ctx.exception))
        for field in ("repo", "number", "sha", "url"):
            broken = copy.deepcopy(self.manifest)
            del broken["trigger_pr"][field]
            with self.assertRaises(ValueError) as ctx:
                validate_manifest(broken)
            self.assertIn(field, str(ctx.exception))
        broken = copy.deepcopy(self.manifest)
        broken["anchors"]["solana"]["network"] = "mainnet-beta"
        with self.assertRaises(ValueError) as ctx:
            validate_manifest(broken)
        self.assertIn("network", str(ctx.exception))

    # AC-CKPT-4: capture -> mutate (add/edit/delete) -> rollback -> equal.
    def test_rollback_restores_byte_equal_state(self) -> None:
        (self.proj_a / "a.txt").write_bytes(b"alpha EDITED\n")
        (self.proj_a / "added.txt").write_bytes(b"brand new\n")
        (self.proj_a / "sub" / "b.txt").unlink()
        (self.proj_b / "main.txt").write_bytes(b"main EDITED\n")
        (self.proj_b / "data" / "extra.txt").write_bytes(b"extra\n")

        result = rollback_checkpoint(self.manifest, str(self.store))

        self.assertEqual(result["checkpoint_id"], self.manifest["checkpoint_id"])
        self.assertTrue(result["success"], result)
        self.assertIsNone(result["error"])
        self.assertEqual(sorted(result["restored"]), ["alpha", "beta"])
        self.assertEqual((self.proj_a / "a.txt").read_bytes(), b"alpha\n")
        self.assertEqual((self.proj_a / "sub" / "b.txt").read_bytes(), b"beta\n")
        self.assertFalse((self.proj_a / "added.txt").exists())
        self.assertEqual((self.proj_b / "main.txt").read_bytes(), b"main\n")
        self.assertEqual(
            (self.proj_b / "data" / "c.txt").read_bytes(), b"gamma\n"
        )
        self.assertFalse((self.proj_b / "data" / "extra.txt").exists())
        by_name = {p["name"]: p for p in self.manifest["projects"]}
        self.assertEqual(
            _git(self.proj_a, "rev-parse", "HEAD"), by_name["alpha"]["head_sha"]
        )
        self.assertEqual(
            _git(self.proj_b, "rev-parse", "HEAD"), by_name["beta"]["head_sha"]
        )

    # AC-CKPT-3 (contract): forced failure restores nothing.
    def test_rollback_all_or_none_on_forced_failure(self) -> None:
        (self.proj_a / "a.txt").write_bytes(b"alpha EDITED\n")
        (self.proj_b / "main.txt").write_bytes(b"main EDITED\n")

        result = rollback_checkpoint(
            self.manifest, str(self.store), fail_projects=("beta",)
        )

        self.assertFalse(result["success"])
        self.assertEqual(result["restored"], [])
        self.assertTrue(result["error"])
        # Both projects remain at their pre-rollback (mutated) state.
        self.assertEqual(
            (self.proj_a / "a.txt").read_bytes(), b"alpha EDITED\n"
        )
        self.assertEqual(
            (self.proj_b / "main.txt").read_bytes(), b"main EDITED\n"
        )

    # AC-CKPT-6: Databend adapter sqlite round-trip + DDL file contents.
    def test_databend_adapter_round_trip_and_ddl(self) -> None:
        payload = {
            "checkpoint_id": "ckpt-test",
            "trigger_pr": dict(TRIGGER_PR),
            "projects": [{"name": "alpha", "manifest_digest": "d" * 64}],
        }
        adapter = DatabendAdapter(path=str(self.base / "databend.sqlite3"))
        with mock.patch.dict(os.environ, {}, clear=True):
            result = adapter.capture(payload)
            restored = adapter.restore(result["digest"])
        self.assertEqual(result["status"], "simulated")
        self.assertEqual(result["digest"], _canonical_digest(payload))
        self.assertEqual(restored, payload)

        ddl = (REPO_ROOT / "schema" / "databend_checkpoint.sql").read_text()
        self.assertIn("CREATE DATABASE IF NOT EXISTS core_checkpoint;", ddl)
        self.assertIn("core_checkpoint.checkpoint_records", ddl)
        for column in ("checkpoint_id", "resource", "digest", "payload",
                       "created_at"):
            self.assertIn(column, ddl)

    # AC-CKPT-7: every default adapter is simulated (never live) w/ digest.
    def test_default_adapters_simulated_without_credentials(self) -> None:
        payload = {"checkpoint_id": "ckpt-x", "projects": []}
        with mock.patch.dict(os.environ, {}, clear=True):
            adapters = default_adapters()
            self.assertEqual(
                set(adapters),
                {"databend", "timescale", "greptime", "dragonfly",
                 "hindsight", "lightrag", "anda"},
            )
            for name, adapter in adapters.items():
                result = adapter.capture(payload)
                self.assertEqual(result["status"], "simulated", name)
                self.assertEqual(len(result["digest"]), 64, name)
                self.assertTrue(
                    all(c in "0123456789abcdef" for c in result["digest"]), name
                )

    # AC-CKPT-8: no secret env value leaks into the manifest; nothing live.
    def test_manifest_contains_no_secret_and_no_fake_live(self) -> None:
        env = {
            "FAKE_SECRET_TOKEN": SECRET,
            "SOME_API_KEY": SECRET,
        }
        with mock.patch.dict(os.environ, env, clear=False):
            manifest = capture_checkpoint(
                projects=self.projects,
                trigger_pr=dict(TRIGGER_PR),
                store_dir=str(self.base / "store2"),
                adapters=default_adapters(),
            )
        blob = json.dumps(manifest)
        self.assertNotIn(SECRET, blob)
        self.assertEqual(manifest["anchors"]["solana"]["status"], "simulated")
        self.assertIsNone(manifest["anchors"]["solana"]["signature"])
        self.assertIsNone(manifest["anchors"]["solana"]["slot"])
        for resource, entry in manifest["substrate"].items():
            self.assertNotEqual(entry["status"], "live", resource)
            self.assertTrue(entry["digest"])
        validate_manifest(manifest)

    def _records(self) -> list[dict[str, Any]]:
        return [
            json.loads(path.read_text())
            for path in (self.store / "rollbacks").glob("*.json")
        ]

    def _capture_with_link_then_mutate(self) -> dict[str, Any]:
        os.symlink("main.txt", self.proj_b / "link")
        manifest = capture_checkpoint(
            projects=self.projects,
            trigger_pr=dict(TRIGGER_PR),
            store_dir=str(self.store),
        )
        (self.proj_a / "a.txt").write_bytes(b"alpha EDITED\n")
        (self.proj_b / "main.txt").write_bytes(b"main EDITED\n")
        (self.proj_b / "link").unlink()  # restoring it calls os.symlink
        return manifest

    def _symlink_failing_once(self, error: BaseException) -> AbstractContextManager[object]:
        real = os.symlink
        calls = []

        def symlink(*args: Any, **kwargs: Any) -> None:
            calls.append(args)
            if len(calls) == 1:
                raise error
            return real(*args, **kwargs)

        return mock.patch("os.symlink", symlink)

    def test_rollback_reattaches_branch_and_keeps_later_commits(self) -> None:
        branch = _git(self.proj_a, "symbolic-ref", "--short", "HEAD")
        captured = _git(self.proj_a, "rev-parse", "HEAD")
        (self.proj_a / "a.txt").write_bytes(b"later\n")
        _git(self.proj_a, "-c", "user.name=t", "-c", "user.email=t@example.invalid",
             "commit", "-q", "-am", "later")
        later = _git(self.proj_a, "rev-parse", "HEAD")

        result = rollback_checkpoint(self.manifest, str(self.store))

        self.assertTrue(result["success"], result)
        self.assertEqual(_git(self.proj_a, "symbolic-ref", "--short", "HEAD"), branch)
        self.assertEqual(_git(self.proj_a, "rev-parse", "HEAD"), captured)
        kept = "refs/core-rollback/%s/branch" % result["rollback_id"]
        self.assertEqual(_git(self.proj_a, "rev-parse", kept), later)
        self.assertEqual([r["state"] for r in self._records()], ["landed"])

    def test_failed_restore_reverts_every_project_and_is_held(self) -> None:
        manifest = self._capture_with_link_then_mutate()

        with self._symlink_failing_once(OSError("disk full")):
            result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertNotIn("revert_errors", result)
        self.assertEqual((self.proj_a / "a.txt").read_bytes(), b"alpha EDITED\n")
        self.assertEqual((self.proj_b / "main.txt").read_bytes(), b"main EDITED\n")
        self.assertFalse(os.path.lexists(self.proj_b / "link"))
        self.assertEqual([r["state"] for r in self._records()], ["held"])

    def test_failed_symlink_restore_keeps_the_link_that_was_there(self) -> None:
        manifest = self._capture_with_link_then_mutate()
        os.symlink("data", self.proj_b / "link")

        with self._symlink_failing_once(OSError("disk full")):
            result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertNotIn("revert_errors", result)
        self.assertEqual(os.readlink(self.proj_b / "link"), "data")

    def test_interrupted_rollback_is_held_and_recoverable(self) -> None:
        class Killed(BaseException):
            pass

        manifest = self._capture_with_link_then_mutate()
        with self._symlink_failing_once(Killed()), self.assertRaises(Killed):
            rollback_checkpoint(manifest, str(self.store))
        (record,) = self._records()
        self.assertEqual(record["state"], "active")
        backup = json.loads(
            (self.store / record["backup_checkpoint_id"] / "manifest.json").read_text()
        )

        result = rollback_checkpoint(backup, str(self.store))

        self.assertTrue(result["success"], result)
        self.assertEqual((self.proj_a / "a.txt").read_bytes(), b"alpha EDITED\n")
        self.assertEqual((self.proj_b / "main.txt").read_bytes(), b"main EDITED\n")
        states = {r["rollback_id"]: r["state"] for r in self._records()}
        self.assertEqual(states[record["rollback_id"]], "held")

    def test_unreadable_file_stops_rollback_before_any_change(self) -> None:
        (self.proj_a / "a.txt").write_bytes(b"alpha EDITED\n")
        (self.proj_a / "added.txt").write_bytes(b"new\n")
        real = Path.open

        def opener(path: Any, *args: Any, **kwargs: Any) -> Any:
            if path.name == "added.txt":
                raise PermissionError("denied")
            return real(path, *args, **kwargs)

        with mock.patch.object(Path, "open", opener):
            result = rollback_checkpoint(self.manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertEqual((self.proj_a / "a.txt").read_bytes(), b"alpha EDITED\n")
        self.assertTrue((self.proj_a / "added.txt").exists())

    def test_capture_repairs_a_truncated_blob(self) -> None:
        blob = self.store / "blobs" / hashlib.sha256(b"alpha\n").hexdigest()
        blob.write_bytes(b"al")

        capture_checkpoint(
            projects=self.projects,
            trigger_pr=dict(TRIGGER_PR),
            store_dir=str(self.store),
        )

        self.assertEqual(blob.read_bytes(), b"alpha\n")

    def test_anchor_digest_covers_file_content(self) -> None:
        digests = []

        def anchor(digest: str, checkpoint_id: str) -> dict[str, str]:
            digests.append(digest)
            return {"status": "simulated"}

        for content in (b"one\n", b"two\n"):
            (self.proj_a / "a.txt").write_bytes(content)
            manifest = capture_checkpoint(
                projects=self.projects,
                trigger_pr=dict(TRIGGER_PR),
                store_dir=str(self.store),
                anchor=anchor,
            )
            body = {k: v for k, v in manifest.items() if k != "anchors"}
            self.assertEqual(digests[-1], _canonical_digest(body))
        self.assertNotEqual(digests[0], digests[1])


class RestoreSafetyTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name).resolve()
        self.store = self.base / "store"
        self.project = _make_repo(
            self.base / "project", {"a.txt": b"a\n", "z.txt": b"z\n"}
        )

    def _capture(self) -> dict[str, Any]:
        return capture_checkpoint(
            projects=[{"name": "p", "path": str(self.project)}],
            trigger_pr=dict(TRIGGER_PR),
            store_dir=str(self.store),
        )

    def _rollback(self, manifest: dict[str, Any]) -> None:
        result = rollback_checkpoint(manifest, str(self.store))
        self.assertTrue(result["success"], result)

    def test_symlinks_to_outside_files_roll_back(self) -> None:
        outside = self.base / "outside"
        outside.write_bytes(b"outside\n")
        os.symlink(outside, self.project / "tool")
        manifest = self._capture()
        (self.project / "a.txt").unlink()
        os.symlink(outside, self.project / "a.txt")

        self._rollback(manifest)

        self.assertFalse((self.project / "a.txt").is_symlink())
        self.assertEqual((self.project / "a.txt").read_bytes(), b"a\n")
        self.assertEqual(os.readlink(self.project / "tool"), str(outside))
        self.assertEqual(outside.read_bytes(), b"outside\n")

    def test_directory_symlinks_are_restored_and_new_ones_removed(self) -> None:
        release = self.project / "releases" / "v1"
        release.mkdir(parents=True)
        (release / "app").write_bytes(b"v1\n")
        os.symlink("releases/v1", self.project / "current")
        manifest = self._capture()
        (self.project / "current").unlink()
        os.symlink("releases", self.project / "extra")
        shutil.rmtree(self.project / "releases" / "v1")
        os.symlink(self.base, self.project / "releases" / "v1")

        self._rollback(manifest)

        self.assertEqual(os.readlink(self.project / "current"), "releases/v1")
        self.assertFalse(os.path.lexists(self.project / "extra"))
        self.assertFalse(release.is_symlink())
        self.assertEqual((release / "app").read_bytes(), b"v1\n")

    def test_file_and_directory_modes_come_back(self) -> None:
        private, script = self.project / "private", self.project / "run.sh"
        vault = self.project / "vault"
        vault.mkdir()
        private.write_bytes(b"private\n")
        script.write_bytes(b"#!/bin/sh\n")
        for path, mode in ((private, 0o700), (script, 0o755), (vault, 0o700)):
            path.chmod(mode)
        manifest = self._capture()
        private.unlink()
        script.chmod(0o600)
        vault.chmod(0o755)

        self._rollback(manifest)

        self.assertEqual(
            [stat.S_IMODE(p.stat().st_mode) for p in (private, script, vault)],
            [0o700, 0o755, 0o700],
        )

    def test_refused_chmod_replaces_the_file(self) -> None:
        target = self.project / "z.txt"
        target.chmod(0o644)
        manifest = self._capture()
        target.chmod(0o600)
        inode = target.stat().st_ino
        real = os.fchmod

        def not_the_owner(fd: int, mode: int) -> None:
            if os.fstat(fd).st_ino == inode:
                raise PermissionError("not the owner")
            real(fd, mode)

        with mock.patch.object(os, "fchmod", not_the_owner):
            self._rollback(manifest)

        self.assertEqual(target.read_bytes(), b"z\n")
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)

    def test_recorded_mode_belongs_to_the_captured_bytes(self) -> None:
        target = self.project / "a.txt"
        target.chmod(0o644)
        secret = self.base / "secret"
        secret.write_bytes(b"secret\n")
        secret.chmod(0o600)
        real = Path.open

        def swap_then_open(path: Path, *args: Any, **kwargs: Any) -> Any:
            if path.name == "a.txt" and secret.exists():
                os.replace(secret, path)
            return real(path, *args, **kwargs)

        with mock.patch.object(Path, "open", swap_then_open):
            manifest = self._capture()
        record = json.loads(
            (self.store / manifest["checkpoint_id"] / "p.json").read_text()
        )
        entry = next(e for e in record["files"] if e["path"] == "a.txt")

        self.assertEqual(entry["sha256"], hashlib.sha256(b"secret\n").hexdigest())
        self.assertEqual(entry["mode"], 0o600)

    def test_old_record_restores_and_keeps_directory_links(self) -> None:
        (self.project / "sub").mkdir()
        manifest = self._capture()
        path = self.store / manifest["checkpoint_id"] / "p.json"
        record = json.loads(path.read_text())
        del record["dir_modes"], record["dir_symlinks"]
        for entry in record["files"]:
            del entry["mode"]
        path.write_text(json.dumps(record))
        manifest["projects"][0]["manifest_digest"] = _canonical_digest(record)
        os.symlink("sub", self.project / "link")
        (self.project / "a.txt").unlink()

        self._rollback(manifest)

        self.assertEqual((self.project / "a.txt").read_bytes(), b"a\n")
        self.assertTrue((self.project / "link").is_symlink())

    def _edit_record(self, manifest: dict[str, Any], edit: Callable[[dict[str, Any]], object], *, redigest: bool = True) -> None:
        path = self.store / manifest["checkpoint_id"] / "p.json"
        record = json.loads(path.read_text())
        edit(record)
        path.write_text(json.dumps(record))
        if redigest:
            manifest["projects"][0]["manifest_digest"] = _canonical_digest(record)

    def _assert_refused(self, manifest: dict[str, Any]) -> None:
        """Rollback fails, leaving the project and its surroundings alone."""
        (self.project / "a.txt").write_bytes(b"a uncommitted\n")
        outside = self.base / "x"
        outside.write_bytes(b"outside\n")

        result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertEqual(
            sorted(p.name for p in self.project.iterdir()),
            [".git", "a.txt", "z.txt"],
        )
        self.assertEqual((self.project / "a.txt").read_bytes(), b"a uncommitted\n")
        self.assertEqual((self.project / "z.txt").read_bytes(), b"z\n")
        self.assertEqual(outside.read_bytes(), b"outside\n")

    def test_directory_holding_a_repository_is_not_replaced_by_a_file(self) -> None:
        (self.project / "lib").write_bytes(b"file\n")
        manifest = self._capture()
        (self.project / "lib").unlink()
        head = self.project / "lib" / ".git" / "HEAD"
        head.parent.mkdir(parents=True)
        head.write_bytes(b"ref: refs/heads/main\n")

        result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertEqual(head.read_bytes(), b"ref: refs/heads/main\n")

    def test_git_link_file_absent_from_the_snapshot_is_kept(self) -> None:
        (self.project / "sub").mkdir()
        manifest = self._capture()
        link = self.project / "sub" / ".git"
        link.write_bytes(b"gitdir: ../.git/modules/sub\n")

        self._rollback(manifest)

        self.assertTrue(link.is_file())

    def test_git_directory_in_any_case_is_neither_captured_nor_touched(self) -> None:
        config = self.project / "sub" / ".GIT" / "config"
        config.parent.mkdir(parents=True)
        config.write_bytes(b"[core]\n")
        manifest = self._capture()
        config.write_bytes(b"[core]\n\tbare = false\n")

        self._rollback(manifest)

        self.assertEqual(config.read_bytes(), b"[core]\n\tbare = false\n")

    def test_recorded_git_link_file_restores_only_while_unchanged(self) -> None:
        link = self.project / "sub" / ".git"
        link.parent.mkdir()
        manifest = self._capture()
        link.write_bytes(b"gitdir: ../.git/modules/sub\n")
        digest = hashlib.sha256(link.read_bytes()).hexdigest()
        (self.store / "blobs" / digest).write_bytes(link.read_bytes())
        self._edit_record(
            manifest,
            lambda record: record["files"].append(
                {"path": "sub/.git", "sha256": digest}
            ),
        )

        self._rollback(manifest)

        link.write_bytes(b"gitdir: elsewhere\n")
        self.assertFalse(rollback_checkpoint(manifest, str(self.store))["success"])
        self.assertEqual(link.read_bytes(), b"gitdir: elsewhere\n")

        read_bytes = Path.read_bytes

        def unreadable(path: Path) -> bytes:
            if path.name == ".git":
                raise PermissionError("denied")
            return read_bytes(path)

        with mock.patch.object(Path, "read_bytes", unreadable):
            self.assertFalse(rollback_checkpoint(manifest, str(self.store))["success"])

    def test_snapshot_path_into_an_excluded_directory_in_any_case_is_refused(self) -> None:
        for rel in ("NODE_MODULES/x.js", "__PyCache__/x.pyc"):
            with self.subTest(rel=rel):
                manifest = self._capture()

                def edit(record: dict[str, Any], path: str = rel) -> None:
                    record["files"][0].update(path=path)

                self._edit_record(manifest, edit)
                self._assert_refused(manifest)

    def test_snapshot_path_naming_git_metadata_itself_is_refused(self) -> None:
        for rel in (".git", "sub/.git", "sub/.GIT"):
            with self.subTest(rel=rel):
                manifest = self._capture()

                def edit(record: dict[str, Any], path: str = rel) -> None:
                    record["files"][0].update(path=path)

                self._edit_record(manifest, edit)
                self._assert_refused(manifest)

    def test_snapshot_path_under_a_recorded_file_is_refused(self) -> None:
        manifest = self._capture()
        self._edit_record(
            manifest,
            lambda record: record["files"].append(
                dict(record["files"][0], path="z.txt/x")
            ),
        )

        self._assert_refused(manifest)

    def test_non_string_symlink_target_and_boolean_mode_are_refused(self) -> None:
        for edit in (
            lambda record: record["symlinks"].append({"path": "l", "target": 7}),
            lambda record: record["files"][0].update(mode=True),
        ):
            manifest = self._capture()
            self._edit_record(manifest, edit)
            self._assert_refused(manifest)

    def test_restore_never_sets_set_id_or_sticky_bits(self) -> None:
        (self.project / "d").mkdir()
        manifest = self._capture()

        def edit(record: dict[str, Any]) -> None:
            for entry in record["files"]:
                entry["mode"] = 0o7755
            record["dir_modes"]["d"] = 0o7755

        self._edit_record(manifest, edit)
        (self.project / "a.txt").unlink()  # recreated; z.txt is only chmodded
        (self.project / "z.txt").chmod(0o4755)  # set since the capture: cleared

        self._rollback(manifest)

        for name in ("a.txt", "z.txt", "d"):
            mode = stat.S_IMODE((self.project / name).stat().st_mode)
            self.assertEqual(mode, 0o755, name)

    def test_parent_swapped_for_a_symlink_cannot_redirect_a_write(self) -> None:
        (self.project / "sub").mkdir()
        (self.project / "sub" / "f").write_bytes(b"inside\n")
        manifest = self._capture()
        (self.project / "sub" / "f").write_bytes(b"edited\n")
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "f").write_bytes(b"outside\n")
        real = os.stat
        swapped: list[bool] = []

        def swap_then_stat(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
            # The race: "sub" turns into a link once restore is inside it.
            if path == "f" and kwargs.get("dir_fd") is not None and not swapped:
                swapped.append(True)
                os.rename(self.project / "sub", self.base / "moved")
                os.symlink(outside, self.project / "sub")
            return real(path, *args, **kwargs)

        with mock.patch("os.stat", swap_then_stat):
            rollback_checkpoint(manifest, str(self.store))

        self.assertTrue(swapped)
        self.assertEqual((outside / "f").read_bytes(), b"outside\n")
        self.assertEqual(os.listdir(outside), ["f"])

    def test_snapshot_path_into_a_store_inside_the_project_is_not_written(self) -> None:
        self.store = self.project / "store"
        manifest = self._capture()
        self._edit_record(
            manifest,
            lambda record: record["files"].append(
                dict(record["files"][0], path="store/planted")
            ),
        )

        result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertFalse((self.store / "planted").exists())

    def test_failed_restore_gives_back_the_staged_index(self) -> None:
        manifest = self._capture()
        (self.project / "a.txt").write_bytes(b"staged\n")
        _git(self.project, "add", "a.txt")
        (self.project / "z.txt").write_bytes(b"z edited\n")
        staged = _git(self.project, "ls-files", "--stage")
        real = os.replace

        def replace(source: str, target: str, **kwargs: Any) -> None:
            if target == "z.txt":
                raise PermissionError("denied")
            return real(source, target, **kwargs)

        with mock.patch("os.replace", replace):
            result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertNotIn("revert_errors", result)
        self.assertEqual(_git(self.project, "ls-files", "--stage"), staged)

    def _rollback_failing_at_new_txt(self, manifest: dict[str, Any]) -> dict[str, Any]:
        (self.project / "new.txt").write_bytes(b"new edited\n")
        real = os.replace

        def replace(source: str, target: str, **kwargs: Any) -> None:
            if target == "new.txt":
                raise PermissionError("denied")
            return real(source, target, **kwargs)

        with mock.patch("os.replace", replace):
            result = rollback_checkpoint(manifest, str(self.store))
        self.assertFalse(result["success"], result)
        return result

    def test_failed_restore_removes_an_index_that_did_not_exist(self) -> None:
        (self.project / "new.txt").write_bytes(b"new\n")
        manifest = self._capture()
        (self.project / ".git" / "index").unlink()

        result = self._rollback_failing_at_new_txt(manifest)

        self.assertNotIn("revert_errors", result)
        self.assertFalse((self.project / ".git" / "index").exists())

    def test_staged_index_comes_back_when_a_ref_cannot_be_reverted(self) -> None:
        branch = _git(self.project, "symbolic-ref", "--short", "HEAD")
        (self.project / "new.txt").write_bytes(b"new\n")
        manifest = self._capture()
        (self.project / "z.txt").write_bytes(b"z later\n")
        _git(self.project, "-c", "user.name=Checkpoint Test",
             "-c", "user.email=ckpt@example.invalid",
             "commit", "-q", "-m", "later", "z.txt")
        _git(self.project, "checkout", "-q", "-b", "other")
        (self.project / "a.txt").write_bytes(b"staged\n")
        _git(self.project, "add", "a.txt")
        staged = _git(self.project, "ls-files", "--stage")
        ref = "refs/heads/%s" % branch
        later = _git(self.project, "rev-parse", ref)
        real = checkpoint._git

        def locked_ref(root: Path, *args: str) -> str:
            # Only the revert moves the branch back to the later commit.
            if args[:3] == ("update-ref", ref, later):
                raise OSError("ref is locked")
            return real(root, *args)

        with mock.patch.object(checkpoint, "_git", locked_ref):
            result = self._rollback_failing_at_new_txt(manifest)

        self.assertIn("revert_errors", result)
        self.assertEqual(_git(self.project, "ls-files", "--stage"), staged)

    def test_files_are_reverted_when_the_index_is_locked(self) -> None:
        (self.project / "new.txt").write_bytes(b"new\n")
        manifest = self._capture()
        (self.project / "a.txt").write_bytes(b"uncommitted\n")
        locked = mock.patch.object(
            checkpoint, "_write_index", side_effect=FileExistsError("index.lock")
        )

        with locked:
            result = self._rollback_failing_at_new_txt(manifest)

        self.assertIn("revert_errors", result)
        self.assertEqual((self.project / "a.txt").read_bytes(), b"uncommitted\n")

    def test_mode_of_a_directory_with_files_comes_back(self) -> None:
        sub = self.project / "sub"
        sub.mkdir()
        (sub / "f").write_bytes(b"f\n")
        sub.chmod(0o750)
        manifest = self._capture()
        sub.chmod(0o700)

        self._rollback(manifest)

        self.assertEqual(stat.S_IMODE(sub.stat().st_mode), 0o750)

    def test_unchanged_read_only_directory_of_another_user_rolls_back(self) -> None:
        sub = self.project / "sub"
        sub.mkdir()
        # A file keeps the restore from pruning and recreating sub, which could reuse its inode.
        (sub / "f").write_bytes(b"f\n")
        sub.chmod(0o555)
        self.addCleanup(sub.chmod, 0o755)
        manifest = self._capture()
        inode = sub.stat().st_ino
        real = os.fchmod

        def not_the_owner(fd: int, mode: int) -> None:
            if os.fstat(fd).st_ino == inode:
                raise PermissionError("not the owner")
            real(fd, mode)

        with mock.patch.object(os, "fchmod", not_the_owner):
            self._rollback(manifest)

        self.assertEqual(stat.S_IMODE(sub.stat().st_mode), 0o555)

    def test_directory_swapped_for_a_symlink_during_capture_fails_it(self) -> None:
        sub = self.project / "sub"
        sub.mkdir()
        outside = self.base / "outside"
        outside.mkdir()
        outside.chmod(0o777)
        real = checkpoint._scan_project

        def scan_then_swap(*args: Any) -> Any:
            found = real(*args)
            sub.rmdir()
            os.symlink(outside, sub)
            return found

        with mock.patch.object(checkpoint, "_scan_project", scan_then_swap):
            with self.assertRaises(OSError):
                self._capture()

    def test_malformed_digest_and_overlapping_paths_are_refused(self) -> None:
        for edit in (
            lambda record: record["files"][0].update(sha256="../../x"),
            lambda record: record["files"][0].update(path=7),
            lambda record: record.update(symlinks=1),
            lambda record: record.update(empty_dirs="d"),
            lambda record: record["empty_dirs"].append("a.txt"),
            lambda record: record["symlinks"].append(
                {"path": "a.txt", "target": str(self.base)}
            ),
        ):
            manifest = self._capture()
            self._edit_record(manifest, edit)
            self._assert_refused(manifest)

    def test_snapshot_path_into_git_metadata_is_refused(self) -> None:
        manifest = self._capture()
        self._edit_record(
            manifest,
            lambda record: record["files"][0].update(path=".git/hooks/pre-commit"),
        )

        self._assert_refused(manifest)
        self.assertFalse((self.project / ".git" / "hooks" / "pre-commit").exists())

    def test_snapshot_path_outside_the_project_is_refused(self) -> None:
        manifest = self._capture()
        self._edit_record(
            manifest, lambda record: record["files"][0].update(path="../x")
        )

        self._assert_refused(manifest)

    def test_snapshot_path_under_a_recorded_symlink_is_refused(self) -> None:
        manifest = self._capture()

        def edit(record: dict[str, Any]) -> None:
            record["symlinks"].append({"path": "door", "target": str(self.base)})
            record["files"].append(dict(record["files"][0], path="door/x"))

        self._edit_record(manifest, edit)

        self._assert_refused(manifest)

    def test_edited_snapshot_with_stale_digest_is_refused(self) -> None:
        manifest = self._capture()
        self._edit_record(
            manifest,
            lambda record: record["files"][0].update(path="other.txt"),
            redigest=False,
        )

        self._assert_refused(manifest)

    def test_corrupted_blob_is_refused(self) -> None:
        manifest = self._capture()
        (self.store / "blobs" / hashlib.sha256(b"a\n").hexdigest()).write_bytes(
            b"tampered\n"
        )

        self._assert_refused(manifest)

    def test_record_without_modes_takes_the_executable_bit_from_git(self) -> None:
        script = self.project / "a.txt"
        script.chmod(0o755)
        _git(self.project, "add", "a.txt")
        _git(
            self.project,
            *("-c", "user.name=t", "-c", "user.email=t@example.invalid"),
            *("commit", "-q", "-m", "exec"),
        )
        manifest = self._capture()

        path = self.store / manifest["checkpoint_id"] / "p.json"
        record = json.loads(path.read_text())
        for entry in record["files"]:
            del entry["mode"]
        script.chmod(0o644)

        # Called directly, so only the restore step can set the bit.
        _restore_tree(self.project, record, self.store / "blobs", self.store)

        self.assertTrue(script.stat().st_mode & stat.S_IXUSR)

    def test_tracked_dependency_files_are_restored_without_following_links(self) -> None:
        dep = self.project / "node_modules" / "dep"
        linked = self.project / "node_modules" / "linked"
        for directory in (dep, linked):
            directory.mkdir(parents=True)
            (directory / "index.js").write_bytes(b"tracked\n")
        _git(self.project, "add", "-f", "node_modules")
        _git(
            self.project,
            *("-c", "user.name=t", "-c", "user.email=t@example.invalid"),
            *("commit", "-q", "-m", "vendor"),
        )
        manifest = self._capture()
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "index.js").write_bytes(b"outside\n")
        (dep / "index.js").unlink()
        os.symlink(outside / "index.js", dep / "index.js")
        shutil.rmtree(linked)
        os.symlink(outside, linked)

        result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertIn("refusing to replace %s" % linked, result["error"])
        self.assertTrue(linked.is_symlink())
        self.assertEqual((outside / "index.js").read_bytes(), b"outside\n")

        linked.unlink()
        self._rollback(manifest)

        self.assertFalse((dep / "index.js").is_symlink())
        self.assertEqual((dep / "index.js").read_bytes(), b"tracked\n")
        self.assertEqual((outside / "index.js").read_bytes(), b"outside\n")

    def test_conflicted_dependency_file_is_left_alone(self) -> None:
        dep = self.project / "node_modules" / "dep.js"
        dep.parent.mkdir()
        identity = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")

        def commit(content: bytes) -> None:
            dep.write_bytes(content)
            _git(self.project, "add", "-f", "node_modules")
            _git(self.project, *identity, "commit", "-q", "-m", "dep")

        commit(b"base\n")
        _git(self.project, "checkout", "-q", "-b", "side")
        commit(b"theirs\n")
        _git(self.project, "checkout", "-q", "-")
        commit(b"ours\n")
        merge = subprocess.run(
            ["git", "-C", str(self.project), *identity, "merge", "-q", "side"],
            capture_output=True,
            check=False,
        )
        self.assertNotEqual(merge.returncode, 0)
        dep.write_bytes(b"resolving\n")

        self.store.mkdir(exist_ok=True)
        _restore_tracked_excluded(self.project, self.store)

        self.assertEqual(dep.read_bytes(), b"resolving\n")

    def test_index_path_leaving_the_excluded_directory_is_refused(self) -> None:
        (self.project / "node_modules").mkdir()
        (self.base / "payload").write_bytes(b"data\n")
        sha = _git(self.project, "hash-object", "-w", str(self.base / "payload"))
        for rel, planted in (
            ("node_modules/../.git/planted", ".git/planted"),
            ("node_modules/../../planted", "../planted"),
        ):
            # git will not add such a name, so the listing is stubbed.
            def listing(root: Path, flag: str, rel: str = rel) -> list[bytes]:
                if flag == "--modified":
                    return [rel.encode()]
                return [("100644 %s 0\t%s" % (sha, rel)).encode()]

            with self.subTest(rel=rel):
                with mock.patch("core_app.checkpoint._ls_files", listing):
                    with self.assertRaises(OSError):
                        _restore_tracked_excluded(self.project, self.store)
                self.assertFalse(os.path.lexists(self.project / planted))

    def test_failing_write_keeps_every_existing_file(self) -> None:
        manifest = self._capture()
        (self.project / "a.txt").write_bytes(b"a uncommitted\n")
        (self.project / "z.txt").write_bytes(b"z uncommitted\n")
        (self.project / "new.txt").write_bytes(b"new\n")
        real = os.replace

        def replace(source: str, target: str, **kwargs: Any) -> None:
            if target == "z.txt":
                raise PermissionError("denied")
            return real(source, target, **kwargs)

        with mock.patch("os.replace", replace):
            result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertNotIn("revert_errors", result)
        self.assertEqual(
            {p.name: p.read_bytes() for p in self.project.iterdir() if p.is_file()},
            {
                "a.txt": b"a uncommitted\n",
                "z.txt": b"z uncommitted\n",
                "new.txt": b"new\n",
            },
        )

    def test_separate_git_dir_repository_rolls_back(self) -> None:
        _git(self.project, "init", "-q", "--separate-git-dir", str(self.base / "gd"))
        manifest = self._capture()
        (self.project / "a.txt").write_bytes(b"a uncommitted\n")

        self._rollback(manifest)

        self.assertEqual((self.project / "a.txt").read_bytes(), b"a\n")
        self.assertTrue((self.project / ".git").is_file())

    def test_locked_index_leaves_the_other_branch_where_it_was(self) -> None:
        _git(self.project, "checkout", "-q", "-b", "feature")
        manifest = self._capture()
        (self.project / "a.txt").write_bytes(b"later\n")
        _git(self.project, "add", "a.txt")
        _git(
            self.project,
            *("-c", "user.name=t", "-c", "user.email=t@example.invalid"),
            *("commit", "-q", "-m", "later"),
        )
        ref = self.project / ".git" / "refs" / "heads" / "feature"
        tip = ref.read_text()
        _git(self.project, "checkout", "-q", "-b", "other")
        (self.project / ".git" / "index.lock").write_bytes(b"")

        result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertEqual(ref.read_text(), tip)
        self.assertEqual(
            (self.project / ".git" / "HEAD").read_text(), "ref: refs/heads/other\n"
        )

    def test_case_alias_of_a_recorded_file_is_renamed_not_deleted(self) -> None:
        (self.project / "README").write_bytes(b"read\n")
        manifest = self._capture()
        os.rename(self.project / "README", self.project / "Readme")
        real = os.lstat

        def insensitive_lstat(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
            if Path(path) == self.project / "README" and not os.path.exists(path):
                path = self.project / "Readme"
            return real(path, *args, **kwargs)

        # Stands in for a filesystem where writing README finds Readme as is.
        # "README" was renamed away above, so only the rename under test can
        # bring that name back.
        with mock.patch("core_app.checkpoint._restore_file"):
            with mock.patch("os.lstat", insensitive_lstat):
                self._rollback(manifest)

        self.assertEqual((self.project / "README").read_bytes(), b"read\n")

    def test_fifo_in_the_way_of_a_directory_is_not_removed(self) -> None:
        (self.project / "sub").mkdir()
        (self.project / "sub" / "f").write_bytes(b"f\n")
        manifest = self._capture()
        shutil.rmtree(self.project / "sub")
        os.mkfifo(self.project / "sub")

        result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertTrue(stat.S_ISFIFO(os.lstat(self.project / "sub").st_mode))

    def test_file_in_the_way_of_a_directory_comes_back_when_restore_fails(self) -> None:
        (self.project / "sub").mkdir()
        (self.project / "sub" / "f").write_bytes(b"f\n")
        manifest = self._capture()
        shutil.rmtree(self.project / "sub")
        (self.project / "sub").write_bytes(b"precious\n")
        real = os.replace

        def replace(source: str, target: str, **kwargs: Any) -> None:
            if target == "f":
                raise PermissionError("denied")
            return real(source, target, **kwargs)

        with mock.patch("os.replace", replace):
            result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertNotIn("revert_errors", result)
        self.assertEqual((self.project / "sub").read_bytes(), b"precious\n")

    def test_recorded_directory_spelled_differently_on_disk_is_not_pruned(self) -> None:
        (self.project / "Assets").mkdir()
        manifest = self._capture()
        os.rename(self.project / "Assets", self.project / "assets")

        def insensitive(real: Callable[..., Any]) -> Callable[..., Any]:
            def call(path: Any, *args: Any, **kwargs: Any) -> Any:
                if isinstance(path, (str, Path)) and Path(path).name == "Assets":
                    path = str(path)[: -len("Assets")] + "assets"
                return real(path, *args, **kwargs)

            return call

        # Stands in for a filesystem where "Assets" opens "assets".
        with mock.patch("os.stat", insensitive(os.stat)):
            with mock.patch("os.open", insensitive(os.open)):
                self._rollback(manifest)

        self.assertTrue((self.project / "assets").is_dir())

    def test_non_canonical_snapshot_path_is_refused(self) -> None:
        manifest = self._capture()
        for spelling in ("./a.txt", "a.txt/"):
            with self.subTest(spelling):

                def edit(record: dict[str, Any], spelling: str = spelling) -> None:
                    record["files"][0]["path"] = spelling

                self._edit_record(manifest, edit)

                self._assert_refused(manifest)

    def test_hard_link_in_another_directory_is_removed_not_renamed(self) -> None:
        (self.project / "A").mkdir()
        (self.project / "A" / "x").write_bytes(b"x\n")
        manifest = self._capture()
        (self.project / "a").mkdir()
        os.link(self.project / "A" / "x", self.project / "a" / "x")

        self._rollback(manifest)

        self.assertEqual((self.project / "A" / "x").read_bytes(), b"x\n")
        self.assertFalse((self.project / "a").exists())

    def test_revert_keeps_extra_files_when_head_cannot_be_moved_back(self) -> None:
        other = _make_repo(self.base / "other", {"b.txt": b"b\n"})
        manifest = capture_checkpoint(
            projects=[
                {"name": "p", "path": str(self.project)},
                {"name": "q", "path": str(other)},
            ],
            trigger_pr=dict(TRIGGER_PR),
            store_dir=str(self.store),
        )
        (self.project / "a.txt").unlink()
        (other / "b.txt").write_bytes(b"b edited\n")
        real = os.replace

        def replace(source: str, target: str, **kwargs: Any) -> None:
            if target == "b.txt":
                # p is restored already; now its HEAD cannot be moved back.
                (self.project / ".git" / "index.lock").write_bytes(b"")
                raise PermissionError("denied")
            return real(source, target, **kwargs)

        with mock.patch("os.replace", replace):
            result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertTrue(result["revert_errors"], result)
        # The backup has no a.txt, but deleting is off after a failed HEAD move.
        self.assertEqual((self.project / "a.txt").read_bytes(), b"a\n")

    def test_hard_link_under_another_spelling_is_not_renamed_over_a_file(self) -> None:
        (self.project / "README").write_bytes(b"read\n")
        manifest = self._capture()
        os.link(self.project / "README", self.project / "readme")

        self._rollback(manifest)

        self.assertEqual((self.project / "README").read_bytes(), b"read\n")
        self.assertFalse((self.project / "readme").exists())

    def test_branch_held_by_another_worktree_is_not_moved(self) -> None:
        main = _git(self.project, "symbolic-ref", "--short", "HEAD")
        tip = _git(self.project, "rev-parse", "HEAD")
        linked = self.base / "linked"
        _git(self.project, "worktree", "add", "-q", "-b", "side", str(linked))
        manifest = capture_checkpoint(
            projects=[{"name": "p", "path": str(linked)}],
            trigger_pr=dict(TRIGGER_PR),
            store_dir=str(self.store),
        )
        self._edit_record(manifest, lambda record: record.update(branch=main))

        result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertIn("refusing to move branch %s" % main, result["error"])
        self.assertEqual(_git(self.project, "rev-parse", main), tip)

    def test_recorded_names_differing_only_in_case_are_both_restored(self) -> None:
        (self.project / "README").write_bytes(b"upper\n")
        (self.project / "Readme").write_bytes(b"title\n")
        manifest = self._capture()
        (self.project / "README").unlink()
        (self.project / "readme").write_bytes(b"lower\n")

        self._rollback(manifest)

        self.assertEqual((self.project / "README").read_bytes(), b"upper\n")
        self.assertEqual((self.project / "Readme").read_bytes(), b"title\n")
        self.assertFalse((self.project / "readme").exists())

    def test_revert_removes_a_project_directory_the_rollback_recreated(self) -> None:
        other = _make_repo(self.base / "other", {"b.txt": b"b\n"})
        manifest = capture_checkpoint(
            projects=[
                {"name": "p", "path": str(self.project)},
                {"name": "q", "path": str(other)},
            ],
            trigger_pr=dict(TRIGGER_PR),
            store_dir=str(self.store),
        )
        shutil.rmtree(self.project)
        (other / "b.txt").write_bytes(b"b uncommitted\n")
        real = os.replace

        def replace(source: str, target: str, **kwargs: Any) -> None:
            if target == "b.txt":
                raise PermissionError("denied")
            return real(source, target, **kwargs)

        with mock.patch("os.replace", replace):
            result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertNotIn("revert_errors", result)
        self.assertFalse(os.path.lexists(self.project))
        self.assertEqual((other / "b.txt").read_bytes(), b"b uncommitted\n")

    def test_commit_landing_during_the_rollback_is_not_dropped(self) -> None:
        branch = _git(self.project, "symbolic-ref", "--short", "HEAD")
        ref = "refs/heads/%s" % branch
        manifest = self._capture()
        later = _git(
            self.project,
            *("-c", "user.name=t", "-c", "user.email=t@example.invalid"),
            *("commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "concurrent"),
        )
        real = checkpoint._git

        def commit_first(root: Path, *args: str) -> str:
            if args[:2] == ("update-ref", ref):
                real(root, "update-ref", ref, later)
            return real(root, *args)

        with mock.patch.object(checkpoint, "_git", commit_first):
            result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertEqual(_git(self.project, "rev-parse", ref), later)

    def _commit(self, message: str) -> None:
        _git(
            self.project,
            *("-c", "user.name=t", "-c", "user.email=t@example.invalid"),
            *("commit", "-q", "-m", message),
        )

    def _commit_dependency(self) -> tuple[dict[str, Any], Path]:
        """Capture, then commit a dependency the captured commit lacks."""
        (self.project / "new.txt").write_bytes(b"new\n")
        manifest = self._capture()
        dep = self.project / "node_modules" / "dep" / "index.js"
        dep.parent.mkdir(parents=True)
        dep.write_bytes(b"vendored\n")
        _git(self.project, "add", "-f", "node_modules")
        self._commit("vendor")
        return manifest, dep

    def test_rollback_deletes_dependency_files_the_commit_lacks(self) -> None:
        manifest, dep = self._commit_dependency()
        untracked = self.project / "node_modules" / "local.js"
        untracked.write_bytes(b"local\n")

        self._rollback(manifest)

        self.assertFalse(dep.parent.exists())
        self.assertEqual(untracked.read_bytes(), b"local\n")

    def test_deleting_a_dependency_does_not_follow_a_symlinked_parent(self) -> None:
        manifest, dep = self._commit_dependency()
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "index.js").write_bytes(b"outside\n")
        shutil.rmtree(dep.parent)
        os.symlink(outside, dep.parent)

        self._rollback(manifest)

        self.assertEqual((outside / "index.js").read_bytes(), b"outside\n")

    def test_dropping_a_dependency_keeps_a_recorded_directory(self) -> None:
        (self.project / "src").mkdir()
        manifest = self._capture()
        dep = self.project / "src" / "node_modules" / "x.js"
        dep.parent.mkdir()
        dep.write_bytes(b"vendored\n")
        _git(self.project, "add", "-f", "src")
        self._commit("vendor")

        self._rollback(manifest)

        self.assertTrue((self.project / "src").is_dir())
        self.assertFalse(dep.parent.exists())

    def test_revert_removes_a_dependency_the_rollback_created(self) -> None:
        dep = self.project / "node_modules" / "dep.js"
        dep.parent.mkdir()
        dep.write_bytes(b"old\n")
        _git(self.project, "add", "-f", "node_modules")
        self._commit("vendor")
        other = _make_repo(self.base / "other", {"b.txt": b"b\n"})
        manifest = capture_checkpoint(
            projects=[
                {"name": "p", "path": str(self.project)},
                {"name": "q", "path": str(other)},
            ],
            trigger_pr=dict(TRIGGER_PR),
            store_dir=str(self.store),
        )
        _git(self.project, "rm", "-q", "-r", "node_modules")
        self._commit("unvendor")
        (other / "b.txt").write_bytes(b"b edited\n")
        real = os.replace
        created = []

        def replace(source: str, target: str, **kwargs: Any) -> None:
            if target == "b.txt":
                created.append(dep.exists())
                raise PermissionError("denied")
            return real(source, target, **kwargs)

        with mock.patch("os.replace", replace):
            result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertNotIn("revert_errors", result)
        self.assertTrue(created[0])  # the first project had already restored it
        self.assertFalse(dep.parent.exists())

    def test_revert_brings_a_deleted_dependency_back(self) -> None:
        other = _make_repo(self.base / "other", {"b.txt": b"b\n"})
        manifest = capture_checkpoint(
            projects=[
                {"name": "p", "path": str(self.project)},
                {"name": "q", "path": str(other)},
            ],
            trigger_pr=dict(TRIGGER_PR),
            store_dir=str(self.store),
        )
        dep = self.project / "node_modules" / "dep.js"
        dep.parent.mkdir()
        dep.write_bytes(b"vendored\n")
        _git(self.project, "add", "-f", "node_modules")
        self._commit("vendor")
        (other / "b.txt").write_bytes(b"b edited\n")
        real = os.replace
        deleted = []

        def replace(source: str, target: str, **kwargs: Any) -> None:
            if target == "b.txt":
                deleted.append(not dep.exists())
                raise PermissionError("denied")
            return real(source, target, **kwargs)

        with mock.patch("os.replace", replace):
            result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertNotIn("revert_errors", result)
        self.assertTrue(deleted[0])  # the first project had already dropped it
        self.assertEqual(dep.read_bytes(), b"vendored\n")

    def test_dependency_file_gives_way_to_the_tracked_directory(self) -> None:
        inner = self.project / "node_modules" / "dep" / "index.js"
        inner.parent.mkdir(parents=True)
        inner.write_bytes(b"old\n")
        _git(self.project, "add", "-f", "node_modules")
        self._commit("directory")
        manifest = self._capture()
        _git(self.project, "rm", "-q", "-r", "node_modules")
        inner.parent.parent.mkdir(exist_ok=True)
        inner.parent.write_bytes(b"now a file\n")
        _git(self.project, "add", "-f", "node_modules")
        self._commit("file")

        self._rollback(manifest)

        self.assertEqual(inner.read_bytes(), b"old\n")

    def _capture_two(self) -> tuple[dict[str, Any], Path]:
        other = _make_repo(self.base / "other", {"b.txt": b"b\n"})
        manifest = capture_checkpoint(
            projects=[
                {"name": "p", "path": str(self.project)},
                {"name": "q", "path": str(other)},
            ],
            trigger_pr=dict(TRIGGER_PR),
            store_dir=str(self.store),
        )
        return manifest, other

    def _rollback_failing_in_other(self, manifest: dict[str, Any], other: Path, meanwhile: Callable[[], object] = lambda: None) -> dict[str, Any]:
        """Fail the second project once the first one is restored."""
        (other / "b.txt").write_bytes(b"b edited\n")
        real = os.replace
        reached: list[bool] = []

        def replace(source: str, target: str, **kwargs: Any) -> None:
            if target == "b.txt":
                reached.append(True)
                meanwhile()
                raise PermissionError("denied")
            return real(source, target, **kwargs)

        with mock.patch("os.replace", replace):
            result = rollback_checkpoint(manifest, str(self.store))
        self.assertTrue(reached, result)
        self.assertFalse(result["success"], result)
        return result

    def _vendor(self, files: dict[str, bytes], message: str) -> None:
        """Replace the tracked ``tool`` and ``node_modules`` trees with ``files``."""
        _git(self.project, "rm", "-q", "-r", "--ignore-unmatch", "tool", "node_modules")
        for rel, content in files.items():
            path = self.project / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            _git(self.project, "add", "-f", rel)
        self._commit(message)

    _DIRECTORY = {"tool/index.js": b"i\n", "tool/node_modules/d.js": b"d\n"}

    def test_dependency_directory_gives_way_to_the_tracked_file(self) -> None:
        self._vendor({"node_modules/x": b"file\n"}, "file")
        manifest = self._capture()
        self._vendor({"node_modules/x/y.js": b"y\n"}, "directory")

        self._rollback(manifest)

        self.assertEqual((self.project / "node_modules" / "x").read_bytes(), b"file\n")

    def test_directory_holding_tracked_dependencies_gives_way_to_a_file(self) -> None:
        self._vendor({"tool": b"file\n"}, "file")
        manifest = self._capture()
        self._vendor(self._DIRECTORY, "directory")

        self._rollback(manifest)

        self.assertEqual((self.project / "tool").read_bytes(), b"file\n")

    def test_revert_turns_a_dependency_directory_back_into_a_file(self) -> None:
        self._vendor({"node_modules/dep/index.js": b"old\n"}, "directory")
        manifest, other = self._capture_two()
        self._vendor({"node_modules/dep": b"now a file\n"}, "file")

        result = self._rollback_failing_in_other(manifest, other)

        self.assertNotIn("revert_errors", result)
        self.assertEqual(
            (self.project / "node_modules" / "dep").read_bytes(), b"now a file\n"
        )

    def test_revert_replaces_a_directory_holding_dependencies_by_the_file(self) -> None:
        self._vendor(self._DIRECTORY, "directory")
        manifest, other = self._capture_two()
        self._vendor({"tool": b"file\n"}, "file")

        result = self._rollback_failing_in_other(manifest, other)

        self.assertNotIn("revert_errors", result)
        self.assertEqual((self.project / "tool").read_bytes(), b"file\n")

    def test_blocked_dependency_directory_fails_the_rollback(self) -> None:
        self._vendor({"node_modules/dep/index.js": b"tracked\n"}, "vendor")
        manifest = self._capture()
        dep = self.project / "node_modules" / "dep"
        shutil.rmtree(dep)
        dep.write_bytes(b"blocker\n")

        result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertIn("refusing to replace %s" % dep, result["error"])
        self.assertEqual(dep.read_bytes(), b"blocker\n")

    def _branch_in_linked_worktree(self) -> Path:
        linked = self.base / "linked"
        _git(self.project, "worktree", "add", "-q", "-b", "feature", str(linked))
        return linked

    def test_branch_being_rebased_in_another_worktree_is_not_moved(self) -> None:
        linked = self._branch_in_linked_worktree()
        identity = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")
        for root, content in ((linked, b"feature\n"), (self.project, b"main\n")):
            (root / "a.txt").write_bytes(content)
            _git(root, *identity, "commit", "-q", "-am", "diverge")
        tip = _git(self.project, "rev-parse", "feature")
        main = _git(self.project, "symbolic-ref", "--short", "HEAD")
        rebase = subprocess.run(
            ["git", "-C", str(linked), *identity, "rebase", main],
            capture_output=True,
            check=False,
        )
        self.assertNotEqual(rebase.returncode, 0)
        manifest = self._capture()
        self._edit_record(manifest, lambda record: record.update(branch="feature"))

        result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertIn("refusing to move branch feature", result["error"])
        self.assertEqual(_git(self.project, "rev-parse", "feature"), tip)

    def test_linked_worktree_of_a_bare_repository_rolls_back(self) -> None:
        bare, work = self.base / "bare.git", self.base / "work"
        branch = _git(self.project, "symbolic-ref", "--short", "HEAD")
        _git(self.project, "clone", "-q", "--bare", str(self.project), str(bare))
        _git(bare, "worktree", "add", "-q", str(work), branch)
        manifest = capture_checkpoint(
            projects=[{"name": "p", "path": str(work)}],
            trigger_pr=dict(TRIGGER_PR),
            store_dir=str(self.store),
        )
        _git(work, "checkout", "-q", "-b", "other")

        self._rollback(manifest)

        self.assertEqual(_git(work, "symbolic-ref", "--short", "HEAD"), branch)

    def _commit_on_moved_branch_during_revert(self, switch_away: bool) -> None:
        branch = _git(self.project, "symbolic-ref", "--short", "HEAD")
        manifest, other = self._capture_two()
        (self.project / "z.txt").write_bytes(b"z later\n")
        _git(self.project, "add", "z.txt")
        self._commit("later")
        if switch_away:
            _git(self.project, "checkout", "-q", "-b", "other")
        theirs: list[str] = []

        def commit() -> None:
            theirs.append(
                _git(
                    self.project,
                    *("-c", "user.name=t", "-c", "user.email=t@example.invalid"),
                    *("commit-tree", "%s^{tree}" % branch, "-p", branch, "-m", "c"),
                )
            )
            _git(self.project, "update-ref", "refs/heads/%s" % branch, theirs[0])

        result = self._rollback_failing_in_other(manifest, other, commit)

        self.assertEqual(_git(self.project, "rev-parse", branch), theirs[0])
        self.assertIn("revert_errors", result)

    def test_revert_keeps_a_commit_made_on_the_restored_branch(self) -> None:
        self._commit_on_moved_branch_during_revert(switch_away=False)

    def test_revert_keeps_a_commit_made_on_a_branch_it_left(self) -> None:
        self._commit_on_moved_branch_during_revert(switch_away=True)

    def test_rollback_during_this_worktrees_own_rebase(self) -> None:
        main = _git(self.project, "symbolic-ref", "--short", "HEAD")
        _git(self.project, "checkout", "-q", "-b", "feature")
        (self.project / "a.txt").write_bytes(b"feature\n")
        _git(self.project, "add", "a.txt")
        self._commit("feature")
        manifest = self._capture()
        _git(self.project, "checkout", "-q", main)
        (self.project / "a.txt").write_bytes(b"main\n")
        _git(self.project, "add", "a.txt")
        self._commit("main")
        rebase = subprocess.run(
            ["git", "-C", str(self.project), "-c", "user.name=t",
             "-c", "user.email=t@example.invalid", "rebase", main, "feature"],
            capture_output=True,
            check=False,
        )
        self.assertNotEqual(rebase.returncode, 0)

        self._rollback(manifest)

        self.assertEqual((self.project / "a.txt").read_bytes(), b"feature\n")

    def test_rollback_during_own_rebase_holding_a_lower_branch(self) -> None:
        main = _git(self.project, "symbolic-ref", "--short", "HEAD")
        _git(self.project, "checkout", "-q", "-b", "low")
        (self.project / "a.txt").write_bytes(b"low\n")
        _git(self.project, "add", "a.txt")
        self._commit("low")
        manifest = self._capture()
        _git(self.project, "checkout", "-q", "-b", "feature")
        (self.project / "z.txt").write_bytes(b"feature\n")
        _git(self.project, "add", "z.txt")
        self._commit("feature")
        _git(self.project, "checkout", "-q", main)
        (self.project / "a.txt").write_bytes(b"main\n")
        _git(self.project, "add", "a.txt")
        self._commit("main")
        rebase = subprocess.run(
            ["git", "-C", str(self.project), "-c", "user.name=t",
             "-c", "user.email=t@example.invalid",
             "rebase", "--update-refs", main, "feature"],
            capture_output=True,
            check=False,
        )
        self.assertNotEqual(rebase.returncode, 0)

        self._rollback(manifest)

        self.assertEqual(_git(self.project, "symbolic-ref", "--short", "HEAD"), "low")
        self.assertEqual((self.project / "a.txt").read_bytes(), b"low\n")

    def test_skip_worktree_entry_behind_a_blocker_is_ignored(self) -> None:
        self._vendor({"node_modules/v/i.js": b"v\n"}, "vendor")
        _git(self.project, "update-index", "--skip-worktree", "node_modules/v/i.js")
        shutil.rmtree(self.project / "node_modules")
        shared = self.base / "shared"
        shared.mkdir()
        os.symlink(shared, self.project / "node_modules")
        manifest = self._capture()

        self._rollback(manifest)

        self.assertTrue((self.project / "node_modules").is_symlink())

    def test_skip_worktree_dependency_the_commit_lacks_is_kept(self) -> None:
        manifest, dep = self._commit_dependency()
        _git(self.project, "update-index", "--skip-worktree", "node_modules/dep/index.js")
        dep.write_bytes(b"local edit\n")

        self._rollback(manifest)

        self.assertEqual(dep.read_bytes(), b"local edit\n")

    def test_unrecorded_attributes_do_not_change_a_restored_dependency(self) -> None:
        dep = self.project / "node_modules" / "dep.js"
        dep.parent.mkdir()
        dep.write_bytes(b"one\ntwo\n")
        _git(self.project, "add", "-f", "node_modules")
        self._commit("vendor")
        manifest = self._capture()
        (self.project / ".gitattributes").write_bytes(b"*.js text eol=crlf\n")
        _git(self.project, "add", ".gitattributes")
        self._commit("attributes")
        dep.write_bytes(b"changed\n")

        self._rollback(manifest)

        self.assertEqual(dep.read_bytes(), b"one\ntwo\n")

    def test_revert_restores_dependencies_after_a_path_fails(self) -> None:
        dep = self.project / "node_modules" / "dep.js"
        dep.parent.mkdir()
        dep.write_bytes(b"old\n")
        (self.project / "k.txt").write_bytes(b"old\n")
        _git(self.project, "add", "-f", "node_modules", "k.txt")
        self._commit("vendor")
        other = _make_repo(self.base / "other", {"b.txt": b"b\n"})
        manifest = capture_checkpoint(
            projects=[
                {"name": "p", "path": str(self.project)},
                {"name": "q", "path": str(other)},
            ],
            trigger_pr=dict(TRIGGER_PR),
            store_dir=str(self.store),
        )
        dep.write_bytes(b"new\n")
        (self.project / "k.txt").write_bytes(b"new\n")
        _git(self.project, "add", "-f", "node_modules", "k.txt")
        self._commit("upgrade")
        (other / "b.txt").write_bytes(b"b edited\n")
        real = os.replace
        failing: list[str] = []

        def replace(source: str, target: str, **kwargs: Any) -> None:
            if target == "b.txt" or (failing and target == "k.txt"):
                failing.append(target)
                raise PermissionError("denied")
            return real(source, target, **kwargs)

        with mock.patch("os.replace", replace):
            result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertIn("b.txt", failing)
        self.assertIn("k.txt", failing)
        self.assertTrue(result["revert_errors"], result)
        self.assertEqual(dep.read_bytes(), b"new\n")

    def test_revert_restores_other_dependencies_when_one_times_out(self) -> None:
        self._vendor({"node_modules/a.js": b"a\n", "node_modules/b.js": b"b\n"}, "v1")
        manifest, other = self._capture_two()
        self._vendor({"node_modules/a.js": b"A\n", "node_modules/b.js": b"B\n"}, "v2")
        real = checkpoint._git_bytes
        hung: list[bool] = []

        def git_bytes(root: Path, *args: str) -> bytes:
            if hung and "--path=node_modules/a.js" in args:
                raise subprocess.TimeoutExpired("git cat-file", 30)
            return real(root, *args)

        with mock.patch.object(checkpoint, "_git_bytes", git_bytes):
            result = self._rollback_failing_in_other(
                manifest, other, lambda: hung.append(True)
            )

        self.assertIn("node_modules/a.js", " ".join(result["revert_errors"]))
        self.assertEqual((self.project / "node_modules" / "b.js").read_bytes(), b"B\n")

    def test_git_timeout_does_not_cut_a_revert_short(self) -> None:
        self._vendor({"node_modules/dep.js": b"old\n"}, "vendor")
        closed = self.project / "closed"
        closed.mkdir()
        manifest, other = self._capture_two()
        self._vendor({"node_modules/dep.js": b"new\n"}, "upgrade")
        closed.chmod(0o500)
        real = checkpoint._git_bytes
        hung: list[bool] = []

        def git_bytes(root: Path, *args: str) -> bytes:
            if hung and args[0] == "cat-file":
                raise subprocess.TimeoutExpired("git cat-file", 30)
            return real(root, *args)

        with mock.patch.object(checkpoint, "_git_bytes", git_bytes):
            result = self._rollback_failing_in_other(
                manifest, other, lambda: hung.append(True)
            )

        self.assertIn("timed out", " ".join(result["revert_errors"]))
        # Directory modes are set after the step that timed out.
        self.assertEqual(stat.S_IMODE(closed.stat().st_mode), 0o500)

    def test_revert_keeps_dependency_edits_of_a_project_captured_unborn(self) -> None:
        self.project = self.base / "unborn"
        self.project.mkdir()
        _git(self.project, "init", "-q")
        manifest, other = self._capture_two()
        self._vendor({"node_modules/dep.js": b"committed\n"}, "vendor")
        dep = self.project / "node_modules" / "dep.js"
        dep.write_bytes(b"uncommitted\n")

        self._rollback_failing_in_other(manifest, other)

        self.assertEqual(dep.read_bytes(), b"uncommitted\n")

    def _assert_refused_keeping_a_dependency_edit(self, manifest: dict[str, Any], dep: Path, error: str) -> None:
        dep.write_bytes(b"uncommitted\n")

        result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertIn(error, result["error"])
        self.assertEqual(dep.read_bytes(), b"uncommitted\n")

    def test_stale_index_lock_keeps_an_edited_dependency(self) -> None:
        dep = self.project / "node_modules" / "dep.js"
        self._vendor({"node_modules/dep.js": b"committed\n"}, "vendor")
        manifest = self._capture()
        (self.project / ".git" / "index.lock").write_bytes(b"")

        self._assert_refused_keeping_a_dependency_edit(manifest, dep, "index.lock")

    def test_branch_held_elsewhere_keeps_an_edited_dependency(self) -> None:
        dep = self.project / "node_modules" / "dep.js"
        self._vendor({"node_modules/dep.js": b"committed\n"}, "vendor")
        branch = _git(self.project, "symbolic-ref", "--short", "HEAD")
        manifest = self._capture()
        _git(self.project, "checkout", "-q", "-b", "other")
        _git(self.project, "worktree", "add", "-q", str(self.base / "linked"), branch)

        self._assert_refused_keeping_a_dependency_edit(
            manifest, dep, "refusing to move branch"
        )

    def test_branch_and_index_come_back_when_head_cannot_be(self) -> None:
        identity = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")
        _git(self.project, "checkout", "-q", "-b", "feature")
        manifest = self._capture()
        (self.project / "a.txt").write_bytes(b"later\n")
        _git(self.project, *identity, "commit", "-q", "-am", "later")
        later = _git(self.project, "rev-parse", "feature")
        _git(self.project, "checkout", "-q", "-b", "other")
        (self.project / "a.txt").write_bytes(b"staged\n")
        _git(self.project, "add", "a.txt")
        staged = _git(self.project, "ls-files", "--stage")
        real = checkpoint._git

        def fails_after_moving(root: Path, *args: str) -> str:
            result = real(root, *args)
            if args[0] in ("checkout", "reset"):
                raise OSError("%s failed" % args[0])
            return result

        with mock.patch.object(checkpoint, "_git", fails_after_moving):
            result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertIn("revert_errors", result)
        self.assertEqual(_git(self.project, "rev-parse", "feature"), later)
        self.assertEqual(_git(self.project, "ls-files", "--stage"), staged)


if __name__ == "__main__":
    unittest.main()
