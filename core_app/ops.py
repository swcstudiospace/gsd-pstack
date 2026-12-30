"""Operational endpoints for Core (phase 65): readiness and metrics.

``/health`` stays the liveness probe (the process answers). ``/ready`` says
whether the bridge can actually serve: the repo root is a directory, the tool
registry parses, and the omp-plugin scripts the bridge loads are present. It
reports check names and booleans only (no paths), and turns 503 once shutdown
has begun. ``/metrics`` exposes the
request counters and requires the same bearer token as the bridge.
"""

from __future__ import annotations

import json
from typing import Any, Dict

from .config import Config
from .web import CoreHandler

__all__ = ["ReadyHandler", "MetricsHandler", "readiness", "BRIDGE_SCRIPTS"]

BRIDGE_SCRIPTS = (
    "tool_registry",
    "runner",
    "dispatch_events",
    "dispatch_runtree",
    "dispatch_trace",
    "fanout_dispatch",
    "workflow_stack",
    "workpool_plan",
    "memory_fabric",
    "session_steer",
    "agentic_verify",
    "hitl_queue",
    "issue_sync",
    "pr_merge",
    "superpowers_overlay",
)


def readiness(config: Config) -> Dict[str, Any]:
    root = config.resolved_repo_root()
    checks = {"repo_root": root.is_dir(), "registry": False, "scripts": False}
    scripts = root / "omp-plugin" / "scripts"
    checks["scripts"] = all((scripts / (name + ".py")).is_file() for name in BRIDGE_SCRIPTS)
    registry = root / "omp-plugin" / "registry" / "tools.json"
    try:
        tools = json.loads(registry.read_text(encoding="utf-8")).get("tools")
        checks["registry"] = isinstance(tools, list) and bool(tools)
    except (OSError, ValueError, AttributeError):
        checks["registry"] = False
    from . import app as _app

    return {
        "ready": all(checks.values()),
        "checks": checks,
        "auth_configured": bool(_app._accepted_tokens(checkpoint=False)),
    }


class ReadyHandler(CoreHandler):
    def get(self) -> None:
        from . import app as _app

        config = _app._config_for(self)
        report = readiness(config)
        lifecycle = self.settings.get("lifecycle")
        ready = report["ready"] and not (lifecycle and lifecycle.draining)
        _app._write_json(
            self,
            200 if ready else 503,
            {
                "status": "ready" if ready else "not_ready",
                "checks": report["checks"],
                "auth_configured": report["auth_configured"],
            },
        )


class MetricsHandler(CoreHandler):
    def get(self) -> None:
        from . import app as _app

        if not _app._require_authorized(self):
            return
        metrics = self.settings.get("metrics")
        self.set_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.set_header("Cache-Control", "no-store")
        self.write(metrics.render() if metrics is not None else "")
