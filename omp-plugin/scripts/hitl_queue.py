#!/usr/bin/env python3
"""Persisted HITL blocking-question queue for gsd-poteto (v18, stdlib only).

Questions, answers and pause points are append-only JSON lines under
``<root>/.gsd/_hitl/queue.jsonl``. Every check-then-append holds an exclusive
``flock`` on ``queue.lock``, so concurrent writers cannot record duplicate
questions or conflicting answers. A line without its newline is an
interrupted write: readers ignore it and the next writer drops it.

Record kinds:
- ``question``: key (16 lowercase hex), scope, statement, context, options
  [{key, label, consequence}], recommended, blocking, created_at.
- ``answer``: key, option, answered_at, source.  Sources accepted: ``"human"``,
  and ``"substrate-precedent"`` (C2f apply: a binding bus precedent whose
  application the caller recorded first via ``gate_precedent_record``; the queue
  cannot verify the precedent itself — that record is the audit trail). Every
  other autonomous answer is refused.
- ``pause``: scope, point, pending_keys (sorted open question keys),
  created_at.

Rules:
- The question key is ``sha256(scope + "\\n" + normalized statement + "\\n" +
  sorted option keys)[:16]``; whitespace normalization and option order do not
  change the key, the scope does.
- ``enqueue`` dedupes by key (existing key -> deduped, nothing appended).
- ``enqueue_batch`` validates the whole batch first: any finding appends
  nothing (atomic).
- Answers are immutable: the same option again is an idempotent no-op, a
  different option is ``already_answered_conflict``.
- ``pause`` records the exact blocking point with the sorted open question
  keys for the scope; ``resume`` returns that point plus the answers once every
  pending key is answered (exit 3 while any remain open).
- A malformed JSON line fails closed as ``HitlError`` (CLI exit 2).

Exit codes::

    0 EXIT_OK        ok / resumable
    1 EXIT_FINDINGS  refused: validation findings or answer conflict
    2 EXIT_USAGE     bad arguments, unreadable input or corrupt queue store
    3 EXIT_BLOCKED   resume blocked: questions still open

CLI::

    hitl_queue.py enqueue --question FILE [--root R]
    hitl_queue.py batch --file FILE [--root R]
    hitl_queue.py answer --key K --option O [--root R]
    hitl_queue.py list [--scope S] [--status open|answered|all] [--root R]
    hitl_queue.py pause --scope S --point P [--root R]
    hitl_queue.py resume --scope S [--root R]
    hitl_queue.py state [--root R]
    hitl_queue.py --self-test
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypedDict, cast

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import fsio  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Iterable
    from contextlib import AbstractContextManager
    from types import ModuleType

SCHEMA_VERSION = 1
QUEUE_DIR = (".gsd", "_hitl")
QUEUE_FILE = "queue.jsonl"
EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2
EXIT_BLOCKED = 3
SCOPE_RE = re.compile(r"^[a-z]+:[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
OPTION_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,30}$")
KEY_RE = re.compile(r"^[0-9a-f]{16}$")
QUESTION_KEYS = frozenset({"scope", "statement", "context", "options",
                           "recommended", "blocking"})
OPTION_KEYS = frozenset({"key", "label", "consequence"})
RECORD_KINDS = ("question", "answer", "pause")


class HitlError(Exception):
    """Malformed queue store or unreadable memory."""


class QueueState(TypedDict):
    questions: dict[Any, dict[str, Any]]
    answers: dict[Any, dict[str, Any]]
    pauses: list[dict[str, Any]]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _queue_path(root: str | Path) -> Path:
    return Path(root).joinpath(*QUEUE_DIR) / QUEUE_FILE


if TYPE_CHECKING:
    import phase_graph as _GRAPH
else:
    def _load_graph_module():
        spec = importlib.util.spec_from_file_location(
            "hitl_phase_graph", Path(__file__).resolve().parent / "phase_graph.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        return module

    _GRAPH = _load_graph_module()


def _locked(root: str | Path) -> AbstractContextManager[None]:
    return fsio.locked(_queue_path(root).with_name("queue.lock"))


def question_key(scope: str, statement: str, options: Iterable[object]) -> str:
    normalized = " ".join(statement.split())
    keys = sorted(cast(str, o.get("key")) for o in options
                  if isinstance(o, dict) and isinstance(o.get("key"), str))
    payload = f"{scope}\n{normalized}\n" + "\n".join(keys)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def validate_question(question: object) -> list[str]:
    findings: list[str] = []
    if not isinstance(question, dict):
        return ["question must be a JSON object"]
    for key in sorted(set(question) - QUESTION_KEYS):
        findings.append(f"unknown key {key!r}")
    for required in ("scope", "statement", "context", "options", "recommended"):
        if required not in question:
            findings.append(f"missing required field {required!r}")
    scope = question.get("scope")
    if "scope" in question and (not isinstance(scope, str) or SCOPE_RE.fullmatch(scope) is None):
        findings.append(f"scope {scope!r} must match {SCOPE_RE.pattern}")
    statement = question.get("statement")
    if "statement" in question and (not isinstance(statement, str)
                                    or not statement.strip() or len(statement) > 500):
        findings.append("statement must be a non-empty string <= 500 chars")
    context = question.get("context")
    if "context" in question and (not isinstance(context, str) or len(context) > 2000):
        findings.append("context must be a string <= 2000 chars")
    options = question.get("options")
    option_keys: list[str] = []
    if "options" in question:
        if not isinstance(options, list) or not 2 <= len(options) <= 8:
            findings.append("options must be a list of 2..8 objects")
        else:
            for index, option in enumerate(options):
                if not isinstance(option, dict) or set(option) != OPTION_KEYS:
                    findings.append(f"options[{index}] must have exactly key, label, consequence")
                    continue
                okey = option.get("key")
                if not isinstance(okey, str) or OPTION_KEY_RE.fullmatch(okey) is None:
                    findings.append(f"options[{index}].key must match {OPTION_KEY_RE.pattern}")
                elif okey in option_keys:
                    findings.append(f"options[{index}]: duplicate option key {okey!r}")
                else:
                    option_keys.append(okey)
                for field in ("label", "consequence"):
                    value = option.get(field)
                    if not isinstance(value, str) or not value.strip():
                        findings.append(f"options[{index}].{field} must be a non-empty string")
    recommended = question.get("recommended")
    if "recommended" in question and recommended not in option_keys:
        findings.append(f"recommended {recommended!r} is not one of the option keys")
    if "blocking" in question and not isinstance(question.get("blocking"), bool):
        findings.append("blocking must be a boolean")
    return findings


def load_records(root: str | Path) -> list[dict[str, Any]]:
    try:
        lines = _GRAPH.read_jsonl(_queue_path(root))
    except (OSError, UnicodeDecodeError) as exc:
        raise HitlError(f"queue unreadable: {exc}") from exc
    records = []
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError as exc:
            raise HitlError(f"queue line {number}: not valid JSON: {exc}") from exc
        if not isinstance(record, dict) or record.get("kind") not in RECORD_KINDS:
            raise HitlError(f"queue line {number}: unknown record kind")
        records.append(record)
    return records


def queue_state(root: str | Path) -> QueueState:
    questions: dict[Any, dict[str, Any]] = {}
    answers: dict[Any, dict[str, Any]] = {}
    pauses: list[dict[str, Any]] = []
    for record in load_records(root):
        kind = record.get("kind")
        if kind == "question":
            questions.setdefault(record.get("key"), record)
        elif kind == "answer":
            answers.setdefault(record.get("key"), record)
        elif kind == "pause":
            pauses.append(record)
    return {"questions": questions, "answers": answers, "pauses": pauses}


def _append_questions(root: str | Path, records: list[dict[str, Any]]) -> set[str]:
    """Append the question records whose key is still absent; returns their keys."""
    if not records:
        return set()
    with _locked(root):
        known = queue_state(root)["questions"]
        fresh = [r for r in records if r["key"] not in known]
        _GRAPH.append_jsonl(_queue_path(root), fresh)
    return {r["key"] for r in fresh}


def _question_record(question: dict[str, Any], now: str) -> dict[str, Any]:
    key = question_key(question["scope"], question["statement"], question["options"])
    return {
        "kind": "question",
        "key": key,
        "scope": question["scope"],
        "statement": question["statement"],
        "context": question.get("context", ""),
        "options": question["options"],
        "recommended": question["recommended"],
        "blocking": question.get("blocking", True),
        "created_at": now,
    }


def _precedent_module() -> ModuleType | None:
    try:
        here = str(Path(__file__).resolve().parent)
        if here not in sys.path:
            sys.path.insert(0, here)
        import substrate_precedent

        return substrate_precedent
    except Exception:
        return None


def _precedent_decide(question: dict[str, Any]) -> tuple[str | None, dict[str, Any] | None, str]:
    """C2f: (suffix, decision, mode) from substrate_precedent, or (None, None, "off") when unavailable."""
    module = _precedent_module()
    if module is None:
        return None, None, "off"
    try:
        got = module.decide(question)
    except Exception:
        return None, None, "off"
    return got.get("suffix"), got.get("decision"), got.get("mode") or "off"


def _with_precedent(question: dict[str, Any], suffix: str | None) -> dict[str, Any]:
    if not suffix:
        return question
    return {**question, "context": ((question.get("context") or "") + "\n" + suffix)[:2000]}


def _mirror_path(root: str | Path) -> Path:
    return Path(root) / ".gsd" / "_hitl" / "substrate-mirror.json"


def _mirror_load(root: str | Path) -> dict[str, Any]:
    try:
        data = json.loads(_mirror_path(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _mirror_entry(state: dict[str, Any], key: str) -> dict[str, Any]:
    entry = state.get(key)
    return entry if isinstance(entry, dict) else {}


def _mirror_update(root: str | Path, key: str, fields: dict[str, object]) -> None:
    """Merge ``fields`` into one mirror entry under the mirror's lock (best-effort)."""
    path = _mirror_path(root)
    try:
        with fsio.locked(path.with_suffix(".lock")):
            state = _mirror_load(root)
            state[key] = {**_mirror_entry(state, key), **fields}
            fsio.atomic_write_json(path, state)
    except Exception as exc:
        print(f"hitl mirror not updated: {type(exc).__name__}", file=sys.stderr)


