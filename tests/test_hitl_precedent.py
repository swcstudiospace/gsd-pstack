"""Stdlib unittest suite for the precedent decide/apply/mirror wiring inside hitl_queue (Substrate 40 Phase 6, C2f).

Covers the queue seam with the substrate_precedent module replaced in sys.modules: advise appends context and records applied:false; apply answers from a binding precedent only after a successful application record (audit-or-nothing); asks and rulings mirror to the bus best-effort; a failing module never breaks enqueue or answering. No socket is opened.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any, cast

SCRIPTS = Path(__file__).resolve().parent.parent / "omp-plugin" / "scripts"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    import hitl_queue as hq
else:
    hq = _load("hitl_queue")
QUESTION: dict[str, Any] = {
    "scope": "phase:83",
    "statement": "Ship it?",
    "context": "because",
    "options": [
        {"key": "ship", "label": "Ship", "consequence": "go"},
        {"key": "hold", "label": "Hold", "consequence": "wait"},
    ],
    "recommended": "ship",
}
BINDING = {
    "status": "binding",
    "top_answer": "Ship",
    "count": 3,
    "agreement": 1,
    "latest_at": "2026-12-01T00:00:00Z",
    "rulings": [{"question_id": "q1"}],
}
ADVISORY = {**BINDING, "status": "advisory"}


class StubPrecedent:
    """In-memory stand-in for substrate_precedent with a shared call log."""

    def __init__(
        self,
        decision: dict[str, Any] | None = None,
        mode: str = "advise",
        record_ok: bool = True,
        ask_id: object = "b1",
        raise_on_ask: bool = False,
    ) -> None:
        self.decision = decision
        self.mode = mode
        self.record_ok = record_ok
        self.ask_id = ask_id
        self.raise_on_ask = raise_on_ask
        self.calls: list[tuple[object, ...]] = []

    def decide(self, question: dict[str, Any], environ: object = None, client: object = None) -> dict[str, Any]:
        self.calls.append(("decide", question["statement"]))
        if self.decision is None:
            return {"mode": self.mode, "suffix": None, "decision": None}
        return {"mode": self.mode, "suffix": f"PRECEDENT {self.decision['status']}", "decision": self.decision}

    def graph_id(self, environ: object = None) -> str:
        return "ut-1"

    def record_consult(
        self,
        client: object,
        graph: object,
        decision: dict[str, Any],
        applied: bool,
        answer_label: str | None = None,
        environ: object = None,
    ) -> dict[str, Any]:
        self.calls.append(("record", applied, answer_label))
        return {"status": "recorded" if self.record_ok else "unavailable", "applied": applied}

    def apply_option(self, question: dict[str, Any], decision: dict[str, Any]) -> object:
        if decision.get("status") != "binding":
            return None
        for option in question.get("options", []):
            if option.get("label") == decision.get("top_answer"):
                return option.get("key")
        return None

    def mirror_ask(self, client: object, question: dict[str, Any], environ: object = None) -> dict[str, Any]:
        self.calls.append(("mirror_ask", question["statement"]))
        if self.raise_on_ask:
            raise RuntimeError("bus down")
        return {"status": "asked", "question_id": self.ask_id}

    def mirror_answer(
        self, client: object, question_id: object, answer_label: str, answered_by: str, environ: object = None
    ) -> dict[str, str]:
        self.calls.append(("mirror_answer", question_id, answer_label, answered_by))
        return {"status": "answered"}


class Wiring(unittest.TestCase):
    def setUp(self) -> None:
        self._saved = sys.modules.get("substrate_precedent")

    def tearDown(self) -> None:
        if self._saved is None:
            sys.modules.pop("substrate_precedent", None)
        else:
            sys.modules["substrate_precedent"] = self._saved

    def _enqueue(self, root: Path) -> str:
        code, result = hq.enqueue(root, dict(QUESTION))
        self.assertEqual(code, hq.EXIT_OK)
        key: str = result["key"]
        return key

    def test_advise_appends_context_records_set_aside_and_stays_open(self) -> None:
        stub = StubPrecedent(ADVISORY, mode="advise")
        sys.modules["substrate_precedent"] = cast(ModuleType, stub)
        with tempfile.TemporaryDirectory() as tmp:
            key = self._enqueue(Path(tmp))
            state = hq.queue_state(Path(tmp))
            self.assertIn("PRECEDENT advisory", state["questions"][key]["context"])
            self.assertNotIn(key, state["answers"])
            self.assertIn(("record", False, None), stub.calls)
            mirror = json.loads((Path(tmp) / ".gsd" / "_hitl" / "substrate-mirror.json").read_text(encoding="utf-8"))
            self.assertEqual(mirror[key]["question_id"], "b1")

    def test_apply_answers_from_binding_after_recording(self) -> None:
        stub = StubPrecedent(BINDING, mode="apply")
        sys.modules["substrate_precedent"] = cast(ModuleType, stub)
        with tempfile.TemporaryDirectory() as tmp:
            key = self._enqueue(Path(tmp))
            state = hq.queue_state(Path(tmp))
            self.assertEqual(state["answers"][key]["option"], "ship")
            self.assertEqual(state["answers"][key]["source"], "substrate-precedent")
            record_at = stub.calls.index(("record", True, "Ship"))
            self.assertLess(record_at, len(stub.calls))
            self.assertIn(("mirror_answer", "b1", "Ship", "substrate-precedent"), stub.calls)

    def test_apply_without_a_successful_record_stays_open(self) -> None:
        stub = StubPrecedent(BINDING, mode="apply", record_ok=False)
        sys.modules["substrate_precedent"] = cast(ModuleType, stub)
        with tempfile.TemporaryDirectory() as tmp:
            key = self._enqueue(Path(tmp))
            self.assertNotIn(key, hq.queue_state(Path(tmp))["answers"])

    def test_human_answer_mirrors_with_the_option_label(self) -> None:
        stub = StubPrecedent(None, mode="advise")
        sys.modules["substrate_precedent"] = cast(ModuleType, stub)
        with tempfile.TemporaryDirectory() as tmp:
            key = self._enqueue(Path(tmp))
            code, _payload = hq.answer_question(Path(tmp), key, "hold")
            self.assertEqual(code, hq.EXIT_OK)
            self.assertIn(("mirror_answer", "b1", "Hold", "human"), stub.calls)

    def test_a_bad_mirror_entry_or_reply_never_breaks_enqueue(self) -> None:
        for label, entry, ask_id in (("entry is not an object", "junk", "b1"), ("reply is not JSON", None, object())):
            with self.subTest(label), tempfile.TemporaryDirectory() as tmp:
                stub = StubPrecedent(None)
                stub.ask_id = ask_id
                sys.modules["substrate_precedent"] = cast(ModuleType, stub)
                if entry is not None:
                    key = hq.question_key(QUESTION["scope"], QUESTION["statement"], QUESTION["options"])
                    path = Path(tmp) / ".gsd" / "_hitl" / "substrate-mirror.json"
                    path.parent.mkdir(parents=True)
                    path.write_text(json.dumps({key: entry}), encoding="utf-8")
                code, _payload = hq.enqueue(Path(tmp), QUESTION)
                self.assertEqual(code, hq.EXIT_OK)

    def test_concurrent_asks_keep_every_mirrored_question_id(self) -> None:
        stub = StubPrecedent(None)
        both_read = threading.Barrier(2, timeout=10)

        def mirror_ask(client: object, question: dict[str, Any]) -> dict[str, str]:
            both_read.wait()
            return {"status": "asked", "question_id": question["statement"]}

        stub.mirror_ask = mirror_ask  # type: ignore[assignment]
        sys.modules["substrate_precedent"] = cast(ModuleType, stub)
        with tempfile.TemporaryDirectory() as tmp:
            threads = [
                threading.Thread(target=hq.enqueue, args=(Path(tmp), {**QUESTION, "statement": text}))
                for text in ("Ship A?", "Ship B?")
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            mirror = json.loads((Path(tmp) / ".gsd" / "_hitl" / "substrate-mirror.json").read_text(encoding="utf-8"))
            self.assertEqual(sorted(e["question_id"] for e in mirror.values()), ["Ship A?", "Ship B?"])

    def test_a_failing_mirror_never_breaks_enqueue(self) -> None:
        stub = StubPrecedent(ADVISORY, mode="advise", raise_on_ask=True)
        sys.modules["substrate_precedent"] = cast(ModuleType, stub)
        with tempfile.TemporaryDirectory() as tmp:
            key = self._enqueue(Path(tmp))
            self.assertIn(key, hq.queue_state(Path(tmp))["questions"])

    def test_intra_batch_duplicate_records_and_asks_once(self) -> None:
        stub = StubPrecedent(BINDING, mode="apply")
        sys.modules["substrate_precedent"] = cast(ModuleType, stub)
        with tempfile.TemporaryDirectory() as tmp:
            code, result = hq.enqueue_batch(Path(tmp), [dict(QUESTION), dict(QUESTION)])
            self.assertEqual(code, hq.EXIT_OK)
            self.assertEqual(result["appended"], 1)
            self.assertEqual([entry["deduped"] for entry in result["results"]], [False, True])
            state = hq.queue_state(Path(tmp))
            self.assertEqual(len(state["questions"]), 1)
            self.assertEqual(state["answers"][result["results"][0]["key"]]["option"], "ship")
            self.assertEqual(stub.calls.count(("record", True, "Ship")), 1)
            self.assertEqual(stub.calls.count(("mirror_ask", QUESTION["statement"])), 1)

    def test_the_precedent_source_is_accepted_other_autonomous_sources_refused(self) -> None:
        stub = StubPrecedent(None, mode="off")
        sys.modules["substrate_precedent"] = cast(ModuleType, stub)
        with tempfile.TemporaryDirectory() as tmp:
            key = self._enqueue(Path(tmp))
            self.assertEqual(hq.answer_question(Path(tmp), key, "ship", source="autonomous")[0], hq.EXIT_FINDINGS)
            self.assertEqual(hq.answer_question(Path(tmp), key, "ship", source="substrate-precedent")[0], hq.EXIT_OK)


if __name__ == "__main__":
    unittest.main()
