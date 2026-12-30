#!/usr/bin/env python3
"""Continuum adapter for Core's C1 runner FSM (gsd-pstack, Wave 3).

Mapping contract (kernel/adapters/core.md, kernel spec 1.0.0):

    Core state    Kernel state   Via
    ----------    ------------   -------------------------------------
    selected      proposed       node creation (no kernel event)
    running       active         ACTIVATE
    verifying     active         NO kernel event — verification is work
                                 inside active; the verdict that ends it
                                 is the LAND evidence
    done          landed         LAND only, with a continuum_receipts
                                 row seeded from the validated verdict
    blocked       held           BLOCK (origin recorded; C1's `blocked`
                                 is terminal — the anti-pattern this
                                 adapter removes: a held node resumes
                                 in place)
    failed        held           HOLD with the failure reason; retry is
                                 RESUME, abandonment is REPROPOSE + a
                                 new node
    parked-hitl   gated          GATE, question = the ambiguity

C2 (`run_record.py`: planned/running/done/failed) maps identically —
planned->proposed, running->active, done->landed via LAND, failed->held
via HOLD — and is SUPERSEDED by this C1 mapping: the two divergent
run-record contracts converge on the continuum. C2 is documented here,
not built; retiring it is a later strangler step, gated on conformance.

Mirror discipline: every mirror goes through continuum_bridge.mjs,
which implements the kernel driver discipline (SPEC §6). Mirror
failures NEVER raise into the runner: the pending mirror is appended
to <repo>/.gsd/_continuum/outbox.jsonl and the caller gets
{"mirrored": False, "outboxed": True, "error": ...}; flush_outbox()
replays the queue in order. Machine refusals are not failures and are
never outboxed — a refusal is recorded in the result
({"mirrored": False, "refused": True, "why": ...}), never mirrored.

Operator off-switch: CONTINUUM_MIRROR=0 disables mirroring entirely
(mirror calls return {"mirrored": False, "disabled": True}); the
runner's own behaviour is unaffected either way. Graph override:
CONTINUUM_GRAPH (or the `graph` argument) names the graph run nodes
live under; the default graph is "core-runs".

Standard library only, like the rest of the Core tooling.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, cast

HERE = Path(__file__).resolve().parent
BRIDGE = HERE / "continuum_bridge.mjs"
DEFAULT_GRAPH = "core-runs"
OUTBOX_REL = Path(".gsd") / "_continuum" / "outbox.jsonl"

# --- mapping tables (core.md) -------------------------------------------

STATE_MAP = {
    "selected": "proposed",
    "running": "active",
    "verifying": "active",
    "done": "landed",
    "blocked": "held",
    "failed": "held",
    "parked-hitl": "gated",
}

# C2 run_record.py vocabulary, superseded by the C1 mapping above.
C2_STATE_MAP = {
    "planned": "proposed",
    "running": "active",
    "done": "landed",
    "failed": "held",
}

VERIFICATION_NOOP_WHY = "verification is inside active"


def kernel_event_for(before: str, after: str) -> dict[str, Any]:
    """The kernel event (if any) mirroring one C1 transition.

    Returns one of:
      {"event": "ACTIVATE"|"GATE_APPROVE"|"BLOCK"|"HOLD"|"GATE"}
      {"event": "LAND", "needs_verdict": True}
      {"noop": True, "why": ...}   — no kernel event exists for this edge
    Raises ValueError for a state outside the C1 vocabulary.
    """
    if before not in STATE_MAP or after not in STATE_MAP:
        raise ValueError(f"unmapped C1 transition {before!r} -> {after!r}")
    if after == "verifying" or (before == "verifying" and after == "running"):
        return {"noop": True, "why": VERIFICATION_NOOP_WHY}
    if after == "done":
        return {"event": "LAND", "needs_verdict": True}
    if after == "blocked":
        return {"event": "BLOCK"}
    if after == "failed":
        return {"event": "HOLD"}
    if after == "parked-hitl":
        return {"event": "GATE"}
    if after == "running" and before == "selected":
        return {"event": "ACTIVATE"}
    if after == "running" and before == "parked-hitl":
        return {"event": "GATE_APPROVE"}
    return {"noop": True, "why": f"no kernel event for {before} -> {after}"}


# --- node ids ------------------------------------------------------------


def sanitise(part: str) -> str:
    """Slugify one node-id component: [A-Za-z0-9_-] only, no dots,
    whitespace, slashes, quotes or other SQL/segment metacharacters."""
    return re.sub(r"[^A-Za-z0-9_-]+", "-", str(part)).strip("-")


def _slug(part: str) -> str:
    """Lossless-appended slug: unchanged when already slug-safe, else
    the sanitised form plus a digest of the raw value, so distinct ids
    that sanitise alike (``run.1`` vs ``run-1``, ``a/b`` vs ``a-b``)
    never collide onto one node."""
    raw = str(part)
    slug = sanitise(raw)
    if slug == raw and slug:
        return slug
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8]
    return f"{slug or 'x'}-{digest}"


def graph_id(graph: str | None = None) -> str:
    raw = graph or os.environ.get("CONTINUUM_GRAPH") or DEFAULT_GRAPH
    return _slug(raw) if sanitise(raw) else DEFAULT_GRAPH


def node_id_for(tool: str, run_id: str, graph: str | None = None) -> str:
    return f"{graph_id(graph)}/{_slug(tool)}-{_slug(run_id)}"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _mirroring_enabled() -> bool:
    return os.environ.get("CONTINUUM_MIRROR", "1") != "0"


def _kernel_package() -> Path:
    default = Path.home() / "src/wave3/continuum-kernel/package"
    return Path(os.environ.get("CONTINUUM_KERNEL_PACKAGE") or default)


def plane_installed() -> bool:
    """Whether this host has a continuum plane at all. On a host without one
    the runner leaves the mirror out, so its output is the local record's."""
    return _kernel_package().is_dir()


