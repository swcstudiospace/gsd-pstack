#!/usr/bin/env python3
"""Deterministic replay of Core run records (Core 40 F36).

A completed run is replayed from its persisted record -- the only input.
The record is reduced to a sequence of SEAMS, one per recorded
transition plus the creation seam and the terminal seam:

    seam 0: {run_id, tool, selection, created_at}
    seam k: seam k-1 facts + transition k {seq, from, to, at, note?}
    final : seams + verdicts + final state

Each seam is digested (sha256 over canonical JSON). ``seal`` writes the
seam digests into a replay manifest beside the record store (never into
the record itself -- run_record stays the single writer of records).
``replay`` recomputes every seam from the record on disk and compares:
the replay is identical iff every seam digest matches the manifest and
the terminal state is reproduced. Any tampering with the record --
a changed verdict, a dropped transition, a different selection -- moves
at least one seam digest and the replay reports the first divergent
seam instead of a vague mismatch.

Signing note: the matrix phrases F36 as replay "from its signed
record". Record signing itself is F9 (Wave 5's lane); this module's
manifest is the replay-side integrity anchor and composes with a
signature check when one is present -- a record carrying a
``signature`` field has it folded into the terminal seam. The anchor's
own trust boundary is stated plainly: the manifest detects any change
to a sealed record (and seal() refuses to re-seal changed content over
an existing anchor), but it does not authenticate the manifest file
itself -- that is what F9's signature is for, once it lands.

Standard library only. Exit codes: 0 ok, 1 failure, 2 usage error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_record  # noqa: E402

__all__ = ["ReplayError", "seams_for", "seal", "replay", "self_test", "main"]

MANIFEST_NAME = "replay-manifest.json"
SEAL_LOG_NAME = "replay-seals.jsonl"
TERMINAL_STATES = {"done", "failed"}


class ReplayError(RuntimeError):
    """A record cannot be sealed or replayed."""


def _canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def _digest(obj: Any) -> str:
    return hashlib.sha256(_canonical(obj)).hexdigest()


def seams_for(record: dict[str, Any]) -> list[dict[str, Any]]:
    """The seam sequence for one record (digests chained by construction).

    Each seam's digest covers the previous seam's digest, so the final
    digest is a commitment to the whole history, and the first seam at
    which two histories differ is exactly where their digests diverge.
    """
    transitions = record.get("transitions")
    if transitions is None:
        transitions = []
    if not isinstance(transitions, list) or not all(isinstance(t, dict) for t in transitions):
        raise ReplayError(f"run {record.get('run_id')!r}: transitions must be a list of objects")
    seams: list[dict[str, Any]] = []
    base: dict[str, Any] = {
        "run_id": record.get("run_id"),
        "tool": record.get("tool"),
        "selection": record.get("selection"),
        "created_at": record.get("created_at"),
    }
    prev = _digest({"seam": 0, **base})
    seams.append({"seam": 0, "kind": "created", "digest": prev})
    for idx, transition in enumerate(transitions, start=1):
        facts = {
            "seq": transition.get("seq"),
            "from": transition.get("from"),
            "to": transition.get("to"),
            "at": transition.get("at"),
            "note": transition.get("note"),
        }
        prev = _digest({"seam": idx, "prev": prev, **facts})
        seams.append({"seam": idx, "kind": "transition", "digest": prev, "to": facts["to"]})
    terminal: dict[str, Any] = {
        "state": record.get("state"),
        "verdicts": record.get("verdicts", []),
        "updated_at": record.get("updated_at"),
    }
    if "signature" in record:
        terminal["signature"] = record["signature"]
    prev = _digest({"seam": len(seams), "prev": prev, **terminal})
    seams.append({"seam": len(seams), "kind": "terminal", "digest": prev, "state": record.get("state")})
    return seams


def _manifest_path(runs_dir: Path) -> Path:
    return Path(runs_dir) / MANIFEST_NAME


def seal(runs_dir: Path, run_id: str) -> dict[str, Any]:
    """Seal one completed run: write its seam digests to the manifest."""
    record = run_record.load_run(runs_dir, run_id)
    if record["state"] not in TERMINAL_STATES:
        raise ReplayError(f"run {run_id!r} is {record['state']!r}; only completed runs can be sealed for replay")
    seams = seams_for(record)
    manifest_path = _manifest_path(runs_dir)
    manifest: dict[str, Any] = {"runs": {}}
    if manifest_path.is_file():
        try:
            loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ReplayError(f"cannot read replay manifest {manifest_path}: {exc}") from exc
        if not isinstance(loaded, dict) or not isinstance(loaded.get("runs"), dict):
            # A malformed manifest is refused, never silently discarded:
            # discarding it would destroy the replay anchor for every
            # run already sealed into it.
            raise ReplayError(f"replay manifest {manifest_path} has an unsupported shape; refusing to overwrite it")
        manifest = loaded
    entry: dict[str, Any] = {
        "tool": record["tool"],
        "state": record["state"],
        "seams": seams,
        "final_digest": seams[-1]["digest"],
    }
    existing = manifest["runs"].get(run_id)
    if existing is not None and not isinstance(existing, dict):
        raise ReplayError(
            f"replay manifest entry for run {run_id!r} has an unsupported shape; refusing to seal over it"
        )
    if existing is not None and existing.get("final_digest") != entry["final_digest"]:
        # Re-sealing different content over an existing anchor would
        # launder a tampered record into a clean replay. Refused: the
        # first seal stands until a human clears the manifest.
        raise ReplayError(
            f"run {run_id!r} is already sealed with a different final digest; "
            "refusing to re-seal over the existing anchor"
        )
    anchored = _seal_log_digest(runs_dir, run_id)
    if anchored is not None and anchored != entry["final_digest"]:
        raise ReplayError(
            f"run {run_id!r} is already anchored in the seal log with a different final digest; "
            "refusing to re-seal over the logged anchor"
        )
    manifest["runs"][run_id] = entry
    text = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    tmp: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=manifest_path.parent, delete=False, encoding="utf-8") as fh:
            tmp = Path(fh.name)
            fh.write(text)
        tmp.replace(manifest_path)
    except OSError as exc:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
        raise ReplayError(f"cannot write replay manifest {manifest_path}: {exc}") from exc
    _append_seal_log(runs_dir, run_id, entry)
    return entry


def _append_seal_log(runs_dir: Path, run_id: str, entry: dict[str, Any]) -> None:
    """Append one hash-chained line to the seal log.

    The log is a second, independent anchor: replacing the manifest
    alone (the F-16 combination vector) leaves the manifest's digests
    disagreeing with the chained log, which replay cross-checks. The
    log is append-only by construction here -- seal never rewrites a
    prior line. (A writer who replaces record, manifest AND log
    consistently still defeats an unsigned anchor; authenticating the
    anchors themselves is F9's signing, as the module docstring says.)
    """
    log_path = Path(runs_dir) / SEAL_LOG_NAME
    prev = ""
    if log_path.is_file():
        try:
            lines = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        except (OSError, UnicodeDecodeError) as exc:
            raise ReplayError(f"cannot read seal log {log_path}: {exc}") from exc
        if lines:
            try:
                last = json.loads(lines[-1])
            except ValueError as exc:
                raise ReplayError(f"seal log {log_path} last line is not valid JSON: {exc}") from exc
            if not isinstance(last, dict):
                raise ReplayError(f"seal log {log_path} last line is not an object")
            if isinstance(last, dict):
                prev = str(last.get("chain", ""))
    chain = _digest({"prev": prev, "run_id": run_id, "final_digest": entry["final_digest"]})
    line = json.dumps(
        {"run_id": run_id, "final_digest": entry["final_digest"], "chain": chain},
        sort_keys=True,
    )
    try:
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError as exc:
        raise ReplayError(f"cannot append to seal log {log_path}: {exc}") from exc


def _seal_log_digest(runs_dir: Path, run_id: str) -> str | None:
    """The final_digest the seal log last anchored for ``run_id``."""
    log_path = Path(runs_dir) / SEAL_LOG_NAME
    if not log_path.is_file():
        return None
    found: str | None = None
    prev = ""
    try:
        log_lines = log_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise ReplayError(f"cannot read seal log {log_path}: {exc}") from exc
    for raw in log_lines:
        if not raw.strip():
            continue
        try:
            item = json.loads(raw)
        except ValueError as exc:
            raise ReplayError(f"seal log {log_path} is not valid JSON: {exc}") from exc
        if not isinstance(item, dict):
            raise ReplayError(f"seal log {log_path} line is not an object: {raw!r}")
        chain = _digest({"prev": prev, "run_id": item.get("run_id"), "final_digest": item.get("final_digest")})
        if chain != item.get("chain"):
            raise ReplayError(f"seal log {log_path} chain is broken at run {item.get('run_id')!r}")
        prev = chain
        if item.get("run_id") == run_id:
            found = item.get("final_digest")
    return found


def replay(runs_dir: Path, run_id: str) -> dict[str, Any]:
    """Replay one sealed run from its record; compare every seam."""
    manifest_path = _manifest_path(runs_dir)
    if not manifest_path.is_file():
        raise ReplayError(f"no replay manifest at {manifest_path}; seal the run first")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReplayError(f"cannot read replay manifest {manifest_path}: {exc}") from exc
    if not isinstance(manifest, dict) or not isinstance(manifest.get("runs"), dict):
        raise ReplayError(f"replay manifest {manifest_path} has an unsupported shape")
    entry = manifest["runs"].get(run_id)
    if entry is None:
        raise ReplayError(f"run {run_id!r} is not sealed in {manifest_path}")
    if (
        not isinstance(entry, dict)
        or not isinstance(entry.get("seams"), list)
        or not all(isinstance(s, dict) and isinstance(s.get("digest"), str) for s in entry["seams"])
        or not isinstance(entry.get("final_digest"), str)
        or not isinstance(entry.get("state"), str)
    ):
        raise ReplayError(f"replay manifest entry for run {run_id!r} has an unsupported shape")
    record = run_record.load_run(runs_dir, run_id)
    recomputed = seams_for(record)
    expected = entry["seams"]
    compared = []
    first_divergence: int | None = None
    for idx in range(max(len(recomputed), len(expected))):
        got = recomputed[idx]["digest"] if idx < len(recomputed) else None
        want = expected[idx]["digest"] if idx < len(expected) else None
        match = got == want
        if not match and first_divergence is None:
            first_divergence = idx
        compared.append({"seam": idx, "expected": want, "recomputed": got, "match": match})
    anchored = _seal_log_digest(runs_dir, run_id)
    # The seal-log anchor is REQUIRED for an identical verdict: a
    # missing log, or a log with no line for this run, is fail-CLOSED
    # (reported unanchored), never a silent match -- deleting the log
    # must not launder a replaced manifest into a clean replay.
    anchor_match = anchored is not None and anchored == entry["final_digest"] and anchored == recomputed[-1]["digest"]
    identical = first_divergence is None and record["state"] == entry["state"] and anchor_match
    return {
        "run_id": run_id,
        "tool": record["tool"],
        "state": record["state"],
        "seams_compared": len(compared),
        "seams": compared,
        "first_divergence": first_divergence,
        "final_digest": recomputed[-1]["digest"],
        "expected_final_digest": entry["final_digest"],
        "seal_log_anchor": anchored,
        "anchor_match": anchor_match,
        "identical": identical,
    }


def _fixture_run(runs_dir: Path) -> str:
    """A completed run built only through the run_record API."""
    record = run_record.create_run(
        runs_dir,
        run_id="replay-fixture",
        tool="ralph-exec",
        selection={"mode": "explicit"},
        now=1700000000,
    )
    record["transitions"] = [
        {"seq": 1, "from": "planned", "to": "running", "at": "2023-11-14T22:13:20Z", "note": "dispatch"},
        {"seq": 2, "from": "running", "to": "done", "at": "2023-11-14T22:14:20Z", "note": "verdict pass"},
    ]
    record["verdicts"] = [{"gate": "fixture", "verdict": "pass"}]
    record["state"] = "done"
    run_record.save_run(record, runs_dir, now=1700000060)
    return "replay-fixture"


def _self_test() -> int:
    checks: list[tuple[str, bool]] = []

    def check(name: str, cond: bool) -> None:
        checks.append((name, bool(cond)))

    with tempfile.TemporaryDirectory() as tmp:
        runs_dir = Path(tmp) / "runs"
        run_id = _fixture_run(runs_dir)
        entry = seal(runs_dir, run_id)
        check("seal covers creation + 2 transitions + terminal", len(entry["seams"]) == 4)
        report = replay(runs_dir, run_id)
        check("replay identical at every seam", report["identical"] and report["first_divergence"] is None)
        check("all seams compared", report["seams_compared"] == 4 and all(s["match"] for s in report["seams"]))
        check("replay is deterministic", replay(runs_dir, run_id) == report)
        # Tamper: change a verdict in a COPY of the store; replay must diverge.
        import shutil

        tampered = Path(tmp) / "tampered"
        shutil.copytree(runs_dir, tampered)
        record = run_record.load_run(tampered, run_id)
        record["verdicts"] = [{"gate": "fixture", "verdict": "fail"}]
        run_record.save_run(record, tampered, now=1700000060)
        bad = replay(tampered, run_id)
        check("tampered verdict diverges", not bad["identical"])
        check("divergence is at the terminal seam", bad["first_divergence"] == 3)
        # Tamper with a transition note: divergence at that seam.
        tampered2 = Path(tmp) / "tampered2"
        shutil.copytree(runs_dir, tampered2)
        record2 = run_record.load_run(tampered2, run_id)
        record2["transitions"][0]["note"] = "forged"
        run_record.save_run(record2, tampered2, now=1700000060)
        bad2 = replay(tampered2, run_id)
        check("forged transition diverges at its seam", bad2["first_divergence"] == 1)
        # Non-terminal runs cannot be sealed.
        open_dir = Path(tmp) / "open"
        run_record.create_run(
            open_dir, run_id="still-open", tool="ralph-exec", selection={"mode": "explicit"}, now=1700000000
        )
        try:
            seal(open_dir, "still-open")
            check("non-terminal seal refused", False)
        except ReplayError:
            check("non-terminal seal refused", True)
        # Review round 1 (PR #315): re-seal over a changed record is
        # refused; a malformed existing manifest is refused, not dropped.
        changed = run_record.load_run(runs_dir, run_id)
        changed["verdicts"] = [{"gate": "fixture", "verdict": "fail"}]
        run_record.save_run(changed, runs_dir, now=1700000060)
        try:
            seal(runs_dir, run_id)
            check("re-seal over changed record refused", False)
        except ReplayError:
            check("re-seal over changed record refused", True)
        # F-18/F-23: a deleted seal log fails the replay closed.
        saved_log = (runs_dir / SEAL_LOG_NAME).read_bytes()
        (runs_dir / SEAL_LOG_NAME).unlink()
        unanchored = replay(runs_dir, run_id)
        check(
            "missing seal log is unanchored, not identical",
            not unanchored["identical"] and unanchored["anchor_match"] is False,
        )
        (runs_dir / SEAL_LOG_NAME).write_bytes(saved_log)
        manifest_path = runs_dir / MANIFEST_NAME
        manifest_path.write_text("{}\n", encoding="utf-8")
        try:
            seal(runs_dir, run_id)
            check("malformed manifest refused, not discarded", False)
        except ReplayError:
            check("malformed manifest refused, not discarded", True)
    failed = [name for name, ok in checks if not ok]
    for name, ok in checks:
        print(f"{'ok' if ok else 'FAIL'}: {name}")
    print(f"run_replay self-test: {len(checks) - len(failed)}/{len(checks)} checks ok")
    return 1 if failed else 0


def self_test() -> int:
    return _self_test()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic replay of run records (Core 40 F36).")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--runs-dir", type=Path, default=None)
    parser.add_argument("--seal", metavar="RUN_ID", default=None)
    parser.add_argument("--replay", metavar="RUN_ID", default=None)
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if args.runs_dir is None or (args.seal is None and args.replay is None):
        parser.print_usage(sys.stderr)
        return 2
    try:
        if args.seal is not None:
            print(json.dumps(seal(args.runs_dir, args.seal), indent=2, sort_keys=True))
            return 0
        report = replay(args.runs_dir, args.replay)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0 if report["identical"] else 1
    except (ReplayError, run_record.RunRecordError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
