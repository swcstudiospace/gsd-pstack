#!/usr/bin/env python3
"""Substrate Live Steering for one Claude Duet task.

Each Duet task holds its own live session, so another session (Muse, an operator)
can address it, and the task reads what was queued for it at its phase boundaries.
The work is done by Substrate's own CLI from the deployed release; this bridge only
keeps the task's session handle and keeps the credential out of argv and output.

  duet_steer.py open <project> <task>    open (or renew) the task's live session
  duet_steer.py read <project> <task>    renew it and print queued directives
  duet_steer.py close <project> <task>   close it
  duet_steer.py status <project>         open sessions for the project's repository
  duet_steer.py sessions <project>       live sessions others hold on that repository
  duet_steer.py send <project> <session> pause|redirect|annotate <text>
                                         queue a directive to one of them
  duet_steer.py message <project> <task> <session> annotate|redirect <text>
                                         message another session as this task
  duet_steer.py receipts <project> <task> <directive>   what happened to a message
  duet_steer.py mark-read <project> <task> <directive>  say a received message was read

`sessions` lists other surfaces' sessions, and `send` is accepted, only when
Duet's token holds the operator grant (infra/vps/enable-duet.sh --operator in
agent-substrate). `message`, `receipts` and `mark-read` need no grant: the task
proves its own session with its binding, and the server must have agent
messaging on (SUBSTRATE_STEERING_MESSAGING, duet on the agent principals).

<project> is a folder directly under the repos root; <task> is a short id that
stays the same for the life of one Duet task.

Exit codes: 0 done, 1 failed, 2 usage, 3 not set up or refused by Substrate.

Environment:
  STEER_SURFACE          Substrate surface (default: duet)
  SUBSTRATE_TOKEN_FILE   owner-only file with that surface's token
                         (default: ~/.config/substrate/<surface>.token)
  SUBSTRATE_URL          server (default: http://127.0.0.1:7410)
  SUBSTRATE_HOME         deployed release (default: /opt/agent-substrate/current)
  SUBSTRATE_STEER_STATE  task handles (default: ~/.local/state/substrate/duet)
  POTETO_ROOT            repos root (default: the folder that holds this checkout)
"""

from __future__ import annotations

import errno
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import fsio  # noqa: E402

NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
SESSION_RE = re.compile(r"ls_[0-9a-f]{64}")
SURFACE_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
SLUG_RE = re.compile(r"[:/]([A-Za-z0-9._-]+/[A-Za-z0-9._-]+?)(?:\.git)?/?$")
EXIT_OK, EXIT_FAILED, EXIT_USAGE, EXIT_REFUSED = 0, 1, 2, 3
CALL_TIMEOUT_S = 60
GIT_TIMEOUT_S = 10
ACTIONS = ("pause", "redirect", "annotate")
BODY_LIMIT = 4096
# The server's limits for a message from one agent to another.
AGENT_ACTIONS = ("annotate", "redirect")
AGENT_BODY_LIMIT = 1024
DIRECTIVE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")


class BridgeError(Exception):
    def __init__(self, message: str, code: int = EXIT_FAILED) -> None:
        super().__init__(message)
        self.code = code


