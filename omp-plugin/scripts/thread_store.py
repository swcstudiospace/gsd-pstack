#!/usr/bin/env python3
"""Read/validate scan of ``.planning/threads/`` thread records (v6 thread-store).

Row 5 of milestone v6 (``.planning/phases/21-core-v6-subcommands/
REQUIREMENTS.md``), derived read-only from the upstream
``gsd-thread`` skill / ``thread`` workflow (``gsd-core/skills/gsd-thread``,
``gsd-core/workflows/thread.md``): thread records are markdown files at
``.planning/threads/{slug}.md`` whose frontmatter carries ``slug``,
``title``, ``status`` (``open``, ``in_progress`` or ``resolved``) and
``updated``.  This tool is the read/validate leg only; upstream
create/close interactivity stays host-side and nothing is written.

Output (sorted deterministic JSON on stdout)::

    {"counts": {"open": <int>, "resolved": <int>},
     "findings": [{"code", "path", "detail"}, ...],
     "threads": [{"slug", "title", "status", "updated"}, ...]}

* ``threads`` holds only fully valid records, sorted by slug.  A record
  with any finding is excluded here and reported under ``findings``.
* ``counts.open`` counts ``open`` plus ``in_progress`` records (the
  upstream LIST-OPEN filter); ``counts.resolved`` counts ``resolved``.
* Finding codes: ``bad_frontmatter`` (no/unterminated ``---`` block,
  malformed or duplicate key line), ``missing_field`` (empty/missing
  ``slug`` or ``status``), ``invalid_status`` (status outside the
  upstream closed set), ``slug_mismatch`` (frontmatter slug differs
  from the filename stem), ``dangling_ref`` (a ``.planning/threads/``
  reference in the body whose target file does not exist) and
  ``unreadable_record`` (cannot be read as UTF-8).  Findings are
  sorted by ``(path, code, detail)``; ``path`` is relative to the
  repo root.

Exit codes: 0 = every record valid, 1 = at least one finding,
2 = usage error (root missing/not a directory, or the
``.planning/threads/`` directory absent/unreadable; the error JSON
goes to stderr).  ``--self-test`` builds tempfile fixtures and exits
0 iff every expectation holds.  Stdlib-only, no network, read-only.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

VALID_STATUSES = ("open", "in_progress", "resolved")
_THREAD_REF_RE = re.compile(r"\.planning/threads/([A-Za-z0-9][A-Za-z0-9._-]*\.md)")


def _issue(code: str, path: str, detail: str) -> dict[str, str]:
    return {"code": code, "path": path, "detail": detail}


def _rel(path: Path, base: Path) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except (OSError, RuntimeError, ValueError):
        return path.name


def parse_frontmatter(text: str) -> tuple[dict[str, str] | None, str, str]:
    """Parse a leading ``---`` frontmatter block.

    Return ``(fields, "", body)`` on success or ``(None, detail, "")``
    when the block is bad frontmatter.  Values are stripped of
    surrounding whitespace and one matching pair of quotes; otherwise
    they are kept verbatim.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, "missing opening '---' frontmatter delimiter", ""
    closing = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            closing = idx
            break
    if closing is None:
        return None, "unterminated frontmatter block (no closing '---')", ""
    fields: dict[str, str] = {}
    for lineno in range(1, closing):
        line = lines[lineno]
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, sep, value = line.partition(":")
        key = key.strip()
        if not sep or not key:
            return None, f"malformed frontmatter line {lineno + 1}: {line.strip()!r}", ""
        if key in fields:
            return None, f"duplicate frontmatter key '{key}'", ""
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        fields[key] = value
    return fields, "", "\n".join(lines[closing + 1 :])