# --- bridge plumbing ------------------------------------------------------


class BridgeError(RuntimeError):
    """The bridge subprocess failed (plane unreachable, bad output...)."""


class UnavailableError(BridgeError):
    """Plane prerequisites are absent on this host: never spawn the
    bridge and never outbox (the entry could never replay here)."""


def _bridge_timeout(timeout: int | None = None) -> int:
    if timeout is not None:
        return timeout
    try:
        return int(os.environ.get("CONTINUUM_BRIDGE_TIMEOUT_S", "30"))
    except ValueError:
        return 30


def _plane_unavailable() -> str | None:
    home = Path.home()
    if not BRIDGE.exists():
        return f"bridge missing: {BRIDGE}"
    if shutil.which("node") is None:
        return "node binary not found"
    pkg = _kernel_package()
    if not pkg.is_dir():
        return f"kernel package missing: {pkg}"
    bendsql = os.environ.get("CONTINUUM_BENDSQL") or str(home / "src/wave3/continuum-tools/bendsql")
    if "/" in bendsql:
        if not (Path(bendsql).exists() and os.access(bendsql, os.X_OK)):
            return f"bendsql missing/not executable: {bendsql}"
    elif shutil.which(bendsql) is None:
        return f"bendsql not found: {bendsql}"
    pass_file = Path(os.environ.get("CONTINUUM_PASS_FILE") or home / ".continuum/databend-omega.pass")
    if not pass_file.exists():
        return f"password file missing: {pass_file}"
    publish_py = Path(os.environ.get("CONTINUUM_PUBLISH_PY") or HERE / "continuum_publish.py")
    if not publish_py.exists():
        return f"publisher missing: {publish_py}"
    python = Path(os.environ.get("CONTINUUM_PYTHON") or home / "src/wave3/continuum-tools/.venv/bin/python")
    if not python.exists():
        return f"publisher python missing: {python}"
    return None


def _bridge(args: list[str], timeout: int | None = None) -> tuple[int, dict[str, Any], str]:
    unavailable = _plane_unavailable()
    if unavailable:
        raise UnavailableError(f"continuum plane unavailable: {unavailable}")
    proc = subprocess.run(
        ["node", str(BRIDGE), *args],
        capture_output=True,
        text=True,
        timeout=_bridge_timeout(timeout),
    )
    out = proc.stdout.strip()
    try:
        payload = json.loads(out) if out else {}
    except ValueError:
        payload = {"raw": out}
    return proc.returncode, payload, proc.stderr.strip()


