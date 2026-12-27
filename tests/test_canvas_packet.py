"""Stdlib unittest suite for omp-plugin/scripts/canvas_packet.py.

Import by path via importlib. All fixtures live in TemporaryDirectory;
no network, no writes outside temp dirs.
Run: python3 -m unittest tests.test_canvas_packet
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
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "canvas_packet.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("canvas_packet_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


canvas_packet = _load()

CLEAN = {
    "kind": "pr-review",
    "files": [
        {"path": "b.py", "summary": "second file"},
        {"path": "a.py", "summary": "first file"},
    ],
    "comments": [
        {"file": "./a.py", "line": 3, "severity": "Warning", "body": "check this"},
    ],
    "verdict": "approve",
}
NORMALISED = {
    "kind": "pr-review",
    "files": [
        {"path": "a.py", "summary": "first file"},
        {"path": "b.py", "summary": "second file"},
    ],
    "comments": [
        {"file": "a.py", "line": 3, "severity": "warning", "body": "check this"},
    ],
    "verdict": "approve",
}


class CanvasPacketCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"
        self.root.mkdir(parents=True)

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_json(self, rel: str, data: object) -> Path:
        return self.write(rel, json.dumps(data))

    def run_main(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = canvas_packet.main(argv)
        return code, out.getvalue(), err.getvalue()

    def write_surface(self, rel: str, name: str, headings: Sequence[str], extra_key: str | None = None) -> Path:
        fm = f"name: {name}\n"
        if extra_key:
            fm += f"{extra_key}: true\n"
        fm += "description: test skill\n"
        body = "".join(f"## {h}\n" for h in headings)
        return self.write(rel, f"---\n{fm}---\n# Title\n\n{body}")


class TestCleanRoundTrip(CanvasPacketCase):
    def test_clean_packet_normalises_and_round_trips(self) -> None:
        packet = canvas_packet.build_packet(CLEAN)
        self.assertEqual(packet, NORMALISED)
        self.assertNotIn("findings", packet)
        # An emitted packet fed back in is unchanged (findings recomputed).
        self.assertEqual(canvas_packet.build_packet(packet), packet)
        self.assertEqual(json.loads(json.dumps(packet)), packet)

    def test_clean_packet_through_cli_exit_0(self) -> None:
        packet_path = self.write_json("packet.json", CLEAN)
        code, out, err = self.run_main(["--packet-file", str(packet_path)])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out), NORMALISED)

    def test_docs_kind_with_null_line_and_null_verdict(self) -> None:
        packet = canvas_packet.build_packet(
            {
                "kind": "docs",
                "files": [{"path": "guide.md", "summary": "guide"}],
                "comments": [{"file": "guide.md", "line": None, "severity": "Note", "body": "see refs"}],
                "verdict": None,
            }
        )
        self.assertEqual(packet["comments"][0]["line"], None)
        self.assertEqual(packet["comments"][0]["severity"], "note")
        self.assertNotIn("findings", packet)


class TestDanglingRef(CanvasPacketCase):
    DANGLING = {
        "kind": "pr-review",
        "files": [{"path": "a.py", "summary": "first"}],
        "comments": [{"file": "missing.py", "line": 1, "severity": "info", "body": "boo"}],
        "verdict": "comment",
    }

    def test_dangling_ref_finding(self) -> None:
        packet = canvas_packet.build_packet(self.DANGLING)
        self.assertEqual(len(packet["findings"]), 1)
        finding = packet["findings"][0]
        self.assertEqual(finding["id"], "canvas/dangling-ref")
        self.assertEqual(finding["refs"], ["missing.py"])
        self.assertEqual(canvas_packet.find_dangling_refs(packet), ["missing.py"])

    def test_dangling_ref_cli_exit_1(self) -> None:
        packet_path = self.write_json("packet.json", self.DANGLING)
        code, out, _ = self.run_main(["--packet-file", str(packet_path)])
        self.assertEqual(code, 1)
        payload = json.loads(out)
        self.assertEqual(payload["findings"][0]["id"], "canvas/dangling-ref")
        self.assertEqual(payload["files"], self.DANGLING["files"])


class TestDuplicateSurface(CanvasPacketCase):
    FIRST = canvas_packet.SURFACE_PATHS[0]
    SECOND = canvas_packet.SURFACE_PATHS[1]

    def test_same_name_different_headings_reports_duplicate(self) -> None:
        self.write_surface(self.FIRST, "pr-review-canvas", ["Gather the diff", "Tone and content"])
        self.write_surface(self.SECOND, "pr-review-canvas", ["1. Fetch PR data"], extra_key="disable-model-invocation")
        findings = canvas_packet.check_duplicate_surface(self.root)
        self.assertEqual(len(findings), 1)
        finding = findings[0]
        self.assertEqual(finding["id"], "canvas/duplicate-surface")
        self.assertEqual(finding["name"], "pr-review-canvas")
        self.assertEqual(finding["surfaces"], [self.FIRST, self.SECOND])
        self.assertIn("gather-the-diff", finding["only_in_first"])
        self.assertIn("disable-model-invocation", finding["only_in_second"])
        self.assertIn("name", finding["common_fields"])
        # No winner is picked.
        self.assertNotIn("winner", finding)

    def test_duplicate_surface_cli_exit_1(self) -> None:
        self.write_surface(self.FIRST, "pr-review-canvas", ["Gather the diff"])
        self.write_surface(self.SECOND, "pr-review-canvas", ["Fetch PR data"])
        code, out, _ = self.run_main(["--repo", str(self.root), "--check-duplicate-surface"])
        self.assertEqual(code, 1)
        payload = json.loads(out)
        self.assertEqual(payload["findings"][0]["id"], "canvas/duplicate-surface")
        self.assertIn("gather-the-diff", payload["findings"][0]["only_in_first"])

    def test_different_names_no_duplicate_finding(self) -> None:
        self.write_surface(self.FIRST, "pr-review-canvas", ["Gather the diff"])
        self.write_surface(self.SECOND, "other-canvas", ["Fetch PR data"])
        self.assertEqual(canvas_packet.check_duplicate_surface(self.root), [])
        code, out, _ = self.run_main(["--repo", str(self.root), "--check-duplicate-surface"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"findings": []})

    def test_missing_surface_is_error(self) -> None:
        self.write_surface(self.FIRST, "pr-review-canvas", ["Gather the diff"])
        with self.assertRaises(ValueError):
            canvas_packet.check_duplicate_surface(self.root)


class TestInvalidInput(CanvasPacketCase):
    def test_unknown_kind_rejected(self) -> None:
        with self.assertRaises(ValueError):
            canvas_packet.validate_packet({**CLEAN, "kind": "slides"})

    def test_unknown_key_rejected_via_cli_exit_2_no_stdout(self) -> None:
        packet_path = self.write_json("packet.json", {**CLEAN, "extra": 1})
        code, out, err = self.run_main(["--packet-file", str(packet_path)])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("E-INPUT", err)

    def test_conflicting_duplicate_file_rejected(self) -> None:
        bad = {
            "kind": "docs",
            "files": [{"path": "a.md", "summary": "one"}, {"path": "./a.md", "summary": "two"}],
            "comments": [],
            "verdict": None,
        }
        with self.assertRaises(ValueError):
            canvas_packet.validate_packet(bad)


class TestSelfTest(CanvasPacketCase):
    def test_self_test_returns_0(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(canvas_packet._self_test(), 0)


if __name__ == "__main__":
    unittest.main()
