"""HITL queue persistence (v18 phase 76): validation, dedupe, answers, pause/resume."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "omp-plugin" / "scripts" / "hitl_queue.py"
spec = importlib.util.spec_from_file_location("hitl_queue_ut", SCRIPT)
assert spec is not None and spec.loader is not None
hq = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = hq
spec.loader.exec_module(hq)


def question(**over: object) -> dict[str, Any]:
    base: dict[str, Any] = {
        "scope": "phase:74-demo", "statement": "Which option?",
        "context": "need a decision", "recommended": "keep",
        "options": [
            {"key": "keep", "label": "Keep", "consequence": "no change"},
            {"key": "drop", "label": "Drop", "consequence": "data loss"},
        ],
    }
    base.update(over)
    return base


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def enq(self, q: dict[str, Any] | None = None, **kw: object) -> tuple[int, dict[str, Any]]:
        result: tuple[int, dict[str, Any]] = hq.enqueue(self.root, q if q is not None else question(**kw))
        return result


class ValidationTests(unittest.TestCase):
    def test_question_validation_rules(self) -> None:
        self.assertTrue(any("scope" in f for f in hq.validate_question(question(scope="nope"))))
        self.assertTrue(any("statement" in f for f in hq.validate_question(question(statement="x" * 501))))
        one = question(options=[{"key": "keep", "label": "Keep", "consequence": "c"}])
        self.assertTrue(any("2..8" in f for f in hq.validate_question(one)))
        many = question(options=[{"key": f"o{i}", "label": "L", "consequence": "c"}
                                 for i in range(9)])
        self.assertTrue(any("2..8" in f for f in hq.validate_question(many)))
        dup = question(options=[
            {"key": "keep", "label": "a", "consequence": "c"},
            {"key": "keep", "label": "b", "consequence": "c"}])
        self.assertTrue(any("duplicate option key" in f for f in hq.validate_question(dup)))
        self.assertTrue(any("recommended" in f
                            for f in hq.validate_question(question(recommended="other"))))
        bad_opt = question(options=[
            {"key": "keep", "label": "Keep"},
            {"key": "drop", "label": "Drop", "consequence": "c"}])
        self.assertTrue(any("must have exactly" in f
                            for f in hq.validate_question(bad_opt)))
        self.assertTrue(any("unknown key" in f
                            for f in hq.validate_question(question(bogus=1))))
        self.assertTrue(any("blocking" in f
                            for f in hq.validate_question(question(blocking="yes"))))
        self.assertTrue(any("context" in f
                            for f in hq.validate_question(question(context=123))))

    def test_trailing_newline_scope_and_option_keys_are_rejected(self) -> None:
        self.assertTrue(any("scope" in f
                            for f in hq.validate_question(
                                question(scope="phase:74-demo\n"))))
        bad = question(options=[
            {"key": "keep\n", "label": "a", "consequence": "c"},
            {"key": "drop", "label": "b", "consequence": "c"}])
        self.assertTrue(any("options[0].key" in f
                            for f in hq.validate_question(bad)))


class KeyTests(unittest.TestCase):
    def test_key_normalization_and_scope_sensitivity(self) -> None:
        opts = question()["options"]
        base = hq.question_key("phase:74-demo", "Which option?", opts)
        spaced = hq.question_key("phase:74-demo", "  Which   option?  ", opts)
        self.assertEqual(base, spaced)
        self.assertEqual(base, hq.question_key("phase:74-demo", "Which option?",
                                               list(reversed(opts))))
        self.assertNotEqual(base, hq.question_key("phase:75-other", "Which option?", opts))
        self.assertEqual(len(base), 16)


class EnqueueTests(Base):
    def test_enqueue_dedupes_by_key(self) -> None:
        code, p = self.enq()
        self.assertEqual(code, hq.EXIT_OK)
        self.assertTrue(p["appended"])
        self.assertFalse(p["deduped"])
        code, p = self.enq()
        self.assertEqual(code, hq.EXIT_OK)
        self.assertTrue(p["deduped"])
        self.assertFalse(p["appended"])
        self.assertEqual(len(hq.load_records(self.root)), 1)

    def test_batch_dedupes_within_and_across_and_is_atomic(self) -> None:
        batch = [question(), question(statement="Another?"), question()]
        code, p = hq.enqueue_batch(self.root, batch)
        self.assertEqual(code, hq.EXIT_OK)
        self.assertEqual(p["appended"], 2)
        self.assertEqual([r["deduped"] for r in p["results"]], [False, False, True])
        code, p = hq.enqueue_batch(self.root, [question(), question(statement="Third?")])
        self.assertEqual([r["deduped"] for r in p["results"]], [True, False])
        self.assertEqual(p["appended"], 1)
        before = len(hq.load_records(self.root))
        code, p = hq.enqueue_batch(self.root, [question(statement="Fourth?"),
                                               question(scope="bad")])
        self.assertEqual(code, hq.EXIT_FINDINGS)
        self.assertTrue(any("question #1" in f for f in p["findings"]), p)
        self.assertEqual(len(hq.load_records(self.root)), before)

    def test_same_statement_different_scope_distinct_keys(self) -> None:
        _, a = self.enq()
        _, b = self.enq(scope="milestone:v18")
        self.assertNotEqual(a["key"], b["key"])
        self.assertEqual(len(hq.load_records(self.root)), 2)


class AnswerTests(Base):
    def test_answer_rules(self) -> None:
        _, enq = self.enq()
        key = enq["key"]
        self.assertEqual(hq.answer_question(self.root, "nope", "keep")[0], hq.EXIT_FINDINGS)
        self.assertEqual(hq.answer_question(self.root, key, "other")[0], hq.EXIT_FINDINGS)
        code, p = hq.answer_question(self.root, key, "keep", source="autonomous")
        self.assertEqual(code, hq.EXIT_FINDINGS)
        self.assertTrue(any("source must be human" in f for f in p["findings"]), p)
        code, p = hq.answer_question(self.root, key, "keep")
        self.assertEqual(code, hq.EXIT_OK)
        self.assertFalse(p["idempotent"])
        code, p = hq.answer_question(self.root, key, "keep")
        self.assertEqual(code, hq.EXIT_OK)
        self.assertTrue(p["idempotent"])
        code, p = hq.answer_question(self.root, key, "drop")
        self.assertEqual(code, hq.EXIT_FINDINGS)
        self.assertTrue(any("already_answered_conflict" in f for f in p["findings"]), p)
        answers = [r for r in hq.load_records(self.root) if r["kind"] == "answer"]
        self.assertEqual(len(answers), 1)
        self.assertEqual(answers[0]["source"], "human")


class PauseResumeTests(Base):
    def test_pause_requires_open_questions_for_scope(self) -> None:
        code, p = hq.pause(self.root, "phase:74-demo", "step 1")
        self.assertEqual(code, hq.EXIT_FINDINGS)
        self.assertTrue(any("no open questions" in f for f in p["findings"]), p)
        self.enq()
        code, p = hq.pause(self.root, "phase:75-other", "step 1")
        self.assertEqual(code, hq.EXIT_FINDINGS)

    def test_pause_and_resume_transitions(self) -> None:
        _, a = self.enq()
        _, b = self.enq(statement="Second?")
        code, p = hq.pause(self.root, "phase:74-demo", "step 2")
        self.assertEqual(code, hq.EXIT_OK)
        self.assertEqual(p["pending_keys"], sorted([a["key"], b["key"]]))
        code, p = hq.resume(self.root, "phase:74-demo")
        self.assertEqual(code, hq.EXIT_BLOCKED)
        self.assertFalse(p["resumable"])
        self.assertEqual(p["open"], sorted([a["key"], b["key"]]))
        hq.answer_question(self.root, a["key"], "keep")
        code, p = hq.resume(self.root, "phase:74-demo")
        self.assertEqual(code, hq.EXIT_BLOCKED)
        self.assertEqual(p["open"], [b["key"]])
        hq.answer_question(self.root, b["key"], "drop")
        code, p = hq.resume(self.root, "phase:74-demo")
        self.assertEqual(code, hq.EXIT_OK)
        self.assertTrue(p["resumable"])
        self.assertEqual(p["point"], "step 2")
        self.assertEqual(p["answers"], sorted(
            [{"key": a["key"], "option": "keep"}, {"key": b["key"], "option": "drop"}],
            key=lambda x: x["key"]))

    def test_resume_without_pause_is_refused(self) -> None:
        code, p = hq.resume(self.root, "phase:74-demo")
        self.assertEqual(code, hq.EXIT_FINDINGS)
        self.assertTrue(any("no pause recorded" in f for f in p["findings"]), p)

    def test_latest_pause_is_used(self) -> None:
        _, a = self.enq()
        hq.pause(self.root, "phase:74-demo", "first")
        hq.answer_question(self.root, a["key"], "keep")
        _, b = self.enq(statement="Later?")
        hq.pause(self.root, "phase:74-demo", "second")
        code, p = hq.resume(self.root, "phase:74-demo")
        self.assertEqual(code, hq.EXIT_BLOCKED)
        self.assertEqual(p["point"], "second")
        self.assertEqual(p["open"], [b["key"]])


class PersistenceTests(Base):
    def test_corrupt_queue_fails_closed(self) -> None:
        path = self.root / ".gsd" / "_hitl" / "queue.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text("{not json}\n", encoding="utf-8")
        with self.assertRaises(hq.HitlError):
            hq.load_records(self.root)
        proc = subprocess.run([sys.executable, str(SCRIPT), "list", "--root",
                               str(self.root)], capture_output=True, text=True,
                              check=False)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(json.loads(proc.stdout)["status"], "usage_error")


class CliTests(Base):
    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(SCRIPT), *args],
                              capture_output=True, text=True, check=False)

    def test_cli_end_to_end(self) -> None:
        qfile = self.root / "question.json"
        qfile.write_text(json.dumps(question()), encoding="utf-8")
        proc = self.run_cli("enqueue", "--question", str(qfile), "--root", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        key = json.loads(proc.stdout)["key"]
        proc = self.run_cli("list", "--root", str(self.root))
        self.assertEqual(json.loads(proc.stdout)["count"], 1)
        proc = self.run_cli("pause", "--scope", "phase:74-demo", "--point", "step 1",
                            "--root", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stdout)
        proc = self.run_cli("resume", "--scope", "phase:74-demo", "--root", str(self.root))
        self.assertEqual(proc.returncode, 3)
        proc = self.run_cli("answer", "--key", key, "--option", "keep", "--root",
                            str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stdout)
        proc = self.run_cli("resume", "--scope", "phase:74-demo", "--root", str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertTrue(json.loads(proc.stdout)["resumable"])
        proc = self.run_cli("state", "--root", str(self.root))
        self.assertEqual(json.loads(proc.stdout)["answers"], 1)
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("ok", proc.stdout)


class InterruptedWriteTests(unittest.TestCase):
    def test_torn_tail_is_ignored_and_dropped_by_the_next_write(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            path = root / ".gsd" / "_hitl" / "queue.jsonl"
            path.parent.mkdir(parents=True)
            path.write_text('{"kind": "quest', encoding="utf-8")
            self.assertEqual(hq.queue_state(root)["questions"], {})
            code, payload = hq.enqueue(root, question())
            self.assertEqual(code, hq.EXIT_OK)
            self.assertEqual(list(hq.queue_state(root)["questions"]), [payload["key"]])


if __name__ == "__main__":
    unittest.main()
