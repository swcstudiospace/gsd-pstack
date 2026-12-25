"""Solana devnet anchoring for checkpoint manifests.

``SolanaAnchor.anchor`` records a checkpoint manifest digest on Solana
devnet. The digest input is the checkpoint manifest digest hex; the
on-chain memo is ``digest[:32]`` — truncated to 32 characters because of
the Solana memo length limit.

Fail-closed contract (never raises, never fabricates):

- No credentials configured (neither ``SOLANA_PRIVATE_KEY_PATH`` nor
  ``CORE_SOLANA_KEYPAIR`` set to a non-empty value) -> ``simulated``
  with null signature/slot. This is the mandatory no-creds shape.
- Credentials configured -> a live anchor is reported ONLY when the
  ``solana`` CLI is observed to succeed end to end: the keypair's own
  pubkey is read, ``solana transfer <pubkey> 0 --with-memo <memo>``
  returns a parsed signature, and ``solana confirm --output json``
  returns an observed slot. The RPC URL (which may carry an API key)
  reaches the CLI through a private ``--config`` file, never argv.
  If the slot cannot be observed the result stays ``unavailable`` even
  if a signature was seen.
- Every other failure (missing CLI, missing/garbage keypair, CLI error,
  unparsable output, timeouts, unexpected exceptions) -> ``unavailable``
  with null signature/slot.

Signature and slot are therefore null unless status is ``live``, and a
``live`` value always comes from observed CLI output.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

__all__ = ["SolanaAnchor"]

_NETWORK = "devnet"
_DEFAULT_RPC_URL = "https://api.devnet.solana.com"
_KEYPAIR_ENV_VARS = ("SOLANA_PRIVATE_KEY_PATH", "CORE_SOLANA_KEYPAIR")
_CLI_TIMEOUT_S = 30

_SIGNATURE_LABEL_RE = re.compile(r"signature\s*:\s*([A-Za-z0-9_+/=-]+)", re.IGNORECASE)
_SIGNATURE_JSON_RE = re.compile(r'"signature"\s*:\s*"([^"]+)"', re.IGNORECASE)
_SIGNATURE_TOKEN_RE = re.compile(r"\b[1-9A-HJ-NP-Za-km-z]{64,88}\b")
_SLOT_JSON_RE = re.compile(r'"slot"\s*:\s*"?(\d+)"?')


def _result(
    status: str, signature: str | None = None, slot: int | None = None
) -> dict[str, Any]:
    return {
        "network": _NETWORK,
        "signature": signature,
        "slot": slot,
        "status": status,
    }


def _as_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _run_cli(argv: list[str]) -> tuple[str, str] | None:
    """Run a solana CLI command; return (stdout, stderr) or None.

    None covers every failure: exception/timeout from subprocess and
    any non-zero exit code.
    """
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=_CLI_TIMEOUT_S,
        )
    except Exception:
        return None
    try:
        if getattr(proc, "returncode", 1) != 0:
            return None
    except Exception:
        return None
    return _as_text(getattr(proc, "stdout", "")), _as_text(
        getattr(proc, "stderr", "")
    )


def _find_string_field(obj: object, wanted: str) -> str | None:
    """Recursively find a non-empty string value for `wanted` (lowercase)."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(key, str) and key.lower() == wanted:
                if isinstance(value, str) and value.strip():
                    return value.strip()
        for value in obj.values():
            found = _find_string_field(value, wanted)
            if found:
                return found
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            found = _find_string_field(item, wanted)
            if found:
                return found
    return None


def _loads_json_maybe(text: str) -> object:
    """Parse JSON from text, tolerating surrounding non-JSON lines."""
    text = text.strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except (ValueError, TypeError, RecursionError):
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except Exception:
            return None
    return None


def _extract_signature(text: str) -> str | None:
    if not text:
        return None
    parsed = _loads_json_maybe(text)
    if parsed is not None:
        found = _find_string_field(parsed, "signature")
        if found:
            return found
    match = _SIGNATURE_LABEL_RE.search(text)
    if match:
        return match.group(1).strip()
    match = _SIGNATURE_JSON_RE.search(text)
    if match and match.group(1).strip():
        return match.group(1).strip()
    match = _SIGNATURE_TOKEN_RE.search(text)
    if match:
        return match.group(0)
    return None


