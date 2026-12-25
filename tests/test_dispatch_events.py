"""Stdlib unittest suite for omp-plugin/scripts/dispatch_events.py.

Every test runs against a temp repo with an injected clock: no network, no
wall-clock dependence, no writes outside temp dirs.

Run: python3 -m unittest tests.test_dispatch_events
"""

import importlib.util
import io
import json
import os
import random
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Sequence
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from typing import Any, NoReturn, cast
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "omp-plugin" / "scripts"
MODULE_PATH = SCRIPTS / "dispatch_events.py"


def _load(name: str, filename: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


de = _load("dispatch_events_under_test", "dispatch_events.py")

# Secret-looking canaries are assembled at runtime so no source line carries
# a literal credential assignment or private-key header (secret scanners).
_PW = "pass" + "word"
_PK_BEGIN = "-----BEGIN RSA " + "PRIVATE KEY-----"
_PK_END = "-----END RSA " + "PRIVATE KEY-----"

FIXED = datetime(2026, 12, 16, 12, 0, 0, tzinfo=timezone.utc)
ENVELOPE_KEYS = {"schema_version", "event_id", "run_id", "seq", "type", "ts",
                 "unit_id", "subcommand", "workbook", "workbooks",
                 "record_id", "duration_ms", "error", "detail"}


def clock() -> datetime:
    return FIXED


def ev(seq: int, type_: str, unit_id: str | None = None, run_id: str="r1",
       **extra: object) -> dict[str, Any]:
    base: dict[str, Any] = {"schema_version": 1, "event_id": f"{run_id}:{seq}",
            "run_id": run_id, "seq": seq, "type": type_,
            "ts": "2026-12-16T12:00:00Z", "unit_id": unit_id,
            "subcommand": None, "workbook": None, "record_id": None,
            "duration_ms": None, "error": None, "detail": None}
    base.update(extra)
    return base


def comparable(model: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in model.items() if k != "duplicates"}


class TempRepoCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()

    def events_dir(self) -> Path:
        path = self.repo / ".gsd" / "_events"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def write_log(self, run_id: str, lines: Sequence[object], tail: str="") -> Path:
        path = self.events_dir() / f"{run_id}.jsonl"
        text = "".join(
            (line if isinstance(line, str) else json.dumps(line)) + "\n"
            for line in lines)
        path.write_text(text + tail, encoding="utf-8")
        return path

    def raw_lines(self, run_id: str) -> list[bytes]:
        path = cast(Path, de.log_path(self.repo, run_id))
        return path.read_bytes().split(b"\n")


class EnvelopeCase(TempRepoCase):
    def test_exact_field_set_types_and_encoding(self) -> None:
        em = de.Emitter(self.repo, "r1", clock=clock)
        ok = em.emit(
            "unit.failed", unit_id="u1", subcommand="alpha-fix",
            workbook="docs/a.md", record_id="run-20261216-ab12",
            duration_ms=42, error={"code": "gate.fail", "summary": "boom"},
            bogus="dropped", detail=None)
        self.assertTrue(ok)
        raw = de.log_path(self.repo, "r1").read_bytes()
        self.assertTrue(raw.endswith(b"\n"))
        line = raw.decode("ascii").rstrip("\n")
        obj = json.loads(line)
        self.assertEqual(set(obj), ENVELOPE_KEYS)
        self.assertEqual(line, json.dumps(obj, sort_keys=True,
                                          separators=(",", ":")))
        self.assertEqual(obj["schema_version"], 1)
        self.assertEqual(obj["event_id"], "r1:1")
        self.assertEqual(obj["run_id"], "r1")
        self.assertEqual(obj["seq"], 1)
        self.assertEqual(obj["type"], "unit.failed")
        self.assertEqual(obj["ts"], "2026-12-16T12:00:00Z")
        self.assertEqual(obj["unit_id"], "u1")
        self.assertEqual(obj["subcommand"], "alpha-fix")
        self.assertEqual(obj["workbook"], "docs/a.md")
        self.assertEqual(obj["record_id"], "run-20261216-ab12")
        self.assertEqual(obj["duration_ms"], 42)
        self.assertEqual(obj["error"], {"code": "gate.fail",
                                        "summary": "boom"})
        self.assertIsNone(obj["detail"])

    def test_run_events_carry_all_keys_with_nulls(self) -> None:
        self.assertTrue(de.emit(self.repo, "r1", "run.started",
                                detail={"units": 3}, unit_id="u9"))
        obj = json.loads(self.raw_lines("r1")[0])
        self.assertEqual(set(obj), ENVELOPE_KEYS)
        self.assertIsNone(obj["unit_id"])
        self.assertEqual(obj["detail"], {"units": 3})

    def test_allowlist_drops_unknown_fields(self) -> None:
        self.assertTrue(de.emit(self.repo, "r1", "unit.bound", unit_id="u1",
                                **{_PW: "hunter2"}, extra={"a": 1},
                                schema_version=9, seq=99, event_id="x:1"))
        raw = de.log_path(self.repo, "r1").read_bytes()
        obj = json.loads(raw)
        self.assertEqual(set(obj), ENVELOPE_KEYS)
        self.assertEqual((obj["seq"], obj["schema_version"],
                          obj["event_id"]), (1, 1, "r1:1"))
        self.assertNotIn(b"hunter2", raw)

    def test_error_code_summary_kwargs_build_the_error(self) -> None:
        self.assertTrue(de.emit(self.repo, "r1", "unit.failed",
                                unit_id="u1", error_code="gate.fail",
                                error_summary="nope"))
        obj = json.loads(self.raw_lines("r1")[0])
        self.assertEqual(obj["error"], {"code": "gate.fail",
                                        "summary": "nope"})

    def test_detail_for_join_totals_roundtrips(self) -> None:
        detail = {"succeeded": 1, "failed": 2, "parked": 0, "pending": 3}
        self.assertTrue(de.emit(self.repo, "r1", "run.finished",
                                detail=detail))
        self.assertEqual(json.loads(self.raw_lines("r1")[0])["detail"],
                         detail)
        for bad in ({"units": True}, {"units": -1}, {"units": 1, "x": 2},
                    {"succeeded": 1}, [1], "units"):
            self.assertFalse(de.emit(self.repo, "r2", "run.started",
                                     detail=bad), bad)


class SanitiseCase(TempRepoCase):
    def test_secrets_and_repo_paths_never_reach_the_log(self) -> None:
        secrets = ["sk-" + "A1b2C3d4E5f6G7h8I9j0",
                   "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1",
                   "xoxb-" + "1234567890-abcdef",
                   "AKIA" + "ABCDEFGHIJKLMNOP",
                   "Bear" + "er ey" + "JhbGciOi.payload.sig",
                   _PW + "=hunter2",
                   "api_key: s3cr3tvalue",
                   _PK_BEGIN + "\nMIIEpAIBAAKCAQEA\n"
                   + _PK_END]
        summary = (f"failed in {self.repo}/src/x.py: "
                   + " | ".join(secrets))
        self.assertTrue(de.emit(self.repo, "r1", "unit.failed",
                                unit_id="u1",
                                error={"code": "gate.fail",
                                       "summary": summary}))
        raw = de.log_path(self.repo, "r1").read_bytes()
        for needle in ("sk-A1b2", "ghp_a1B2", "xoxb-1234", "AKIAABCD",
                       "eyJhbGci", "hunter2", "s3cr3tvalue", "MIIEpAIB",
                       str(self.repo)):
            self.assertNotIn(needle.encode(), raw, needle)
        summary_out = json.loads(raw)["error"]["summary"]
        self.assertIn("[REDACTED]", summary_out)
        self.assertIn("src/x.py", summary_out)

    def test_fine_grained_pat_is_redacted(self) -> None:
        secret = "github_" + "pat_" + "A1b2C3d4E5" * 4
        self.assertTrue(de.emit(self.repo, "r1", "unit.failed", unit_id="u1",
                                error={"code": "c",
                                       "summary": f"push failed {secret}"}))
        out = json.loads(self.raw_lines("r1")[0])["error"]["summary"]
        self.assertEqual(out, "push failed [REDACTED]")

    def test_bearer_token_with_unusual_characters_is_fully_redacted(self) -> None:
        token = "A1b2C3d4E5" * 3 + "|tail" + "Secret%3D"
        self.assertTrue(de.emit(self.repo, "r1", "unit.failed", unit_id="u1",
                                error={"code": "c",
                                       "summary": "Bear" + "er " + token}))
        out = json.loads(self.raw_lines("r1")[0])["error"]["summary"]
        self.assertEqual(out, "[REDACTED]")

    def test_quoted_bearer_value_with_spaces_is_fully_redacted(self) -> None:
        for value in ('"abc def"', "'abc def'", '"abc def'):
            with self.subTest(value=value):
                self.assertNotIn("def", de._clean_text(
                    "Bear" + "er " + value, 200))

    def test_multi_line_private_key_body_is_redacted(self) -> None:
        body = "\n".join(("MIIEowIBAAKCAQEA0Zx9", "c2VjcmV0Ym9keWxpbmU0"))
        for block in (f"{_PK_BEGIN}\n{body}\n{_PK_END}", f"{_PK_BEGIN}\n{body}"):
            with self.subTest(terminated=block.endswith(_PK_END)):
                out = de._clean_text(f"load failed: {block}", 200)
                self.assertEqual(out, "load failed: [REDACTED]")

    def test_secret_straddling_the_clip_boundary_is_fully_redacted(self) -> None:
        secret = "sk-" + "Z9y8X7w6V5u4T3s2R1q0"
        summary = "a" * 190 + secret
        self.assertTrue(de.emit(self.repo, "r1", "unit.failed",
                                unit_id="u1",
                                error={"code": "c", "summary": summary}))
        out = json.loads(self.raw_lines("r1")[0])["error"]["summary"]
        self.assertNotIn("sk-", out)
        self.assertLessEqual(len(out), 200)

    def test_control_characters_are_neutralised(self) -> None:
        self.assertTrue(de.emit(
            self.repo, "r1", "unit.failed", unit_id="u1",
            error={"code": "c", "summary": "a\x00b\x1b[31m\nc\x7fd\x85e\tf"}))
        raw = de.log_path(self.repo, "r1").read_bytes()
        self.assertNotIn(b"\x1b", raw)
        self.assertNotIn(b"\\u001b", raw)
        self.assertEqual(raw.count(b"\n"), 1)
        out = json.loads(raw)["error"]["summary"]
        self.assertEqual(out, "a?b?[31m?c?d?e?f")

    def test_summary_is_clipped_to_200(self) -> None:
        self.assertTrue(de.emit(self.repo, "r1", "unit.failed",
                                unit_id="u1",
                                error={"code": "c", "summary": "x" * 10 ** 6}))
        out = json.loads(self.raw_lines("r1")[0])["error"]["summary"]
        self.assertEqual(out, "x" * 200)

    def test_non_ascii_summary_stays_within_the_line_cap(self) -> None:
        self.assertTrue(de.emit(self.repo, "r1", "unit.failed",
                                unit_id="u1",
                                error={"code": "c", "summary": "\U0001f600" * 500}))
        raw = de.log_path(self.repo, "r1").read_bytes()
        self.assertLessEqual(len(raw), de.MAX_LINE_BYTES)
        out = json.loads(raw)["error"]["summary"]
        self.assertEqual(out, "\U0001f600" * 200)


class RefusalCase(TempRepoCase):
    def test_invalid_type_ids_and_values_return_false_and_write_nothing(self) -> None:
        cases = [
            ("r1", "nope", {}),
            ("r1", None, {}),
            ("r1", ["unit.bound"], {"unit_id": "u1"}),
            ("r1", 5, {}),
            ("", "run.started", {}),
            ("bad id", "run.started", {}),
            ("../x", "run.started", {}),
            ("a" * 82, "run.started", {}),
            ("r1\n", "run.started", {}),
            (None, "run.started", {}),
            (5, "run.started", {}),
            ("r1", "unit.bound", {}),
            ("r1", "unit.bound", {"unit_id": "U1"}),
            ("r1", "unit.bound", {"unit_id": 5}),
            ("r1", "unit.bound", {"unit_id": "u1\n"}),
            ("r1", "unit.bound", {"unit_id": "u" * 42}),
            ("r1", "unit.bound", {"unit_id": "u1", "subcommand": ["x"]}),
            ("r1", "unit.bound", {"unit_id": "u1", "subcommand": "Bad Cmd"}),
            ("r1", "unit.bound", {"unit_id": "u1", "workbook": 5}),
            ("r1", "unit.bound", {"unit_id": "u1", "workbook": "/etc/passwd"}),
            ("r1", "unit.bound", {"unit_id": "u1", "workbook": "../x.md"}),
            ("r1", "unit.bound", {"unit_id": "u1", "workbook": "a/../b.md"}),
            ("r1", "unit.bound", {"unit_id": "u1", "workbook": "a\0b"}),
            ("r1", "unit.bound", {"unit_id": "u1", "workbook": "w" * 201}),
            ("r1", "unit.bound", {"unit_id": "u1", "workbook": ""}),
            ("r1", "unit.bound", {"unit_id": "u1", "record_id": {}}),
            ("r1", "unit.bound", {"unit_id": "u1", "record_id": "a b"}),
            ("r1", "unit.succeeded", {"unit_id": "u1", "duration_ms": True}),
            ("r1", "unit.succeeded", {"unit_id": "u1", "duration_ms": -1}),
            ("r1", "unit.succeeded", {"unit_id": "u1", "duration_ms": "5"}),
            ("r1", "unit.succeeded", {"unit_id": "u1", "duration_ms": 1.5}),
            ("r1", "unit.failed", {"unit_id": "u1", "error": "text"}),
            ("r1", "unit.failed", {"unit_id": "u1", "error": {"code": 5}}),
            ("r1", "unit.failed", {"unit_id": "u1",
                                   "error": {"code": "BAD CODE"}}),
            ("r1", "unit.failed", {"unit_id": "u1",
                                   "error": {"code": "ok", "summary": 7}}),
            ("r1", "unit.failed", {"unit_id": "u1",
                                   "error_summary": "no code"}),
        ]
        for run_id, type_, fields in cases:
            with self.subTest(run_id=run_id, type=type_, fields=fields):
                self.assertIs(de.emit(self.repo, run_id, type_, **fields),
                              False)
        self.assertFalse((self.repo / ".gsd").exists())

    def test_workbook_with_dotdot_inside_a_name_is_allowed(self) -> None:
        self.assertTrue(de.emit(self.repo, "r1", "unit.bound", unit_id="u1",
                                workbook="docs/a..b.md"))

    def test_odd_repo_values_do_not_raise(self) -> None:
        for repo in (None, 5, b"x", object()):
            self.assertFalse(de.emit(repo, "r1", "run.started"))
        self.assertFalse(de.emit(self.repo / "missing-repo", "r1",
                                 "run.started"))
        self.assertFalse((self.repo / "missing-repo").exists())

    def test_failing_clock_returns_false(self) -> None:
        def boom() -> NoReturn:
            raise RuntimeError("clock")
        self.assertFalse(de.Emitter(self.repo, "r1", clock=boom)
                         .emit("run.started"))
        self.assertFalse(de.Emitter(self.repo, "r1",
                                    clock=lambda: "noon").emit("run.started"))

    def test_naive_clock_is_treated_as_utc(self) -> None:
        em = de.Emitter(self.repo, "r1",
                        clock=lambda: datetime(2026, 1, 2, 3, 4, 5))
        self.assertTrue(em.emit("run.started"))
        self.assertEqual(json.loads(self.raw_lines("r1")[0])["ts"],
                         "2026-01-02T03:04:05Z")

    def test_events_dir_is_a_regular_file(self) -> None:
        (self.repo / ".gsd").mkdir()
        (self.repo / ".gsd" / "_events").write_text("not a dir")
        self.assertIs(de.emit(self.repo, "r1", "run.started"), False)
        self.assertEqual((self.repo / ".gsd" / "_events").read_text(),
                         "not a dir")

    def test_log_is_a_symlink(self) -> None:
        target = self.repo / "victim.txt"
        target.write_text("")
        (self.events_dir() / "r1.jsonl").symlink_to(target)
        self.assertIs(de.emit(self.repo, "r1", "run.started"), False)
        self.assertEqual(target.read_text(), "")

    def test_events_dir_and_gsd_symlinks_are_refused(self) -> None:
        elsewhere = self.repo / "elsewhere"
        elsewhere.mkdir()
        (self.repo / ".gsd").mkdir()
        (self.repo / ".gsd" / "_events").symlink_to(elsewhere)
        self.assertIs(de.emit(self.repo, "r1", "run.started"), False)
        self.assertEqual(list(elsewhere.iterdir()), [])
        (self.repo / ".gsd" / "_events").unlink()
        (self.repo / ".gsd").rmdir()
        (self.repo / ".gsd").symlink_to(elsewhere)
        self.assertIs(de.emit(self.repo, "r1", "run.started"), False)
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_log_is_a_directory(self) -> None:
        (self.events_dir() / "r1.jsonl").mkdir()
        self.assertIs(de.emit(self.repo, "r1", "run.started"), False)

    def test_oversize_event_is_dropped_not_truncated(self) -> None:
        with mock.patch.object(de, "MAX_LINE_BYTES", 100):
            self.assertIs(de.emit(self.repo, "r1", "run.started"), False)
        self.assertFalse(de.log_path(self.repo, "r1").exists())
        self.assertTrue(de.emit(self.repo, "r1", "run.started"))

    def test_log_at_the_read_cap_stops_accepting_events(self) -> None:
        path = self.events_dir() / "r1.jsonl"
        with open(path, "wb") as handle:
            handle.truncate(de.MAX_LOG_BYTES - 10)
        self.assertIs(de.emit(self.repo, "r1", "run.started"), False)
        self.assertEqual(path.stat().st_size, de.MAX_LOG_BYTES - 10)

    def test_os_error_returns_false(self) -> None:
        with mock.patch.object(de.os, "open", side_effect=PermissionError):
            self.assertIs(de.emit(self.repo, "r1", "run.started"), False)

    def test_missing_fcntl_still_writes(self) -> None:
        with mock.patch.object(de, "fcntl", None):
            self.assertTrue(de.emit(self.repo, "r1", "run.started"))
            self.assertTrue(de.emit(self.repo, "r1", "unit.bound",
                                    unit_id="u1"))
        self.assertEqual([e["seq"] for e in
                          de.read_log(self.repo, "r1")["events"]], [1, 2])


class SequenceCase(TempRepoCase):
    def test_seq_increases_across_two_emitters(self) -> None:
        a = de.Emitter(self.repo, "r1", clock=clock)
        b = de.Emitter(self.repo, "r1", clock=clock)
        for index in range(3):
            self.assertTrue(a.emit("unit.bound", unit_id=f"a{index}"))
            self.assertTrue(b.emit("unit.bound", unit_id=f"b{index}"))
        events = de.read_log(self.repo, "r1")["events"]
        self.assertEqual([e["seq"] for e in events], [1, 2, 3, 4, 5, 6])
        self.assertEqual([e["event_id"] for e in events],
                         [f"r1:{n}" for n in range(1, 7)])

    def test_runs_have_independent_sequences(self) -> None:
        self.assertTrue(de.emit(self.repo, "r1", "run.started"))
        self.assertTrue(de.emit(self.repo, "r1", "run.finished"))
        self.assertTrue(de.emit(self.repo, "r2", "run.started"))
        self.assertEqual(de.load_model(self.repo, "r2")["last_seq"], 1)
        self.assertEqual(de.load_model(self.repo, "r1")["last_seq"], 2)

    def test_seq_continues_past_the_tail_window(self) -> None:
        em = de.Emitter(self.repo, "r1", clock=clock)
        for index in range(400):
            self.assertTrue(em.emit("unit.bound", unit_id=f"u{index}",
                                    subcommand="alpha-fix",
                                    workbook="docs/some/long/path/a.md",
                                    record_id="run-20261216-abcdef12"))
        path = de.log_path(self.repo, "r1")
        self.assertGreater(path.stat().st_size, de.TAIL_BYTES)
        self.assertTrue(em.emit("run.finished"))
        self.assertEqual(de.load_model(self.repo, "r1")["last_seq"], 401)

    def test_full_parse_fallback_when_the_tail_has_no_valid_line(self) -> None:
        first = json.dumps(ev(7, "run.started"))
        path = self.events_dir() / "r1.jsonl"
        path.write_text(first + "\n" + "x" * 70000, encoding="ascii")
        self.assertTrue(de.emit(self.repo, "r1", "run.finished"))
        read = de.read_log(self.repo, "r1")
        self.assertEqual([e["seq"] for e in read["events"]], [7, 8])
        self.assertEqual(read["invalid_lines"], 1)

    def test_emit_after_a_truncated_line_isolates_it(self) -> None:
        good = json.dumps(ev(1, "run.started"))
        self.write_log("r1", [], tail=good + "\n" + '{"schema_version": 1, "ev')
        self.assertTrue(de.emit(self.repo, "r1", "run.finished"))
        read = de.read_log(self.repo, "r1")
        self.assertEqual([e["seq"] for e in read["events"]], [1, 2])
        self.assertEqual(read["invalid_lines"], 1)

    def test_four_processes_get_unique_contiguous_seq_and_no_torn_lines(self) -> None:
        script = (
            "import importlib.util, sys\n"
            "spec = importlib.util.spec_from_file_location('de', sys.argv[1])\n"
            "m = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(m)\n"
            "r = [m.emit(sys.argv[2], 'fan1', 'unit.started',\n"
            "            unit_id='w%s-%d' % (sys.argv[3], i), subcommand='alpha-fix')\n"
            "     for i in range(5)]\n"
            "sys.exit(0 if all(r) else 1)\n")
        procs = [subprocess.Popen([sys.executable, "-c", script,
                                   str(MODULE_PATH), str(self.repo), str(n)])
                 for n in range(4)]
        self.assertEqual([p.wait(timeout=120) for p in procs], [0, 0, 0, 0])
        raw = de.log_path(self.repo, "fan1").read_bytes()
        lines = raw.split(b"\n")
        self.assertEqual(lines.pop(), b"")
        parsed = [json.loads(line) for line in lines]
        self.assertEqual(sorted(e["seq"] for e in parsed), list(range(1, 21)))
        self.assertEqual(len({e["event_id"] for e in parsed}), 20)
        model = de.load_model(self.repo, "fan1")
        self.assertEqual((model["events_seen"], model["last_seq"],
                          model["gaps"], model["invalid_lines"]),
                         (20, 20, [], 0))


class ReaderCase(TempRepoCase):
    def test_absent_log(self) -> None:
        out = de.read_log(self.repo, "r1")
        self.assertEqual(out, {"events": [], "invalid_lines": 0,
                               "error": None, "exists": False})
        self.events_dir()
        self.assertFalse(de.read_log(self.repo, "r1")["exists"])

    def test_invalid_run_id(self) -> None:
        out = de.read_log(self.repo, "../etc")
        self.assertTrue(out["error"])
        self.assertEqual(out["events"], [])
        self.assertIsNone(de.log_path(self.repo, "../etc"))

    def test_truncated_final_line_is_counted_invalid(self) -> None:
        self.write_log("r1", [ev(1, "run.started")], tail='{"schema_vers')
        out = de.read_log(self.repo, "r1")
        self.assertEqual(len(out["events"]), 1)
        self.assertEqual(out["invalid_lines"], 1)
        self.assertIsNone(out["error"])
        self.assertTrue(out["exists"])

    def test_non_object_lines_are_invalid_and_blank_lines_ignored(self) -> None:
        self.write_log("r1", [ev(1, "run.started"), "[1, 2]", '"text"',
                              "42", "garbage", "", "   "])
        out = de.read_log(self.repo, "r1")
        self.assertEqual(len(out["events"]), 1)
        self.assertEqual(out["invalid_lines"], 4)

    def test_invalid_utf8_does_not_raise(self) -> None:
        path = self.events_dir() / "r1.jsonl"
        path.write_bytes(b'\xff\xfe garbage\n{"a": "\xff"}\n')
        out = de.read_log(self.repo, "r1")
        self.assertIsNone(out["error"])
        self.assertEqual(out["invalid_lines"], 1)
        self.assertEqual(len(out["events"]), 1)

    def test_symlink_is_refused(self) -> None:
        target = self.repo / "other.jsonl"
        target.write_text(json.dumps(ev(1, "run.started")) + "\n")
        (self.events_dir() / "r1.jsonl").symlink_to(target)
        out = de.read_log(self.repo, "r1")
        self.assertTrue(out["error"])
        self.assertEqual(out["events"], [])

    def test_symlinked_events_dir_is_refused(self) -> None:
        elsewhere = self.repo / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / "r1.jsonl").write_text(
            json.dumps(ev(1, "run.started")) + "\n")
        (self.repo / ".gsd").mkdir()
        (self.repo / ".gsd" / "_events").symlink_to(elsewhere)
        out = de.read_log(self.repo, "r1")
        self.assertTrue(out["error"])
        self.assertEqual(out["events"], [])

    def test_directory_is_refused(self) -> None:
        (self.events_dir() / "r1.jsonl").mkdir()
        out = de.read_log(self.repo, "r1")
        self.assertTrue(out["error"])
        self.assertEqual(out["events"], [])

    def test_cap_is_enforced(self) -> None:
        path = self.events_dir() / "r1.jsonl"
        with open(path, "wb") as handle:
            handle.truncate(4 * 1024 * 1024 + 1)
        out = de.read_log(self.repo, "r1")
        self.assertEqual(out["error"], "log exceeds 4 MiB cap")
        self.assertEqual(out["events"], [])
        self.assertTrue(out["exists"])
        model = de.load_model(self.repo, "r1")
        self.assertEqual(model["state"], "error")

    def test_exactly_at_the_cap_is_read(self) -> None:
        path = self.events_dir() / "r1.jsonl"
        line = json.dumps(ev(1, "run.started")) + "\n"
        with open(path, "wb") as handle:
            handle.write(line.encode())
            handle.truncate(4 * 1024 * 1024)
        out = de.read_log(self.repo, "r1")
        self.assertIsNone(out["error"])
        self.assertEqual(len(out["events"]), 1)


