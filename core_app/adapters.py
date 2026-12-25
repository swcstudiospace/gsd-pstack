"""Checkpoint substrate adapters.

Simulated legs are real in-process / local-file round-trips. A leg is
reported ``live`` only when the live-transport conditions are actually
observed (see :class:`DatabendAdapter`); absent credentials a leg is
``simulated`` (or ``unavailable`` when its env-gated live DSN is present
but no live transport is implemented). No leg ever fabricates a live
result.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import sqlite3
import stat
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

__all__ = [
    "SimulatedAdapter",
    "DatabendAdapter",
    "TimescaleAdapter",
    "GreptimeAdapter",
    "DragonflyAdapter",
    "HindsightAdapter",
    "LightRAGAdapter",
    "AndaAdapter",
    "default_adapters",
]


def _canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _payload_digest(payload: Any) -> str:
    return hashlib.sha256(_canonical(payload)).hexdigest()


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


class SimulatedAdapter:
    """In-memory simulated leg: capture/restore round-trip by digest."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.resource = name
        self._store: Dict[str, Any] = {}

    def capture(self, payload: Any) -> Dict[str, Any]:
        digest = _payload_digest(payload)
        self._store[digest] = copy.deepcopy(payload)
        return {"digest": digest, "status": "simulated"}

    def restore(self, digest_or_payload: Any) -> Any:
        if isinstance(digest_or_payload, dict):
            if "digest" in digest_or_payload and isinstance(
                digest_or_payload["digest"], str
            ):
                digest = digest_or_payload["digest"]
            else:
                digest = _payload_digest(digest_or_payload)
        else:
            digest = str(digest_or_payload)
        stored = self._store.get(digest)
        return copy.deepcopy(stored) if stored is not None else None


class _EnvGatedSimulatedAdapter(SimulatedAdapter):
    """Simulated leg that reports unavailable when its live DSN env is set.

    No live transport is implemented for these legs, so a present DSN can
    never be reported as live; it is reported unavailable instead.
    """

    _env_vars: tuple[str, ...] = ()

    def __init__(self, name: str) -> None:
        super().__init__(name)

    def capture(self, payload: Any) -> Dict[str, Any]:
        result = super().capture(payload)
        if any(os.environ.get(var) for var in self._env_vars):
            return {"digest": result["digest"], "status": "unavailable"}
        return result


class TimescaleAdapter(_EnvGatedSimulatedAdapter):
    _env_vars = ("CORE_TIMESCALE_DSN", "CORE_TIMESCALEDB_DSN")

    def __init__(self, name: str = "timescale") -> None:
        super().__init__(name)


class GreptimeAdapter(_EnvGatedSimulatedAdapter):
    _env_vars = ("CORE_GREPTIME_DSN", "CORE_GREPTIMEDB_DSN")

    def __init__(self, name: str = "greptime") -> None:
        super().__init__(name)


class DragonflyAdapter(_EnvGatedSimulatedAdapter):
    _env_vars = ("CORE_DRAGONFLY_DSN", "CORE_DRAGONFLYDB_DSN")

    def __init__(self, name: str = "dragonfly") -> None:
        super().__init__(name)


class HindsightAdapter(_EnvGatedSimulatedAdapter):
    _env_vars = ("CORE_HINDSIGHT_DSN",)

    def __init__(self, name: str = "hindsight") -> None:
        super().__init__(name)


class LightRAGAdapter(_EnvGatedSimulatedAdapter):
    _env_vars = ("CORE_LIGHTRAG_DSN",)

    def __init__(self, name: str = "lightrag") -> None:
        super().__init__(name)


class AndaAdapter(_EnvGatedSimulatedAdapter):
    _env_vars = ("CORE_ANDA_DSN",)

    def __init__(self, name: str = "anda") -> None:
        super().__init__(name)


# Backwards-friendly alias spelling.
LightragAdapter = LightRAGAdapter

_SQLITE_DDL = (
    "CREATE TABLE IF NOT EXISTS checkpoint_records "
    "(checkpoint_id TEXT, resource TEXT, digest TEXT, payload TEXT)"
)
_SQLITE_FILENAME = "databend.sqlite3"
# All bendsql inherits: the server environment holds unrelated secrets.
_BENDSQL_ENV_VARS = (
    "PATH", "HOME", "SSL_CERT_FILE", "SSL_CERT_DIR",
    "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
    "http_proxy", "https_proxy", "no_proxy",
)


