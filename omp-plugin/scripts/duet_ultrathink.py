#!/usr/bin/env python3
"""Plan a Claude Duet /gsd-poteto request with Ultrathink before any phase work starts.

Claude Code, Omp, Muse and Grok plan with Ultrathink from a UserPromptSubmit hook.
Claude Duet has no prompt hooks, so the gsd-poteto skill calls this bridge instead.
It plans the request Duet wrote to <runs>/<project>/args.txt and prints a short
summary of the plan.

  duet_ultrathink.py plan <project>   plan the request (takes minutes)
  duet_ultrathink.py show <project>   print the last full plan

<project> is a folder directly under the repos root. The request only travels
through args.txt and the planner's stdin, never through a shell.

Planning is done by claude-ultrathink/bin/ultrathink-duet, which works in the
background and stores every model answer. The bridge prints the run id and waits.
When the bridge is killed or its time is up the run goes on, and the same `plan`
picks it up again: it waits for a live run, resumes a held one and collects a
finished one. A checkout without that runner is planned through its prompt hook
(hooks/uplift.ts), which starts over every time and is stopped when time is up.

Each plan is kept as <runs>/<project>/ultrathink/plan-<run id>.md, and plan.md
beside it is the project's latest.

Exit codes: 0 planned, 1 failed, degraded or not finished in time, 2 usage,
4 skipped by Ultrathink.

Environment:
  POTETO_ROOT            repos root (default: the folder that holds this checkout)
  POTETO_RUNS_DIR        run folder (default: <root>/duet-loop/runs)
  ULTRATHINK_REPO        claude-ultrathink checkout (default: <root>/claude-ultrathink)
  ULTRATHINK_DUET_HOST   planning host (default: muse)
  ULTRATHINK_DUET_STATE  planner state (default: the runner's own folder; for the
                         prompt hook, ~/.config/ultrathink-duet)
  ULTRATHINK_DUET_TRACK  1 lets the prompt hook create tracker rows (default: 0);
                         the runner never creates any
  ULTRATHINK_DUET_ALLOW_OFF_MAIN
                         1 lets the runner plan from a checkout that is not a clean
                         main, which it otherwise refuses (default: 0)
  ULTRATHINK_MAX_TIME    seconds to wait for the plan (default: 900)
"""

from __future__ import annotations

import datetime
import hashlib
import html
import json
import os
import re
import secrets
import signal
import subprocess
import sys
import time
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import fsio  # noqa: E402

PROJECT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
ATTR_RE = re.compile(r'([A-Za-z_]+)="([^"]*)"')
EXIT_OK, EXIT_FAILED, EXIT_USAGE, EXIT_SKIPPED = 0, 1, 2, 4
DEGRADED_MARKER = "## Planning degraded"
# One runner command only reads or changes a run record; the planning itself is in the background.
RUNNER_CALL_SECONDS = 120
POLL_SECONDS = 5
# An uncollected plan older than this no longer answers a repeated request: the project has moved on.
COLLECT_SECONDS = 24 * 3600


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
    fsio.atomic_write(path, text, mode=0o600)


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
        encoding="utf-8",
        errors="replace",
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


def deliver(out: Path, name: str, context: str) -> int:
    """Keep the plan under its own name and as plan.md, then print its summary."""
    kept = out / f"plan-{name}.md"
    write_private(kept, context)
    write_private(out / "plan.md", context)
    if DEGRADED_MARKER in context:
        reason = context.split(DEGRADED_MARKER, 1)[1].strip().split("\n\n", 1)[0]
        raise BridgeError(f"planning degraded, no real plan: {clean(reason)[:400]}")
    print("\n".join(summarise(context)))
    print(f"full plan: {kept}")
    return EXIT_OK


def plan_with_hook(repo: Path, cwd: Path, out: Path, prompt: str) -> int:
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    session = f"duet-poteto-{stamp}-{secrets.token_hex(4)}"
    payload = {
        "hook_event_name": "UserPromptSubmit",
        "prompt": prompt,
        "cwd": str(cwd),
        "session_id": session,
    }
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
        raise BridgeError(f"the planner returned no plan\n{tail(stderr)}".rstrip())
    if status:
        print(status)
    return deliver(out, session, context)


def tail(text: str) -> str:
    return "\n".join(text.strip().splitlines()[-10:])


def note(text: str) -> None:
    print(f"duet_ultrathink: {text}", file=sys.stderr, flush=True)


