#!/usr/bin/env python3
"""Offline 5/5 review-evidence checklist verifier (v6 review-gate).

Rules:
  * Python 3 stdlib only.  Read-only: never writes files, never mutates a PR.
  * The PR body / phase SUMMARY / checks JSON are DATA only; their text is
    never executed and only checklist ids, booleans and counts are emitted.
  * A checklist item is a markdown line starting ``- [x]`` / ``- [ ]`` that
    names one stable id (in backticks or as the literal label).  Per item:
    ``checked`` (every occurrence ticked), ``unchecked`` (present, some
    occurrence not ticked) or ``missing`` (no such line in any source).
  * Score 5 only when all ten items are checked AND, when check evidence is
    supplied (--checks-json or --live-pr), every required check is
    ``success`` on one single head SHA.  skipped / neutral / pending /
    cancelled / unknown are NOT green.  Otherwise
    ``floor(5 * checked / total)`` capped at 4.
  * ``--live-pr`` shells out to ``gh`` ONLY when explicitly passed.  If gh is
    missing, unauthenticated or answers garbage, the offline result is
    emitted with a warning and the exit code is 3.
  * Token-looking strings (ghp_, github_pat_, Bearer ...) are redacted from
    every byte this tool prints.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import core_contract  # noqa: E402

ITEM_IDS = (
    "tests_all_selector_states",
    "override_and_unknown",
    "fixture_dry_runs",
    "workbook_cases",
    "golden_parity",
    "security_tests",
    "tornado_tests",
    "ci_green_on_head_sha",
    "no_open_review_or_hitl",
    "limitations_listed",
)
TOTAL = len(ITEM_IDS)
CHECKBOX_RE = re.compile(r"^\s{0,6}[-*+]\s+\[([ xX])\]\s*(.*)$")
REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*/(?!\.{1,2}$)[A-Za-z0-9_.-]+$")
SHA_RE = re.compile(r"^[0-9a-fA-F]{7,64}$")
MAX_BYTES = 2_000_000
GH_TIMEOUT = 30
GREEN = {"success"}
# Beyond core_contract.SECRET_PATTERNS: shorter token fragments, sk-/xox
# tokens right after a hyphen (a removed diff line) and whole Authorization
# headers, since nothing this tool prints needs them.
EXTRA_SECRET_RES = (
    re.compile(r"(?<=-)(?:sk-[A-Za-z0-9_-]{16,}|xox[a-z]-[A-Za-z0-9-]{10,})"),
    re.compile(r"github_pat_[A-Za-z0-9_]{10,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{10,}"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)\bauthorization:\s*\S+(?:\s+\S+)?"),
)


class UsageError(Exception):
    """Bad arguments or unreadable / malformed input files."""


def redact(text: str) -> str:
    """Replace token-looking substrings with ``[REDACTED]``."""
    text = core_contract.scrub(text, "[REDACTED]")
    for pat in EXTRA_SECRET_RES:
        text = pat.sub("[REDACTED]", text)
    return text


def has_secret(text: str) -> bool:
    return any(p.search(text) for _, p in core_contract.SECRET_PATTERNS) or any(
        p.search(text) for p in EXTRA_SECRET_RES
    )


def _id_re(item: str) -> re.Pattern[str]:
    return re.compile(r"(?<![A-Za-z0-9_])" + re.escape(item) + r"(?![A-Za-z0-9_])")


ID_RES = {item: _id_re(item) for item in ITEM_IDS}


def classify_items(texts: Iterable[str]) -> tuple[list[str], list[str], list[str]]:
    """Return (checked, unchecked, missing) id lists over all texts."""
    state: dict[str, bool] = {}
    for text in texts:
        for line in text.splitlines():
            m = CHECKBOX_RE.match(line)
            if not m:
                continue
            ticked = m.group(1) in "xX"
            for item in ITEM_IDS:
                if ID_RES[item].search(m.group(2)):
                    prev = state.get(item, True)
                    state[item] = prev and ticked
    checked = [i for i in ITEM_IDS if state.get(i) is True]
    unchecked = [i for i in ITEM_IDS if state.get(i) is False]
    missing = [i for i in ITEM_IDS if i not in state]
    return checked, unchecked, missing


def check_state(entry: Mapping[str, Any]) -> str:
    """Lower-cased conclusion (preferred) or status of one check entry."""
    for key in ("conclusion", "status", "state"):
        val = entry.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip().lower()
    return ""


def evaluate_checks(checks: list[dict[str, Any]], required: list[str] | None = None,
                    live_head: str | None = None) -> tuple[bool, bool]:
    """Return (checks_green, head_sha_ok) for a validated checks array."""
    entries = checks
    if required:
        by_name: dict[str, list[dict[str, Any]]] = {}
        for e in checks:
            by_name.setdefault(e["name"], []).append(e)
        entries = []
        for name in required:
            if name not in by_name:
                return False, False
            entries.extend(by_name[name])
    if not entries:
        return False, False
    shas = {str(e.get("headSha") or "").lower() for e in entries}
    head_ok = len(shas) == 1 and "" not in shas and SHA_RE.match(next(iter(shas))) is not None
    if head_ok and live_head:
        head_ok = next(iter(shas)) == live_head.lower()
    green = all(check_state(e) in GREEN for e in entries)
    return green and head_ok, head_ok


def compute_score(checked: list[str], total: int, evidence_green: bool | None) -> int:
    """evidence_green: None (no check evidence), True or False."""
    score = (5 * len(checked)) // total
    if len(checked) < total or evidence_green is False:
        score = min(score, 4)
    return score


def build_result(texts: list[str], checks: list[dict[str, Any]] | None = None,
                 required: list[str] | None = None, live_head: str | None = None,
                 warnings: list[str] | None = None) -> dict[str, Any]:
    checked, unchecked, missing = classify_items(texts)
    green: bool | None
    head_ok: bool | None
    if checks is None:
        green, head_ok = None, None
    else:
        green, head_ok = evaluate_checks(checks, required, live_head)
    score = compute_score(checked, TOTAL, green)
    return {
        "checks_green": green,
        "head_sha_ok": head_ok,
        "missing": missing,
        "score": score,
        "unchecked": unchecked,
        "warnings": sorted(warnings or []),
    }


def validate_checks(data: object) -> list[dict[str, Any]]:
    if not isinstance(data, list):
        raise UsageError("checks JSON must be an array of check objects")
    for entry in data:
        if not isinstance(entry, dict):
            raise UsageError("every checks entry must be an object")
        if not isinstance(entry.get("name"), str) or not entry["name"]:
            raise UsageError("every checks entry needs a non-empty string 'name'")
        if not check_state(entry) and not any(
            k in entry for k in ("status", "conclusion", "state")
        ):
            raise UsageError("every checks entry needs 'status' or 'conclusion'")
        sha = entry.get("headSha")
        if sha is not None and not isinstance(sha, str):
            raise UsageError("'headSha' must be a string when present")
    return data


def _read_text(path: str | Path, label: str) -> str:
    p = Path(path)
    try:
        if not p.is_file():
            raise UsageError(f"{label} '{p.name}' is not a readable file")
        if p.stat().st_size > MAX_BYTES:
            raise UsageError(f"{label} '{p.name}' exceeds {MAX_BYTES} bytes")
        return p.read_bytes().decode("utf-8", errors="replace")
    except OSError as exc:
        raise UsageError(f"{label} '{p.name}' is not a readable file") from exc


def _load_checks(path: str | Path) -> list[dict[str, Any]]:
    text = _read_text(path, "--checks-json")
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise UsageError("--checks-json is not valid JSON") from exc
    return validate_checks(data)


def _gh_json(args: list[str]) -> Any:
    """Run gh; return parsed JSON or raise RuntimeError(short reason)."""
    try:
        proc = subprocess.run(
            ["gh", *args], capture_output=True, encoding="utf-8",
            errors="replace", timeout=GH_TIMEOUT, check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("gh is not installed or not on PATH") from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("gh could not be executed") from exc
    if proc.returncode != 0:
        raise RuntimeError(
            f"gh {args[0]} {args[1]} failed (exit {proc.returncode}; "
            "unauthenticated or PR not reachable?)"
        )
    try:
        return json.loads(proc.stdout)
    except ValueError as exc:
        raise RuntimeError("gh returned non-JSON output") from exc


def fetch_live(pr: int, repo: str) -> tuple[str, list[dict[str, Any]]]:
    """Return (head_sha, checks) from gh; raise RuntimeError to degrade."""
    view = _gh_json(["pr", "view", str(pr), "--repo", repo, "--json", "headRefOid"])
    head = view.get("headRefOid") if isinstance(view, dict) else None
    if not isinstance(head, str) or not SHA_RE.match(head):
        raise RuntimeError("gh pr view returned no usable head SHA")
    raw = _gh_json(["pr", "checks", str(pr), "--repo", repo, "--json", "name,state"])
    if not isinstance(raw, list):
        raise RuntimeError("gh pr checks returned an unexpected shape")
    checks: list[dict[str, Any]] = []
    for e in raw:
        if not isinstance(e, dict) or not isinstance(e.get("name"), str):
            raise RuntimeError("gh pr checks returned an unexpected entry")
        checks.append({"name": e["name"], "state": e.get("state") or "",
                       "headSha": head})
    return head, checks


def run(args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    texts = [_read_text(args.body, "--body")]
    if args.summary:
        texts.append(_read_text(args.summary, "--summary"))
    checks = _load_checks(args.checks_json) if args.checks_json else None
    warnings = []
    if any(has_secret(t) for t in texts):
        warnings.append("secret-looking text found in input; redacted from output")
    live_head: str | None = None
    degraded = False
    if args.live_pr is not None:
        try:
            live_head, live_checks = fetch_live(args.live_pr, args.repo)
            if checks is None:
                checks = live_checks
        except RuntimeError as exc:
            degraded = True
            warnings.append(
                "live PR leg unavailable, offline result only: " + str(exc)
            )
    result = build_result(texts, checks, args.required, live_head, warnings)
    result["degraded"] = degraded
    if live_head is not None:
        result["head_sha"] = live_head
    if args.live_pr is not None and not degraded:
        result = _route_diff_risk(args, result)
    return result, degraded


def _self_test() -> int:
    failures: list[str] = []

    def expect(cond: object, msg: str) -> None:
        if not cond:
            failures.append(msg)

    full = "\n".join(f"- [x] `{i}`" for i in ITEM_IDS) + "\n"
    c, u, m = classify_items([full])
    expect(len(c) == TOTAL and not u and not m, "full checklist classified")
    r = build_result([full])
    expect(r["score"] == 5 and r["head_sha_ok"] is None, "full => 5")
    r = build_result([full.replace("- [x] `golden_parity`", "- [ ] `golden_parity`")])
    expect(r["unchecked"] == ["golden_parity"] and r["score"] == 4, "unchecked")
    r = build_result(["\n".join(f"- [x] {i}" for i in ITEM_IDS[1:])])
    expect(r["missing"] == [ITEM_IDS[0]] and r["score"] == 4, "missing literal")
    sha = "a" * 40
    ok = [{"name": "t", "conclusion": "success", "headSha": sha}]
    expect(build_result([full], ok)["score"] == 5, "green checks => 5")
    skipped = ok + [{"name": "s", "conclusion": "skipped", "headSha": sha}]
    expect(build_result([full], skipped)["score"] == 4, "skipped not green")
    mixed = ok + [{"name": "u", "conclusion": "success", "headSha": "b" * 40}]
    r = build_result([full], mixed)
    expect(r["score"] == 4 and r["head_sha_ok"] is False, "mixed sha")
    expect("[REDACTED]" in redact("x ghp_" + "A" * 20), "redaction")
    try:
        validate_checks({"a": 1})
        failures.append("non-array checks accepted")
    except UsageError:
        pass
    with tempfile.TemporaryDirectory() as tmp:
        body = Path(tmp) / "body.md"
        body.write_text(full, encoding="utf-8")
        expect(_read_text(body, "--body") == full, "body read")
    print("FAIL: " + "; ".join(failures) if failures else "PASS review_gate self-test")
    return 1 if failures else 0


def _load_sibling(name: str) -> ModuleType:
    path = Path(__file__).resolve().parent / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:  # pragma: no cover - import machinery
        raise ImportError(f"cannot load {path.name}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def fetch_pr_files(pr: int, repo: str) -> list[dict[str, Any]]:
    """Per-file additions/deletions from the GitHub API, as diff_risk inputs. Raise RuntimeError to degrade."""
    raw = _gh_json(["api", f"repos/{repo}/pulls/{pr}/files?per_page=100"])
    if not isinstance(raw, list):
        raise RuntimeError("gh api files returned an unexpected shape")
    files: list[dict[str, Any]] = []
    for entry in raw[:500]:
        if not isinstance(entry, dict) or not isinstance(entry.get("filename"), str):
            raise RuntimeError("gh api files returned an unexpected entry")
        additions, deletions = entry.get("additions"), entry.get("deletions")
        if isinstance(additions, bool) or not isinstance(additions, int) or isinstance(deletions, bool) or not isinstance(deletions, int):
            raise RuntimeError("gh api files returned non-integer line counts")
        files.append({"path": entry["filename"], "additions": additions, "deletions": deletions})
    return files


def _apply_diff_risk_routing(result: dict[str, Any], files: list[dict[str, Any]],
                             environ: Mapping[str, str] | None = None,
                             client: object = None,
                             module: ModuleType | None = None) -> dict[str, Any]:
    """F33 routing: a strict diff-risk shape requires check evidence for a 5. Only ever tightens."""
    module = module if module is not None else _load_sibling("substrate_diff_risk")
    if client is None:
        client = module.substrate_client.SubstrateClient.from_env(dict(os.environ if environ is None else environ))
    advice = module.advise(client, files, gate=module.GATE)
    exact = advice.get("exact") if isinstance(advice.get("exact"), dict) else {}
    result["diff_risk_routing"] = {"status": advice.get("status"), "strictness": advice.get("strictness"), "basis": advice.get("basis"), "exact_samples": exact.get("samples")}
    if advice.get("status") == "ok" and advice.get("strictness") == "strict" and result.get("checks_green") is None and result.get("score") == 5:
        result["score"] = 4
        result["warnings"] = sorted(set(result.get("warnings") or []) | {"diff-risk routing: strict change shape requires check evidence (score capped at 4)"})
    return result


def _route_diff_risk(args: argparse.Namespace, result: dict[str, Any]) -> dict[str, Any]:
    """F33: ask diff-risk over the live PR's files and route its strictness into the score. Degrades to no routing."""
    try:
        module = _load_sibling("substrate_diff_risk")
    except Exception:
        return result
    if not module.enabled():
        return result
    try:
        files = fetch_pr_files(args.live_pr, args.repo)
    except RuntimeError as exc:
        result["warnings"] = sorted(set(result.get("warnings") or []) | {f"diff-risk routing unavailable: {exc}"[:200]})
        result["diff_risk_routing"] = {"status": "unavailable", "reason": "files-unavailable"}
        return result
    if not files:
        result["diff_risk_routing"] = {"status": "no-changes"}
        return result
    try:
        return _apply_diff_risk_routing(result, files, module=module)
    except Exception:
        return result


