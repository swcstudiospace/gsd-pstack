#!/usr/bin/env python3
"""Plan a Claude Duet /gsd-poteto request with Ultrathink before any phase work starts.

Claude Code, Omp, Muse and Grok plan with Ultrathink from a UserPromptSubmit hook.
Claude Duet has no prompt hooks, so the gsd-poteto skill calls this bridge instead.
It runs that same hook (claude-ultrathink/hooks/uplift.ts) over the request Duet
wrote to <runs>/<project>/args.txt and prints a short summary of the plan.

  duet_ultrathink.py plan <project>   plan the request (takes minutes)
  duet_ultrathink.py show <project>   print the last full plan

<project> is a folder directly under the repos root. The request only travels
through args.txt and the hook's stdin, never through a shell.

Exit codes: 0 planned, 1 failed or degraded, 2 usage, 4 skipped by Ultrathink.

Environment:
  POTETO_ROOT            repos root (default: the folder that holds this checkout)
  POTETO_RUNS_DIR        run folder (default: <root>/duet-loop/runs)
  ULTRATHINK_REPO        claude-ultrathink checkout (default: <root>/claude-ultrathink)
  ULTRATHINK_DUET_HOST   planning host (default: muse)
  ULTRATHINK_DUET_STATE  planner state (default: ~/.config/ultrathink-duet)
  ULTRATHINK_DUET_TRACK  1 lets the planner create tracker rows (default: 0)
  ULTRATHINK_MAX_TIME    seconds before the planner is stopped (default: 900)
"""

from __future__ import annotations

import datetime
import html
import json
import os
import re
import secrets
import signal
import subprocess
import sys
from pathlib import Path

PROJECT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
ATTR_RE = re.compile(r'([A-Za-z_]+)="([^"]*)"')
EXIT_OK, EXIT_FAILED, EXIT_USAGE, EXIT_SKIPPED = 0, 1, 2, 4
DEGRADED_MARKER = "## Planning degraded"


class BridgeError(Exception):
    """A failure to report in one line, carrying the exit code to leave with."""

    def __init__(self, message: str, code: int = EXIT_FAILED):
        super().__init__(message)
        self.code = code


def repos_root() -> Path:
    override = os.environ.get("POTETO_ROOT")
    # scripts -> omp-plugin -> gsd-pstack -> repos root
    return Path(override) if override else Path(__file__).resolve().parents[3]


def project_dir(root: Path, name: str) -> Path:
    if not PROJECT_RE.fullmatch(name):
        raise BridgeError(f"bad project name: {name or '<empty>'}", EXIT_USAGE)
    path = root / name
    if not path.is_dir():
        raise BridgeError(f"no folder {path}", EXIT_USAGE)
    return path


def output_dir(root: Path, project: str) -> Path:
    runs = Path(os.environ.get("POTETO_RUNS_DIR") or root / "duet-loop" / "runs")
    return runs / project / "ultrathink"


