"""Stdlib unittest suite for omp-plugin/scripts/roadmap_crud.py.

Import by path via importlib. All fixtures live in TemporaryDirectory;
the fixture ROADMAP.md mirrors the repo's own format (milestone
sections, Progress checklists, phase sections) without touching the
live .planning/ROADMAP.md.
Run: python3 -m unittest tests.test_roadmap_crud
"""

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from types import ModuleType
from typing import Any
from unittest import mock
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "roadmap_crud.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("roadmap_crud_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


roadmap_crud = _load()

FIXTURE = """# ROADMAP — sample (milestone v1)

## Milestone v1: Foundation

Intro paragraph for v1.

Progress:
- [x] Phase 1: Alpha setup
- [ ] Phase 2: Beta build

### Phase 1: Alpha setup

Goal: Alpha goal.

Success criteria:
1. Alpha criterion one.
2. Alpha criterion two.

### Phase 2: Beta build

Goal: Beta goal.

Success criteria:
1. Beta criterion one.

## Milestone v2: Second wave

Intro paragraph for v2.

Progress:
- [ ] Phase 3: Gamma ship

### Phase 3: Gamma ship

Goal: Gamma goal.

Success criteria:
1. Gamma criterion one.
"""


class RoadmapCrudCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"
        self.roadmap = self.root / ".planning" / "ROADMAP.md"
        self.roadmap.parent.mkdir(parents=True)
        self.roadmap.write_text(FIXTURE, encoding="utf-8")
        self.phases_dir = self.root / ".planning" / "phases"

    def run_main(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = roadmap_crud.main(["--repo", str(self.root), *argv])
        return rc, out.getvalue(), err.getvalue()

    def make_artifact(self, dirname: str, filename: str) -> Path:
        directory = self.phases_dir / dirname
        directory.mkdir(parents=True, exist_ok=True)
        (directory / filename).write_text("# artifact\n", encoding="utf-8")
        return directory

    def parse_file(self) -> Any:
        parsed: Any = roadmap_crud.parse_roadmap(self.roadmap.read_text(encoding="utf-8"))
        return parsed


class TestRoundTrip(RoadmapCrudCase):
    def test_parse_render_identity(self) -> None:
        doc = roadmap_crud.parse_roadmap(FIXTURE)
        self.assertEqual(roadmap_crud.render_roadmap(doc), FIXTURE)

    def test_rendered_output_is_fixed_point(self) -> None:
        once = roadmap_crud.render_roadmap(roadmap_crud.parse_roadmap(FIXTURE))
        twice = roadmap_crud.render_roadmap(roadmap_crud.parse_roadmap(once))
        self.assertEqual(twice, once)

    def test_blank_lines_inside_progress_block_round_trip(self) -> None:
        blanky = FIXTURE.replace(
            "Progress:\n- [x] Phase 1: Alpha setup\n- [ ] Phase 2: Beta build\n",
            "Progress:\n\n- [x] Phase 1: Alpha setup\n\n- [ ] Phase 2: Beta build\n",
        ).replace(
            "Progress:\n- [ ] Phase 3: Gamma ship\n",
            "Progress:\n\n\n- [ ] Phase 3: Gamma ship\n\n",
        )
        doc = roadmap_crud.parse_roadmap(blanky)
        v1 = doc.find_milestone("v1")
        v2 = doc.find_milestone("v2")
        self.assertEqual(
            [(e.num, e.name, e.checked) for e in v1.progress],
            [(1, "Alpha setup", True), (2, "Beta build", False)],
        )
        self.assertEqual(
            [(e.num, e.name, e.checked) for e in v2.progress],
            [(3, "Gamma ship", False)],
        )
        rendered = roadmap_crud.render_roadmap(doc)
        self.assertIn(
            "Progress:\n- [x] Phase 1: Alpha setup\n- [ ] Phase 2: Beta build\n",
            rendered,
        )
        reparsed = roadmap_crud.parse_roadmap(rendered)
        self.assertEqual(roadmap_crud.render_roadmap(reparsed), rendered)
        self.assertEqual(
            [(e.num, e.name) for e in reparsed.find_milestone("v1").progress],
            [(1, "Alpha setup"), (2, "Beta build")],
        )
        self.assertEqual(doc.find_phase(1).status, "complete")

    def test_model_shape(self) -> None:
        model = roadmap_crud.to_model(roadmap_crud.parse_roadmap(FIXTURE))
        self.assertEqual(
            [(p["num"], p["slug"], p["status"], p["milestone_ref"]) for p in model["phases"]],
            [
                (1, "alpha-setup", "complete", "v1"),
                (2, "beta-build", "pending", "v1"),
                (3, "gamma-ship", "pending", "v2"),
            ],
        )
        self.assertEqual(
            [(m["ref"], m["phases"]) for m in model["milestones"]],
            [("v1", [1, 2]), ("v2", [3])],
        )


class TestInsertRenumber(RoadmapCrudCase):
    def test_insert_renumbers_later_phases_and_progress(self) -> None:
        doc = roadmap_crud.parse_roadmap(FIXTURE)
        roadmap_crud.insert_phase(doc, 2, "Inserted middle")
        self.assertEqual([p.num for p in doc.all_phases()], [1, 2, 3, 4])
        self.assertEqual(
            [p.name for p in doc.all_phases()],
            ["Alpha setup", "Inserted middle", "Beta build", "Gamma ship"],
        )
        rendered = roadmap_crud.render_roadmap(doc)
        self.assertIn("- [ ] Phase 2: Inserted middle", rendered)
        self.assertIn("- [ ] Phase 3: Beta build", rendered)
        self.assertIn("- [ ] Phase 4: Gamma ship", rendered)
        self.assertIn("- [x] Phase 1: Alpha setup", rendered)
        reparsed = roadmap_crud.parse_roadmap(rendered)
        self.assertEqual(
            roadmap_crud.render_roadmap(reparsed), rendered
        )

    def test_insert_at_milestone_boundary_stays_in_that_milestone(self) -> None:
        doc = roadmap_crud.parse_roadmap(FIXTURE)
        inserted = roadmap_crud.insert_phase(doc, 3, "Gamma prep")
        self.assertEqual(inserted.milestone_ref, "v2")
        self.assertEqual(doc.find_phase(4).name, "Gamma ship")
        v2 = doc.find_milestone("v2")
        self.assertEqual([p.num for p in v2.phases], [3, 4])

    def test_insert_out_of_range_refused(self) -> None:
        doc = roadmap_crud.parse_roadmap(FIXTURE)
        for bad in (0, 5, -1):
            with self.assertRaises(roadmap_crud.RoadmapError):
                roadmap_crud.insert_phase(doc, bad, "Nope")
        self.assertEqual([p.num for p in doc.all_phases()], [1, 2, 3])


class TestArtifactGuards(RoadmapCrudCase):
    def test_remove_refuses_phase_with_plan_artifact(self) -> None:
        self.make_artifact("02-beta-build", "02-01-PLAN.md")
        doc = roadmap_crud.parse_roadmap(FIXTURE)
        with self.assertRaises(roadmap_crud.RoadmapError):
            roadmap_crud.remove_phase(doc, 2, self.phases_dir)
        self.assertEqual([p.num for p in doc.all_phases()], [1, 2, 3])

    def test_remove_refuses_phase_with_summary_artifact(self) -> None:
        self.make_artifact("03-gamma-ship", "03-01-SUMMARY.md")
        doc = roadmap_crud.parse_roadmap(FIXTURE)
        with self.assertRaises(roadmap_crud.RoadmapError):
            roadmap_crud.remove_phase(doc, 3, self.phases_dir)

    def test_rename_refuses_phase_with_plan_artifact(self) -> None:
        self.make_artifact("01-alpha-setup", "01-01-PLAN.md")
        doc = roadmap_crud.parse_roadmap(FIXTURE)
        with self.assertRaises(roadmap_crud.RoadmapError):
            roadmap_crud.rename_phase(doc, 1, "Alpha renamed", self.phases_dir)
        self.assertEqual(doc.find_phase(1).name, "Alpha setup")

    def test_remove_without_artifacts_renumbers_down(self) -> None:
        doc = roadmap_crud.parse_roadmap(FIXTURE)
        removed = roadmap_crud.remove_phase(doc, 2, self.phases_dir)
        self.assertEqual(removed.name, "Beta build")
        self.assertEqual(
            [(p.num, p.name) for p in doc.all_phases()],
            [(1, "Alpha setup"), (2, "Gamma ship")],
        )
        rendered = roadmap_crud.render_roadmap(doc)
        self.assertIn("- [ ] Phase 2: Gamma ship", rendered)
        self.assertNotIn("Beta build", rendered)

    def test_dir_without_plan_or_summary_does_not_block(self) -> None:
        directory = self.phases_dir / "02-beta-build"
        directory.mkdir(parents=True)
        (directory / "02-CONTEXT.md").write_text("# ctx\n", encoding="utf-8")
        doc = roadmap_crud.parse_roadmap(FIXTURE)
        roadmap_crud.remove_phase(doc, 2, self.phases_dir)
        self.assertEqual([p.num for p in doc.all_phases()], [1, 2])

    def test_remove_unknown_phase_refused(self) -> None:
        doc = roadmap_crud.parse_roadmap(FIXTURE)
        with self.assertRaises(roadmap_crud.RoadmapError):
            roadmap_crud.remove_phase(doc, 99, self.phases_dir)


class TestDryRunAndWrite(RoadmapCrudCase):
    def test_default_insert_is_dry_run_diff_only(self) -> None:
        before = self.roadmap.read_bytes()
        rc, out, _err = self.run_main(
            "insert", "--num", "2", "--name", "Inserted middle"
        )
        self.assertEqual(rc, 0)
        self.assertEqual(self.roadmap.read_bytes(), before)
        self.assertIn("--- a/.planning/ROADMAP.md", out)
        self.assertIn("+++ b/.planning/ROADMAP.md", out)
        self.assertIn("+### Phase 2: Inserted middle", out)
        self.assertIn("-### Phase 2: Beta build", out)

    def test_explicit_dry_run_writes_nothing(self) -> None:
        before = self.roadmap.read_bytes()
        rc, out, _err = self.run_main(
            "remove", "--num", "2", "--dry-run"
        )
        self.assertEqual(rc, 0)
        self.assertEqual(self.roadmap.read_bytes(), before)
        self.assertIn("-### Phase 2: Beta build", out)

    def test_write_flag_persists_insert(self) -> None:
        rc, out, err = self.run_main(
            "insert", "--num", "2", "--name", "Inserted middle", "--write"
        )
        self.assertEqual(rc, 0, err)
        self.assertTrue(json.loads(out)["written"])
        doc = self.parse_file()
        self.assertEqual([p.num for p in doc.all_phases()], [1, 2, 3, 4])
        self.assertEqual(doc.find_phase(2).name, "Inserted middle")

    def test_remove_with_artifacts_refused_even_with_write(self) -> None:
        self.make_artifact("02-beta-build", "02-01-PLAN.md")
        before = self.roadmap.read_bytes()
        rc, _out, err = self.run_main("remove", "--num", "2", "--write")
        self.assertEqual(rc, 1)
        self.assertIn("refusing to remove phase 2", err)
        self.assertEqual(self.roadmap.read_bytes(), before)


class TestDirRenumberSync(RoadmapCrudCase):
    def test_insert_before_executed_phase_renames_dirs_on_write(self) -> None:
        self.make_artifact("02-beta-build", "02-01-PLAN.md")
        self.make_artifact("03-gamma-ship", "03-01-SUMMARY.md")
        rc, out, err = self.run_main(
            "insert", "--num", "2", "--name", "Inserted middle", "--write"
        )
        self.assertEqual(rc, 0, err)
        payload = json.loads(out)
        self.assertEqual(
            [(d["from"], d["to"]) for d in payload["renamed_dirs"]],
            [
                (".planning/phases/02-beta-build", ".planning/phases/03-beta-build"),
                (".planning/phases/03-gamma-ship", ".planning/phases/04-gamma-ship"),
            ],
        )
        self.assertTrue((self.phases_dir / "03-beta-build" / "02-01-PLAN.md").is_file())
        self.assertTrue((self.phases_dir / "04-gamma-ship" / "03-01-SUMMARY.md").is_file())
        self.assertFalse((self.phases_dir / "02-beta-build").exists())
        self.assertFalse((self.phases_dir / "03-gamma-ship").exists())
        doc = self.parse_file()
        self.assertEqual([p.num for p in doc.all_phases()], [1, 2, 3, 4])

    def test_remove_renames_later_executed_dir_down_on_write(self) -> None:
        self.make_artifact("03-gamma-ship", "03-01-PLAN.md")
        rc, out, err = self.run_main("remove", "--num", "2", "--write")
        self.assertEqual(rc, 0, err)
        payload = json.loads(out)
        self.assertEqual(
            [(d["from"], d["to"]) for d in payload["renamed_dirs"]],
            [(".planning/phases/03-gamma-ship", ".planning/phases/02-gamma-ship")],
        )
        self.assertTrue((self.phases_dir / "02-gamma-ship" / "03-01-PLAN.md").is_file())
        self.assertFalse((self.phases_dir / "03-gamma-ship").exists())
        doc = self.parse_file()
        self.assertEqual(
            [(p.num, p.name) for p in doc.all_phases()],
            [(1, "Alpha setup"), (2, "Gamma ship")],
        )

    def test_insert_collision_refused_exit2_no_writes(self) -> None:
        self.make_artifact("02-beta-build", "02-01-PLAN.md")
        stray = self.phases_dir / "03-beta-build"
        stray.mkdir(parents=True)
        before = self.roadmap.read_bytes()
        rc, out, err = self.run_main(
            "insert", "--num", "2", "--name", "Inserted middle", "--write"
        )
        self.assertEqual(rc, 2)
        self.assertEqual(out, "")
        self.assertIn("already exists", err)
        self.assertEqual(self.roadmap.read_bytes(), before)
        self.assertTrue((self.phases_dir / "02-beta-build" / "02-01-PLAN.md").is_file())
        self.assertTrue(stray.is_dir())
        self.assertEqual(list(stray.iterdir()), [])
        self.assertEqual(
            [c.name for c in self.phases_dir.iterdir() if c.name.startswith(".")],
            [],
        )

    def test_dry_run_insert_lists_dir_renames_and_writes_nothing(self) -> None:
        self.make_artifact("02-beta-build", "02-01-PLAN.md")
        before = self.roadmap.read_bytes()
        rc, out, err = self.run_main(
            "insert", "--num", "2", "--name", "Inserted middle"
        )
        self.assertEqual(rc, 0, err)
        self.assertIn("--- a/.planning/ROADMAP.md", out)
        self.assertIn(
            "dir rename: .planning/phases/02-beta-build -> .planning/phases/03-beta-build",
            out,
        )
        self.assertEqual(self.roadmap.read_bytes(), before)
        self.assertTrue((self.phases_dir / "02-beta-build").is_dir())
        self.assertFalse((self.phases_dir / "03-beta-build").exists())


    def test_rollback_chain_restores_all_dirs(self) -> None:
        # F-15: duplicate-slug chain A->B, B->C. After execute, B holds
        # A's dir and C holds B's dir; a single reverse rollback pass
        # would skip B->C (B still occupied) and leave C half-renamed.
        self.phases_dir.mkdir(parents=True, exist_ok=True)
        a = self.phases_dir / "02-setup"
        b = self.phases_dir / "03-setup"
        c = self.phases_dir / "04-setup"
        a.mkdir()
        (a / "marker.txt").write_text("one\n", encoding="utf-8")
        b.mkdir()
        (b / "marker.txt").write_text("two\n", encoding="utf-8")
        plans = [(a, b), (b, c)]
        roadmap_crud.execute_phase_dir_renames(plans)
        self.assertEqual((b / "marker.txt").read_text(encoding="utf-8"), "one\n")
        self.assertEqual((c / "marker.txt").read_text(encoding="utf-8"), "two\n")
        roadmap_crud._rollback_phase_dir_renames(plans)
        self.assertEqual((a / "marker.txt").read_text(encoding="utf-8"), "one\n")
        self.assertEqual((b / "marker.txt").read_text(encoding="utf-8"), "two\n")
        self.assertFalse(c.exists())

    def test_execute_failure_mid_chain_rolls_back_to_originals(self) -> None:
        # F-15: forced failure on the second temp->target rename;
        # execute must leave every dir at its original name.
        self.phases_dir.mkdir(parents=True, exist_ok=True)
        a = self.phases_dir / "02-setup"
        b = self.phases_dir / "03-setup"
        c = self.phases_dir / "04-setup"
        a.mkdir()
        (a / "marker.txt").write_text("one\n", encoding="utf-8")
        b.mkdir()
        (b / "marker.txt").write_text("two\n", encoding="utf-8")
        plans = [(a, b), (b, c)]
        original_rename = Path.rename
        fired: list[bool] = []

        def flaky_rename(self: Path, target: str | Path) -> Path:
            if self.name == ".03-setup.renumber-tmp-1" and not fired:
                fired.append(True)
                raise OSError("forced mid-execute failure")
            return original_rename(self, target)

        with mock.patch.object(Path, "rename", flaky_rename):
            with self.assertRaises(OSError):
                roadmap_crud.execute_phase_dir_renames(plans)
        self.assertEqual((a / "marker.txt").read_text(encoding="utf-8"), "one\n")
        self.assertEqual((b / "marker.txt").read_text(encoding="utf-8"), "two\n")
        self.assertFalse(c.exists())
        self.assertEqual(
            [p.name for p in self.phases_dir.iterdir() if "renumber-tmp" in p.name],
            [],
        )

    def test_rollback_stuck_renames_raise_naming_them(self) -> None:
        # F-15: a cycle can never make progress; rollback must refuse
        # loudly rather than silently skip the stuck renames.
        self.phases_dir.mkdir(parents=True, exist_ok=True)
        a = self.phases_dir / "02-setup"
        b = self.phases_dir / "03-setup"
        a.mkdir()
        b.mkdir()
        with self.assertRaises(roadmap_crud._DirRenameRefused) as ctx:
            roadmap_crud._rollback_phase_dir_renames([(a, b), (b, a)])
        message = str(ctx.exception)
        self.assertIn("stuck", message)
        self.assertIn("02-setup", message)
        self.assertIn("03-setup", message)

    def test_preexisting_executor_temp_name_refused_at_plan(self) -> None:
        # F-16: planner must check the executor's actual temp path
        # '.{source}.renumber-tmp-{index}', so a pre-existing one
        # refuses the plan (exit 2) before anything moves.
        self.make_artifact("02-beta-build", "02-01-PLAN.md")
        temp = self.phases_dir / ".02-beta-build.renumber-tmp-0"
        temp.mkdir(parents=True)
        self.assertEqual(
            roadmap_crud.phase_dir_temp_name(Path("02-beta-build"), 0),
            ".02-beta-build.renumber-tmp-0",
        )
        before = self.roadmap.read_bytes()
        rc, out, err = self.run_main(
            "insert", "--num", "2", "--name", "Inserted middle", "--write"
        )
        self.assertEqual(rc, 2)
        self.assertEqual(out, "")
        self.assertIn("temporary directory", err)
        self.assertIn(".02-beta-build.renumber-tmp-0", err)
        self.assertEqual(self.roadmap.read_bytes(), before)
        self.assertTrue((self.phases_dir / "02-beta-build" / "02-01-PLAN.md").is_file())
        self.assertTrue(temp.is_dir())


class TestAddListRename(RoadmapCrudCase):
    def test_list_prints_json_model(self) -> None:
        rc, out, err = self.run_main("list")
        self.assertEqual(rc, 0, err)
        model = json.loads(out)
        self.assertEqual(model["phases"][1]["slug"], "beta-build")
        self.assertEqual(model["milestones"][1]["ref"], "v2")

    def test_add_appends_at_max_plus_one_in_last_milestone(self) -> None:
        rc, out, err = self.run_main(
            "add", "--name", "Delta followup", "--write"
        )
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads(out)["num"], 4)
        doc = self.parse_file()
        added = doc.find_phase(4)
        self.assertEqual(added.name, "Delta followup")
        self.assertEqual(added.milestone_ref, "v2")
        self.assertIn("- [ ] Phase 4: Delta followup", self.roadmap.read_text(encoding="utf-8"))

    def test_add_to_named_milestone(self) -> None:
        doc = roadmap_crud.parse_roadmap(FIXTURE)
        added = roadmap_crud.add_phase(doc, "V1 extra", milestone_ref="v1")
        self.assertEqual((added.num, added.milestone_ref), (4, "v1"))
        self.assertEqual([p.num for p in doc.find_milestone("v1").phases], [1, 2, 4])

    def test_rename_updates_header_progress_and_slug(self) -> None:
        rc, _out, err = self.run_main(
            "rename", "--num", "3", "--name", "Gamma launch", "--write"
        )
        self.assertEqual(rc, 0, err)
        text = self.roadmap.read_text(encoding="utf-8")
        self.assertIn("### Phase 3: Gamma launch", text)
        self.assertIn("- [ ] Phase 3: Gamma launch", text)
        self.assertEqual(self.parse_file().find_phase(3).slug, "gamma-launch")


