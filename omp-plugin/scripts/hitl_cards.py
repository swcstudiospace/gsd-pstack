#!/usr/bin/env python3
"""Structured HITL cards inside Core runs (Core 40 F7).

``hitl_queue.py`` persists blocking questions as an append-only queue, but
on its own nothing ties a card to the run that raised it.  This module is
that bridge:

* ``raise_card`` enqueues the question in the HITL queue (scope
  ``run:<run_id>``) AND attaches the card to the run record, through
  ``run_record.load_run`` / ``run_record.save_run`` -- the single-writer
  API.  This module never writes a run-record file directly.
* ``answer_card`` records the answer in the queue (human source only,
  per the queue's rules) AND writes the recorded decision back into the
  run record: ``hitl_cards[i].decision = {option, answered_at, source}``.

The run record therefore contains the card and the recorded decision --
the matrix F7 pass condition.  A card whose queue answer and record
decision disagree is a verification failure (``verify_cards``).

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


def raise_card(root: Any, runs_dir: Any, run_id: str, question: dict[str, Any]) -> dict[str, Any]:
    """Enqueue ``question`` for ``run_id`` and attach the card to its record."""
    record = rr.load_run(runs_dir, run_id)
    q = dict(question)
    q["scope"] = f"run:{run_id}"
    q.setdefault("blocking", True)
    code, payload = hq.enqueue(root, q)
    if code != 0:
        raise CardError(f"queue refused the question: {payload}")
    key = payload["key"]
    cards = _cards(record)
    if any(c.get("key") == key for c in cards):
        return {"key": key, "deduped": True, "run_id": run_id}
    cards.append(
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
    return {"key": key, "deduped": False, "run_id": run_id}


def answer_card(
    root: Any,
    runs_dir: Any,
    run_id: str,
    key: str,
    option: str,
    *,
    source: str = "human",
) -> dict[str, Any]:
    """Answer the queue question and record the decision in the run record."""
    code, payload = hq.answer_question(root, key, option, source=source)
    if code != 0:
        raise CardError(f"queue refused the answer: {payload}")
    answered_at = payload.get("answer", {}).get("answered_at")
    record = rr.load_run(runs_dir, run_id)
    for card in _cards(record):
        if card.get("key") == key:
            decision = {"option": option, "source": source, "answered_at": answered_at}
            if card.get("decision") not in (None, decision):
                raise CardError(f"card {key} already holds a different decision in the run record")
            card["decision"] = decision
            rr.save_run(record, runs_dir)
            return {"key": key, "run_id": run_id, "decision": decision}
    raise CardError(f"run {run_id} holds no card with key {key}")


def verify_cards(root: Any, runs_dir: Any, run_id: str) -> list[str]:
    """Return findings: record cards whose decision disagrees with the queue."""
    findings: list[str] = []
    record = rr.load_run(runs_dir, run_id)
    code, listing = hq.list_questions(root, scope=f"run:{run_id}", status="all")
    if code != 0:
        return [f"queue unreadable: {listing}"]
    by_key = {q["key"]: q for q in listing.get("questions", [])}
    for card in _cards(record):
        q = by_key.get(card.get("key"))
        if q is None:
            findings.append(f"card {card.get('key')} missing from the queue")
            continue
        decision = card.get("decision")
        if q.get("answered") and decision is None:
            findings.append(f"card {card['key']} answered in queue but no decision in record")
        if decision is not None and q.get("answer") != decision.get("option"):
            findings.append(f"card {card['key']} decision disagrees with the queue answer")
    return findings


def _self_test() -> int:
    checks: list[tuple[str, bool]] = []
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "repo"
        runs = root / ".gsd" / "runs"
        rr.create_run(
            runs,
            "run-f7-fixture",
            "core_fixture",
            selection={"mode": "explicit", "rationale": "fixture"},
        )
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
            (
                "card in record, undecided",
                len(rec["hitl_cards"]) == 1 and rec["hitl_cards"][0]["decision"] is None,
            )
        )
        out2 = raise_card(root, runs, "run-f7-fixture", q)
        checks.append(("re-raise dedupes", out2["deduped"] is True))
        ans = answer_card(root, runs, "run-f7-fixture", out["key"], "drop")
        checks.append(("answer records decision", ans["decision"]["option"] == "drop"))
        rec = rr.load_run(runs, "run-f7-fixture")
        checks.append(
            (
                "decision round-tripped into record",
                rec["hitl_cards"][0]["decision"]["option"] == "drop",
            )
        )
        checks.append(("verify clean", verify_cards(root, runs, "run-f7-fixture") == []))
        try:
            answer_card(root, runs, "run-f7-fixture", out["key"], "keep")
            checks.append(("conflicting answer refused", False))
        except Exception:
            checks.append(("conflicting answer refused", True))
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
            out = answer_card(args.root, runs_dir, args.run_id, args.key, args.option)
        else:
            findings = verify_cards(args.root, runs_dir, args.run_id)
            print(
                json.dumps(
                    {"run_id": args.run_id, "findings": findings},
                    indent=2,
                    sort_keys=True,
                )
            )
            return EXIT_OK if not findings else EXIT_FINDINGS
    except Exception as exc:  # queue/run_record errors are refusals
        print(json.dumps({"status": "refused", "error": str(exc)}), file=sys.stderr)
        return EXIT_FINDINGS
    print(json.dumps(out, indent=2, sort_keys=True))
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