def _bridge_create(node_id: str, title: str, owner: str, timeout: int | None = None) -> dict[str, Any]:
    code, payload, err = _bridge(["create", node_id, title, owner], timeout=timeout)
    if code != 0:
        raise BridgeError(f"bridge create failed ({code}): {err or payload}")
    return payload


def _bridge_step(
    node_id: str, title: str, owner: str, event: dict[str, Any], timeout: int | None = None
) -> dict[str, Any]:
    """One kernel event through the bridge.

    Returns {"mirrored": True, ...} on success or
    {"mirrored": False, "refused": True, "why": ...} on a machine /
    evidence refusal. Raises BridgeError on bridge/plane failure.
    """
    fd, tmp = tempfile.mkstemp(suffix=".json", prefix="continuum-event-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(event, handle)
        code, payload, err = _bridge(["step", node_id, title, owner, tmp], timeout=timeout)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    if code == 3 and payload.get("refused"):
        return {"mirrored": False, "refused": True, "why": payload.get("why", "")}
    if code != 0:
        raise BridgeError(f"bridge step failed ({code}): {err or payload}")
    return {"mirrored": True, **payload}


def seed_receipt(
    receipt_id: str, tool: str, outcome: str, detail: str, correlation: str = "", timeout: int | None = None
) -> dict[str, Any]:
    code, payload, err = _bridge(["seed-receipt", receipt_id, tool, outcome, detail, correlation], timeout=timeout)
    if code != 0:
        raise BridgeError(f"bridge seed-receipt failed ({code}): {err or payload}")
    return payload


def node_state(node_id: str) -> dict[str, Any]:
    """Current snapshot summary for a node; {"exists": False} when the
    node is unknown or the plane cannot be reached (never raises)."""
    if not _mirroring_enabled():
        return {"exists": False, "disabled": True, "node_id": node_id}
    try:
        code, payload, _err = _bridge(["state", node_id])
    except Exception:
        return {"exists": False, "node_id": node_id}
    if code != 0:
        return {"exists": False, "node_id": node_id}
    return payload


def board(prefix: str) -> list[dict[str, Any]]:
    code, payload, err = _bridge(["board", prefix])
    if code != 0:
        raise BridgeError(f"bridge board failed ({code}): {err or payload}")
    return cast("list[dict[str, Any]]", payload.get("results", []))


def drive_event(
    node_id: str,
    event: dict[str, Any],
    title: str = "",
    owner: str = "core",
    repo: Path | None = None,
    timeout: int | None = None,
) -> dict[str, Any]:
    """Drive one raw kernel event on a node (scenario / operator use).

    Unlike the mirror_* API this does not outbox: the caller asked for
    the event directly and gets the refusal or the BridgeError in hand.
    """
    if not _mirroring_enabled():
        return {"mirrored": False, "disabled": True}
    try:
        return _bridge_step(node_id, title or node_id, owner, event, timeout=timeout)
    except Exception as exc:
        return {"mirrored": False, "error": str(exc)}


# --- outbox -----------------------------------------------------------------


@contextlib.contextmanager
def _outbox_lock(repo: Path) -> Iterator[None]:
    """Exclusive flock on <outbox>.lock serialising append vs flush rewrite."""
    path = Path(repo) / OUTBOX_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path.parent / (path.name + ".lock"), os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        os.close(fd)


def _append_outbox(repo: Path | None, entry: dict[str, Any]) -> bool:
    if repo is None:
        return False
    try:
        path = Path(repo) / OUTBOX_REL
        with _outbox_lock(Path(repo)):
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps({**entry, "queued_at": _now()}) + "\n")
        return True
    except OSError:
        return False


def _outboxed(repo: Path | None, entry: dict[str, Any], exc: Exception) -> dict[str, Any]:
    queued = _append_outbox(repo, entry)
    return {"mirrored": False, "outboxed": queued, "error": str(exc)}


