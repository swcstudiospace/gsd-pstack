"""Stdlib unittest suite for omp-plugin/scripts/memory_bridge.py.

Import by path via importlib. All fixtures live in TemporaryDirectory;
no network, no writes outside temp dirs.
Run: python3 -m unittest discover -s tests
"""

import contextlib
import hashlib
import importlib.util
import json
import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "memory_bridge.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("memory_bridge_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


memory_bridge = _load()


class MemoryBridgeCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_full_tree(self) -> None:
        self.write(".planning/STATE.md", "# State\n\nstate body\n")
        self.write(".planning/ROADMAP.md", "# Roadmap\n\nroadmap body\n")
        self.write(".gsd/memory/a-recall.md", "recall body\n")
        self.write(".gsd/memory/b-recall.md", "recall body\n")
        self.write(".planning/mempalace-notes.md", "mempalace pointer\n")


class TestHappyPath(MemoryBridgeCase):
    def test_build_brief_contains_sections_in_fixed_order(self) -> None:
        self.write_full_tree()
        brief = memory_bridge.build_brief(self.root)
        self.assertTrue(brief.startswith("# Memory brief\n"))
        positions = [
            brief.index(".planning/STATE.md"),
            brief.index(".planning/ROADMAP.md"),
            brief.index(".gsd/memory/a-recall.md"),
            brief.index(".planning/mempalace-notes.md"),
        ]
        self.assertEqual(positions, sorted(positions))
        digest12 = hashlib.sha256(b"# State\n\nstate body\n").hexdigest()[:12]
        self.assertIn(f"sha256:{digest12}", brief)

    def test_byte_identical_twice(self) -> None:
        self.write_full_tree()
        self.assertEqual(
            memory_bridge.build_brief(self.root),
            memory_bridge.build_brief(self.root),
        )

    def test_main_out_file_byte_identical_twice(self) -> None:
        self.write_full_tree()
        out1 = Path(self._tmp.name) / "brief1.md"
        out2 = Path(self._tmp.name) / "brief2.md"
        self.assertEqual(
            memory_bridge.main(["--repo", str(self.root), "--out", str(out1)]), 0
        )
        self.assertEqual(
            memory_bridge.main(["--repo", str(self.root), "--out", str(out2)]), 0
        )
        self.assertEqual(out1.read_bytes(), out2.read_bytes())
        self.assertEqual(
            out1.read_text(encoding="utf-8"),
            memory_bridge.build_brief(self.root),
        )

    def test_collect_sources_reports_no_missing_on_full_tree(self) -> None:
        self.write_full_tree()
        sources, missing_required, missing_optional = memory_bridge.collect_sources(
            self.root
        )
        self.assertEqual(missing_required, [])
        # Both optional patterns matched files in the full tree.
        self.assertEqual(missing_optional, [])
        self.assertEqual(
            [s.rel for s in sources],
            [
                ".planning/STATE.md",
                ".planning/ROADMAP.md",
                ".gsd/memory/a-recall.md",
                ".gsd/memory/b-recall.md",
                ".planning/mempalace-notes.md",
            ],
        )


class TestDedupe(MemoryBridgeCase):
    def test_identical_memory_files_yield_one_section_first_wins(self) -> None:
        self.write_full_tree()
        brief = memory_bridge.build_brief(self.root)
        recall_hash12 = hashlib.sha256(b"recall body\n").hexdigest()[:12]
        self.assertEqual(brief.count(f"sha256:{recall_hash12}"), 1)
        self.assertIn("a-recall.md", brief)
        self.assertNotIn("b-recall.md", brief)
        self.assertEqual(brief.count("\n## "), 4)

    def test_dedupe_function_direct(self) -> None:
        a = memory_bridge.Source(rel="a.md", digest="aa", text="one")
        b = memory_bridge.Source(rel="b.md", digest="aa", text="one copy")
        c = memory_bridge.Source(rel="c.md", digest="bb", text="two")
        self.assertEqual(memory_bridge.dedupe([a, b, c]), [a, c])
        self.assertEqual(memory_bridge.dedupe([]), [])

    def test_optional_copy_of_required_content_dropped(self) -> None:
        self.write(".planning/STATE.md", "shared body\n")
        self.write(".planning/ROADMAP.md", "roadmap body\n")
        self.write(".gsd/memory/copy.md", "shared body\n")
        brief = memory_bridge.build_brief(self.root)
        self.assertNotIn("copy.md", brief)
        self.assertEqual(brief.count("shared body"), 1)


