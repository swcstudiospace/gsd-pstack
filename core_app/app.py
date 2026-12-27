"""Tornado application wiring for Core: ``/health``, ``/version``,
``POST /dispatch``, ``POST /checkpoints/capture`` and
``POST /checkpoints/rollback`` (phase 19 checkpointing); phase 65 added
``/ready`` (bridge readiness), bearer-gated ``/metrics``, request ids, JSON
errors for unmatched routes and a structured access log. ``POST /dispatch``
honours per-subcommand ``auth``/``wants_config`` metadata and maps
``SubcommandError`` to its HTTP status (phase 42 core bridge). The
``/stream/ticket`` and ``/stream`` endpoints back the phase 55 SSE live
push; phase 58 moved stream auth to an HttpOnly cookie and phase 59 added
shared security headers and a request-body cap. Each app owns its worker
threads (:class:`Lifecycle`) so shutdown can cancel queued jobs."""

from __future__ import annotations

import asyncio
import functools
import hmac
import json
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, TypeGuard, TypeVar

from tornado import web

from . import dispatch as _dispatch
from . import ops, ui
from . import stream as _stream
from .config import Config
from .metrics import Metrics
from .web import CoreHandler, NotFoundHandler, log_request

_Result = TypeVar("_Result")

__all__ = ["Lifecycle", "make_app"]

logger = logging.getLogger(__name__)


class Lifecycle:
    """Per-app worker threads and shutdown state.

    Blocking work runs off the IOLoop so /health, /ready and SSE stay live. One
    worker each: dispatch handlers stay serialised, as do captures and rollbacks.
    """

    def __init__(self) -> None:
        self.dispatch_executor = ThreadPoolExecutor(1, thread_name_prefix="core-dispatch")
        self.checkpoint_executor = ThreadPoolExecutor(1, thread_name_prefix="core-checkpoint")
        #: Capture/rollback requests submitted and not yet answered.
        self.checkpoints_pending = 0
        self.draining = False

    def drain(self) -> None:
        """Refuse new jobs and cancel queued ones; running jobs finish."""
        self.draining = True
        self.dispatch_executor.shutdown(wait=False, cancel_futures=True)
        self.checkpoint_executor.shutdown(wait=False, cancel_futures=True)


def _lifecycle(handler: web.RequestHandler) -> Lifecycle:
    lifecycle: Lifecycle = handler.settings["lifecycle"]
    return lifecycle


async def _on_worker(executor: ThreadPoolExecutor, job: Callable[[], _Result]) -> "asyncio.Future[_Result]":
    """Run ``job`` on ``executor`` and return its finished future.

    A cancelled future means the job was still queued when shutdown began.
    Cancelling the calling task raises ``CancelledError`` as usual.
    """

    def guarded() -> _Result:
        try:
            return job()
        except StopIteration as exc:
            # Python 3.11 cannot set it on a future, which then never finishes.
            raise RuntimeError("job raised StopIteration") from exc

    future = asyncio.get_running_loop().run_in_executor(executor, guarded)
    await asyncio.wait([future])
    return future


def _write_shutting_down(handler: web.RequestHandler) -> None:
    _write_json(handler, 503, {"error": "shutting_down"})


def _reject_draining(handler: web.RequestHandler) -> bool:
    """Return True (and write 503) once shutdown has begun."""
    if not _lifecycle(handler).draining:
        return False
    _write_shutting_down(handler)
    return True


def _write_json(handler: web.RequestHandler, status: int, payload: Dict[str, Any]) -> None:
    body = json.dumps(payload)
    handler.set_status(status)
    handler.set_header("Content-Type", "application/json")
    handler.set_header("Cache-Control", "no-store")
    handler.write(body)


def _reject_oversized_body(handler: web.RequestHandler) -> bool:
    """Return True (and write 413) when the body exceeds the configured cap."""
    config = _config_for(handler)
    if len(handler.request.body or b"") <= config.max_body_bytes:
        return False
    _write_json(handler, 413, {"error": "request_too_large"})
    return True


def _config_for(handler: web.RequestHandler) -> Config:
    config = handler.settings.get("config")
    if isinstance(config, Config):
        return config
    return Config()


class HealthHandler(CoreHandler):
    def get(self) -> None:
        config = _config_for(self)
        _write_json(self, 200, {"status": "ok", "app": config.app_name})


class VersionHandler(CoreHandler):
    def get(self) -> None:
        config = _config_for(self)
        _write_json(self, 200, {"app": config.app_name, "version": config.version})


