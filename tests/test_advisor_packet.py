"""Stdlib unittest suite for omp-plugin/scripts/advisor_packet.py.

Import by path via importlib. All fixtures live in TemporaryDirectory;
no network, no writes outside temp dirs, target code is never executed.
Run: python3 -m unittest tests.test_advisor_packet
"""

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "advisor_packet.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("advisor_packet_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


advisor_packet = _load()

BRIEFING = {
    "decision_point": "ship the change?",
    "evidence_refs": ["evidence.md"],
    "open_options": ["ship", "hold"],
    "done_claim": "change is complete",
}
VERDICT = {
    "recommendation": "proceed",
    "risks": ["untested edge"],
    "next_local_step": "run the packet tests",
}


class AdvisorPacketCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"
        self.root.mkdir(parents=True)
        self.write("evidence.md", "evidence body\n")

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
            code = advisor_packet.main(argv)
        return code, out.getvalue(), err.getvalue()


class TestCompletePacket(AdvisorPacketCase):
    def test_complete_fixture_round_trips_json_unchanged(self) -> None:
        packet = advisor_packet.assemble_packet(BRIEFING, self.root, VERDICT)
        self.assertEqual(json.loads(json.dumps(packet)), packet)
        self.assertEqual(
            packet,
            {"briefing": BRIEFING, "findings": [], "verdict": VERDICT},
        )

    def test_full_packet_file_round_trips_through_cli(self) -> None:
        packet_path = self.write_json(
            "packet.json", {"briefing": BRIEFING, "verdict": VERDICT}
        )
        code, out, _ = self.run_main(
            ["--repo", str(self.root), "--briefing-file", str(packet_path)]
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            json.loads(out),
            {"briefing": BRIEFING, "findings": [], "verdict": VERDICT},
        )

    def test_no_supplied_verdict_stays_null_without_findings(self) -> None:
        packet = advisor_packet.assemble_packet(BRIEFING, self.root)
        self.assertIsNone(packet["verdict"])
        self.assertEqual(packet["findings"], [])

    def test_verdict_file_passthrough_when_refs_resolve(self) -> None:
        briefing_path = self.write_json("briefing.json", BRIEFING)
        verdict_path = self.write_json("verdict.json", VERDICT)
        code, out, _ = self.run_main(
            [
                "--repo",
                str(self.root),
                "--briefing-file",
                str(briefing_path),
                "--verdict-file",
                str(verdict_path),
            ]
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["verdict"], VERDICT)

    def test_wrapped_verdict_file_unwraps(self) -> None:
        verdict_path = self.write_json("verdict.json", {"verdict": VERDICT})
        packet = advisor_packet.assemble_packet(
            BRIEFING,
            self.root,
            advisor_packet._verdict_from_file(verdict_path),
        )
        self.assertEqual(packet["verdict"], VERDICT)

    def test_flags_assemble_briefing(self) -> None:
        code, out, _ = self.run_main(
            [
                "--repo",
                str(self.root),
                "--decision-point",
                "ship the change?",
                "--evidence-ref",
                "evidence.md",
                "--open-option",
                "ship",
                "--done-claim",
                "change is complete",
            ]
        )
        self.assertEqual(code, 0)
        packet = json.loads(out)
        self.assertEqual(packet["briefing"]["evidence_refs"], ["evidence.md"])
        self.assertEqual(packet["briefing"]["open_options"], ["ship"])
        self.assertIsNone(packet["verdict"])

    def test_absolute_evidence_ref_resolves(self) -> None:
        briefing = dict(BRIEFING, evidence_refs=[str(self.root / "evidence.md")])
        packet = advisor_packet.assemble_packet(briefing, self.root, VERDICT)
        self.assertEqual(packet["findings"], [])
        self.assertEqual(packet["verdict"], VERDICT)