class ReducerCase(unittest.TestCase):
    def reduce(self, events: Sequence[object], **kw: object) -> dict[str, Any]:
        model: dict[str, Any] = de.reduce_events("r1", events, **kw)
        return model

    def test_state_table(self) -> None:
        self.assertEqual(self.reduce([])["state"], "empty")
        live = [ev(1, "run.started"), ev(2, "unit.bound", "u1"),
                ev(3, "unit.started", "u1")]
        model = self.reduce(live)
        self.assertEqual(model["state"], "live")
        self.assertEqual(model["counts"]["running"], 1)
        self.assertTrue(model["started"])
        self.assertFalse(model["finished"])
        done = live + [ev(4, "unit.succeeded", "u1"),
                       ev(5, "run.finished")]
        self.assertEqual(self.reduce(done)["state"], "complete")
        unfinished = live + [ev(4, "run.finished")]
        model = self.reduce(unfinished)
        self.assertEqual(model["state"], "partial")
        self.assertTrue(model["problems"])
        gap = [ev(1, "run.started"), ev(2, "unit.bound", "u1"),
               ev(4, "unit.started", "u1")]
        model = self.reduce(gap)
        self.assertEqual((model["state"], model["gaps"]),
                         ("partial", [[3, 3]]))
        self.assertIn("missing seq 3", model["problems"])
        self.assertEqual(self.reduce(live, invalid_lines=2)["state"],
                         "partial")
        self.assertEqual(self.reduce(live, read_error="boom")["state"],
                         "error")
        self.assertEqual(self.reduce([], read_error="boom")["state"],
                         "error")

    def test_parked_and_failed_units_do_not_block_complete(self) -> None:
        events = [ev(1, "run.started"), ev(2, "unit.parked", "u1"),
                  ev(3, "unit.bound", "u2"), ev(4, "unit.started", "u2"),
                  ev(5, "unit.failed", "u2",
                     error={"code": "gate.fail", "summary": "x"}),
                  ev(6, "run.finished")]
        model = self.reduce(events)
        self.assertEqual(model["state"], "complete")
        self.assertEqual(model["counts"], {"pending": 0, "running": 0,
                                           "succeeded": 0, "failed": 1,
                                           "parked": 1})

    def test_gaps_ranges_and_leading_gap(self) -> None:
        events = [ev(3, "run.started"), ev(4, "unit.bound", "u1"),
                  ev(8, "unit.started", "u1"), ev(9, "unit.succeeded", "u1")]
        model = self.reduce(events)
        self.assertEqual(model["gaps"], [[1, 2], [5, 7]])
        self.assertEqual(model["last_seq"], 9)
        self.assertEqual(model["problems"][:2],
                         ["missing seq 1-2", "missing seq 5-7"])

    def test_orphan_unit_events(self) -> None:
        events = [ev(1, "run.started"), ev(2, "unit.started", "u1"),
                  ev(3, "run.finished")]
        model = self.reduce(events)
        self.assertTrue(model["units"][0]["orphan"])
        self.assertEqual(model["state"], "partial")
        self.assertTrue(any("u1" in p for p in model["problems"]))
        bound = self.reduce([ev(1, "unit.bound", "u1"),
                             ev(2, "unit.started", "u1")])
        self.assertFalse(bound["units"][0]["orphan"])

    def test_newer_schema_version_is_ignored_and_flagged(self) -> None:
        only_new = self.reduce([ev(1, "run.started", schema_version=2)])
        self.assertEqual(only_new["state"], "error")
        self.assertTrue(only_new["unsupported_version"])
        self.assertEqual(only_new["events_seen"], 0)
        mixed = self.reduce([ev(1, "run.started"),
                             ev(2, "unit.bound", "u1", schema_version=2),
                             ev(3, "unit.bound", "u2")])
        self.assertEqual(mixed["state"], "partial")
        self.assertTrue(mixed["unsupported_version"])
        self.assertEqual([u["unit_id"] for u in mixed["units"]], ["u2"])
        self.assertEqual(mixed["events_seen"], 2)
        self.assertTrue(any("schema_version" in p for p in mixed["problems"]))

    def test_unknown_extra_fields_are_ignored(self) -> None:
        base = [ev(1, "run.started"), ev(2, "unit.bound", "u1"),
                ev(3, "unit.started", "u1")]
        extra = [dict(e, future={"nested": [1, 2]}, other="x") for e in base]
        self.assertEqual(self.reduce(extra), self.reduce(base))

    def test_last_seq_wins_per_unit_on_rejoin(self) -> None:
        events = [
            ev(1, "run.started"),
            ev(2, "unit.bound", "u1", subcommand="alpha-fix",
               workbook="docs/a.md", record_id="run-a"),
            ev(3, "unit.started", "u1", ts="2026-12-16T12:00:01Z"),
            ev(4, "unit.failed", "u1", ts="2026-12-16T12:00:02Z",
               error={"code": "gate.fail", "summary": "first try"},
               duration_ms=5),
            ev(5, "unit.started", "u1", ts="2026-12-16T12:00:03Z"),
            ev(6, "unit.succeeded", "u1", ts="2026-12-16T12:00:04Z",
               duration_ms=9),
            ev(7, "run.finished"),
        ]
        expected = {
            "unit_id": "u1", "status": "succeeded",
            "subcommand": "alpha-fix", "workbook": "docs/a.md",
            "workbooks": ["docs/a.md"],
            "steps": None,
            "record_id": "run-a", "error": None,
            "started_at": "2026-12-16T12:00:03Z",
            "ended_at": "2026-12-16T12:00:04Z", "duration_ms": 9,
            "last_seq": 6, "orphan": False}
        forward = self.reduce(events)
        self.assertEqual(forward["units"], [expected])
        self.assertEqual(forward["state"], "complete")
        self.assertEqual(self.reduce(list(reversed(events)))["units"],
                         [expected])

    def test_failed_unit_keeps_its_error(self) -> None:
        model = self.reduce([
            ev(1, "unit.bound", "u1"),
            ev(2, "unit.failed", "u1",
               error={"code": "gate.fail", "summary": "boom"})])
        unit = model["units"][0]
        self.assertEqual(unit["status"], "failed")
        self.assertEqual(unit["error"], {"code": "gate.fail",
                                         "summary": "boom"})
        self.assertEqual(unit["ended_at"], "2026-12-16T12:00:00Z")

    def test_units_sorted_by_unit_id(self) -> None:
        model = self.reduce([ev(1, "unit.bound", "zz"),
                             ev(2, "unit.bound", "aa"),
                             ev(3, "unit.bound", "mm")])
        self.assertEqual([u["unit_id"] for u in model["units"]],
                         ["aa", "mm", "zz"])

    def test_duplicates_are_counted_and_dropped(self) -> None:
        one = ev(1, "run.started")
        model = self.reduce([one, dict(one), dict(one),
                             ev(2, "unit.bound", "u1")])
        self.assertEqual(model["duplicates"], 2)
        self.assertEqual(model["events_seen"], 2)
        self.assertEqual(model["state"], "live")

    def test_conflicting_copies_resolve_deterministically(self) -> None:
        a = ev(2, "unit.bound", "u1", subcommand="alpha-fix")
        b = ev(2, "unit.bound", "u1", subcommand="beta-build")
        head = ev(1, "run.started")
        self.assertEqual(self.reduce([head, a, b]),
                         self.reduce([head, b, a]))

    def test_bad_events_are_ignored_and_described(self) -> None:
        good = ev(1, "run.started")
        bad = [
            None, "text", 5, [1],
            ev(2, "bogus"),
            ev(3, "unit.bound"),                      # no unit_id
            ev(4, "unit.bound", "BAD ID"),
            ev(5, "run.started", run_id="other"),     # foreign run
            ev(6, "run.started", event_id="r1:99"),   # mismatched id
            ev(True, "run.started"),                  # bool seq
            ev(0, "run.started"),
            ev(-3, "run.started"),
            ev(7, "run.started", schema_version=0),
            ev(8, "run.started", schema_version="1"),
            {k: v for k, v in ev(9, "run.started").items()
             if k != "schema_version"},
        ]
        model = self.reduce([good, *bad])
        self.assertEqual(model["events_seen"], 1)
        self.assertEqual(model["state"], "partial")
        self.assertEqual(model["units"], [])
        self.assertTrue(all("ignored" in p for p in model["problems"]))
        self.assertGreaterEqual(len(model["problems"]), 5)

    def test_problems_are_capped(self) -> None:
        bad = [ev(n, "bogus") for n in range(1, 31)]
        model = self.reduce(bad)
        self.assertEqual(model["state"], "empty")
        self.assertEqual(len(model["problems"]), 21)
        self.assertEqual(model["problems"][-1], "... and 10 more")
        with_good = self.reduce(bad + [ev(31, "run.started")])
        self.assertEqual(len(with_good["problems"]), 21)
        self.assertTrue(with_good["problems"][-1].startswith("... and "))

    def test_model_text_is_sanitised(self) -> None:
        model = self.reduce([
            ev(1, "unit.bound", "u1", workbook="docs/a\x1bb.md",
               ts="2026\x00-12"),
            ev(2, "unit.failed", "u1",
               error={"code": "gate.fail",
                      "summary": _PW + "=hunter2 \x1b[31mred"})])
        blob = json.dumps(model)
        self.assertNotIn("hunter2", blob)
        self.assertNotIn("\\u001b", blob)
        self.assertNotIn("\\u0000", blob)
        self.assertEqual(model["units"][0]["workbook"], "docs/a?b.md")

    def test_permutation_and_duplication_invariance(self) -> None:
        base = [ev(1, "run.started")]
        seq = 2
        for index in range(6):
            uid = f"u{index}"
            base.append(ev(seq, "unit.bound", uid, subcommand="alpha-fix",
                           workbook=f"docs/{index}.md"))
            base.append(ev(seq + 1, "unit.started", uid))
            final = "unit.succeeded" if index % 2 else "unit.failed"
            base.append(ev(seq + 2, final, uid, duration_ms=index,
                           error=None if index % 2 else
                           {"code": "gate.fail", "summary": "x"}))
            seq += 3
        base.append(ev(seq, "run.finished"))
        flawed = base[:5] + base[6:] + [
            ev(100, "bogus"), ev(101, "run.started", schema_version=3),
            {"junk": True}]
        for events in (base, flawed):
            reference = self.reduce(events, invalid_lines=1)
            for seed in range(8):
                rng = random.Random(seed)
                scrambled = list(events) + rng.sample(
                    events, rng.randint(1, len(events)))
                rng.shuffle(scrambled)
                got = self.reduce(scrambled, invalid_lines=1)
                self.assertEqual(comparable(got), comparable(reference))
        self.assertEqual(self.reduce(base + base[:3])["duplicates"], 3)
        self.assertEqual(self.reduce(base)["state"], "complete")
        self.assertEqual(self.reduce(flawed)["state"], "partial")

    def test_reducer_does_not_mutate_its_input(self) -> None:
        events = [ev(2, "unit.bound", "u1"), ev(1, "run.started")]
        snapshot = json.dumps(events)
        self.reduce(events)
        self.assertEqual(json.dumps(events), snapshot)


