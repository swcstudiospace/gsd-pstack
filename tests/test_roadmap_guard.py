"""D-GUARD fixture battery (design-n5 §3, AC-GUARD-1, R-12).

Write subcommands refuse (exit 2, file byte-identical) whenever the
raw Progress checklist lists phases with no ``### Phase N:` heading.
Fixtures run only on temp copies; the real ``.planning/ROADMAP.md``
is read once to seed one copy and write verbs never target it.
"""

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "roadmap_crud.py"
REAL_ROADMAP = REPO_ROOT / ".planning" / "ROADMAP.md"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("roadmap_crud_guard", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


roadmap_crud = _load()

CANONICAL = """# ROADMAP - canonical fixture

## Milestone v1: Foundation

Progress:
- [x] Phase 1: Alpha setup
- [ ] Phase 2: Beta build
- [ ] Phase 3: Gamma ship

### Phase 1: Alpha setup

Goal: Alpha goal.

### Phase 2: Beta build

Goal: Beta goal.

### Phase 3: Gamma ship

Goal: Gamma goal.
"""

# Headings 1-3 only; Progress runs to 6 and a non-Milestone Programme
# block lists Phase 7. Syncing Progress from headings would drop 4-7.
CURRENT_SHAPE = """# ROADMAP - current-shape fixture

## Milestone v1: Foundation

Progress:
- [x] Phase 1: Alpha setup
- [ ] Phase 2: Beta build
- [ ] Phase 3: Gamma ship
- [ ] Phase 4: Delta drift
- [ ] Phase 5: Epsilon drift
- [ ] Phase 6: Zeta drift

### Phase 1: Alpha setup

Goal: Alpha goal.

### Phase 2: Beta build

Goal: Beta goal.

### Phase 3: Gamma ship

Goal: Gamma goal.

## Programme: Parallel workstream

- [ ] Phase 7: Programme-only phase
"""

WRITE_VERBS = [
    ("add", ["add", "--name", "New phase", "--write"]),
    ("insert", ["insert", "--num", "2", "--name", "Inserted phase", "--write"]),
    ("remove", ["remove", "--num", "2", "--write"]),
    ("rename", ["rename", "--num", "2", "--name", "Renamed phase", "--write"]),
]


class GuardCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"
        self.roadmap = self.root / ".planning" / "ROADMAP.md"
        self.roadmap.parent.mkdir(parents=True)

    def write_fixture(self, text: str) -> None:
        self.roadmap.write_text(text, encoding="utf-8", newline="\n")

    def run_main(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = roadmap_crud.main(["--repo", str(self.root), *argv])
        return rc, out.getvalue(), err.getvalue()

    def assert_refused(self, argv: Sequence[str], *needles: str) -> None:
        before = self.roadmap.read_bytes()
        rc, _out, err = self.run_main(*argv)
        self.assertEqual(rc, 2, f"{argv} err={err!r}")
        self.assertIn("D-GUARD", err)
        for needle in needles:
            self.assertIn(needle, err)
        self.assertEqual(self.roadmap.read_bytes(), before)


class TestCurrentShapeRefusal(GuardCase):
    def test_all_write_verbs_refused_byte_identical_and_list_ok(self) -> None:
        for verb, argv in WRITE_VERBS:
            with self.subTest(verb=verb):
                self.write_fixture(CURRENT_SHAPE)
                self.assert_refused(argv, "4", "5", "6", "7")
        rc, out, _err = self.run_main("list")
        self.assertEqual(rc, 0)
        model = json.loads(out)
        self.assertEqual([p["num"] for p in model["phases"]], [1, 2, 3])

    def test_dry_run_mutation_refused_too(self) -> None:
        self.write_fixture(CURRENT_SHAPE)
        self.assert_refused(["add", "--name", "New phase"], "4")


class TestRealRoadmapCopy(GuardCase):
    def test_real_shape_copy_refused_byte_identical(self) -> None:
        real_text = REAL_ROADMAP.read_text(encoding="utf-8")
        doc = roadmap_crud.parse_roadmap(real_text)
        parsed = {p.num for p in doc.all_phases()}
        missing = sorted(roadmap_crud._raw_progress_nums(real_text) - parsed)
        self.assertTrue(
            missing,
            "frozen fixture precondition: real ROADMAP must list "
            "Progress phases with no heading (D-GUARD current shape)",
        )
        self.roadmap.write_bytes(REAL_ROADMAP.read_bytes())
        for verb, argv in WRITE_VERBS:
            with self.subTest(verb=verb):
                self.assert_refused(argv, str(missing[0]))
        rc, _out, _err = self.run_main("list")
        self.assertEqual(rc, 0)


class TestCanonicalAllowed(GuardCase):
    def test_add_rename_insert_remove_succeed_and_resync(self) -> None:
        self.write_fixture(CANONICAL)
        rc, _out, err = self.run_main("add", "--name", "Delta new", "--write")
        self.assertEqual(rc, 0, err)
        text = self.roadmap.read_text(encoding="utf-8")
        self.assertIn("### Phase 4: Delta new", text)
        self.assertIn("- [ ] Phase 4: Delta new", text)

        self.write_fixture(CANONICAL)
        rc, _out, err = self.run_main(
            "rename", "--num", "2", "--name", "Beta renamed", "--write"
        )
        self.assertEqual(rc, 0, err)
        text = self.roadmap.read_text(encoding="utf-8")
        self.assertIn("### Phase 2: Beta renamed", text)
        self.assertIn("- [ ] Phase 2: Beta renamed", text)

        self.write_fixture(CANONICAL)
        rc, _out, err = self.run_main(
            "insert", "--num", "2", "--name", "Inserted", "--write"
        )
        self.assertEqual(rc, 0, err)
        text = self.roadmap.read_text(encoding="utf-8")
        self.assertIn("- [ ] Phase 2: Inserted", text)
        self.assertIn("### Phase 4: Gamma ship", text)

        self.write_fixture(CANONICAL)
        rc, _out, err = self.run_main("remove", "--num", "2", "--write")
        self.assertEqual(rc, 0, err)
        text = self.roadmap.read_text(encoding="utf-8")
        self.assertIn("### Phase 2: Gamma ship", text)
        self.assertNotIn("Beta build", text)


class TestEmptyDoc(GuardCase):
    def test_empty_list_ok_and_guard_silent_on_add(self) -> None:
        self.write_fixture("")
        rc, out, _err = self.run_main("list")
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["phases"], [])
        rc, _out, err = self.run_main("add", "--name", "First phase", "--write")
        self.assertEqual(rc, 0, err)
        self.assertIn(
            "### Phase 1: First phase",
            self.roadmap.read_text(encoding="utf-8"),
        )


class TestBypassBattery(GuardCase):
    def test_lowercase_progress_variant_refused(self) -> None:
        text = CANONICAL.replace(
            "- [ ] Phase 3: Gamma ship\n",
            "- [ ] Phase 3: Gamma ship\n- [ ] phase 16: Sneaky future\n",
        )
        self.write_fixture(text)
        self.assert_refused(["add", "--name", "New phase", "--write"], "16")

    def test_whitespace_and_checked_variants_refused(self) -> None:
        text = CANONICAL.replace(
            "- [ ] Phase 3: Gamma ship\n",
            "- [ ] Phase 3: Gamma ship\n"
            "-  [X]  Phase  16 : Sneaky future\n"
            "  - [x] Phase 17: Indented future\n",
        )
        self.write_fixture(text)
        self.assert_refused(["remove", "--num", "1", "--write"], "16", "17")

    def test_spoofed_high_heading_does_not_mask_progress_only(self) -> None:
        text = CANONICAL.replace(
            "- [ ] Phase 3: Gamma ship\n",
            "- [ ] Phase 3: Gamma ship\n"
            "- [ ] Phase 4: Delta drift\n"
            "- [ ] Phase 5: Epsilon drift\n",
        ) + "\n### Phase 99: Spoof heading\n\nGoal: Spoof.\n"
        self.write_fixture(text)
        self.assert_refused(["add", "--name", "New phase", "--write"], "4", "5")

    def test_fence_line_plus_real_progress_only_refused(self) -> None:
        text = CANONICAL.replace(
            "- [ ] Phase 3: Gamma ship\n",
            "- [ ] Phase 3: Gamma ship\n- [ ] Phase 4: Delta drift\n",
        ) + "\n```\n- [ ] Phase 50: Fenced example\n```\n"
        self.write_fixture(text)
        self.assert_refused(["add", "--name", "New phase", "--write"], "4")

    def test_direct_sync_progress_refused(self) -> None:
        for label, text in (
            ("current-shape", CURRENT_SHAPE),
            (
                "lowercase-variant",
                CANONICAL.replace(
                    "- [ ] Phase 3: Gamma ship\n",
                    "- [ ] Phase 3: Gamma ship\n- [ ] phase 16: Sneaky\n",
                ),
            ),
        ):
            with self.subTest(shape=label):
                doc = roadmap_crud.parse_roadmap(text)
                with self.assertRaises(roadmap_crud.RoadmapError) as caught:
                    roadmap_crud._sync_progress(doc)
                message = str(caught.exception)
                self.assertIn("D-GUARD", message)
                self.assertIn("16" if label.endswith("variant") else "4", message)


if __name__ == "__main__":
    unittest.main()
