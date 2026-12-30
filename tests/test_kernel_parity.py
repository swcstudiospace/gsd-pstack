"""Differential tests: runner.py, the Rust port (`gsd-run`) and the proven Rattle kernel must agree.

Run with the binaries to check:
    GSD_RUN=rust/target/release/gsd-run GSD_KERNEL=<rattle binary> python3 -m unittest tests.test_kernel_parity
A half without its variable is skipped. The kernel binary is x86-64-v3; on older CPUs point
GSD_KERNEL at a wrapper that runs it under `qemu-x86_64 -cpu max`.
"""

from __future__ import annotations

import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "omp-plugin" / "scripts"))

import fsio  # noqa: E402
import runner  # noqa: E402

RUNNER = ROOT / "omp-plugin" / "scripts" / "runner.py"
LEG = "plugins/pstack/skills/poteto-mode/playbooks/fix.md"
STATES = list(runner.TRANSITIONS)
# A path from each state to every source state, driven through runner.transition.
ROUTES = {
    "selected": [],
    "running": ["running"],
    "verifying": ["running", "verifying"],
    "parked-hitl": ["parked-hitl"],
    "done": ["running", "verifying", "done"],
    "blocked": ["blocked"],
    "failed": ["failed"],
}
EVIDENCE = {
    "c": {"command": "true", "exit_code": 0},
    "f": {"command": "false", "exit_code": 1},
    "a": {"artefact": "present.txt"},
    "m": {"artefact": "missing.txt"},
    "i": {},
}


def check(name: object = "c1", evidence: object = None) -> dict[str, Any]:
    return {"name": name, "evidence": EVIDENCE["c"] if evidence is None else evidence}


def verdict(checks: object = None, leg: object = LEG, result: object = "pass") -> dict[str, Any]:
    return {"leg": leg, "result": result, "checks": [check()] if checks is None else checks}


# Verdicts whose messages and records must match byte for byte.
VARIANTS: list[object] = [
    None,
    [],
    "pass",
    {},
    verdict(),
    verdict(leg="nope"),
    verdict(leg=None),
    verdict(leg=["a'b"]),
    verdict(result="fail"),
    verdict(result=None),
    verdict(checks=[]),
    verdict(checks="x"),
    verdict(checks=["x", 3]),
    verdict(checks=[check(name="")]),
    verdict(checks=[check(name=5, evidence=[])]),
    verdict(checks=[check(evidence={"command": "x", "exit_code": False})]),
    verdict(checks=[check(evidence={"command": "x", "exit_code": 0.0})]),
    verdict(checks=[check(evidence={"command": "x"})]),
    verdict(checks=[check(evidence={"command": "x", "artefact": "present.txt"})]),
    verdict(checks=[check(evidence={"artefact": "/etc/hostname"})]),
    verdict(checks=[check(evidence={"artefact": ""})]),
    verdict(checks=[check(evidence={"artefact": 7})]),
    verdict(checks=[check(evidence={"artefact": "present.txt/"})]),
    verdict(leg="a\u00a0b\u200bc\u2028d\ue000\U000e0001\U0001fffe\U0002ffff"),
    verdict(checks=[check(name="é 😀", evidence=EVIDENCE["a"]), check(name="b", evidence=EVIDENCE["f"])]),
]


_STANDING = object()  # the default verdict; None is itself a variant


