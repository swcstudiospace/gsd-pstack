#!/usr/bin/env python3
"""Deterministic, stdlib-only quality gate for this repository.

Subcommands (exit 0 ok, 1 violations, 2 usage/io error):

- ``yaml``    Parse every ``.github/workflows/*.yml`` plus every tracked
              ``*.yaml`` outside submodules. Uses PyYAML when importable,
              otherwise a strict minimal check (tabs in indentation are
              rejected and workflow files must declare top-level
              ``name``/``on``/``jobs``). The mode that ran is printed.
- ``secrets`` Scan every tracked file outside the ``gsd-core/`` and
              ``plugins/`` submodules for high-confidence secret patterns
              (``core_contract.SECRET_PATTERNS``, Google and npm tokens,
              literal password assignments). A UTF-16 byte order mark is
              honoured; undecodable bytes are replaced, never skipped.
              Violations name only ``file:line``
              and the pattern name, never the secret value.
- ``links``   Every repo-relative markdown link (inline and reference
              definition, fenced code blocks skipped) in all tracked
              ``*.md`` outside the ``gsd-core/`` and ``plugins/``
              submodules must resolve inside the repository. Absolute
              paths are rejected, anchors are stripped, and fragment-only
              links, protocol-relative URLs and the URI schemes in
              ``_EXTERNAL_RE`` (web, mail, chat and git) are skipped.

``--self-test`` proves each checker catches a seeded violation and passes
clean input, using temp directories only (no repo writes).
"""

import argparse
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import core_contract  # noqa: E402

SUBMODULE_ROOTS = {"gsd-core", "plugins"}
WORKFLOW_REQUIRED_KEYS = {"name", "on", "jobs"}
GIT_TIMEOUT_S = 30

_SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    *core_contract.SECRET_PATTERNS,
    ("google_api_key", re.compile(r"AIza[0-9A-Za-z_-]{35}")),
    ("npm_token", re.compile(r"npm_[A-Za-z0-9]{36}")),
]
_PASSWORD_RE = re.compile(r"""(?i)(?:\b|_|pg)(?:password|passwd)(?:\s*=\s*|["']\s*:\s*(?=["']))(\S+)""")
_PLACEHOLDER_WORDS = {
    "",
    "none",
    "null",
    "redacted",
    "placeholder",
    "example",
    "changeme",
    "change-me",
    "replace-me",
    "your-password",
    "your_password",
    "dummy",
    "fake",
}
_PLACEHOLDER_MARKERS = (
    "placeholder",
    "changeme",
    "change-me",
    "your-password",
    "your_password",
    "replace-me",
    "redacted",
    "environ",
    "getenv",
)
_LINK_RE = re.compile(r"\]\(([^)]*)\)")
# The destination may sit on the next line; only a quoted or parenthesised
# title may follow it, so "[note]: see the docs" stays prose.
_REF_DEF_RE = re.compile(
    r"^ {0,3}\[(?!\^)[^\]\n]+\]:[ \t]*(?:\r?\n[ \t]*)?"
    r"(<[^<>\n]*>|\S+)(?=[ \t\r]*$|[ \t]+[\"'(])",
    re.M,
)
# Fences and quote markers may follow a list marker ("- ```", "- > text").
_LIST_MARKER = r"(?:(?:[-+*]|\d{1,9}[.)])[ \t]+)?"
_FENCE_RE = re.compile(r"^[ \t]*" + _LIST_MARKER + r"(`{3,}|~{3,})")
_QUOTE_RE = re.compile(r"[ \t]*" + _LIST_MARKER + r">[ \t]?")
# A closed list: any other "word:" target is checked as a path, so a broken link cannot hide behind a colon.
_EXTERNAL_RE = re.compile(r"(?:https?|mailto|ftps?|tel|data|irc|news|sms|ssh|git):|//", re.I)
_TOP_LEVEL_KEY_RE = re.compile(r"""^(?:([A-Za-z0-9_-]+)|["']([^"']+)["'])\s*:""")


def _is_workflow(rel: str | Path) -> bool:
    parts = Path(rel).parts
    return ".github" in parts and "workflows" in parts


def _is_yaml_scoped(rel: str | Path) -> bool:
    rel = Path(rel)
    return rel.suffix == ".yaml" or (_is_workflow(rel) and rel.suffix == ".yml")


