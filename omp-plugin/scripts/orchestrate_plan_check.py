#!/usr/bin/env python3
"""Read-only adapter-contract check for an orchestrate tree (v6).

Mirrors the orchestrate skill's adapter layer
(``plugins/orchestrate/skills/orchestrate/scripts/adapters``) as a
host-independent, stdlib-only script. Each immediate subdirectory of
the adapters directory is one adapter. An adapter *advertises* its
process contract in one of two ways, checked structurally:

1. an explicit ``contract.json`` in the adapter directory shaped
   ``{"stdin": str, "stdout": str, "exit_codes": [int, ...]}`` with
   non-empty strings and a non-empty list of unique integers in
   0..255 (duplicates are de-duplicated and sorted in the output), or
2. its source files (``.ts``/``.tsx``/``.js``/``.mjs``/``.cjs``/
   ``.py``/``.sh``, excluding test/support directories), which
   advertise stdin/stdout by referencing them (``process.stdin``,
   ``--stdin``, ``stdin``; ``process.stdout``, ``console.log``,
   ``stdout``) and exit codes via literal ``process.exit(N)`` /
   ``sys.exit(N)`` / ``process.exitCode = N`` calls.

The adapters directory is located under the root in this order:
the root itself when named ``adapters``, ``adapters/``,
``scripts/adapters/``, then
``skills/orchestrate/scripts/adapters/``.

Output: ``{"adapters": [{"name": ..., "contract": {"stdin": ...,
"stdout": ..., "exit_codes": [...]}}], "findings": [{"id", "path",
"detail"}]}`` with adapters sorted by name and findings sorted by
id/path/detail. Undisclosed stdin/stdout are null and undisclosed
exit codes are an empty list. An in-process adapter interface with
no stdin/stdout/exit advertisement (the shipped Slack adapter)
therefore reports missing-contract findings rather than a pass.

Exit codes
----------
0 -- every adapter advertises the full contract (or passing
--self-test).
1 -- findings listed (missing/malformed contract, no adapters, or a
failing --self-test).
2 -- usage error (argparse, missing --root, nonexistent root).
Errors go to stderr as JSON.

Read-only: the script writes nothing outside --self-test temp dirs.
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

CODES = (
    "malformed_contract",
    "missing_adapters_dir",
    "missing_contract_exit_codes",
    "missing_contract_stdin",
    "missing_contract_stdout",
    "no_adapters",
)
_SOURCE_SUFFIXES = frozenset({".cjs", ".js", ".mjs", ".py", ".sh", ".ts", ".tsx"})
_EXCLUDED_DIRS = frozenset({"__tests__", "node_modules", "support", "test", "tests"})
_STDIN_RE = re.compile(r"process\.stdin|--stdin\b|\bstdin\b")
_STDOUT_RE = re.compile(r"process\.stdout|console\.log\b|\bstdout\b")
_EXIT_RE = re.compile(
    r"(?:process\.exit|sys\.exit)\s*\(\s*(\d+)\s*\)"
    r"|process\.exitCode\s*=\s*(\d+)"
)


def _finding(code: str, path: str, detail: str) -> dict[str, str]:
    return {"detail": detail, "id": code, "path": path}


def _rel(root: Path, path: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _find_adapters_dir(root: Path) -> Path | None:
    candidates = []
    if root.name == "adapters":
        candidates.append(root)
    candidates.append(root / "adapters")
    candidates.append(root / "scripts" / "adapters")
    candidates.append(root / "skills" / "orchestrate" / "scripts" / "adapters")
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return None


def _malformed(root: Path, contract_path: Path, detail: str) -> tuple[dict[str, Any], list[dict[str, str]]]:
    contract: dict[str, Any] = {"exit_codes": [], "stdin": None, "stdout": None}
    finding = _finding(
        "malformed_contract",
        _rel(root, contract_path),
        f"malformed contract.json: {detail}",
    )
    return contract, [finding]


def _contract_from_manifest(root: Path, contract_path: Path) -> tuple[dict[str, Any], list[dict[str, str]]]:
    try:
        data = json.loads(contract_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return _malformed(root, contract_path, str(exc))
    if not isinstance(data, dict):
        return _malformed(root, contract_path, "top level must be a JSON object")
    stdin = data.get("stdin")
    stdout = data.get("stdout")
    codes: Any = data.get("exit_codes")
    problems = []
    if not (isinstance(stdin, str) and stdin.strip()):
        problems.append("stdin must be a non-empty string")
    if not (isinstance(stdout, str) and stdout.strip()):
        problems.append("stdout must be a non-empty string")
    codes_ok = (
        isinstance(codes, list)
        and len(codes) > 0
        and all(isinstance(code, int) and not isinstance(code, bool) and code >= 0 and 255 >= code for code in codes)
    )
    if not codes_ok:
        problems.append("exit_codes must be a non-empty array of integers in 0..255")
    contract = {
        "exit_codes": sorted(set(codes)) if codes_ok else [],
        "stdin": stdin.strip() if isinstance(stdin, str) and stdin.strip() else None,
        "stdout": stdout.strip() if isinstance(stdout, str) and stdout.strip() else None,
    }
    if problems:
        return contract, [
            _finding(
                "malformed_contract",
                _rel(root, contract_path),
                "malformed contract.json: " + "; ".join(problems),
            )
        ]
    return contract, []


def _adapter_source_texts(adapter_dir: Path) -> list[str]:
    texts = []
    for path in sorted(adapter_dir.rglob("*"), key=lambda p: p.as_posix()):
        if not path.is_file() or path.suffix.lower() not in _SOURCE_SUFFIXES:
            continue
        if path.name == "contract.json":
            continue
        try:
            parts = path.relative_to(adapter_dir).parts[:-1]
        except ValueError:
            continue
        if any(part.lower() in _EXCLUDED_DIRS for part in parts):
            continue
        try:
            texts.append(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
    return texts


def _contract_from_sources(root: Path, adapter_dir: Path) -> tuple[dict[str, Any], list[dict[str, str]]]:
    texts = _adapter_source_texts(adapter_dir)
    stdin_seen = any(_STDIN_RE.search(text) for text in texts)
    stdout_seen = any(_STDOUT_RE.search(text) for text in texts)
    codes = sorted({int(first or second) for text in texts for first, second in _EXIT_RE.findall(text)})
    codes = [code for code in codes if code >= 0 and 255 >= code]
    contract = {
        "exit_codes": codes,
        "stdin": "advertised" if stdin_seen else None,
        "stdout": "advertised" if stdout_seen else None,
    }
    base_path = _rel(root, adapter_dir)
    findings = []
    if not stdin_seen:
        findings.append(
            _finding(
                "missing_contract_stdin",
                base_path,
                f"adapter '{adapter_dir.name}' does not advertise a stdin contract",
            )
        )
    if not stdout_seen:
        findings.append(
            _finding(
                "missing_contract_stdout",
                base_path,
                f"adapter '{adapter_dir.name}' does not advertise a stdout contract",
            )
        )
    if not codes:
        findings.append(
            _finding(
                "missing_contract_exit_codes",
                base_path,
                f"adapter '{adapter_dir.name}' does not advertise exit codes",
            )
        )
    return contract, findings


def _advertised_contract(root: Path, adapter_dir: Path) -> tuple[dict[str, Any], list[dict[str, str]]]:
    contract_path = adapter_dir / "contract.json"
    if contract_path.is_file():
        return _contract_from_manifest(root, contract_path)
    return _contract_from_sources(root, adapter_dir)


def check_orchestrate_tree(root: Path | str) -> dict[str, Any]:
    """Return the adapter-contract payload for one orchestrate root."""
    root = Path(root)
    adapters_dir = _find_adapters_dir(root)
    if adapters_dir is None:
        return {
            "adapters": [],
            "findings": [
                _finding(
                    "missing_adapters_dir",
                    ".",
                    f"no adapters directory found under '{root.name}'",
                )
            ],
        }
    try:
        children = sorted(adapters_dir.iterdir(), key=lambda p: p.name)
    except OSError:
        return {
            "adapters": [],
            "findings": [
                _finding(
                    "missing_adapters_dir",
                    _rel(root, adapters_dir),
                    "adapters directory is unreadable",
                )
            ],
        }
    adapter_dirs = [
        child
        for child in children
        if child.is_dir() and child.name.lower() not in _EXCLUDED_DIRS and not child.name.startswith(".")
    ]
    if not adapter_dirs:
        return {
            "adapters": [],
            "findings": [
                _finding(
                    "no_adapters",
                    _rel(root, adapters_dir),
                    "adapters directory contains no adapter subdirectories",
                )
            ],
        }
    adapters: list[dict[str, Any]] = []
    findings: list[dict[str, str]] = []
    for adapter_dir in adapter_dirs:
        contract, adapter_findings = _advertised_contract(root, adapter_dir)
        adapters.append({"contract": contract, "name": adapter_dir.name})
        findings.extend(adapter_findings)
    adapters.sort(key=lambda row: row["name"])
    findings.sort(key=lambda row: (row["id"], row["path"], row["detail"]))
    return {"adapters": adapters, "findings": findings}


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


_ADAPTERS_REL = "skills/orchestrate/scripts/adapters"
_BETA_SOURCE = (
    "const input = await Bun.stdin.text();\n"
    "process.stdout.write(input);\n"
    "process.exit(0);\n"
    "process.exit(1);\n"
    "process.exit(2);\n"
)


def _fixture(tmp: Path, name: str, clean: bool = True) -> Path:
    root = tmp / name
    base = f"{_ADAPTERS_REL}/alpha"
    manifest = {
        "stdin": "json-lines on stdin",
        "stdout": "json-lines on stdout",
        "exit_codes": [2, 0, 1],
    }
    _write(root, f"{base}/contract.json", json.dumps(manifest))
    _write(root, f"{base}/index.ts", "export const alpha = true;\n")
    _write(root, f"{_ADAPTERS_REL}/beta/index.ts", _BETA_SOURCE)
    if not clean:
        _write(root, f"{_ADAPTERS_REL}/gamma/index.ts", 'console.log("hi");\n')
        _write(root, f"{_ADAPTERS_REL}/delta/contract.json", "{not json")
        _write(
            root,
            f"{_ADAPTERS_REL}/epsilon/contract.json",
            json.dumps({"stdin": "", "stdout": "ok", "exit_codes": []}),
        )
    return root


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: object, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as tmp_s:
        tmp = Path(tmp_s)
        clean = _fixture(tmp, "clean")
        result = check_orchestrate_tree(clean)
        expect(result["findings"] == [], "clean: no findings")
        expect([row["name"] for row in result["adapters"]] == ["alpha", "beta"], "clean: adapter names")
        by_name = {row["name"]: row["contract"] for row in result["adapters"]}
        expect(
            by_name.get("alpha")
            == {
                "exit_codes": [0, 1, 2],
                "stdin": "json-lines on stdin",
                "stdout": "json-lines on stdout",
            },
            "clean: alpha manifest contract sorted",
        )
        expect(
            by_name.get("beta")
            == {
                "exit_codes": [0, 1, 2],
                "stdin": "advertised",
                "stdout": "advertised",
            },
            "clean: beta source contract",
        )
        expect(check_orchestrate_tree(clean) == result, "clean: deterministic on re-run")
        adapters_dir = clean / _ADAPTERS_REL
        expect(check_orchestrate_tree(adapters_dir)["findings"] == [], "clean: adapters dir itself accepted as root")
        scripts_dir = clean / "skills" / "orchestrate" / "scripts"
        expect(check_orchestrate_tree(scripts_dir)["findings"] == [], "clean: scripts dir accepted as root")

        dirty = _fixture(tmp, "dirty", clean=False)
        dirty_result = check_orchestrate_tree(dirty)
        by_path: dict[str, set[str]] = {}
        for finding in dirty_result["findings"]:
            by_path.setdefault(finding["path"], set()).add(finding["id"])
        suffix_ids: dict[str, set[str]] = {}
        for path, ids in by_path.items():
            parts = path.split("/")
            key = parts[-2] if parts[-1] == "contract.json" else parts[-1]
            suffix_ids[key] = ids
        expect(
            suffix_ids.get("gamma")
            == {
                "missing_contract_exit_codes",
                "missing_contract_stdin",
            },
            "dirty: gamma missing stdin and exit codes",
        )
        expect(suffix_ids.get("delta") == {"malformed_contract"}, "dirty: delta malformed JSON")
        expect(suffix_ids.get("epsilon") == {"malformed_contract"}, "dirty: epsilon malformed fields")
        malformed_paths = {
            finding["path"] for finding in dirty_result["findings"] if finding["id"] == "malformed_contract"
        }
        expect(
            any(
                "malformed contract.json" in finding["detail"]
                for finding in dirty_result["findings"]
                if finding["path"] in malformed_paths
            ),
            "dirty: malformed detail named",
        )
        dirty_by_name = {row["name"]: row["contract"] for row in dirty_result["adapters"]}
        expect(
            dirty_by_name.get("gamma")
            == {
                "exit_codes": [],
                "stdin": None,
                "stdout": "advertised",
            },
            "dirty: gamma partial contract",
        )

        empty = tmp / "empty"
        empty.mkdir()
        expect(
            check_orchestrate_tree(empty)["findings"][0]["id"] == "missing_adapters_dir", "empty: missing adapters dir"
        )

        def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True, check=False)

        ok = run_cli("--root", str(clean))
        expect(ok.returncode == 0, "cli-clean: exits 0")
        try:
            payload = json.loads(ok.stdout)
            expect(len(payload["adapters"]) == 2 and payload["findings"] == [], "cli-clean: JSON shape")
        except (ValueError, KeyError, TypeError):
            expect(False, "cli-clean: JSON shape")
        expect(run_cli("--root", str(dirty)).returncode == 1, "cli-dirty: exits 1")
        expect(run_cli("--root", str(empty)).returncode == 1, "cli-empty: exits 1")
        expect(run_cli("--root", str(tmp / "nope")).returncode == 2, "cli-missing-root: exits 2")
        expect(run_cli().returncode == 2, "cli-no-root: exits 2")
    return 1 if failures else 0


def _usage_error(message: str) -> int:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Read-only check that every orchestrate adapter "
        "advertises its stdin/stdout/exit-code contract; prints "
        "sorted JSON to stdout.",
        epilog="Exit codes: 0 = every adapter advertises the full "
        "contract, 1 = missing/malformed-contract findings, "
        "2 = usage error. --self-test exits 0 on pass, 1 on failure.",
    )
    parser.add_argument(
        "--root",
        default=None,
        help="orchestrate root holding the adapter tree "
        "(required); the adapters directory itself, a "
        "scripts directory, the skill directory, or the "
        "plugin root are all accepted",
    )
    parser.add_argument("--self-test", action="store_true", help="run the built-in tempfile-fixture self-test")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if not args.root:
        parser.error("--root is required")
    root = Path(args.root)
    if not root.is_dir():
        return _usage_error(f"root '{root.as_posix()}' does not exist or is not a directory")
    result = check_orchestrate_tree(root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
