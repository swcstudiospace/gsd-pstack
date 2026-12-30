"""Stdlib unittest suite for the Duet live steering bridge (omp-plugin/scripts/duet_steer.py).

Runs the real bridge against a stand-in `bun` that records the substrate CLI argv and
answers like `substrate steer`. No Substrate server is contacted.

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
from typing import Any

SCRIPT = Path(__file__).resolve().parent.parent / "omp-plugin" / "scripts" / "duet_steer.py"
SESSION = "ls_" + "a" * 64

FAKE_BUN = f"""#!{sys.executable}
import json, os, sys
args = sys.argv[3:]  # drop the CLI path and "steer"
with open(os.environ["FAKE_CALLS"], "a") as log:
    log.write(json.dumps({{"args": args, "token_file": os.environ.get("SUBSTRATE_TOKEN_FILE"),
                          "token": os.environ.get("SUBSTRATE_TOKEN")}}) + "\\n")
sub = args[0]
code = int(os.environ.get("FAKE_EXIT_" + sub.upper(), "0"))
if code:
    print("substrate steer " + sub + ": refused", file=sys.stderr)
    sys.exit(code)
if sub == "open":
    binding = args[args.index("--binding-file") + 1]
    open(binding, "x").close()
    print(json.dumps({{"status": "issued", "session_id": "{SESSION}", "binding_file": binding}}))
elif sub == "list":
    print(json.dumps([{{"directive_id": "d1", "action": "redirect", "body": "tests first"}}]))
elif sub == "context":
    print(os.environ.get("FAKE_CONTEXT", "{{}}"))
else:
    print(sub + " ok")
