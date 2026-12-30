"""Stdlib unittest suite for the Duet Ultrathink bridge over the durable runner, bin/ultrathink-duet.

The stand-in checkout holds a fake runner that keeps run records in a temporary folder
and answers with the JSON of ultrathink's src/host/duet-cli.ts. No planner and no model
is started. The prompt hook route is covered by test_duet_ultrathink.py.

Run: python3 -m unittest discover -s tests
"""

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "omp-plugin" / "scripts" / "duet_ultrathink.py"
FIRST, SECOND = "duet-mjr8x2k0-00000000", "duet-mjr8x2k0-00000001"

# Every status read of an open run takes the next state from the `steps` file; the last one stays.
FAKE_RUNNER = """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

root = Path(os.environ["FAKE_RUNS"])
name, args = sys.argv[1], sys.argv[2:]
with open(root / "calls.log", "a") as log:
    log.write(json.dumps([name, *args]) + "\\n")
OPEN = ("queued", "running", "held")


def save(run):
    (root / f"{run['runId']}.json").write_text(json.dumps(run))


def answer(code, value):
    print(json.dumps(value))
    sys.exit(code)


if name == "start":
    if "FAKE_REFUSAL" in os.environ:
        answer(int(os.environ["FAKE_REFUSAL_CODE"]), {"error": os.environ["FAKE_REFUSAL"]})
    request = sys.stdin.read()
    runs = [json.loads(path.read_text()) for path in sorted(root.glob("duet-*.json"))]
    for run in runs:
        if run["request"] == request and run["status"] in OPEN:
            answer(0, {"existing": True, **run})
    run_id = f"duet-mjr8x2k0-{len(runs):08x}"
    save({"runId": run_id, "status": "queued", "request": request, "state": os.environ.get("ULTRATHINK_STATE_DIR")})
    answer(0, {"runId": run_id, "status": "queued", "warnings": ["a warning"]})

record = root / f"{args[0]}.json"
if not record.exists():
    answer(1, {"error": f"no run {args[0]}"})
run = json.loads(record.read_text())
if name == "status":
    steps = root / "steps"
    left = steps.read_text().split() if steps.exists() else ["planned"]
    if run["status"] in OPEN:
        run["status"] = left[0]
        run["reason"] = "the model stopped answering"
        save(run)
        steps.write_text(" ".join(left[1:] or left))
    answer(0, {**run, "warnings": ["a warning"]})
if name == "resume":
    if "FAKE_REFUSAL" in os.environ:
        answer(1, {"error": os.environ["FAKE_REFUSAL"]})
    save({**run, "status": "queued"})
    answer(0, {"runId": run["runId"], "status": "queued", "warnings": []})
if name == "result":
    answer(0, {**run, "plan": (root / "plan").read_text()})
"""

PLAN = """## Prompt Uplift

<BUILD_PROMPT grammar="adaptive-tag-grammar/1">
<GOAL>Ship the bridge</GOAL>
<NODE id="n1" kind="understand" title="Discover contracts"></NODE>
</BUILD_PROMPT>
"""


class DurableRunnerTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.root = self.tmp / "repos"
        self.project = self.root / "demo"
        self.project.mkdir(parents=True)
        self.args = self.root / "duet-loop" / "runs" / "demo" / "args.txt"
        self.out = self.args.parent / "ultrathink"
        self.out.mkdir(parents=True)
        self.store = self.tmp / "duet-runs"
        self.store.mkdir()
        self.plan_is(PLAN)
        # A hook that would leave a trace, so a silent fall back to it is noticed.
        self.checkout = self.root / "claude-ultrathink"
        (self.checkout / "bin").mkdir(parents=True)
        (self.checkout / "hooks").mkdir()
        (self.checkout / "hooks" / "uplift.ts").write_text("// stand-in\n")
        self.hook_trace = self.tmp / "hook-ran"
        self.script("run-bun", '#!/bin/sh\n: >"$HOOK_TRACE"\n')
        self.script("ultrathink-duet", FAKE_RUNNER)

    def tearDown(self) -> None:
        self.assertFalse(self.hook_trace.exists(), "the prompt hook ran")

    def script(self, name: str, text: str) -> None:
        path = self.checkout / "bin" / name
        path.write_text(text)
        path.chmod(0o755)

    def plan_is(self, text: str) -> None:
        (self.store / "plan").write_text(text)

    def request(self, text: str) -> None:
        self.args.write_text(text + "\n")

    def steps(self, *steps: str) -> None:
        (self.store / "steps").write_text(" ".join(steps))

    def record(self, run_id: str) -> dict[str, str | None]:
        found: dict[str, str | None] = json.loads((self.store / f"{run_id}.json").read_text())
        return found

    def finishes_unwatched(self, run_id: str) -> None:
        done = {**self.record(run_id), "status": "planned"}
        (self.store / f"{run_id}.json").write_text(json.dumps(done))

    def calls(self, name: str) -> list[list[str]]:
        rows = [json.loads(line) for line in (self.store / "calls.log").read_text().splitlines()]
        return [row[1:] for row in rows if row[0] == name]

    def bridge(self, **extra: str) -> subprocess.CompletedProcess[str]:
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(self.tmp / "home"),
            "POTETO_ROOT": str(self.root),
            "FAKE_RUNS": str(self.store),
            "HOOK_TRACE": str(self.hook_trace),
            **extra,
        }
        return subprocess.run(
            [sys.executable, str(SCRIPT), "plan", "demo"], env=env, capture_output=True, text=True, timeout=60
        )

    def test_plans_through_the_runner_and_prints_the_run_id_first(self) -> None:
        text = 'add `health` checks; $(id) "$PATH"\nand a second line'
        self.request(text)
        done = self.bridge()

        self.assertEqual(done.returncode, 0, done.stderr)
        kept = self.out / f"plan-{FIRST}.md"
        lines = done.stdout.splitlines()
        self.assertEqual((lines[0], lines[-1]), (f"run: {FIRST}", f"full plan: {kept}"))
        self.assertIn("goal: Ship the bridge", lines)
        self.assertEqual(done.stderr.count("a warning"), 1)
        for plan in (kept, self.out / "plan.md"):
            self.assertEqual(plan.read_text(), PLAN)
            self.assertEqual(stat.S_IMODE(plan.stat().st_mode), 0o600)
        self.assertEqual({path.name for path in self.out.iterdir()}, {kept.name, "plan.md"})
        # The request reached the runner on stdin, word for word; no command line held it.
        self.assertEqual(self.record(FIRST)["request"], f"/gsd-poteto {text}")
        self.assertEqual(
            self.calls("start"), [["--project", str(self.project), "--stdin", "--host", "muse", "--detach"]]
        )
        self.assertIsNone(self.record(FIRST)["state"])

    def test_time_up_leaves_the_run_going_and_the_same_plan_joins_it(self) -> None:
        self.steps("running")
        first = self.bridge(ULTRATHINK_MAX_TIME="1")
        self.assertEqual(first.returncode, 1)
        self.assertIn("still planning after 1s", first.stderr)
        self.assertEqual(self.calls("cancel"), [])

        self.steps("planned")
        second = self.bridge()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn(f"run: {FIRST}\n", second.stdout)

    def test_a_plan_that_finished_unwatched_is_collected_once(self) -> None:
        self.steps("running")
        self.bridge(ULTRATHINK_MAX_TIME="1")
        self.finishes_unwatched(FIRST)
        second = self.bridge()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn(f"run: {FIRST}\n", second.stdout)
        self.assertEqual(len(self.calls("start")), 1)

        # That plan was delivered, so asking again means a new one.
        self.steps("planned")
        self.assertIn(f"run: {SECOND}\n", self.bridge().stdout)

    def test_an_uncollected_plan_does_not_answer_for_ever(self) -> None:
        self.steps("running")
        self.bridge(ULTRATHINK_MAX_TIME="1")
        self.finishes_unwatched(FIRST)
        (marker,) = self.out.glob("open-*.txt")
        os.utime(marker, (0, 0))
        self.steps("planned")
        self.assertIn(f"run: {SECOND}\n", self.bridge().stdout)

    def test_a_marker_that_names_no_run_is_ignored(self) -> None:
        self.steps("running")
        self.bridge(ULTRATHINK_MAX_TIME="1")
        (marker,) = self.out.glob("open-*.txt")
        self.steps("planned")
        for text in ("../../elsewhere", "duet-gone0000-00000000"):
            with self.subTest(text=text):
                marker.write_text(text)
                self.assertEqual(self.bridge().returncode, 0)

    def test_a_held_run_is_resumed_once(self) -> None:
        self.steps("held", "planned")
        done = self.bridge()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.calls("resume"), [[FIRST, "--detach"]])

    def test_a_run_held_again_is_reported_and_kept_for_the_next_plan(self) -> None:
        self.steps("held", "held", "planned")
        first = self.bridge()
        self.assertEqual(first.returncode, 1)
        self.assertIn(f"run {FIRST} is held: the model stopped answering", first.stderr)
        self.assertEqual(len(self.calls("resume")), 1)
        second = self.bridge()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn(f"run: {FIRST}\n", second.stdout)

    def test_a_refused_resume_says_why(self) -> None:
        self.steps("held")
        self.bridge()
        # The run is open, so only the resume is refused; start would join it.
        self.script("ultrathink-duet", FAKE_RUNNER.replace('if "FAKE_REFUSAL" in os.environ:', "if False:", 1))
        done = self.bridge(FAKE_REFUSAL="the project folder is gone")
        self.assertEqual(done.returncode, 1)
        self.assertIn("is held: the project folder is gone", done.stderr)

    def test_other_requests_keep_their_own_plans(self) -> None:
        for text in ("one", "two"):
            self.request(text)
            self.steps("planned")
            self.plan_is(PLAN.replace("Ship", text))
            self.assertEqual(self.bridge().returncode, 0)
        kept = [(self.out / f"plan-{run_id}.md").read_text() for run_id in (FIRST, SECOND)]
        self.assertIn("<GOAL>one", kept[0])
        self.assertIn("<GOAL>two", kept[1])
        self.assertEqual((self.out / "plan.md").read_text(), kept[1])

    def test_a_run_that_ends_without_a_plan_leaves_none(self) -> None:
        for step, code in (("skipped", 4), ("failed", 1), ("cancelled", 1)):
            with self.subTest(step=step):
                (self.out / "plan.md").write_text("old plan")
                self.steps(step)
                done = self.bridge()
                self.assertEqual(done.returncode, code)
                self.assertIn(f"{step}: the model stopped answering", done.stdout + done.stderr)
                self.assertEqual(list(self.out.iterdir()), [])

    def test_a_degraded_or_empty_plan_is_a_failure(self) -> None:
        for plan, message in (
            ("## Planning degraded\n\nno login\n\nrest", "planning degraded, no real plan: no login"),
            ("\n", "returned no plan"),
        ):
            with self.subTest(message=message):
                self.plan_is(plan)
                self.steps("planned")
                done = self.bridge()
                self.assertEqual(done.returncode, 1)
                self.assertIn(message, done.stderr)
                self.assertEqual(list(self.out.glob("open-*")), [], "the next call would collect it again")

    def test_a_result_the_runner_refuses_says_why(self) -> None:
        self.script("ultrathink-duet", FAKE_RUNNER.replace('{**run, "plan"', '{"error": "unreadable record", "x"'))
        done = self.bridge()
        self.assertEqual(done.returncode, 1)
        self.assertIn("returned no plan: unreadable record", done.stderr)

    def test_a_refusal_keeps_its_exit_code_and_does_not_fall_back(self) -> None:
        for code in ("1", "2"):
            with self.subTest(code=code):
                done = self.bridge(FAKE_REFUSAL="this checkout is on wip, not main", FAKE_REFUSAL_CODE=code)
                self.assertEqual(done.returncode, int(code))
                self.assertIn("this checkout is on wip, not main", done.stderr)

    def test_settings_reach_the_runner(self) -> None:
        done = self.bridge(
            ULTRATHINK_DUET_HOST="claude-code",
            ULTRATHINK_DUET_STATE="/elsewhere",
            ULTRATHINK_DUET_ALLOW_OFF_MAIN="1",
            ULTRATHINK_DUET_TRACK="1",
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("creates no tracker rows", done.stderr)
        self.assertEqual(self.calls("start")[0][3:], ["--host", "claude-code", "--detach", "--allow-off-main"])
        self.assertEqual(self.record(FIRST)["state"], "/elsewhere")

    def test_a_runner_that_cannot_answer_is_reported(self) -> None:
        for text, message in (
            ("#!/bin/sh\necho 'bun not found' >&2\nexit 127\n", "bun not found"),
            ("#!/bin/sh\necho '{}'\n", "named no run"),
        ):
            with self.subTest(message=message):
                self.script("ultrathink-duet", text)
                done = self.bridge()
                self.assertEqual(done.returncode, 1)
                self.assertIn(message, done.stderr)
                self.assertNotIn("Traceback", done.stderr)


if __name__ == "__main__":
    unittest.main()