class TestCheckAndMissingRequired(MemoryBridgeCase):
    def test_check_empty_tree_exit_1_naming_missing(self) -> None:
        self.root.mkdir(parents=True)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = memory_bridge.run_check(self.root)
        self.assertEqual(code, 1)
        text = out.getvalue()
        self.assertIn("MISSING .planning/STATE.md", text)
        self.assertIn("MISSING .planning/ROADMAP.md", text)
        self.assertIn("SKIP .gsd/memory/*.md", text)
        self.assertIn("SKIP .planning/mempalace*", text)

    def test_main_check_empty_exit_1_ok_exit_0(self) -> None:
        self.root.mkdir(parents=True)
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            self.assertEqual(
                memory_bridge.main(["--repo", str(self.root), "--check"]), 1
            )
        self.write_full_tree()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(
                memory_bridge.main(["--repo", str(self.root), "--check"]), 0
            )

    def test_check_ok_exit_0_lists_required_ok(self) -> None:
        self.write_full_tree()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = memory_bridge.run_check(self.root)
        self.assertEqual(code, 0)
        self.assertIn("OK .planning/STATE.md", out.getvalue())
        self.assertNotIn("MISSING", out.getvalue())

    def test_build_brief_missing_required_raises_file_not_found(self) -> None:
        self.root.mkdir(parents=True)
        with self.assertRaises(FileNotFoundError) as ctx:
            memory_bridge.build_brief(self.root)
        message = str(ctx.exception)
        self.assertIn(".planning/STATE.md", message)
        self.assertIn(".planning/ROADMAP.md", message)

    def test_build_brief_partial_missing_names_only_absent(self) -> None:
        self.write(".planning/STATE.md", "state\n")
        with self.assertRaises(FileNotFoundError) as ctx:
            memory_bridge.build_brief(self.root)
        message = str(ctx.exception)
        self.assertIn(".planning/ROADMAP.md", message)
        self.assertNotIn(".planning/STATE.md", message)

    def test_main_missing_required_returns_1_not_raise(self) -> None:
        self.root.mkdir(parents=True)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = memory_bridge.main(["--repo", str(self.root)])
        self.assertEqual(code, 1)
        self.assertIn("MISSING", err.getvalue())
        self.assertIn(".planning/STATE.md", err.getvalue())