def flush_outbox(repo: Path, timeout: int | None = None) -> dict[str, Any]:
    """Replay queued mirrors strictly in order; stop at the first failure.

    In-order contract: an entry that errors or is refused is kept,
    and every later entry is kept unattempted — replaying a successor
    against a node missing its head entry's effect would refuse it
    and (previously) permanently discard it. Only malformed/torn
    lines are dropped (they can never replay). Successful and noop
    entries count as replayed. Stopping at the first failure also
    bounds a flush against a hanging plane to one bridge timeout.
    The snapshot is taken under the outbox lock, replay runs
    unlocked, and the rewrite re-reads under the lock, preserving
    entries appended meanwhile.
    """
    path = Path(repo) / OUTBOX_REL
    if not path.exists():
        return {"replayed": 0, "remaining": 0}
    with _outbox_lock(Path(repo)):
        raw_lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    snapshot_lines: list[str] = []
    entries: list[Any] = []
    for line in raw_lines:
        if not line.strip():
            continue
        snapshot_lines.append(line)
        try:
            entries.append(json.loads(line))
        except ValueError:
            continue  # torn final line: drop, never block the queue
    remaining: list[dict[str, Any]] = []
    replayed = 0
    for idx, entry in enumerate(entries):
        try:
            if timeout is None:
                result = _replay(entry, Path(repo))
            else:
                result = _replay(entry, Path(repo), timeout=timeout)
        except Exception as exc:
            result = {"mirrored": False, "error": str(exc)}
        if result.get("malformed"):
            continue
        if result.get("mirrored") or result.get("noop"):
            replayed += 1
            continue
        remaining.extend(entries[idx:])
        break
    with _outbox_lock(Path(repo)):
        current = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        seen = Counter(snapshot_lines)
        new_lines = []
        for line in current:
            if seen[line] > 0:
                seen[line] -= 1
            else:
                new_lines.append(line)
        final = [json.dumps(e) for e in remaining] + new_lines
        if final:
            fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write("".join(line + "\n" for line in final))
                os.replace(tmp, path)
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
        else:
            path.unlink(missing_ok=True)
    return {"replayed": replayed, "remaining": len(final)}


def _replay(entry: dict[str, Any], repo: Path, timeout: int | None = None) -> dict[str, Any]:
    def malformed(why: str) -> dict[str, Any]:
        return {"mirrored": False, "error": why, "malformed": True}

    if not isinstance(entry, dict):
        return malformed(f"outbox entry is not an object: {entry!r}")
    op = entry.get("op")
    try:
        if op == "dispatch":
            if not isinstance(entry.get("record"), dict):
                return malformed("dispatch entry carries no record object")
            return mirror_dispatch(
                entry["record"], repo=repo, node_id=entry.get("node_id"), _replay=True, timeout=timeout
            )
        if op == "transition":
            if not isinstance(entry.get("before"), str) or not isinstance(entry.get("after"), str):
                return malformed("transition entry missing before/after")
            if entry.get("record") is not None and not isinstance(entry.get("record"), dict):
                return malformed("transition entry record is not an object")
            if entry.get("verdict") is not None and not isinstance(entry.get("verdict"), dict):
                return malformed("transition entry verdict is not an object")
            if entry.get("after") == "done":
                errors = _verdict_errors(entry.get("verdict"), repo)
                if errors:
                    return malformed("LAND entry carries no valid passing verdict: " + "; ".join(errors))
            return mirror_transition(
                entry["before"],
                entry["after"],
                verdict=entry.get("verdict"),
                record=entry.get("record"),
                repo=repo,
                note=entry.get("note", ""),
                node_id=entry.get("node_id"),
                _replay=True,
                timeout=timeout,
            )
        if op == "park":
            if not isinstance(entry.get("source"), dict) or not isinstance(entry.get("question"), str):
                return malformed("park entry missing source/question")
            return mirror_park(
                entry["source"],
                entry["question"],
                repo=repo,
                node_id=entry.get("node_id"),
                _replay=True,
                timeout=timeout,
            )
    except Exception as exc:
        return {"mirrored": False, "error": str(exc)}
    return malformed(f"unknown outbox op {op!r}")


# --- mirror API ---------------------------------------------------------------


def _record_node(record: dict[str, Any] | None, node_id: str | None, graph: str | None = None) -> str | None:
    if node_id:
        return node_id
    if record and record.get("tool") and record.get("run_id"):
        return node_id_for(record["tool"], record["run_id"], graph)
    return None


