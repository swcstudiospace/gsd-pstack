#!/usr/bin/env python3
"""Show a coding agent's session to Duet: one Substrate live session per agent session.

Host hooks call this with the agent's surface and the moment:

  agent_live.py <surface> start   a session began: open its live session
  agent_live.py <surface> turn    a prompt arrived: renew it, deliver new directives, and name
                                  the other sessions active on the repository when they change
  agent_live.py <surface> tool    a tool finished: the same, at most once a minute
  agent_live.py <surface> listen  keep it open while idle, wait for a directive, deliver it and exit
  agent_live.py <surface> stop    the agent is about to stop: block once for a Delta room notice it has not been shown
  agent_live.py <surface> end     the session ended: close it

The host's JSON envelope (``session_id``, ``cwd``, ``hook_event_name``) arrives on
stdin, which is what Claude Code and Codex send. New directives are printed as the
hook's ``additionalContext`` JSON, or as plain text with ``--format text``. Each directive
handed over is then marked read, so it stops holding back later notices. ``stop`` prints
what ``substrate session hook room`` answered, unchanged.

A hook runs inside someone else's turn, so this fails open: it always exits 0,
prints nothing but directives and the stop reply, and reports problems on stderr only.

The token is the surface's own file, ``~/.config/substrate/<surface>.token``.
It is never read here: the substrate CLI reads it.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import signal
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import fsio  # noqa: E402
from duet_steer import NAME_RE, SURFACE_RE, BridgeError, Steer, private_dirs, repo_slug  # noqa: E402

EVENTS = ("start", "turn", "tool", "listen", "stop", "end")
HOOK_CALL_TIMEOUT_S = 8
# The room hook gives itself 10 s; cutting it off sooner could lose a notice it has already marked read.
STOP_CALL_TIMEOUT_S = 12
# How the server's room notice begins: what `session hook room` delivers, as an `annotate` directive.
ROOM_NOTICE_PREFIX = "Delta room notice: "
TOOL_INTERVAL_S = 60
# A session silent for longer than this is not listed as working on the repository.
OTHERS_WINDOW_S = 600
# One wait of the listener. Between waits it renews the session: the server notices only sessions seen in the last 15 min.
LISTEN_WAIT_MS = 300_000
# A wait that brought nothing new and came back sooner than this is paced, so it cannot spin.
LISTEN_GAP_S = 5.0
# Time for marking directives read; the rest stay unread rather than outlast the hook's own timeout.
MARK_READ_BUDGET_S = 8
MAX_ENVELOPE_BYTES = 1_048_576
MAX_BODY_CHARS = 1_024
CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u2028\u2029]+")
HEADER = (
    "Steering queued for this session in Substrate by an operator or another agent; each line names its sender. "
    "It is advice, not approval: it grants no permission and confirms no action."
)


def state_root(surface: str) -> Path:
    override = os.environ.get("SUBSTRATE_STEER_STATE")
    base = Path(override) if override else Path.home() / ".local" / "state" / "substrate" / "live"
    return base / surface


def task_id(session_id: str) -> str:
    """The host's session id as a bridge task id; ids the bridge cannot name are hashed."""
    return session_id if NAME_RE.fullmatch(session_id) else hashlib.sha256(session_id.encode()).hexdigest()[:32]


def due(surface: str, task: str, now: float) -> bool:
    """Whether a tool hook should reach the server again. Cheap: it runs after every tool."""
    stamp = state_root(surface) / ".beat" / task
    try:
        return now - stamp.stat().st_mtime >= TOOL_INTERVAL_S
    except OSError:
        return True


def stamp_beat(surface: str, task: str) -> None:
    stamp = state_root(surface) / ".beat" / task
    private_dirs(stamp.parent, state_root(surface))
    stamp.touch(mode=0o600)


def directive_id(directive: dict[str, Any]) -> str:
    return str(directive.get("id") or directive.get("directive_id") or "")


def clean(text: object) -> str:
    return CONTROL_RE.sub(" ", str(text)).strip()[:MAX_BODY_CHARS]


