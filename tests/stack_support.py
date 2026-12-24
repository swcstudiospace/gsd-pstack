"""Shared temp-repo builder for workflow-stack tests (v15).

A real temp repo: real stacks + registry, stub resource files, linked scripts.
Resource paths must resolve inside the repo root (symlinks escaping it are
refused), so the resource files are written rather than symlinked; only the
scripts directory is a symlink (scripts load siblings by path).
"""

import json
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def build_stack_repo(root: str | Path) -> None:
    root = Path(root)
    (root / "omp-plugin" / "registry").mkdir(parents=True)
    (root / "omp-plugin" / "stacks").mkdir(parents=True)
    registry_text = (REPO_ROOT / "omp-plugin" / "registry" / "tools.json").read_text(encoding="utf-8")
    (root / "omp-plugin" / "registry" / "tools.json").write_text(registry_text, encoding="utf-8")
    os.symlink(REPO_ROOT / "omp-plugin" / "scripts", root / "omp-plugin" / "scripts")
    paths: set[str] = set()
    for tool in json.loads(registry_text)["tools"]:
        paths.update((tool.get("verification") or {}).get("playbooks") or [])
    for src in sorted((REPO_ROOT / "omp-plugin" / "stacks").glob("*.json")):
        text = src.read_text(encoding="utf-8")
        (root / "omp-plugin" / "stacks" / src.name).write_text(text, encoding="utf-8")
        paths.update(r["path"] for r in json.loads(text)["resources"])
    for rel in sorted(paths):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {rel}\n", encoding="utf-8")
