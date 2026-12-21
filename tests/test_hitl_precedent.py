"""Stdlib unittest suite for the precedent wiring inside hitl_queue.enqueue (Substrate 40 Phase 6, C2f).

Covers the seam only: with a precedent summary available it lands in the stored question's context and the question stays open for a human; with none (or a failing consult module) the stored question is unchanged and enqueue still succeeds. The consult module itself is covered by tests/test_substrate_precedent.py; here it is replaced in sys.modules, so no socket is opened.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "omp-plugin" / "scripts"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


hq = _load("hitl_queue")
QUESTION = {"scope": "phase:83", "statement": "Ship it?", "context": "because", "options": [{"key": "ship", "label": "Ship", "consequence": "go"}, {"key": "hold", "label": "Hold", "consequence": "wait"}], "recommended": "ship"}


class StubPrecedent:
    def __init__(self, suffix):
        self.suffix = suffix
        self.seen = []

    def precedent_context(self, question, environ=None, client=None):
        self.seen.append(question)
        return self.suffix


class RaisingPrecedent:
    def precedent_context(self, question, environ=None, client=None):
        raise RuntimeError("consult exploded")


class EnqueueWiring(unittest.TestCase):
    def setUp(self):
        self._saved = sys.modules.get("substrate_precedent")

    def tearDown(self):
        if self._saved is None:
            sys.modules.pop("substrate_precedent", None)
        else:
            sys.modules["substrate_precedent"] = self._saved

    def test_the_summary_lands_in_context_and_the_question_stays_open(self):
        sys.modules["substrate_precedent"] = StubPrecedent("Precedent (substrate, binding): ruled 3x.")
        with tempfile.TemporaryDirectory() as tmp:
            code, result = hq.enqueue(Path(tmp), dict(QUESTION))
            self.assertEqual(code, hq.EXIT_OK)
            state = hq.queue_state(Path(tmp))
            stored = state["questions"][result["key"]]
            self.assertIn("Precedent (substrate, binding)", stored["context"])
            self.assertNotIn(result["key"], state["answers"])

    def test_no_summary_leaves_the_question_unchanged(self):
        sys.modules["substrate_precedent"] = StubPrecedent(None)
        with tempfile.TemporaryDirectory() as tmp:
            code, result = hq.enqueue(Path(tmp), dict(QUESTION))
            self.assertEqual(code, hq.EXIT_OK)
            self.assertEqual(hq.queue_state(Path(tmp))["questions"][result["key"]]["context"], "because")

    def test_a_failing_consult_never_breaks_enqueue(self):
        sys.modules["substrate_precedent"] = RaisingPrecedent()
        with tempfile.TemporaryDirectory() as tmp:
            code, result = hq.enqueue(Path(tmp), dict(QUESTION))
            self.assertEqual(code, hq.EXIT_OK)
            self.assertEqual(hq.queue_state(Path(tmp))["questions"][result["key"]]["context"], "because")


if __name__ == "__main__":
    unittest.main()
