"""Subcommand registry for Core dispatch.

Handlers are callables ``handler(args: dict) -> JSON-serializable``.
The ``version`` and ``help`` subcommands are pre-registered; additional
subcommands are added with :func:`register_subcommand`.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

__all__ = [
    "register_subcommand",
    "get_handler",
    "list_subcommands",
    "dispatch_subcommand",
    "dispatch",
    "bind_config",
]

Handler = Callable[[Dict[str, Any]], Any]

_HANDLERS: Dict[str, Handler] = {}

# Snapshot of the config the pre-registered ``version`` handler reports.
# Updated by :func:`bind_config` (called from ``core_app.app.make_app``).
_bound_app_name = "Core"
_bound_version = "5.0.0-dev"


def register_subcommand(name: str, handler: Handler) -> Handler:
    """Register ``handler`` as the handler for subcommand ``name``.

    Re-registering an existing name replaces its handler. Returns the
    handler so this can be used as a decorator.
    """
    if not isinstance(name, str) or not name:
        raise ValueError("subcommand name must be a non-empty string")
    if not callable(handler):
        raise TypeError("subcommand handler must be callable")
    _HANDLERS[name] = handler
    return handler


def get_handler(name: str) -> Optional[Handler]:
    """Return the handler registered for ``name``, or ``None``."""
    return _HANDLERS.get(name)


def list_subcommands() -> List[str]:
    """Return the registered subcommand names, sorted."""
    return sorted(_HANDLERS)


def dispatch_subcommand(name: str, args: Optional[Dict[str, Any]] = None) -> Any:
    """Invoke the handler for ``name`` with ``args`` (default ``{}``).

    Raises:
        KeyError: if no handler is registered for ``name``.
    """
    handler = _HANDLERS[name]
    return handler({} if args is None else args)


# Alias matching the module name, for callers that prefer it.
dispatch = dispatch_subcommand


def _help_handler(args: Dict[str, Any]) -> Dict[str, Any]:
    return {"subcommands": list_subcommands()}


def _make_version_handler(app_name: str, version: str) -> Handler:
    def _version_handler(args: Dict[str, Any]) -> Dict[str, Any]:
        return {"app": app_name, "version": version}

    # Marks this as the built-in version handler so the HTTP layer can
    # report the per-application config even if several apps with
    # different configs exist in one process.
    _version_handler._is_default_version_handler = True  # type: ignore[attr-defined]
    _version_handler._bound_app_name = app_name  # type: ignore[attr-defined]
    _version_handler._bound_version = version  # type: ignore[attr-defined]
    return _version_handler


def bind_config(config: Any) -> None:
    """Bind the ``version`` handler to ``config``'s app name and version.

    Called by ``core_app.app.make_app`` with the application's ``Config``.
    """
    global _bound_app_name, _bound_version
    _bound_app_name = getattr(config, "app_name", "Core")
    _bound_version = getattr(config, "version", "5.0.0-dev")
    _HANDLERS["version"] = _make_version_handler(_bound_app_name, _bound_version)


register_subcommand("help", _help_handler)
register_subcommand("version", _make_version_handler(_bound_app_name, _bound_version))