class DatabendAdapter:
    """Databend leg backed by a local sqlite3 database mirroring the DDL.

    The database is in memory unless ``path`` names a file (kept 0600).

    The sqlite round-trip is the simulated leg. Status is ``live`` only
    when ``CORE_DATABEND_LIVE=1``, ``DATABEND_DSN`` is set, a ``bendsql``
    binary is present, and a real INSERT + SELECT round-trip through
    bendsql succeeds and is observed; any failure there is
    ``unavailable``. Otherwise the status is ``simulated``.
    """

    def __init__(self, path: Optional[Any] = None, **kwargs: Any) -> None:
        if path is None:
            path = kwargs.get("db_path") or kwargs.get("sqlite_path") or ":memory:"
        self.name = "databend"
        self.resource = "databend"
        self.path = str(path)
        self._mem_conn: Optional[sqlite3.Connection] = None
        if self.path == ":memory:":
            self._mem_conn = sqlite3.connect(":memory:")
            self._mem_conn.execute(_SQLITE_DDL)
            self._mem_conn.commit()

    # -- sqlite plumbing -------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        if self.path == ":memory:":
            if self._mem_conn is None:
                raise RuntimeError("in-memory connection is not initialized")
            return self._mem_conn
        path = Path(self.path).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        # Create owner-only before sqlite would apply the umask; refuse symlinks.
        flags = os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
        fd = os.open(path, flags, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
                raise PermissionError(f"{path} is not a regular file owned by this user")
            os.fchmod(fd, 0o600)  # the mode above applies to new files only
            conn = sqlite3.connect(str(path))
            # sqlite has now opened the file by name and holds that descriptor:
            # refuse one swapped in (or removed) since the check.
            try:
                unchanged = os.path.samestat(info, os.lstat(path))
            except FileNotFoundError:
                unchanged = False
            if not unchanged:
                conn.close()
                raise PermissionError(f"{path} was replaced while being opened")
        finally:
            os.close(fd)
        conn.execute(_SQLITE_DDL)
        conn.commit()
        return conn

    def _close(self, conn: sqlite3.Connection) -> None:
        if conn is not self._mem_conn:
            conn.close()

    def _write_record(self, checkpoint_id: str, digest: str, payload_json: str) -> None:
        conn = self._connect()
        try:
            conn.execute(_SQLITE_DDL)
            conn.execute(
                "DELETE FROM checkpoint_records WHERE digest = ?", (digest,)
            )
            conn.execute(
                "INSERT INTO checkpoint_records "
                "(checkpoint_id, resource, digest, payload) VALUES (?, ?, ?, ?)",
                (checkpoint_id, self.resource, digest, payload_json),
            )
            conn.commit()
        finally:
            self._close(conn)

    def _read_record(self, digest: str) -> Optional[str]:
        conn = self._connect()
        try:
            conn.execute(_SQLITE_DDL)
            row = conn.execute(
                "SELECT payload FROM checkpoint_records WHERE digest = ? "
                "ORDER BY rowid LIMIT 1",
                (digest,),
            ).fetchone()
            return row[0] if row else None
        finally:
            self._close(conn)

    # -- bendsql live leg -------------------------------------------------
    def _live_roundtrip(
        self, checkpoint_id: str, digest: str, payload_json: str
    ) -> bool:
        bendsql = shutil.which("bendsql")
        dsn = os.environ.get("DATABEND_DSN") or ""
        if not bendsql or not dsn:
            return False
        created_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        insert_sql = (
            "INSERT INTO core_checkpoint.checkpoint_records "
            "(checkpoint_id, resource, digest, payload, created_at) VALUES ("
            + ", ".join(
                [
                    _sql_literal(checkpoint_id),
                    _sql_literal(self.resource),
                    _sql_literal(digest),
                    _sql_literal(payload_json),
                    _sql_literal(created_at),
                ]
            )
            + ")"
        )
        select_sql = (
            "SELECT digest FROM core_checkpoint.checkpoint_records "
            "WHERE checkpoint_id = " + _sql_literal(checkpoint_id)
            + " AND digest = " + _sql_literal(digest)
        )
        # The DSN carries a password: pass it in the environment, not in argv.
        env = {k: os.environ[k] for k in _BENDSQL_ENV_VARS if k in os.environ}
        env["BENDSQL_DSN"] = dsn
        try:
            inserted = subprocess.run(
                [bendsql, "--query", insert_sql],
                capture_output=True,
                text=True,
                timeout=30,
                env=env,
            )
            if inserted.returncode != 0:
                return False
            selected = subprocess.run(
                [bendsql, "--query", select_sql],
                capture_output=True,
                text=True,
                timeout=30,
                env=env,
            )
            if selected.returncode != 0:
                return False
            return digest in (selected.stdout or "")
        except Exception:
            return False

    def _live_conditions_present(self) -> bool:
        return bool(
            os.environ.get("CORE_DATABEND_LIVE") == "1"
            and os.environ.get("DATABEND_DSN")
            and shutil.which("bendsql")
        )

    # -- capture / restore ------------------------------------------------
    def capture(self, payload: Any) -> Dict[str, Any]:
        digest = _payload_digest(payload)
        payload_json = _canonical(payload).decode("utf-8")
        checkpoint_id = ""
        if isinstance(payload, dict):
            checkpoint_id = str(payload.get("checkpoint_id") or "")
        self._write_record(checkpoint_id, digest, payload_json)
        if self._live_conditions_present():
            if self._live_roundtrip(checkpoint_id, digest, payload_json):
                return {"digest": digest, "status": "live"}
            return {"digest": digest, "status": "unavailable"}
        return {"digest": digest, "status": "simulated"}

    def restore(self, digest_or_payload: Any) -> Any:
        if isinstance(digest_or_payload, dict):
            if "digest" in digest_or_payload and isinstance(
                digest_or_payload["digest"], str
            ):
                digest = digest_or_payload["digest"]
            else:
                digest = _payload_digest(digest_or_payload)
        else:
            digest = str(digest_or_payload)
        payload_json = self._read_record(digest)
        if payload_json is None:
            return None
        try:
            return json.loads(payload_json)
        except ValueError:
            return None


def default_adapters(store_dir: Optional[str] = None) -> Dict[str, Any]:
    """Return a fresh adapter per substrate resource.

    The databend mirror is kept in ``store_dir``, or in memory without one.
    """
    database = (
        None if store_dir is None
        else Path(store_dir).expanduser().resolve() / _SQLITE_FILENAME
    )
    return {
        "databend": DatabendAdapter(database),
        "timescale": TimescaleAdapter(),
        "greptime": GreptimeAdapter(),
        "dragonfly": DragonflyAdapter(),
        "hindsight": HindsightAdapter(),
        "lightrag": LightRAGAdapter(),
        "anda": AndaAdapter(),
    }