class LoadModelCase(TempRepoCase):
    def test_absent_log_is_empty_not_error(self) -> None:
        model = de.load_model(self.repo, "r1")
        self.assertEqual(model["state"], "empty")
        self.assertEqual(model["units"], [])

    def test_invalid_run_id_is_an_error_model(self) -> None:
        self.assertEqual(de.load_model(self.repo, "../x")["state"], "error")

    def test_real_emitter_round_trip(self) -> None:
        em = de.Emitter(self.repo, "r1", clock=clock)
        em.emit("run.started", detail={"units": 2})
        em.emit("unit.bound", unit_id="u1", subcommand="alpha-fix",
                workbook="docs/a.md", record_id="run-a")
        em.emit("unit.parked", unit_id="u2",
                error={"code": "no.match", "summary": "nothing fits"})
        em.emit("unit.started", unit_id="u1")
        em.emit("unit.succeeded", unit_id="u1", duration_ms=7)
        em.emit("run.finished", detail={"succeeded": 1, "failed": 0,
                                        "parked": 1, "pending": 0})
        model = de.load_model(self.repo, "r1")
        self.assertEqual(model["state"], "complete")
        self.assertEqual(model["events_seen"], 6)
        self.assertEqual(model["counts"]["succeeded"], 1)
        self.assertEqual(model["counts"]["parked"], 1)
        unit = model["units"][0]
        self.assertEqual((unit["subcommand"], unit["workbook"],
                          unit["record_id"], unit["duration_ms"]),
                         ("alpha-fix", "docs/a.md", "run-a", 7))
        self.assertEqual(model["units"][1]["error"]["code"], "no.match")


