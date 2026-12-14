"""Tornado application wiring for Core: ``/health``, ``/version`` and
``POST /dispatch``."""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from tornado import web

from . import dispatch as _dispatch
from .config import Config

__all__ = ["make_app"]


def _write_json(handler: web.RequestHandler, status: int, payload: Dict[str, Any]) -> None:
    body = json.dumps(payload)
    handler.set_status(status)
    handler.set_header("Content-Type", "application/json")
    handler.write(body)


def _config_for(handler: web.RequestHandler) -> Config:
    config = handler.settings.get("config")
    if isinstance(config, Config):
        return config
    return Config()


class HealthHandler(web.RequestHandler):
    def get(self) -> None:
        config = _config_for(self)
        _write_json(self, 200, {"status": "ok", "app": config.app_name})


class VersionHandler(web.RequestHandler):
    def get(self) -> None:
        config = _config_for(self)
        _write_json(self, 200, {"app": config.app_name, "version": config.version})


class DispatchHandler(web.RequestHandler):
    def post(self) -> None:
        raw = self.request.body or b""
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            _write_json(self, 400, {"error": "invalid_request"})
            return

        if not isinstance(payload, dict):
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

        config = _config_for(self)
        try:
            if getattr(handler, "_is_default_version_handler", False):
                result = {"app": config.app_name, "version": config.version}
            else:
                result = handler(args)
            # Serialize eagerly so a non-JSON-serializable result is
            # reported as a handler error rather than a torn response.
            body = json.dumps(
                {"subcommand": subcommand, "result": result}
            )
        except Exception as exc:  # handler failure: no traceback to client
            try:
                self.log_exception(*(exc.__class__, exc, exc.__traceback__))
            except Exception:
                pass
            _write_json(
                self, 500, {"error": "handler_error", "detail": str(exc)}
            )
            return

        self.set_status(200)
        self.set_header("Content-Type", "application/json")
        self.write(body)


def make_app(config: Optional[Config] = None) -> web.Application:
    """Create the Tornado application for ``config``.

    If ``config`` is ``None``, it is built from the environment via
    :meth:`core_app.config.Config.from_env`.
    """
    if config is None:
        config = Config.from_env()
    _dispatch.bind_config(config)
    return web.Application(
        [
            (r"/health/?", HealthHandler),
            (r"/version/?", VersionHandler),
            (r"/dispatch/?", DispatchHandler),
        ],
        config=config,
    )