def _mirror_ask(root: str | Path, question: dict[str, Any], key: str) -> None:
    """C2f: mirror the ask to the HTIL bus once. Best-effort: never breaks enqueue."""
    module = _precedent_module()
    if module is None:
        return
    if _mirror_entry(_mirror_load(root), key).get("question_id"):
        return
    try:
        result = module.mirror_ask(None, question)
    except Exception:
        return
    _mirror_update(root, key, {"question_id": result.get("question_id"), "ask_status": result.get("status"), "ask_reason": result.get("reason")})


def _mirror_answer(root: str | Path, key: str, option: str, source: str) -> None:
    """C2f: mirror a ruling to the bus. Best-effort: never breaks answering."""
    module = _precedent_module()
    if module is None:
        return
    entry = _mirror_entry(_mirror_load(root), key)
    question_id = entry.get("question_id")
    if not question_id or entry.get("answer_status") == "answered":
        return
    question = queue_state(root)["questions"].get(key) or {}
    label = next((str(o.get("label")) for o in question.get("options", []) if o.get("key") == option), option)
    try:
        result = module.mirror_answer(None, question_id, label, "human" if source == "human" else "substrate-precedent")
    except Exception:
        return
    _mirror_update(root, key, {"answer_status": result.get("status"), "answer_reason": result.get("reason")})