def _record_verdicts(args: argparse.Namespace, result: dict[str, Any]) -> None:
    """C2a: a shortfall is recorded as a Substrate finding when GSD_SUBSTRATE_VERDICTS is on. The gate's result and exit code never depend on it."""
    path = Path(__file__).resolve().parent / "substrate_verdicts.py"
    spec = importlib.util.spec_from_file_location("substrate_verdicts", path)
    if spec is None or spec.loader is None:  # pragma: no cover - import machinery
        raise ImportError(f"cannot load {path.name}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        module.record_run(result, repo=args.repo, pr=args.live_pr, head_sha=result.get("head_sha"))
    except Exception as exc:
        print(f"substrate verdict not recorded: {type(exc).__name__}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Verify the 5/5 review-evidence checklist of a PR body / "
        "phase SUMMARY offline; prints JSON to stdout.",
        epilog="Exit codes: 0 = score 5, 1 = score < 5, 2 = usage error, "
        "3 = degraded (--live-pr requested but gh unavailable; offline result "
        "still emitted). --self-test exits 0 on pass, 1 on failure.",
    )
    parser.add_argument("--body", help="PR body markdown file (required)")
    parser.add_argument("--summary", help="phase SUMMARY markdown file")
    parser.add_argument("--checks-json",
                        help="JSON array of {name,status/conclusion,headSha}")
    parser.add_argument("--required", action="append", default=None,
                        help="check name that must be green (repeatable; "
                        "default: every check supplied)")
    parser.add_argument("--live-pr", type=int, default=None,
                        help="PR number to query through gh (explicit opt-in)")
    parser.add_argument("--repo", help="OWNER/REPO for --live-pr")
    parser.add_argument("--self-test", action="store_true",
                        help="run the built-in tempfile-fixture self-test")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    try:
        if not args.body:
            raise UsageError("--body is required")
        if args.live_pr is not None:
            if args.live_pr < 1:
                raise UsageError("--live-pr must be a positive integer")
            if not args.repo or not REPO_RE.match(args.repo):
                raise UsageError("--live-pr requires --repo OWNER/REPO")
        elif args.repo:
            raise UsageError("--repo is only valid with --live-pr")
        result, degraded = run(args)
        _record_verdicts(args, result)
    except UsageError as exc:
        print(redact(json.dumps({"error": str(exc)}, sort_keys=True)),
              file=sys.stderr)
        return 2
    print(redact(json.dumps(result, indent=2, sort_keys=True)))
    if degraded:
        return 3
    return 0 if result["score"] == 5 else 1


if __name__ == "__main__":
    sys.exit(main())
