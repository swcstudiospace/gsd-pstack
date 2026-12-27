"""Fault-injection and honesty suites for checkpointing (phase 19).

Covers, against the frozen ``core_app.checkpoint`` / ``core_app.ledger``
contract:

- AC-CKPT-3: rollback is all-or-none. A forced per-project failure
  (``fail_projects``) and a deleted blob in the store must both leave
  every project byte-identical to its pre-rollback (mutated) state,
  with ``success`` False and ``restored`` empty -- zero partially
  restored projects.
- AC-CKPT-2: ``validate_manifest`` rejects a manifest missing any
  top-level field, with a wrong Solana network, or with a bad
  substrate status.
- AC-CKPT-8: a capture made with a secret in the environment writes
  no secret value (or secret-pattern hit) into the manifest or the
  snapshot JSONs.
- AC-CKPT-5: with no Solana credentials in the environment, the
  ledger anchor is ``simulated`` with null signature/slot -- never a
  fabricated live claim.

Deterministic only: real ``git`` via subprocess in tempdirs, no
network, no sleeps.
"""

import copy
import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from core_app.checkpoint import (
    capture_checkpoint,
    rollback_checkpoint,
    validate_manifest,
)
from core_app.ledger import SolanaAnchor

_TRIGGER_PR = {
    "repo": "org/repo",
    "number": 52,
    "sha": "f" * 40,
    "url": "https://example.invalid/org/repo/pull/52",
}

_EXCLUDED_DIRS = {".git", "node_modules", "__pycache__"}

# AC-CKPT-8: simple secret-pattern scan (keywords, not digest shapes --
# 64-hex manifest digests are legitimate content, not secrets).
_SECRET_RE = re.compile(
    r"(?i)(sekret123|secret|password|passwd|credential|token|"
    r"api[_-]?key|private[_-]?key|access[_-]?key|bearer\s+\S+)"
)

_FAKE_SECRET = "sekret123"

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


def _tree_state(root: str | Path) -> dict[str, bytes]:
    """Map of relative path -> bytes for every non-excluded file under root."""
    root = Path(root)
    state = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if _EXCLUDED_DIRS.intersection(rel.parts):
            continue
        state[rel.as_posix()] = path.read_bytes()
    return state


def _run_git(path: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(path), *args],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def _write(path: str | Path, text: str) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text, encoding="utf-8")


def _valid_manifest() -> dict[str, Any]:
    return {
        "checkpoint_id": "ckpt-0123456789abcdef",
        "created_at": "2026-12-14T12:00:00+00:00",
        "trigger_pr": dict(_TRIGGER_PR),
        "projects": [
            {
                "name": "alpha",
                "path": "/tmp/alpha",
                "head_sha": "b" * 40,
                "dirty": False,
                "session_ids": [],
                "manifest_digest": "c" * 64,
            }
        ],
        "anchors": {
            "solana": {
                "network": "devnet",
                "signature": None,
                "slot": None,
                "status": "simulated",
            }
        },
        "substrate": {
            "resource": {"digest": "d" * 64, "status": "simulated"},
        },
    }