def _record_precedent(module: ModuleType | None, decision: dict[str, Any], applied: bool,
                      answer_label: str | None = None) -> dict[str, Any] | None:
    if module is None:
        return None
    graph = module.graph_id()
    if graph is None:
        return None
    try:
        return cast("dict[str, Any]", module.record_consult(None, graph, decision, applied, answer_label))
    except Exception:
        return None


def _maybe_apply_precedent(root: str | Path, question: dict[str, Any], key: str,
                           decision: dict[str, Any] | None, mode: str, now: str | None = None) -> None:
    """C2f apply: answer from a binding precedent when the application record succeeds. Audit-or-nothing."""
    if decision is None:
        return
    module = _precedent_module()
    if module is None:
        return
    if mode != "apply" or decision.get("status") != "binding":
        _record_precedent(module, decision, False)
        return
    option = module.apply_option(question, decision)
    if option is None:
        _record_precedent(module, decision, False)
        return
    recorded = _record_precedent(module, decision, True, str(decision.get("top_answer")))
    if recorded is None or recorded.get("status") != "recorded":
        return
    code, _payload = answer_question(root, key, option, source="substrate-precedent", now=now)
    if code != EXIT_OK:
        _record_precedent(module, decision, False)

def enqueue(root: str | Path, question: dict[str, Any], *,
            now: str | None = None) -> tuple[int, dict[str, Any]]:
    findings = validate_question(question)
    if findings:
        return EXIT_FINDINGS, {"status": "findings", "findings": findings}
    key = question_key(question["scope"], question["statement"], question["options"])
    state = queue_state(root)
    if key in state["questions"]:
        _mirror_ask(root, state["questions"][key], key)
        if key not in state["answers"]:
            suffix, decision, mode = _precedent_decide(question)
            _maybe_apply_precedent(root, state["questions"][key], key, decision, mode, now=now)
        return EXIT_OK, {"status": "ok", "key": key, "deduped": True, "appended": False}
    suffix, decision, mode = _precedent_decide(question)
    stamp = now or _now()
    if not _append_questions(root, [_question_record(_with_precedent(question, suffix), stamp)]):
        return EXIT_OK, {"status": "ok", "key": key, "deduped": True, "appended": False}
    _mirror_ask(root, question, key)
    _maybe_apply_precedent(root, question, key, decision, mode, now=stamp)
    return EXIT_OK, {"status": "ok", "key": key, "deduped": False, "appended": True}