class DispatchHandler(CoreHandler):
    async def post(self) -> None:
        if _reject_draining(self) or _reject_oversized_body(self):
            return
        payload = _parse_json_object(self)
        if payload is None:
            _write_json(self, 400, {"error": "invalid_request"})
            return

        subcommand = payload.get("subcommand")
        if not isinstance(subcommand, str) or not subcommand.strip():
            _write_json(self, 400, {"error": "invalid_request"})
            return

        args = payload.get("args", {})
        if not isinstance(args, dict):
            _write_json(self, 400, {"error": "invalid_request"})
            return

        handler = _dispatch.get_handler(subcommand)
        if handler is None:
            _write_json(
                self,
                404,
                {"error": "unknown_subcommand", "subcommand": subcommand},
            )
            return

        meta = _dispatch.get_meta(subcommand)
        if meta["auth"] and not _require_authorized(self):
            return

        config = _config_for(self)

        def run() -> str:
            if getattr(handler, "_is_default_version_handler", False):
                result = {"app": config.app_name, "version": config.version}
            elif meta["wants_config"]:
                result = handler(args, config)
            else:
                result = handler(args)
            # Serialize eagerly so a non-JSON-serializable result is
            # reported as a handler error rather than a torn response.
            return json.dumps({"subcommand": subcommand, "result": result})

        try:
            future = await _on_worker(_lifecycle(self).dispatch_executor, run)
            if future.cancelled():  # queued when shutdown began
                _write_shutting_down(self)
                return
            body = future.result()
        except _dispatch.SubcommandError as exc:
            err: Dict[str, Any] = {"error": exc.code}
            if exc.detail:
                err["detail"] = exc.detail
            _write_json(self, exc.status, err)
            return
        except Exception as exc:  # exception text stays in the log
            _log_handler_exception(self, exc)
            _write_json(self, 500, {"error": "handler_error", "request_id": self.request_id})
            return

        self.set_status(200)
        self.set_header("Content-Type", "application/json")
        self.set_header("Cache-Control", "no-store")
        self.write(body)


def _parse_json_object(handler: web.RequestHandler) -> Optional[Dict[str, Any]]:
    """Parse the request body as a JSON object, or ``None`` if invalid."""
    raw = handler.request.body or b""
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None
    if not isinstance(payload, dict):
        return None
    return payload