def write_private(path: Path, text: str) -> None:
    """Replace path with text, owner-only: plans hold the user's prompt and project context."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.replace(tmp, path)


def planner_env() -> dict[str, str]:
    env = dict(os.environ)
    config = Path(env.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    env["ULTRATHINK_HOST"] = env.get("ULTRATHINK_DUET_HOST") or "muse"
    env["ULTRATHINK_STATE_DIR"] = env.get("ULTRATHINK_DUET_STATE") or str(config / "ultrathink-duet")
    env["ULTRATHINK_TRACK"] = env.get("ULTRATHINK_DUET_TRACK") or "0"
    Path(env["ULTRATHINK_STATE_DIR"]).mkdir(mode=0o700, parents=True, exist_ok=True)
    return env


def max_seconds() -> int:
    raw = os.environ.get("ULTRATHINK_MAX_TIME", "900")
    if not raw.isdigit() or int(raw) == 0:
        raise BridgeError(f"bad ULTRATHINK_MAX_TIME: {raw}", EXIT_USAGE)
    return int(raw)


def run_hook(repo: Path, cwd: Path, payload: dict[str, str]) -> tuple[str, str]:
    """Run the uplift hook, stopping it and every child it started when it overruns."""
    runner, hook = repo / "bin" / "run-bun", repo / "hooks" / "uplift.ts"
    if not (runner.is_file() and hook.is_file()):
        raise BridgeError(f"no Ultrathink checkout at {repo} (set ULTRATHINK_REPO)")
    limit = max_seconds()
    process = subprocess.Popen(
        [str(runner), str(hook)],
        cwd=cwd,
        env=planner_env(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        return process.communicate(json.dumps(payload), timeout=limit)
    except subprocess.TimeoutExpired:
        raise BridgeError(f"planning did not finish within {limit}s") from None
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()


def attrs(tag_body: str) -> dict[str, str]:
    return {key: html.unescape(value) for key, value in ATTR_RE.findall(tag_body)}


def clean(text: str) -> str:
    return " ".join(html.unescape(text).split())


def spec_of(context: str) -> str:
    """The plan's XML only, so text quoted elsewhere in the context is never read as a plan.

    The root element is named for the kind of request (BUILD_PROMPT, FIX_PROMPT,
    UPLIFTED_PROMPT and so on) and may carry attributes.
    """
    closings = list(re.finditer(r"</([A-Z_]*PROMPT)>", context))
    if not closings:
        return ""
    end = closings[-1]
    start = context.rfind(f"<{end.group(1)}", 0, end.start())
    return context[start : end.start()] if start >= 0 else ""


def summarise(context: str) -> list[str]:
    spec = spec_of(context)
    lines: list[str] = []
    goal = re.search(r"<GOAL>(.*?)</GOAL>", spec, re.S)
    if goal and clean(goal.group(1)):
        lines.append(f"goal: {clean(goal.group(1))}")
    nodes = [attrs(match) for match in re.findall(r"<NODE\s+([^>]*)>", spec)]
    if nodes:
        lines.append("steps:")
        lines += [f"  {n.get('id', '?')} {n.get('kind', '')}: {n.get('title', '')}" for n in nodes]
    waves = re.findall(r"<WAVE\s+([^>]*)>([^<]*)</WAVE>", spec)
    if waves:
        lines.append("waves:")
        lines += [f"  wave {attrs(a).get('n', '?')}: {clean(body)}" for a, body in waves]
    questions = []
    for head, body in re.findall(r"<CLARIFICATION\s+([^>]*)>(.*?)</CLARIFICATION>", spec, re.S):
        info = attrs(head)
        question = re.search(r"<QUESTION>(.*?)</QUESTION>", body, re.S)
        options = re.findall(r"<OPTION(\s[^>]*)?>(.*?)</OPTION>", body, re.S)
        kind = "blocking" if info.get("blocking") == "true" else "optional"
        line = f"  [{kind}] {info.get('id', '?')} {clean(question.group(1)) if question else ''}"
        for flags, label in options:
            mark = " (recommended)" if attrs(flags).get("recommended") == "true" else ""
            line += f"\n      - {clean(label)}{mark}"
        questions.append(line)
    lines.append("questions:" if questions else "questions: none")
    return lines + questions


def plan(project: str) -> int:
    root = repos_root()
    cwd = project_dir(root, project)
    out = output_dir(root, project)
    request = out.parent / "args.txt"
    text = request.read_text(encoding="utf-8").strip() if request.is_file() else ""
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    payload = {
        "hook_event_name": "UserPromptSubmit",
        "prompt": f"/gsd-poteto {text}".rstrip(),
        "cwd": str(cwd),
        "session_id": f"duet-poteto-{stamp}-{secrets.token_hex(4)}",
    }
    (out / "plan.md").unlink(missing_ok=True)
    repo = Path(os.environ.get("ULTRATHINK_REPO") or root / "claude-ultrathink")
    stdout, stderr = run_hook(repo, cwd, payload)

    try:
        reply = json.loads(stdout) if stdout.strip() else {}
    except json.JSONDecodeError:
        raise BridgeError("the planner's reply was not JSON") from None
    context = (reply.get("hookSpecificOutput") or {}).get("additionalContext")
    status = clean(str(reply.get("systemMessage") or reply.get("reason") or ""))[:700]

    if not isinstance(context, str) or not context.strip():
        if status:
            print(f"skipped: {status}")
            return EXIT_SKIPPED
        tail = "\n".join(stderr.strip().splitlines()[-10:])
        raise BridgeError(f"the planner returned no plan\n{tail}".rstrip())

    write_private(out / "plan.md", context)
    if status:
        print(status)
    if DEGRADED_MARKER in context:
        reason = context.split(DEGRADED_MARKER, 1)[1].strip().split("\n\n", 1)[0]
        raise BridgeError(f"planning degraded, no real plan: {clean(reason)[:400]}")
    print("\n".join(summarise(context)))
    print(f"full plan: {out / 'plan.md'}")
    return EXIT_OK


def show(project: str) -> int:
    root = repos_root()
    project_dir(root, project)
    path = output_dir(root, project) / "plan.md"
    if not path.is_file():
        raise BridgeError(f"no plan yet for {project}")
    print(path.read_text(encoding="utf-8"))
    return EXIT_OK


def main(argv: list[str]) -> int:
    commands = {"plan": plan, "show": show}
    if len(argv) != 2 or argv[0] not in commands:
        print("usage: duet_ultrathink.py plan|show <project>", file=sys.stderr)
        return EXIT_USAGE
    try:
        return commands[argv[0]](argv[1])
    except BridgeError as error:
        print(f"duet_ultrathink: {error}", file=sys.stderr)
        return error.code
    except OSError as error:
        print(f"duet_ultrathink: {error}", file=sys.stderr)
        return EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
