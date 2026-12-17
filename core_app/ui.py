"""Static Omp live UI: ``GET /ui``, ``/ui/app.js`` and ``/ui/app.css``.

A fixed three-entry whitelist served from ``core_app/static``; no request
data ever reaches a filesystem path. Every response carries the strict
security headers of the phase 43 contract."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from tornado import web

from .web import CoreHandler

__all__ = ["ui_routes"]

_STATIC_DIR = Path(__file__).parent / "static"

_INDEX: Tuple[str, str] = ("index.html", "text/html; charset=utf-8")
_ASSETS: Dict[str, Tuple[str, str]] = {
    "app.js": ("app.js", "application/javascript; charset=utf-8"),
    "app.css": ("app.css", "text/css; charset=utf-8"),
}

_SECURITY_HEADERS: Dict[str, str] = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; "
        "frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Cross-Origin-Resource-Policy": "same-origin",
}

_cache: Dict[str, bytes] = {}


def _load(filename: str) -> Optional[bytes]:
    """Return the bytes of a whitelisted static file, read once and cached."""
    if filename not in _cache:
        try:
            _cache[filename] = (_STATIC_DIR / filename).read_bytes()
        except OSError:
            return None
    return _cache[filename]


def _serve(handler: web.RequestHandler, entry: Tuple[str, str]) -> None:
    filename, content_type = entry
    for name, value in _SECURITY_HEADERS.items():
        handler.set_header(name, value)
    body = _load(filename)
    if body is None:
        handler.set_status(503)
        handler.set_header("Content-Type", "application/json")
        handler.write(json.dumps({"error": "ui_asset_missing"}))
        return
    handler.set_header("Content-Type", content_type)
    handler.write(body)


class UiIndexHandler(CoreHandler):
    def get(self) -> None:
        _serve(self, _INDEX)


class UiAssetHandler(CoreHandler):
    def get(self, name: str) -> None:
        entry = _ASSETS.get(name)
        if entry is None:
            raise web.HTTPError(404)
        _serve(self, entry)


def ui_routes() -> List[Tuple[str, type]]:
    """Tornado route tuples for the UI (registered by ``make_app``)."""
    return [
        (r"/ui/?", UiIndexHandler),
        (r"/ui/(app\.js|app\.css)", UiAssetHandler),
    ]
