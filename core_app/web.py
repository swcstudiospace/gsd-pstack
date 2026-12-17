"""Shared Tornado request-handler base for Core (phase 59).

Every Core handler inherits the baseline security headers so JSON, SSE and
static responses share one contract. Route handlers may add or override
specific headers (for example the UI CSP) after ``set_default_headers``.
"""

from __future__ import annotations

from typing import Dict

from tornado import web

__all__ = ["CoreHandler", "SECURITY_HEADERS"]

SECURITY_HEADERS: Dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}


class CoreHandler(web.RequestHandler):
    """RequestHandler that emits the Core security-header baseline."""

    def set_default_headers(self) -> None:
        for name, value in SECURITY_HEADERS.items():
            self.set_header(name, value)
