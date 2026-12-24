"""Stdlib unittest suite for the Duet /gsd-poteto bridge (omp-plugin/scripts/duet-poteto.sh).

Runs the bash script against a stand-in `omp` on PATH that records its argv, with a
temporary project root and runs dir. Covers the POTETO_READONLY switch (read, grep and
glob only, no MCP or extensions, no saved session), the default full-tool run, the run
log, exit-code passthrough and the usage guards. No real omp is started.

Run: python3 -m unittest discover -s tests
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "omp-plugin" / "scripts" / "duet-poteto.sh"

FAKE_OMP = """#!/usr/bin/env bash
printf '%s\\0' "$@" >"$FAKE_OMP_ARGV"
echo "fake omp ran"
exit "${FAKE_OMP_EXIT:-0}"
"""

READONLY_FLAGS = ["--no-tools", "--tools=read,grep,glob", "--no-session"]


class DuetPotetoTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.root = self.tmp / "repos"
        self.runs = self.tmp / "runs"
        self.project = self.root / "demo"
        self.project.mkdir(parents=True)
        bindir = self.tmp / "bin"
        bindir.mkdir()
        omp = bindir / "omp"
        omp.write_text(FAKE_OMP)
        omp.chmod(0o755)
        self.argv_file = self.tmp / "omp-argv"
        self.env = {
            "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}",
            "HOME": str(self.tmp),
            "POTETO_ROOT": str(self.root),
            "POTETO_RUNS_DIR": str(self.runs),
            "FAKE_OMP_ARGV": str(self.argv_file),
        }

    def bridge(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(SCRIPT), *args],
            env={**self.env, **env},
            capture_output=True,
            text=True,
            timeout=60,
        )

    def omp_argv(self) -> list[str]:
        return self.argv_file.read_bytes().decode().split("\0")[:-1]

    def write_args(self, text: str) -> None:
        (self.runs / "demo").mkdir(parents=True, exist_ok=True)
        (self.runs / "demo" / "args.txt").write_text(text)

    def latest_log(self) -> str:
        return (self.runs / "demo" / "latest.log").read_text()

    def test_default_root_is_the_folder_that_holds_the_checkout(self) -> None:
        scripts = self.root / "gsd-pstack" / "omp-plugin" / "scripts"
        scripts.mkdir(parents=True)
        shutil.copy(SCRIPT, scripts / SCRIPT.name)
        link = self.tmp / "poteto"
        link.symlink_to(scripts / SCRIPT.name)
        env = {key: value for key, value in self.env.items() if key != "POTETO_ROOT"}

        result = subprocess.run(
            ["bash", str(link), "run", "demo"], env=env, capture_output=True, text=True, timeout=60
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(str(self.project), self.omp_argv())

    def test_readonly_run_limits_omp_to_read_grep_glob(self) -> None:
        self.write_args("plan only\n")
        result = self.bridge("run", "demo", POTETO_READONLY="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.omp_argv(),
            READONLY_FLAGS
            + ["-p", "--no-title", "--cwd", str(self.project), "--max-time", "12h", "/skill:gsd-poteto plan only "],
        )
        self.assertIn(", read-only)", self.latest_log().splitlines()[0])

    def test_default_run_keeps_full_tools(self) -> None:
        result = self.bridge("run", "demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        argv = self.omp_argv()
        self.assertEqual(argv[0], "-p")
        for flag in READONLY_FLAGS:
            self.assertNotIn(flag, argv)
        self.assertNotIn("read-only", self.latest_log())

    def test_only_one_turns_readonly_on(self) -> None:
        for value in ("0", "true", "yes", ""):
            with self.subTest(value=value):
                result = self.bridge("run", "demo", POTETO_READONLY=value)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("--no-tools", self.omp_argv())

    def test_run_log_and_exit_code_passthrough(self) -> None:
        result = self.bridge("run", "demo", FAKE_OMP_EXIT="3", POTETO_MAX_TIME="5m")
        self.assertEqual(result.returncode, 3)
        self.assertIn("5m", self.omp_argv())
        log = self.latest_log()
        self.assertTrue(log.startswith("== /gsd-poteto (project demo, started "), log)
        self.assertIn("fake omp ran", log)
        self.assertIn("== exit 3 at ", log)
        self.assertTrue((self.runs / "demo" / "latest.log").is_symlink())

    def test_log_tails_newest_run(self) -> None:
        self.bridge("run", "demo")
        result = self.bridge("log", "demo", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("== exit 0 at "), result.stdout)

    def test_usage_guards_exit_2_without_running_omp(self) -> None:
        cases = [
            (),
            ("bogus",),
            ("run",),
            ("run", "../etc"),
            ("run", "-rf"),
            ("run", "missing"),
            ("run", "demo", "extra"),
            ("answer", "demo", "k"),
            ("log", "demo", "ten"),
            ("log", "demo"),
        ]
        for args in cases:
            with self.subTest(args=args):
                result = self.bridge(*args, POTETO_READONLY="1")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertFalse(self.argv_file.exists())

    @unittest.skipUnless(shutil.which("shellcheck"), "shellcheck not installed")
    def test_shellcheck_clean(self) -> None:
        result = subprocess.run(["shellcheck", str(SCRIPT)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout)


if __name__ == "__main__":
    unittest.main()
