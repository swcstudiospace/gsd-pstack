"""Stdlib unittest suite for omp-plugin/scripts/planning_health.py.

Import by path via importlib. All fixtures live in TemporaryDirectory;
no network, no writes outside temp dirs.
Run: python3 -m unittest tests.test_planning_health
  or: python3 -m unittest discover -s tests -p 'test_planning_health.py'
"""

import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Iterator, Mapping
from types import ModuleType
from typing import Any
from unittest import mock
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "planning_health.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("planning_health_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


planning_health = _load()

CLEAN_ROADMAP = "# Roadmap\n\n- [x] Phase 1: Alpha\n- [ ] Phase 2: Beta\n"
CLEAN_STATE = "# State\n\n- `.planning/phases/01-alpha/`\n- `.planning/ROADMAP.md`\n"


class PlanningHealthCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_clean_tree(self) -> None:
        self.write(".planning/ROADMAP.md", CLEAN_ROADMAP)
        self.write(".planning/STATE.md", CLEAN_STATE)
        self.write(".planning/phases/01-alpha/01-01-PLAN.md", "plan\n")
        self.write(".planning/phases/01-alpha/CONTEXT.md", "ctx\n")
        self.write(".planning/phases/02-beta/02-01-PLAN.md", "plan\n")

    def check(self) -> dict[str, Any]:
        result: dict[str, Any] = planning_health.check_repo(self.root)
        return result

    def codes(self, result: Mapping[str, Any]) -> list[str]:
        return [issue["code"] for issue in result["issues"]]

    def assertPathsExist(self, result: Mapping[str, Any]) -> None:
        # Every reported path is repo-relative and must resolve on disk.
        for issue in result["issues"]:
            self.assertTrue(
                (self.root / issue["path"]).exists(),
                f"reported path does not exist: {issue}",
            )
            self.assertIn(issue["code"], planning_health.CODES)


class TestCleanTree(PlanningHealthCase):
    def test_clean_tree_has_no_issues(self) -> None:
        self.write_clean_tree()
        result = self.check()
        self.assertEqual(result["issues"], [])
        self.assertEqual(
            result["summary"],
            {"phase_dirs": 2, "roadmap_phases": 2, "dangling_refs": 0},
        )
        self.assertTrue(result["root"].endswith(".planning"))

    def test_heading_style_roadmap_also_clean(self) -> None:
        self.write(".planning/ROADMAP.md", "# R\n\n### Phase 1: Alpha\n\n### Phase 2: Beta\n")
        self.write(".planning/STATE.md", "# State\n")
        self.write(".planning/phases/01-alpha/01-01-PLAN.md", "plan\n")
        self.write(".planning/phases/02-beta/02-01-PLAN.md", "plan\n")
        result = self.check()
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["summary"]["roadmap_phases"], 2)

    def test_result_is_deterministic(self) -> None:
        self.write_clean_tree()
        self.assertEqual(self.check(), self.check())


class TestRoadmapPhaseWithoutDir(PlanningHealthCase):
    def test_missing_dir_for_roadmap_phase(self) -> None:
        self.write(".planning/ROADMAP.md", CLEAN_ROADMAP)
        self.write(".planning/STATE.md", CLEAN_STATE)
        self.write(".planning/phases/01-alpha/01-01-PLAN.md", "plan\n")
        result = self.check()
        self.assertEqual(self.codes(result), ["roadmap_phase_without_dir"])
        self.assertEqual(result["issues"][0]["path"], ".planning/ROADMAP.md")
        self.assertIn("phase 2", result["issues"][0]["detail"].lower())
        self.assertPathsExist(result)


class TestPhaseDirWithoutRoadmapEntry(PlanningHealthCase):
    def test_extra_phase_dir(self) -> None:
        self.write(".planning/ROADMAP.md", "# Roadmap\n\n- [x] Phase 1: Alpha\n")
        self.write(".planning/STATE.md", "# State\n")
        self.write(".planning/phases/01-alpha/01-01-PLAN.md", "plan\n")
        self.write(".planning/phases/02-beta/02-01-PLAN.md", "plan\n")
        result = self.check()
        self.assertEqual(self.codes(result), ["phase_dir_without_roadmap_entry"])
        self.assertEqual(
            result["issues"][0]["path"], ".planning/phases/02-beta"
        )
        self.assertPathsExist(result)


