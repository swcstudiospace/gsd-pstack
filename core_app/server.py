"""Server entrypoint: ``python3 -m core_app.server [--host H] [--port N]``.

Configuration comes from the ``CORE_*`` environment with the ``--host`` /
``--port`` flags overriding it. ``SIGTERM``/``SIGINT`` trigger a graceful
shutdown: the server stops accepting new connections, answers new dispatch and
checkpoint requests with 503, cancels queued jobs and gives in-flight requests
up to ``shutdown_timeout_s`` to finish. A running capture or rollback is
allowed to finish and reply past that timeout, for up to ten minutes. The
process then exits with status 0 and the listening port is released. A job
still running after ten minutes is abandoned and the process exits with status
1; an interrupted rollback keeps its pre-rollback checkpoint and held intent.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
from typing import List, Optional

from tornado import web
from tornado.httpserver import HTTPServer

from .app import Lifecycle, _allowed_roots, make_app
from .config import Config

__all__ = ["main", "shutdown"]

logger = logging.getLogger(__name__)

_BODY_TIMEOUT_S = 30
_IDLE_TIMEOUT_S = 60
# Longest wait for captures and rollbacks: killing one mid-restore is worse than
# a slow exit, but a hung one must not block a restart for ever.
_CHECKPOINT_TIMEOUT_S = 600.0
# Time to flush the reply of a job that outlived the shutdown timeout.
_FLUSH_GRACE_S = 1.0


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


async def shutdown(app: web.Application, server: HTTPServer, timeout_s: float) -> bool:
    """Drain ``app`` and close ``server``; see the module docstring.

    Returns ``False`` when a capture or rollback had to be abandoned.
    """
    server.stop()  # stop accepting new connections immediately
    stream_hub = app.settings.get("stream_hub")
    if stream_hub is not None:
        stream_hub.stop()
        stream_hub.close_all()
    lifecycle: Lifecycle = app.settings["lifecycle"]
    lifecycle.drain()
    loop = asyncio.get_running_loop()
    deadline = loop.time() + max(0.0, float(timeout_s))
    abandoned = False
    if lifecycle.checkpoints_pending:
        # Abandoning a rollback would leave a half-restored tree.
        limit = max(deadline, loop.time() + _CHECKPOINT_TIMEOUT_S)
        while lifecycle.checkpoints_pending and loop.time() < limit:
            await asyncio.sleep(0.05)
        abandoned = lifecycle.checkpoints_pending > 0
        if abandoned:
            logger.error("Abandoning a capture or rollback that did not finish")
        else:
            deadline = max(deadline, loop.time() + _FLUSH_GRACE_S)
    while getattr(server, "_connections", None) and loop.time() < deadline:
        await asyncio.sleep(0.05)
    await server.close_all_connections()
    return not abandoned


async def _serve(config: Config) -> None:
    app = make_app(config)
    # The transport cap sits above the app's own, so a moderately oversized body
    # still gets the JSON 413 while a huge one is never buffered.
    server = HTTPServer(
        app,
        max_body_size=4 * config.max_body_bytes,
        body_timeout=_BODY_TIMEOUT_S,
        idle_connection_timeout=_IDLE_TIMEOUT_S,
    )
    # Installed before the port opens: a signal sent as soon as it accepts
    # must drain, not kill.
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (ValueError, RuntimeError, NotImplementedError):
            # Not the main thread (or unsupported): no signal handling.
            pass
    server.listen(config.port, address=config.host)
    logger.info("Core listening on %s:%s", config.host, config.port)
    logger.info(
        "Checkpoint roots: %s",
        ", ".join(map(str, _allowed_roots()))
        or "none; checkpoint requests are refused until CORE_CHECKPOINT_ROOTS is set",
    )

    stream_hub = app.settings.get("stream_hub")
    if stream_hub is not None:
        stream_hub.start()

    await stop.wait()
    logger.info("Shutting down (timeout %.3fs)...", config.shutdown_timeout_s)
    if not await shutdown(app, server, config.shutdown_timeout_s):
        # A normal exit would join the stuck worker thread and never return.
        logging.shutdown()
        os._exit(1)


def main(argv: Optional[List[str]] = None) -> int:
    """Run the server until SIGTERM/SIGINT; return 0 on graceful exit."""
    logging.basicConfig(level=logging.INFO)
    args = _parse_args(argv)

    config = Config.from_env()
    if args.host is not None:
        config.host = args.host
    if args.port is not None:
        config.port = args.port

    asyncio.run(_serve(config))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
