"""Tests for core_app.ledger.SolanaAnchor (milestone v5, phase 19).

The no-creds path is the mandatory-pass shape: simulated, null
signature/slot, network devnet. Live is impossible without observed
solana CLI success (transfer signature + confirm slot).
"""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from core_app.ledger import SolanaAnchor

CREDS_ENV = ("SOLANA_PRIVATE_KEY_PATH", "CORE_SOLANA_KEYPAIR", "SOLANA_RPC_URL")


def _env_without_creds(**overrides: str) -> dict[str, str]:
    """Return a patch.dict kwargs dict with credential env vars removed."""
    env = {name: "" for name in CREDS_ENV}
    env.update(overrides)
    return env


class TestSolanaAnchorNoCreds(unittest.TestCase):
    def test_env_cleared_is_simulated_with_nulls(self) -> None:
        with mock.patch.dict(os.environ, _env_without_creds(), clear=False):
            for name in CREDS_ENV:
                os.environ.pop(name, None)
            result = SolanaAnchor().anchor("ab" * 32, "ckpt-123")

        self.assertEqual(
            result,
            {
                "network": "devnet",
                "signature": None,
                "slot": None,
                "status": "simulated",
            },
        )

    def test_env_removed_entirely_is_simulated_with_nulls(self) -> None:
        saved = {name: os.environ.pop(name, None) for name in CREDS_ENV}
        try:
            result = SolanaAnchor().anchor("ab" * 32, "ckpt-123")
        finally:
            for name, value in saved.items():
                if value is not None:
                    os.environ[name] = value

        self.assertEqual(result["network"], "devnet")
        self.assertEqual(result["status"], "simulated")
        self.assertIsNone(result["signature"])
        self.assertIsNone(result["slot"])


class TestSolanaAnchorBogusCreds(unittest.TestCase):
    def test_bogus_keypair_path_never_live(self) -> None:
        env = _env_without_creds(
            SOLANA_PRIVATE_KEY_PATH="/nonexistent/definitely-not-here/keypair.json"
        )
        with mock.patch.dict(os.environ, env, clear=False):
            result = SolanaAnchor().anchor("ab" * 32, "ckpt-123")

        self.assertIn(result["status"], {"simulated", "unavailable"})
        self.assertNotEqual(result["status"], "live")
        self.assertIsNone(result["signature"])
        self.assertIsNone(result["slot"])
        self.assertEqual(result["network"], "devnet")

    def test_bogus_core_solana_keypair_never_live(self) -> None:
        env = _env_without_creds(
            CORE_SOLANA_KEYPAIR="/nonexistent/definitely-not-here/keypair.json"
        )
        with mock.patch.dict(os.environ, env, clear=False):
            result = SolanaAnchor().anchor("ab" * 32, "ckpt-123")

        self.assertIn(result["status"], {"simulated", "unavailable"})
        self.assertNotEqual(result["status"], "live")
        self.assertIsNone(result["signature"])
        self.assertIsNone(result["slot"])
        self.assertEqual(result["network"], "devnet")


