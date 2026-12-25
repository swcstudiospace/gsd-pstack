#!/usr/bin/env python3
"""Capture UI evidence with Playwright Chromium (E-L1/E-L2 host driver).

HOST DRIVER — NOT stdlib-canonical
----------------------------------
This script is deliberately *not* part of the canonical stdlib-only
``omp-plugin/scripts/*.py`` set (``memory_bridge.py`` and peers). It is an
explicitly labelled host driver: it needs the host's installed Playwright
Python package and a downloaded Chromium binary, and it must say so rather
than borrow the canonical set's "runs anywhere with the stdlib" guarantee.
CI installs neither Playwright nor a browser, so on CI this driver can
only prove its refusal paths; a live capture is host-proved and
CI-skipped-by-design (see ``tests/test_ui_capture.py``).

What it does
------------
Given a URL or a local file (or repeatable ``--surface NAME=URL|FILE``
pairs for one capture bundle per surface/state, E-L2), it launches the
already-installed Playwright Chromium, drives the surface, and files,
per surface, a screenshot, an accessibility-snapshot summary, and a
console/network log under ``.gsd/<tool>/runs/<run_id>/<surface>/`` plus a
run-level ``record.json``. ``<tool>`` is the ``--tool`` argument
(``ui-contract`` for E-L1, ``ui-review-loop`` for E-L2).

The honesty rule (the point of the driver)
------------------------------------------
If Playwright/Chromium is absent — or absence is forced via
``UI_CAPTURE_NO_BROWSER=1`` or ``--force-absent`` — the driver exits 2 and
records ``INCONCLUSIVE`` for every surface. It never manufactures a pass:
no screenshot is claimed, no grade is emitted. The refusal record is still
filed (``record.json`` exists, status ``INCONCLUSIVE``) so a run pointer
is citable as a refusal, never as evidence of a working surface.

Exit codes: 0 = every surface captured; 2 = INCONCLUSIVE (browser absent
or a surface could not be captured); 1 = usage/validation error.

Review records (E-L2)
---------------------
``build_review_record`` turns per-pillar grades into the evidence record
described in ``omp-plugin/docs/ui-review-workbook.md``. A pillar grade
(1-4) without a capture pointer is rejected/normalised to
``INCONCLUSIVE`` with the grade dropped — a grade must be backed by a
capture or it is not a grade. ``--self-test`` exercises exactly these
unit paths (refusal record shape, pillar-grade rejection) and passes
with no browser installed.

Determinism: no timestamps, no network beyond the target URL/file the
caller named; fixed viewport; record fields are emitted in a fixed order
with sorted JSON keys where the record is a mapping.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, cast

ENV_FORCE_ABSENT = "UI_CAPTURE_NO_BROWSER"
EXIT_CAPTURED = 0
EXIT_INCONCLUSIVE = 2
EXIT_USAGE = 1
VIEWPORT = {"width": 1280, "height": 800}
NAV_TIMEOUT_MS = 30000

# The 6 audit pillars, canonical names per gsd-core's ui-review
# requirements (gsd-core/docs/features/ui-review.md, REQ-UIREVIEW-01),
# scored 1-4 each.
PILLARS = (
    "Copywriting",
    "Visuals",
    "Color",
    "Typography",
    "Spacing",
    "Experience Design",
)

_SURFACE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


# --- targets and surfaces ---------------------------------------------------


def parse_surface(spec: str) -> tuple[str, str]:
    """Parse one ``NAME=URL|FILE`` surface spec; ``ValueError`` if malformed."""
    name, sep, target = spec.partition("=")
    if not sep or not _SURFACE_NAME_RE.match(name) or ".." in name or not target:
        raise ValueError(
            f"invalid --surface {spec!r}: expected NAME=URL|FILE with NAME "
            "matching [A-Za-z0-9][A-Za-z0-9._-]*"
        )
    return name, target


def target_to_url(target: str, repo: Path) -> tuple[str, str]:
    """Resolve one target to a navigable URL.

    Returns ``(url, missing_reason)``; ``missing_reason`` is non-empty when
    the target names a local file that does not exist (``url`` is then the
    would-be file URL, kept for the record). ``http(s)://`` and ``file://``
    targets pass through unchanged. A ``#fragment`` suffix (naming a state
    inside one fixture page) is preserved.
    """
    if target.startswith(("http://", "https://", "file://")):
        return target, ""
    path_part, hash_sep, fragment = target.partition("#")
    path = Path(path_part)
    if not path.is_absolute():
        path = repo / path
    url = path.resolve().as_uri()
    if hash_sep:
        url = f"{url}#{fragment}"
    if not path.exists():
        return url, f"local target not found: {path_part}"
    return url, ""


# --- browser presence --------------------------------------------------------


def playwright_chromium_status(force_absent: bool = False) -> tuple[bool, str]:
    """Report whether Playwright Chromium is importable *and* downloaded.

    ``force_absent`` (or the ``UI_CAPTURE_NO_BROWSER=1`` env var) simulates
    a host without the browser, which is how the refusal path is tested.
    """
    if force_absent or os.environ.get(ENV_FORCE_ABSENT) == "1":
        return False, (
            "playwright chromium forced absent "
            f"({ENV_FORCE_ABSENT}=1 or --force-absent)"
        )
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        return False, f"playwright not importable: {exc}"
    try:
        with sync_playwright() as playwright:
            executable = Path(playwright.chromium.executable_path)
    except Exception as exc:  # driver misinstalled; still a refusal reason
        return False, f"playwright chromium probe failed: {exc}"
    if not executable.exists():
        return False, f"playwright chromium executable missing: {executable}"
    return True, ""


# --- capture -----------------------------------------------------------------


def _default_run_id(tool: str, surfaces: list[tuple[str, str]]) -> str:
    """Deterministic run id from tool + surfaces (no timestamps)."""
    canonical = json.dumps(
        {"tool": tool, "surfaces": surfaces}, sort_keys=True, ensure_ascii=False
    )
    return "run-" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]


def _require_segment(label: str, value: str) -> None:
    """``value`` becomes one directory name under ``.gsd/``; anything that could leave it is refused."""
    if not _SURFACE_NAME_RE.fullmatch(value) or ".." in value:
        raise ValueError(
            f"{label} must be letters, digits, '.', '_' or '-' without '..', got {value!r}"
        )


def _inconclusive_surface(
    name: str, target: str, reason: str
) -> dict[str, Any]:
    return {
        "name": name,
        "target": target,
        "status": "INCONCLUSIVE",
        "screenshot": None,
        "accessibility_snapshot": None,
        "console_network_log": None,
        "controls": [],
        "reason": reason,
    }


def _capture_one_surface(
    page: Any, run_dir: Path, name: str, target: str, url: str
) -> dict[str, Any]:
    """Capture one surface on an open page; raises on navigation failure."""
    surface_dir = run_dir / name
    surface_dir.mkdir(parents=True, exist_ok=True)
    events: list[dict[str, Any]] = []

    def on_console(msg: Any) -> None:
        events.append({"type": "console", "level": msg.type, "text": msg.text})

    def on_page_error(exc: object) -> None:
        events.append({"type": "pageerror", "text": str(exc)})

    def on_response(response: Any) -> None:
        events.append(
            {"type": "response", "status": response.status, "url": response.url}
        )

    def on_request_failed(request: Any) -> None:
        events.append(
            {
                "type": "requestfailed",
                "url": request.url,
                "error": str(request.failure),
            }
        )

    page.on("console", on_console)
    page.on("pageerror", on_page_error)
    page.on("response", on_response)
    page.on("requestfailed", on_request_failed)
    try:
        page.goto(url, wait_until="load", timeout=NAV_TIMEOUT_MS)
        screenshot_path = surface_dir / "screenshot.png"
        page.screenshot(path=str(screenshot_path), full_page=True)
        snapshot_text = _accessibility_snapshot_text(page)
        snapshot_path = surface_dir / "accessibility.txt"
        snapshot_path.write_text(snapshot_text, encoding="utf-8", newline="\n")
        controls = _labelled_controls(page)
    finally:
        page.remove_listener("console", on_console)
        page.remove_listener("pageerror", on_page_error)
        page.remove_listener("response", on_response)
        page.remove_listener("requestfailed", on_request_failed)
    log_path = surface_dir / "console-network.json"
    log_path.write_text(
        json.dumps(events, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return {
        "name": name,
        "target": target,
        "status": "CAPTURED",
        "screenshot": f"{name}/screenshot.png",
        "accessibility_snapshot": f"{name}/accessibility.txt",
        "console_network_log": f"{name}/console-network.json",
        "controls": controls,
        "reason": "",
    }


def _accessibility_snapshot_text(page: Any) -> str:
    """ARIA snapshot text, falling back to the legacy accessibility tree."""
    try:
        return cast("str", page.locator("body").aria_snapshot())
    except Exception:
        snapshot = page.accessibility.snapshot()
        if snapshot is None:
            return ""
        return json.dumps(snapshot, indent=2, ensure_ascii=False, sort_keys=True)


def _labelled_controls(page: Any) -> list[dict[str, str]]:
    """Labelled controls in document order (deterministic fixture evidence)."""
    try:
        raw = page.evaluate(
            """() => Array.from(
                document.querySelectorAll(
                    'button, a, input, select, textarea, [aria-label]'
                )
            ).map(el => ({
                tag: el.tagName.toLowerCase(),
                label: el.getAttribute('aria-label')
                    || el.innerText || el.value || el.id || '',
            })).filter(x => x.label)"""
        )
    except Exception:
        return []
    return [
        {"tag": str(item.get("tag", "")), "label": str(item.get("label", ""))}
        for item in raw
        if isinstance(item, dict)
    ]


def capture_surfaces(
    repo: Path,
    tool: str,
    surfaces: list[tuple[str, str]],
    run_id: str | None = None,
    force_absent: bool = False,
) -> tuple[dict[str, Any], int]:
    """File one run record under ``.gsd/<tool>/runs/<run_id>/``.

    Returns ``(record, exit_code)``. Absent browser (or forced absence)
    files an ``INCONCLUSIVE`` record and returns exit 2 — never a pass.
    """
    repo = Path(repo).resolve()
    if run_id is None:
        run_id = _default_run_id(tool, surfaces)
    _require_segment("tool", tool)
    _require_segment("run id", run_id)
    for name, _target in surfaces:
        _require_segment("surface name", name)
    run_dir = repo / ".gsd" / tool / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    available, reason = playwright_chromium_status(force_absent)
    if not available:
        record_surfaces = [
            _inconclusive_surface(name, target, reason) for name, target in surfaces
        ]
        record = _run_record(tool, run_id, "INCONCLUSIVE", reason, record_surfaces)
        _write_record(run_dir, record)
        return record, EXIT_INCONCLUSIVE

    resolved = [
        (name, target, *target_to_url(target, repo)) for name, target in surfaces
    ]
    record_surfaces = []
    viable = [(name, target, url) for name, target, url, missing in resolved if not missing]
    results: dict[str, dict[str, Any]] = {}
    if viable:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page(viewport=VIEWPORT)
                for name, target, url in viable:
                    try:
                        results[name] = _capture_one_surface(
                            page, run_dir, name, target, url
                        )
                    except Exception as exc:
                        results[name] = _inconclusive_surface(
                            name, target, f"capture failed: {exc}"
                        )
            finally:
                browser.close()
    for name, target, _url, missing in resolved:
        record_surfaces.append(
            results[name]
            if name in results
            else _inconclusive_surface(name, target, missing)
        )
    overall = (
        "CAPTURED"
        if all(item["status"] == "CAPTURED" for item in record_surfaces)
        else "INCONCLUSIVE"
    )
    record = _run_record(tool, run_id, overall, "", record_surfaces)
    _write_record(run_dir, record)
    return record, EXIT_CAPTURED if overall == "CAPTURED" else EXIT_INCONCLUSIVE


def _run_record(
    tool: str, run_id: str, status: str, reason: str,
    surfaces: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "tool": tool,
        "run_id": run_id,
        "status": status,
        "reason": reason,
        "run_dir": f".gsd/{tool}/runs/{run_id}",
        "surfaces": surfaces,
    }


def _write_record(run_dir: Path, record: dict[str, Any]) -> None:
    (run_dir / "record.json").write_text(
        json.dumps(record, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


# --- review record (E-L2) -----------------------------------------------------


def normalise_pillar(
    name: str, entry: dict[str, Any] | None = None, known: bool = True
) -> dict[str, Any]:
    """Normalise one pillar entry; a grade without a capture is INCONCLUSIVE.

    Input entry keys: ``grade`` (alias ``score``), ``capture`` (alias
    ``capture_pointer``), ``contract_line`` (alias ``divergence``),
    ``reason``. Output is the workbook record shape: ``{pillar, grade,
    status, capture, contract_line, reason}`` where a rejected grade is
    dropped to ``None`` and ``status`` is ``INCONCLUSIVE``.
    """
    entry = entry or {}
    grade = entry.get("grade", entry.get("score"))
    capture = entry.get("capture", entry.get("capture_pointer")) or ""
    if not isinstance(capture, str):
        capture = ""
    contract_line = entry.get("contract_line", entry.get("divergence", "")) or ""
    reason_in = str(entry.get("reason", "") or "")

    def inconclusive(reason: str) -> dict[str, Any]:
        return {
            "pillar": name,
            "grade": None,
            "status": "INCONCLUSIVE",
            "capture": capture or None,
            "contract_line": str(contract_line),
            "reason": reason,
        }

    if not known:
        return inconclusive(
            "unknown pillar name; grade not carried into the record"
            + (f"; {reason_in}" if reason_in else "")
        )
    if isinstance(grade, bool) or not isinstance(grade, int) or not 1 <= grade <= 4:
        if grade is None:
            reason = "no grade supplied"
        else:
            reason = f"invalid grade {grade!r}: expected an integer 1-4"
        return inconclusive(reason + (f"; {reason_in}" if reason_in else ""))
    if not capture:
        return inconclusive(
            "pillar grade without capture pointer rejected/normalised "
            "to INCONCLUSIVE"
            + (f"; {reason_in}" if reason_in else "")
        )
    return {
        "pillar": name,
        "grade": grade,
        "status": "GRADED",
        "capture": capture,
        "contract_line": str(contract_line),
        "reason": reason_in,
    }


def build_review_record(
    run_id: str,
    grades: dict[str, Any] | None = None,
    tool: str = "ui-review-loop",
) -> dict[str, Any]:
    """Build the per-pillar evidence record (see ui-review-workbook.md).

    Every canonical pillar appears exactly once, in canonical order.
    Pillars with no supplied grade are ``INCONCLUSIVE``; unknown pillar
    names are carried as ``INCONCLUSIVE`` rather than silently dropped.
    """
    grades = grades or {}
    pillars = [normalise_pillar(name, grades.get(name)) for name in PILLARS]
    for extra in sorted(set(grades) - set(PILLARS)):
        pillars.append(normalise_pillar(extra, grades.get(extra), known=False))
    graded = sum(1 for item in pillars if item["status"] == "GRADED")
    return {
        "tool": tool,
        "run_id": run_id,
        "pillars": pillars,
        "summary": {
            "graded": graded,
            "inconclusive": len(pillars) - graded,
        },
    }


# --- self-test (unit paths only; passes with no browser) ----------------------


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(f"{'ok' if condition else 'FAIL'}  {label}")
        if not condition:
            failures.append(label)

    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        fixture = repo / "surface.html"
        fixture.write_text("<title>t</title><h1>hi</h1>\n", encoding="utf-8")

        # Refusal record shape: forced-absent browser -> INCONCLUSIVE, exit 2.
        record, code = capture_surfaces(
            repo,
            "ui-contract",
            [("default", str(fixture))],
            run_id="selftest-refusal",
            force_absent=True,
        )
        record_path = repo / ".gsd/ui-contract/runs/selftest-refusal/record.json"
        expect(code == EXIT_INCONCLUSIVE == 2, "refusal: exit code is 2")
        expect(record["status"] == "INCONCLUSIVE", "refusal: run status INCONCLUSIVE")
        expect(
            record_path.is_file(),
            "refusal: record.json filed under .gsd/ui-contract/runs/<id>/",
        )
        on_disk = json.loads(record_path.read_text(encoding="utf-8"))
        expect(on_disk == record, "refusal: record.json matches returned record")
        surface = record["surfaces"][0]
        expect(
            surface["status"] == "INCONCLUSIVE"
            and surface["screenshot"] is None
            and "forced absent" in surface["reason"],
            "refusal: surface INCONCLUSIVE, no screenshot claimed",
        )
        expect(
            "pass" not in json.dumps(record).lower(),
            "refusal: never a pass anywhere in the record",
        )

        # Env-var forcing takes the same path (the tests' absent-browser lever).
        os.environ[ENV_FORCE_ABSENT] = "1"
        try:
            available, reason = playwright_chromium_status()
        finally:
            os.environ.pop(ENV_FORCE_ABSENT, None)
        expect(
            not available and "forced absent" in reason,
            "refusal: env var forces the absent-browser path",
        )

        # Surface/target units.
        expect(
            parse_surface("empty-state=ui_surface.html#empty-state")
            == ("empty-state", "ui_surface.html#empty-state"),
            "surface: NAME=FILE#fragment parses",
        )
        for bad in ("no-equals", "=target", "../escape=target", "ok="):
            try:
                parse_surface(bad)
                accepted = True
            except ValueError:
                accepted = False
            expect(not accepted, f"surface: malformed {bad!r} rejected")
        url, missing = target_to_url("surface.html#empty-state", repo)
        expect(
            missing == "" and url.endswith("surface.html#empty-state"),
            "target: local file with fragment resolves to a file URL",
        )
        _url, missing = target_to_url("missing.html", repo)
        expect(missing.startswith("local target not found"), "target: missing file named")

        # Pillar-grade rejection: a grade without a capture pointer is
        # normalised to INCONCLUSIVE and the grade is dropped.
        review = build_review_record(
            "selftest-review",
            {
                "Visuals": {"grade": 3},  # no capture pointer
                "Color": {
                    "grade": 2,
                    "capture": ".gsd/ui-review-loop/runs/r1/default/screenshot.png",
                    "contract_line": "UI-SPEC accent: one accent only",
                },
                "Typography": {"grade": 9, "capture": "somewhere.png"},
            },
        )
        by_pillar = {item["pillar"]: item for item in review["pillars"]}
        expect(
            [item["pillar"] for item in review["pillars"]][:6] == list(PILLARS),
            "review: all 6 canonical pillars present in order",
        )
        expect(
            by_pillar["Visuals"]["status"] == "INCONCLUSIVE"
            and by_pillar["Visuals"]["grade"] is None
            and "capture pointer" in by_pillar["Visuals"]["reason"],
            "review: grade without capture pointer normalised to INCONCLUSIVE",
        )
        expect(
            by_pillar["Color"]["status"] == "GRADED"
            and by_pillar["Color"]["grade"] == 2
            and by_pillar["Color"]["capture"].endswith("screenshot.png"),
            "review: grade with capture pointer retained",
        )
        expect(
            by_pillar["Typography"]["status"] == "INCONCLUSIVE"
            and by_pillar["Typography"]["grade"] is None,
            "review: out-of-range grade normalised to INCONCLUSIVE",
        )
        expect(
            by_pillar["Copywriting"]["status"] == "INCONCLUSIVE"
            and by_pillar["Copywriting"]["reason"] == "no grade supplied",
            "review: ungraded pillar is INCONCLUSIVE with a reason",
        )
        expect(
            review["summary"] == {"graded": 1, "inconclusive": 5},
            "review: summary counts graded vs inconclusive",
        )

    return 1 if failures else 0


# --- CLI -----------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description=(
            "HOST DRIVER (not stdlib-canonical): capture UI surfaces with "
            "Playwright Chromium into .gsd/<tool>/runs/<id>/. Absent browser "
            "-> exit 2 with an INCONCLUSIVE record, never a pass."
        ),
    )
    parser.add_argument(
        "--repo",
        default=".",
        help="repository root; captures file under <repo>/.gsd/<tool>/runs/ (default: cwd)",
    )
    parser.add_argument(
        "--tool",
        default=None,
        help="capture tool name, e.g. ui-contract or ui-review-loop "
        "(required unless --self-test)",
    )
    parser.add_argument(
        "--run-id",
        default=None,
        help="run id under .gsd/<tool>/runs/ (default: deterministic hash of tool+surfaces)",
    )
    parser.add_argument(
        "--surface",
        action="append",
        default=[],
        metavar="NAME=URL|FILE",
        help="one capture bundle per surface/state; repeatable (E-L2)",
    )
    parser.add_argument(
        "--force-absent",
        action="store_true",
        help=f"simulate a host without Playwright Chromium (same lever as {ENV_FORCE_ABSENT}=1)",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run the built-in unit-path self-test (no browser needed)",
    )
    parser.add_argument(
        "target",
        nargs="?",
        default=None,
        help="single URL or local file, captured as the 'default' surface",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if not args.tool:
        parser.error("--tool is required unless --self-test")

    try:
        surfaces = [parse_surface(spec) for spec in args.surface]
        _require_segment("--tool", args.tool)
        if args.run_id is not None:
            _require_segment("--run-id", args.run_id)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_USAGE
    if args.target is not None:
        if any(name == "default" for name, _ in surfaces):
            parser.error("target and a --surface named 'default' are mutually exclusive")
        surfaces.insert(0, ("default", args.target))
    if not surfaces:
        parser.error("nothing to capture: pass a target or at least one --surface NAME=URL|FILE")

    record, code = capture_surfaces(
        Path(args.repo),
        args.tool,
        surfaces,
        run_id=args.run_id,
        force_absent=args.force_absent,
    )
    sys.stdout.write(json.dumps(record, indent=2, ensure_ascii=False, sort_keys=True) + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
