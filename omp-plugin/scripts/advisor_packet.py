#!/usr/bin/env python3
"""Assemble an advisor briefing packet; fail closed on dangling evidence.

Packet assembly only (E-P6, ``plugins/advisor/``): this script never
consults a model, never edits files named by evidence refs, and never
fabricates a verdict.  It assembles the portable packet a host with
model routing could later hand to an advisor subagent:

    {
      "briefing": {
        "decision_point": str,
        "evidence_refs": [path, ...],
        "open_options": [str, ...],
        "done_claim": str
      },
      "findings": [{"id": "advisor/evidence-missing", ...}],
      "verdict": {"recommendation": str, "risks": [str, ...],
                  "next_local_step": str} | null
    }

``verdict: null`` is a legal, recorded outcome (consultation
unavailable), never a fabricated approval.  A verdict is carried
through only when the caller supplies one (packet ``verdict`` key or
``--verdict-file``) *and* every evidence ref resolves to an existing
regular file (relative refs resolve against ``--repo``).  Any dangling
ref -- or an empty ``evidence_refs`` list -- fails closed: the verdict
is dropped to ``null``, a finding ``advisor/evidence-missing`` naming
the unresolved refs (sorted) is recorded, and the exit code is 1.
Complete packets exit 0; malformed input exits 2 with an error object
on stderr and no packet emitted.

Input briefing comes from ``--briefing-file`` (a briefing object, or a
full packet ``{"briefing": ..., "verdict": ...}`` which round-trips
unchanged when complete) or from the ``--decision-point`` /
``--evidence-ref`` / ``--open-option`` / ``--done-claim`` flags.
Output is deterministic: JSON with sorted keys, no timestamps, list
order preserved from the input.  Without ``--out`` the packet goes to
stdout; nothing else is written.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, TypeGuard

BRIEFING_KEYS = {"decision_point", "evidence_refs", "open_options", "done_claim"}
VERDICT_KEYS = {"recommendation", "risks", "next_local_step"}
EVIDENCE_MISSING = "advisor/evidence-missing"


def _is_str_list(value: object) -> TypeGuard[list[str]]:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def validate_briefing(data: object) -> dict[str, Any]:
    """Return a normalised briefing dict, or raise ValueError.

    ``decision_point`` (non-empty str) and ``evidence_refs`` (list of
    non-empty str) are required; ``open_options`` defaults to ``[]``
    and ``done_claim`` to ``""``.  Unknown keys are rejected so no
    caller-supplied field is silently dropped.
    """
    if not isinstance(data, dict):
        raise ValueError("briefing must be a JSON object")
    unknown = sorted(set(data) - BRIEFING_KEYS)
    if unknown:
        raise ValueError(f"briefing has unknown keys: {', '.join(unknown)}")
    decision_point = data.get("decision_point")
    if not isinstance(decision_point, str) or not decision_point.strip():
        raise ValueError("briefing.decision_point must be a non-empty string")
    evidence_refs = data.get("evidence_refs")
    if not _is_str_list(evidence_refs) or any(
        not ref.strip() for ref in evidence_refs
    ):
        raise ValueError(
            "briefing.evidence_refs must be a list of non-empty strings"
        )
    open_options = data.get("open_options", [])
    if not _is_str_list(open_options):
        raise ValueError("briefing.open_options must be a list of strings")
    done_claim = data.get("done_claim", "")
    if not isinstance(done_claim, str):
        raise ValueError("briefing.done_claim must be a string")
    return {
        "decision_point": decision_point,
        "evidence_refs": list(evidence_refs),
        "open_options": list(open_options),
        "done_claim": done_claim,
    }


def validate_verdict(data: object) -> dict[str, Any]:
    """Return a normalised verdict dict, or raise ValueError."""
    if not isinstance(data, dict):
        raise ValueError("verdict must be a JSON object")
    unknown = sorted(set(data) - VERDICT_KEYS)
    if unknown:
        raise ValueError(f"verdict has unknown keys: {', '.join(unknown)}")
    for key in ("recommendation", "next_local_step"):
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"verdict.{key} must be a non-empty string")
    risks = data.get("risks")
    if not _is_str_list(risks):
        raise ValueError("verdict.risks must be a list of strings")
    return {
        "recommendation": data["recommendation"],
        "risks": list(risks),
        "next_local_step": data["next_local_step"],
    }


def ref_resolves(repo: Path, ref: str) -> bool:
    """True when ``ref`` names an existing regular file under ``repo``."""
    path = Path(ref)
    if not path.is_absolute():
        path = repo / path
    return path.is_file()


def find_missing_refs(repo: Path, briefing: dict[str, Any]) -> list[str]:
    """Sorted, de-duplicated evidence refs that do not resolve."""
    return sorted(
        {ref for ref in briefing["evidence_refs"] if not ref_resolves(repo, ref)}
    )


def assemble_packet(
    briefing_data: object, repo: Path, verdict_data: object = None
) -> dict[str, Any]:
    """Assemble the packet; dangling evidence drops any verdict to null."""
    briefing = validate_briefing(briefing_data)
    repo = Path(repo)
    missing = find_missing_refs(repo, briefing)
    findings: list[dict[str, Any]] = []
    verdict = None
    if missing or not briefing["evidence_refs"]:
        if missing:
            summary = "evidence ref does not resolve: " + ", ".join(missing)
        else:
            summary = "briefing carries no evidence refs"
        findings.append(
            {"id": EVIDENCE_MISSING, "summary": summary, "refs": missing}
        )
    elif verdict_data is not None:
        verdict = validate_verdict(verdict_data)
    return {"briefing": briefing, "findings": findings, "verdict": verdict}


def _load_json_object(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: top-level JSON value must be an object")
    return data


def _briefing_from_file(path: Path) -> tuple[object, object]:
    """Return ``(briefing, packet_verdict_or_None)`` from a JSON file."""
    data = _load_json_object(path)
    if "briefing" in data:
        unknown = sorted(set(data) - {"briefing", "verdict"})
        if unknown:
            raise ValueError(f"packet has unknown keys: {', '.join(unknown)}")
        return data["briefing"], data.get("verdict")
    return data, None


def _verdict_from_file(path: Path) -> object:
    """Return the verdict from a verdict file (bare verdict or wrapped)."""
    data = _load_json_object(path)
    if set(data) == {"verdict"}:
        return data["verdict"]
    return data


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "repo"
        root.mkdir(parents=True)
        (root / "evidence.md").write_text("evidence body\n", encoding="utf-8")
        briefing = {
            "decision_point": "ship the change?",
            "evidence_refs": ["evidence.md"],
            "open_options": ["ship", "hold"],
            "done_claim": "change is complete",
        }
        verdict = {
            "recommendation": "proceed",
            "risks": ["untested edge"],
            "next_local_step": "run the packet tests",
        }

        packet = assemble_packet(briefing, root, verdict)
        expect(
            packet == {"briefing": briefing, "findings": [], "verdict": verdict},
            "complete: verdict passes through, no findings",
        )
        expect(
            json.loads(json.dumps(packet)) == packet,
            "complete: json round-trip unchanged",
        )
        expect(
            assemble_packet(briefing, root)["verdict"] is None,
            "complete without supplied verdict: verdict stays null",
        )

        dangling = dict(briefing, evidence_refs=["evidence.md", "gone.md"])
        failed = assemble_packet(dangling, root, verdict)
        expect(failed["verdict"] is None, "dangling: verdict dropped to null")
        expect(
            failed["findings"]
            == [
                {
                    "id": EVIDENCE_MISSING,
                    "summary": "evidence ref does not resolve: gone.md",
                    "refs": ["gone.md"],
                }
            ],
            "dangling: advisor/evidence-missing finding names the ref",
        )

        briefing_path = root / "briefing.json"
        briefing_path.write_text(json.dumps(briefing), encoding="utf-8")
        verdict_path = root / "verdict.json"
        verdict_path.write_text(json.dumps(verdict), encoding="utf-8")

        ok_proc = subprocess.run(
            [
                sys.executable,
                str(script),
                "--repo",
                str(root),
                "--briefing-file",
                str(briefing_path),
                "--verdict-file",
                str(verdict_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(ok_proc.returncode == 0, "cli-complete: exits 0")
        expect(
            json.loads(ok_proc.stdout) == packet,
            "cli-complete: stdout packet matches assemble_packet",
        )

        dangling_path = root / "dangling.json"
        dangling_path.write_text(json.dumps(dangling), encoding="utf-8")
        fail_proc = subprocess.run(
            [
                sys.executable,
                str(script),
                "--repo",
                str(root),
                "--briefing-file",
                str(dangling_path),
                "--verdict-file",
                str(verdict_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(fail_proc.returncode == 1, "cli-dangling: exits 1")
        cli_failed = json.loads(fail_proc.stdout)
        expect(
            cli_failed["verdict"] is None
            and cli_failed["findings"][0]["id"] == EVIDENCE_MISSING,
            "cli-dangling: fail-closed packet on stdout",
        )

    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Assemble an advisor briefing packet (fail closed).",
    )
    parser.add_argument(
        "--repo",
        default=".",
        help="root evidence refs resolve against (default: cwd)",
    )
    parser.add_argument(
        "--briefing-file",
        default=None,
        help="JSON file: a briefing object or a full {briefing, verdict} packet",
    )
    parser.add_argument(
        "--verdict-file",
        default=None,
        help="JSON file supplying the verdict (used only if all refs resolve)",
    )
    parser.add_argument("--decision-point", default=None)
    parser.add_argument("--evidence-ref", action="append", default=[])
    parser.add_argument("--open-option", action="append", default=[])
    parser.add_argument("--done-claim", default=None)
    parser.add_argument(
        "--out",
        default=None,
        help="write the packet to this file instead of stdout",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run the built-in tempfile-fixture self-test",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    flag_briefing = (
        args.decision_point is not None
        or bool(args.evidence_ref)
        or bool(args.open_option)
        or args.done_claim is not None
    )
    try:
        if flag_briefing and args.briefing_file:
            raise ValueError(
                "pass either --briefing-file or briefing flags, not both"
            )
        if flag_briefing:
            briefing_data: object = {
                "decision_point": args.decision_point,
                "evidence_refs": args.evidence_ref,
                "open_options": args.open_option,
                "done_claim": args.done_claim or "",
            }
            packet_verdict = None
        elif args.briefing_file:
            briefing_data, packet_verdict = _briefing_from_file(
                Path(args.briefing_file)
            )
        else:
            raise ValueError(
                "pass --briefing-file or briefing flags (--decision-point, "
                "--evidence-ref, ...)"
            )
        verdict_data = packet_verdict
        if args.verdict_file:
            verdict_data = _verdict_from_file(Path(args.verdict_file))
        packet = assemble_packet(briefing_data, Path(args.repo), verdict_data)
    except (OSError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}, sort_keys=True), file=sys.stderr)
        return 2

    text = json.dumps(packet, indent=2, sort_keys=True) + "\n"
    if args.out:
        out_path = Path(args.out)
        if out_path.parent != Path(""):
            out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(text)
    return 1 if packet["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
