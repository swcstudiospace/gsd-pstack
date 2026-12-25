"""Server entrypoint: ``python3 -m core_app.server [--host H] [--port N]``.

Configuration comes from the ``CORE_*`` environment with the ``--host`` /
``--port`` flags overriding it. ``SIGTERM``/``SIGINT`` trigger a graceful
shutdown: the server stops accepting new connections, in-flight requests
are given up to ``shutdown_timeout_s`` to finish, then the process exits
with status 0 and the listening port is released.
"""

from __future__ import annotations

import argparse
import logging
import signal
from typing import List, Optional

from tornado.httpserver import HTTPServer
from tornado.ioloop import IOLoop

from .app import make_app
from .config import Config

__all__ = ["main"]

logger = logging.getLogger(__name__)

_BODY_TIMEOUT_S = 30
_IDLE_TIMEOUT_S = 60


def _parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="core_app.server",
        description="Run the Core HTTP server.",
    )
    parser.add_argument(
        "--host",
        default=None,
        help="Bind address (default: CORE_HOST or 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Bind port (default: CORE_PORT or 8080)",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    """Run the server until SIGTERM/SIGINT; return 0 on graceful exit."""
    logging.basicConfig(level=logging.INFO)
    args = _parse_args(argv)

    config = Config.from_env()
    if args.host is not None:
        config.host = args.host
    if args.port is not None:
        config.port = args.port

    app = make_app(config)
    stream_hub = app.settings.get("stream_hub")
    # The transport cap sits above the app's own, so a moderately oversized body
    # still gets the JSON 413 while a huge one is never buffered.
    server = HTTPServer(
        app,
        max_body_size=4 * config.max_body_bytes,
        body_timeout=_BODY_TIMEOUT_S,
        idle_connection_timeout=_IDLE_TIMEOUT_S,
    )
    server.listen(config.port, address=config.host)
    logger.info("Core listening on %s:%s", config.host, config.port)

    ioloop = IOLoop.current()
    if stream_hub is not None:
        stream_hub.start()
    state = {"stopping": False}

    def _begin_shutdown() -> None:
        if state["stopping"]:
            return
        state["stopping"] = True
        logger.info("Shutting down (timeout %.3fs)...", config.shutdown_timeout_s)
        # Stop accepting new connections immediately.
        server.stop()
        if stream_hub is not None:
            stream_hub.stop()
            stream_hub.close_all()
        deadline = ioloop.time() + max(0.0, float(config.shutdown_timeout_s))

        def _check_connections() -> None:
            connections = getattr(server, "_connections", None)
            active = len(connections) if connections is not None else 0
            if active == 0 or ioloop.time() >= deadline:
                ioloop.stop()
            else:
                ioloop.call_later(0.05, _check_connections)

        _check_connections()

    def _signal_handler(signum: int, frame: object) -> None:
        ioloop.add_callback_from_signal(_begin_shutdown)

    installed_signals = []
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, _signal_handler)
            installed_signals.append(sig)
        except (ValueError, OSError):
            # Not the main thread (or unsupported): no signal handling.
            pass

    try:
        ioloop.start()
    finally:
        for sig in installed_signals:
            try:
                signal.signal(sig, signal.SIG_DFL)
            except (ValueError, OSError):
                pass
        try:
            server.stop()
        except Exception:  # code-quality: allow[swallowed-exception] - shutdown best effort
            pass
        if stream_hub is not None:
            stream_hub.stop()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
