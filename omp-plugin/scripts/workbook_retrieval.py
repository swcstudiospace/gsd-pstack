#!/usr/bin/env python3
"""Semantic workbook retrieval + graph-shape cost forecasting (F24 + F25).

Data shapes
-----------
Retrieval document
    One per tool that declares exactly one verification playbook:
    {"tool", "workbook", "text"} where text is the tool name, its
    workflow description and the workbook's own markdown, tokenised
    for TF-IDF. Retrieval ranks documents by cosine similarity to the
    brief, blended with the runner's match score (F1) normalised to
    [0, 1]: combined = 0.5 * cosine + 0.5 * (score / max_score). The
    proven workbook for a brief is the top-ranked document's workbook.

Forecast graph
    A run's shape as {"nodes": int, "edges": int, "depth": int,
    "tools": int}: for a recorded run, nodes are its transitions,
    edges are transitions - 1, depth is the longest chain of distinct
    lifecycle states visited, tools is the distinct tool count (1 for
    a single run record; programme graphs aggregate records).

Cost model
    A least-squares fit of actual cost against shape features
    [1, nodes, edges, depth] over historical runs. Actual cost of a
    recorded run is its wall-clock seconds (first to last transition
    timestamp); records without two parseable timestamps are skipped
    and counted. forecast() applies the fitted coefficients to a new
    shape; forecast_report() returns per-run forecast vs actual with
    the mean absolute percentage error -- the error is always
    reported, never hidden, per the F25 pass condition.

Standard library only. Exit codes: 0 ok, 1 check failure, 2 usage.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import runner  # noqa: E402
import tool_registry  # noqa: E402

_TOKEN = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def build_documents(repo: Path, registry: dict[str, Any]) -> list[dict[str, Any]]:
    """One retrieval document per single-playbook tool."""
    docs = []
    for tool in registry["tools"]:
        workbook = runner._tool_workbook(tool)
        if workbook is None:
            continue
        text = f"{tool['name']} {tool.get('workflow', '')}"
        path = repo / workbook
        if path.exists():
            text += " " + path.read_text(encoding="utf-8", errors="replace")
        docs.append({"tool": tool["name"], "workbook": workbook,
                     "tokens": _tokens(text)})
    return docs


def _tfidf(docs: list[dict[str, Any]]) -> tuple[list[dict[str, float]], dict[str, float]]:
    """Per-document TF-IDF vectors + the idf table."""
    df: dict[str, int] = {}
    for doc in docs:
        for token in set(doc["tokens"]):
            df[token] = df.get(token, 0) + 1
    n = max(len(docs), 1)
    idf = {t: math.log((n + 1) / (c + 1)) + 1.0 for t, c in df.items()}
    vectors = []
    for doc in docs:
        vec: dict[str, float] = {}
        total = max(len(doc["tokens"]), 1)
        for token in doc["tokens"]:
            vec[token] = vec.get(token, 0.0) + idf[token] / total
        vectors.append(vec)
    return vectors, idf


def _cosine(a: dict[str, float], b: dict[str, float]) -> float:
    dot = sum(w * b.get(t, 0.0) for t, w in a.items())
    na = math.sqrt(sum(w * w for w in a.values()))
    nb = math.sqrt(sum(w * w for w in b.values()))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def retrieve(repo: Path, registry: dict[str, Any], brief: str,
             top: int = 3) -> list[dict[str, Any]]:
    """Rank workbooks for a brief: TF-IDF cosine blended with F1 score."""
    docs = build_documents(repo, registry)
    vectors, idf = _tfidf(docs)
    brief_tokens = _tokens(brief)
    brief_vec: dict[str, float] = {}
    for token in brief_tokens:
        if token in idf:
            brief_vec[token] = brief_vec.get(token, 0.0) + idf[token]
    by_name = tool_registry.tools_by_name(registry)
    raw_scores = {}
    for doc in docs:
        score, _matched = runner.score_tool(brief, by_name[doc["tool"]])
        raw_scores[doc["tool"]] = score
    max_score = max(raw_scores.values(), default=0) or 1
    ranked = []
    for doc, vec in zip(docs, vectors):
        cosine = _cosine(brief_vec, vec)
        combined = 0.5 * cosine + 0.5 * (raw_scores[doc["tool"]] / max_score)
        ranked.append({"tool": doc["tool"], "workbook": doc["workbook"],
                       "cosine": round(cosine, 6),
                       "match_score": raw_scores[doc["tool"]],
                       "combined": round(combined, 6)})
    ranked.sort(key=lambda entry: (-entry["combined"], entry["tool"]))
    return ranked[:top]


# ---------------------------------------------------------------------------
# Graph-shape cost forecasting (F25)
# ---------------------------------------------------------------------------

def run_shape(record: dict[str, Any]) -> dict[str, Any]:
    """Graph shape of one run record."""
    transitions = record.get("transitions") or []
    states: list[Any] = []
    for transition in transitions:
        to = transition.get("to")
        if to and (not states or states[-1] != to):
            states.append(to)
    return {"nodes": len(transitions), "edges": max(len(transitions) - 1, 0),
            "depth": len(states), "tools": 1}


def run_actual_seconds(record: dict[str, Any]) -> float | None:
    """Wall-clock seconds from first to last transition, or None."""
    stamps = []
    for transition in record.get("transitions") or []:
        at = transition.get("at")
        if not at:
            continue
        try:
            stamps.append(datetime.fromisoformat(at.replace("Z", "+00:00")))
        except ValueError:
            continue
    if len(stamps) < 2:
        return None
    return (max(stamps) - min(stamps)).total_seconds()


def _features(shape: dict[str, Any]) -> list[float]:
    return [1.0, float(shape["nodes"]), float(shape["edges"]),
            float(shape["depth"])]


def fit_cost_model(samples: list[tuple[dict[str, Any], float]]) -> list[float]:
    """Least-squares coefficients for [1, nodes, edges, depth]."""
    if not samples:
        return [0.0, 0.0, 0.0, 0.0]
    rows = [_features(shape) for shape, _actual in samples]
    ys = [actual for _shape, actual in samples]
    # Normal equations with a tiny ridge for stability.
    size = 4
    ata = [[sum(r[i] * r[j] for r in rows) + (1e-9 if i == j else 0.0)
            for j in range(size)] for i in range(size)]
    aty = [sum(r[i] * y for r, y in zip(rows, ys)) for i in range(size)]
    # Gaussian elimination.
    for col in range(size):
        pivot = max(range(col, size), key=lambda r: abs(ata[r][col]))
        ata[col], ata[pivot] = ata[pivot], ata[col]
        aty[col], aty[pivot] = aty[pivot], aty[col]
        for row in range(size):
            if row != col and ata[col][col] != 0.0:
                factor = ata[row][col] / ata[col][col]
                for k in range(size):
                    ata[row][k] -= factor * ata[col][k]
                aty[row] -= factor * aty[col]
    return [aty[i] / ata[i][i] if ata[i][i] != 0.0 else 0.0
            for i in range(size)]


def forecast(coefficients: list[float], shape: dict[str, Any]) -> float:
    return max(sum(c * f for c, f in zip(coefficients, _features(shape))), 0.0)


def forecast_report(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Forecast vs actual over recorded runs, with the error reported."""
    samples = []
    skipped = 0
    for record in records:
        actual = run_actual_seconds(record)
        if actual is None:
            skipped += 1
            continue
        samples.append((run_shape(record), actual))
    coefficients = fit_cost_model(samples)
    rows = []
    errors = []
    for shape, actual in samples:
        estimate = forecast(coefficients, shape)
        pct = (abs(estimate - actual) / actual * 100.0) if actual > 0 else 0.0
        errors.append(pct)
        rows.append({"shape": shape, "actual_seconds": actual,
                     "forecast_seconds": round(estimate, 3),
                     "abs_pct_error": round(pct, 3)})
    return {
        "coefficients": [round(c, 6) for c in coefficients],
        "runs_scored": len(rows),
        "runs_skipped_no_timestamps": skipped,
        "mean_abs_pct_error": round(sum(errors) / len(errors), 3) if errors else None,
        "rows": rows,
    }