class TestPhaseNameValidation(RoadmapCrudCase):
    # F-21: empty/whitespace-only and newline-containing phase names
    # are refused before any render/write (a newline would inject a
    # fake "### Phase 99:" heading line into ROADMAP.md).
    # F-24: parse uses splitlines(), which also splits on VT, FF,
    # \x1c/\x1d/\x1e, NEL (\x85) and U+2028/U+2029, so those must be
    # refused too (U+2028 + an injected heading would split on re-parse).
    BAD_NAMES = (
        "",
        "   ",
        "X\n### Phase 99: Evil",
        "X\rY",
        "X\vY",
        "X\fY",
        "X\x1cY",
        "X\x1dY",
        "X\x1eY",
        "X\x85Y",
        "X\u2028### Phase 99: Evil",
        "X\u2029Y",
    )

    def test_splitlines_boundary_names_refused(self) -> None:
        # F-24 explicit regressions: U+2028, NEL and VT.
        for bad in ("X\u2028### Phase 99: Evil", "X\x85Y", "X\x0bY"):
            with self.subTest(name=bad):
                doc = roadmap_crud.parse_roadmap(FIXTURE)
                with self.assertRaises(roadmap_crud.RoadmapError):
                    roadmap_crud.add_phase(doc, bad)

    def test_normal_names_still_accepted(self) -> None:
        for good in ("Delta followup", "Café launch — v2 (final)"):
            with self.subTest(name=good):
                doc = roadmap_crud.parse_roadmap(FIXTURE)
                added = roadmap_crud.add_phase(doc, good)
                self.assertEqual(added.name, good)

    def test_add_refuses_bad_names_without_mutating_doc(self) -> None:
        for bad in self.BAD_NAMES:
            with self.subTest(name=bad):
                doc = roadmap_crud.parse_roadmap(FIXTURE)
                before = [(p.num, p.name) for p in doc.all_phases()]
                with self.assertRaises(roadmap_crud.RoadmapError):
                    roadmap_crud.add_phase(doc, bad)
                self.assertEqual(
                    [(p.num, p.name) for p in doc.all_phases()], before
                )

    def test_insert_refuses_bad_names_without_renumbering(self) -> None:
        for bad in self.BAD_NAMES:
            with self.subTest(name=bad):
                doc = roadmap_crud.parse_roadmap(FIXTURE)
                with self.assertRaises(roadmap_crud.RoadmapError):
                    roadmap_crud.insert_phase(doc, 2, bad)
                self.assertEqual(
                    [(p.num, p.name) for p in doc.all_phases()],
                    [
                        (1, "Alpha setup"),
                        (2, "Beta build"),
                        (3, "Gamma ship"),
                    ],
                )

    def test_rename_refuses_bad_names_without_mutating_doc(self) -> None:
        for bad in self.BAD_NAMES:
            with self.subTest(name=bad):
                doc = roadmap_crud.parse_roadmap(FIXTURE)
                with self.assertRaises(roadmap_crud.RoadmapError):
                    roadmap_crud.rename_phase(
                        doc, 1, bad, self.phases_dir
                    )
                self.assertEqual(doc.find_phase(1).name, "Alpha setup")

    def test_cli_bad_name_exits_2_and_writes_nothing(self) -> None:
        before = self.roadmap.read_bytes()
        for command, argv in (
            ("add", ("add", "--name", "X\n### Phase 99: Evil", "--write")),
            ("insert", ("insert", "--num", "2", "--name", "", "--write")),
            ("rename", ("rename", "--num", "1", "--name", "X\rY", "--write")),
            (
                "add-unicode-line-boundary",
                ("add", "--name", "X\u2028### Phase 99: Evil", "--write"),
            ),
            (
                "rename-nel",
                ("rename", "--num", "1", "--name", "X\x85### Phase 99: Evil", "--write"),
            ),
        ):
            with self.subTest(command=command):
                rc, out, err = self.run_main(*argv)
                self.assertEqual(rc, 2, err)
                self.assertEqual(out, "")
                self.assertIn("invalid phase name", err)
                self.assertEqual(self.roadmap.read_bytes(), before)


class TestSelfTest(RoadmapCrudCase):
    def test_builtin_self_test_passes(self) -> None:
        self.assertEqual(roadmap_crud._self_test(), 0)


if __name__ == "__main__":
    unittest.main()