class _TwoProjectFixture(unittest.TestCase):
    """Shared fixture: two temp git projects and a capture helper."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.store = self.root / "store"
        self.projects = {
            "alpha": self._make_project("alpha", {"alpha.txt": "alpha one\n"}),
            "beta": self._make_project("beta", {"beta.txt": "beta one\n"}),
        }

    def _make_project(self, name: str, files: dict[str, str]) -> Path:
        path = self.root / name
        path.mkdir()
        subprocess.run(
            ["git", "init", "-q", str(path)],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        for rel, text in files.items():
            _write(path / rel, text)
        _run_git(path, "add", "-A")
        _run_git(
            path,
            "-c", "user.name=Checkpoint Test",
            "-c", "user.email=checkpoint-test@example.invalid",
            "-c", "commit.gpgsign=false",
            "commit", "-q", "-m", "initial",
        )
        return path

    def _capture(self) -> dict[str, Any]:
        return capture_checkpoint(
            projects=[
                {"name": name, "path": str(path)}
                for name, path in sorted(self.projects.items())
            ],
            trigger_pr=dict(_TRIGGER_PR),
            store_dir=str(self.store),
        )

    def _mutate_both(self) -> None:
        _write(self.projects["alpha"] / "alpha.txt", "alpha MUTATED\n")
        _write(self.projects["alpha"] / "alpha-new.txt", "alpha added\n")
        _write(self.projects["beta"] / "beta.txt", "beta MUTATED\n")
        _write(self.projects["beta"] / "beta-new.txt", "beta added\n")

    def _states(self) -> dict[str, dict[str, bytes]]:
        return {name: _tree_state(path) for name, path in self.projects.items()}


class TestRollbackAllOrNone(_TwoProjectFixture):
    """AC-CKPT-3: a failed rollback modifies no project at all."""

    def test_fail_projects_second_leaves_both_untouched(self) -> None:
        manifest = self._capture()
        self._mutate_both()
        pre_rollback = self._states()

        result = rollback_checkpoint(
            manifest, str(self.store), fail_projects={"beta"}
        )

        self.assertFalse(result["success"], result)
        self.assertEqual(result["restored"], [])
        self.assertTrue(result["error"], result)
        self.assertEqual(result["checkpoint_id"], manifest["checkpoint_id"])
        # Zero partially restored: both projects byte-identical to the
        # mutated pre-rollback state (not the captured state).
        self.assertEqual(self._states(), pre_rollback)

    def test_deleted_blob_leaves_both_untouched(self) -> None:
        manifest = self._capture()
        self._mutate_both()
        pre_rollback = self._states()

        blobs = sorted(
            p for p in (self.store / "blobs").iterdir() if p.is_file()
        )
        self.assertTrue(blobs, "capture must persist blobs under store_dir/blobs")
        blobs[0].unlink()

        result = rollback_checkpoint(manifest, str(self.store))

        self.assertFalse(result["success"], result)
        self.assertEqual(result["restored"], [])
        self.assertTrue(result["error"], result)
        self.assertEqual(result["checkpoint_id"], manifest["checkpoint_id"])
        self.assertEqual(self._states(), pre_rollback)


class TestValidateManifestNegatives(unittest.TestCase):
    """AC-CKPT-2: malformed manifests raise ValueError."""

    def test_valid_manifest_passes(self) -> None:
        validate_manifest(_valid_manifest())

    def test_missing_each_top_level_field_raises(self) -> None:
        top_level = [
            "checkpoint_id",
            "created_at",
            "trigger_pr",
            "projects",
            "anchors",
            "substrate",
        ]
        for field in top_level:
            with self.subTest(missing=field):
                broken = copy.deepcopy(_valid_manifest())
                del broken[field]
                with self.assertRaises(ValueError):
                    validate_manifest(broken)

    def test_wrong_network_raises(self) -> None:
        for network in ("mainnet", "devnet-beta", ""):
            with self.subTest(network=network):
                broken = copy.deepcopy(_valid_manifest())
                broken["anchors"]["solana"]["network"] = network
                with self.assertRaises(ValueError):
                    validate_manifest(broken)

    def test_bad_substrate_status_raises(self) -> None:
        for status in ("bogus", "live-ish", ""):
            with self.subTest(status=status):
                broken = copy.deepcopy(_valid_manifest())
                broken["substrate"]["resource"]["status"] = status
                with self.assertRaises(ValueError):
                    validate_manifest(broken)


class TestCaptureSecretScan(_TwoProjectFixture):
    """AC-CKPT-8: no credential value or pattern in capture output."""

    def test_manifest_and_snapshots_contain_no_secret(self) -> None:
        with mock.patch.dict(
            os.environ, {"CORE_FAKE_SECRET": _FAKE_SECRET}
        ):
            manifest = self._capture()

        checkpoint_dir = self.store / manifest["checkpoint_id"]
        manifest_path = checkpoint_dir / "manifest.json"
        self.assertTrue(manifest_path.is_file(), "capture must persist manifest.json")
        snapshot_paths = sorted(
            p
            for p in checkpoint_dir.glob("*.json")
            if p.name != "manifest.json"
        )
        self.assertEqual(
            len(snapshot_paths),
            len(self.projects),
            "one snapshot JSON per project expected",
        )

        texts = {
            "manifest.json": manifest_path.read_text(encoding="utf-8"),
        }
        for path in snapshot_paths:
            texts[path.name] = path.read_text(encoding="utf-8")
        # The returned manifest dict must be clean too, not just its file.
        texts["returned manifest"] = json.dumps(manifest, sort_keys=True)

        for label, text in texts.items():
            with self.subTest(document=label):
                self.assertNotIn(_FAKE_SECRET, text)
                hit = _SECRET_RE.search(text)
                self.assertIsNone(
                    hit,
                    f"secret-pattern hit in {label}: "
                    f"{hit.group(0) if hit else ''!r}",
                )


class TestSolanaLedgerHonesty(unittest.TestCase):
    """AC-CKPT-5: no credentials => simulated nulls, never live."""

    def test_no_credentials_is_simulated_with_nulls(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            anchor = SolanaAnchor().anchor("a" * 64, "ckpt-0123456789abcdef")

        self.assertEqual(
            anchor,
            {
                "network": "devnet",
                "signature": None,
                "slot": None,
                "status": "simulated",
            },
        )


if __name__ == "__main__":
    unittest.main()
