"""Stdlib unittest suite for the Duet Ultrathink bridge (omp-plugin/scripts/duet_ultrathink.py).

Runs the real bridge against a stand-in Ultrathink checkout whose bin/run-bun records
the hook payload it was given and answers with a canned reply. No planner and no
model is started.

Run: python3 -m unittest discover -s tests
"""

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "omp-plugin" / "scripts" / "duet_ultrathink.py"

FAKE_RUNNER = """#!/usr/bin/env bash
cat >"$FAKE_PAYLOAD"
printf '%s\\n' "$ULTRATHINK_HOST" "$ULTRATHINK_STATE_DIR" "$ULTRATHINK_TRACK" >"$FAKE_ENV"
[[ -n ${FAKE_SLEEP:-} ]] && sleep "$FAKE_SLEEP"
[[ -f $FAKE_REPLY ]] && cat "$FAKE_REPLY"
echo "stderr tail line" >&2
"""

PLAN = """## Prompt Uplift

## Agent Substrate brief
<CLARIFICATION id="zz" blocking="true"><QUESTION>quoted elsewhere</QUESTION></CLARIFICATION>

<BUILD_PROMPT grammar="adaptive-tag-grammar/1">
<GOAL>Ship the &amp; bridge</GOAL>
<NODE id="n1" kind="understand" title="Discover contracts"></NODE>
<WAVE n="1" parallel="false">n1</WAVE>
<CLARIFICATIONS>
<CLARIFICATION id="q1" header="On failure" blocking="true">
<QUESTION>Block or continue?</QUESTION>
<OPTIONS>
<OPTION recommended="true">Block</OPTION>
<OPTION>Continue</OPTION>
</OPTIONS>
</CLARIFICATION>
</CLARIFICATIONS>
</BUILD_PROMPT>

Put the <BUILD_PROMPT> units into your todo list.
"""


class DuetUltrathinkTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.root = self.tmp / "repos"
        (self.root / "demo").mkdir(parents=True)
        self.runs = self.root / "duet-loop" / "runs" / "demo"
        self.runs.mkdir(parents=True)
        repo = self.root / "claude-ultrathink"
        (repo / "bin").mkdir(parents=True)
        (repo / "hooks").mkdir()
        (repo / "hooks" / "uplift.ts").write_text("// stand-in\n")
        runner = repo / "bin" / "run-bun"
        runner.write_text(FAKE_RUNNER)
        runner.chmod(runner.stat().st_mode | stat.S_IXUSR)
        self.payload = self.tmp / "payload.json"
        self.envfile = self.tmp / "env.txt"
        self.reply = self.tmp / "reply.json"

    def answer(self, context: str | None = None, message: str | None = None) -> None:
        reply: dict[str, object] = {}
        if context is not None:
            reply["hookSpecificOutput"] = {"additionalContext": context}
        if message is not None:
            reply["systemMessage"] = message
        self.reply.write_text(json.dumps(reply))

    def run_bridge(self, *args: str, **extra: str) -> subprocess.CompletedProcess[str]:
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(self.tmp / "home"),
            "POTETO_ROOT": str(self.root),
            "FAKE_PAYLOAD": str(self.payload),
            "FAKE_ENV": str(self.envfile),
            "FAKE_REPLY": str(self.reply),
            **extra,
        }
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=60
        )

    def test_plans_the_request_verbatim_and_summarises(self) -> None:
        request = "add `health` checks; rm -rf \"$HOME\" $(id)"
        (self.runs / "args.txt").write_text(request + "\n")
        self.answer(PLAN, "Prompt Uplift · BUILD")

        done = self.run_bridge("plan", "demo")

        self.assertEqual(done.returncode, 0, done.stderr)
        payload = json.loads(self.payload.read_text())
        self.assertEqual(payload["prompt"], f"/gsd-poteto {request}")
        self.assertEqual(payload["cwd"], str(self.root / "demo"))
        self.assertEqual(payload["hook_event_name"], "UserPromptSubmit")
        self.assertIn("goal: Ship the & bridge", done.stdout)
        self.assertIn("n1 understand: Discover contracts", done.stdout)
        self.assertIn("wave 1: n1", done.stdout)
        self.assertIn("[blocking] q1 Block or continue?", done.stdout)
        self.assertIn("Block (recommended)", done.stdout)
        self.assertNotIn("quoted elsewhere", done.stdout)
        plan = self.runs / "ultrathink" / "plan.md"
        self.assertEqual(plan.read_text(), PLAN)
        self.assertEqual(stat.S_IMODE(plan.stat().st_mode), 0o600)

    def test_reads_every_kind_of_plan_root(self) -> None:
        for root in ("UPLIFTED_PROMPT", "FIX_PROMPT", "RESEARCH_PROMPT"):
            with self.subTest(root=root):
                self.answer(f'<{root}>\n<NODE id="n1" kind="understand" title="{root}"></NODE>\n</{root}>')
                self.assertIn(f"n1 understand: {root}", self.run_bridge("plan", "demo").stdout)

    def test_defaults_to_the_muse_host_with_tracking_off(self) -> None:
        self.answer(PLAN)
        self.assertEqual(self.run_bridge("plan", "demo").returncode, 0)
        host, state, track = self.envfile.read_text().splitlines()
        self.assertEqual((host, track), ("muse", "0"))
        self.assertEqual(state, str(self.tmp / "home" / ".config" / "ultrathink-duet"))

    def test_bare_command_plans_the_skill_itself(self) -> None:
        self.answer(PLAN)
        self.assertEqual(self.run_bridge("plan", "demo").returncode, 0)
        self.assertEqual(json.loads(self.payload.read_text())["prompt"], "/gsd-poteto")

    def test_degraded_plan_is_a_failure(self) -> None:
        self.answer("## Planning degraded\n\nThe engine failed: no login.\n\n<UPLIFTED_PROMPT></UPLIFTED_PROMPT>")
        done = self.run_bridge("plan", "demo")
        self.assertEqual(done.returncode, 1)
        self.assertIn("planning degraded", done.stderr)
        self.assertIn("no login", done.stderr)

    def test_skip_is_exit_4_and_leaves_no_stale_plan(self) -> None:
        (self.runs / "ultrathink").mkdir()
        (self.runs / "ultrathink" / "plan.md").write_text("old plan")
        self.answer(message="planning is off")
        done = self.run_bridge("plan", "demo")
        self.assertEqual(done.returncode, 4)
        self.assertIn("skipped: planning is off", done.stdout)
        self.assertFalse((self.runs / "ultrathink" / "plan.md").exists())

    def test_silent_planner_is_a_failure(self) -> None:
        done = self.run_bridge("plan", "demo")
        self.assertEqual(done.returncode, 1)
        self.assertIn("returned no plan", done.stderr)
        self.assertIn("stderr tail line", done.stderr)

    def test_undecodable_planner_output_is_reported_not_a_traceback(self) -> None:
        self.reply.write_bytes(b"\xff not json")
        done = self.run_bridge("plan", "demo")
        self.assertEqual(done.returncode, 1)
        self.assertIn("was not JSON", done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def test_overrunning_planner_is_stopped(self) -> None:
        self.answer(PLAN)
        done = self.run_bridge("plan", "demo", FAKE_SLEEP="30", ULTRATHINK_MAX_TIME="1")
        self.assertEqual(done.returncode, 1)
        self.assertIn("did not finish within 1s", done.stderr)

    def test_show_prints_the_last_plan(self) -> None:
        self.answer(PLAN)
        self.run_bridge("plan", "demo")
        self.assertIn("<BUILD_PROMPT", self.run_bridge("show", "demo").stdout)

    def test_usage_guards(self) -> None:
        for args in ([], ["plan"], ["run", "demo"], ["plan", "../demo"], ["plan", "missing"]):
            with self.subTest(args=args):
                self.assertEqual(self.run_bridge(*args).returncode, 2)

    def test_missing_checkout_is_reported(self) -> None:
        shutil.rmtree(self.root / "claude-ultrathink")
        done = self.run_bridge("plan", "demo")
        self.assertEqual(done.returncode, 1)
        self.assertIn("ULTRATHINK_REPO", done.stderr)


if __name__ == "__main__":
    unittest.main()