def scan_threads(threads_dir: Path, root: Path) -> dict[str, Any]:
    """Scan ``<root>/.planning/threads/*.md`` (or ``threads_dir`` directly).

    ``threads_dir`` must exist as a directory (``main`` enforces the
    exit-2 usage leg); an unreadable directory raises ``OSError``.
    """
    findings: list[dict[str, str]] = []
    threads: list[dict[str, str]] = []
    for path in sorted(threads_dir.iterdir(), key=lambda p: p.name):
        if not path.is_file() or path.suffix.lower() != ".md":
            continue
        rel = _rel(path, root)
        try:
            text = path.read_text(encoding="utf-8", errors="strict")
        except (OSError, UnicodeDecodeError) as exc:
            findings.append(_issue("unreadable_record", rel, f"cannot be read as UTF-8: {exc}"))
            continue
        fields, error, body = parse_frontmatter(text)
        if fields is None:
            findings.append(_issue("bad_frontmatter", rel, error))
            continue
        record_findings: list[dict[str, str]] = []
        slug = fields.get("slug", "")
        status = fields.get("status", "")
        if not slug:
            record_findings.append(_issue("missing_field", rel, "missing slug"))
        elif slug != path.stem:
            record_findings.append(
                _issue("slug_mismatch", rel, f"slug '{slug}' differs from filename stem '{path.stem}'")
            )
        if not status:
            record_findings.append(_issue("missing_field", rel, "missing status"))
        elif status not in VALID_STATUSES:
            record_findings.append(
                _issue("invalid_status", rel, f"status '{status}' is not one of {', '.join(VALID_STATUSES)}")
            )
        for ref in sorted(set(_THREAD_REF_RE.findall(body))):
            if not (threads_dir / ref).is_file():
                record_findings.append(
                    _issue("dangling_ref", rel, f"references '.planning/threads/{ref}' which does not exist")
                )
        if record_findings:
            findings.extend(record_findings)
            continue
        threads.append(
            {
                "slug": slug,
                "title": fields.get("title", ""),
                "status": status,
                "updated": fields.get("updated", ""),
            }
        )
    threads.sort(key=lambda t: t["slug"])
    findings.sort(key=lambda f: (f["path"], f["code"], f["detail"]))
    counts = {
        "open": sum(1 for t in threads if t["status"] in ("open", "in_progress")),
        "resolved": sum(1 for t in threads if t["status"] == "resolved"),
    }
    return {"threads": threads, "counts": counts, "findings": findings}


def _threads_dir(root: Path) -> Path:
    if root.name == ".planning":
        return root / "threads"
    return root / ".planning" / "threads"


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


