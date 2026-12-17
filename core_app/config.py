"""Configuration for Core, sourced only from the environment (or CLI flags
applied by :mod:`core_app.server` on top of the environment values)."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional

__all__ = ["Config"]

_DEFAULT_HOST = "127.0.0.1"
_DEFAULT_PORT = 8080
_DEFAULT_APP_NAME = "Core"
_DEFAULT_VERSION = "5.0.0"
_DEFAULT_SHUTDOWN_TIMEOUT_S = 5.0
_DEFAULT_MAX_BODY_BYTES = 1_048_576
_DEFAULT_COOKIE_SECURE = False


@dataclass
class Config:
    """Runtime configuration for the Core application."""

    host: str = _DEFAULT_HOST
    port: int = _DEFAULT_PORT
    app_name: str = _DEFAULT_APP_NAME
    version: str = _DEFAULT_VERSION
    shutdown_timeout_s: float = _DEFAULT_SHUTDOWN_TIMEOUT_S
    repo_root: Optional[Path] = None
    max_body_bytes: int = _DEFAULT_MAX_BODY_BYTES
    cookie_secure: bool = _DEFAULT_COOKIE_SECURE

    def resolved_repo_root(self) -> Path:
        """Repo root used by the bridge: ``repo_root`` or the current directory."""
        return self.repo_root if self.repo_root is not None else Path.cwd()

    @classmethod
    def from_env(cls, environ: Optional[Mapping[str, str]] = None) -> "Config":
        """Build a config from ``CORE_*`` environment variables.

        Recognised variables (all optional):

        - ``CORE_HOST`` (default ``127.0.0.1``)
        - ``CORE_PORT`` (default ``8080``; must be an integer)
        - ``CORE_APP_NAME`` (default ``"Core"``)
        - ``CORE_VERSION`` (default ``"5.0.0"``)
        - ``CORE_SHUTDOWN_TIMEOUT_S`` (default ``5.0``; must be a number)
        - ``CORE_REPO_ROOT`` (default unset => current directory at use)
        - ``CORE_MAX_BODY_BYTES`` (default ``1048576``; positive integer)
        - ``CORE_COOKIE_SECURE`` (default off; ``1``/``true``/``yes``/``on``
          marks the SSE stream cookie ``Secure``)

        Raises:
            ValueError: if ``CORE_PORT`` is not an integer (or is out of
                range), ``CORE_SHUTDOWN_TIMEOUT_S`` is not a non-negative
                number, ``CORE_MAX_BODY_BYTES`` is not a positive integer,
                or ``CORE_COOKIE_SECURE`` is not a recognized boolean.
        """
        env = os.environ if environ is None else environ

        host = env.get("CORE_HOST") or _DEFAULT_HOST
        app_name = env.get("CORE_APP_NAME") or _DEFAULT_APP_NAME
        version = env.get("CORE_VERSION") or _DEFAULT_VERSION

        raw_port = (env.get("CORE_PORT") or "").strip()
        if not raw_port:
            port = _DEFAULT_PORT
        else:
            try:
                port = int(raw_port)
            except (TypeError, ValueError):
                raise ValueError(
                    f"CORE_PORT must be an integer, got {raw_port!r}"
                ) from None
            if not 0 <= port <= 65535:
                raise ValueError(
                    f"CORE_PORT must be between 0 and 65535, got {port}"
                )

        raw_timeout = (env.get("CORE_SHUTDOWN_TIMEOUT_S") or "").strip()
        if not raw_timeout:
            shutdown_timeout_s = _DEFAULT_SHUTDOWN_TIMEOUT_S
        else:
            try:
                shutdown_timeout_s = float(raw_timeout)
            except (TypeError, ValueError):
                raise ValueError(
                    "CORE_SHUTDOWN_TIMEOUT_S must be a number, "
                    f"got {raw_timeout!r}"
                ) from None
            if not math.isfinite(shutdown_timeout_s) or shutdown_timeout_s < 0:
                raise ValueError(
                    "CORE_SHUTDOWN_TIMEOUT_S must be a finite non-negative "
                    f"number, got {shutdown_timeout_s}"
                )

        raw_root = (env.get("CORE_REPO_ROOT") or "").strip()
        repo_root = Path(raw_root) if raw_root else None

        raw_max = (env.get("CORE_MAX_BODY_BYTES") or "").strip()
        if not raw_max:
            max_body_bytes = _DEFAULT_MAX_BODY_BYTES
        else:
            try:
                max_body_bytes = int(raw_max)
            except (TypeError, ValueError):
                raise ValueError(
                    "CORE_MAX_BODY_BYTES must be a positive integer, "
                    f"got {raw_max!r}"
                ) from None
            if max_body_bytes <= 0:
                raise ValueError(
                    "CORE_MAX_BODY_BYTES must be a positive integer, "
                    f"got {max_body_bytes}"
                )

        raw_secure = env.get("CORE_COOKIE_SECURE")
        if raw_secure is None or not raw_secure.strip():
            cookie_secure = _DEFAULT_COOKIE_SECURE
        else:
            lowered = raw_secure.strip().lower()
            if lowered in ("1", "true", "yes", "on"):
                cookie_secure = True
            elif lowered in ("0", "false", "no", "off"):
                cookie_secure = False
            else:
                raise ValueError(
                    "CORE_COOKIE_SECURE must be true/false, "
                    f"got {raw_secure!r}"
                )

        return cls(
            host=host,
            port=port,
            app_name=app_name,
            version=version,
            shutdown_timeout_s=shutdown_timeout_s,
            repo_root=repo_root,
            max_body_bytes=max_body_bytes,
            cookie_secure=cookie_secure,
        )
