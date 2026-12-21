#!/usr/bin/env python3
"""Persisted HITL blocking-question queue for gsd-poteto (v18, stdlib only).

Questions, answers and pause points are append-only JSON lines under
``<root>/.gsd/_hitl/queue.jsonl``.  The file is guarded with ``fcntl.flock``
while appending.

Record kinds:
- ``question``: key (16 lowercase hex), scope, statement, context, options
  [{key, label, consequence}], recommended, blocking, created_at.
- ``answer``: key, option, answered_at, source.  Only source ``"human"`` is
  accepted: an autonomous path never fabricates an answer.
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
import fcntl
import hashlib
import json
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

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


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _queue_path(root) -> Path:
    return Path(root).joinpath(*QUEUE_DIR) / QUEUE_FILE


def question_key(scope: str, statement: str, options) -> str:
    normalized = " ".join(statement.split())
    keys = sorted(o.get("key") for o in options
                  if isinstance(o, dict) and isinstance(o.get("key"), str))
    payload = f"{scope}\n{normalized}\n" + "\n".join(keys)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def validate_question(question) -> list:
    findings = []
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
    option_keys = []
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


def load_records(root) -> list:
    path = _queue_path(root)
    if not path.is_file():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise HitlError(f"queue unreadable: {exc}")
    records = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError as exc:
            raise HitlError(f"queue line {number}: not valid JSON: {exc}")
        if not isinstance(record, dict) or record.get("kind") not in RECORD_KINDS:
            raise HitlError(f"queue line {number}: unknown record kind")
        records.append(record)
    return records


def queue_state(root) -> dict:
    questions = {}
    answers = {}
    pauses = []
    for record in load_records(root):
        kind = record.get("kind")
        if kind == "question":
            questions.setdefault(record.get("key"), record)
        elif kind == "answer":
            answers.setdefault(record.get("key"), record)
        elif kind == "pause":
            pauses.append(record)
    return {"questions": questions, "answers": answers, "pauses": pauses}


def _append_records(root, records) -> None:
    if not records:
        return
    path = _queue_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            for record in records:
                handle.write(json.dumps(record, sort_keys=True) + "\n")
            handle.flush()
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _question_record(question: dict, now: str) -> dict:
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


def _precedent_context(question):
    """C2f: the substrate precedent summary for this question, or None. Advisory only: never blocks or answers."""
    try:
        here = str(Path(__file__).resolve().parent)
        if here not in sys.path:
            sys.path.insert(0, here)
        import substrate_precedent

        return substrate_precedent.precedent_context(question)
    except Exception:
        return None


def _with_precedent(question):
    suffix = _precedent_context(question)
    if not suffix:
        return question
    return {**question, "context": ((question.get("context") or "") + "\n" + suffix)[:2000]}


def enqueue(root, question, *, now=None):
    findings = validate_question(question)
    if findings:
        return EXIT_FINDINGS, {"status": "findings", "findings": findings}
    key = question_key(question["scope"], question["statement"], question["options"])
    state = queue_state(root)
    if key in state["questions"]:
        return EXIT_OK, {"status": "ok", "key": key, "deduped": True, "appended": False}
    _append_records(root, [_question_record(_with_precedent(question), now or _now())])
    return EXIT_OK, {"status": "ok", "key": key, "deduped": False, "appended": True}


def enqueue_batch(root, questions, *, now=None):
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
    results = []
    new_records = []
    stamp = now or _now()
    for question in questions:
        key = question_key(question["scope"], question["statement"], question["options"])
        if key in seen:
            results.append({"key": key, "deduped": True})
            continue
        seen.add(key)
        new_records.append(_question_record(_with_precedent(question), stamp))
        results.append({"key": key, "deduped": False})
    _append_records(root, new_records)
    return EXIT_OK, {"status": "ok", "results": results, "appended": len(new_records)}


def answer_question(root, key, option, *, source="human", now=None):
    if source != "human":
        return EXIT_FINDINGS, {"status": "findings",
                               "findings": ["source must be human: autonomous answers are refused"]}
    state = queue_state(root)
    question = state["questions"].get(key)
    if question is None:
        return EXIT_FINDINGS, {"status": "findings",
                               "findings": [f"unknown question key {key!r}"]}
    option_keys = [o.get("key") for o in question.get("options", [])]
    if option not in option_keys:
        return EXIT_FINDINGS, {"status": "findings",
                               "findings": [f"option {option!r} is not one of "
                                            f"{', '.join(option_keys)}"]}
    existing = state["answers"].get(key)
    if existing is not None:
        if existing.get("option") == option:
            return EXIT_OK, {"status": "ok", "answered": True, "idempotent": True,
                             "answer": existing}
        return EXIT_FINDINGS, {"status": "findings",
                               "findings": [f"already_answered_conflict: question {key!r} "
                                            f"already answered with "
                                            f"{existing.get('option')!r}"]}
    record = {"kind": "answer", "key": key, "option": option,
              "answered_at": now or _now(), "source": "human"}
    _append_records(root, [record])
    return EXIT_OK, {"status": "ok", "answered": True, "idempotent": False,
                     "answer": record}


def open_questions(state: dict, scope=None) -> list:
    return sorted(key for key, question in state["questions"].items()
                  if key not in state["answers"]
                  and (scope is None or question.get("scope") == scope))


def list_questions(root, *, scope=None, status="open"):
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


def pause(root, scope, point, *, now=None):
    findings = []
    if not isinstance(scope, str) or SCOPE_RE.fullmatch(scope) is None:
        findings.append(f"scope {scope!r} must match {SCOPE_RE.pattern}")
    if not isinstance(point, str) or not point.strip() or len(point) > 300:
        findings.append("point must be a non-empty string <= 300 chars")
    if findings:
        return EXIT_FINDINGS, {"status": "findings", "findings": findings}
    state = queue_state(root)
    pending = open_questions(state, scope=scope)
    if not pending:
        return EXIT_FINDINGS, {"status": "findings",
                               "findings": [f"no open questions for scope {scope!r}"]}
    record = {"kind": "pause", "scope": scope, "point": point.strip(),
              "pending_keys": pending, "created_at": now or _now()}
    _append_records(root, [record])
    return EXIT_OK, {"status": "ok", "scope": scope, "point": point.strip(),
                     "pending_keys": pending}


def resume(root, scope):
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


def _print(payload) -> None:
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


def main(argv=None) -> int:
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