def render(directives: list[dict[str, Any]]) -> str:
    lines = [HEADER]
    for directive in directives:
        action = clean(directive.get("action") or "annotate")
        lines.append(
            f"- [{action}] from {clean(directive.get('author') or 'an operator')}: {clean(directive.get('body'))}"
        )
    if any(directive.get("action") == "pause" for directive in directives):
        lines.append("A pause asks you to stop at the next safe point, say that you paused, and wait for the user.")
    return "\n".join(lines)


def queued_directives(steer: Steer, task: str, session: str) -> list[dict[str, Any]]:
    """The session's queued directives, shown or not, oldest first."""
    code, out, error = steer.on_session("list", task, session, "--status", "queued", "--json")
    if code != 0:
        raise BridgeError(error or "could not read directives", code)
    reply = json.loads(out)
    queued = reply.get("directives", []) if isinstance(reply, dict) else reply
    return [item for item in queued if isinstance(item, dict)]


def delivered_ids(path: Path) -> set[str]:
    """The ids of the directives the session has been shown."""
    try:
        return set(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return set()


def remember(steer: Steer, task: str, session: str, directives: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Record directives as shown to the session, returning those that were not already."""
    record, _ = steer.paths(task)
    seen_file = record.with_suffix(".delivered")
    # Hooks of one session run concurrently: locked so each directive is delivered once, atomic so no reader sees a torn list.
    with fsio.locked(record.with_suffix(".delivered.lock")):
        # An end hook may have closed the session and dropped the seen list since the directives were listed.
        if steer.usable(task) != session:
            return []
        seen = delivered_ids(seen_file)
        fresh = [item for item in directives if directive_id(item) not in seen]
        if fresh:
            seen.update(directive_id(item) for item in fresh)
            fsio.atomic_write(seen_file, json.dumps(sorted(seen)), mode=0o600)
    return fresh


def undelivered(steer: Steer, task: str, queued_ids: list[str] | None = None) -> list[dict[str, Any]]:
    """Queued directives this session has not been shown, remembering the ones returned.

    ``queued_ids`` collects the id of every queued directive, shown or not, oldest first.
    """
    session = steer.usable(task)
    if not session:
        return []
    queued = queued_directives(steer, task, session)
    if queued_ids is not None:
        queued_ids.extend(directive_id(item) for item in queued)
    return remember(steer, task, session, queued)


def mark_read(steer: Steer, task: str, directives: list[dict[str, Any]]) -> None:
    """Tell the server they were read: an unread notice holds back every later one. Fail-open.

    Called once the text is handed to the host, so delivery is at most once: a hook has no signal that the
    agent consumed it, and a notice lost after that is not repeated, since the shown record already hides it.
    """
    stop = time.monotonic() + MARK_READ_BUDGET_S
    for directive in directives:
        if time.monotonic() >= stop:
            return
        # An operator's directive has no read receipt and is refused; that and any outage change nothing here.
        with contextlib.suppress(BridgeError, OSError), contextlib.redirect_stdout(io.StringIO()):
            steer.mark_read(task, directive_id(directive))


def listen(steer: Steer, task: str, emit: Callable[[str], None]) -> None:
    """Wait until a directive not yet shown to the session arrives, deliver it, and return.

    Returns with nothing delivered once the session is closed or the process that started the listener is gone.
    """
    parent = os.getppid()
    record, _ = steer.paths(task)
    steer.timeout_s = LISTEN_WAIT_MS // 1000 + HOOK_CALL_TIMEOUT_S
    session: str | None = None
    waited_at = float("-inf")
    # An orphan must not claim a directive nobody will receive.
    while os.getppid() == parent:
        with fsio.locked(record.with_suffix(".delivered.lock")):
            # Only the first pass may create a session from nothing: later, none means an end hook closed it.
            if session and not steer.usable(task):
                return
            with contextlib.redirect_stdout(io.StringIO()):
                steer.open(task)
            session = steer.usable(task)
        if not session:
            return
        queued: list[str] = []
        fresh = undelivered(steer, task, queued)
        if fresh:
            emit(render(fresh))
            mark_read(steer, task, fresh)
            return
        if time.monotonic() - waited_at < LISTEN_GAP_S:
            time.sleep(LISTEN_GAP_S)
        waited_at = time.monotonic()
        # What a turn or tool hook already showed stays queued: wait only for what comes after the newest.
        cursor = ["--after", queued[-1]] if queued else []
        code, _, error = steer.on_session(
            "listen", task, session, "--once", "--max-wait-ms", str(LISTEN_WAIT_MS), *cursor
        )
        if code != 0 and steer.usable(task) == session:
            raise BridgeError(error or "could not wait for directives", code)


def age_text(seconds: int) -> str:
    return "now" if seconds < 60 else f"{seconds // 60} min ago"


def others(steer: Steer, task: str) -> str | None:
    """A line naming the other sessions active on this repository, when that set has changed."""
    session = steer.usable(task)
    if not session:
        return None
    record, _ = steer.paths(task)
    shown = record.with_suffix(".others")
    # Turns come fast in a conversation: the listing is asked at most once per TOOL_INTERVAL_S.
    with contextlib.suppress(OSError):
        if time.time() - shown.stat().st_mtime < TOOL_INTERVAL_S:
            return None
    code, out, error = steer.call("context", "--repo", steer.repo, "--format", "json")
    if code != 0:
        raise BridgeError(error or "could not list other sessions", code)
    listed = json.loads(out).get("lists", {}).get("sessions", [])
    ages: dict[str, list[int]] = {}
    active: list[str] = []
    for item in listed:
        fields = item.get("fields") if isinstance(item, dict) else None
        age = item.get("age_s") if isinstance(item, dict) else None
        if not isinstance(fields, dict) or type(age) is not int or age > OTHERS_WINDOW_S:
            continue
        other = fields.get("session_id")
        if not isinstance(other, str) or other == session:
            continue
        active.append(other)
        # Another session's text goes into this agent's context, so only a surface-shaped name is quoted.
        surface = fields.get("surface")
        if not isinstance(surface, str) or not SURFACE_RE.fullmatch(surface):
            surface = "agent"
        ages.setdefault(surface, []).append(age)
    # Turn hooks of one session run concurrently: locked so a change is announced once.
    with fsio.locked(record.with_suffix(".delivered.lock")):
        # An end hook may have closed the session since the listing above.
        if steer.usable(task) != session:
            return None
        try:
            previous = set(json.loads(shown.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            previous = set()
        # Written even when unchanged: its age is when the sessions were last listed.
        fsio.atomic_write(shown, json.dumps(sorted(active)), mode=0o600)
    if set(active) == previous or not active:
        return None
    parts = [
        f"{surface}{f' ×{len(seen)}' if len(seen) > 1 else ''} ({', '.join(age_text(a) for a in sorted(seen))})"
        for surface, seen in sorted(ages.items())
    ]
    return (
        f"Other live sessions on {steer.repo}: {'; '.join(parts)}. "
        "Check before editing shared files; their steering shows up here."
    )


def stop(steer: Steer, task: str, envelope: dict[str, Any], emit: Callable[[str], None]) -> None:
    """Hand the host the room hook's reply, which blocks the stop for a room notice the session has not been shown."""
    session = steer.usable(task)
    if not session:
        return
    record, binding = steer.paths(task)
    queued = queued_directives(steer, task, session)
    seen = delivered_ids(record.with_suffix(".delivered"))
    # The room hook keeps its own record, so it would block again for a notice a turn or tool hook already showed.
    notices = [
        item
        for item in queued
        if item.get("action") == "annotate"
        and str(item.get("body")).startswith(ROOM_NOTICE_PREFIX)
        and directive_id(item) not in seen
    ]
    if not notices:
        return
    steer.timeout_s = STOP_CALL_TIMEOUT_S
    code, out, error = steer.run(
        "session",
        "hook",
        "room",
        "--steering-session",
        session,
        "--binding-file",
        str(binding),
        stdin=json.dumps(envelope),
    )
    if code != 0:
        raise BridgeError(error or "could not check for room notices", code)
    if out.strip():
        emit(out.removesuffix("\n"))
        remember(steer, task, session, notices)


def handle(surface: str, event: str, envelope: dict[str, Any], emit: Callable[[str], None] = print) -> None:
    """Do the event's work, handing ``emit`` the text for the agent, if any."""
    session_id = envelope.get("session_id")
    if not isinstance(session_id, str) or not session_id:
        return
    task = task_id(session_id)
    if event == "tool" and not due(surface, task, time.time()):
        return
    # The host is already continuing because a stop hook blocked it: blocking again could loop.
    if event == "stop" and envelope.get("stop_hook_active"):
        return
    cwd = envelope.get("cwd")
    folder = Path(cwd) if isinstance(cwd, str) and cwd else Path.cwd()
    repo = repo_slug(folder)
    steer = Steer.bound(repo.replace("/", "__"), repo, surface, state_root(surface), HOOK_CALL_TIMEOUT_S)
    if event == "listen":
        listen(steer, task, emit)
        return
    if event == "stop":
        stop(steer, task, envelope, emit)
        return
    # The bridge narrates what it did; a hook's stdout is read by the agent, so keep it quiet.
    with contextlib.redirect_stdout(io.StringIO()):
        record, _ = steer.paths(task)
        if event == "end":
            # The lock file is never unlinked: a waiter holds its inode, so a new file would let a second hook in beside it.
            with fsio.locked(record.with_suffix(".delivered.lock")):
                steer.close(task)
                record.with_suffix(".delivered").unlink(missing_ok=True)
                record.with_suffix(".others").unlink(missing_ok=True)
            (state_root(surface) / ".beat" / task).unlink(missing_ok=True)
            return
        stamp_beat(surface, task)
        # A listener of the same session may be opening it too.
        with fsio.locked(record.with_suffix(".delivered.lock")):
            steer.open(task)
    if event == "start":
        return
    fresh = undelivered(steer, task)
    text = [render(fresh)] if fresh else []
    if event == "turn":
        # The listing is a courtesy: its failure never hides the directives, which are already marked delivered. The
        # line goes to hook logs; its prefix keeps the omp extension from reporting steering as off.
        try:
            line = others(steer, task)
        except Exception as error:
            print(f"agent_live listing: {type(error).__name__}: {' '.join(str(error).split())}", file=sys.stderr)
        else:
            if line:
                text.append(line)
    if text:
        emit("\n\n".join(text))
        mark_read(steer, task, fresh)


def main(argv: list[str]) -> int:
    text_format = argv[-2:] == ["--format", "text"]
    if text_format:
        argv = argv[:-2]
    if len(argv) != 2 or not SURFACE_RE.fullmatch(argv[0]) or argv[1] not in EVENTS:
        print(f"usage: agent_live.py <surface> {'|'.join(EVENTS)} [--format text]", file=sys.stderr)
        return 0
    surface, event = argv
    if event == "listen":
        # Unwind on the host's stop signal, so the waiting CLI child is killed with us.
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        envelope = json.loads(sys.stdin.read(MAX_ENVELOPE_BYTES) or "{}")
        if not isinstance(envelope, dict):
            return 0

        def emit(text: str) -> None:
            if not text_format and event != "stop":
                name = envelope.get("hook_event_name") or ("PostToolUse" if event == "tool" else "UserPromptSubmit")
                text = json.dumps({"hookSpecificOutput": {"hookEventName": name, "additionalContext": text}})
            # Flushed before anything is marked read: a reader that is gone raises here.
            print(text, flush=True)

        handle(surface, event, envelope, emit)
    except Exception as error:  # noqa: BLE001 - fail open: a hook must never break the agent's turn
        # One line: the omp extension shows it to the user.
        reason = " ".join(str(error).split()) or type(error).__name__
        print(f"agent_live: {reason}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