class TestEdges(MemoryBridgeCase):
    def test_optional_patterns_missing_reported_but_brief_still_builds(self) -> None:
        self.write(".planning/STATE.md", "state\n")
        self.write(".planning/ROADMAP.md", "roadmap\n")
        _, missing_required, missing_optional = memory_bridge.collect_sources(self.root)
        self.assertEqual(missing_required, [])
        self.assertEqual(
            missing_optional, [".gsd/memory/*.md", ".planning/mempalace*"]
        )
        self.assertIn("state\n", memory_bridge.build_brief(self.root))

    def test_body_without_trailing_newline_gets_one(self) -> None:
        self.write(".planning/STATE.md", "state no newline")
        self.write(".planning/ROADMAP.md", "roadmap\n")
        brief = memory_bridge.build_brief(self.root)
        self.assertIn("state no newline\n\n## .planning/ROADMAP.md", brief)

    def test_empty_required_file_counts_as_present(self) -> None:
        self.write(".planning/STATE.md", "")
        self.write(".planning/ROADMAP.md", "roadmap\n")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(memory_bridge.run_check(self.root), 0)
        brief = memory_bridge.build_brief(self.root)
        empty_hash12 = hashlib.sha256(b"").hexdigest()[:12]
        self.assertIn(f"## .planning/STATE.md sha256:{empty_hash12}", brief)

    def test_self_test_returns_0(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(memory_bridge._self_test(), 0)


class TestCapsule(MemoryBridgeCase):
    def write_capsule_tree(self) -> None:
        self.write(
            ".planning/STATE.md",
            "# State\n\n"
            "where_we_are: Phase 14 crossovers in progress\n"
            "next_action: Implement the capsule mode\n"
            "- open_loops: Wire the registry row\n"
            "evidence_refs: .planning/ROADMAP.md, .gsd/memory/capsule.md\n",
        )
        self.write(".planning/ROADMAP.md", "# Roadmap\n\n- [ ] Ship phase 14\n")
        self.write(
            ".gsd/memory/capsule.md",
            "# Capsule\n\n## Learnings\n"
            "- Always cite evidence files (source_ref: .planning/STATE.md)\n"
            "- Transcript mining is unreliable (source_ref: transcript)\n"
            "- Use deterministic sorted output\n",
        )
        self.write(
            ".gsd/memory/reflect-notes.md",
            "# Reflect\n\n## Learnings\n- Prefer file inputs over transcript access\n",
        )

    def test_capsule_shape_and_evidence_refs_resolve(self) -> None:
        self.write_capsule_tree()
        payload = memory_bridge.build_capsule(self.root)
        self.assertNotIn("findings", payload)
        self.assertEqual(set(payload), {"capsule", "learnings"})
        capsule = payload["capsule"]
        self.assertEqual(
            set(capsule),
            {"where_we_are", "open_loops", "next_action", "evidence_refs"},
        )
        self.assertEqual(capsule["where_we_are"], "Phase 14 crossovers in progress")
        self.assertEqual(capsule["next_action"], "Implement the capsule mode")
        self.assertEqual(
            capsule["open_loops"], ["Wire the registry row", "Ship phase 14"]
        )
        self.assertEqual(capsule["evidence_refs"], sorted(capsule["evidence_refs"]))
        for ref in capsule["evidence_refs"]:
            self.assertTrue((self.root / ref).is_file(), ref)
        self.assertIn(".planning/STATE.md", capsule["evidence_refs"])
        self.assertIn(".gsd/memory/capsule.md", capsule["evidence_refs"])

    def test_capsule_learnings_source_refs_resolve_or_unverified(self) -> None:
        self.write_capsule_tree()
        payload = memory_bridge.build_capsule(self.root)
        by_fact = {row["fact"]: row["source_ref"] for row in payload["learnings"]}
        self.assertEqual(by_fact["Always cite evidence files"], ".planning/STATE.md")
        self.assertEqual(by_fact["Transcript mining is unreliable"], "unverified")
        self.assertEqual(
            by_fact["Prefer file inputs over transcript access"], "unverified"
        )
        self.assertEqual(
            by_fact["Use deterministic sorted output"], ".gsd/memory/capsule.md"
        )
        for row in payload["learnings"]:
            self.assertEqual(set(row), {"fact", "source_ref"})
            if row["source_ref"] != "unverified":
                self.assertTrue((self.root / row["source_ref"]).is_file(), row)

    def test_capsule_cli_json_stdout_and_out_file(self) -> None:
        import subprocess

        self.write_capsule_tree()
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--repo", str(self.root), "--capsule"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload, memory_bridge.build_capsule(self.root))
        out = Path(self._tmp.name) / "capsule.json"
        self.assertEqual(
            memory_bridge.main(
                ["--repo", str(self.root), "--capsule", "--out", str(out)]
            ),
            0,
        )
        self.assertEqual(json.loads(out.read_text(encoding="utf-8")), payload)
        self.assertTrue(out.read_text(encoding="utf-8").endswith("\n"))

    def test_capsule_dangling_refs_are_findings_never_emitted(self) -> None:
        self.write_capsule_tree()
        self.write(
            ".gsd/memory/bad.md",
            "evidence_refs: .planning/MISSING.md, .planning/STATE.md\n\n"
            "## Learnings\n- A claim (source_ref: .planning/GONE.md)\n",
        )
        payload = memory_bridge.build_capsule(self.root)
        refs = payload["capsule"]["evidence_refs"]
        self.assertNotIn(".planning/MISSING.md", refs)
        self.assertNotIn(".planning/GONE.md", refs)
        finding_refs = {finding["ref"] for finding in payload["findings"]}
        self.assertEqual(finding_refs, {".planning/GONE.md", ".planning/MISSING.md"})
        for finding in payload["findings"]:
            self.assertEqual(finding["id"], "capsule/dangling-ref")
            self.assertEqual(finding["source"], ".gsd/memory/bad.md")
        claim = [r for r in payload["learnings"] if r["fact"] == "A claim"][0]
        self.assertEqual(claim["source_ref"], "unverified")
        with contextlib.redirect_stdout(io.StringIO()):
            code = memory_bridge.main(["--repo", str(self.root), "--capsule"])
        self.assertEqual(code, 1)

    def test_capsule_memory_only_tree_and_determinism(self) -> None:
        self.write(
            ".gsd/memory/only.md",
            "## Where we are\nMemory-only capsule works\n\n"
            "## Open loops\n- Finish the fixture\n\n"
            "## Next action\nRun the capsule test\n\n"
            "## Learnings\n- File inputs only\n",
        )
        first = memory_bridge.build_capsule(self.root)
        second = memory_bridge.build_capsule(self.root)
        self.assertEqual(first, second)
        self.assertEqual(first["capsule"]["where_we_are"], "Memory-only capsule works")
        self.assertEqual(first["capsule"]["open_loops"], ["Finish the fixture"])
        self.assertEqual(first["capsule"]["next_action"], "Run the capsule test")
        self.assertEqual(first["capsule"]["evidence_refs"], [".gsd/memory/only.md"])
        self.assertEqual(
            first["learnings"],
            [{"fact": "File inputs only", "source_ref": ".gsd/memory/only.md"}],
        )


if __name__ == "__main__":
    unittest.main()
