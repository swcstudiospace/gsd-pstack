"""install.sh dependency step: PEP 668 hosts get a repo-local venv."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "omp-plugin" / "scripts" / "install.sh"

# Stands in for python3: the PEP 668 probe exits $PROBE_EXIT, `-m venv DIR` creates a copy of
# this shim at DIR/bin/python, and every pip call is logged with the interpreter that ran it.
FAKE_PYTHON = """#!/usr/bin/env bash
if [ "$1" = "-c" ]; then exit "$PROBE_EXIT"; fi
if [ "$2" = "venv" ]; then mkdir -p "$3/bin" && cp "$0" "$3/bin/python"; exit; fi
echo "$0 $*" >> "$PIP_LOG"
"""


@unittest.skipUnless(shutil.which("bash"), "bash is required")
class InstallDependencyTests(unittest.TestCase):
    def install(self, externally_managed: bool) -> tuple[Path, str, str]:
        """Run the installer in a scratch repo; returns (scratch root, stdout, pip log)."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        repo = root / "repo"
        (repo / "omp-plugin" / "scripts").mkdir(parents=True)
        (repo / "omp-plugin" / "skills" / "gsd-poteto").mkdir(parents=True)
        shutil.copy(SCRIPT, repo / "omp-plugin" / "scripts" / "install.sh")
        (repo / "requirements.txt").write_text("", encoding="utf-8")
        fake = root / "bin" / "python3"
        fake.parent.mkdir()
        fake.write_text(FAKE_PYTHON, encoding="utf-8")
        fake.chmod(0o755)
        log = root / "pip.log"
        env = {
            **os.environ,
            "HOME": str(root / "home"),
            "PATH": f"{fake.parent}{os.pathsep}{os.environ['PATH']}",
            "PIP_LOG": str(log),
            "PROBE_EXIT": "0" if externally_managed else "1",
        }
        proc = subprocess.run(
            ["bash", str(repo / "omp-plugin" / "scripts" / "install.sh")],
            env=env,
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        return root, proc.stdout, log.read_text(encoding="utf-8")

    def test_externally_managed_python_installs_into_repo_venv(self) -> None:
        root, out, pip_log = self.install(externally_managed=True)
        venv_python = root / "repo" / ".venv" / "bin" / "python"
        self.assertTrue(venv_python.is_file())
        self.assertIn(f"{venv_python} -m pip install --require-hashes", pip_log)
        self.assertIn(f"run the server with: {venv_python}", out)

    def test_other_pythons_install_without_a_venv(self) -> None:
        root, out, pip_log = self.install(externally_managed=False)
        interpreter = root / "bin" / "python3"
        self.assertIn(f"{interpreter} -m pip install --require-hashes", pip_log)
        self.assertIn(f"run the server with: {interpreter}\n", out)
        self.assertFalse((root / "repo" / ".venv").exists())


if __name__ == "__main__":
    unittest.main()