def enqueue_batch(root: str | Path, questions: list[dict[str, Any]], *,
                  now: str | None = None) -> tuple[int, dict[str, Any]]:
    if not isinstance(questions, list):
        return EXIT_USAGE, {"status": "usage_error", "error": "batch must be a JSON list"}
    findings = []
    for index, question in enumerate(questions):
        for finding in validate_question(question):
            findings.append(f"question #{index}: {finding}")
    if findings:
        return EXIT_FINDINGS, {"status": "findings", "findings": findings}
    state = queue_state(root)
    seen = set(state["questions"])
    handled = set()
    results = []
    new_records = []
    pending = []
    stamp = now or _now()
    for question in questions:
        key = question_key(question["scope"], question["statement"], question["options"])
        if key in seen:
            if key in state["questions"] and key not in handled:
                handled.add(key)
                _mirror_ask(root, state["questions"][key], key)
                if key not in state["answers"]:
                    suffix, decision, mode = _precedent_decide(question)
                    _maybe_apply_precedent(root, state["questions"][key], key, decision, mode, now=now)
            results.append({"key": key, "deduped": True})
            continue
        seen.add(key)
        suffix, decision, mode = _precedent_decide(question)
        new_records.append(_question_record(_with_precedent(question, suffix), stamp))
        pending.append((question, key, decision, mode))
        results.append({"key": key, "deduped": False})
    appended = _append_questions(root, new_records)
    for item in results:
        if item["key"] not in appended:
            item["deduped"] = True
    for question, key, decision, mode in pending:
        if key not in appended:
            continue
        _mirror_ask(root, question, key)
        _maybe_apply_precedent(root, question, key, decision, mode, now=stamp)
    return EXIT_OK, {"status": "ok", "results": results, "appended": len(appended)}