def mirror_dispatch(
    record: dict[str, Any],
    repo: Path | None = None,
    node_id: str | None = None,
    graph: str | None = None,
    _replay: bool = False,
    timeout: int | None = None,
) -> dict[str, Any]:
    """Node creation at `selected`: the node exists at proposed.

    No kernel event — creation is registration plus the initial
    snapshot. Never raises; failures go to the outbox.
    """
    if not _mirroring_enabled():
        return {"mirrored": False, "disabled": True}
    node = _record_node(record, node_id, graph)
    if node is None:
        return {"mirrored": False, "why": "record carries no tool/run_id"}
    try:
        created = _bridge_create(node, f"core run {record.get('run_id', '')}", "core-runner", timeout=timeout)
        return {"mirrored": True, "node_id": node, **created}
    except UnavailableError as exc:
        return {"mirrored": False, "unavailable": True, "error": str(exc)}
    except Exception as exc:
        if _replay:
            return {"mirrored": False, "error": str(exc)}
        return _outboxed(repo, {"op": "dispatch", "record": record, "node_id": node}, exc)


def _verdict_errors(verdict: object, repo: Path | None = None) -> list[str]:
    """Evidence rules a LAND verdict must satisfy here (mirrors the
    runner's validate_verdict minus the leg registry, which only the
    runner knows): result exactly 'pass', at least one check, and
    every check carrying exactly one valid evidence form. Applied on
    every LAND path — direct and outbox replay alike — so a crafted
    outbox entry can never mint passing evidence."""
    errors: list[str] = []
    if not isinstance(verdict, dict):
        return ["verdict must be a JSON object"]
    if not verdict.get("leg"):
        errors.append("verdict leg is missing")
    if verdict.get("result") != "pass":
        errors.append(f"verdict result must be 'pass' (got {verdict.get('result')!r})")
    checks = verdict.get("checks")
    if not isinstance(checks, list) or not checks:
        errors.append("verdict must carry at least one check")
        checks = []
    for i, check in enumerate(checks):
        if not isinstance(check, dict) or not check.get("name"):
            errors.append(f"check {i}: missing name")
            continue
        evidence = check.get("evidence")
        if not isinstance(evidence, dict):
            errors.append(f"check {check['name']!r}: no evidence object")
            continue
        has_command = "command" in evidence
        has_artefact = "artefact" in evidence
        if has_command == has_artefact:
            errors.append(
                f"check {check['name']!r}: evidence must be exactly one of {{command, exit_code}} or {{artefact}}"
            )
        elif has_command:
            if not evidence.get("command") or evidence.get("exit_code") != 0:
                errors.append(
                    f"check {check['name']!r}: command evidence needs a "
                    f"command with exit_code 0 (got {evidence.get('exit_code')!r})"
                )
        else:
            artefact = evidence.get("artefact")
            if not isinstance(artefact, str) or not artefact:
                errors.append(f"check {check['name']!r}: artefact evidence must be a path")
            elif repo is not None and not (Path(repo) / artefact).exists():
                errors.append(f"check {check['name']!r}: artefact evidence {artefact!r} does not exist under the repo")
    return errors


def _verdict_receipt(record: dict[str, Any], verdict: dict[str, Any], graph: str | None = None) -> tuple[str, str]:
    """(receipt_id, detail) seeded from a validated verdict.

    The id carries graph, tool and run_id (losslessly slugged) plus a
    digest of the raw triple, so distinct runs — including ones whose
    ids differ only by dots, whitespace or dash runs, and same-id runs
    under different tools — never collide onto one receipt."""
    gid = graph_id(graph)
    tool = str(record.get("tool", "unknown"))
    run_id = str(record.get("run_id", "unknown"))
    digest = hashlib.sha256(f"{gid}\0{tool}\0{run_id}".encode("utf-8")).hexdigest()[:16]
    receipt_id = f"rcpt-{gid}-{_slug(tool)}-{_slug(run_id)}-{digest}-verdict"
    checks = []
    for check in verdict.get("checks") or []:
        evidence = check.get("evidence") or {}
        if "command" in evidence:
            checks.append(
                f"{check.get('name')}: command {evidence.get('command')!r} exit_code {evidence.get('exit_code')}"
            )
        else:
            checks.append(f"{check.get('name')}: artefact {evidence.get('artefact')}")
    detail = (
        f"run record {record.get('record_path')}; verdict leg "
        f"{verdict.get('leg')}; result {verdict.get('result')}; "
        f"checks: {'; '.join(checks)}"
    )
    return receipt_id, detail