class LatestCase(TempRepoCase):
    def touch(self, name: str, mtime_ns: int) -> Path:
        path = self.events_dir() / name
        path.write_text("")
        os.utime(path, ns=(mtime_ns, mtime_ns))
        return path

    def test_none_without_logs(self) -> None:
        self.assertIsNone(de.latest_run_id(self.repo))
        self.events_dir()
        self.assertIsNone(de.latest_run_id(self.repo))

    def test_newest_by_mtime_then_name_descending(self) -> None:
        self.touch("a.jsonl", 100 * 10 ** 9)
        self.touch("b.jsonl", 200 * 10 ** 9)
        self.assertEqual(de.latest_run_id(self.repo), "b")
        self.touch("c.jsonl", 200 * 10 ** 9)
        self.assertEqual(de.latest_run_id(self.repo), "c")
        self.touch("a.jsonl", 300 * 10 ** 9)
        self.assertEqual(de.latest_run_id(self.repo), "a")

    def test_invalid_names_and_non_regular_entries_are_skipped(self) -> None:
        self.touch("good.jsonl", 100 * 10 ** 9)
        self.touch("bad name.jsonl", 999 * 10 ** 9)
        self.touch("notes.txt", 999 * 10 ** 9)
        self.touch(".hidden.jsonl", 999 * 10 ** 9)
        (self.events_dir() / "dir.jsonl").mkdir()
        (self.events_dir() / "link.jsonl").symlink_to(
            self.events_dir() / "good.jsonl")
        self.assertEqual(de.latest_run_id(self.repo), "good")

    def test_list_runs_empty_without_events_dir(self) -> None:
        self.assertEqual(de.list_runs(self.repo), [])
        self.assertEqual(de.list_runs(self.repo / "missing"), [])
        self.events_dir()
        self.assertEqual(de.list_runs(self.repo), [])

    def test_newest_first_with_name_descending_on_mtime_tie(self) -> None:
        self.touch("a.jsonl", 100 * 10 ** 9)
        self.touch("b.jsonl", 200 * 10 ** 9)
        self.touch("c.jsonl", 200 * 10 ** 9)
        self.touch("d.jsonl", 50 * 10 ** 9)
        self.assertEqual(de.list_runs(self.repo), ["c", "b", "a", "d"])
        self.assertEqual(de.latest_run_id(self.repo), "c")

    def test_limit_caps_and_nonpositive_or_non_int_is_empty(self) -> None:
        for index, name in enumerate("abc"):
            self.touch(f"{name}.jsonl", (index + 1) * 10 ** 9)
        self.assertEqual(de.list_runs(self.repo, 2), ["c", "b"])
        self.assertEqual(de.list_runs(self.repo, 1), ["c"])
        self.assertEqual(de.list_runs(self.repo, 99), ["c", "b", "a"])
        for bad in (0, -1, True, "2", 1.5, None):
            self.assertEqual(de.list_runs(self.repo, bad), [], bad)

    def test_ignores_non_runs_directories_symlinks_and_invalid_ids(self) -> None:
        self.touch("good.jsonl", 100 * 10 ** 9)
        self.touch("bad name.jsonl", 999 * 10 ** 9)
        self.touch("notes.txt", 999 * 10 ** 9)
        self.touch(".hidden.jsonl", 999 * 10 ** 9)
        (self.events_dir() / "dir.jsonl").mkdir()
        (self.events_dir() / "link.jsonl").symlink_to(
            self.events_dir() / "good.jsonl")
        self.assertEqual(de.list_runs(self.repo), ["good"])

    def test_symlinked_events_dir_is_refused(self) -> None:
        real = self.repo / "elsewhere"
        real.mkdir()
        (real / "x.jsonl").write_text("")
        (self.repo / ".gsd").mkdir()
        (self.repo / ".gsd" / "_events").symlink_to(real)
        self.assertEqual(de.list_runs(self.repo), [])


