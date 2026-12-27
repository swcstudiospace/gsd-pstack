#!/usr/bin/env python3
"""Show a coding agent's session to Duet: one Substrate live session per agent session.

Host hooks call this with the agent's surface and the moment:

  agent_live.py <surface> start   a session began: open its live session
  agent_live.py <surface> turn    a prompt arrived: renew it, deliver new directives, and name
                                  the other sessions active on the repository when they change
  agent_live.py <surface> tool    a tool finished: the same, at most once a minute
  agent_live.py <surface> end     the session ended: close it

The host's JSON envelope (``session_id``, ``cwd``, ``hook_event_name``) arrives on
stdin, which is what Claude Code and Codex send. New directives are printed as the
hook's ``additionalContext`` JSON, or as plain text with ``--format text``.

A hook runs inside someone else's turn, so this fails open: it always exits 0,
prints nothing but directives, and reports problems on stderr only.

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
import sys
import time
from pathlib import Path
from typing import Any

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import fsio  # noqa: E402
from duet_steer import NAME_RE, SURFACE_RE, BridgeError, Steer, private_dirs, repo_slug  # noqa: E402

EVENTS = ("start", "turn", "tool", "end")
HOOK_CALL_TIMEOUT_S = 8
TOOL_INTERVAL_S = 60
# A session silent for longer than this is not listed as working on the repository.
OTHERS_WINDOW_S = 600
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


def undelivered(steer: Steer, task: str) -> list[dict[str, Any]]:
    """Queued directives this session has not been shown, remembering the ones returned."""
    session = steer.usable(task)
    if not session:
        return []
    code, out, error = steer.on_session("list", task, session, "--status", "queued", "--json")
    if code != 0:
        raise BridgeError(error or "could not read directives", code)
    reply = json.loads(out)
    queued = reply.get("directives", []) if isinstance(reply, dict) else reply
    record, _ = steer.paths(task)
    seen_file = record.with_suffix(".delivered")
    # Hooks of one session run concurrently: locked so each directive is delivered once, atomic so no reader sees a torn list.
    with fsio.locked(record.with_suffix(".delivered.lock")):
        # An end hook may have closed the session and dropped the seen list since the listing above.
        if steer.usable(task) != session:
            return []
        try:
            seen = set(json.loads(seen_file.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            seen = set()
        fresh = [item for item in queued if isinstance(item, dict) and directive_id(item) not in seen]
        if fresh:
            seen.update(directive_id(item) for item in fresh)
            fsio.atomic_write(seen_file, json.dumps(sorted(seen)), mode=0o600)
    return fresh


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
        if not isinstance(fields, dict) or not isinstance(age, int) or age > OTHERS_WINDOW_S:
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


def handle(surface: str, event: str, envelope: dict[str, Any]) -> str | None:
    """Do the event's work and return the text to hand the agent, if any."""
    session_id = envelope.get("session_id")
    if not isinstance(session_id, str) or not session_id:
        return None
    task = task_id(session_id)
    if event == "tool" and not due(surface, task, time.time()):
        return None
    cwd = envelope.get("cwd")
    folder = Path(cwd) if isinstance(cwd, str) and cwd else Path.cwd()
    repo = repo_slug(folder)
    steer = Steer.bound(repo.replace("/", "__"), repo, surface, state_root(surface), HOOK_CALL_TIMEOUT_S)
    # The bridge narrates what it did; a hook's stdout is read by the agent, so keep it quiet.
    with contextlib.redirect_stdout(io.StringIO()):
        if event == "end":
            record, _ = steer.paths(task)
            # The lock file is never unlinked: a waiter holds its inode, so a new file would let a second hook in beside it.
            with fsio.locked(record.with_suffix(".delivered.lock")):
                steer.close(task)
                record.with_suffix(".delivered").unlink(missing_ok=True)
                record.with_suffix(".others").unlink(missing_ok=True)
            (state_root(surface) / ".beat" / task).unlink(missing_ok=True)
            return None
        stamp_beat(surface, task)
        steer.open(task)
    if event == "start":
        return None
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
    return "\n\n".join(text) or None


def main(argv: list[str]) -> int:
    text_format = argv[-2:] == ["--format", "text"]
    if text_format:
        argv = argv[:-2]
    if len(argv) != 2 or not SURFACE_RE.fullmatch(argv[0]) or argv[1] not in EVENTS:
        print(f"usage: agent_live.py <surface> {'|'.join(EVENTS)} [--format text]", file=sys.stderr)
        return 0
    surface, event = argv
    try:
        envelope = json.loads(sys.stdin.read(MAX_ENVELOPE_BYTES) or "{}")
        if not isinstance(envelope, dict):
            return 0
        text = handle(surface, event, envelope)
        if text and text_format:
            print(text)
        elif text:
            name = envelope.get("hook_event_name") or ("PostToolUse" if event == "tool" else "UserPromptSubmit")
            print(json.dumps({"hookSpecificOutput": {"hookEventName": name, "additionalContext": text}}))
    except Exception as error:  # noqa: BLE001 - fail open: a hook must never break the agent's turn
        # One line: the omp extension shows it to the user.
        reason = " ".join(str(error).split()) or type(error).__name__
        print(f"agent_live: {reason}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
