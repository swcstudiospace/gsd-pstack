"""kernel.yml's change list must cover every file runner.py imports, or kernel-gate skips its jobs."""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "omp-plugin" / "scripts"


def local_imports(path: Path) -> set[str]:
    """Sibling modules `path` imports: `import x`, `from x import y` and `_load_sibling("x")`."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "_load_sibling"
            and isinstance(node.args[0], ast.Constant)
        ):
            names.add(node.args[0].value)
    return {name for name in names if (SCRIPTS / f"{name}.py").is_file()}


class KernelChangeListTests(unittest.TestCase):
    def test_change_list_covers_runner_import_closure(self) -> None:
        closure = {"runner"}
        pending = ["runner"]
        while pending:
            for name in local_imports(SCRIPTS / f"{pending.pop()}.py") - closure:
                closure.add(name)
                pending.append(name)
        self.assertIn("tool_registry", closure)  # the walk sees _load_sibling

        workflow = (ROOT / ".github" / "workflows" / "kernel.yml").read_text(encoding="utf-8")
        match = re.search(r'git diff --quiet "\$BASE_SHA" HEAD -- (.*?)\|\| status', workflow, re.S)
        assert match, "kernel.yml no longer diffs an explicit path list"
        listed = set(match.group(1).replace("\\", " ").split())

        required = {f"omp-plugin/scripts/{name}.py" for name in closure}
        required |= {"requirements.txt", "omp-plugin/registry/tools.json"}
        self.assertEqual(required - listed, set())


if __name__ == "__main__":
    unittest.main()