class CliCase(TempRepoCase):
    def run_main(self, *argv: str) -> tuple[object, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = de.main(list(argv))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_emit_then_show_latest(self) -> None:
        repo = str(self.repo)
        code, _, err = self.run_main(
            "--repo", repo, "emit", "r1", "unit.bound", "--unit-id", "u1",
            "--subcommand", "alpha-fix", "--workbook", "docs/a.md",
            "--duration-ms", "3")
        self.assertEqual((code, err), (0, ""))
        code, out, _ = self.run_main("--repo", repo, "show", "latest")
        model = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(model["run_id"], "r1")
        self.assertEqual(model["state"], "live")
        self.assertEqual(model["units"][0]["subcommand"], "alpha-fix")
        self.assertEqual(out, json.dumps(model, indent=2, sort_keys=True)
                         + "\n")

    def test_show_exit_codes(self) -> None:
        repo = str(self.repo)
        code, out, _ = self.run_main("--repo", repo, "show", "absent")
        self.assertEqual((code, json.loads(out)["state"]), (0, "empty"))
        self.write_log("gappy", [ev(1, "run.started", run_id="gappy"),
                                 ev(3, "run.finished", run_id="gappy")])
        code, out, _ = self.run_main("--repo", repo, "show", "gappy")
        self.assertEqual((code, json.loads(out)["state"]), (1, "partial"))
        self.write_log("done", [ev(1, "run.started", run_id="done"),
                                ev(2, "run.finished", run_id="done")])
        code, out, _ = self.run_main("--repo", repo, "show", "done")
        self.assertEqual((code, json.loads(out)["state"]), (0, "complete"))

    def test_show_latest_without_logs_and_invalid_id(self) -> None:
        repo = str(self.repo)
        code, out, err = self.run_main("--repo", repo, "show", "latest")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("error", json.loads(err))
        code, out, err = self.run_main("--repo", repo, "show", "../x")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("error", json.loads(err))

    def test_emit_failure_exits_one_with_json_error(self) -> None:
        repo = str(self.repo)
        code, _, err = self.run_main("--repo", repo, "emit", "r1", "nope")
        self.assertEqual(code, 1)
        self.assertIn("error", json.loads(err))
        code, _, err = self.run_main("--repo", repo, "emit", "r1",
                                     "unit.bound")
        self.assertEqual(code, 1)

    def test_usage_errors_exit_two_with_json(self) -> None:
        for argv in ([], ["--bogus"], ["show"], ["--rep", "x", "show", "a"],
                     ["emit", "r1", "run.started", "--duration-ms", "abc"],
                     ["--repo", "/nonexistent-dir-for-test", "show", "r1"]):
            with self.subTest(argv=argv):
                code, out, err = self.run_main(*argv)
                self.assertEqual(code, 2)
                self.assertIn("error", json.loads(err))
                self.assertNotIn("Traceback", err)

    def test_self_test_passes(self) -> None:
        code, out, _ = self.run_main("--self-test")
        self.assertEqual(code, 0, out)
        self.assertNotIn("FAIL", out)


class HardeningCase(TempRepoCase):
    def emit_summary(self, summary: str, run_id: str="r1") -> bytes:
        self.assertTrue(de.emit(self.repo, run_id, "unit.failed",
                                unit_id="u1",
                                error={"code": "c", "summary": summary}))
        path = cast(Path, de.log_path(self.repo, run_id))
        return path.read_bytes()

    def test_basic_authorization_credential_is_redacted(self) -> None:
        raw = self.emit_summary("req failed Authorization: Basic dXNlcjpwYXNz")
        self.assertNotIn(b"dXNlcjpwYXNz", raw)
        self.assertIn(b"[REDACTED]", raw)

    def test_jwt_is_redacted(self) -> None:
        jwt = ".".join(("eyJhbGciOiJIUzI1NiJ9", "eyJzdWIiOiIxMjM0NTY3ODkwIn0",
                        "dBjftJeZ4CVPmB92K27uhbUJU1p1r"))
        raw = self.emit_summary(f"rejected {jwt} by server")
        self.assertNotIn(b"eyJzdWIiOiIxMjM0NTY3ODkwIn0", raw)
        self.assertNotIn(b"dBjftJeZ4CVPmB92K27uhbUJU1p1r", raw)
        self.assertIn(b"rejected", raw)

    def test_quoted_values_are_fully_redacted(self) -> None:
        raw = self.emit_summary(
            _PW + ": 'hunter2 with spaces' and "
            '{"' + _PW + '": "hunter2secretvalue"} done')
        self.assertNotIn(b"hunter2", raw)
        self.assertNotIn(b"spaces", raw)
        self.assertIn(b"done", raw)

    def test_compound_key_names_are_redacted(self) -> None:
        raw = self.emit_summary(
            "aws_secret_access_key = wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY; "
            "client_secret=cs-value-91827; db_" + _PW + "=dbpw-value-55123")
        for needle in (b"wJalrXUtnFEMI", b"cs-value-91827", b"dbpw-value-55123"):
            self.assertNotIn(needle, raw)

    def test_url_userinfo_credentials_are_redacted_keeping_host(self) -> None:
        raw = self.emit_summary(
            "fetch https://user:hunter2@example.com/x failed", "r-pw")
        self.assertNotIn(b"hunter2", raw)
        self.assertIn(b"example.com", raw)
        raw = self.emit_summary("postgres://admin:hunter2@db:5432/x", "r-db")
        self.assertNotIn(b"hunter2", raw)
        self.assertIn(b"db:5432", raw)
        token = "a" * 24
        raw = self.emit_summary(f"https://{token}@example.com/p", "r-tok")
        self.assertNotIn(token.encode(), raw)
        self.assertIn(b"example.com", raw)

    def test_url_without_credentials_is_left_unchanged(self) -> None:
        for text in ("https://example.com/plain", "ssh://git@github.com/o/r"):
            raw = self.emit_summary(text, "r-plain")
            self.assertEqual(
                json.loads(raw.splitlines()[-1])["error"]["summary"], text)

    def test_secret_straddling_clip_boundary_is_redacted_again(self) -> None:
        secret = "sk-" + "Q1w2E3r4T5y6U7i8O9p0"
        raw = self.emit_summary("f" * 190 + secret)
        self.assertNotIn(b"sk-", raw)
        self.assertNotIn(b"Q1w2E3r4", raw)

    def test_secret_looking_identity_fields_are_refused(self) -> None:
        self.assertFalse(de.emit(self.repo, "r1", "unit.bound", unit_id="u1",
                                 subcommand="sk-" + "abcdefghijklmnopqrstuv"))
        self.assertFalse(de.emit(self.repo, "r1", "unit.bound", unit_id="u1",
                                 record_id="ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2"))
        self.assertFalse((self.repo / ".gsd" / "_events").exists())

    def test_unicode_format_characters_are_neutralised(self) -> None:
        raw = self.emit_summary(
            "a\u202eb\u2066c\u200bd\u061ce\ufeff\u2060f")
        for escaped in (b"\\u202e", b"\\u2066", b"\\u200b", b"\\u061c",
                        b"\\ufeff", b"\\u2060"):
            self.assertNotIn(escaped, raw)
        out = json.loads(raw)["error"]["summary"]
        self.assertEqual(out, "a?b?c?d?e??f")

    def test_hard_linked_log_is_refused_and_victim_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as other:
            victim = Path(other) / "victim.txt"
            victim.write_bytes(b"precious\n")
            target = self.events_dir() / "r1.jsonl"
            os.link(victim, target)
            self.assertFalse(de.emit(self.repo, "r1", "run.started"))
            self.assertEqual(victim.read_bytes(), b"precious\n")
            result = de.read_log(self.repo, "r1")
            self.assertEqual(result["error"], "log is not a regular file")
            self.assertEqual(result["events"], [])


class StepsCase(TempRepoCase):
    STEPS = [{"workbook": "docs/a.md", "ok": True},
             {"workbook": "docs/b.md", "ok": False}]

    def test_emit_valid_steps_writes_the_optional_key(self) -> None:
        self.assertTrue(de.emit(
            self.repo, "r1", "unit.failed", unit_id="u1", subcommand="t",
            workbooks=["docs/a.md", "docs/b.md"], steps=self.STEPS))
        obj = json.loads(self.raw_lines("r1")[0])
        self.assertEqual(set(obj), ENVELOPE_KEYS | {"steps"})
        self.assertEqual(obj["steps"], self.STEPS)

    def test_no_steps_keeps_the_exact_envelope_keys(self) -> None:
        self.assertTrue(de.emit(self.repo, "r1", "unit.succeeded",
                                unit_id="u1", subcommand="t",
                                workbook="docs/a.md"))
        obj = json.loads(self.raw_lines("r1")[0])
        self.assertEqual(set(obj), ENVELOPE_KEYS)
        self.assertNotIn("steps", obj)

    def test_invalid_steps_drop_the_event(self) -> None:
        too_many = [{"workbook": "docs/a.md", "ok": True}
                    for _ in range(de.MAX_WORKBOOKS + 1)]
        cases = [
            "not-a-list", [], ["docs/a.md"],
            [{"workbook": "docs/a.md"}],
            [{"workbook": "docs/a.md", "ok": True, "extra": 1}],
            [{"workbook": "../escape.md", "ok": True}],
            [{"workbook": "/abs.md", "ok": True}],
            [{"workbook": "", "ok": True}],
            [{"workbook": "docs/a.md", "ok": 1}],
            [{"workbook": "docs/a.md", "ok": 0}],
            [{"workbook": "docs/a.md", "ok": "true"}],
            too_many,
        ]
        for bad in cases:
            with self.subTest(steps=bad):
                self.assertFalse(de.emit(
                    self.repo, "r1", "unit.failed", unit_id="u1",
                    subcommand="t", steps=bad))
        self.assertEqual(de.load_model(self.repo, "r1")["units"], [])
        self.assertFalse(de.log_path(self.repo, "r1").exists())

    def test_reducer_ignores_invalid_steps_on_disk(self) -> None:
        self.write_log("r1", [ev(1, "unit.failed", "u1",
                                 steps=[{"workbook": "../x.md", "ok": True}])])
        unit = de.load_model(self.repo, "r1")["units"][0]
        self.assertIsNone(unit["steps"])

    def test_reducer_defaults_steps_to_none_and_merges_latest(self) -> None:
        plain = de.reduce_events("r1", [ev(1, "unit.bound", "u1")])
        self.assertIsNone(plain["units"][0]["steps"])
        events = [ev(1, "unit.bound", "u1"),
                  ev(2, "unit.failed", "u1", steps=self.STEPS)]
        model = de.reduce_events("r1", events)
        self.assertEqual(model["units"][0]["steps"], self.STEPS)
        self.assertEqual(de.reduce_events("r1", list(reversed(events))),
                         model)

    def test_max_size_steps_event_fits_the_line_budget(self) -> None:
        workbooks = [("p" * 180) + f"/{i:02d}.md" for i in range(1, 21)]
        steps = [{"workbook": wb, "ok": True} for wb in workbooks]
        self.assertTrue(de.emit(
            self.repo, "r1", "unit.succeeded", unit_id="u1", subcommand="t",
            workbooks=workbooks, steps=steps))
        line = de.log_path(self.repo, "r1").read_bytes().split(b"\n")[0]
        self.assertLessEqual(len(line), de.MAX_LINE_BYTES)
        self.assertEqual(
            json.loads(line.decode("ascii"))["steps"], steps)


if __name__ == "__main__":
    unittest.main()