class TestMissingStateRef(PlanningHealthCase):
    def test_dangling_state_ref(self) -> None:
        self.write_clean_tree()
        self.write(
            ".planning/STATE.md",
            "# State\n\n- `.planning/phases/99-ghost/`\n- `.planning/ROADMAP.md`\n",
        )
        result = self.check()
        self.assertEqual(self.codes(result), ["missing_state_ref"])
        self.assertEqual(result["issues"][0]["path"], ".planning/STATE.md")
        self.assertIn(".planning/phases/99-ghost", result["issues"][0]["detail"])
        self.assertEqual(result["summary"]["dangling_refs"], 1)
        self.assertPathsExist(result)

    def test_missing_state_file(self) -> None:
        self.write_clean_tree()
        (self.root / ".planning/STATE.md").unlink()
        result = self.check()
        self.assertIn("missing_state_ref", self.codes(result))
        self.assertPathsExist(result)

    def test_glob_refs_are_skipped(self) -> None:
        self.write_clean_tree()
        self.write(".planning/STATE.md", "# State\n\n- `.planning/phases/*`\n")
        result = self.check()
        self.assertEqual(result["issues"], [])

    def test_placeholder_ref_is_not_dangling(self) -> None:
        self.write_clean_tree()
        placeholder = ".planning/phases/\u003cphase\u003e/01-PLAN.md"
        self.write(
            ".planning/STATE.md",
            f"# State\n\n- `{placeholder}`\n- `.planning/ROADMAP.md`\n",
        )
        result = self.check()
        self.assertEqual(result["issues"], [])

    def test_angle_bracket_link_ref_is_not_dangling(self) -> None:
        # F-5: the trailing ``>`` of ``[x](<.planning/ROADMAP.md>)``
        # must not become part of the captured ref.
        self.write_clean_tree()
        self.write(
            ".planning/STATE.md",
            "# State\n\n- [x](<.planning/ROADMAP.md>)\n",
        )
        result = self.check()
        self.assertEqual(result["issues"], [])

    def test_line_suffixed_ref_to_existing_file_is_not_dangling(self) -> None:
        # F-6: ':12' is a line suffix, not part of the path.
        self.write_clean_tree()
        self.write(
            ".planning/STATE.md",
            "# State\n\n- `.planning/ROADMAP.md:12`\n",
        )
        result = self.check()
        self.assertEqual(result["issues"], [])
        self.assertEqual(
            planning_health.parse_state_refs(".planning/ROADMAP.md:12"),
            [".planning/ROADMAP.md"],
        )

    def test_anchored_ref_to_existing_file_is_not_dangling(self) -> None:
        # F-6: '#x' is an anchor suffix, not part of the path.
        self.write_clean_tree()
        self.write(
            ".planning/STATE.md",
            "# State\n\n- `.planning/ROADMAP.md#x`\n",
        )
        result = self.check()
        self.assertEqual(result["issues"], [])
        self.assertEqual(
            planning_health.parse_state_refs(".planning/ROADMAP.md#section"),
            [".planning/ROADMAP.md"],
        )

    def test_suffixed_ref_to_missing_file_is_dangling_with_clean_path(self) -> None:
        # F-6: suffix stripped, so the dangling detail names the
        # bare (missing) path with no ':12'/'#x' suffix.
        self.write_clean_tree()
        clean_line = ".planning/phases/99-ghost/99-PLAN.md"
        clean_anchor = ".planning/phases/98-ghost/98-PLAN.md"
        self.write(
            ".planning/STATE.md",
            f"# State\n\n- `{clean_line}:12`\n- `{clean_anchor}#x`\n",
        )
        result = self.check()
        self.assertEqual(
            self.codes(result), ["missing_state_ref", "missing_state_ref"]
        )
        self.assertEqual(result["summary"]["dangling_refs"], 2)
        details = [issue["detail"] for issue in result["issues"]]
        self.assertTrue(any(f"'{clean_line}'" in d for d in details), details)
        self.assertTrue(
            any(f"'{clean_anchor}'" in d for d in details), details
        )
        for detail in details:
            self.assertNotIn(":12", detail)
            self.assertNotIn("#x", detail)
        self.assertPathsExist(result)


class TestBarePlanningRef(PlanningHealthCase):
    # F-15: parse_state_refs strips trailing '/'/'.' so a bare
    # '.planning/' (likewise '.planning/.') ref normalises to
    # '.planning'.  Resolution must treat that as the planning
    # directory itself, not as planning/'.planning' (which does not
    # exist and falsely dangled).

    def test_bare_planning_slash_ref_is_not_dangling(self) -> None:
        self.write_clean_tree()
        self.write(
            ".planning/STATE.md",
            "# State\n\n- `.planning/`\n- `.planning//`\n"
            "- `.planning/ROADMAP.md`\n",
        )
        result = self.check()
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["summary"]["dangling_refs"], 0)
        # The captured-and-stripped slash form reaches resolution
        # as the bare '.planning' token.
        self.assertEqual(
            planning_health.parse_state_refs("- `.planning//`"),
            [".planning"],
        )

    def test_bare_planning_dot_ref_is_not_dangling(self) -> None:
        self.write_clean_tree()
        self.write(
            ".planning/STATE.md",
            "# State\n\n- `.planning/.`\n- `.planning/ROADMAP.md`\n",
        )
        result = self.check()
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["summary"]["dangling_refs"], 0)
        self.assertEqual(
            planning_health.parse_state_refs("- `.planning/.`"),
            [".planning"],
        )

    def test_missing_planning_dir_is_still_reported(self) -> None:
        # No planning directory at all: the bare-ref fix must not
        # turn a nonexistent planning dir into a clean result.
        self.root.mkdir(parents=True, exist_ok=True)
        result = self.check()
        self.assertEqual(self.codes(result), ["unparseable_roadmap"])
        self.assertIn(".planning", result["issues"][0]["detail"])
        self.assertPathsExist(result)