"""


class DuetSteerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.root = self.tmp / "repos"
        project = self.root / "demo"
        project.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(project)], check=True)
        subprocess.run(
            ["git", "-C", str(project), "remote", "add", "origin", "https://github.com/acme/widgets.git"],
            check=True,
        )
        self.home = self.tmp / "substrate"
        (self.home / "packages" / "cli" / "src").mkdir(parents=True)
        (self.home / "packages" / "cli" / "src" / "index.ts").write_text("// stand-in\n")
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        bun = bin_dir / "bun"
        bun.write_text(FAKE_BUN)
        bun.chmod(0o755)
        self.token = self.tmp / "duet.token"
        self.token.write_text("not-a-real-token\n")
        self.token.chmod(0o600)
        self.calls = self.tmp / "calls.jsonl"
        self.state = self.tmp / "state"
        self.env = {
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "HOME": str(self.tmp / "home"),
            "POTETO_ROOT": str(self.root),
            "SUBSTRATE_HOME": str(self.home),
            "SUBSTRATE_TOKEN_FILE": str(self.token),
            "SUBSTRATE_TOKEN": "another-surfaces-token",
            "SUBSTRATE_STEER_STATE": str(self.state),
            "FAKE_CALLS": str(self.calls),
        }

    def run_bridge(self, *args: str, **extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            env={**self.env, **extra},
            capture_output=True,
            text=True,
            timeout=60,
        )

    def cli_calls(self) -> list[dict[str, Any]]:
        if not self.calls.exists():
            return []
        return [json.loads(line) for line in self.calls.read_text().splitlines()]

    def test_open_issues_one_owner_only_session_per_task(self) -> None:
        done = self.run_bridge("open", "demo", "task-1")

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(SESSION, done.stdout)
        call = self.cli_calls()[0]
        self.assertEqual(call["args"][:3], ["open", "--repo", "acme/widgets"])
        self.assertEqual(call["args"][-2:], ["--surface", "duet"])
        self.assertEqual(call["token_file"], str(self.token))
        self.assertIsNone(call["token"], "another surface's token must never be passed on")
        record = self.state / "demo" / "task-1.json"
        self.assertEqual(json.loads(record.read_text())["session_id"], SESSION)
        self.assertEqual(stat.S_IMODE(record.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(record.parent.stat().st_mode), 0o700)

    def test_an_existing_state_folder_others_can_read_is_made_owner_only(self) -> None:
        folder = self.state / "demo"
        folder.mkdir(parents=True)
        folder.chmod(0o755)

        done = self.run_bridge("open", "demo", "task-1")

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)

    def test_every_new_level_of_a_nested_state_dir_is_owner_only(self) -> None:
        self.addCleanup(os.umask, os.umask(0o002))
        base = self.tmp / "nest" / "state"

        done = self.run_bridge("open", "demo", "task-1", SUBSTRATE_STEER_STATE=str(base))

        self.assertEqual(done.returncode, 0, done.stderr)
        for level in (base.parent, base, base / "demo"):
            self.assertEqual(stat.S_IMODE(level.stat().st_mode), 0o700, level)

    def test_open_again_renews_instead_of_issuing(self) -> None:
        self.run_bridge("open", "demo", "task-1")
        done = self.run_bridge("open", "demo", "task-1")
        self.assertIn("renewed", done.stdout)
        self.assertEqual([c["args"][0] for c in self.cli_calls()], ["open", "heartbeat"])

    def test_ended_session_is_replaced(self) -> None:
        self.run_bridge("open", "demo", "task-1")
        done = self.run_bridge("open", "demo", "task-1", FAKE_EXIT_HEARTBEAT="3")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([c["args"][0] for c in self.cli_calls()], ["open", "heartbeat", "open"])

    def test_outage_keeps_the_session(self) -> None:
        self.run_bridge("open", "demo", "task-1")
        done = self.run_bridge("open", "demo", "task-1", FAKE_EXIT_HEARTBEAT="1")
        self.assertEqual(done.returncode, 1)
        self.assertTrue((self.state / "demo" / "task-1.json").exists())

    def test_lost_binding_record_starts_a_new_session(self) -> None:
        self.run_bridge("open", "demo", "task-1")
        (self.state / "demo" / "task-1.binding").unlink()
        self.assertIn("run open first", self.run_bridge("read", "demo", "task-1").stderr)
        done = self.run_bridge("open", "demo", "task-1")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([c["args"][0] for c in self.cli_calls()], ["open", "open"])

    def test_read_renews_then_lists_queued_directives(self) -> None:
        self.run_bridge("open", "demo", "task-1")
        done = self.run_bridge("read", "demo", "task-1")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("tests first", done.stdout)
        self.assertIn("grant no permission", done.stdout)
        listing = self.cli_calls()[-1]["args"]
        self.assertEqual(listing[0], "list")
        self.assertIn(SESSION, listing)
        self.assertIn("queued", listing)

    def test_read_without_a_session_fails(self) -> None:
        done = self.run_bridge("read", "demo", "task-1")
        self.assertEqual(done.returncode, 1)
        self.assertIn("run open first", done.stderr)

    def test_close_forgets_the_task_even_when_already_gone(self) -> None:
        self.run_bridge("open", "demo", "task-1")
        done = self.run_bridge("close", "demo", "task-1", FAKE_EXIT_CLOSE="3")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(list((self.state / "demo").iterdir()), [])

    def test_status_names_the_repository(self) -> None:
        done = self.run_bridge("status", "demo")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.cli_calls()[0]["args"][:3], ["status", "--repo", "acme/widgets"])

    def test_sessions_lists_the_repository(self) -> None:
        done = self.run_bridge("sessions", "demo")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.cli_calls()[0]["args"][:3], ["sessions", "--repo", "acme/widgets"])

    def test_send_queues_one_directive(self) -> None:
        for action in ("pause", "redirect", "annotate"):
            done = self.run_bridge("send", "demo", SESSION, action, "tests first")
            self.assertEqual(done.returncode, 0, done.stderr)
        call = self.cli_calls()[0]["args"]
        self.assertEqual(call[:7], ["queue", "--session", SESSION, "--action", "pause", "--body", "tests first"])
        self.assertEqual(call[-2:], ["--surface", "duet"])

    def test_send_reports_a_refusal(self) -> None:
        done = self.run_bridge("send", "demo", SESSION, "pause", "stop", FAKE_EXIT_QUEUE="3")
        self.assertEqual(done.returncode, 3)
        self.assertIn("refused", done.stderr)

    def test_send_guards_call_nothing(self) -> None:
        for args in (
            ("ls_short", "pause", "x"),
            (SESSION, "delete", "x"),
            (SESSION, "pause", "  "),
            (SESSION, "pause", "x" * 4097),
        ):
            with self.subTest(args=args[:2]):
                self.assertEqual(self.run_bridge("send", "demo", *args).returncode, 2)
        self.assertEqual(self.cli_calls(), [])

    def test_messaging_acts_as_the_task_with_its_binding(self) -> None:
        self.run_bridge("open", "demo", "task-1")
        other = "ls_" + "b" * 64
        done = self.run_bridge("message", "demo", "task-1", other, "annotate", "rebase first")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.run_bridge("receipts", "demo", "task-1", "d-7")
        self.run_bridge("mark-read", "demo", "task-1", "d-7")
        sent, receipts, read = [call["args"] for call in self.cli_calls()[1:]]
        self.assertEqual(sent[:4], ["message", "--session", SESSION, "--binding-file"])
        self.assertEqual(
            sent[5:], ["--to", other, "--action", "annotate", "--body", "rebase first", "--surface", "duet"]
        )
        self.assertEqual(receipts[:4], ["receipts", "--session", SESSION, "--binding-file"])
        self.assertEqual(receipts[5:], ["d-7", "--surface", "duet"])
        self.assertEqual(read[0], "mark-read")

    def test_messaging_guards_call_nothing(self) -> None:
        self.run_bridge("open", "demo", "task-1")
        other = "ls_" + "b" * 64
        for args in (
            ("message", "demo", "task-1", other, "pause", "x"),
            ("message", "demo", "task-1", "ls_short", "annotate", "x"),
            ("message", "demo", "task-1", other, "annotate", "x" * 1025),
            ("receipts", "demo", "task-1", "-d7"),
        ):
            with self.subTest(args=args[3:5]):
                self.assertEqual(self.run_bridge(*args).returncode, 2)
        self.assertEqual(self.run_bridge("receipts", "demo", "task-2", "d-7").returncode, 1)
        self.assertEqual([call["args"][0] for call in self.cli_calls()], ["open"])

    def test_missing_or_loose_token_is_exit_3_and_calls_nothing(self) -> None:
        for case in ("missing", "world-readable"):
            with self.subTest(case=case):
                if case == "missing":
                    done = self.run_bridge("open", "demo", "t", SUBSTRATE_TOKEN_FILE=str(self.tmp / "nope"))
                else:
                    self.token.chmod(0o644)
                    done = self.run_bridge("open", "demo", "t")
                self.assertEqual(done.returncode, 3)
                self.assertIn("not set up", done.stderr)
                self.assertNotIn("not-a-real-token", done.stdout + done.stderr)
        self.assertEqual(self.cli_calls(), [])

    def test_an_undecodable_remote_url_is_read_not_a_traceback(self) -> None:
        git = self.tmp / "bin" / "git"
        git.write_text("#!/bin/sh\nprintf 'https://\\377@github.com/acme/widgets.git\\n'\n")
        git.chmod(0o755)

        done = self.run_bridge("status", "demo")

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.cli_calls()[0]["args"][:3], ["status", "--repo", "acme/widgets"])

    def test_usage_guards(self) -> None:
        for args in ([], ["open", "demo"], ["drop", "demo", "t"], ["open", "../demo", "t"], ["read", "demo", "a/b"]):
            with self.subTest(args=args):
                self.assertEqual(self.run_bridge(*args).returncode, 2)


if __name__ == "__main__":
    unittest.main()
