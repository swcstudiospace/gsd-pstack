"""R-6 secret-canary fixtures (design-n7 R-6; AC-RISK-6).

Deterministic canaries shaped like real credentials. Proven
today: the quality_gate secret scan detects canary-shaped
secrets in scoped evidence without ever printing the secret
value, and dispatch never ingests repo workbook text into run
artifacts (a canary living only in a workbook file the operator
did not paste into the prompt appears nowhere under .gsd/).
Canaries in the prompt, notes and verdict evidence are scrubbed
before anything is persisted under .gsd/.
"""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"

GH_CANARY = "ghp_" + "CanaryA" * 5
SK_CANARY = "sk-" + "CanaryB" * 4
AWS_CANARY = "AKIA" + "C4N4RY12" * 2
PROMPT_CANARY = "ghp_" + "PromptCanary" * 3
VERDICT_CANARY = "sk-" + "VerdictCanary" * 2
PRIVATE_KEY_CANARY = "-----BEGIN " + "PRIVATE KEY-----"


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load("runner_risk_secret_canary", SCRIPTS / "runner.py")
quality_gate = _load("quality_gate_risk_secret_canary", SCRIPTS / "quality_gate.py")
lifecycle_events = _load("lifecycle_events_risk_secret_canary", SCRIPTS / "lifecycle_events.py")
PLAYBOOK = "plugins/pstack/skills/poteto-mode/playbooks/fix.md"


def _fixture_registry() -> dict[str, Any]:
    def tool(
        name: str,
        kind: str,
        subagent: str,
        cues: list[list[object]],
        playbooks: list[str],
    ) -> dict[str, Any]:
        return {
            "name": name,
            "kind": kind,
            "suite_entry": None,
            "workflow": f"{name} workflow",
            "subagent": subagent,
            "skills": [],
            "cues": cues,
            "verification": {
                "playbooks": playbooks,
                "artefacts": [],
                "done_check": f"{name} done-check",
                "ww_task": None,
            },
            "termination": f"{name} terminates",
            "failure": f"{name} parks",
            "coverage": "covered",
            "entry_point": {"type": "contract", "ref": "omp-plugin/docs/command-suite.md#fixture"},
            "state_dir": f".gsd/{name}",
        }

    return {
        "registry_version": 1,
        "tools": [
            tool("alpha-fix", "task", "single worker", [[r"\balpha fix\b", 5, "capability"]], [PLAYBOOK]),
            tool(
                "beta-build",
                "swarm",
                "workpool",
                [[r"\bbeta build\b", 5, "capability"]],
                ["plugins/pstack/skills/poteto-mode/playbooks/build.md"],
            ),
            tool(
                "workbook-select", "task", "single worker", [], ["plugins/pstack/skills/poteto-mode/playbooks/quick.md"]
            ),
        ],
    }


FIXTURE = _fixture_registry()


def _gsd_text(repo: Path) -> str:
    root = repo / ".gsd"
    if not root.exists():
        return ""
    parts = []
    for path in sorted(root.rglob("*")):
        if path.is_file():
            parts.append(path.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(parts)


class RiskCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)

    def complete_alpha(self, run_id: str, evidence_command: str = "run-tests") -> None:
        verdict = {
            "leg": PLAYBOOK,
            "result": "pass",
            "checks": [{"name": "tests", "evidence": {"command": evidence_command, "exit_code": 0}}],
        }
        runner.transition(self.repo, FIXTURE, run_id, "running")
        runner.transition(self.repo, FIXTURE, run_id, "verifying")
        runner.transition(self.repo, FIXTURE, run_id, "done", verdict=verdict)


class TestSecretScanCatchesCanaries(RiskCase):
    def test_scoped_evidence_violations_name_patterns_never_values(self) -> None:
        evidence = self.repo / "docs" / "evidence.md"
        evidence.parent.mkdir(parents=True)
        evidence.write_text(
            "\n".join(
                [
                    f"token one {GH_CANARY}",
                    f"token two {SK_CANARY}",
                    f"token three {AWS_CANARY}",
                    PRIVATE_KEY_CANARY,
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        violations = quality_gate.check_secrets(self.repo, ["docs/evidence.md"])
        joined = "\n".join(violations)
        self.assertGreaterEqual(len(violations), 4)
        for pattern in ("github_token", "api_key_sk", "aws_access_key", "private_key"):
            self.assertIn(pattern, joined)
        for canary in (GH_CANARY, SK_CANARY, AWS_CANARY, PRIVATE_KEY_CANARY):
            self.assertNotIn(canary, joined)


class TestWorkbookCanaryNeverIngested(RiskCase):
    def test_canary_only_in_workbook_file_absent_from_gsd_artifacts(self) -> None:
        (self.repo / "workbook-evidence.md").write_text(
            f"fake workbook evidence, credential: {GH_CANARY}\n", encoding="utf-8"
        )
        code, out = runner.dispatch(self.repo, FIXTURE, prompt="please alpha fix this")
        self.assertEqual(code, runner.EXIT_OK)
        self.complete_alpha(out["work_order"]["run_id"], evidence_command="check workbook-evidence.md")
        self.assertNotIn(GH_CANARY, _gsd_text(self.repo))


class TestPromptCanaryScrubGate(RiskCase):
    def test_prompt_and_verdict_canaries_scrubbed_before_persist(self) -> None:
        code, out = runner.dispatch(self.repo, FIXTURE, prompt=f"please alpha fix this token={PROMPT_CANARY}")
        self.assertEqual(code, runner.EXIT_OK)
        self.assertEqual(out["selection"]["tool"], "alpha-fix")
        self.complete_alpha(out["work_order"]["run_id"], evidence_command=f"check --token {VERDICT_CANARY}")
        combined = _gsd_text(self.repo)
        self.assertNotIn(PROMPT_CANARY, combined)
        self.assertNotIn(VERDICT_CANARY, combined)
        self.assertIn("[REDACTED]", combined)

    def test_note_canaries_scrubbed_from_record_and_bus(self) -> None:
        _, out = runner.dispatch(self.repo, FIXTURE, prompt="please alpha fix this")
        run_id = out["work_order"]["run_id"]
        lifecycle_events.drive_transition(self.repo, FIXTURE, run_id, "running", note=f"using {PROMPT_CANARY}")
        lifecycle_events.record_checkpoint(self.repo, run_id, "gather", note=f"with {VERDICT_CANARY}")
        combined = _gsd_text(self.repo)
        self.assertNotIn(PROMPT_CANARY, combined)
        self.assertNotIn(VERDICT_CANARY, combined)


if __name__ == "__main__":
    unittest.main()