class TestDoubleSlashStateRef(PlanningHealthCase):
    # F-16: '.planning//ROADMAP.md' leaves remainder '/ROADMAP.md'
    # after the '.planning/' prefix; joining (planning/remainder)
    # treats that remainder as absolute and discards planning, so
    # the ref misresolved (falsely dangling when the file exists
    # under planning/, or satisfied by a file at the absolute
    # path).  Leading '/' chars are stripped before joining, so
    # the ref resolves under planning/; containment (F-8 etc.)
    # and the loop guard (F-13) still apply downstream.

    def test_double_slash_ref_resolves_under_planning(self) -> None:
        self.write_clean_tree()
        self.write(
            ".planning/STATE.md",
            "# State\n\n- `.planning//ROADMAP.md`\n"
            "- `.planning///phases/01-alpha/`\n",
        )
        self.assertEqual(
            planning_health.parse_state_refs("- `.planning//ROADMAP.md`"),
            [".planning//ROADMAP.md"],
        )
        result = self.check()
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["summary"]["dangling_refs"], 0)

    def test_double_slash_ref_does_not_escape_to_absolute_path(self) -> None:
        # The file exists only at the absolute path named by the
        # remainder (planning/ROADMAP.md itself, via its absolute
        # location), not under planning itself, so it must dangle.
        self.write_clean_tree()
        abs_roadmap = (self.root / ".planning" / "ROADMAP.md").as_posix()
        self.assertTrue(Path(abs_roadmap).exists())
        ref = f".planning/{abs_roadmap}"
        self.write(".planning/STATE.md", f"# State\n\n- `{ref}`\n")
        result = self.check()
        self.assertEqual(self.codes(result), ["missing_state_ref"])
        self.assertIn(ref, result["issues"][0]["detail"])
        self.assertEqual(result["summary"]["dangling_refs"], 1)
        self.assertPathsExist(result)


class TestOrphanArtifact(PlanningHealthCase):
    def test_loose_file_under_phases(self) -> None:
        self.write_clean_tree()
        self.write(".planning/phases/stray.md", "stray\n")
        result = self.check()
        self.assertEqual(self.codes(result), ["orphan_artifact"])
        self.assertEqual(
            result["issues"][0]["path"], ".planning/phases/stray.md"
        )
        self.assertPathsExist(result)

    def test_misnumbered_artifact_inside_phase_dir(self) -> None:
        self.write_clean_tree()
        self.write(".planning/phases/01-alpha/02-01-PLAN.md", "wrong home\n")
        result = self.check()
        self.assertEqual(self.codes(result), ["orphan_artifact"])
        self.assertEqual(
            result["issues"][0]["path"],
            ".planning/phases/01-alpha/02-01-PLAN.md",
        )
        self.assertPathsExist(result)


class TestUnparseableRoadmap(PlanningHealthCase):
    def test_roadmap_without_phase_entries(self) -> None:
        self.write(".planning/ROADMAP.md", "# Roadmap\n\nno phases here\n")
        self.write(".planning/STATE.md", "# State\n")
        self.write(".planning/phases/01-alpha/01-01-PLAN.md", "plan\n")
        result = self.check()
        # Cross-checks are suppressed: only the unparseable code fires.
        self.assertEqual(self.codes(result), ["unparseable_roadmap"])
        self.assertEqual(result["issues"][0]["path"], ".planning/ROADMAP.md")
        self.assertEqual(result["summary"]["roadmap_phases"], 0)
        self.assertPathsExist(result)

    def test_missing_roadmap(self) -> None:
        self.write(".planning/STATE.md", "# State\n")
        self.write(".planning/phases/01-alpha/01-01-PLAN.md", "plan\n")
        result = self.check()
        self.assertEqual(self.codes(result), ["unparseable_roadmap"])
        self.assertPathsExist(result)


class TestParsers(PlanningHealthCase):
    def test_parse_roadmap_phases_dedupes_heading_and_checklist(self) -> None:
        text = (
            "# R\n\n- [x] Phase 1: A\n\n### Phase 1: A\n\n"
            "### Phase 12: B\n\nPhases 12-15 are later.\n"
        )
        self.assertEqual(planning_health.parse_roadmap_phases(text), {1, 12})

    def test_parse_state_refs_sorted_unique_and_trimmed(self) -> None:
        text = (
            "See `.planning/phases/01-alpha/`, again `.planning/phases/01-alpha/` "
            "and .planning/STATE.md.\n"
        )
        self.assertEqual(
            planning_health.parse_state_refs(text),
            [".planning/STATE.md", ".planning/phases/01-alpha"],
        )

    def test_parse_state_refs_skips_angle_bracket_placeholders(self) -> None:
        placeholder = ".planning/phases/\u003cphase\u003e/01-PLAN.md"
        text = f"Plan template: `{placeholder}`; real: `.planning/ROADMAP.md`\n"
        self.assertEqual(
            planning_health.parse_state_refs(text),
            [".planning/ROADMAP.md"],
        )

    def test_parse_state_refs_strips_angle_dest_and_trailing_punct(self) -> None:
        # F-5: ``>`` terminates an angle-bracket destination and
        # trailing ``!``/``?`` are stripped; a mid-path ``<`` still
        # marks a placeholder (skipped even inside ``<...>``), while
        # the leading ``<`` before ``.planning`` is just a delimiter.
        text = (
            "- [x](<.planning/ROADMAP.md>)\n"
            "- <.planning/ROADMAP.md>\n"
            "- Is .planning/STATE.md? yes\n"
            "- See .planning/phases/01-alpha/!\n"
            "- <.planning/phases/\u003cphase\u003e/01-PLAN.md>\n"
        )
        self.assertEqual(
            planning_health.parse_state_refs(text),
            [
                ".planning/ROADMAP.md",
                ".planning/STATE.md",
                ".planning/phases/01-alpha",
            ],
        )