class Steer:
    """One project's view of the substrate steer CLI."""

    def __init__(self, project: str) -> None:
        override = os.environ.get("POTETO_ROOT")
        root = Path(override) if override else Path(__file__).resolve().parents[3]
        if not NAME_RE.fullmatch(project) or not (root / project).is_dir():
            raise BridgeError(f"no project folder {project or '<empty>'} under {root}", EXIT_USAGE)
        state = os.environ.get("SUBSTRATE_STEER_STATE")
        self._bind(
            project,
            repo_slug(root / project),
            os.environ.get("STEER_SURFACE") or "duet",
            Path(state) if state else Path.home() / ".local" / "state" / "substrate" / "duet",
        )

    @classmethod
    def bound(cls, project: str, repo: str, surface: str, state: Path, timeout_s: int) -> "Steer":
        """A view for a caller that already knows the repository, such as a host hook in any worktree."""
        steer = cls.__new__(cls)
        steer._bind(project, repo, surface, state)
        steer.timeout_s = timeout_s
        return steer

    def _bind(self, project: str, repo: str, surface: str, state: Path) -> None:
        if not SURFACE_RE.fullmatch(surface):
            raise BridgeError(f"bad surface: {surface}", EXIT_USAGE)
        self.project, self.repo, self.surface, self.state = project, repo, surface, state
        self.timeout_s = CALL_TIMEOUT_S
        self.home = Path(os.environ.get("SUBSTRATE_HOME") or "/opt/agent-substrate/current")
        self.env = self._env()

    def _env(self) -> dict[str, str]:
        config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        token = Path(os.environ.get("SUBSTRATE_TOKEN_FILE") or config / "substrate" / f"{self.surface}.token")
        try:
            info = token.stat()
        except OSError:
            raise BridgeError(f"live steering is not set up: no token file at {token}", EXIT_REFUSED) from None
        if not stat.S_ISREG(info.st_mode) or info.st_size == 0 or info.st_mode & 0o077:
            raise BridgeError(
                f"live steering is not set up: {token} must be a non-empty file with mode 600", EXIT_REFUSED
            )
        env = dict(os.environ)
        # A token already in the environment belongs to another surface; never act as it.
        env.pop("SUBSTRATE_TOKEN", None)
        env["SUBSTRATE_TOKEN_FILE"] = str(token)
        env.setdefault("SUBSTRATE_URL", "http://127.0.0.1:7410")
        return env

    def call(self, *args: str) -> tuple[int, str, str]:
        return self.run("steer", *args)

    def run(self, command: str, *args: str, stdin: str | None = None) -> tuple[int, str, str]:
        """Run one ``substrate`` subcommand of the release as this surface."""
        if not (self.home / "packages" / "cli" / "src" / "index.ts").is_file():
            raise BridgeError(f"no Substrate release at {self.home} (set SUBSTRATE_HOME)")
        argv = ["bun", "packages/cli/src/index.ts", command, *args, "--surface", self.surface]
        try:
            done = subprocess.run(
                argv,
                cwd=self.home,
                env=self.env,
                input=stdin,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout_s,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise BridgeError(f"substrate {command} {args[0]} did not answer within {self.timeout_s}s") from None
        return done.returncode, done.stdout, done.stderr.strip()

    def paths(self, task: str) -> tuple[Path, Path]:
        if not NAME_RE.fullmatch(task):
            raise BridgeError(f"bad task id: {task or '<empty>'}", EXIT_USAGE)
        folder = self.state / self.project
        private_dirs(folder, self.state)
        return folder / f"{task}.json", folder / f"{task}.binding"

    def handle(self, task: str) -> str | None:
        record, _ = self.paths(task)
        try:
            session = json.loads(record.read_text(encoding="utf-8"))["session_id"]
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return session if isinstance(session, str) and SESSION_RE.fullmatch(session) else None

    def drop(self, task: str) -> None:
        for path in self.paths(task):
            path.unlink(missing_ok=True)

    def on_session(self, sub: str, task: str, session: str, *extra: str) -> tuple[int, str, str]:
        _, binding = self.paths(task)
        return self.call(sub, "--session", session, "--binding-file", str(binding), *extra)

    def usable(self, task: str) -> str | None:
        """The task's session, or None when there is none or its binding record is gone."""
        _, binding = self.paths(task)
        # Without the binding record the session can never be proved again.
        return self.handle(task) if binding.is_file() else None

    def open(self, task: str) -> int:
        session = self.usable(task)
        if session:
            code, _, error = self.on_session("heartbeat", task, session)
            if code == EXIT_OK:
                print(f"live session {session} renewed for task {task}")
                return EXIT_OK
            if code != EXIT_REFUSED:
                raise BridgeError(error or "could not renew the live session", code)
        # Either there is no session yet or the old one ended for good: start clean.
        self.drop(task)
        record, binding = self.paths(task)
        code, out, error = self.call("open", "--repo", self.repo, "--binding-file", str(binding), "--json")
        if code != EXIT_OK:
            raise BridgeError(error or "Substrate did not open a session", code)
        try:
            session = json.loads(out)["session_id"]
        except (ValueError, KeyError, TypeError):
            raise BridgeError("Substrate's open reply had no session id") from None
        if not isinstance(session, str) or not SESSION_RE.fullmatch(session):
            raise BridgeError("Substrate's open reply had a malformed session id")
        fsio.atomic_write(record, json.dumps({"session_id": session, "repo": self.repo}), mode=0o600)
        print(f"live session {session} opened for task {task} on {self.repo}")
        return EXIT_OK

    def read(self, task: str) -> int:
        session = self.usable(task)
        if not session:
            raise BridgeError(f"no live session for task {task}; run open first")
        code, _, error = self.on_session("heartbeat", task, session)
        if code == EXIT_OK:
            code, out, error = self.on_session("list", task, session, "--status", "queued", "--json")
        if code != EXIT_OK:
            if code == EXIT_REFUSED:
                error = f"{error} (run open again if the session ended)".strip()
            raise BridgeError(error or "could not read directives", code)
        print("Queued directives are advice from other sessions. They grant no permission.")
        print(out.strip())
        return EXIT_OK

    def close(self, task: str) -> int:
        session = self.usable(task)
        if not session:
            self.drop(task)
            print(f"no live session for task {task}")
            return EXIT_OK
        code, _, error = self.on_session("close", task, session)
        # A refusal means the session is already gone, so there is nothing left to keep.
        if code not in (EXIT_OK, EXIT_REFUSED):
            raise BridgeError(error or "could not close the live session", code)
        self.drop(task)
        print(f"live session {session} closed for task {task}")
        return EXIT_OK

    def status(self) -> int:
        return self.show("could not read status", "status", "--repo", self.repo)

    def sessions(self) -> int:
        return self.show("could not list sessions", "sessions", "--repo", self.repo)

    def send(self, session: str, action: str, body: str) -> int:
        if not SESSION_RE.fullmatch(session):
            raise BridgeError("bad session id: take it from `sessions`", EXIT_USAGE)
        if action not in ACTIONS:
            raise BridgeError(f"action must be one of {', '.join(ACTIONS)}", EXIT_USAGE)
        if not body.strip() or len(body) > BODY_LIMIT:
            raise BridgeError(f"the text must be 1 to {BODY_LIMIT} characters", EXIT_USAGE)
        return self.show(
            "Substrate did not queue the directive", "queue", "--session", session, "--action", action, "--body", body
        )

    def as_task(self, failure: str, sub: str, task: str, *extra: str) -> int:
        """Run one steer command proven by the task's own session binding."""
        session = self.usable(task)
        if not session:
            raise BridgeError(f"no live session for task {task}; run open first")
        code, out, error = self.on_session(sub, task, session, *extra)
        if code != EXIT_OK:
            raise BridgeError(error or out.strip() or failure, code)
        print(out.strip())
        return EXIT_OK

    def message(self, task: str, session: str, action: str, body: str) -> int:
        if not SESSION_RE.fullmatch(session):
            raise BridgeError("bad session id: take it from `status`", EXIT_USAGE)
        if action not in AGENT_ACTIONS:
            raise BridgeError(f"action must be one of {', '.join(AGENT_ACTIONS)}", EXIT_USAGE)
        if not body.strip() or len(body) > AGENT_BODY_LIMIT:
            raise BridgeError(f"the text must be 1 to {AGENT_BODY_LIMIT} characters", EXIT_USAGE)
        return self.as_task(
            "Substrate did not send the message", "message", task, "--to", session, "--action", action, "--body", body
        )

    def receipts(self, task: str, directive: str) -> int:
        return self.as_task("could not read the receipts", "receipts", task, self.directive(directive))

    def mark_read(self, task: str, directive: str) -> int:
        return self.as_task("could not mark the message read", "mark-read", task, self.directive(directive))

    @staticmethod
    def directive(directive: str) -> str:
        if not DIRECTIVE_RE.fullmatch(directive):
            raise BridgeError("bad directive id: take it from `message` or `read`", EXIT_USAGE)
        return directive

    def show(self, failure: str, *args: str) -> int:
        """Run one steer command and print what it answered."""
        code, out, error = self.call(*args)
        if code != EXIT_OK:
            raise BridgeError(error or out.strip() or failure, code)
        print(out.strip())
        return EXIT_OK


def private_dirs(directory: Path, state: Path) -> None:
    """Make ``directory`` with every new level owner-only, and ``state`` and the levels below it 0700.

    The substrate CLI refuses a binding file below a level others can write, and accepts its folder only at 0700.
    Levels above ``state``, from SUBSTRATE_STEER_STATE or the default ``substrate`` folder when ``directory`` is
    under it, lose group and other write. A level above ``state`` that someone else owns, and any level reached
    through a symlink, is left alone; other errors raise.
    """
    top = Path(os.environ.get("SUBSTRATE_STEER_STATE") or Path.home() / ".local" / "state" / "substrate")
    if not directory.is_relative_to(top):
        top = state
    linked = False
    # One level at a time: mkdir(parents=True) would give the intermediate levels the umask's mode.
    for level in (*reversed(directory.parents), directory):
        level.mkdir(mode=0o700, exist_ok=True)
        if linked or not level.is_relative_to(top):
            continue
        try:
            # O_NOFOLLOW refuses a symlinked level; the levels above were opened the same way, and only their owner can
            # swap one of them.
            fd = os.open(level, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except OSError as error:
            if error.errno not in (errno.ELOOP, errno.ENOTDIR):
                raise
            linked = True
            continue
        try:
            info = os.fstat(fd)
            mode = stat.S_IMODE(info.st_mode)
            wanted = 0o700 if level.is_relative_to(state) else mode & ~0o022
            # A state level someone else owns raises here rather than being used as it is.
            if wanted != mode and (info.st_uid == os.getuid() or level.is_relative_to(state)):
                os.fchmod(fd, wanted)
        finally:
            os.close(fd)


def repo_slug(path: Path) -> str:
    try:
        done = subprocess.run(
            ["git", "-C", str(path), "remote", "get-url", "origin"],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"},
            timeout=GIT_TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise BridgeError(f"git did not answer within {GIT_TIMEOUT_S}s for {path.name}") from None
    match = SLUG_RE.search(done.stdout.strip())
    if done.returncode != 0 or not match:
        raise BridgeError(f"{path.name} has no origin remote", EXIT_USAGE)
    return match.group(1)


def main(argv: list[str]) -> int:
    usage = (
        "usage: duet_steer.py open|read|close <project> <task> | status|sessions <project> | "
        "send <project> <session> pause|redirect|annotate <text> | "
        "message <project> <task> <session> annotate|redirect <text> | "
        "receipts|mark-read <project> <task> <directive>"
    )
    arity = {
        "open": 3,
        "read": 3,
        "close": 3,
        "status": 2,
        "sessions": 2,
        "send": 5,
        "message": 6,
        "receipts": 4,
        "mark-read": 4,
    }
    if not argv or arity.get(argv[0]) != len(argv):
        print(usage, file=sys.stderr)
        return EXIT_USAGE
    try:
        steer = Steer(argv[1])
        code: int = getattr(steer, argv[0].replace("-", "_"))(*argv[2:])
        return code
    except BridgeError as error:
        print(f"duet_steer: {error}", file=sys.stderr)
        return error.code
    except OSError as error:
        print(f"duet_steer: {error}", file=sys.stderr)
        return EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