def mirror_transition(
    before: str,
    after: str,
    verdict: dict[str, Any] | None = None,
    record: dict[str, Any] | None = None,
    repo: Path | None = None,
    note: str = "",
    node_id: str | None = None,
    graph: str | None = None,
    _replay: bool = False,
    timeout: int | None = None,
) -> dict[str, Any]:
    """Mirror one C1 transition (before -> after) onto the continuum.

    `record` is the run record (post-transition, as persisted by the
    runner); `verdict` is the validated verdict for a ->done edge.
    Never raises; failures go to the outbox.
    """
    if not _mirroring_enabled():
        return {"mirrored": False, "disabled": True}
    try:
        mapping = kernel_event_for(before, after)
    except ValueError as exc:
        return {"mirrored": False, "why": str(exc)}
    if mapping.get("noop"):
        return {"mirrored": False, "noop": True, "why": mapping["why"]}
    node = _record_node(record, node_id, graph)
    if node is None:
        return {"mirrored": False, "why": "record carries no tool/run_id"}
    title = f"core run {record.get('run_id', '')}" if record else node
    try:
        event_name = mapping["event"]
        if event_name == "LAND":
            if not verdict or not record:
                return {
                    "mirrored": False,
                    "refused": True,
                    "why": "LAND needs the validated verdict and the run record",
                    "node_id": node,
                }
            errors = _verdict_errors(verdict, repo)
            if errors:
                return {
                    "mirrored": False,
                    "refused": True,
                    "why": "LAND refused: " + "; ".join(errors),
                    "node_id": node,
                }
            receipt_id, detail = _verdict_receipt(record, verdict, graph)
            seed_receipt(
                receipt_id,
                record.get("tool", "runner"),
                verdict["result"],
                detail,
                correlation=record.get("run_id", ""),
                timeout=timeout,
            )
            event = {"type": "LAND", "evidenceRef": f"ledger://receipts/{receipt_id}"}
        elif event_name == "BLOCK":
            event = {"type": "BLOCK", "reason": note or "blocked"}
        elif event_name == "HOLD":
            event = {"type": "HOLD", "reason": note or "failed"}
        elif event_name == "GATE":
            event = {"type": "GATE", "question": note or "parked for a human decision"}
        elif event_name == "GATE_APPROVE":
            event = {"type": "GATE_APPROVE", "note": note or "selection resolved"}
        else:  # ACTIVATE
            event = {"type": "ACTIVATE"}
        result = _bridge_step(node, title, "core-runner", event, timeout=timeout)
        return {**result, "node_id": node, "event": event_name}
    except UnavailableError as exc:
        return {"mirrored": False, "unavailable": True, "error": str(exc)}
    except Exception as exc:
        if _replay:
            return {"mirrored": False, "error": str(exc)}
        return _outboxed(
            repo,
            {
                "op": "transition",
                "before": before,
                "after": after,
                "verdict": verdict,
                "record": record,
                "note": note,
                "node_id": node,
            },
            exc,
        )