class TestUnreadableDir(PlanningHealthCase):
    # F-17: chmod 000 on the phases dir is ineffective when the suite
    # runs as root (root ignores permission bits), so these tests
    # patch Path.iterdir to raise PermissionError for the target dir
    # instead -- same OSError the real filesystem would raise, and
    # reliable under any euid. The check must report unreadable_dir
    # rather than crash, and main() must exit 1 (issues found).

    def test_unreadable_phases_root_reports_issue_not_crash(self) -> None:
        self.write_clean_tree()
        original_iterdir = Path.iterdir

        def fake_iterdir(self: Path) -> Iterator[Path]:
            if self.name == "phases":
                raise PermissionError(13, "Permission denied")
            return original_iterdir(self)

        with mock.patch.object(Path, "iterdir", fake_iterdir):
            result = self.check()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = planning_health.main(["--root", str(self.root)])

        unreadable = [
            i for i in result["issues"] if i["code"] == "unreadable_dir"
        ]
        self.assertEqual(len(unreadable), 1, result["issues"])
        self.assertEqual(unreadable[0]["path"], ".planning/phases")
        self.assertEqual(unreadable[0]["detail"], "Permission denied")
        self.assertEqual(result["issues"], unreadable)
        self.assertEqual(result["summary"]["phase_dirs"], 0)
        self.assertPathsExist(result)
        self.assertEqual(rc, 1)
        self.assertEqual(
            [i["code"] for i in json.loads(out.getvalue())["issues"]],
            ["unreadable_dir"],
        )

    def test_unreadable_phase_dir_reports_issue_not_crash(self) -> None:
        self.write_clean_tree()
        original_iterdir = Path.iterdir

        def fake_iterdir(self: Path) -> Iterator[Path]:
            if self.name == "01-alpha":
                raise PermissionError(13, "Permission denied")
            return original_iterdir(self)

        with mock.patch.object(Path, "iterdir", fake_iterdir):
            result = self.check()

        unreadable = [
            i for i in result["issues"] if i["code"] == "unreadable_dir"
        ]
        self.assertEqual(len(unreadable), 1, result["issues"])
        self.assertEqual(unreadable[0]["path"], ".planning/phases/01-alpha")
        self.assertEqual(unreadable[0]["detail"], "Permission denied")
        self.assertEqual(result["summary"]["phase_dirs"], 2)
        self.assertPathsExist(result)

    def test_unreadable_state_reports_issue_not_clean(self) -> None:
        # F-18: an existing but unreadable STATE.md must report an
        # issue (exit 1), not silently skip the reference checks and
        # exit clean. Patch Path.read_text for STATE.md only (same
        # OSError rationale as the iterdir tests above).
        self.write_clean_tree()
        original_read_text = Path.read_text

        def fake_read_text(self: Path, *args: Any, **kwargs: Any) -> str:
            if self.name == "STATE.md":
                raise PermissionError(13, "Permission denied")
            return original_read_text(self, *args, **kwargs)

        with mock.patch.object(Path, "read_text", fake_read_text):
            result = self.check()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = planning_health.main(["--root", str(self.root)])

        unreadable = [
            i for i in result["issues"] if i["code"] == "unreadable_dir"
        ]
        self.assertEqual(len(unreadable), 1, result["issues"])
        self.assertEqual(unreadable[0]["path"], ".planning/STATE.md")
        self.assertEqual(unreadable[0]["detail"], "Permission denied")
        self.assertEqual(result["issues"], unreadable)
        self.assertPathsExist(result)
        self.assertEqual(rc, 1)
        self.assertEqual(
            [i["code"] for i in json.loads(out.getvalue())["issues"]],
            ["unreadable_dir"],
        )


class TestEscapingStateRef(PlanningHealthCase):
    def test_ref_escaping_repo_is_dangling_even_if_target_exists(self) -> None:
        self.write_clean_tree()
        outside = Path(self._tmp.name) / "etc" / "passwd"
        outside.parent.mkdir(parents=True, exist_ok=True)
        outside.write_text("secret\n", encoding="utf-8")
        self.assertTrue(outside.exists())
        self.write(
            ".planning/STATE.md",
            "# State\n\n- `.planning/../../etc/passwd`\n",
        )
        result = self.check()
        self.assertEqual(self.codes(result), ["missing_state_ref"])
        self.assertIn(
            ".planning/../../etc/passwd", result["issues"][0]["detail"]
        )
        self.assertEqual(result["summary"]["dangling_refs"], 1)
        self.assertPathsExist(result)


class TestExplicitPlanningDir(PlanningHealthCase):
    def test_custom_named_planning_dir_is_used_itself(self) -> None:
        self.write("myplan/ROADMAP.md", CLEAN_ROADMAP)
        self.write("myplan/STATE.md", CLEAN_STATE)
        self.write("myplan/phases/01-alpha/01-01-PLAN.md", "plan\n")
        self.write("myplan/phases/02-beta/02-01-PLAN.md", "plan\n")
        planning = self.root / "myplan"
        result = planning_health.check_planning_dir(planning)
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["summary"]["phase_dirs"], 2)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = planning_health.main(["--planning", str(planning)])
        self.assertEqual(rc, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["issues"], [])
        self.assertEqual(payload["summary"]["phase_dirs"], 2)


