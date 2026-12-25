"""In-process request metrics for Core (phase 65), Prometheus text format.

Labels are bounded: the handler class name (a fixed set), a standard HTTP
method (anything else is ``OTHER``) and the status code, never a path or a
query string.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Dict, Tuple, TypedDict

__all__ = ["Metrics"]

_LABEL_RE = re.compile(r"[A-Za-z0-9_]{1,64}")
_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})


class _Snapshot(TypedDict):
    count: Dict[Tuple[str, str, int], int]
    seconds: Dict[str, float]
    calls: Dict[str, int]


class Metrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._started = time.monotonic()
        self._count: Dict[Tuple[str, str, int], int] = {}
        self._seconds: Dict[str, float] = {}
        self._calls: Dict[str, int] = {}

    def observe(self, route: str, method: str, status: int, seconds: float) -> None:
        if _LABEL_RE.fullmatch(route) is None:
            route = "other"
        if method not in _METHODS:
            method = "OTHER"
        with self._lock:
            key = (route, method, int(status))
            self._count[key] = self._count.get(key, 0) + 1
            self._seconds[route] = self._seconds.get(route, 0.0) + max(0.0, seconds)
            self._calls[route] = self._calls.get(route, 0) + 1

    def snapshot(self) -> _Snapshot:
        with self._lock:
            return {"count": dict(self._count), "seconds": dict(self._seconds),
                    "calls": dict(self._calls)}

    def render(self) -> str:
        snap = self.snapshot()
        lines = ["# HELP core_http_requests_total HTTP requests handled.",
                 "# TYPE core_http_requests_total counter"]
        for (route, method, status), value in sorted(snap["count"].items()):
            lines.append('core_http_requests_total{route="%s",method="%s",'
                         'status="%d"} %d' % (route, method, status, value))
        lines += ["# HELP core_http_request_duration_seconds Request time.",
                  "# TYPE core_http_request_duration_seconds summary"]
        for route in sorted(snap["calls"]):
            lines.append('core_http_request_duration_seconds_sum{route="%s"} %.6f'
                         % (route, snap["seconds"][route]))
            lines.append('core_http_request_duration_seconds_count{route="%s"} %d'
                         % (route, snap["calls"][route]))
        lines += ["# HELP core_uptime_seconds Seconds since the app started.",
                  "# TYPE core_uptime_seconds gauge",
                  "core_uptime_seconds %.3f" % (time.monotonic() - self._started)]
        return "\n".join(lines) + "\n"