def _find_slot_field(obj: object) -> int | None:
    """Recursively find an observed integer slot in parsed JSON."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(key, str) and key.lower() == "slot":
                if isinstance(value, bool):
                    continue
                if isinstance(value, int) and value >= 0:
                    return value
                if isinstance(value, str) and value.strip().isdigit():
                    return int(value.strip())
        for value in obj.values():
            found = _find_slot_field(value)
            if found is not None:
                return found
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            found = _find_slot_field(item)
            if found is not None:
                return found
    return None


def _extract_slot(text: str) -> int | None:
    if not text:
        return None
    parsed = _loads_json_maybe(text)
    if parsed is not None:
        slot = _find_slot_field(parsed)
        if slot is not None:
            return slot
    match = _SLOT_JSON_RE.search(text)
    if match:
        try:
            return int(match.group(1))
        except Exception:
            return None
    return None


class SolanaAnchor:
    """Anchor checkpoint digests to Solana devnet, fail-closed.

    The on-chain memo is ``digest[:32]`` (Solana memo limit); see the
    module docstring. ``anchor`` never raises and never fabricates a
    signature or slot.
    """

    def anchor(self, digest: str, checkpoint_id: str) -> dict[str, Any]:
        try:
            keypair_path = self._configured_keypair_path()
            if not keypair_path:
                return _result("simulated")

            if not isinstance(digest, str) or not digest:
                return _result("unavailable")
            memo = digest[:32]
            if not memo.strip():
                return _result("unavailable")

            try:
                if not Path(keypair_path).is_file():
                    return _result("unavailable")
            except Exception:
                return _result("unavailable")

            if shutil.which("solana") is None:
                return _result("unavailable")

            rpc_url = (
                (os.environ.get("SOLANA_RPC_URL") or "").strip()
                or _DEFAULT_RPC_URL
            )

            pubkey = self._own_pubkey(keypair_path)
            if not pubkey:
                return _result("unavailable")

            # NamedTemporaryFile is created 0600; JSON is valid CLI YAML.
            with tempfile.NamedTemporaryFile(
                "w", suffix=".yml", encoding="utf-8"
            ) as config:
                json.dump(
                    {
                        "json_rpc_url": rpc_url,
                        "websocket_url": "",
                        "keypair_path": keypair_path,
                        "address_labels": {},
                        "commitment": "confirmed",
                    },
                    config,
                )
                config.flush()
                signature = self._transfer(pubkey, memo, config.name, keypair_path)
                if not signature:
                    return _result("unavailable")

                slot = self._observed_slot(signature, config.name)
                if slot is None:
                    # Slot must be observed; a signature alone is not live.
                    return _result("unavailable")

            return _result("live", signature=signature, slot=slot)
        except Exception:
            return _result("unavailable")

    @staticmethod
    def _configured_keypair_path() -> str:
        for name in _KEYPAIR_ENV_VARS:
            value = os.environ.get(name)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return ""

    @staticmethod
    def _own_pubkey(keypair_path: str) -> str | None:
        output = _run_cli(["solana", "address", "--keypair", keypair_path])
        if output is None:
            return None
        for line in output[0].splitlines() or output[1].splitlines():
            parts = line.strip().split()
            if parts:
                return parts[0]
        return None

    @staticmethod
    def _transfer(
        pubkey: str, memo: str, config_path: str, keypair_path: str
    ) -> str | None:
        output = _run_cli(
            [
                "solana",
                "transfer",
                pubkey,
                "0",
                "--with-memo",
                memo,
                "--keypair",
                keypair_path,
                "--config",
                config_path,
            ]
        )
        if output is None:
            return None
        return _extract_signature(output[0]) or _extract_signature(output[1])

    @staticmethod
    def _observed_slot(signature: str, config_path: str) -> int | None:
        output = _run_cli(
            [
                "solana",
                "confirm",
                signature,
                "--output",
                "json",
                "--config",
                config_path,
            ]
        )
        if output is None:
            return None
        slot = _extract_slot(output[0])
        if slot is None:
            slot = _extract_slot(output[1])
        return slot