def load_run_records(repo: Path) -> list[dict[str, Any]]:
    """Every run record under the repo's .gsd tree (read-only)."""
    base = repo / runner.STATE_ROOT
    records: list[dict[str, Any]] = []
    if not base.exists():
        return records
    for path in sorted(base.glob("*/runs/*.json")):
        try:
            records.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return records


# Fixture briefs with a known-correct workbook, over the runner's
# fixture registry + fixture playbooks written by the self-test.
RETRIEVAL_FIXTURES = [
    {"brief": "please alpha fix this", "workbook": "plugins/pstack/skills/poteto-mode/playbooks/fix.md"},
    {"brief": "please beta build this", "workbook": "plugins/pstack/skills/poteto-mode/playbooks/build.md"},
]


def self_test() -> int:
    import tempfile

    checks = 0

    def check(cond: bool, label: str) -> None:
        nonlocal checks
        checks += 1
        if not cond:
            print(f"SELF-TEST FAIL: {label}")
            raise SystemExit(1)

    registry = runner._fixture_registry()
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        playbooks = repo / "plugins/pstack/skills/poteto-mode/playbooks"
        playbooks.mkdir(parents=True)
        (playbooks / "fix.md").write_text(
            "# fix\nRepair the defect, alpha fix workflow, verify the repair.\n",
            encoding="utf-8")
        (playbooks / "build.md").write_text(
            "# build\nAssemble the artefact, beta build workflow, verify the build.\n",
            encoding="utf-8")
        for case in RETRIEVAL_FIXTURES:
            top = retrieve(repo, registry, case["brief"], top=1)
            check(bool(top and top[0]["workbook"] == case["workbook"]),
                  f"retrieval for {case['brief']!r} returned "
                  f"{top[0]['workbook'] if top else None}, "
                  f"expected {case['workbook']}")
    # Forecast: synthetic records with a known linear cost law.
    def record(nodes: int, seconds: float) -> dict[str, Any]:
        base = datetime(2026, 1, 1, 0, 0, 0)  # noqa: DTZ001  synthetic record, only differences matter
        transitions = []
        from datetime import timedelta
        states = ["selected", "running", "verifying", "done"]
        for i in range(nodes):
            at = base + timedelta(seconds=seconds * i / max(nodes - 1, 1))
            transitions.append({"seq": i + 1, "to": states[min(i, 3)],
                                  "at": at.isoformat() + "Z"})
        return {"transitions": transitions}

    records = [record(n, 10.0 * n) for n in (2, 3, 4, 5, 6)]
    report = forecast_report(records)
    check(report["runs_scored"] == 5, "forecast scored all synthetic runs")
    check(report["mean_abs_pct_error"] is not None
          and report["mean_abs_pct_error"] < 25.0,
          f"forecast error under the known law: {report['mean_abs_pct_error']}")
    print(f"SELF-TEST OK ({checks} checks)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--brief", default=None,
                        help="retrieve workbooks for this brief")
    parser.add_argument("--forecast-report", action="store_true",
                        help="forecast vs actual over the repo's run records")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    repo = args.repo.resolve()
    registry_path = Path(__file__).resolve().parents[2] / tool_registry.REGISTRY_REL
    registry = tool_registry.load_registry(registry_path)
    if args.brief is not None:
        print(json.dumps(retrieve(repo, registry, args.brief), indent=2))
        return 0
    if args.forecast_report:
        print(json.dumps(forecast_report(load_run_records(repo)), indent=2))
        return 0
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