class Runner:
    """The durable planner, bin/ultrathink-duet. Every command answers with one JSON object."""

    def __init__(self, path: Path, cwd: Path):
        self.path, self.cwd = path, cwd
        self.noted: list[object] = []
        self.work_flags = ["--detach"]
        if os.environ.get("ULTRATHINK_DUET_ALLOW_OFF_MAIN") == "1":
            self.work_flags.append("--allow-off-main")
        self.env = dict(os.environ)
        # Without an override the runs stay where a plain `ultrathink-duet status <run id>` finds them.
        if state := self.env.get("ULTRATHINK_DUET_STATE"):
            self.env["ULTRATHINK_STATE_DIR"] = state

    def call(self, *args: str, stdin: str = "") -> dict[str, object]:
        """The command's answer. One it refused is {"error": ...}; one it could not run is a BridgeError."""
        try:
            done = subprocess.run(
                [str(self.path), *args],
                cwd=self.cwd,
                env=self.env,
                input=stdin,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=RUNNER_CALL_SECONDS,
            )
        except subprocess.TimeoutExpired:
            raise BridgeError(f"ultrathink-duet {args[0]} did not answer within {RUNNER_CALL_SECONDS}s") from None
        try:
            answer = json.loads(done.stdout)
        except json.JSONDecodeError:
            answer = None
        if not isinstance(answer, dict):
            raise BridgeError(f"ultrathink-duet {args[0]} gave no answer\n{tail(done.stderr)}".rstrip())
        if done.returncode == EXIT_USAGE:
            raise BridgeError(f"ultrathink-duet {args[0]}: {answer.get('error')}", EXIT_USAGE)
        warnings = answer.get("warnings")
        for warning in warnings if isinstance(warnings, list) else []:
            if warning not in self.noted:
                self.noted.append(warning)
                note(clean(str(warning)))
        return answer

    def start(self, prompt: str) -> dict[str, object]:
        """Start the request in the background, or join the run that is still open for it."""
        flags = ["--host", os.environ.get("ULTRATHINK_DUET_HOST") or "muse", *self.work_flags]
        answer = self.call("start", "--project", str(self.cwd), "--stdin", *flags, stdin=prompt)
        if "error" in answer:
            raise BridgeError(f"Ultrathink refused the request: {answer['error']}")
        # The id becomes a file name.
        if not PROJECT_RE.fullmatch(str(answer.get("runId", ""))):
            raise BridgeError("ultrathink-duet start named no run")
        return answer

    def uncollected(self, marker: Path) -> dict[str, object] | None:
        """The run an earlier, interrupted `plan` left for this same request, if it is still of use."""
        try:
            run_id, age = marker.read_text(encoding="utf-8").strip(), time.time() - marker.stat().st_mtime
        except FileNotFoundError:
            return None
        if not PROJECT_RE.fullmatch(run_id):
            return None
        run = self.call("status", run_id)
        return {**run, "runId": run_id} if run.get("status") == "planned" and age < COLLECT_SECONDS else None

    def finish(self, run: dict[str, object], limit: int) -> dict[str, object]:
        """Wait until the run has ended. One that is held is resumed once; held again, the caller has to know."""
        run_id = str(run["runId"])
        deadline = time.monotonic() + limit
        pause, resumed = 0.25, False
        refusal: object = None
        while run.get("status") in ("queued", "running", "held"):
            if run["status"] == "held":
                if resumed:
                    reason = clean(str(refusal or run.get("reason") or "no reason given"))
                    raise BridgeError(f"run {run_id} is held: {reason}; the same plan command resumes it")
                resumed = True
                refusal = self.call("resume", run_id, *self.work_flags).get("error")
            elif (left := deadline - time.monotonic()) <= 0:
                raise BridgeError(
                    f"run {run_id} is still planning after {limit}s and goes on in the background; "
                    "the same plan command picks it up"
                )
            else:
                time.sleep(min(pause, left))
                pause = min(2 * pause, POLL_SECONDS)
            run = self.call("status", run_id)
            if "error" in run:
                raise BridgeError(f"run {run_id}: {run['error']}")
        return run


def plan_with_runner(path: Path, cwd: Path, out: Path, prompt: str) -> int:
    limit = max_seconds()
    if os.environ.get("ULTRATHINK_DUET_TRACK") == "1":
        note("ULTRATHINK_DUET_TRACK has no effect, the runner creates no tracker rows")
    runner = Runner(path, cwd)
    # Names the run of a request until its outcome was reported. The runner joins a repeated request to an open
    # run only, so without this a plan that finished after the bridge was killed would be made a second time.
    marker = out / f"open-{hashlib.sha256(prompt.encode()).hexdigest()[:16]}.txt"
    run = runner.uncollected(marker) or runner.start(prompt)
    run_id = str(run["runId"])
    write_private(marker, f"{run_id}\n")
    # Flushed, so the id is known even when the caller cuts the wait short.
    print(f"run: {run_id}", flush=True)

    run = runner.finish(run, limit)
    status, reason = run.get("status"), clean(str(run.get("reason") or "no reason given"))[:700]
    if status == "planned":
        result = runner.call("result", run_id, "--json")
        # The runner has answered. A plan that cannot be used now cannot be used on the next call either.
        marker.unlink(missing_ok=True)
        context = result.get("plan")
        if not isinstance(context, str) or not context.strip():
            raise BridgeError(f"run {run_id} is planned but returned no plan: {result.get('error') or 'it is empty'}")
        return deliver(out, run_id, context)
    marker.unlink(missing_ok=True)
    if status == "skipped":
        print(f"skipped: {reason}")
        return EXIT_SKIPPED
    raise BridgeError(f"run {run_id} {status}: {reason}")


def plan(project: str) -> int:
    root = repos_root()
    cwd = project_dir(root, project)
    out = output_dir(root, project)
    request = out.parent / "args.txt"
    text = request.read_text(encoding="utf-8").strip() if request.is_file() else ""
    prompt = f"/gsd-poteto {text}".rstrip()
    (out / "plan.md").unlink(missing_ok=True)
    repo = Path(os.environ.get("ULTRATHINK_REPO") or root / "claude-ultrathink")
    runner = repo / "bin" / "ultrathink-duet"
    if runner.is_file():
        return plan_with_runner(runner, cwd, out, prompt)
    return plan_with_hook(repo, cwd, out, prompt)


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