class TestPhasesNotADirectory(PlanningHealthCase):
    def _write_roadmap_state(self) -> None:
        self.write(".planning/ROADMAP.md", CLEAN_ROADMAP)
        self.write(".planning/STATE.md", "# State\n")

    def test_regular_file_named_phases_reports_issue(self) -> None:
        self._write_roadmap_state()
        self.write(".planning/phases", "not a directory\n")
        result = self.check()
        self.assertEqual(self.codes(result), ["phases_not_a_directory"])
        self.assertEqual(result["issues"][0]["path"], ".planning/phases")
        self.assertEqual(result["summary"]["phase_dirs"], 0)
        self.assertPathsExist(result)

    def test_symlink_to_file_named_phases_reports_issue(self) -> None:
        self._write_roadmap_state()
        target = self.write(".planning/phases-target.txt", "x\n")
        (self.root / ".planning" / "phases").symlink_to(target)
        result = self.check()
        self.assertEqual(self.codes(result), ["phases_not_a_directory"])
        self.assertPathsExist(result)

    def test_broken_symlink_named_phases_reports_existing_path(self) -> None:
        # F-7: Path.exists() is False for a broken symlink, so the
        # issue must be reported against the planning dir (which
        # exists) with the symlink target named in the detail.
        self._write_roadmap_state()
        phases = self.root / ".planning" / "phases"
        phases.symlink_to("nowhere-phases-target")
        self.assertTrue(phases.is_symlink())
        self.assertFalse(phases.exists())
        result = self.check()
        self.assertEqual(self.codes(result), ["phases_not_a_directory"])
        self.assertEqual(result["issues"][0]["path"], ".planning")
        self.assertIn("phases' -> 'nowhere-phases-target'", result["issues"][0]["detail"])
        self.assertIn("broken symlink", result["issues"][0]["detail"])
        self.assertTrue((self.root / result["issues"][0]["path"]).exists())
        self.assertPathsExist(result)


class TestDuplicatePhaseNumber(PlanningHealthCase):
    def test_duplicate_phase_number_reports_issue_naming_number(self) -> None:
        self.write(
            ".planning/ROADMAP.md",
            "# Roadmap\n\n- [x] Phase 1: Alpha\n",
        )
        self.write(".planning/STATE.md", "# State\n")
        self.write(".planning/phases/01-alpha/01-01-PLAN.md", "plan\n")
        self.write(".planning/phases/01-beta/01-01-PLAN.md", "plan\n")
        result = self.check()
        self.assertEqual(self.codes(result), ["duplicate_phase_number"])
        self.assertEqual(result["issues"][0]["path"], ".planning/phases")
        self.assertIn("phase number 1", result["issues"][0]["detail"])
        self.assertEqual(result["summary"]["phase_dirs"], 2)
        self.assertPathsExist(result)


class TestExplicitNestedPlanningContainment(PlanningHealthCase):
    # F-8: an explicit --planning dir is self-contained.  A STATE ref
    # escaping it via '..' into the parent tree is dangling even when
    # the escaped target exists; normal '.planning/...' refs (which
    # resolve against the planning dir itself) still resolve.

    def test_nested_explicit_planning_ref_escaping_to_parent_is_dangling(self) -> None:
        planning = self.root / "sub" / ".planning"
        self.write("sub/.planning/ROADMAP.md", CLEAN_ROADMAP)
        self.write("sub/.planning/phases/01-alpha/01-01-PLAN.md", "plan\n")
        self.write("sub/.planning/phases/02-beta/02-01-PLAN.md", "plan\n")
        self.write("sub/secret-outside-planning-but-inside-sub", "secret\n")
        self.write(
            "sub/.planning/STATE.md",
            "# State\n\n"
            "- `.planning/ROADMAP.md`\n"
            "- `.planning/../secret-outside-planning-but-inside-sub`\n",
        )
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = planning_health.main(["--planning", str(planning)])
        self.assertEqual(rc, 1)
        payload = json.loads(out.getvalue())
        self.assertEqual(
            [i["code"] for i in payload["issues"]], ["missing_state_ref"]
        )
        self.assertIn(
            ".planning/../secret-outside-planning-but-inside-sub",
            payload["issues"][0]["detail"],
        )
        self.assertEqual(payload["summary"]["dangling_refs"], 1)
        # Issue paths are relative to the planning dir's parent (sub/).
        for issue in payload["issues"]:
            self.assertTrue((self.root / "sub" / issue["path"]).exists())

    def test_custom_named_planning_ref_escaping_to_parent_is_dangling(self) -> None:
        # Default containment for a non-'.planning' basename is the
        # planning dir itself (no explicit containment_root needed).
        planning = self.root / "sub" / "myplan"
        self.write("sub/myplan/ROADMAP.md", CLEAN_ROADMAP)
        self.write("sub/myplan/phases/01-alpha/01-01-PLAN.md", "plan\n")
        self.write("sub/myplan/phases/02-beta/02-01-PLAN.md", "plan\n")
        self.write("sub/secret-outside-planning", "secret\n")
        self.write(
            "sub/myplan/STATE.md",
            "# State\n\n"
            "- `.planning/phases/01-alpha/`\n"
            "- `.planning/../secret-outside-planning`\n",
        )
        result = planning_health.check_planning_dir(planning)
        self.assertEqual(self.codes(result), ["missing_state_ref"])
        self.assertIn(
            ".planning/../secret-outside-planning",
            result["issues"][0]["detail"],
        )
        self.assertEqual(result["summary"]["dangling_refs"], 1)