class TestDanglingRefFailsClosed(AdvisorPacketCase):
    def test_dangling_ref_drops_verdict_and_records_finding(self) -> None:
        briefing = dict(BRIEFING, evidence_refs=["evidence.md", "gone.md"])
        packet = advisor_packet.assemble_packet(briefing, self.root, VERDICT)
        self.assertIsNone(packet["verdict"])
        self.assertEqual(len(packet["findings"]), 1)
        finding = packet["findings"][0]
        self.assertEqual(finding["id"], "advisor/evidence-missing")
        self.assertEqual(finding["refs"], ["gone.md"])

    def test_dangling_ref_cli_exits_1_with_fail_closed_packet(self) -> None:
        briefing = dict(BRIEFING, evidence_refs=["gone.md"])
        briefing_path = self.write_json("briefing.json", briefing)
        verdict_path = self.write_json("verdict.json", VERDICT)
        code, out, _ = self.run_main(
            [
                "--repo",
                str(self.root),
                "--briefing-file",
                str(briefing_path),
                "--verdict-file",
                str(verdict_path),
            ]
        )
        self.assertEqual(code, 1)
        packet = json.loads(out)
        self.assertIsNone(packet["verdict"])
        self.assertEqual(packet["findings"][0]["id"], "advisor/evidence-missing")

    def test_missing_refs_sorted_and_deduplicated(self) -> None:
        briefing = dict(
            BRIEFING, evidence_refs=["z-gone.md", "a-gone.md", "z-gone.md"]
        )
        packet = advisor_packet.assemble_packet(briefing, self.root, VERDICT)
        self.assertEqual(
            packet["findings"][0]["refs"], ["a-gone.md", "z-gone.md"]
        )

    def test_directory_ref_counts_as_missing(self) -> None:
        (self.root / "dirref").mkdir()
        briefing = dict(BRIEFING, evidence_refs=["dirref"])
        packet = advisor_packet.assemble_packet(briefing, self.root, VERDICT)
        self.assertIsNone(packet["verdict"])
        self.assertEqual(packet["findings"][0]["refs"], ["dirref"])

    def test_empty_evidence_refs_fails_closed(self) -> None:
        briefing = dict(BRIEFING, evidence_refs=[])
        packet = advisor_packet.assemble_packet(briefing, self.root, VERDICT)
        self.assertIsNone(packet["verdict"])
        self.assertEqual(packet["findings"][0]["id"], "advisor/evidence-missing")
        self.assertEqual(packet["findings"][0]["refs"], [])


class TestInvalidInput(AdvisorPacketCase):
    def test_missing_decision_point_rejected(self) -> None:
        briefing = {k: v for k, v in BRIEFING.items() if k != "decision_point"}
        with self.assertRaises(ValueError):
            advisor_packet.assemble_packet(briefing, self.root)

    def test_unknown_briefing_key_rejected(self) -> None:
        with self.assertRaises(ValueError):
            advisor_packet.assemble_packet(
                dict(BRIEFING, surprise="x"), self.root
            )

    def test_malformed_verdict_rejected(self) -> None:
        with self.assertRaises(ValueError):
            advisor_packet.assemble_packet(
                BRIEFING, self.root, {"recommendation": "proceed"}
            )

    def test_malformed_verdict_file_cli_exits_2_without_packet(self) -> None:
        briefing_path = self.write_json("briefing.json", BRIEFING)
        verdict_path = self.write_json("verdict.json", {"recommendation": "x"})
        code, out, err = self.run_main(
            [
                "--repo",
                str(self.root),
                "--briefing-file",
                str(briefing_path),
                "--verdict-file",
                str(verdict_path),
            ]
        )
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("error", json.loads(err))

    def test_no_briefing_source_exits_2(self) -> None:
        code, out, err = self.run_main(["--repo", str(self.root)])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("error", json.loads(err))

    def test_missing_briefing_file_exits_2(self) -> None:
        code, out, _ = self.run_main(
            [
                "--repo",
                str(self.root),
                "--briefing-file",
                str(self.root / "nope.json"),
            ]
        )
        self.assertEqual(code, 2)
        self.assertEqual(out, "")


class TestSelfTest(AdvisorPacketCase):
    def test_self_test_returns_0(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(advisor_packet._self_test(), 0)


if __name__ == "__main__":
    unittest.main()
