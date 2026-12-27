"""Run the shell of workflow steps that guard merges, taken verbatim from .github/workflows."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"


def run_block(workflow: str, step: str) -> str:
    text = (WORKFLOWS / workflow).read_text(encoding="utf-8")
    body = text.split(f"- name: {step}\n", 1)[1].split("        run: |\n", 1)[1]
    lines = []
    for line in body.splitlines(keepends=True):
        if line.strip() and not line.startswith(" " * 10):
            break
        lines.append(line)
    return textwrap.dedent("".join(lines))


@unittest.skipUnless(shutil.which("bash") and shutil.which("git"), "bash and git are required")
class WorkflowScriptTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()

    def bash(self, script: str, cwd: Path | None = None, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", "-e", "-c", script],
            cwd=cwd or self.tmp,
            env={**os.environ, **env},
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_kernel_gate_accepts_skips_only_for_an_unchanged_kernel(self) -> None:
        gate = run_block("kernel.yml", "Require every kernel job to pass, or to be skipped for an unchanged kernel")
        skipped = "success success skipped skipped"
        self.assertEqual(self.bash(gate, KERNEL="false", RESULTS=skipped).returncode, 0)
        self.assertNotEqual(self.bash(gate, KERNEL="true", RESULTS=skipped).returncode, 0)
        self.assertEqual(self.bash(gate, KERNEL="true", RESULTS="success success success success").returncode, 0)

    def test_kernel_change_detection(self) -> None:
        detect = run_block("kernel.yml", "Compare with the base commit")
        repo = self.tmp / "repo"
        repo.mkdir()

        def git(*args: str) -> str:
            return subprocess.run(
                ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *args],
                cwd=repo,
                capture_output=True,
                text=True,
                check=True,
                timeout=30,
            ).stdout.strip()

        def commit(path: str) -> str:
            (repo / path).parent.mkdir(parents=True, exist_ok=True)
            (repo / path).write_text(path, encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", path)
            return git("rev-parse", "HEAD")

        def kernel(base: str) -> str:
            output = self.tmp / "output"
            output.write_text("", encoding="utf-8")
            proc = self.bash(detect, cwd=repo, BASE_SHA=base, GITHUB_OUTPUT=str(output))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return output.read_text(encoding="utf-8").strip()

        git("init", "-q")
        first = commit("README.md")
        second = commit("docs/note.md")
        self.assertEqual(kernel(first), "kernel=false")
        commit("omp-plugin/scripts/new_helper.py")
        self.assertEqual(kernel(second), "kernel=true")
        # A rewritten base: the object exists but is not an ancestor of HEAD.
        git("checkout", "-q", "-b", "rewritten", first)
        commit("docs/other.md")
        self.assertEqual(kernel(second), "kernel=true")

    def test_bump_body_fence_survives_a_carriage_return_in_a_subject(self) -> None:
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        fakes = {
            "git": """#!/usr/bin/env bash
case "$*" in
  "diff --quiet") exit 1 ;;
  "diff --submodule=log"*) printf 'Submodule plugins a..b:\\n  > x\\r~~~~\\rinjected\\n' ;;
  *rev-parse*) echo same ;;
esac
""",
            "gh": """#!/usr/bin/env bash
while [ "$1" != "--body-file" ]; do shift; done
cp "$2" "$BODY_OUT"
""",
        }
        for name, text in fakes.items():
            (bin_dir / name).write_text(text, encoding="utf-8")
            (bin_dir / name).chmod(0o755)
        out = self.tmp / "body.md"
        proc = self.bash(
            run_block("submodule-bump.yml", "Open bump PR"),
            PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            RUNNER_TEMP=str(self.tmp),
            BODY_OUT=str(out),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        # splitlines() treats a bare CR as a line break, as Markdown does.
        self.assertEqual(out.read_bytes().decode().splitlines().count("~~~~"), 1)


if __name__ == "__main__":
    unittest.main()