def answer_question(root: str | Path, key: str, option: str, *, source: str="human",
                    now: str | None = None) -> tuple[int, dict[str, Any]]:
    if source not in ("human", "substrate-precedent"):
        return EXIT_FINDINGS, {"status": "findings",
                               "findings": ["source must be human or substrate-precedent: autonomous answers are refused"]}
    record = {"kind": "answer", "key": key, "option": option,
              "answered_at": now or _now(), "source": source}
    with _locked(root):
        state = queue_state(root)
        question = state["questions"].get(key)
        option_keys = [o.get("key") for o in (question or {}).get("options", [])]
        existing = state["answers"].get(key)
        if existing is None and option in option_keys:
            _GRAPH.append_jsonl(_queue_path(root), [record])
    if question is None:
        return EXIT_FINDINGS, {"status": "findings",
                               "findings": [f"unknown question key {key!r}"]}
    if option not in option_keys:
        return EXIT_FINDINGS, {"status": "findings",
                               "findings": [f"option {option!r} is not one of "
                                            f"{', '.join(option_keys)}"]}
    if existing is not None:
        if existing.get("option") == option:
            _mirror_answer(root, key, existing["option"], existing.get("source", source))
            return EXIT_OK, {"status": "ok", "answered": True, "idempotent": True,
                             "answer": existing}
        return EXIT_FINDINGS, {"status": "findings",
                               "findings": [f"already_answered_conflict: question {key!r} "
                                            f"already answered with "
                                            f"{existing.get('option')!r}"]}
    _mirror_answer(root, key, option, source)
    return EXIT_OK, {"status": "ok", "answered": True, "idempotent": False,
                     "answer": record}


def open_questions(state: QueueState, scope: str | None = None) -> list[str]:
    return sorted(key for key, question in state["questions"].items()
                  if key not in state["answers"]
                  and (scope is None or question.get("scope") == scope))


def list_questions(root: str | Path, *, scope: str | None = None,
                   status: str="open") -> tuple[int, dict[str, Any]]:
    if status not in ("open", "answered", "all"):
        return EXIT_USAGE, {"status": "usage_error",
                            "error": "status must be open, answered or all"}
    state = queue_state(root)
    items = []
    for key in sorted(state["questions"]):
        question = state["questions"][key]
        if scope is not None and question.get("scope") != scope:
            continue
        answer = state["answers"].get(key)
        if status == "open" and answer is not None:
            continue
        if status == "answered" and answer is None:
            continue
        item = dict(question)
        item["answered"] = answer is not None
        item["answer"] = answer.get("option") if answer else None
        items.append(item)
    return EXIT_OK, {"status": "ok", "questions": items, "count": len(items)}


def pause(root: str | Path, scope: str, point: str, *,
          now: str | None = None) -> tuple[int, dict[str, Any]]:
    findings = []
    if not isinstance(scope, str) or SCOPE_RE.fullmatch(scope) is None:
        findings.append(f"scope {scope!r} must match {SCOPE_RE.pattern}")
    if not isinstance(point, str) or not point.strip() or len(point) > 300:
        findings.append("point must be a non-empty string <= 300 chars")
    if findings:
        return EXIT_FINDINGS, {"status": "findings", "findings": findings}
    with _locked(root):
        pending = open_questions(queue_state(root), scope=scope)
        if pending:
            _GRAPH.append_jsonl(_queue_path(root), [
                {"kind": "pause", "scope": scope, "point": point.strip(),
                 "pending_keys": pending, "created_at": now or _now()}])
    if not pending:
        return EXIT_FINDINGS, {"status": "findings",
                               "findings": [f"no open questions for scope {scope!r}"]}
    return EXIT_OK, {"status": "ok", "scope": scope, "point": point.strip(),
                     "pending_keys": pending}


def resume(root: str | Path, scope: str) -> tuple[int, dict[str, Any]]:
    state = queue_state(root)
    pauses = [p for p in state["pauses"] if p.get("scope") == scope]
    if not pauses:
        return EXIT_FINDINGS, {"status": "findings",
                               "findings": [f"no pause recorded for scope {scope!r}"]}
    last = pauses[-1]
    pending = list(last.get("pending_keys") or [])
    still_open = [key for key in pending if key not in state["answers"]]
    answers = [{"key": key, "option": state["answers"][key].get("option")}
               for key in sorted(pending) if key in state["answers"]]
    if still_open:
        return EXIT_BLOCKED, {"status": "blocked", "resumable": False, "scope": scope,
                              "point": last.get("point"), "open": still_open,
                              "answers": answers}
    return EXIT_OK, {"status": "ok", "resumable": True, "scope": scope,
                     "point": last.get("point"), "answers": answers}