def _resolve_store_dir(payload: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
    """Resolve ``store_dir``: body value, else ``CORE_CHECKPOINT_STORE``,
    else ``.core-checkpoints`` under the cwd.

    Returns ``(False, None)`` when the body carries a present but invalid
    ``store_dir`` so the caller can answer 400.
    """
    if "store_dir" in payload and payload["store_dir"] is not None:
        value = payload["store_dir"]
        if not isinstance(value, str) or not value.strip():
            return False, None
        return True, value
    env_value = os.environ.get("CORE_CHECKPOINT_STORE")
    if env_value:
        return True, env_value
    return True, ".core-checkpoints"


def _is_non_empty_str(value: Any) -> TypeGuard[str]:
    return isinstance(value, str) and bool(value.strip())


def _is_safe_checkpoint_id(value: Any) -> bool:
    """True when ``value`` is a safe single path component."""
    if not isinstance(value, str) or not value:
        return False
    if value in (".", ".."):
        return False
    if "/" in value or "\\" in value or "\0" in value:
        return False
    try:
        if Path(value).is_absolute():
            return False
    except Exception:
        return False
    if ".." in Path(value).parts or "." in Path(value).parts:
        return False
    return True


# F-3: confine caller-supplied project paths and store_dir to
# registered roots so an unauthenticated caller cannot reach
# arbitrary filesystem trees (e.g. path='/'). Roots come from
# CORE_CHECKPOINT_ROOTS (os.pathsep-separated); when unset, fall
# back to cwd only, and to nothing when cwd is $HOME or contains it,
# as ``/`` does (that would confine nothing). A set variable never
# widens to the fallback. The OS temp dir is not trusted by default:
# registering it would let a caller snapshot and roll back the
# whole shared temp tree. Callers who need temp paths must name
# the roots explicitly. The allowed root itself is never a valid
# project/store path - only strict descendants are.
def _allowed_roots() -> List[Path]:
    raw = os.environ.get("CORE_CHECKPOINT_ROOTS")
    roots: List[Path] = []
    if raw and raw.strip():
        for part in raw.split(os.pathsep):
            part = part.strip()
            if part:
                try:
                    roots.append(Path(part).expanduser().resolve())
                except (OSError, RuntimeError):
                    continue
        return roots
    cwd = Path.cwd().resolve()
    if Path(os.path.expanduser("~")).resolve().is_relative_to(cwd):
        return []
    return [cwd]


def _path_within_roots(path_value: Any, roots: List[Path]) -> bool:
    if not isinstance(path_value, str) or not path_value.strip():
        return False
    try:
        resolved = Path(path_value).expanduser().resolve()
    except Exception:
        return False
    if resolved == Path(resolved.anchor):
        return False
    for root in roots:
        # A path equal to a registered root is not confined: the root
        # is a shared parent (e.g. /tmp or cwd), not a project.
        if resolved == root:
            continue
        try:
            resolved.relative_to(root)
        except ValueError:
            continue
        return True
    return False


def _log_handler_exception(handler: web.RequestHandler, exc: Exception) -> None:
    try:
        handler.log_exception(*(type(exc), exc, exc.__traceback__))
    except Exception:  # code-quality: allow[swallowed-exception] - logging must not mask the error
        pass


def _env_token(*names: str) -> Optional[str]:
    for name in names:
        token = os.environ.get(name, "").strip()
        if token:
            return token
    return None


def _accepted_tokens(checkpoint: bool) -> List[str]:
    """Tokens that authorise a checkpoint route, or else a read route.

    ``CORE_CHECKPOINT_TOKEN``, when set, is the only token for checkpoints, so
    the API token handed to the UI cannot roll trees back. With a single token
    configured it authorises everything.
    """
    own = _env_token("CORE_CHECKPOINT_TOKEN")
    general = _env_token("CORE_API_TOKEN", "CORE_AUTH_TOKEN")
    if checkpoint:
        token = own or general
        return [token] if token else []
    return [token for token in (general, own) if token]


def _is_authorized(handler: web.RequestHandler, checkpoint: bool = False) -> bool:
    """Bearer-token authorization.

    Confinement (_path_within_roots) limits directory scope but does not
    authorize the caller. This check fails closed: when no token is
    configured (or the Authorization header is missing/malformed/wrong)
    the caller is not authorized.
    """
    auth = handler.request.headers.get("Authorization") or ""
    if not auth.startswith("Bearer "):
        return False
    # Tornado decodes headers as latin-1; compare the raw bytes because
    # compare_digest rejects non-ASCII str.
    provided = auth[len("Bearer ") :].strip(" \t").encode("latin-1")
    if not provided:
        return False
    # A list, not a generator: compare every token so timing does not tell
    # which one matched.
    return any(
        [  # noqa: C419
            hmac.compare_digest(provided, token.encode("utf-8", "surrogateescape"))
            for token in _accepted_tokens(checkpoint)
        ]
    )


def _require_authorized(handler: web.RequestHandler, checkpoint: bool = False) -> bool:
    if _is_authorized(handler, checkpoint):
        return True
    _write_json(handler, 401, {"error": "unauthorized"})
    return False


async def _run_checkpoint_job(
    handler: web.RequestHandler, job: Callable[[], Dict[str, Any]]
) -> Optional[Dict[str, Any]]:
    """Run ``job`` on the checkpoint worker.

    Returns its result, or ``None`` after writing the error response. The
    caller writes the success response without awaiting first, so shutdown
    never sees the job as answered before it is.
    """
    lifecycle = _lifecycle(handler)
    lifecycle.checkpoints_pending += 1
    try:
        future = await _on_worker(lifecycle.checkpoint_executor, job)
        if not future.cancelled():
            return future.result()
        _write_shutting_down(handler)  # queued when shutdown began
    except ValueError:
        _write_json(handler, 400, {"error": "invalid_request"})
    except Exception as exc:
        _log_handler_exception(handler, exc)
        _write_json(handler, 500, {"error": "handler_error"})
    finally:
        lifecycle.checkpoints_pending -= 1
    return None


class CheckpointCaptureHandler(CoreHandler):
    """``POST /checkpoints/capture`` - capture one global checkpoint
    over every registered project and return its manifest (200)."""

    async def post(self) -> None:
        if not _require_authorized(self, checkpoint=True):
            return
        if _reject_draining(self) or _reject_oversized_body(self):
            return
        payload = _parse_json_object(self)
        if payload is None:
            _write_json(self, 400, {"error": "invalid_request"})
            return

        trigger_raw = payload.get("trigger_pr")
        projects_raw = payload.get("projects")
        sessions = payload.get("sessions")

        if not isinstance(trigger_raw, dict):
            _write_json(self, 400, {"error": "invalid_request"})
            return
        number = trigger_raw.get("number")
        if (
            not _is_non_empty_str(trigger_raw.get("repo"))
            or not isinstance(number, int)
            or isinstance(number, bool)
            or number < 0
            or not _is_non_empty_str(trigger_raw.get("sha"))
            or not _is_non_empty_str(trigger_raw.get("url"))
        ):
            _write_json(self, 400, {"error": "invalid_request"})
            return
        trigger_pr = {
            "repo": trigger_raw["repo"],
            "number": number,
            "sha": trigger_raw["sha"],
            "url": trigger_raw["url"],
        }

        if not isinstance(projects_raw, list) or not projects_raw:
            _write_json(self, 400, {"error": "invalid_request"})
            return
        projects = []
        seen_names = set()
        for entry in projects_raw:
            if not isinstance(entry, dict):
                _write_json(self, 400, {"error": "invalid_request"})
                return
            if not _is_non_empty_str(entry.get("name")) or not _is_non_empty_str(entry.get("path")):
                _write_json(self, 400, {"error": "invalid_request"})
                return
            name = entry["name"]
            # F-2: plain identifier, no separators/absolute/dot;
            # "manifest" is reserved for manifest.json.
            if (
                name == "manifest"
                or "/" in name
                or "\\" in name
                or "\0" in name
                or name in (".", "..")
                or Path(name).is_absolute()
                or ".." in Path(name).parts
                or "." in Path(name).parts
            ):
                _write_json(self, 400, {"error": "invalid_request"})
                return
            if name in seen_names:
                _write_json(self, 400, {"error": "invalid_request"})
                return
            seen_names.add(name)
            projects.append({"name": entry["name"], "path": entry["path"]})

        if sessions is not None and not isinstance(sessions, dict):
            _write_json(self, 400, {"error": "invalid_request"})
            return
        # F-3: each sessions value must be a list of strings
        if isinstance(sessions, dict):
            for key, value in sessions.items():
                if not isinstance(key, str):
                    _write_json(self, 400, {"error": "invalid_request"})
                    return
                if value is None:
                    continue
                if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                    _write_json(self, 400, {"error": "invalid_request"})
                    return

        ok, store_dir = _resolve_store_dir(payload)
        if not ok or store_dir is None:
            _write_json(self, 400, {"error": "invalid_request"})
            return

        # F-3: confine store_dir and every project path to allowed roots.
        roots = _allowed_roots()
        if not _path_within_roots(store_dir, roots):
            _write_json(self, 400, {"error": "invalid_request"})
            return
        for project in projects:
            if not _path_within_roots(project.get("path"), roots):
                _write_json(self, 400, {"error": "invalid_request"})
                return

        try:
            from .adapters import default_adapters
            from .checkpoint import capture_checkpoint
            from .ledger import SolanaAnchor
        except Exception as exc:  # checkpoint legs not installed
            _log_handler_exception(self, exc)
            _write_json(self, 500, {"error": "handler_error"})
            return

        manifest = await _run_checkpoint_job(
            self,
            functools.partial(
                capture_checkpoint,
                projects=projects,
                trigger_pr=trigger_pr,
                store_dir=store_dir,
                sessions=sessions,
                adapters=default_adapters(store_dir),
                anchor=SolanaAnchor().anchor,
            ),
        )
        if manifest is not None:
            _write_json(self, 200, manifest)


class CheckpointRollbackHandler(CoreHandler):
    """``POST /checkpoints/rollback`` - roll every project of a stored
    checkpoint back (all-or-none) and return the rollback result (200,
    even when the rollback itself failed)."""

    async def post(self) -> None:
        if not _require_authorized(self, checkpoint=True):
            return
        if _reject_draining(self) or _reject_oversized_body(self):
            return
        payload = _parse_json_object(self)
        if payload is None:
            _write_json(self, 400, {"error": "invalid_request"})
            return

        checkpoint_id = payload.get("checkpoint_id")
        if not _is_non_empty_str(checkpoint_id) or checkpoint_id.strip() != checkpoint_id:
            _write_json(self, 400, {"error": "invalid_request"})
            return
        if not _is_safe_checkpoint_id(checkpoint_id):
            _write_json(self, 400, {"error": "invalid_request"})
            return

        ok, store_dir = _resolve_store_dir(payload)
        if not ok or store_dir is None:
            _write_json(self, 400, {"error": "invalid_request"})
            return
        roots = _allowed_roots()
        if not _path_within_roots(store_dir, roots):
            _write_json(self, 400, {"error": "invalid_request"})
            return

        manifest_path = Path(store_dir).expanduser().resolve() / checkpoint_id / "manifest.json"
        try:
            manifest_path.resolve().relative_to(Path(store_dir).expanduser().resolve())
        except ValueError:
            _write_json(self, 400, {"error": "invalid_request"})
            return
        if not manifest_path.is_file():
            _write_json(
                self,
                404,
                {
                    "error": "checkpoint_not_found",
                    "checkpoint_id": checkpoint_id,
                },
            )
            return

        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            _write_json(self, 400, {"error": "invalid_request"})
            return
        if not isinstance(manifest, dict):
            _write_json(self, 400, {"error": "invalid_request"})
            return
        if manifest.get("checkpoint_id") != checkpoint_id or not _is_safe_checkpoint_id(manifest.get("checkpoint_id")):
            _write_json(self, 400, {"error": "invalid_request"})
            return

        # F-3: confine stored manifest paths to allowed roots.
        manifest_projects = manifest.get("projects")
        if isinstance(manifest_projects, list):
            for entry in manifest_projects:
                if isinstance(entry, dict) and entry.get("path") is not None:
                    if not _path_within_roots(entry.get("path"), roots):
                        _write_json(self, 400, {"error": "invalid_request"})
                        return

        try:
            from .checkpoint import rollback_checkpoint
        except Exception as exc:  # checkpoint leg not installed
            _log_handler_exception(self, exc)
            _write_json(self, 500, {"error": "handler_error"})
            return

        result = await _run_checkpoint_job(self, functools.partial(rollback_checkpoint, manifest, store_dir))
        if result is None:
            return
        if result.get("success"):
            logger.info(
                "rollback succeeded checkpoint_id=%s rollback_id=%s request_id=%s",
                checkpoint_id,
                result.get("rollback_id"),
                self.request_id,
            )
        else:
            logger.error(
                "rollback failed checkpoint_id=%s rollback_id=%s request_id=%s error=%s",
                checkpoint_id,
                result.get("rollback_id"),
                self.request_id,
                result.get("error"),
            )
        _write_json(self, 200, result)


class StreamTicketHandler(CoreHandler):
    """``POST /stream/ticket`` - mint a one-time SSE ticket cookie."""

    def post(self) -> None:
        if not _require_authorized(self):
            return
        if _reject_oversized_body(self):
            return
        hub = self.settings.get("stream_hub")
        if hub is None:
            _write_json(self, 503, {"error": "stream_unavailable"})
            return
        minted = hub.mint_ticket()
        ttl = float(minted["ttl_s"])
        config = _config_for(self)
        self.set_cookie(
            _stream.TICKET_COOKIE,
            minted["ticket"],
            path=_stream.TICKET_COOKIE_PATH,
            expires=time.time() + ttl,
            httponly=True,
            secure=bool(config.cookie_secure),
            samesite="Strict",
        )
        _write_json(self, 200, {"ttl_s": ttl})


def make_app(config: Optional[Config] = None) -> web.Application:
    """Create the Tornado application for ``config``.

    If ``config`` is ``None``, it is built from the environment via
    :meth:`core_app.config.Config.from_env`.
    """
    if config is None:
        config = Config.from_env()
    # Imported here: bridge imports core_app.dispatch (avoids an import cycle).
    from . import bridge

    bridge.register()
    _dispatch.bind_config(config)
    stream_hub = _stream.StreamHub(config.resolved_repo_root())
    return web.Application(
        [
            (r"/health/?", HealthHandler),
            (r"/ready/?", ops.ReadyHandler),
            (r"/metrics/?", ops.MetricsHandler),
            (r"/version/?", VersionHandler),
            (r"/dispatch/?", DispatchHandler),
            (r"/checkpoints/capture/?", CheckpointCaptureHandler),
            (r"/checkpoints/rollback/?", CheckpointRollbackHandler),
            (r"/stream/ticket/?", StreamTicketHandler),
            (r"/stream/?", _stream.StreamHandler),
            *ui.ui_routes(),
        ],
        config=config,
        stream_hub=stream_hub,
        lifecycle=Lifecycle(),
        metrics=Metrics(),
        log_function=log_request,
        default_handler_class=NotFoundHandler,
    )
