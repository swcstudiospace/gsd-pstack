#!/usr/bin/env python3
"""Structured HITL cards inside Core runs (Core 40 F7).

``hitl_queue.py`` persists blocking questions as an append-only queue, but
on its own nothing ties a card to the run that raised it. This module is
that bridge:

* ``raise_card`` attaches the card to the run record through
  ``run_record.load_run`` / ``run_record.save_run`` -- the single-writer
  API; this module never writes a run-record file directly. The record
  is checked for an existing card BEFORE the queue is touched, so a
  deduped raise mutates nothing.
* ``answer_card`` loads the run record and verifies the named run owns
  the card (and holds no conflicting decision) BEFORE the queue answer
  is recorded, then writes the recorded decision back into the record:
  ``hitl_cards[i].decision = {option, answered_at, source}``.
* ``verify_cards`` is bidirectional: a record card missing from the
  queue, a queue question for the run with no record card, a decision
  without a queue answer (or vice versa), and any disagreement on
  statement/options, the blocking flag, or option/source/answered_at
  are all findings. Because the queue is
  append-only and the two stores cannot be written atomically, an
  orphan queue question left by a crash between enqueue and save is
  exactly what this check exists to surface.

Trust model: ``source`` is caller-asserted, exactly as in
``hitl_queue`` itself (the queue accepts ``"human"`` and
``"substrate-precedent"`` and refuses every other source). It is an
explicit parameter at both boundaries -- the library keyword and the
CLI's ``--source`` flag -- never silently hardcoded. This bridge
adds run-ownership binding, not caller authentication.

CLI::

    hitl_cards.py raise --root R --runs-dir D --run-id ID --question FILE
    hitl_cards.py answer --root R --runs-dir D --run-id ID --key K --option O
    hitl_cards.py verify --runs-dir D --run-id ID [--root R]
    hitl_cards.py --self-test

Exit codes: 0 ok, 1 refusal/findings, 2 usage error.
Standard library only.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

EXIT_OK, EXIT_FINDINGS, EXIT_USAGE = 0, 1, 2


def _load_sibling(name: str) -> Any:
    path = Path(__file__).resolve().parent / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"hitl_cards_{name}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load sibling module: {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


hq = _load_sibling("hitl_queue")
rr = _load_sibling("run_record")


class CardError(ValueError):
    """A card operation violates the bridge contract."""


def _cards(record: dict[str, Any]) -> list[dict[str, Any]]:
    cards = record.setdefault("hitl_cards", [])
    if not isinstance(cards, list):
        raise CardError("record.hitl_cards is not a list")
    return cards


def _find_card(record: dict[str, Any], key: str) -> dict[str, Any] | None:
    for card in _cards(record):
        if card.get("key") == key:
            return card
    return None


def raise_card(root: Any, runs_dir: Any, run_id: str, question: dict[str, Any]) -> dict[str, Any]:
    """Enqueue ``question`` for ``run_id`` and attach the card to its record.

    The key is computed and the record checked first: a card the record
    already holds returns deduped with no queue write at all.
    """
    record = rr.load_run(runs_dir, run_id)
    q = dict(question)
    q["scope"] = f"run:{run_id}"
    q.setdefault("blocking", True)
    findings = hq.validate_question(q)
    if findings:
        raise CardError(f"invalid question: {findings}")
    key = hq.question_key(q["scope"], q["statement"], q["options"])
    card = _find_card(record, key)
    if card is not None:
        # The dedupe key covers statement/options only, so a re-raise
        # that changes blocking, context or recommended is a CONFLICT
        # wearing the same key, not a dedupe.
        if (
            bool(card.get("blocking", True)) != bool(q.get("blocking", True))
            or card.get("context", "") != q.get("context", "")
            or card.get("recommended") != q.get("recommended")
        ):
            raise CardError(
                f"card {key} already exists with different blocking/context/recommended; refusing to dedupe a changed question"
            )
        # Heal the crash window: card in record but question lost from
        # the queue -> re-enqueue (the queue dedupes if it is present).
        # If the question IS queued, it must be the same question the
        # record holds -- a divergence is a finding, not a dedupe.
        state = hq.queue_state(root)
        queued = state["questions"].get(key)
        if queued is None:
            code, payload = hq.enqueue(root, q)
            if code != 0:
                raise CardError(f"queue refused the re-enqueue: {payload}")
        elif (
            queued.get("statement") != card.get("statement")
            or queued.get("options") != card.get("options")
            or bool(queued.get("blocking", True)) != bool(card.get("blocking", True))
        ):
            raise CardError(f"queued question {key} disagrees with the record card; run verify")
        return {"key": key, "deduped": True, "run_id": run_id}
    code, payload = hq.enqueue(root, q)
    if code != 0:
        raise CardError(f"queue refused the question: {payload}")
    _cards(record).append(
        {
            "key": key,
            "statement": q["statement"],
            "context": q.get("context", ""),
            "options": q["options"],
            "recommended": q.get("recommended"),
            "blocking": bool(q.get("blocking", True)),
            "decision": None,
        }
    )
    rr.save_run(record, runs_dir)
    return {"key": key, "deduped": bool(payload.get("deduped")), "run_id": run_id}


def answer_card(
    root: Any, runs_dir: Any, run_id: str, key: str, option: str, *, source: str = "human"
) -> dict[str, Any]:
    """Answer the queue question and record the decision in the run record.

    Ownership and conflict are checked against the run record BEFORE
    the append-only queue is mutated, so a refused answer consumes
    nothing.
    """
    record = rr.load_run(runs_dir, run_id)
    card = _find_card(record, key)
    if card is None:
        raise CardError(f"run {run_id} holds no card with key {key}; refusing to answer another run's question")
    existing = card.get("decision")
    if existing is not None:
        # A decision is already recorded: the only legal call is an
        # idempotent replay of the queue's existing answer. Compare
        # against the queue WITHOUT mutating it first.
        queued = hq.queue_state(root)["answers"].get(key)
        if queued is None:
            raise CardError(f"card {key} holds a record decision but no queue answer; run verify")
        if any(existing.get(f) != queued.get(f) for f in ("option", "source", "answered_at")):
            raise CardError(f"card {key} record decision disagrees with the queue answer; run verify")
        if queued.get("option") != option:
            raise CardError(f"card {key} already answered with {queued.get('option')!r}")
        return {"key": key, "run_id": run_id, "decision": existing}
    # Crash window: the queue may already hold an answer the record
    # never saved (answer written, save lost). Adopt that answer as
    # the decision instead of answering the question a second time.
    queued = hq.queue_state(root)["answers"].get(key)
    if queued is not None:
        if queued.get("option") != option:
            raise CardError(f"card {key} already answered in the queue with {queued.get('option')!r}")
        decision = {"option": option, "source": queued.get("source", source), "answered_at": queued.get("answered_at")}
        card["decision"] = decision
        rr.save_run(record, runs_dir)
        return {"key": key, "run_id": run_id, "decision": decision}
    code, payload = hq.answer_question(root, key, option, source=source)
    if code != 0:
        raise CardError(f"queue refused the answer: {payload}")
    answer = payload.get("answer", {})
    decision = {"option": option, "source": answer.get("source", source), "answered_at": answer.get("answered_at")}
    # `existing` is None here by construction: a recorded decision takes
    # the idempotent-replay path above and never reaches the queue write.
    card["decision"] = decision
    rr.save_run(record, runs_dir)
    return {"key": key, "run_id": run_id, "decision": decision}


def verify_cards(root: Any, runs_dir: Any, run_id: str) -> list[str]:
    """Return findings for any record/queue disagreement, both directions."""
    findings: list[str] = []
    record = rr.load_run(runs_dir, run_id)
    state = hq.queue_state(root)
    questions = {key: q for key, q in state["questions"].items() if q.get("scope") == f"run:{run_id}"}
    answers = state["answers"]
    record_keys = set()
    for card in _cards(record):
        if not isinstance(card, dict) or not isinstance(card.get("key"), str):
            findings.append(f"malformed card in run record (no string key): {card!r}")
            continue
        key = card["key"]
        record_keys.add(key)
        q = questions.get(key)
        if q is None:
            findings.append(f"card {key} missing from the queue")
            continue
        if card.get("statement") != q.get("statement") or card.get("options") != q.get("options"):
            findings.append(f"card {key} statement/options disagree with the queue question")
        if bool(card.get("blocking", True)) != bool(q.get("blocking", True)):
            findings.append(f"card {key} blocking flag disagrees with the queue question")
        decision = card.get("decision")
        answer = answers.get(key)
        if answer is not None and decision is None:
            findings.append(f"card {key} answered in queue but no decision in record")
        elif decision is not None and answer is None:
            findings.append(f"card {key} holds a decision in the record but no queue answer")
        elif decision is not None and answer is not None:
            for field in ("option", "source", "answered_at"):
                if decision.get(field) != answer.get(field):
                    findings.append(f"card {key} decision.{field} disagrees with the queue answer")
    for key in sorted(set(questions) - record_keys):
        findings.append(f"queue question {key} for run {run_id} has no card in the run record")
    return findings


def _self_test() -> int:
    checks: list[tuple[str, bool]] = []
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "repo"
        runs = root / ".gsd" / "runs"
        rr.create_run(runs, "run-f7-fixture", "core_fixture", selection={"mode": "explicit", "rationale": "fixture"})
        q = {
            "statement": "Proceed with the destructive step?",
            "context": "fixture",
            "recommended": "keep",
            "options": [
                {"key": "keep", "label": "Keep", "consequence": "no change"},
                {"key": "drop", "label": "Drop", "consequence": "data loss"},
            ],
        }
        out = raise_card(root, runs, "run-f7-fixture", q)
        checks.append(("raise attaches card", not out["deduped"]))
        rec = rr.load_run(runs, "run-f7-fixture")
        checks.append(
            ("card in record, undecided", len(rec["hitl_cards"]) == 1 and rec["hitl_cards"][0]["decision"] is None)
        )
        queue_lines = (root / ".gsd" / "_hitl" / "queue.jsonl").read_text(encoding="utf-8").count("\n")
        out2 = raise_card(root, runs, "run-f7-fixture", q)
        queue_lines_after = (root / ".gsd" / "_hitl" / "queue.jsonl").read_text(encoding="utf-8").count("\n")
        checks.append(
            ("re-raise dedupes without queue write", out2["deduped"] is True and queue_lines == queue_lines_after)
        )
        rr.create_run(runs, "run-other", "core_fixture", selection={"mode": "explicit", "rationale": "fixture"})
        try:
            answer_card(root, runs, "run-other", out["key"], "drop")
            checks.append(("answer for wrong run refused before queue mutation", False))
        except CardError:
            checks.append(("answer for wrong run refused before queue mutation", True))
        code, listing = hq.list_questions(root, scope="run:run-f7-fixture", status="open")
        checks.append(("queue still open after refused answer", code == 0 and listing["count"] == 1))
        # Crash window: answer lands in the queue, record save is lost;
        # answer_card must adopt the queued answer, not re-answer.
        hq.answer_question(root, out["key"], "drop", source="human")
        ans = answer_card(root, runs, "run-f7-fixture", out["key"], "drop")
        checks.append(("queued answer adopted after crash window", ans["decision"]["option"] == "drop"))
        checks.append(("answer records decision", ans["decision"]["option"] == "drop"))
        rec = rr.load_run(runs, "run-f7-fixture")
        checks.append(("decision round-tripped into record", rec["hitl_cards"][0]["decision"]["option"] == "drop"))
        checks.append(("verify clean", verify_cards(root, runs, "run-f7-fixture") == []))
        try:
            answer_card(root, runs, "run-f7-fixture", out["key"], "keep")
            checks.append(("conflicting answer refused", False))
        except CardError:
            checks.append(("conflicting answer refused", True))
        # Orphan queue question (enqueued directly, no record card) is flagged.
        hq.enqueue(
            root,
            {
                "scope": "run:run-f7-fixture",
                "statement": "Orphan question?",
                "context": "fixture",
                "recommended": "keep",
                "options": q["options"],
            },
        )
        checks.append(
            (
                "orphan queue question flagged by verify",
                any("no card" in f for f in verify_cards(root, runs, "run-f7-fixture")),
            )
        )
    failed = [name for name, ok in checks if not ok]
    for name, ok in checks:
        print(f"{'PASS' if ok else 'FAIL'} {name}")
    print("SELF-TEST OK" if not failed else f"SELF-TEST FAILED: {failed}")
    return EXIT_OK if not failed else EXIT_FINDINGS


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    for name in ("raise", "answer", "verify"):
        p = sub.add_parser(name)
        p.add_argument("--root", default=".")
        p.add_argument("--runs-dir", default=None)
        p.add_argument("--run-id", required=True)
        if name == "raise":
            p.add_argument("--question", required=True)
        if name == "answer":
            p.add_argument("--key", required=True)
            p.add_argument("--option", required=True)
            p.add_argument("--source", default="human")
    args = ap.parse_args(argv)
    if args.self_test:
        return _self_test()
    if not args.cmd:
        ap.print_usage()
        return EXIT_USAGE
    runs_dir = args.runs_dir or str(Path(args.root) / ".gsd" / "runs")
    try:
        if args.cmd == "raise":
            question = json.loads(Path(args.question).read_text(encoding="utf-8"))
            out = raise_card(args.root, runs_dir, args.run_id, question)
        elif args.cmd == "answer":
            out = answer_card(args.root, runs_dir, args.run_id, args.key, args.option, source=args.source)
        else:
            findings = verify_cards(args.root, runs_dir, args.run_id)
            print(json.dumps({"run_id": args.run_id, "findings": findings}, indent=2, sort_keys=True))
            return EXIT_OK if not findings else EXIT_FINDINGS
    except Exception as exc:  # queue/run_record errors are refusals
        print(json.dumps({"status": "refused", "error": str(exc)}), file=sys.stderr)
        return EXIT_FINDINGS
    print(json.dumps(out, indent=2, sort_keys=True))
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