_CLEAN_FILES = {
    ".planning/threads/auth-decision.md": (
        "---\nslug: auth-decision\ntitle: OAuth vs Session tokens\n"
        "status: open\ncreated: 2026-04-09\nupdated: 2026-04-09\n---\n\n"
        "# Thread: OAuth vs Session tokens\n"
    ),
    ".planning/threads/db-schema-v2.md": (
        "---\nslug: db-schema-v2\ntitle: Connection pool sizing\n"
        "status: in_progress\nupdated: 2026-04-07\n---\n\n# Thread: Connection pool sizing\n"
    ),
    ".planning/threads/frontend-build-tools.md": (
        "---\nslug: frontend-build-tools\ntitle: Vite vs webpack\n"
        "status: resolved\nupdated: 2026-04-01\n---\n\n# Thread: Vite vs webpack\n"
    ),
}


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as tmp_s:
        tmp = Path(tmp_s)

        clean = tmp / "clean"
        for rel, text in _CLEAN_FILES.items():
            _write(clean, rel, text)
        result = scan_threads(_threads_dir(clean), clean)
        expect(result["findings"] == [], "clean: no findings")
        expect(
            [t["slug"] for t in result["threads"]] == ["auth-decision", "db-schema-v2", "frontend-build-tools"],
            "clean: threads sorted by slug",
        )
        expect(result["counts"] == {"open": 2, "resolved": 1}, "clean: counts open/resolved")
        expect(
            result["threads"][0]
            == {"slug": "auth-decision", "title": "OAuth vs Session tokens", "status": "open", "updated": "2026-04-09"},
            "clean: first record verbatim fields",
        )
        expect(scan_threads(_threads_dir(clean), clean) == result, "clean: deterministic on re-run")

        proc = subprocess.run(
            [sys.executable, str(script), "--root", str(clean)],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(proc.returncode == 0, "cli-clean: exits 0")
        try:
            payload = json.loads(proc.stdout)
            expect(
                payload["counts"] == {"open": 2, "resolved": 1} and payload["findings"] == [],
                "cli-clean: JSON counts/findings",
            )
        except (ValueError, KeyError, TypeError):
            expect(False, "cli-clean: JSON counts/findings")

        def broken(name: str, files: dict[str, str], code: str, label: str) -> None:
            repo = tmp / name
            for rel, text in files.items():
                _write(repo, rel, text)
            res = scan_threads(_threads_dir(repo), repo)
            expect(code in {f["code"] for f in res["findings"]}, f"{label}: {code} fires")

        broken(
            "badfm",
            {".planning/threads/x.md": "# Thread: x\n"},
            "bad_frontmatter",
            "no-frontmatter",
        )
        broken(
            "unterm",
            {".planning/threads/x.md": "---\nslug: x\nstatus: open\n\n# Thread: x\n"},
            "bad_frontmatter",
            "unterminated",
        )
        broken(
            "noslug",
            {".planning/threads/x.md": "---\ntitle: X\nstatus: open\n---\n\nbody\n"},
            "missing_field",
            "missing-slug",
        )
        broken(
            "nostatus",
            {".planning/threads/x.md": "---\nslug: x\ntitle: X\n---\n\nbody\n"},
            "missing_field",
            "missing-status",
        )
        broken(
            "badstatus",
            {".planning/threads/x.md": "---\nslug: x\nstatus: paused\n---\n\nbody\n"},
            "invalid_status",
            "invalid-status",
        )
        broken(
            "mismatch",
            {".planning/threads/x.md": "---\nslug: y\nstatus: open\n---\n\nbody\n"},
            "slug_mismatch",
            "slug-mismatch",
        )
        broken(
            "dangling",
            {".planning/threads/x.md": "---\nslug: x\nstatus: open\n---\n\nSee `.planning/threads/ghost.md`.\n"},
            "dangling_ref",
            "dangling-ref",
        )

        dirty = tmp / "noslug"
        proc = subprocess.run(
            [sys.executable, str(script), "--root", str(dirty)],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(proc.returncode == 1, "cli-dirty: exits 1")

        missing = tmp / "missing"
        missing.mkdir(parents=True)
        proc = subprocess.run(
            [sys.executable, str(script), "--root", str(missing)],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(proc.returncode == 2 and proc.stdout == "", "cli-missing-threads-dir: exits 2, no stdout packet")

        first = subprocess.run(
            [sys.executable, str(script), "--root", str(clean)],
            capture_output=True,
            text=True,
            check=False,
        )
        rerun = subprocess.run(
            [sys.executable, str(script), "--root", str(clean)],
            capture_output=True,
            text=True,
            check=False,
        )
        expect(rerun.returncode == 0 and rerun.stdout == first.stdout, "cli-clean-rerun: deterministic stdout")

    return 1 if failures else 0


def _resolve_root(args: argparse.Namespace) -> Path:
    chosen = args.path or args.root or args.repo or "."
    return Path(chosen)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read/validate scan of .planning/threads/*.md thread records; "
        "prints JSON {threads, counts, findings} to stdout.",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog=(
            "Exit codes: 0 = all records valid, 1 = broken record(s) listed in findings, "
            "2 = usage error (root or .planning/threads/ absent/unreadable). "
            "--self-test exits 0 on pass, 1 on failure.\n"
            "Examples:\n"
            "  thread_store.py --root .\n"
            "  thread_store.py --root /path/to/repo --json\n"
            "  thread_store.py --dry-run --root ."
        ),
    )
    where = parser.add_mutually_exclusive_group()
    where.add_argument("path", nargs="?", default=None, help="repo root (default: cwd)")
    where.add_argument("--root", default=None, help="repo root containing .planning/ (default: cwd)")
    where.add_argument("--repo", default=None, help="alias for --root")
    parser.add_argument("--json", action="store_true", help="accepted; output is always JSON")
    parser.add_argument("--dry-run", action="store_true", help="accepted; the scan is read-only and writes nothing")
    parser.add_argument("--self-test", action="store_true", help="run the built-in tempfile-fixture self-test")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    root = _resolve_root(args)
    threads_dir = _threads_dir(root)
    if not root.is_dir() or not threads_dir.is_dir():
        print(
            json.dumps(
                {"error": f"threads directory '{threads_dir.as_posix()}' does not exist or is not a readable directory"}
            ),
            file=sys.stderr,
        )
        return 2
    try:
        result = scan_threads(threads_dir, root)
    except OSError as exc:
        print(
            json.dumps({"error": f"threads directory '{threads_dir.as_posix()}' cannot be read: {exc}"}),
            file=sys.stderr,
        )
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