def _print(payload: object) -> None:
    print(json.dumps(payload, sort_keys=True, indent=2))


def _self_test() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        question = {
            "scope": "phase:74-demo", "statement": "Which migration path?",
            "context": "two options", "recommended": "keep",
            "options": [
                {"key": "keep", "label": "Keep", "consequence": "no change"},
                {"key": "drop", "label": "Drop", "consequence": "data loss"},
            ],
        }
        code, payload = enqueue(root, question)
        if code != EXIT_OK or not payload.get("appended"):
            return 1
        key = payload["key"]
        code, payload = enqueue(root, question)
        if code != EXIT_OK or not payload.get("deduped"):
            return 1
        code, payload = pause(root, "phase:74-demo", "step 2")
        if code != EXIT_OK:
            return 1
        code, payload = resume(root, "phase:74-demo")
        if code != EXIT_BLOCKED:
            return 1
        code, payload = answer_question(root, key, "keep")
        if code != EXIT_OK:
            return 1
        code, payload = answer_question(root, key, "keep")
        if code != EXIT_OK or not payload.get("idempotent"):
            return 1
        code, payload = answer_question(root, key, "drop")
        if code != EXIT_FINDINGS:
            return 1
        code, payload = resume(root, "phase:74-demo")
        if code != EXIT_OK or payload.get("answers") != [{"key": key, "option": "keep"}]:
            return 1
        print("ok")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Persisted HITL blocking-question queue")
    parser.add_argument("--self-test", action="store_true")
    default_root = str(Path(__file__).resolve().parents[2])
    sub = parser.add_subparsers(dest="command")

    p_enqueue = sub.add_parser("enqueue")
    p_enqueue.add_argument("--question", required=True)
    p_enqueue.add_argument("--root", default=default_root)

    p_batch = sub.add_parser("batch")
    p_batch.add_argument("--file", required=True)
    p_batch.add_argument("--root", default=default_root)

    p_answer = sub.add_parser("answer")
    p_answer.add_argument("--key", required=True)
    p_answer.add_argument("--option", required=True)
    p_answer.add_argument("--root", default=default_root)

    p_list = sub.add_parser("list")
    p_list.add_argument("--scope", default=None)
    p_list.add_argument("--status", default="open")
    p_list.add_argument("--root", default=default_root)

    p_pause = sub.add_parser("pause")
    p_pause.add_argument("--scope", required=True)
    p_pause.add_argument("--point", required=True)
    p_pause.add_argument("--root", default=default_root)

    p_resume = sub.add_parser("resume")
    p_resume.add_argument("--scope", required=True)
    p_resume.add_argument("--root", default=default_root)

    p_state = sub.add_parser("state")
    p_state.add_argument("--root", default=default_root)

    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if not args.command:
        parser.print_help()
        return EXIT_USAGE
    try:
        if args.command == "enqueue":
            try:
                question = json.loads(Path(args.question).read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                _print({"status": "usage_error", "error": str(exc)})
                return EXIT_USAGE
            code, payload = enqueue(args.root, question)
        elif args.command == "batch":
            try:
                questions = json.loads(Path(args.file).read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                _print({"status": "usage_error", "error": str(exc)})
                return EXIT_USAGE
            code, payload = enqueue_batch(args.root, questions)
        elif args.command == "answer":
            code, payload = answer_question(args.root, args.key, args.option)
        elif args.command == "list":
            code, payload = list_questions(args.root, scope=args.scope,
                                           status=args.status)
        elif args.command == "pause":
            code, payload = pause(args.root, args.scope, args.point)
        elif args.command == "resume":
            code, payload = resume(args.root, args.scope)
        else:
            state = queue_state(args.root)
            code, payload = EXIT_OK, {
                "schema_version": SCHEMA_VERSION,
                "questions": len(state["questions"]),
                "answers": len(state["answers"]),
                "pauses": len(state["pauses"]),
                "open": open_questions(state),
            }
    except HitlError as exc:
        _print({"status": "usage_error", "error": str(exc)})
        return EXIT_USAGE
    _print(payload)
    return code


if __name__ == "__main__":
    sys.exit(main())
