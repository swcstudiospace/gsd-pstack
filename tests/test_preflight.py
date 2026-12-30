"""Preflight gate (v19 phase 79): fail-closed read-only workspace checks."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Mapping
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "omp-plugin" / "scripts" / "preflight.py"
spec = importlib.util.spec_from_file_location("preflight_ut", SCRIPT)
assert spec is not None and spec.loader is not None
pf = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = pf
spec.loader.exec_module(pf)

LAW = "NO FIXES WITHOUT ROOT CAUSE INVESTIGATION FIRST"


def write_valid(root: Path) -> Path:
    reg = root / "omp-plugin" / "registry"
    reg.mkdir(parents=True, exist_ok=True)
    (reg / "tools.json").write_text(json.dumps({"registry_version": 1, "tools": [{"name": "alpha"}]}), encoding="utf-8")
    (reg / "superpowers.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "enabled": True,
                "pack": "superpowers",
                "precedence": ["p"],
                "excluded": {},
                "skills": {"tdd": {"audience": "worker", "iron_law": LAW, "directives": ["d1"]}},
                "always": [],
                "attach": {},
                "flow": [{"step": "s", "tool": "alpha", "skills": ["tdd"]}],
            }
        ),
        encoding="utf-8",
    )
    skill_dir = root / "superpowers" / "skills" / "tdd"
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: tdd\ndescription: Use when tdd\n---\n" + LAW + "\n", encoding="utf-8"
    )
    playbooks = root / "plugins" / "pstack" / "skills" / "poteto-mode" / "playbooks"
    playbooks.mkdir(parents=True, exist_ok=True)
    (playbooks / "demo.md").write_text("# Demo workbook\n\n1. step\n", encoding="utf-8")
    manifest = {
        "schema_version": 1,
        "max_depth": 2,
        "entries": [
            {
                "id": "alpha",
                "subcommand": "alpha",
                "invocation_point": "post-plan",
                "purpose": "demo entry",
                "precedence": 10,
                "skills": ["superpowers:tdd"],
                "workbook": "plugins/pstack/skills/poteto-mode/playbooks/demo.md",
                "expected_output": ["name", "iron_law"],
                "failure_policy": "fail_run",
                "verification_participating": False,
                "requires": [],
                "chain": [],
            }
        ],
    }
    (reg / "skill-chains.json").write_text(json.dumps(manifest), encoding="utf-8")
    planning = root / ".planning"
    planning.mkdir(parents=True, exist_ok=True)
    (planning / "ROADMAP.md").write_text("## Milestone v19\n\n- [x] Phase 79: preflight\n", encoding="utf-8")
    (planning / "STATE.md").write_text("# STATE - preflight\n", encoding="utf-8")
    return root


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        write_valid(self.root)

    def check(self, **kw: object) -> tuple[int, dict[str, Any]]:
        kw.setdefault("skip_gh", True)
        kw.setdefault("env", {})
        result: tuple[int, dict[str, Any]] = pf.check_root(self.root, **kw)
        return result

    def check_by_id(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return {c["id"]: c for c in payload["checks"]}


class OkTests(Base):
    def test_valid_fixture_passes_every_check(self) -> None:
        code, payload = self.check()
        self.assertEqual(code, pf.EXIT_OK, payload)
        self.assertTrue(payload["ok"])
        self.assertEqual(
            [c["id"] for c in payload["checks"]], ["roadmap", "state", "registry", "credentials", "pr_path", "worktree"]
        )
        self.assertTrue(all(c["ok"] for c in payload["checks"]))
        self.assertEqual(payload["findings"], [])

    def test_real_repo_passes(self) -> None:
        code, payload = pf.check_root(REPO, skip_gh=True)
        self.assertEqual(code, pf.EXIT_OK, payload)
        self.assertTrue(self.check_by_id(payload)["registry"]["ok"])

    def test_roadmap_heading_form_is_accepted(self) -> None:
        (self.root / ".planning" / "ROADMAP.md").write_text(
            "## Milestone v19\n\n### Phase 80: bridge views\n", encoding="utf-8"
        )
        self.assertEqual(self.check()[0], pf.EXIT_OK)

    def test_parse_roadmap_phases_sorted(self) -> None:
        text = "- [x] Phase 5: a\n### Phase 2: b\n- [ ] Phase 5: c\n"
        self.assertEqual(pf.parse_roadmap_phases(text), [2, 5])


class RoadmapStateTests(Base):
    def test_missing_and_empty_and_unparseable_roadmap(self) -> None:
        road = self.root / ".planning" / "ROADMAP.md"
        road.write_text("", encoding="utf-8")
        code, payload = self.check()
        self.assertEqual(code, pf.EXIT_FINDINGS)
        self.assertFalse(self.check_by_id(payload)["roadmap"]["ok"])
        road.write_text("# Just a title\n", encoding="utf-8")
        code, payload = self.check()
        self.assertTrue(any("no phase entries" in f for f in payload["findings"]), payload)
        road.unlink()
        code, payload = self.check()
        self.assertTrue(any(f.startswith("roadmap: ") and "missing" in f for f in payload["findings"]), payload)
        self.assertIn("remedy", self.check_by_id(payload)["roadmap"])

    def test_missing_and_headingless_state(self) -> None:
        state = self.root / ".planning" / "STATE.md"
        state.write_text("no heading here\n", encoding="utf-8")
        code, payload = self.check()
        self.assertFalse(self.check_by_id(payload)["state"]["ok"])
        state.write_text("", encoding="utf-8")
        code, payload = self.check()
        self.assertFalse(self.check_by_id(payload)["state"]["ok"])
        state.unlink()
        code, payload = self.check()
        self.assertTrue(any(f.startswith("state: ") for f in payload["findings"]), payload)


class RegistryTests(Base):
    def test_dangling_skill_ref_is_a_registry_finding(self) -> None:
        path = self.root / "omp-plugin" / "registry" / "skill-chains.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["entries"][0]["skills"] = ["superpowers:nope"]
        path.write_text(json.dumps(data), encoding="utf-8")
        code, payload = self.check()
        self.assertEqual(code, pf.EXIT_FINDINGS)
        registry = self.check_by_id(payload)["registry"]
        self.assertFalse(registry["ok"])
        self.assertIn("nope", registry["detail"])

    def test_missing_and_malformed_manifests(self) -> None:
        path = self.root / "omp-plugin" / "registry" / "skill-chains.json"
        path.write_text("{not json", encoding="utf-8")
        self.assertFalse(self.check_by_id(self.check()[1])["registry"]["ok"])
        path.unlink()
        detail = self.check_by_id(self.check()[1])["registry"]["detail"]
        self.assertIn("missing", detail)

    def test_tools_registry_errors(self) -> None:
        tools = self.root / "omp-plugin" / "registry" / "tools.json"
        tools.write_text(json.dumps({"registry_version": 1, "tools": []}), encoding="utf-8")
        code, payload = self.check()
        self.assertIn("tools list", self.check_by_id(payload)["registry"]["detail"])
        tools.write_text("{bad", encoding="utf-8")
        self.assertFalse(self.check_by_id(self.check()[1])["registry"]["ok"])


class CredentialsTests(Base):
    def test_missing_names_are_reported(self) -> None:
        code, payload = self.check(require_env=["MISSING_TOKEN"], env={})
        self.assertEqual(code, pf.EXIT_FINDINGS)
        self.assertTrue(any("MISSING_TOKEN" in f for f in payload["findings"]), payload)

    def test_present_names_ok_and_values_never_printed(self) -> None:
        canary = "canary-value-12345"
        code, payload = self.check(require_env=["TOKEN"], env={"TOKEN": canary})
        self.assertEqual(code, pf.EXIT_OK)
        self.assertNotIn(canary, json.dumps(payload))
        code, payload = self.check(require_env=["TOKEN"], env={"TOKEN": "   "})
        self.assertEqual(code, pf.EXIT_FINDINGS)

    def test_invalid_env_name_is_usage_error(self) -> None:
        with self.assertRaises(pf.PreflightError):
            self.check(require_env=["bad-name"])
        with self.assertRaises(pf.PreflightError):
            self.check(require_env=["ok", "1BAD"])


class PrPathTests(Base):
    def test_gh_lookup_paths(self) -> None:
        code, payload = self.check(skip_gh=False, gh_bin="/nonexistent/gh")
        self.assertEqual(code, pf.EXIT_FINDINGS)
        self.assertFalse(self.check_by_id(payload)["pr_path"]["ok"])
        code, payload = self.check(skip_gh=False, gh_bin=sys.executable)
        self.assertEqual(code, pf.EXIT_OK, payload)
        code, payload = self.check(skip_gh=True)
        self.assertTrue(self.check_by_id(payload)["pr_path"]["ok"])
        self.assertIn("skipped", self.check_by_id(payload)["pr_path"]["detail"])


class WorktreeTests(Base):
    def test_require_clean_checks_git_status(self) -> None:
        code, payload = self.check(require_clean=False)
        self.assertTrue(self.check_by_id(payload)["worktree"]["ok"])
        code, payload = self.check(require_clean=True, git_runner=lambda root: ("", None))
        self.assertTrue(self.check_by_id(payload)["worktree"]["ok"])
        code, payload = self.check(require_clean=True, git_runner=lambda root: (" M app.py\n", None))
        self.assertEqual(code, pf.EXIT_FINDINGS)
        self.assertTrue(any("app.py" in f for f in payload["findings"]), payload)
        code, payload = self.check(require_clean=True, git_runner=lambda root: (None, "git unavailable: boom"))
        self.assertEqual(code, pf.EXIT_FINDINGS)
        self.assertIn("git unavailable", self.check_by_id(payload)["worktree"]["detail"])


class CliTests(Base):
    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False)

    def test_cli_exit_codes(self) -> None:
        proc = self.run_cli("check", "--root", str(self.root), "--skip-gh")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(json.loads(proc.stdout)["ok"])
        (self.root / ".planning" / "ROADMAP.md").unlink()
        proc = self.run_cli("check", "--root", str(self.root), "--skip-gh")
        self.assertEqual(proc.returncode, 1)
        self.assertFalse(json.loads(proc.stdout)["ok"])
        proc = self.run_cli("check", "--root", str(self.root), "--skip-gh", "--require-env", "bad-name")
        self.assertEqual(proc.returncode, 2)
        proc = self.run_cli("check", "--root", str(self.root / "nope"), "--skip-gh")
        self.assertEqual(proc.returncode, 2)

    def test_self_test_cli(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("ok", proc.stdout)


if __name__ == "__main__":
    unittest.main()