def mirror_park(
    record_or_selection: dict[str, Any],
    question: str,
    repo: Path | None = None,
    node_id: str | None = None,
    graph: str | None = None,
    _replay: bool = False,
    timeout: int | None = None,
) -> dict[str, Any]:
    """Park a run (or a parked selection) at gated via GATE.

    The kernel sequence is ACTIVATE then GATE: a node that is still at
    proposed is activated first (the dispatch attempt has begun; the
    ambiguity is what parks it). A parked *selection* (the runner's
    ambiguity path produces no run record) must pass node_id — the
    node is created from the selection data.
    Never raises; failures go to the outbox.
    """
    if not _mirroring_enabled():
        return {"mirrored": False, "disabled": True}
    source = record_or_selection or {}
    node = _record_node(source if "run_id" in source else None, node_id, graph)
    if node is None:
        return {"mirrored": False, "why": "parked selection carries no run_id; pass node_id"}
    title = f"core run {source.get('run_id', '')}" if "run_id" in source else node
    try:
        state = node_state(node)
        if not state.get("exists"):
            _bridge_create(node, title, "core-runner", timeout=timeout)
            state = {"state": "proposed"}
        driven = []
        if state.get("state") == "proposed":
            driven.append(_bridge_step(node, title, "core-runner", {"type": "ACTIVATE"}, timeout=timeout))
        driven.append(_bridge_step(node, title, "core-runner", {"type": "GATE", "question": question}, timeout=timeout))
        for step in driven:
            if not step.get("mirrored"):
                return {
                    "mirrored": False,
                    "refused": True,
                    "why": step.get("why", ""),
                    "node_id": node,
                    "driven": driven,
                }
        return {"mirrored": True, "node_id": node, "driven": driven}
    except UnavailableError as exc:
        return {"mirrored": False, "unavailable": True, "error": str(exc)}
    except Exception as exc:
        if _replay:
            return {"mirrored": False, "error": str(exc)}
        return _outboxed(repo, {"op": "park", "source": source, "question": question, "node_id": node}, exc)


def continuum_state_for_run(
    repo: Path, run_id: str, node_id: str | None = None, graph: str | None = None
) -> dict[str, Any]:
    """Continuum node state for a local run (used by runner.resume()).

    Never raises; {"exists": False} when there is no node or the plane
    cannot be reached.
    """
    if not _mirroring_enabled():
        return {"exists": False, "disabled": True, "run_id": run_id}
    node = node_id
    if node is None:
        try:
            base = Path(repo) / ".gsd"
            # Exact filename match, never a glob over the unsanitised
            # run_id: metacharacters ('*', '?', '[...]') in run_id must
            # not resolve to another run's record, and the same id
            # under two tools is ambiguous, never silently first-sorted.
            matches = [p for p in sorted(base.glob("*/runs/*.json")) if p.name == f"{run_id}.json"]
            if len(matches) != 1:
                why = "ambiguous run_id: multiple records" if matches else "no run record"
                return {"exists": False, "run_id": run_id, "why": why}
            record = json.loads(matches[0].read_text(encoding="utf-8"))
            if record.get("run_id") != run_id:
                return {"exists": False, "run_id": run_id, "why": "run record run_id mismatch"}
            node = node_id_for(record["tool"], record["run_id"], graph)
        except Exception:
            return {"exists": False, "run_id": run_id}
    state = node_state(node)
    return {**state, "run_id": run_id}


def resume_blocked_run(repo: Path, run_id: str, node_id: str | None = None, graph: str | None = None) -> dict[str, Any]:
    """Drive RESUME on the continuum node of a locally blocked run.

    DIVERGENCE, stated honestly: the local C1 record still reads
    `blocked` after this call — C1's transition table makes `blocked`
    terminal, so no local transition out of it exists until a later
    wave retires that table entry. The continuum ledger is the phase
    truth: the node returns to its recorded origin (active or gated)
    and the work can proceed there; the local record catches up when
    the C1 table is retired (adapter spec, strangler step 4).
    """
    info = continuum_state_for_run(repo, run_id, node_id=node_id, graph=graph)
    if not info.get("exists"):
        return {"resumed": False, "why": "no continuum node for this run", **info}
    node = info["node_id"]
    if info.get("state") != "held":
        return {
            "resumed": False,
            "why": f"continuum node is {info.get('state')}, not held",
            "node_id": node,
            "continuum_state": info.get("state"),
        }
    try:
        result = _bridge_step(node, f"core run {run_id}", "core-runner", {"type": "RESUME"})
    except Exception as exc:
        return {
            "resumed": False,
            "why": str(exc),
            "error": str(exc),
            "node_id": node,
            "continuum_state": info.get("state"),
            "local_status": "blocked",
        }
    after = node_state(node)
    return {
        "resumed": bool(result.get("mirrored")),
        "node_id": node,
        "continuum_state": after.get("state"),
        "local_status": "blocked",
        "divergence": "local C1 record still reads blocked (its table "
        "is terminal) until a later wave retires it; "
        "the ledger is the phase truth",
        "step": result,
    }
