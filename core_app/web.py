"""Shared Tornado request-handler base for Core (phases 59 and 65).

Every Core handler inherits one contract: the baseline security headers, a
per-request ``X-Request-Id`` (an incoming id is echoed only when it is a safe
token, otherwise a fresh one is minted), JSON error bodies for errors Tornado
raises itself (unknown route, wrong method, unhandled exception), and a
structured access-log line plus request metrics via :func:`log_request`.
Route handlers may add or override headers after ``set_default_headers``.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any, Dict

from tornado import web

__all__ = ["CoreHandler", "NotFoundHandler", "SECURITY_HEADERS", "REQUEST_ID_HEADER", "log_request"]

SECURITY_HEADERS: Dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}

REQUEST_ID_HEADER = "X-Request-Id"
_REQUEST_ID_RE = re.compile(r"[A-Za-z0-9._-]{1,64}")
_ERROR_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    413: "request_too_large",
}

access_logger = logging.getLogger("core.access")


class CoreHandler(web.RequestHandler):
    """RequestHandler with Core's headers, request id and JSON errors."""

    @property
    def request_id(self) -> str:
        cached = self.__dict__.get("_core_request_id")
        if cached is None:
            incoming = self.request.headers.get(REQUEST_ID_HEADER, "")
            cached = incoming if _REQUEST_ID_RE.fullmatch(incoming) else uuid.uuid4().hex[:16]
            self._core_request_id = cached
        return cached

    def set_default_headers(self) -> None:
        for name, value in SECURITY_HEADERS.items():
            self.set_header(name, value)
        self.set_header(REQUEST_ID_HEADER, self.request_id)

    def write_error(self, status_code: int, **kwargs: Any) -> None:
        code = _ERROR_CODES.get(status_code, "internal_error" if status_code >= 500 else "http_error")
        self.set_header("Content-Type", "application/json")
        self.set_header("Cache-Control", "no-store")
        self.finish(json.dumps({"error": code, "request_id": self.request_id}))


class NotFoundHandler(CoreHandler):
    """Default handler: every unmatched route is a JSON 404."""

    def prepare(self) -> None:
        raise web.HTTPError(404)


def log_request(handler: web.RequestHandler) -> None:
    """Application ``log_function``: one JSON line per request, plus metrics.

    Only the path is logged (never the query string, headers or body), so a
    credential carried in a URL cannot reach the log.
    """
    status = handler.get_status()
    seconds = handler.request.request_time()
    route = type(handler).__name__
    metrics = handler.application.settings.get("metrics")
    if metrics is not None:
        metrics.observe(route, handler.request.method, status, seconds)
    level = logging.ERROR if status >= 500 else logging.WARNING if status >= 400 else logging.INFO
    if access_logger.isEnabledFor(level):
        access_logger.log(
            level,
            json.dumps(
                {
                    "event": "request",
                    "method": handler.request.method,
                    "path": handler.request.path,
                    "status": status,
                    "ms": round(seconds * 1000, 1),
                    "route": route,
                    "request_id": getattr(handler, "request_id", None),
                    "remote_ip": handler.request.remote_ip,
                },
                sort_keys=True,
            ),
        )