def _git(root: Path, *args: str) -> bytes:
    """Run git in ``root``; every failure, including a hang, is an OSError."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            check=False,
            timeout=GIT_TIMEOUT_S,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"},
        )
    except subprocess.TimeoutExpired as exc:
        raise OSError(f"git {args[0]} timed out for {root}") from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        raise OSError(f"git {args[0]} failed for {root}: {detail}")
    return proc.stdout


def tracked_files(root: Path) -> list[Path]:
    """Return repo-relative tracked paths via git, excluding submodules."""
    names = _git(root, "ls-files", "-z").decode("utf-8", "surrogateescape").split("\0")
    rels = []
    for name in names:
        if not name:
            continue
        rel = Path(name)
        if rel.parts and rel.parts[0] in SUBMODULE_ROOTS:
            continue
        rels.append(rel)
    return rels


def _read_lines(path: Path) -> str | None:
    """Return text lines, or None for binary/undecodable files."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if b"\0" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _yaml_mode() -> str:
    try:
        import yaml  # noqa: F401
    except ImportError:
        return "minimal"
    return "pyyaml"


def check_yaml(root: Path, rels: list[Path]) -> tuple[list[str], str]:
    """Return (violations, mode) for the given repo-relative paths."""
    mode = _yaml_mode()
    violations: list[str] = []
    paths = [rel for rel in rels if _is_yaml_scoped(rel)]
    if mode == "pyyaml":
        import yaml

        for rel in paths:
            text = _read_lines(root / rel)
            if text is None:
                violations.append(f"{rel}:1: unreadable-file")
                continue
            try:
                data = yaml.safe_load(text)
            except yaml.YAMLError as exc:
                violations.append(f"{rel}: yaml-parse-error: {exc}")
                continue
            if not isinstance(data, dict):
                violations.append(f"{rel}: top-level-mapping-required")
                continue
            if _is_workflow(rel):
                # PyYAML (YAML 1.1) parses an unquoted ``on`` key as True.
                keys = {"on" if key is True else str(key) for key in data}
                missing = sorted(WORKFLOW_REQUIRED_KEYS - keys)
                if missing:
                    violations.append(f"{rel}: workflow-keys-missing: {','.join(missing)}")
    else:
        for rel in paths:
            text = _read_lines(root / rel)
            if text is None:
                violations.append(f"{rel}:1: unreadable-file")
                continue
            for lineno, line in enumerate(text.splitlines(), 1):
                indent = line[: len(line) - len(line.lstrip(" \t"))]
                if "\t" in indent:
                    violations.append(f"{rel}:{lineno}: tab-indentation")
            if _is_workflow(rel):
                keys = set()
                for line in text.splitlines():
                    match = _TOP_LEVEL_KEY_RE.match(line)
                    if match:
                        keys.add(match.group(1) or match.group(2))
                missing = sorted(WORKFLOW_REQUIRED_KEYS - keys)
                if missing:
                    violations.append(f"{rel}: workflow-keys-missing: {','.join(missing)}")
    return violations, mode


def _is_placeholder(value: str) -> bool:
    cleaned = value.strip().strip("\"'`,;)}]")
    if not cleaned:
        return True
    if cleaned.startswith(("$", "<", "*")):
        return True
    lowered = cleaned.lower()
    if lowered in _PLACEHOLDER_WORDS:
        return True
    if set(lowered) <= {"x", "*", ".", "-", "_"}:
        return True
    return any(marker in lowered for marker in _PLACEHOLDER_MARKERS)


def check_secrets(root: Path, rels: list[Path]) -> list[str]:
    """Return violations naming file:line and pattern name only."""
    violations: list[str] = []
    for rel in rels:
        try:
            data = (root / rel).read_bytes()
        except (FileNotFoundError, IsADirectoryError):
            continue  # deleted in the work tree, or a gitlink
        # UTF-16 (PowerShell's redirect default) read as UTF-8 interleaves NULs
        # and would hide every token.
        utf16 = data.startswith((b"\xff\xfe", b"\xfe\xff"))
        text = data.decode("utf-16" if utf16 else "utf-8", errors="replace")
        hits: set[tuple[int, str]] = set()
        for name, pattern in _SECRET_PATTERNS:
            for match in pattern.finditer(text):
                hits.add((text.count("\n", 0, match.start()) + 1, name))
        for lineno, line in enumerate(text.split("\n"), 1):
            found = _PASSWORD_RE.search(line)
            if found and not _is_placeholder(found.group(1)):
                hits.add((lineno, "password-assignment"))
        violations.extend(f"{rel}:{lineno}: {name}" for lineno, name in sorted(hits))
    return violations


def _unquote_line(line: str, limit: int) -> tuple[int, str]:
    """Strip up to ``limit`` blockquote markers; return (count, rest)."""
    depth = pos = 0
    while depth < limit and (match := _QUOTE_RE.match(line, pos)):
        pos = match.end()
        depth += 1
    return depth, line[pos:]


