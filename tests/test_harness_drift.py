"""Stdlib unittest suite for omp-plugin/scripts/harness_drift.py.

Import by path via importlib; CLI exercised via subprocess. All fixtures
live in TemporaryDirectory; no network, no writes outside temp dirs.
Run: python3 -m unittest discover -s tests
"""

import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "harness_drift.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("harness_drift_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


harness_drift = _load()


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class HarnessDriftCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.source = self.base / "source"
        self.mirror = self.base / "mirror"

    def write(self, side: str, rel: str, text: str) -> Path:
        root = self.source if side == "source" else self.mirror
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_both(self, rel: str, text: str) -> None:
        self.write("source", rel, text)
        self.write("mirror", rel, text)

    def diff(self) -> dict[str, Any]:
        diff: dict[str, Any] = harness_drift.build_diff(self.source, self.mirror)
        return diff

    def run_cli(self, *extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *extra],
            capture_output=True,
            text=True,
            check=False,
        )


class TestChanged(HarnessDriftCase):
    def test_one_line_drift_reports_exactly_that_path_with_hashes(self) -> None:
        self.write("source", "skills/alpha/SKILL.md", "alpha\nsecond line\n")
        self.write("mirror", "skills/alpha/SKILL.md", "alpha\nDIFFERENT line\n")
        self.write_both("skills/beta/SKILL.md", "beta\n")
        self.write_both("agents/helper.md", "helper\n")

        diff = self.diff()

        self.assertEqual(
            diff["changed"],
            [
                {
                    "path": "skills/alpha/SKILL.md",
                    "source_sha256": sha("alpha\nsecond line\n"),
                    "mirror_sha256": sha("alpha\nDIFFERENT line\n"),
                }
            ],
        )
        self.assertEqual(diff["only_in_source"], [])
        self.assertEqual(diff["only_in_mirror"], [])
        self.assertEqual(diff["counts"]["unchanged"], 2)

    def test_agent_file_drift_reported(self) -> None:
        self.write_both("agents/helper.md", "same\n")
        self.write("source", "agents/poteto-agent.md", "v1\n")
        self.write("mirror", "agents/poteto-agent.md", "v2\n")

        diff = self.diff()

        self.assertEqual(
            [entry["path"] for entry in diff["changed"]],
            ["agents/poteto-agent.md"],
        )


class TestOnlyIn(HarnessDriftCase):
    def test_only_in_source_and_only_in_mirror(self) -> None:
        self.write("source", "skills/source-only/SKILL.md", "only here\n")
        self.write("mirror", "skills/mirror-only/SKILL.md", "only there\n")
        self.write("source", "agents/source-agent.md", "src\n")
        self.write("mirror", "agents/mirror-agent.md", "mir\n")
        self.write_both("skills/shared/SKILL.md", "shared\n")

        diff = self.diff()

        self.assertEqual(
            diff["only_in_source"],
            ["agents/source-agent.md", "skills/source-only/SKILL.md"],
        )
        self.assertEqual(
            diff["only_in_mirror"],
            ["agents/mirror-agent.md", "skills/mirror-only/SKILL.md"],
        )
        self.assertEqual(diff["changed"], [])
        self.assertEqual(
            diff["counts"],
            {
                "source": 3,
                "mirror": 3,
                "only_in_source": 2,
                "only_in_mirror": 2,
                "changed": 0,
                "unchanged": 1,
            },
        )


class TestInventoryScope(HarnessDriftCase):
    def test_non_skill_files_under_skills_are_ignored(self) -> None:
        self.write_both("skills/alpha/SKILL.md", "alpha\n")
        self.write("source", "skills/alpha/notes.md", "source only notes\n")
        self.write("mirror", "skills/alpha/scripts/run.py", "print('x')\n")
        self.write("source", "README.md", "not inventoried\n")

        diff = self.diff()

        self.assertEqual(diff["only_in_source"], [])
        self.assertEqual(diff["only_in_mirror"], [])
        self.assertEqual(diff["changed"], [])
        self.assertEqual(diff["counts"]["source"], 1)
        self.assertEqual(diff["counts"]["mirror"], 1)

    def test_nested_skill_and_agent_paths(self) -> None:
        self.write("source", "skills/deep/nested/SKILL.md", "deep\n")
        self.write("mirror", "skills/deep/nested/SKILL.md", "deep drifted\n")
        self.write_both("agents/sub/dir/agent.md", "nested agent\n")

        diff = self.diff()

        self.assertEqual(
            [entry["path"] for entry in diff["changed"]],
            ["skills/deep/nested/SKILL.md"],
        )
        self.assertEqual(diff["counts"]["unchanged"], 1)

    def test_bare_skills_root_normalises_to_skills_prefix(self) -> None:
        self.write_both("skills/alpha/SKILL.md", "alpha\n")
        self.write("mirror", "skills/alpha/SKILL.md", "alpha drifted\n")

        diff = harness_drift.build_diff(self.source / "skills", self.mirror / "skills")

        self.assertEqual(
            [entry["path"] for entry in diff["changed"]],
            ["skills/alpha/SKILL.md"],
        )

    def test_missing_roots_inventory_as_empty(self) -> None:
        diff = harness_drift.build_diff(self.base / "nope", self.base / "gone")

        self.assertEqual(diff["only_in_source"], [])
        self.assertEqual(diff["only_in_mirror"], [])
        self.assertEqual(diff["changed"], [])
        self.assertEqual(diff["counts"]["source"], 0)
        self.assertEqual(diff["counts"]["mirror"], 0)


class TestDeterminismAndCli(HarnessDriftCase):
    def test_identical_trees_empty_diff_and_stable(self) -> None:
        self.write_both("skills/alpha/SKILL.md", "alpha\n")
        self.write_both("agents/helper.md", "helper\n")

        first = self.diff()
        second = self.diff()

        self.assertEqual(first, second)
        self.assertEqual(first["changed"], [])
        self.assertEqual(first["counts"]["unchanged"], 2)

    def test_cli_exits_zero_despite_drift_and_output_is_sorted_json(self) -> None:
        self.write("source", "skills/alpha/SKILL.md", "alpha\n")
        self.write("mirror", "skills/alpha/SKILL.md", "alpha drifted\n")
        self.write("source", "skills/zeta/SKILL.md", "zeta\n")
        self.write("source", "agents/aaa.md", "aaa\n")

        proc = self.run_cli(
            "--source-root",
            str(self.source),
            "--mirror-root",
            str(self.mirror),
            "--json",
        )
        proc_again = self.run_cli(
            "--source-root",
            str(self.source),
            "--mirror-root",
            str(self.mirror),
            "--json",
        )

        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, proc_again.stdout)
        parsed = json.loads(proc.stdout)
        self.assertEqual(set(parsed), {"only_in_source", "only_in_mirror", "changed", "counts"})
        self.assertEqual(parsed["only_in_source"], sorted(parsed["only_in_source"]))
        self.assertEqual(
            parsed["only_in_source"],
            ["agents/aaa.md", "skills/zeta/SKILL.md"],
        )
        self.assertEqual(
            [entry["path"] for entry in parsed["changed"]],
            ["skills/alpha/SKILL.md"],
        )

    def test_self_test_passes(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotIn("FAIL ", proc.stdout)


if __name__ == "__main__":
    unittest.main()
