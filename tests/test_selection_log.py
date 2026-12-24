"""Stdlib unittest suite for the suite_route selection API (P4).

Covers route_with_selection modes (explicit / ambiguous / autonomous /
fallback), append_selection_log JSONL byte-identity under a fixed clock,
and the additive --explain / --log CLI flags. Legacy route() behaviour is
asserted unchanged where the new API deliberately diverges (ties).

Import is by path via importlib (no package needed), mirroring
tests/test_suite_route.py. Run: python3 -m unittest discover -s tests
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
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "suite_route.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("suite_route_selection_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


suite_route = _load()

CLEAR_WINNER_TEXT = "Root-cause debugging with persistent state for this failing test"
# phase-undo is named bare; ralph-debug cues score higher under score_entry.
EXPLICIT_TEXT = "phase-undo root-cause debugging with persistent state reproduction fail"
# ralph-exec (\bunattended\b, 2) ties spec-sharpen (\bambiguous\b, 2).
TIE_TEXT = "unattended ambiguous"


class TestRouteWithSelection(unittest.TestCase):
    def test_explicit_name_beats_stronger_cue_match(self) -> None:
        self.assertEqual(suite_route.route(EXPLICIT_TEXT)[0]["entry"], "ralph-debug")
        self.assertGreater(
            suite_route.score_entry(EXPLICIT_TEXT, "ralph-debug"),
            suite_route.score_entry(EXPLICIT_TEXT, "phase-undo"),
        )
        result = suite_route.route_with_selection(EXPLICIT_TEXT)
        self.assertEqual(result["mode"], "explicit")
        self.assertEqual(result["entry"], "phase-undo")
        self.assertIn("explicit-name-wins", result["rationale"])
        self.assertEqual(result["candidates"], [])

    def test_explicit_name_match_is_case_insensitive(self) -> None:
        result = suite_route.route_with_selection(EXPLICIT_TEXT.upper())
        self.assertEqual(result["mode"], "explicit")
        self.assertEqual(result["entry"], "phase-undo")

    def test_tie_is_ambiguous_and_never_auto_picked(self) -> None:
        # Legacy route() breaks the tie by PRIORITY (spec-sharpen first).
        self.assertEqual(suite_route.route(TIE_TEXT)[0]["entry"], "spec-sharpen")
        result = suite_route.route_with_selection(TIE_TEXT)
        self.assertEqual(result["mode"], "ambiguous")
        self.assertIsNone(result["entry"])
        self.assertEqual(set(result["candidates"]), {"ralph-exec", "spec-sharpen"})
        self.assertEqual(result["scores"][0]["score"], result["scores"][1]["score"])
        self.assertGreaterEqual(
            result["scores"][0]["score"], suite_route.CONFIDENCE_THRESHOLD
        )

    def test_clear_winner_is_autonomous_with_margin_rationale(self) -> None:
        result = suite_route.route_with_selection(CLEAR_WINNER_TEXT)
        self.assertEqual(result["mode"], "autonomous")
        self.assertEqual(result["entry"], "ralph-debug")
        self.assertTrue(result["rationale"])
        self.assertIn("ralph-debug", result["rationale"])
        self.assertIn("margin", result["rationale"])
        self.assertLessEqual(len(result["scores"]), 3)
        self.assertEqual(result["scores"][0]["entry"], "ralph-debug")
        scores = [item["score"] for item in result["scores"]]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_below_threshold_is_fallback(self) -> None:
        for text in ("write a haiku about autumn rain", "", "   "):
            with self.subTest(text=repr(text)):
                result = suite_route.route_with_selection(text)
                self.assertEqual(result["mode"], "fallback")
                self.assertEqual(result["entry"], "fallback")
                self.assertLess(
                    result["scores"][0]["score"], suite_route.CONFIDENCE_THRESHOLD
                )

    def test_route_and_selection_agree_on_clear_winner(self) -> None:
        entry, score = suite_route.route(CLEAR_WINNER_TEXT)
        result = suite_route.route_with_selection(CLEAR_WINNER_TEXT)
        self.assertEqual(result["entry"], entry["entry"])
        self.assertEqual(result["scores"][0]["score"], score)

    def test_non_string_input_raises_type_error(self) -> None:
        with self.assertRaises(TypeError):
            suite_route.route_with_selection(None)
        with self.assertRaises(TypeError):
            suite_route.route_with_selection(123)


class TestAppendSelectionLog(unittest.TestCase):
    def test_append_twice_byte_identical_with_fixed_now_and_jsonl_parses(self) -> None:
        record = suite_route.route_with_selection(CLEAR_WINNER_TEXT)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "nested" / "deeper" / "selection-log.jsonl"
            written = suite_route.append_selection_log(path, record, now=1700000000)
            suite_route.append_selection_log(str(path), record, now=1700000000)
            raw = path.read_bytes()
            self.assertTrue(raw.endswith(b"\n"))
            lines = raw.splitlines()
            self.assertEqual(len(lines), 2)
            self.assertEqual(lines[0], lines[1])
            self.assertEqual(written["ts"], 1700000000)
            # Superseded pin replaced: the old assertion pinned the v1
            # suite-writer 6-key order (tool,entry,mode,rationale,
            # scores,ts). D-LOG (P30) made suite_route.append_selection_log
            # the sole writer emitting the canonical v2 15-key union in
            # SELECTION_LOG_KEYS order with schema_version=2, so the pin
            # now asserts that stronger shape (same byte-identity check,
            # plus the full canonical key order and version).
            self.assertEqual(list(written), suite_route.SELECTION_LOG_KEYS)
            self.assertEqual(written["schema_version"], 2)
            self.assertEqual(written["at"], "2023-11-14T22:13:20Z")
            for line in lines:
                obj = json.loads(line)
                self.assertEqual(list(obj), suite_route.SELECTION_LOG_KEYS)
                self.assertEqual(len(obj), 15)
                self.assertEqual(obj["schema_version"], 2)
                self.assertEqual(obj["at"], "2023-11-14T22:13:20Z")
                self.assertEqual(obj["tool"], "ralph-debug")
                self.assertEqual(obj["entry"], "ralph-debug")
                self.assertEqual(obj["mode"], "autonomous")
                self.assertTrue(obj["rationale"])
                self.assertEqual(obj["scores"][0]["entry"], "ralph-debug")
                self.assertEqual(obj["ts"], 1700000000)

    def test_append_accepts_callable_now_and_logs_ambiguous_entry_none(self) -> None:
        record = suite_route.route_with_selection(TIE_TEXT)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "selection-log.jsonl"
            suite_route.append_selection_log(path, record, now=lambda: 42.5)
            obj = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(list(obj), suite_route.SELECTION_LOG_KEYS)
            self.assertEqual(obj["schema_version"], 2)
            self.assertEqual(obj["ts"], 42.5)
            self.assertIsNone(obj["entry"])
            self.assertIsNone(obj["tool"])
            self.assertEqual(obj["mode"], "ambiguous")

    def test_append_rejects_non_dict_record(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "selection-log.jsonl"
            with self.assertRaises(TypeError):
                suite_route.append_selection_log(path, ["not-a-dict"], now=1)
            with self.assertRaises(TypeError):
                suite_route.append_selection_log(
                    path,
                    {"entry": "ralph-debug", "mode": "autonomous", "scores": ["x"]},
                    now=1,
                )
            self.assertFalse(path.exists())


class TestReadSelectionLog(unittest.TestCase):
    """Tolerant reader (D-LOG): v1 runner/suite lines normalise to the
    canonical 15-key shape, v2 passes through (unknown keys kept),
    blank lines are skipped, malformed lines raise naming the line."""

    # v1 runner shape (pre-D-LOG runner._append_selection_log): at-first.
    V1_RUNNER = {
        "at": "2023-01-01T00:00:00Z", "prompt": "do thing",
        "mode": "autonomous", "tool": "alpha-fix", "entry": None,
        "workbook": None, "score": 7, "cues_matched": ["cue:x"],
        "rivals": [], "rationale": "r", "run_id": "run-1",
    }
    # v1 suite shape (pre-D-LOG suite writer): tool,entry,...,ts.
    V1_SUITE = {
        "tool": "ralph-debug", "entry": "ralph-debug", "mode": "autonomous",
        "rationale": "r", "scores": [{"entry": "ralph-debug", "score": 9}],
        "ts": 1700000000,
    }

    def _write(self, td: str, *lines: str) -> Path:
        path = Path(td) / "selection-log.jsonl"
        path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
        return path

    def test_v1_runner_line_normalises_to_canonical(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = self._write(td, json.dumps(self.V1_RUNNER))
            (record,) = suite_route.read_selection_log(path)
        self.assertEqual(list(record), suite_route.SELECTION_LOG_KEYS)
        self.assertEqual(record["schema_version"], 1)
        self.assertIsNone(record["ts"])
        self.assertEqual(record["at"], "2023-01-01T00:00:00Z")
        self.assertEqual(record["tool"], "alpha-fix")
        self.assertIsNone(record["entry"])
        self.assertEqual(record["prompt"], "do thing")
        self.assertIsNone(record["effective_prompt"])
        self.assertEqual(record["score"], 7)
        self.assertEqual(record["cues_matched"], ["cue:x"])
        self.assertEqual(record["scores"], [])
        self.assertEqual(record["run_id"], "run-1")

    def test_v1_suite_line_ts_surfaces_as_at(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = self._write(td, json.dumps(self.V1_SUITE))
            (record,) = suite_route.read_selection_log(path)
        self.assertEqual(list(record), suite_route.SELECTION_LOG_KEYS)
        self.assertEqual(record["schema_version"], 1)
        self.assertEqual(record["ts"], 1700000000)
        # Legacy suite ts (epoch) surfaces as the ISO `at` field.
        self.assertEqual(record["at"], "2023-11-14T22:13:20Z")
        self.assertEqual(record["tool"], "ralph-debug")
        self.assertEqual(record["entry"], "ralph-debug")
        self.assertEqual(record["prompt"], "")
        self.assertIsNone(record["effective_prompt"])
        self.assertIsNone(record["score"])
        self.assertEqual(record["scores"], [{"entry": "ralph-debug", "score": 9}])
        self.assertIsNone(record["run_id"])

    def test_v2_passthrough_preserves_unknown_keys(self) -> None:
        record = suite_route.route_with_selection(CLEAR_WINNER_TEXT)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "selection-log.jsonl"
            written = suite_route.append_selection_log(path, record, now=1700000000)
            v2 = dict(written)
            v2["future_field"] = {"x": 1}
            path.write_text(json.dumps(v2) + "\n", encoding="utf-8")
            (got,) = suite_route.read_selection_log(path)
        self.assertEqual(
            list(got), suite_route.SELECTION_LOG_KEYS + ["future_field"]
        )
        for key in suite_route.SELECTION_LOG_KEYS:
            self.assertEqual(got[key], written[key], key)
        self.assertEqual(got["schema_version"], 2)
        self.assertEqual(got["future_field"], {"x": 1})

    def test_blank_lines_are_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = self._write(
                td, json.dumps(self.V1_SUITE), "", "   ", json.dumps(self.V1_RUNNER)
            )
            records = suite_route.read_selection_log(path)
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["tool"], "ralph-debug")
        self.assertEqual(records[1]["tool"], "alpha-fix")

    def test_malformed_line_raises_valueerror_naming_the_line(self) -> None:
        cases = [
            # (lines, 1-based physical line number of the bad line)
            ((json.dumps(self.V1_SUITE), "", "not json"), 3),
            (("[1, 2]",), 1),
            ((json.dumps(self.V1_SUITE), "{truncated"), 2),
        ]
        for lines, lineno in cases:
            with self.subTest(lineno=lineno, lines=lines):
                with tempfile.TemporaryDirectory() as td:
                    path = self._write(td, *lines)
                    with self.assertRaises(ValueError) as ctx:
                        suite_route.read_selection_log(path)
                self.assertIn(f"line {lineno}", str(ctx.exception))


class TestSelectionCli(unittest.TestCase):
    def _run(self, argv: list[str]) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = suite_route.main(argv)
        return code, out.getvalue()

    def test_explain_prints_selection_json(self) -> None:
        code, out = self._run(["--explain", CLEAR_WINNER_TEXT])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["mode"], "autonomous")
        self.assertEqual(payload["entry"], "ralph-debug")
        self.assertTrue(payload["rationale"])
        self.assertLessEqual(len(payload["scores"]), 3)

    def test_explain_ambiguous_exits_1_with_entry_none(self) -> None:
        code, out = self._run(["--explain", TIE_TEXT])
        self.assertEqual(code, 1)
        payload = json.loads(out)
        self.assertEqual(payload["mode"], "ambiguous")
        self.assertIsNone(payload["entry"])
        self.assertEqual(set(payload["candidates"]), {"ralph-exec", "spec-sharpen"})

    def test_explain_with_log_appends_jsonl(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "logs" / "selection-log.jsonl"
            code, out = self._run(["--explain", CLEAR_WINNER_TEXT, "--log", str(path)])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["entry"], "ralph-debug")
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            obj = json.loads(lines[0])
            self.assertEqual(obj["mode"], "autonomous")
            self.assertEqual(obj["entry"], "ralph-debug")
            self.assertIsInstance(obj["ts"], (int, float))

    def test_shape_with_log_appends_explicit_line_and_keeps_plain_output(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "selection-log.jsonl"
            code, out = self._run(["--shape", "ralph-debug", "--log", str(path)])
            self.assertEqual(code, 0)
            self.assertIn("entry=ralph-debug", out)
            obj = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(obj["mode"], "explicit")
            self.assertEqual(obj["entry"], "ralph-debug")
            self.assertEqual(obj["tool"], "ralph-debug")

    def test_explain_mutually_exclusive_with_shape_and_task_exits_2(self) -> None:
        for argv in (
            ["--explain", "some text", "--shape", "ralph-debug"],
            ["--explain", "some text", "positional task"],
        ):
            with self.subTest(argv=argv):
                with contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as ctx:
                        suite_route.main(argv)
                self.assertEqual(ctx.exception.code, 2)

    def test_log_without_selector_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as ctx:
                    suite_route.main(["--log", str(Path(td) / "selection-log.jsonl")])
            self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
