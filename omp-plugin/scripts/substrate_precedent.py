#!/usr/bin/env python3
"""Gate-precedent consult before a HITL question (C2f, Substrate 40 F30 consumer, stdlib only).

Before ``hitl_queue.enqueue`` stores a question, this module asks Substrate whether the same question was already ruled on the HTIL bus (``gate_precedent``) and returns a one-line summary the queue appends to the question's context. The question still waits for a human: the queue accepts human answers only, by design.

Modes (``GSD_SUBSTRATE_PRECEDENT``, trimmed, case-insensitive; anything else is off):

- ``advise``: consult, append the summary, record the consult (``applied: false``) when a graph is bound.
- ``apply``: **currently advisory with a blocked marker.** A binding precedent is reported, but the answer is not applied: `hitl_queue.answer_question` refuses every non-human source, and relaxing that rule is an owner decision that has not been taken. The summary says so on the record.

Opt-in, default off. ``GSD_SUBSTRATE_GRAPH_ID`` binds the consult record (``gate_precedent_record``); consult itself needs no graph. ``SUBSTRATE_MCP_URL``/bearer come from `substrate_client`; unconfigured is a degraded answer and the question is enqueued unchanged.

Pool limitation: precedent covers rulings made on the substrate HTIL bus (`htil_ask`/`htil_answer`). Core's own queue rulings are not mirrored to the bus, so they never enter the pool; mirroring is a separate owner decision.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any, Mapping

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import substrate_client  # noqa: E402

PRECEDENT_ENV = "GSD_SUBSTRATE_PRECEDENT"
GRAPH_ENV = "GSD_SUBSTRATE_GRAPH_ID"


def mode(environ: Mapping[str, str] | None = None) -> str:
    env = os.environ if environ is None else environ
    value = (env.get(PRECEDENT_ENV) or "").strip().lower()
    return value if value in ("advise", "apply") else "off"


def graph_id(environ: Mapping[str, str] | None = None) -> str | None:
    env = os.environ if environ is None else environ
    return (env.get(GRAPH_ENV) or "").strip() or None


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _rows(value: object) -> list[dict[str, Any]]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def query_for(question: Mapping[str, Any]) -> dict[str, Any]:
    """The gate_precedent query for a queue question: scope as header, statement as question, option labels."""
    options = [{"label": str(option.get("label"))} for option in _rows(question.get("options")) if option.get("label")][:12]
    query: dict[str, Any] = {"question": str(question.get("statement") or "")[:2000]}
    scope = str(question.get("scope") or "").strip()
    if scope:
        query["header"] = scope[:64]
    if options:
        query["options"] = options
    return query


def consult(client: Any, question: Mapping[str, Any]) -> dict[str, Any]:
    """Asks whether this question was already ruled. Never raises."""
    answer = client.degrade("gate_precedent", query_for(question))
    if not answer.ok:
        return {"status": "unavailable", "reason": answer.reason}
    reply = _dict(answer.reply)
    matches = _rows(reply.get("matches"))
    if not matches:
        return {"status": "none"}
    best = _dict(reply.get("best"))
    binding = reply.get("recommendation") == "answer-from-precedent" and bool(best)
    match = best if binding else matches[0]
    confidence = "binding" if binding else str(match.get("confidence") or "advisory")
    return {
        "status": confidence,
        "kind": match.get("kind"),
        "top_answer": match.get("top_answer"),
        "count": match.get("count") if isinstance(match.get("count"), int) else 0,
        "agreement": match.get("agreement") if isinstance(match.get("agreement"), (int, float)) else 0,
        "latest_at": match.get("latest_at"),
        "rulings": [
            {"question_id": ruling.get("question_id"), "answer": ruling.get("answer"), "answered_by": ruling.get("answered_by"), "answered_at": ruling.get("answered_at")}
            for ruling in _rows(match.get("rulings"))
        ][:5],
    }


def summary_text(decision: Mapping[str, Any]) -> str | None:
    """The context line for a consult decision, or None when there is nothing to say."""
    if decision.get("status") not in ("binding", "advisory"):
        return None
    agreement = decision.get("agreement")
    pct = f"{round(agreement * 100)}% agreement" if isinstance(agreement, (int, float)) else "agreement unknown"
    text = (
        f"Precedent (substrate, {decision['status']}): ruled {decision.get('count')}x, {pct}, "
        f"latest {decision.get('latest_at')}: {str(decision.get('top_answer'))!r}. A human still rules."
    )
    return text


def record_consult(client: Any, graph: str, decision: Mapping[str, Any]) -> dict[str, Any]:
    """Records that the precedent was consulted and set aside (applied: false). Never raises."""
    from_ids = [str(ruling["question_id"]) for ruling in _rows(decision.get("rulings")) if ruling.get("question_id")]
    answer = client.degrade("gate_precedent_record", {"graph_id": graph, "from": from_ids, "applied": False})
    if answer.ok:
        return {"status": "recorded"}
    return {"status": "unavailable", "reason": answer.reason}


def precedent_context(question: Mapping[str, Any], environ: Mapping[str, str] | None = None, client: Any = None) -> str | None:
    """The summary to append to a question about to be enqueued, or None. Never raises."""
    env = os.environ if environ is None else environ
    current = mode(env)
    if current == "off":
        return None
    if client is None:
        client = substrate_client.SubstrateClient.from_env(dict(env))
    decision = consult(client, question)
    text = summary_text(decision)
    if text is None:
        return None
    if current == "apply" and decision["status"] == "binding":
        text += " Apply mode is blocked: the queue accepts human answers only (owner decision pending), so this stays open for a human ruling."
    graph = graph_id(env)
    if graph is not None:
        record_consult(client, graph, decision)
    return text


class _Recording:
    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers
        self.calls: list[tuple[str, Any]] = []

    def degrade(self, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        self.calls.append((tool, arguments))
        return self.answers[tool]


_QUESTION = {"scope": "phase:83", "statement": "Ship it?", "options": [{"key": "ship", "label": "Ship"}, {"key": "hold", "label": "Hold"}]}
_BINDING = {
    "recommendation": "answer-from-precedent",
    "matches": [{"kind": "exact", "confidence": "binding", "top_answer": "Ship", "count": 3, "agreement": 1, "latest_at": "2026-12-01T00:00:00Z", "rulings": [{"question_id": "q1", "answer": "Ship"}]}],
    "best": {"kind": "exact", "confidence": "binding", "top_answer": "Ship", "count": 3, "agreement": 1, "latest_at": "2026-12-01T00:00:00Z", "rulings": [{"question_id": "q1", "answer": "Ship"}]},
}


def _self_test() -> int:
    failures: list[str] = []

    def check(name: str, condition: bool) -> None:
        print(("PASS " if condition else "FAIL ") + name)
        if not condition:
            failures.append(name)

    check("only advise or apply enable", mode({PRECEDENT_ENV: " Advise "}) == "advise" and mode({PRECEDENT_ENV: "1"}) == "off")
    off = _Recording({"gate_precedent": substrate_client.Answer(True, _BINDING, False, None)})
    check("off makes no call", precedent_context(_QUESTION, environ={}, client=off) is None and off.calls == [])
    rec = _Recording({"gate_precedent": substrate_client.Answer(True, _BINDING, False, None), "gate_precedent_record": substrate_client.Answer(True, {"ok": True}, False, None)})
    text = precedent_context(_QUESTION, environ={PRECEDENT_ENV: "advise", GRAPH_ENV: "ut-1"}, client=rec)
    check("a binding precedent summarises and records the consult", text is not None and "binding" in text and "Ship" in text and rec.calls[1][0] == "gate_precedent_record" and rec.calls[1][1]["applied"] is False)
    blocked = precedent_context(_QUESTION, environ={PRECEDENT_ENV: "apply", GRAPH_ENV: "ut-1"}, client=_Recording({"gate_precedent": substrate_client.Answer(True, _BINDING, False, None), "gate_precedent_record": substrate_client.Answer(True, {"ok": True}, False, None)}))
    check("apply on a binding precedent is marked blocked, not applied", blocked is not None and "blocked" in blocked)
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gate-precedent consult before a HITL question")
    parser.add_argument("--self-test", action="store_true")
    options = parser.parse_args(argv)
    if options.self_test:
        return _self_test()
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
