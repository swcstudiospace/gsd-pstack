#!/usr/bin/env python3
"""Gate precedent (consult, apply, HTIL mirroring) for HITL questions (C2f, Substrate 40 F30 consumer, stdlib only).

Three behaviours, all behind ``GSD_SUBSTRATE_PRECEDENT`` (trimmed, case-insensitive; anything else is off and makes no call):

- **advise**: before ``hitl_queue.enqueue`` stores a question, ask ``gate_precedent`` whether it was already ruled on the substrate HTIL bus; append the summary to the question context and record the consult (``applied: false``). The question still waits for a human.
- **apply**: advise, plus when the precedent is *binding* (identical shape, at least two unanimous rulings within 180 days, applicable — the substrate's rule, not re-decided here), the top answer matches an offered option label, a graph is bound, and the application record (``gate_precedent_record``, ``applied: true``) succeeds, the queue is answered with source ``substrate-precedent``. Audit-or-nothing: no record, no answer. Anything weaker falls back to advise.
- **mirror** (either mode): the question is asked on the substrate HTIL bus (``htil_ask``) and its ruling mirrored back (``htil_answer``), so Core rulings enter the precedent pool. Best-effort: a failed mirror never blocks or breaks the local queue, and the local queue stays canonical — a bus answer by an operator does not resume a Core phase; only the local answer does. Mirror state lives in ``.gsd/_hitl/substrate-mirror.json`` (owned by the queue wiring).

``GSD_SUBSTRATE_GRAPH_ID`` binds records and mirroring; ``GSD_SUBSTRATE_PROJECT`` names the project on mirrored asks (default ``gsd-pstack``). ``SUBSTRATE_MCP_URL``/bearer come from `substrate_client`; unconfigured is a degraded answer (advise: no summary; apply: no answer; mirror: recorded unavailable).

Substrate serves the tools only with its flags on: ``SUBSTRATE_GATE_PRECEDENT`` for consult/record, the HTIL bus (index) for mirroring.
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
PROJECT_ENV = "GSD_SUBSTRATE_PROJECT"
DEFAULT_PROJECT = "gsd-pstack"


def mode(environ: Mapping[str, str] | None = None) -> str:
    env = os.environ if environ is None else environ
    value = (env.get(PRECEDENT_ENV) or "").strip().lower()
    return value if value in ("advise", "apply") else "off"


def graph_id(environ: Mapping[str, str] | None = None) -> str | None:
    env = os.environ if environ is None else environ
    return (env.get(GRAPH_ENV) or "").strip() or None


def _client(environ: Mapping[str, str], client: Any | None) -> Any:
    return client if client is not None else substrate_client.SubstrateClient.from_env(dict(environ))


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _rows(value: object) -> list[dict[str, Any]]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def query_for(question: Mapping[str, Any]) -> dict[str, Any]:
    """The gate_precedent query for a queue question: scope as header, statement as question, option labels."""
    options = [{"label": str(option.get("label"))} for option in _rows(question.get("options")) if option.get("label")][
        :12
    ]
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
    return {
        "status": "binding" if binding else str(match.get("confidence") or "advisory"),
        "kind": match.get("kind"),
        "top_answer": match.get("top_answer"),
        "count": match.get("count") if isinstance(match.get("count"), int) else 0,
        "agreement": match.get("agreement") if isinstance(match.get("agreement"), (int, float)) else 0,
        "latest_at": match.get("latest_at"),
        "rulings": [
            {
                "question_id": ruling.get("question_id"),
                "answer": ruling.get("answer"),
                "answered_by": ruling.get("answered_by"),
                "answered_at": ruling.get("answered_at"),
            }
            for ruling in _rows(match.get("rulings"))
        ][:5],
    }


def summary_text(decision: Mapping[str, Any]) -> str | None:
    """The context line for a consult decision, or None when there is nothing to say."""
    if decision.get("status") not in ("binding", "advisory"):
        return None
    agreement = decision.get("agreement")
    pct = f"{round(agreement * 100)}% agreement" if isinstance(agreement, (int, float)) else "agreement unknown"
    return (
        f"Precedent (substrate, {decision['status']}): ruled {decision.get('count')}x, {pct}, "
        f"latest {decision.get('latest_at')}: {str(decision.get('top_answer'))!r}. A human still rules."
    )


def decide(question: Mapping[str, Any], environ: Mapping[str, str] | None = None, client: Any = None) -> dict[str, Any]:
    """One consult: mode, context suffix and the decision (None when off/none/unavailable). Never raises."""
    env = os.environ if environ is None else environ
    current = mode(env)
    if current == "off":
        return {"mode": "off", "suffix": None, "decision": None}
    decision = consult(_client(env, client), question)
    if decision["status"] not in ("binding", "advisory"):
        return {"mode": current, "suffix": None, "decision": None}
    return {"mode": current, "suffix": summary_text(decision), "decision": decision}


def record_consult(
    client: Any | None,
    graph: str,
    decision: Mapping[str, Any],
    applied: bool,
    answer_label: str | None = None,
    environ: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Records that a precedent was applied (true) or consulted and set aside (false). Never raises."""
    env = os.environ if environ is None else environ
    from_ids = [str(ruling["question_id"]) for ruling in _rows(decision.get("rulings")) if ruling.get("question_id")]
    arguments: dict[str, Any] = {"graph_id": graph, "from": from_ids, "applied": applied}
    if applied and answer_label:
        arguments["answer"] = answer_label[:240]
    answer = _client(env, client).degrade("gate_precedent_record", arguments)
    if answer.ok:
        return {"status": "recorded", "applied": applied}
    return {"status": "unavailable", "reason": answer.reason, "applied": applied}


def _norm_label(value: object) -> str:
    return " ".join(str(value or "").split()).casefold()