class TestSolanaAnchorGarbageEnv(unittest.TestCase):
    def test_never_raises_on_garbage_env_values(self) -> None:
        garbage_values = [
            "::: not a path :::",
            "   ",
            "\t\n",
            "http://[invalid",
            "x" * 10000,
            ".",
            "/",
            "relative/missing/keypair.json",
            "keypair.json\x7f\x01",
        ]
        for var in ("SOLANA_PRIVATE_KEY_PATH", "CORE_SOLANA_KEYPAIR"):
            for value in garbage_values:
                with self.subTest(var=var, value=value[:30]):
                    env = _env_without_creds(**{var: value})
                    with mock.patch.dict(os.environ, env, clear=False):
                        result = SolanaAnchor().anchor("ab" * 32, "ckpt-123")
                    self.assertEqual(
                        set(result), {"network", "signature", "slot", "status"}
                    )
                    self.assertEqual(result["network"], "devnet")
                    self.assertNotEqual(result["status"], "live")
                    self.assertIsNone(result["signature"])
                    self.assertIsNone(result["slot"])

    def test_never_raises_on_garbage_rpc_url_with_bogus_keypair(self) -> None:
        env = _env_without_creds(
            SOLANA_PRIVATE_KEY_PATH="/nonexistent/keypair.json",
            SOLANA_RPC_URL="not a url at all :::",
        )
        with mock.patch.dict(os.environ, env, clear=False):
            result = SolanaAnchor().anchor("ab" * 32, "ckpt-123")

        self.assertNotEqual(result["status"], "live")
        self.assertIsNone(result["signature"])
        self.assertIsNone(result["slot"])

    def test_never_raises_on_garbage_digest_with_bogus_keypair(self) -> None:
        env = _env_without_creds(
            SOLANA_PRIVATE_KEY_PATH="/nonexistent/keypair.json"
        )
        with mock.patch.dict(os.environ, env, clear=False):
            for digest in ("", "   ", None, 12345):
                with self.subTest(digest=repr(digest)):
                    result = SolanaAnchor().anchor(digest, "ckpt-123")  # type: ignore[arg-type]  # garbage digests on purpose
                    self.assertNotEqual(result["status"], "live")
                    self.assertIsNone(result["signature"])
                    self.assertIsNone(result["slot"])


class TestSolanaAnchorLiveOnlyOnObservedCliSuccess(unittest.TestCase):
    """Live requires observed transfer signature AND observed confirm slot."""

    def _run_with_fake_cli(self, confirm_stdout: str) -> tuple[dict[str, Any], dict[str, Any], str]:
        digest = "0123456789abcdef" * 4  # 64 hex chars
        seen: dict[str, Any] = {}

        def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            cmd = argv[1]
            if cmd == "address":
                return subprocess.CompletedProcess(
                    argv, 0, stdout="FakePubkey1111111111111111111111111111\n"
                )
            if cmd == "transfer":
                seen["transfer_argv"] = list(argv)
                return subprocess.CompletedProcess(
                    argv,
                    0,
                    stdout="Signature: FakeSignature2222222222222222222222\n",
                )
            if cmd == "confirm":
                seen["confirm_argv"] = list(argv)
                return subprocess.CompletedProcess(argv, 0, stdout=confirm_stdout)
            raise AssertionError(f"unexpected solana command: {argv!r}")

        with tempfile.TemporaryDirectory() as tmp:
            keypair = Path(tmp) / "keypair.json"
            keypair.write_text("[]", encoding="utf-8")  # content never read
            env = _env_without_creds(SOLANA_PRIVATE_KEY_PATH=str(keypair))
            with mock.patch.dict(os.environ, env, clear=False), mock.patch(
                "core_app.ledger.shutil.which", return_value="/usr/bin/solana"
            ), mock.patch(
                "core_app.ledger.subprocess.run", side_effect=fake_run
            ):
                result = SolanaAnchor().anchor(digest, "ckpt-123")
        return result, seen, digest

    def test_live_only_with_observed_signature_and_slot_and_memo_truncated(self) -> None:
        result, seen, digest = self._run_with_fake_cli(
            json.dumps({"slot": 424242})
        )

        self.assertEqual(result["status"], "live")
        self.assertEqual(result["network"], "devnet")
        self.assertEqual(
            result["signature"], "FakeSignature2222222222222222222222"
        )
        self.assertEqual(result["slot"], 424242)

        transfer_argv = seen["transfer_argv"]
        memo = transfer_argv[transfer_argv.index("--with-memo") + 1]
        self.assertEqual(memo, digest[:32])

    def test_unavailable_when_slot_not_observed_despite_signature(self) -> None:
        result, _seen, _digest = self._run_with_fake_cli(
            json.dumps({"confirmationStatus": "confirmed"})
        )

        self.assertEqual(result["status"], "unavailable")
        self.assertIsNone(result["signature"])
        self.assertIsNone(result["slot"])
        self.assertEqual(result["network"], "devnet")


if __name__ == "__main__":
    unittest.main()