def _blank_fences(text: str) -> str:
    """Empty every fenced code block line, keeping line numbers.

    A fence inside a blockquote ends with the quote. A fence opened on a list
    marker line, or indented 4+ columns (nested in a list, or literal backticks
    in an indented code block), also ends at the first non-blank line indented
    less than it.
    """
    out: list[str] = []
    fence = ""
    deep = 0
    quoted = 0
    for line in text.split("\n"):
        # Inside a fence, markers beyond its own quote depth are code.
        depth, body = _unquote_line(line, quoted if fence else len(line))
        # The quote ended, or a list marker started a new list: the fence is over.
        if fence and (depth < quoted or line[: len(line) - len(body)].replace(">", "").strip()):
            fence = ""
            depth, body = _unquote_line(line, len(line))
        match = _FENCE_RE.match(body)
        if fence:
            if (
                match
                and match.group(1)[0] == fence[0]
                and len(match.group(1)) >= len(fence)
                and body.strip() == match.group(1)
            ):
                fence = ""
                out.append("")
                continue
            if not body.strip() or _indent(body) >= deep:
                out.append("")
                continue
            fence = ""
            # Outside the fence again: this line may open a quoted one.
            depth, body = _unquote_line(line, len(line))
            match = _FENCE_RE.match(body)
        if match and not (match.group(1)[0] == "`" and "`" in body[match.end() :]):
            fence = match.group(1)
            column = len(body[: match.start(1)].expandtabs(4))
            listed = body[: match.start(1)].strip() != ""
            deep = column if listed or column >= 4 else 0
            quoted = depth
            out.append("")
        else:
            out.append(line)
    return "\n".join(out)


def _indent(line: str) -> int:
    """Columns of leading whitespace, tabs stopping every 4."""
    expanded = line.expandtabs(4)
    return len(expanded) - len(expanded.lstrip(" "))


def _link_violation(root: Path, rel: Path, raw: str) -> tuple[str, str] | None:
    """Return (kind, target) when one link destination is unacceptable."""
    raw = raw.strip()
    if raw.startswith("<") and ">" in raw:
        # An angle-bracket destination is whole, spaces included.
        target = raw[1 : raw.index(">")].strip()
    else:
        target = next(iter(raw.split()), "")
    if not target or _EXTERNAL_RE.match(target):
        return None
    if target.startswith("#"):
        return None
    if target.startswith("/"):
        return "absolute-link", target
    stripped = target.split("#", 1)[0]
    if not stripped:
        return None
    resolved = (root / rel).parent.joinpath(unquote(stripped)).resolve()
    if not resolved.is_relative_to(root):
        return "outside-repo-link", target
    if not resolved.exists():
        return "broken-link", target
    return None


def check_links(root: str | Path, rels: list[Path]) -> list[str]:
    """Return violations for unresolvable repo-relative markdown links."""
    root = Path(root).resolve()
    violations: list[str] = []
    for rel in rels:
        rel = Path(rel)
        if rel.suffix != ".md":
            continue
        text = _read_lines(root / rel)
        if text is None:
            continue
        text = _blank_fences(text)
        matches = sorted(
            [*_LINK_RE.finditer(text), *_REF_DEF_RE.finditer(text)],
            key=lambda match: match.start(),
        )
        for match in matches:
            found = _link_violation(root, rel, match.group(1))
            if found:
                lineno = text.count("\n", 0, match.start()) + 1
                violations.append(f"{rel}:{lineno}: {found[0]}: {found[1]}")
    return violations