def apply_option(question: Mapping[str, Any], decision: Mapping[str, Any]) -> str | None:
    """The option key a binding precedent answers with, or None when apply must not fire."""
    if decision.get("status") != "binding":
        return None
    top = _norm_label(decision.get("top_answer"))
    if not top:
        return None
    for option in _rows(question.get("options")):
        if option.get("key") and _norm_label(option.get("label")) == top:
            return str(option["key"])
    return None


def mirror_ask(
    client: Any | None, question: Mapping[str, Any], environ: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """Asks the same question on the substrate HTIL bus. Never raises."""
    env = os.environ if environ is None else environ
    if mode(env) == "off":
        return {"status": "off"}
    graph = graph_id(env)
    if graph is None:
        return {"status": "unbound", "reason": f"{GRAPH_ENV} is not set"}
    arguments: dict[str, Any] = {
        "project": (env.get(PROJECT_ENV) or "").strip() or DEFAULT_PROJECT,
        "graph_id": graph,
        "header": str(question.get("scope") or "")[:64],
        "question": str(question.get("statement") or "")[:2000],
        "blocking": bool(question.get("blocking", True)),
    }
    context = str(question.get("context") or "").strip()
    if context:
        arguments["why"] = context[:2000]
    options = [
        {
            "label": str(option["label"]),
            **({"description": str(option["consequence"])[:500]} if option.get("consequence") else {}),
        }
        for option in _rows(question.get("options"))
        if option.get("label")
    ][:12]
    if options:
        arguments["options"] = options
    answer = _client(env, client).degrade("htil_ask", arguments)
    if not answer.ok:
        return {"status": "unavailable", "reason": answer.reason}
    reply = _dict(answer.reply)
    return {"status": "asked", "question_id": reply.get("question_id"), "deduped": reply.get("deduped") is True}


def mirror_answer(
    client: Any | None, question_id: str, answer_label: str, answered_by: str, environ: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """Mirrors a ruling to the bus question. Never raises."""
    env = os.environ if environ is None else environ
    if mode(env) == "off":
        return {"status": "off"}
    answer = _client(env, client).degrade(
        "htil_answer", {"question_id": question_id, "answer": answer_label[:500], "answered_by": answered_by}
    )
    if answer.ok:
        return {"status": "answered"}
    return {"status": "unavailable", "reason": answer.reason}


class _Recording:
    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers
        self.calls: list[tuple[str, Any]] = []

    def degrade(self, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        self.calls.append((tool, arguments))
        return self.answers[tool]


_QUESTION = {
    "scope": "phase:83",
    "statement": "Ship it?",
    "blocking": True,
    "options": [
        {"key": "ship", "label": "Ship", "consequence": "go"},
        {"key": "hold", "label": "Hold", "consequence": "wait"},
    ],
}
_BINDING = {
    "recommendation": "answer-from-precedent",
    "matches": [
        {
            "kind": "exact",
            "confidence": "binding",
            "top_answer": "Ship",
            "count": 3,
            "agreement": 1,
            "latest_at": "2026-12-01T00:00:00Z",
            "rulings": [{"question_id": "q1", "answer": "Ship"}],
        }
    ],
    "best": {
        "kind": "exact",
        "confidence": "binding",
        "top_answer": "Ship",
        "count": 3,
        "agreement": 1,
        "latest_at": "2026-12-01T00:00:00Z",
        "rulings": [{"question_id": "q1", "answer": "Ship"}],
    },
}


def _ok(reply: Any) -> Any:
    return substrate_client.Answer(True, reply, False, None)


def _self_test() -> int:
    failures: list[str] = []

    def check(name: str, condition: bool) -> None:
        print(("PASS " if condition else "FAIL ") + name)
        if not condition:
            failures.append(name)

    check(
        "only advise or apply enable",
        mode({PRECEDENT_ENV: " Advise "}) == "advise" and mode({PRECEDENT_ENV: "1"}) == "off",
    )
    off = _Recording({"gate_precedent": _ok(_BINDING)})
    check(
        "off makes no call and decides nothing",
        decide(_QUESTION, environ={}, client=off) == {"mode": "off", "suffix": None, "decision": None}
        and off.calls == [],
    )
    rec = _Recording({"gate_precedent": _ok(_BINDING), "gate_precedent_record": _ok({"ok": True})})
    got = decide(_QUESTION, environ={PRECEDENT_ENV: "advise", GRAPH_ENV: "ut-1"}, client=rec)
    check(
        "a binding precedent decides with a summary",
        got["decision"]["status"] == "binding" and "binding" in (got["suffix"] or ""),
    )
    check("the binding top answer maps to its option key", apply_option(_QUESTION, got["decision"]) == "ship")
    recorded = record_consult(rec, "ut-1", got["decision"], True, "Ship", environ={PRECEDENT_ENV: "apply"})
    check(
        "an application is recorded applied with its answer",
        recorded["status"] == "recorded"
        and rec.calls[-1][1] == {"graph_id": "ut-1", "from": ["q1"], "applied": True, "answer": "Ship"},
    )
    ask = _Recording({"htil_ask": _ok({"question_id": "b1", "deduped": False})})
    mirrored = mirror_ask(ask, _QUESTION, environ={PRECEDENT_ENV: "apply", GRAPH_ENV: "ut-1"})
    check(
        "a mirror ask carries project, graph, options and blocking",
        mirrored["question_id"] == "b1"
        and ask.calls[0][1]["project"] == "gsd-pstack"
        and ask.calls[0][1]["blocking"] is True,
    )
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gate-precedent consult, apply and HTIL mirroring for HITL questions")
    parser.add_argument("--self-test", action="store_true")
    options = parser.parse_args(argv)
    if options.self_test:
        return _self_test()
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
