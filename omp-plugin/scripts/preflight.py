#!/usr/bin/env python3
"""Fail-closed read-only preflight gate for /gsd-poteto runs (v19, stdlib only).

A run must stop before any mutation (state file, branch, issue, PR) when the
workspace is not ready. Every check here is read-only: no file is written, no
network call is made, and the only subprocess is a read-only `git status` when
`--require-clean` is requested.

Checks (each recorded as {"id", "ok", "detail", "remedy"}):
- roadmap: ``.planning/ROADMAP.md`` exists, is non-empty and parses to at
  least one phase (``### Phase N`` heading or ``- [x] Phase N`` checklist).
- state: ``.planning/STATE.md`` exists, is non-empty and starts with a heading.
- registry: ``omp-plugin/registry/skill-chains.json`` passes
  ``skill_chains.check(root)`` (strict schema, resolvable skills and
  workbooks, precedence, cycles) and ``omp-plugin/registry/tools.json`` loads
  with a non-empty tools list.
- credentials: every name passed with ``--require-env NAME`` is present in the
  environment with a non-empty value. Names only: values are never printed.
- pr_path: the GitHub CLI resolves (``shutil.which("gh")``, or ``--gh-bin
  PATH``, or ``--skip-gh`` records the check as skipped-ok).
- worktree: with ``--require-clean``, ``git status --porcelain`` must be
  empty; without it the check is recorded ok as "not required".

Exit codes::

    0 EXIT_OK        all checks passed
    1 EXIT_FINDINGS  at least one check failed (findings name the remedy)
    2 EXIT_USAGE     bad arguments or unreadable root

CLI::

    preflight.py check [--root R] [--require-env NAME ...] [--require-clean]
                       [--gh-bin PATH] [--skip-gh]
    preflight.py --self-test
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import ModuleType
from typing import Any, Callable, Iterable, Mapping

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2
ROADMAP_REL = (".planning", "ROADMAP.md")
STATE_REL = (".planning", "STATE.md")
TOOLS_REL = ("omp-plugin", "registry", "tools.json")
ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
ROADMAP_PHASE_RE = re.compile(
    r"^\s*(?:#{2,4}\s*Phase\s+(\d+)\b|-\s*\[[ xX]\]\s*Phase\s+(\d+)\b)",
    re.MULTILINE)
MAX_DETAIL = 240
GIT_TIMEOUT_SECONDS = 15

_SKILL_CHAINS: ModuleType | None = None


class PreflightError(Exception):
    """Bad usage or unreadable root (CLI exit 2)."""


def _skill_chains() -> ModuleType:
    global _SKILL_CHAINS
    if _SKILL_CHAINS is None:
        path = Path(__file__).resolve().parent / "skill_chains.py"
        spec = importlib.util.spec_from_file_location("preflight_skill_chains", path)
        if spec is None or spec.loader is None:
            raise PreflightError(f"cannot load skill_chains.py at {path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        _SKILL_CHAINS = module
    return _SKILL_CHAINS


def _truncate(text: object, limit: int = MAX_DETAIL) -> str:
    clean = " ".join(str(text).split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 3] + "..."


def _check(check_id: str, ok: bool, detail: object, remedy: object = None) -> dict[str, Any]:
    entry = {"id": check_id, "ok": bool(ok), "detail": _truncate(detail)}
    if remedy:
        entry["remedy"] = _truncate(remedy)
    return entry


def parse_roadmap_phases(text: str) -> list[int]:
    """Return sorted distinct phase numbers named in the roadmap text."""
    phases: set[int] = set()
    for match in ROADMAP_PHASE_RE.finditer(text):
        raw = match.group(1) or match.group(2)
        phases.add(int(raw))
    return sorted(phases)


def _check_roadmap(root: Path) -> dict[str, Any]:
    path = root.joinpath(*ROADMAP_REL)
    if not path.is_file():
        return _check("roadmap", False, f"{'/'.join(ROADMAP_REL)} is missing",
                      "create the roadmap with at least one phase entry")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return _check("roadmap", False, f"unreadable: {exc}",
                      "make ROADMAP.md readable")
    if not text.strip():
        return _check("roadmap", False, "ROADMAP.md is empty",
                      "restore the roadmap contents")
    phases = parse_roadmap_phases(text)
    if not phases:
        return _check("roadmap", False,
                      "no phase entries found (expected '### Phase N' or '- [x] Phase N')",
                      "add a phase heading or checklist line")
    return _check("roadmap", True, f"{len(phases)} phases parsed")


def _check_state(root: Path) -> dict[str, Any]:
    path = root.joinpath(*STATE_REL)
    if not path.is_file():
        return _check("state", False, f"{'/'.join(STATE_REL)} is missing",
                      "create STATE.md with a leading heading")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return _check("state", False, f"unreadable: {exc}",
                      "make STATE.md readable")
    if not text.strip():
        return _check("state", False, "STATE.md is empty",
                      "restore the state contents")
    if not text.lstrip().startswith("#"):
        return _check("state", False, "STATE.md has no leading heading",
                      "start STATE.md with a '# STATE' heading")
    return _check("state", True, f"{len(text)} bytes with leading heading")


def _check_registry(root: Path) -> dict[str, Any]:
    tools_path = root.joinpath(*TOOLS_REL)
    try:
        data = json.loads(tools_path.read_text(encoding="utf-8"))
    except OSError as exc:
        return _check("registry", False, f"tools.json unreadable: {exc}",
                      "restore omp-plugin/registry/tools.json")
    except ValueError as exc:
        return _check("registry", False, f"tools.json is not valid JSON: {exc}",
                      "fix omp-plugin/registry/tools.json")
    if not isinstance(data, dict) or not isinstance(data.get("tools"), list) \
            or not data["tools"]:
        return _check("registry", False, "tools.json has no non-empty tools list",
                      "fix omp-plugin/registry/tools.json")
    try:
        findings = _skill_chains().check(root)
    except PreflightError as exc:
        return _check("registry", False, str(exc),
                      "restore omp-plugin/scripts/skill_chains.py")
    except Exception as exc:
        return _check("registry", False, f"skill-chains check failed: {exc}",
                      "fix omp-plugin/registry/skill-chains.json")
    if findings:
        return _check("registry", False,
                      f"{len(findings)} manifest finding(s): {findings[0]}",
                      "run skill_chains.py check --repo . and fix the findings")
    return _check("registry", True,
                  f"{len(data['tools'])} tools; skill-chains manifest valid")


def validate_env_names(require_env: Iterable[str] | None) -> list[str]:
    names = list(require_env or ())
    for name in names:
        if not isinstance(name, str) or not ENV_NAME_RE.match(name):
            raise PreflightError(f"invalid environment variable name {name!r}")
    return names


def _check_credentials(names: list[str], env: Mapping[str, str] | None) -> dict[str, Any]:
    if not names:
        return _check("credentials", True, "no required environment variables")
    missing = sorted({name for name in names
                      if not str((env or {}).get(name) or "").strip()})
    if missing:
        return _check("credentials", False,
                      "missing environment variable(s): " + ", ".join(missing),
                      "export the listed variable names before the run")
    return _check("credentials", True,
                  f"{len(set(names))} required environment variable(s) present "
                  "(values not shown)")


def _check_pr_path(gh_bin: str | Path | None, skip_gh: bool) -> dict[str, Any]:
    if skip_gh:
        return _check("pr_path", True, "skipped (--skip-gh)")
    if gh_bin is not None:
        path = Path(gh_bin)
        if path.is_file() and os.access(str(path), os.X_OK):
            return _check("pr_path", True, f"gh resolves to {gh_bin}")
        return _check("pr_path", False, f"GitHub CLI not executable at {gh_bin}",
                      "install the gh CLI or pass --skip-gh")
    found = shutil.which("gh")
    if not found:
        return _check("pr_path", False, "GitHub CLI (gh) is not on PATH",
                      "install the gh CLI or pass --skip-gh")
    return _check("pr_path", True, f"gh resolves to {found}")


def _git_status(root: Path) -> tuple[str | None, str | None]:
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no"],
            capture_output=True, text=True, timeout=GIT_TIMEOUT_SECONDS, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, f"git unavailable: {exc}"
    if proc.returncode != 0:
        return None, f"git status failed (rc {proc.returncode}): {proc.stderr}"
    return proc.stdout, None


def _check_worktree(root: Path, require_clean: bool,
                    git_runner: Callable[[Path], tuple[str | None, str | None]] | None
                    ) -> dict[str, Any]:
    if not require_clean:
        return _check("worktree", True, "not required (--require-clean not set)")
    if git_runner is None:
        stdout, error = _git_status(root)
    else:
        stdout, error = git_runner(root)
    if error is not None:
        return _check("worktree", False, error,
                      "run inside a git worktree with git on PATH, or omit --require-clean")
    dirty = [line for line in str(stdout or "").splitlines() if line.strip()]
    if dirty:
        sample = ", ".join(dirty[:5])
        if len(dirty) > 5:
            sample += f" (+{len(dirty) - 5} more)"
        return _check("worktree", False,
                      f"{len(dirty)} tracked change(s): {sample}",
                      "commit or stash changes before the run")
    return _check("worktree", True, "clean")


def check_root(root: str | Path, *, require_env: Iterable[str] | None = (),
               require_clean: bool=False, gh_bin: str | Path | None = None,
               skip_gh: bool=False,
               git_runner: Callable[[Path], tuple[str | None, str | None]] | None = None,
               env: Mapping[str, str] | None = None) -> tuple[int, dict[str, Any]]:
    """Run every read-only preflight check; returns (exit_code, payload)."""
    root = Path(root)
    if not root.is_dir():
        raise PreflightError(f"root is not a directory: {root}")
    names = validate_env_names(require_env)
    checks = [
        _check_roadmap(root),
        _check_state(root),
        _check_registry(root),
        _check_credentials(names, os.environ if env is None else env),
        _check_pr_path(gh_bin, skip_gh),
        _check_worktree(root, require_clean, git_runner),
    ]
    findings = []
    for entry in checks:
        if entry["ok"]:
            continue
        text = f"{entry['id']}: {entry['detail']}"
        if entry.get("remedy"):
            text += f" (remedy: {entry['remedy']})"
        findings.append(text)
    ok = not findings
    payload = {"ok": ok, "root": str(root), "checks": checks, "findings": findings}
    return (EXIT_OK if ok else EXIT_FINDINGS), payload


def _print(payload: object) -> None:
    print(json.dumps(payload, sort_keys=True, indent=2))


def _write_fixture(root: Path) -> None:
    """Minimal valid workspace: roadmap, state, registry, skill, skill-chain."""
    reg = root / "omp-plugin" / "registry"
    reg.mkdir(parents=True, exist_ok=True)
    (reg / "tools.json").write_text(
        json.dumps({"registry_version": 1, "tools": [{"name": "alpha"}]}),
        encoding="utf-8")
    (reg / "superpowers.json").write_text(json.dumps({
        "schema_version": 1, "enabled": True, "pack": "superpowers",
        "precedence": ["p"], "excluded": {},
        "skills": {"tdd": {"audience": "worker", "iron_law": "LAW",
                           "directives": ["d1"]}},
        "always": [], "attach": {},
        "flow": [{"step": "s", "tool": "alpha", "skills": ["tdd"]}],
    }), encoding="utf-8")
    skill_dir = root / "superpowers" / "skills" / "tdd"
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: tdd\ndescription: Use when tdd\n---\nLAW\n", encoding="utf-8")
    playbooks = root / "plugins" / "pstack" / "skills" / "poteto-mode" / "playbooks"
    playbooks.mkdir(parents=True, exist_ok=True)
    (playbooks / "demo.md").write_text("# Demo workbook\n\n1. step\n", encoding="utf-8")
    manifest = {
        "schema_version": 1, "max_depth": 2,
        "entries": [{
            "id": "alpha", "subcommand": "alpha", "invocation_point": "post-plan",
            "purpose": "demo entry", "precedence": 10,
            "skills": ["superpowers:tdd"],
            "workbook": "plugins/pstack/skills/poteto-mode/playbooks/demo.md",
            "expected_output": ["name", "iron_law"], "failure_policy": "fail_run",
            "verification_participating": False, "requires": [], "chain": [],
        }],
    }
    (reg / "skill-chains.json").write_text(json.dumps(manifest), encoding="utf-8")
    planning = root / ".planning"
    planning.mkdir(parents=True, exist_ok=True)
    (planning / "ROADMAP.md").write_text(
        "## Milestone v19\n\n- [x] Phase 79: preflight gate\n", encoding="utf-8")
    (planning / "STATE.md").write_text("# STATE - preflight\n", encoding="utf-8")


def _self_test() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_fixture(root)
        code, payload = check_root(root, skip_gh=True)
        if code != EXIT_OK or not payload["ok"]:
            return 1
        (root / ".planning" / "ROADMAP.md").write_text("# no phases here\n",
                                                       encoding="utf-8")
        code, payload = check_root(root, skip_gh=True)
        if code != EXIT_FINDINGS or payload["ok"]:
            return 1
        if not any(f.startswith("roadmap:") for f in payload["findings"]):
            return 1
        code, payload = check_root(root, skip_gh=True, require_env=["NOPE_MISSING"])
        if code != EXIT_FINDINGS:
            return 1
        print("ok")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fail-closed read-only preflight gate")
    parser.add_argument("--self-test", action="store_true")
    default_root = str(Path(__file__).resolve().parents[2])
    sub = parser.add_subparsers(dest="command")
    p_check = sub.add_parser("check")
    p_check.add_argument("--root", default=default_root)
    p_check.add_argument("--require-env", action="append", default=None)
    p_check.add_argument("--require-clean", action="store_true")
    p_check.add_argument("--gh-bin", default=None)
    p_check.add_argument("--skip-gh", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if not args.command:
        parser.print_help()
        return EXIT_USAGE
    try:
        code, payload = check_root(
            args.root, require_env=args.require_env or [],
            require_clean=args.require_clean, gh_bin=args.gh_bin,
            skip_gh=args.skip_gh)
    except PreflightError as exc:
        _print({"status": "usage_error", "error": str(exc), "findings": [str(exc)]})
        return EXIT_USAGE
    _print(payload)
    return code


if __name__ == "__main__":
    sys.exit(main())