class TestCheckRepoPlanningDirContainment(PlanningHealthCase):
    # F-12: when repo_root itself IS the .planning directory, the
    # containment root is the planning directory itself.  A STATE
    # ref escaping it via '..' to a file that exists in its parent
    # is dangling; normal '.planning/...' refs still resolve.

    def test_planning_dir_itself_ref_escaping_it_is_dangling(self) -> None:
        self.write_clean_tree()
        self.write("outside.txt", "outside\n")
        self.write(
            ".planning/STATE.md",
            "# State\n\n"
            "- `.planning/ROADMAP.md`\n"
            "- `.planning/../outside.txt`\n",
        )
        result = planning_health.check_repo(self.root / ".planning")
        self.assertEqual(self.codes(result), ["missing_state_ref"])
        self.assertIn(
            ".planning/../outside.txt", result["issues"][0]["detail"]
        )
        self.assertEqual(result["summary"]["dangling_refs"], 1)
        self.assertPathsExist(result)

    def test_planning_dir_itself_clean_tree_has_no_issues(self) -> None:
        self.write_clean_tree()
        result = planning_health.check_repo(self.root / ".planning")
        self.assertEqual(result["issues"], [])


class TestCliPlanningRootContainment(PlanningHealthCase):
    # F-14: the CLI naming <repo>/.planning itself -- positional,
    # --root, --repo, or --planning -- must agree with
    # check_repo(<repo>/.planning): the containment root is the
    # planning directory itself, so a ref escaping it via '..' is
    # dangling even when the file exists in the parent, and a clean
    # tree is clean both ways.  Previously the positional/--root
    # path fell back to check_planning_dir's default containment
    # (the planning dir's parent, i.e. the repo root), so the same
    # escaping ref was *not* dangling via the CLI.

    def _cli(self, argv: list[str]) -> tuple[int, Any]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = planning_health.main(argv)
        return rc, json.loads(out.getvalue())

    def _planning_argvs(self) -> list[list[str]]:
        planning = str(self.root / ".planning")
        return [
            [planning],
            ["--root", planning],
            ["--repo", planning],
            ["--planning", planning],
        ]

    def test_cli_planning_dir_argument_agrees_with_check_repo_on_escaping_ref(self) -> None:
        self.write_clean_tree()
        self.write("outside.txt", "outside\n")
        self.write(
            ".planning/STATE.md",
            "# State\n\n"
            "- `.planning/ROADMAP.md`\n"
            "- `.planning/../outside.txt`\n",
        )
        api = planning_health.check_repo(self.root / ".planning")
        self.assertEqual(self.codes(api), ["missing_state_ref"])
        self.assertIn(
            ".planning/../outside.txt", api["issues"][0]["detail"]
        )
        self.assertEqual(api["summary"]["dangling_refs"], 1)
        self.assertPathsExist(api)
        for argv in self._planning_argvs():
            rc, payload = self._cli(argv)
            self.assertEqual(rc, 1, argv)
            self.assertEqual(payload, api, argv)

    def test_cli_planning_dir_argument_agrees_with_check_repo_on_clean_tree(self) -> None:
        self.write_clean_tree()
        api = planning_health.check_repo(self.root / ".planning")
        self.assertEqual(api["issues"], [])
        for argv in self._planning_argvs():
            rc, payload = self._cli(argv)
            self.assertEqual(rc, 0, argv)
            self.assertEqual(payload, api, argv)

    def test_cli_repo_root_keeps_repo_containment(self) -> None:
        # Control: naming the repo root (not .planning itself)
        # keeps repo-root containment in both API and CLI, so a
        # '..' ref that stays inside the repo and exists is clean.
        self.write_clean_tree()
        self.write("outside.txt", "outside\n")
        self.write(
            ".planning/STATE.md",
            "# State\n\n"
            "- `.planning/ROADMAP.md`\n"
            "- `.planning/../outside.txt`\n",
        )
        api = planning_health.check_repo(self.root)
        self.assertEqual(api["issues"], [])
        for argv in ([str(self.root)], ["--root", str(self.root)]):
            rc, payload = self._cli(argv)
            self.assertEqual(rc, 0, argv)
            self.assertEqual(payload["issues"], [], argv)


class TestSymlinkLoopStateRef(PlanningHealthCase):
    # F-13: a STATE ref through a symlink loop makes Path.resolve()
    # raise RuntimeError; it must surface as a dangling
    # missing_state_ref issue (exit 1), not crash the check.

    def test_symlink_loop_ref_is_dangling_not_crash(self) -> None:
        self.write_clean_tree()
        planning = self.root / ".planning"
        (planning / "loop-a").symlink_to("loop-b")
        (planning / "loop-b").symlink_to("loop-a")
        self.write(
            ".planning/STATE.md",
            "# State\n\n"
            "- `.planning/ROADMAP.md`\n"
            "- `.planning/loop-a`\n",
        )
        result = self.check()
        self.assertEqual(self.codes(result), ["missing_state_ref"])
        self.assertIn(".planning/loop-a", result["issues"][0]["detail"])
        self.assertEqual(result["summary"]["dangling_refs"], 1)
        self.assertPathsExist(result)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = planning_health.main(["--root", str(self.root)])
        self.assertEqual(rc, 1)
        payload = json.loads(out.getvalue())
        self.assertEqual(
            [i["code"] for i in payload["issues"]], ["missing_state_ref"]
        )