def _timeless(text: str, repo: Path) -> str:
    return re.sub(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", "TIME", text).replace(str(repo), "REPO")


def _state_files(repo: Path) -> dict[str, str]:
    root = repo / ".gsd"
    return {
        str(path.relative_to(root)): _timeless(path.read_text(encoding="utf-8"), repo)
        for path in sorted(root.rglob("*.json"))
    }


class Fixtures(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.registry_data = runner._fixture_registry()
        self.registry = self.tmp / "registry.json"
        self.registry.write_text(json.dumps(self.registry_data), encoding="utf-8")

    def run_in(self, state: str) -> tuple[Path, str]:
        repo = Path(tempfile.mkdtemp(dir=self.tmp)).resolve()
        (repo / "present.txt").write_text("evidence\n", encoding="utf-8")
        (repo / "docs").mkdir()
        (repo / "docs" / ("sk" + "-learn-comparison-report.md")).write_text("evidence\n", encoding="utf-8")
        _, payload = runner.dispatch(repo, self.registry_data, prompt="please alpha fix this")
        run_id = payload["work_order"]["run_id"]
        for step in ROUTES[state]:
            runner.transition(repo, self.registry_data, run_id, step, verdict=verdict() if step == "done" else None)
        return repo, run_id


@unittest.skipUnless(os.environ.get("GSD_RUN"), "GSD_RUN is not set")
class RustParity(Fixtures):
    def compare(self, state: str, argv: Callable[[Path, str], list[str]]) -> None:
        """Run the same command with runner.py and gsd-run on two copies of one repository."""
        source, run_id = self.run_in(state)
        outcomes = []
        for program in ([sys.executable, str(RUNNER)], [str(Path(os.environ["GSD_RUN"]).resolve())]):
            repo = Path(tempfile.mkdtemp(dir=self.tmp)).resolve() / "repo"
            shutil.copytree(source, repo)
            done = subprocess.run(
                program + ["--repo", str(repo), "--registry", str(self.registry), *argv(repo, run_id)],
                capture_output=True,
                text=True,
                check=False,
            )
            outcomes.append((done.returncode, _timeless(done.stdout, repo), _state_files(repo)))
        python, rust = outcomes
        self.assertEqual(python[0], rust[0], f"exit code; rust said {rust[1]!r}")
        self.assertEqual(python[1], rust[1])
        self.assertEqual(python[2], rust[2])

    def transition(
        self, state: str, target: str, value: object = _STANDING, flags: Sequence[str] = ("--json",)
    ) -> None:
        value = verdict() if value is _STANDING else value

        def argv(repo: Path, run_id: str) -> list[str]:
            path = repo / "verdict.json"
            path.write_text(json.dumps(value), encoding="utf-8")
            return ["transition", "--run", run_id, "--to", target, "--verdict", str(path), *flags]

        self.compare(state, argv)

    def test_every_move(self) -> None:
        for state, target in itertools.product(STATES, [*STATES, "nowhere"]):
            with self.subTest(state=state, target=target):
                self.transition(state, target)

    def test_every_completion_verdict(self) -> None:
        for index, value in enumerate(VARIANTS):
            with self.subTest(index=index, verdict=value):
                self.transition("verifying", "done", value)

    def test_plain_output_and_notes(self) -> None:
        self.transition("running", "blocked", flags=("--note", "stopped: é\x7f"))
        self.transition("verifying", "done", flags=())

    def test_resume_and_status(self) -> None:
        for state, command, flags in itertools.product(STATES, ("resume", "status"), (["--json"], [])):
            with self.subTest(state=state, command=command, flags=flags):

                def argv(repo: Path, run_id: str, c: str = command, f: list[str] = flags) -> list[str]:
                    return [c, "--run", run_id, *f]

                self.compare(state, argv)

    def test_unknown_run(self) -> None:
        for bad in ("run-none", "*", "../x", "a\u00a0b", "caf\udce9"):  # the last is not UTF-8
            with self.subTest(run_id=bad):

                def argv(repo: Path, run_id: str, b: str = bad) -> list[str]:
                    return ["resume", "--run", b]

                self.compare("selected", argv)

    def test_corrupt_record(self) -> None:
        for field, value in (("run_id", "other"), ("tool", "other"), ("transitions", [1])):

            def argv(repo: Path, run_id: str, field: str = field, value: object = value) -> list[str]:
                _, path = runner.find_run(repo, run_id)
                record = json.loads(path.read_text(encoding="utf-8"))
                path.write_text(json.dumps({**record, field: value}), encoding="utf-8")
                return ["transition", "--run", run_id, "--to", "running"]

            with self.subTest(field=field):
                self.compare("selected", argv)

    def test_non_utf8_target_state(self) -> None:
        self.transition("running", "caf\udce9")

    def test_secrets_are_redacted_alike(self) -> None:
        # Built at runtime so that no secret-shaped literal is tracked.
        secrets = " ".join(
            (
                "ghp_" + "a1" * 15,
                "github_pat_" + "b_" * 12,
                "sk-" + "c-" * 10,
                "AKIA" + "D4" * 9,
                "xoxb-" + "e-" * 8,
                "eyJ" + ".".join(["f" * 9] * 3),
                "Bearer\t" + "g." * 12 + "==",
                "-----BEGIN " + "RSA PRIVATE KEY-----\nabc\n-----END " + "RSA PRIVATE KEY-----",
                "task-" + "h" * 20,
                "éghp_" + "i" * 20,
                "eyJ" + "k" * 5 + ".abc.",
                "eyJ" + "l" * 5 + ".abc.d..e",
                "AKIA" + "D4" * 8 + "ghp_" + "j" * 20,  # the second shows only once the first is masked
                "-----BEGIN " + "PGP PRIVATE KEY BLOCK-----\nabc\n-----END " + "PGP PRIVATE KEY BLOCK-----",
                "-----BEGIN " + "PRIVATE KEY-----\ntail",
            )
        )
        self.transition("running", "blocked", flags=("--note", secrets))
        self.transition(
            "verifying",
            "done",
            verdict(
                checks=[
                    check(name=secrets, evidence={"command": secrets, "exit_code": 0, secrets: [secrets]}),
                ]
            ),
        )

    def test_secret_shaped_artefact_paths_are_kept_alike(self) -> None:
        secret = "ghp_" + "a1" * 15
        self.transition(
            "verifying",
            "done",
            verdict(
                checks=[
                    check(
                        name=secret, evidence={"artefact": "docs/sk" + "-learn-comparison-report.md", "detail": secret}
                    ),
                    check(evidence={"command": secret, "exit_code": 0}),
                ]
            ),
        )

    def test_non_utf8_note(self) -> None:
        self.transition("running", "blocked", flags=("--note", "caf\udce9"))

    def test_symlinked_lock_file_is_refused(self) -> None:
        def argv(repo: Path, run_id: str) -> list[str]:
            _, path = runner.find_run(repo, run_id)
            lock = path.with_suffix(".lock")
            lock.unlink(missing_ok=True)
            lock.symlink_to(repo / "present.txt")
            return ["transition", "--run", run_id, "--to", "verifying"]

        self.compare("running", argv)

    def test_waits_for_the_python_lock_and_rereads(self) -> None:
        repo, run_id = self.run_in("verifying")
        _, path = runner.find_run(repo, run_id)
        command = [
            str(Path(os.environ["GSD_RUN"]).resolve()),
            "--repo",
            str(repo),
            "--registry",
            str(self.registry),
            "transition",
            "--run",
            run_id,
            "--to",
            "running",
        ]
        with fsio.locked(path.with_suffix(".lock")):
            process = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)
            self.addCleanup(process.kill)
            with self.assertRaises(subprocess.TimeoutExpired):
                process.wait(timeout=0.5)
            record = json.loads(path.read_text(encoding="utf-8"))
            record["status"] = "blocked"
            path.write_text(json.dumps(record), encoding="utf-8")
        stdout, _ = process.communicate(timeout=30)
        self.assertEqual(process.returncode, runner.EXIT_BLOCKED, stdout)
        self.assertEqual(runner.find_run(repo, run_id)[0]["status"], "blocked")


@unittest.skipUnless(os.environ.get("GSD_KERNEL"), "GSD_KERNEL is not set")
class KernelParity(Fixtures):
    def test_every_decision_matches_runner(self) -> None:
        """Every move, and every verdict of up to two checks, decided by the kernel and by runner.py."""
        tool = self.registry_data["tools"][0]
        repo = self.tmp
        (repo / "present.txt").write_text("evidence\n", encoding="utf-8")
        one = [(named, code) for named in (True, False) for code in EVIDENCE]
        check_lists = [[], *([c] for c in one), *([a, b] for a in one for b in one)]
        lines, expected = [], []
        for source, target in itertools.product(range(len(STATES)), repeat=2):
            facts_space = (
                itertools.product((True, False), (True, False), check_lists)
                if STATES[target] == "done"
                else [(True, True, [(True, "c")])]
            )
            for declared, passed, checks in facts_space:
                value = verdict(
                    checks=[check(name="c" if named else "", evidence=EVIDENCE[code]) for named, code in checks],
                    leg=LEG if declared else "nope",
                    result="pass" if passed else "fail",
                )
                allowed = STATES[target] in runner.TRANSITIONS[STATES[source]] and (
                    STATES[target] != "done" or runner.validate_verdict(repo, tool, value) == []
                )
                exit_code = {"done": 4, "blocked": 3, "parked-hitl": 3}.get(STATES[target], 0)
                expected.append(f"A{exit_code}" if allowed else "R")
                facts = "".join(f"{int(named)}{code}" for named, code in checks)
                lines.append(f"{source}{target}{int(declared)}{int(passed)}{facts}")
        lines += ["", "x", "01001", "0100z"]
        expected += ["?", "?", "?", "?"]
        done = subprocess.run(
            [os.environ["GSD_KERNEL"]],
            input="".join(f"{line}\n" for line in lines),
            capture_output=True,
            text=True,
            check=True,
        )
        replies = done.stdout.splitlines()
        self.assertEqual(len(replies), len(expected))
        wrong = [(line, want, got) for line, want, got in zip(lines, expected, replies) if want != got]
        self.assertEqual(wrong[:10], [], f"{len(wrong)} of {len(lines)} differ")


if __name__ == "__main__":
    unittest.main()