def _write(root: Path, rel: str, content: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return Path(rel)


def self_test() -> int:
    failures: list[str] = []

    def drill(name: str, passed: bool) -> None:
        print(f"{'PASS' if passed else 'FAIL'} {name}")
        if not passed:
            failures.append(name)

    with tempfile.TemporaryDirectory(prefix="quality-gate-") as tmp:
        root = Path(tmp)
        clean_workflow = _write(
            root,
            ".github/workflows/ok.yml",
            "name: CI\non:\n  pull_request:\njobs:\n  foundation:\n    runs-on: ubuntu-latest\n",
        )
        tab_workflow = _write(
            root,
            ".github/workflows/tab.yml",
            "name: CI\non:\n\tpull_request:\njobs:\n  foundation:\n    runs-on: ubuntu-latest\n",
        )
        missing_workflow = _write(
            root,
            ".github/workflows/missing.yml",
            "name: CI\non:\n  pull_request:\n",
        )
        yaml_violations, mode = check_yaml(root, [clean_workflow])
        drill(f"yaml clean passes (mode: {mode})", not yaml_violations)
        tab_violations, _ = check_yaml(root, [tab_workflow])
        drill(
            "yaml tab indentation caught",
            any("tab-indentation" in v or "yaml-parse-error" in v for v in tab_violations),
        )
        missing_violations, _ = check_yaml(root, [missing_workflow])
        drill(
            "yaml missing workflow key caught",
            any("workflow-keys-missing" in v for v in missing_violations),
        )

        clean_secrets = _write(
            root,
            "docs/clean.md",
            "Nothing sensitive here.\npass" + 'word = "***"\n',
        )
        gh_seed = "gh" + "p_" + "A" * 36
        sk_seed = "sk" + "-" + "B" * 32
        aws_seed = "AK" + "IA" + "C" * 16
        slack_seed = "xox" + "b-" + "D" * 12
        key_seed = "-----BEGIN " + "RSA PRIVATE KEY-----"
        pw_seed = "hunter" + "2-real"
        seeded_secrets = _write(
            root,
            "docs/seeded.md",
            "\n".join(
                [
                    f"token one {gh_seed}",
                    f"token two {sk_seed}",
                    f"token three {aws_seed}",
                    f"token four {slack_seed}",
                    key_seed,
                    "pass" + f"word = {pw_seed}",
                ]
            )
            + "\n",
        )
        drill("secrets clean passes", not check_secrets(root, [clean_secrets]))
        secret_violations = check_secrets(root, [seeded_secrets])
        joined = "\n".join(secret_violations)
        drill(
            "secrets seeded violations caught",
            len(secret_violations) >= 6,
        )
        drill(
            "secrets output never prints secret values",
            all(seed not in joined for seed in (gh_seed, sk_seed, aws_seed, slack_seed, pw_seed)),
        )
        tests_seeded = _write(
            root,
            "tests/seeded.md",
            "\n".join(
                [
                    f"token {gh_seed}",
                    "pass" + f"word = {pw_seed}",
                ]
            )
            + "\n",
        )
        tests_violations = check_secrets(root, [tests_seeded])
        tests_joined = "\n".join(tests_violations)
        drill(
            "secrets tests-scoped seeded violations caught",
            len(tests_violations) >= 2 and all("tests/seeded.md" in v for v in tests_violations),
        )
        drill(
            "secrets tests-scoped output never prints secret values",
            all(seed not in tests_joined for seed in (gh_seed, pw_seed)),
        )

        _write(root, "docs/target.md", "# Target\n")
        clean_links = _write(
            root,
            "docs/clean-links.md",
            "[target](target.md) [frag](#local) [web](https://example.com/x)\n"
            "[anchored](target.md#section) [mail](mailto:a@example.com)\n",
        )
        broken_links = _write(
            root,
            "docs/broken-links.md",
            "[missing](nope.md) [absolute](/etc/passwd)\n",
        )
        drill("links clean passes", not check_links(root, [clean_links]))
        link_violations = check_links(root, [broken_links])
        drill(
            "links broken and absolute caught",
            any("broken-link" in v for v in link_violations) and any("absolute-link" in v for v in link_violations),
        )

    if failures:
        print(f"self-test FAILED: {len(failures)} drill(s) failed")
        return 1
    print("self-test OK: all drills passed")
    return 0


def _repo_root(requested: str) -> Path:
    candidate = Path(requested).resolve()
    out = _git(candidate, "rev-parse", "--show-toplevel")
    return Path(out.decode("utf-8", "surrogateescape").strip())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        nargs="?",
        choices=("yaml", "secrets", "links"),
        help="check to run (omit only with --self-test)",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run seeded drills in temp dirs and exit",
    )
    parser.add_argument(
        "--root",
        default=".",
        help="repository root or any directory inside it (default: .)",
    )
    args = parser.parse_args(argv)
    if args.self_test and args.command:
        parser.error("--self-test takes no subcommand")
    if not args.self_test and not args.command:
        parser.error("a subcommand (yaml|secrets|links) or --self-test is required")
    if args.self_test:
        return self_test()
    try:
        root = _repo_root(args.root)
        rels = tracked_files(root)
    except (OSError, FileNotFoundError) as exc:
        print(f"quality_gate: {exc}", file=sys.stderr)
        return 2
    try:
        if args.command == "yaml":
            violations, mode = check_yaml(root, rels)
            scope = "pyyaml" if mode == "pyyaml" else "minimal"
            print(f"yaml mode: {scope}")
        elif args.command == "secrets":
            violations = check_secrets(root, rels)
        else:
            violations = check_links(root, rels)
    except OSError as exc:
        print(f"quality_gate: {exc}", file=sys.stderr)
        return 2
    for violation in violations:
        print(violation)
    if violations:
        print(f"quality_gate {args.command}: {len(violations)} violation(s)")
        return 1
    print(f"quality_gate {args.command}: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