class TestBrokenSymlinkArtifact(PlanningHealthCase):
    # F-9: a broken symlink is neither is_file() nor is_dir(); it must
    # surface as orphan_artifact, reported against its existing
    # parent directory (F-7) with the entry named in detail.

    def test_broken_symlink_in_phase_dir_reports_orphan(self) -> None:
        self.write_clean_tree()
        link = self.root / ".planning" / "phases" / "01-alpha" / "01-broken.md"
        link.symlink_to("nowhere-target")
        self.assertTrue(link.is_symlink())
        self.assertFalse(link.exists())
        result = self.check()
        self.assertEqual(self.codes(result), ["orphan_artifact"])
        self.assertEqual(
            result["issues"][0]["path"], ".planning/phases/01-alpha"
        )
        self.assertIn("broken symlink", result["issues"][0]["detail"])
        self.assertIn("01-broken.md", result["issues"][0]["detail"])
        self.assertIn("nowhere-target", result["issues"][0]["detail"])
        self.assertPathsExist(result)

    def test_broken_symlink_under_phases_reports_orphan(self) -> None:
        self.write_clean_tree()
        link = self.root / ".planning" / "phases" / "stray-link.md"
        link.symlink_to("nowhere-target")
        self.assertTrue(link.is_symlink())
        self.assertFalse(link.exists())
        result = self.check()
        self.assertEqual(self.codes(result), ["orphan_artifact"])
        self.assertEqual(result["issues"][0]["path"], ".planning/phases")
        self.assertIn("broken symlink", result["issues"][0]["detail"])
        self.assertIn("stray-link.md", result["issues"][0]["detail"])
        self.assertPathsExist(result)


class TestMissingPhasesDir(PlanningHealthCase):
    # F-10: phases/ entirely absent fires missing_phases_dir when
    # ROADMAP parses with >=1 phase, or when ROADMAP is
    # missing/unreadable; a readable zero-phase ROADMAP (empty
    # template) gets no missing_phases_dir issue.

    def test_absent_phases_with_roadmap_phases(self) -> None:
        self.write(".planning/ROADMAP.md", CLEAN_ROADMAP)
        self.write(".planning/STATE.md", "# State\n")
        result = self.check()
        self.assertEqual(self.codes(result), ["missing_phases_dir"])
        self.assertEqual(result["issues"][0]["path"], ".planning")
        self.assertEqual(result["summary"]["phase_dirs"], 0)
        self.assertPathsExist(result)

    def test_absent_phases_with_missing_roadmap(self) -> None:
        self.write(".planning/STATE.md", "# State\n")
        result = self.check()
        self.assertEqual(
            self.codes(result),
            ["missing_phases_dir", "unparseable_roadmap"],
        )
        self.assertPathsExist(result)

    def test_absent_phases_with_readable_empty_roadmap_stays_clean(self) -> None:
        self.write(".planning/ROADMAP.md", "# Roadmap\n\nno phases here\n")
        self.write(".planning/STATE.md", "# State\n")
        result = self.check()
        self.assertEqual(self.codes(result), ["unparseable_roadmap"])
        self.assertNotIn("missing_phases_dir", self.codes(result))
        self.assertPathsExist(result)


