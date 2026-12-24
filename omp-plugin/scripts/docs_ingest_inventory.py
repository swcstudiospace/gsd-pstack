#!/usr/bin/env python3
"""Read-only inventory of a documentation tree (v6 docs-ingest-inventory).

This is the estate-code counterpart of the upstream
``gsd-ingest-docs`` skill's discovery leg
(``gsd-core/skills/gsd-ingest-docs``): before any bootstrap or merge
synthesises ``.planning/`` artifacts from existing docs, the docs
that exist must be inventoried -- each document hashed, its headings
and links recorded, and broken relative links surfaced.  Unlike the
upstream skill this tool never synthesises or writes planning files;
it only inventories.

Inputs
------
``--root <docs-root>`` (repeatable, required)
    One or more directory trees to walk (or a single document file).
    Document suffixes: ``.md``, ``.markdown``, ``.mdx``, ``.txt``,
    ``.rst`` (case-insensitive).  Hidden directories (including
    ``.git``) are pruned; symlinked directories are not followed.
    A file reached through more than one root is inventoried once.

Per document
------------
``{path, bytes, sha256, headings, links}`` where ``path`` is the
path as walked from the ``--root`` argument as passed, ``bytes`` the
byte length, ``sha256`` the hex digest of the raw bytes (empty
string when the file cannot be read at all), ``headings`` the
Markdown headings in document order (ATX ``#`` headings and Setext
``===``/``---`` headings, text stripped), and ``links`` the sorted
unique destinations of Markdown inline links ``[text](dest)`` and
link reference definitions ``[id]: dest``, each as
``{target, broken}``.  Image destinations are included; HTML
``<a href>`` links are not scanned.

A link is *broken* only when it is relative (no scheme, not
protocol-relative, not a bare ``#anchor``) and its target -- after
stripping any ``#fragment``/``?query`` and URL-decoding -- does not
exist relative to the linking document (a leading ``/`` resolves
against the document's ``--root``).  External, anchor-only and
fragment-only links are never broken; heading-anchor existence is
not validated.  A file that is not valid UTF-8 (or cannot be read)
counts as unreadable: it still appears in ``documents`` (with the
raw-bytes digest when readable, empty headings/links when not
decodable).

Output
------
Sorted deterministic JSON on stdout with exactly two keys:
``{documents: [...], counts: {...}}``.  ``documents`` is sorted by
``path``; ``counts`` is ``{documents, unreadable, broken_links,
links, headings, total_bytes}`` (ints).

Exit codes
----------
0 -- inventory emitted, every document readable, no broken links.
1 -- findings: at least one unreadable file or broken relative link
     (the inventory JSON is still emitted).
2 -- usage error: no ``--root`` given, a root missing or not a
     file/directory, or no documents found under any root (nothing
     to inventory).  Errors are JSON on stderr.

Read-only: the script writes nothing.  ``--self-test`` builds
tempfile fixtures for the clean, broken-link, unreadable,
repeatable-root and no-documents cases and exits 0 iff every
expectation holds (1 if any fails).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote
from typing import Any

DOC_SUFFIXES = {".md", ".markdown", ".mdx", ".txt", ".rst"}
_ATX_RE = re.compile(r"^\s{0,3}#{1,6}\s+(.*?)\s*$")
_SETEXT_RE = re.compile(r"^\s*(=+|-+)\s*$")
_LINK_RE = re.compile(r"!?\[[^\]]*\]\(\s*(<[^>]+>|[^\s)]+)")
_REFDEF_RE = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*(<[^>]+>|\S+)")
_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


def extract_headings(text: str) -> list[str]:
    """Markdown headings (ATX and Setext) in document order, text only."""
    lines = text.splitlines()
    headings: list[str] = []
    for index, line in enumerate(lines):
        atx = _ATX_RE.match(line)
        if atx:
            headings.append(re.sub(r"\s#+\s*$", "", atx.group(1)).strip())
            continue
        if index and _SETEXT_RE.match(line):
            prev = lines[index - 1].strip()
            if (
                prev
                and not _ATX_RE.match(lines[index - 1])
                and not prev.startswith(("- ", "* ", "+ ", "|", "#"))
                and not re.match(r"^\d+[.)]\s", prev)
            ):
                headings.append(prev)
    return headings


def extract_links(text: str) -> list[str]:
    """Sorted unique Markdown link destinations (inline + reference defs)."""
    found: set[str] = set()
    for line in text.splitlines():
        for match in _LINK_RE.finditer(line):
            found.add(match.group(1).strip("<>"))
        refdef = _REFDEF_RE.match(line)
        if refdef:
            found.add(refdef.group(1).strip("<>"))
    return sorted(found)


def is_broken_link(target: str, doc_dir: Path, doc_root: Path) -> bool:
    """True when a relative link target does not exist (see module docstring)."""
    if not target or target.startswith(("#", "//")) or _SCHEME_RE.match(target):
        return False
    path_part = target.split("#", 1)[0].split("?", 1)[0]
    if not path_part:
        return False
    decoded = unquote(path_part)
    candidate = Path(decoded)
    if candidate.is_absolute():
        candidate = doc_root / decoded.lstrip("/")
    else:
        candidate = doc_dir / candidate
    return not candidate.exists()


def _document_files(root: Path) -> list[Path]:
    """Document files under one root, in deterministic walk order."""
    if root.is_file():
        return [root] if root.suffix.lower() in DOC_SUFFIXES else []
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in sorted(filenames):
            path = Path(dirpath) / name
            if path.suffix.lower() in DOC_SUFFIXES:
                found.append(path)
    return found


def inventory(roots: list[Path]) -> dict[str, Any]:
    """Inventory every document under ``roots`` (see module docstring).

    Raises ``ValueError`` when a root does not exist.
    """
    documents: list[dict[str, Any]] = []
    seen: set[Path] = set()
    unreadable = 0
    broken_links = 0
    link_total = 0
    heading_total = 0
    total_bytes = 0
    for root in roots:
        if not root.exists():
            raise ValueError(f"root '{root.as_posix()}' does not exist")
        doc_root = root if root.is_dir() else root.parent
        for path in _document_files(root):
            try:
                resolved = path.resolve()
            except (OSError, RuntimeError):
                resolved = path
            if resolved in seen:
                continue
            seen.add(resolved)
            entry: dict[str, Any] = {
                "path": path.as_posix(),
                "bytes": 0,
                "sha256": "",
                "headings": [],
                "links": [],
            }
            try:
                data = path.read_bytes()
            except OSError:
                unreadable += 1
                documents.append(entry)
                continue
            entry["bytes"] = len(data)
            entry["sha256"] = hashlib.sha256(data).hexdigest()
            total_bytes += len(data)
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                unreadable += 1
                documents.append(entry)
                continue
            entry["headings"] = extract_headings(text)
            heading_total += len(entry["headings"])
            links = []
            for target in extract_links(text):
                broken = is_broken_link(target, path.parent, doc_root)
                if broken:
                    broken_links += 1
                links.append({"target": target, "broken": broken})
            entry["links"] = links
            link_total += len(links)
            documents.append(entry)
    documents.sort(key=lambda d: d["path"])
    return {
        "documents": documents,
        "counts": {
            "broken_links": broken_links,
            "documents": len(documents),
            "headings": heading_total,
            "links": link_total,
            "total_bytes": total_bytes,
            "unreadable": unreadable,
        },
    }


def _write(root: Path, rel: str, content: object) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(str(content), encoding="utf-8")
    return path


def _snapshot(root: Path) -> list[str]:
    return sorted(
        p.relative_to(root).as_posix()
        for p in root.rglob("*")
        if p.is_file()
    )


_CLEAN_A = (
    "# Alpha\n\nSee [b](b.md), [titled](b.md \"B title\"), "
    "[web](https://example.com/x) and [top](#alpha).\n"
)
_CLEAN_B = "## Beta\n\nBack to [a](a.md#alpha).\n"


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()

    def cli(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(script), *args],
            capture_output=True, text=True, check=False,
        )

    with tempfile.TemporaryDirectory() as tmp_s:
        tmp = Path(tmp_s)
        docs = tmp / "docs"
        a_path = _write(docs, "a.md", _CLEAN_A)
        _write(docs, "b.md", _CLEAN_B)

        before = _snapshot(tmp)
        proc = cli("--root", str(docs))
        payload = json.loads(proc.stdout) if proc.stdout else {}
        by_path = {d["path"]: d for d in payload.get("documents", [])}
        a_entry = by_path.get(a_path.as_posix(), {})
        expect(proc.returncode == 0, "clean: exits 0")
        expect(
            payload.get("counts", {}).get("documents") == 2
            and payload.get("counts", {}).get("broken_links") == 0
            and payload.get("counts", {}).get("unreadable") == 0,
            "clean: counts",
        )
        expect(
            a_entry.get("sha256")
            == hashlib.sha256(_CLEAN_A.encode("utf-8")).hexdigest()
            and a_entry.get("bytes") == len(_CLEAN_A.encode("utf-8"))
            and a_entry.get("headings") == ["Alpha"],
            "clean: a.md bytes/sha256/headings",
        )
        expect(
            [link["target"] for link in a_entry.get("links", [])]
            == ["#alpha", "b.md", "https://example.com/x"]
            and all(not link["broken"] for link in a_entry.get("links", [])),
            "clean: external/anchor/relative links not broken",
        )
        expect(_snapshot(tmp) == before, "clean: read-only (no new files)")

        again = cli("--root", str(docs))
        expect(again.stdout == proc.stdout, "clean: deterministic on re-run")

        setext_docs = tmp / "setext"
        _write(setext_docs, "s.md", "Title\n=====\n\nBody.\n")
        proc = cli("--root", str(setext_docs))
        payload = json.loads(proc.stdout) if proc.stdout else {}
        heads = (payload.get("documents") or [{}])[0].get("headings")
        expect(
            proc.returncode == 0 and heads == ["Title"],
            "setext: heading extracted, exits 0",
        )

        broken_docs = tmp / "broken"
        _write(broken_docs, "c.md", "# C\n\n[gone](nope.md) and [ok](../docs/b.md)\n")
        proc = cli("--root", str(broken_docs), "--root", str(docs), "--root", str(docs))
        payload = json.loads(proc.stdout) if proc.stdout else {}
        expect(proc.returncode == 1, "broken-link: exits 1")
        expect(
            payload.get("counts", {}).get("broken_links") == 1
            and payload.get("counts", {}).get("documents") == 3,
            "broken-link: counts (repeat root deduped)",
        )

        bad_docs = tmp / "bad"
        raw = b"\xff\xfe not utf-8"
        _write(bad_docs, "bad.md", raw)
        proc = cli("--root", str(bad_docs))
        payload = json.loads(proc.stdout) if proc.stdout else {}
        entry = (payload.get("documents") or [{}])[0]
        expect(
            proc.returncode == 1
            and payload.get("counts", {}).get("unreadable") == 1
            and entry.get("sha256") == hashlib.sha256(raw).hexdigest()
            and entry.get("headings") == [] and entry.get("links") == [],
            "unreadable: exits 1, raw digest kept, no headings/links",
        )

        expect(cli().returncode == 2, "usage-no-root: exits 2")
        expect(
            cli("--root", str(tmp / "absent")).returncode == 2,
            "usage-missing-root: exits 2",
        )
        empty = tmp / "empty"
        empty.mkdir()
        expect(cli("--root", str(empty)).returncode == 2, "no-documents: exits 2")

    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only inventory of a documentation tree; prints "
        "JSON {documents, counts} to stdout. Writes nothing.",
        epilog="Exit codes: 0 = clean inventory, 1 = unreadable file or "
        "broken relative link, 2 = usage error or no documents found. "
        "--self-test exits 0 on pass, 1 on failure.",
    )
    parser.add_argument(
        "--root", action="append", default=[], metavar="DIR",
        help="documentation root to inventory; repeatable",
    )
    parser.add_argument(
        "--self-test", action="store_true",
        help="run the built-in tempfile-fixture self-test",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if not args.root:
        parser.error("--root is required")
    roots = [Path(r) for r in args.root]
    try:
        for root in roots:
            if not root.exists():
                raise ValueError(f"root '{root.as_posix()}' does not exist")
        result = inventory(roots)
    except (OSError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}, sort_keys=True), file=sys.stderr)
        return 2
    if not result["documents"]:
        print(
            json.dumps(
                {"error": "no documents found under any --root "
                          f"({', '.join(r.as_posix() for r in roots)})"},
                sort_keys=True,
            ),
            file=sys.stderr,
        )
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if (result["counts"]["broken_links"] or result["counts"]["unreadable"]) else 0


if __name__ == "__main__":
    sys.exit(main())