class TestCli(PlanningHealthCase):
    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, text=True, check=False,
        )

    def test_cli_clean_exits_0_with_json(self) -> None:
        self.write_clean_tree()
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["issues"], [])
        self.assertEqual(payload["summary"]["phase_dirs"], 2)
        self.assertEqual(
            set(payload), {"root", "issues", "summary"}
        )

    def test_cli_dirty_exits_1_with_json(self) -> None:
        self.write_clean_tree()
        self.write(".planning/phases/stray.md", "stray\n")
        proc = self.run_cli("--root", str(self.root))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual([i["code"] for i in payload["issues"]], ["orphan_artifact"])
        for issue in payload["issues"]:
            self.assertTrue((self.root / issue["path"]).exists())

    def test_cli_main_clean_and_dirty(self) -> None:
        self.write_clean_tree()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = planning_health.main(["--root", str(self.root)])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out.getvalue())["issues"], [])

        self.write(".planning/phases/stray.md", "stray\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = planning_health.main(["--root", str(self.root)])
        self.assertEqual(rc, 1)

    def test_cli_missing_explicit_root_exits_2(self) -> None:
        proc = self.run_cli("--root", str(self.root / "nope"))
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertIn("error", json.loads(proc.stderr))

    def test_self_test_passes(self) -> None:
        self.assertEqual(planning_health._self_test(), 0)


class TestConsolidationMap(PlanningHealthCase):
    # H5 checker_map: phases 17-19 consolidated under the phase-16
    # dir, 22-23 under phase 21, 26-28 reserved under phase 25.
    # The fixture STATE carries the decision 25-27 anchors the
    # generator verifies, and the owner-anchor files exist so the
    # STATE refs in those anchors are not dangling.

    ROADMAP = (
        "# Roadmap\n\n"
        "- [x] Phase 16: v5 commissioning\n"
        "- [x] Phase 17: Rebrand\n"
        "- [x] Phase 18: Tornado app\n"
        "- [x] Phase 19: Checkpointing\n"
        "- [x] Phase 21: v6 specification\n"
        "- [x] Phase 22: Wave 1\n"
        "- [x] Phase 23: Wave 2\n"
        "- [x] Phase 25: Muse spec\n"
        "- [ ] Phase 26: Capture\n"
        "- [ ] Phase 27: Transport\n"
        "- [ ] Phase 28: Install\n"
    )
    STATE = (
        "# State\n\n"
        "25. PR #51 (phases 16+17) merged. PR #52 (phase 18) merged. "
        "(phase 19) merged.\n"
        "Criteria source: `.planning/phases/16-core-v5/REQUIREMENTS.md`\n"
        "26. (phase 22, wave 1) merged. (phase 23, wave 2) merged.\n"
        "`.planning/phases/21-core-v6-subcommands/REQUIREMENTS.md`\n"
        "27. Phase 26 (capture + protocol freeze) is BLOCKED. "
        "Phases 27-28 must not guess around the freeze.\n"
        "`.planning/phases/25-muse-provider/CONTEXT.md`\n"
    )

    def write_consolidation_tree(self) -> None:
        self.write(".planning/ROADMAP.md", self.ROADMAP)
        self.write(".planning/STATE.md", self.STATE)
        self.write(
            ".planning/phases/16-core-v5/16-01-PLAN.md", "plan\n"
        )
        self.write(".planning/phases/16-core-v5/REQUIREMENTS.md", "req\n")
        self.write(
            ".planning/phases/21-core-v6-subcommands/21-01-PLAN.md", "plan\n"
        )
        self.write(
            ".planning/phases/21-core-v6-subcommands/REQUIREMENTS.md", "req\n"
        )
        self.write(".planning/phases/25-muse-provider/25-01-PLAN.md", "plan\n")
        self.write(".planning/phases/25-muse-provider/CONTEXT.md", "ctx\n")

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, text=True, check=False,
        )

    def test_missing_map_behavior_unchanged(self) -> None:
        self.write_consolidation_tree()
        result = self.check()
        self.assertEqual(
            self.codes(result), ["roadmap_phase_without_dir"] * 8
        )
        missing = {
            int(issue["detail"].split("phase ")[1].split(" ")[0])
            for issue in result["issues"]
        }
        self.assertEqual(missing, {17, 18, 19, 22, 23, 26, 27, 28})
        self.assertPathsExist(result)

    def test_mapped_phases_do_not_emit_without_dir(self) -> None:
        self.write_consolidation_tree()
        map_path, data = planning_health.write_consolidation_map(
            self.root / ".planning"
        )
        self.assertEqual(
            map_path,
            self.root / ".planning/run-ledger/consolidation-map.json",
        )
        self.assertEqual(
            {int(k): v["planning_dir"] for k, v in data["phases"].items()},
            {
                17: "16-core-v5",
                18: "16-core-v5",
                19: "16-core-v5",
                22: "21-core-v6-subcommands",
                23: "21-core-v6-subcommands",
                26: "25-muse-provider",
                27: "25-muse-provider",
                28: "25-muse-provider",
            },
        )
        result = self.check()
        self.assertEqual(result["issues"], [])
        self.assertPathsExist(result)

    def test_map_pointing_at_missing_dir_does_not_suppress(self) -> None:
        self.write_consolidation_tree()
        map_path, _data = planning_health.write_consolidation_map(
            self.root / ".planning"
        )
        data = json.loads(map_path.read_text(encoding="utf-8"))
        data["phases"]["17"]["planning_dir"] = "17-ghost"
        map_path.write_text(
            json.dumps(data, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        result = self.check()
        self.assertEqual(self.codes(result), ["roadmap_phase_without_dir"])
        self.assertIn("phase 17", result["issues"][0]["detail"])
        self.assertPathsExist(result)

    def test_regeneration_is_byte_identical(self) -> None:
        self.write_consolidation_tree()
        map_path = (
            self.root / ".planning/run-ledger/consolidation-map.json"
        )
        first = self.run_cli(
            "--write-consolidation-map", "--root", str(self.root)
        )
        self.assertEqual(first.returncode, 0, first.stderr)
        payload = json.loads(first.stdout)
        self.assertEqual(payload["map"], ".planning/run-ledger/consolidation-map.json")
        self.assertEqual(
            payload["consolidated_phases"], [17, 18, 19, 22, 23, 26, 27, 28]
        )
        first_bytes = map_path.read_bytes()
        second = self.run_cli(
            "--write-consolidation-map", "--root", str(self.root)
        )
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(first_bytes, map_path.read_bytes())

    def test_generator_fails_naming_phase_when_anchor_missing(self) -> None:
        self.write_consolidation_tree()
        self.write(
            ".planning/STATE.md",
            self.STATE.replace("(phase 22, wave 1)", "(phase 22)"),
        )
        with self.assertRaises(ValueError) as ctx:
            planning_health.build_consolidation_map(self.root / ".planning")
        self.assertIn("phase 22", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
