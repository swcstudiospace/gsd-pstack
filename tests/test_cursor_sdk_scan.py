"""Stdlib unittest suite for omp-plugin/scripts/cursor_sdk_scan.py.

Import by path via importlib (house pattern, cf. test_memory_bridge.py).
Fixtures are planted-trap source strings and tempdir trees; the scan is
read-only and never executes target code.
Run: python3 -m unittest tests.test_cursor_sdk_scan
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "cursor_sdk_scan.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("cursor_sdk_scan_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


scanner = _load()

IMPORT_LINE = 'import { Agent } from "@cursor/sdk";'

CLEAN_LINES = [
    IMPORT_LINE,
    "export async function clean() {",
    "  const agent = Agent.create({",
    "    apiKey: process.env.CURSOR_API_KEY!,",
    '    model: { id: "composer-2" },',
    '    cloud: { repos: [{ url: "https://github.com/x/y" }] },',
    "  });",
    "  try {",
    '    const run = await agent.send("hi");',
    "    for await (const event of run.stream()) { console.log(event.type); }",
    "    await run.wait();",
    "  } catch (err) { console.error(err); }",
    '  return Agent.resume("bc-123", { apiKey: process.env.CURSOR_API_KEY! });',
    "}",
]
CLEAN = "\n".join(CLEAN_LINES) + "\n"

TRAP_LINES = [
    IMPORT_LINE,
    "export async function traps() {",
    "  const agent = Agent.create({",
    '    model: { id: "composer-2" },',
    "    cloud: { autoCreatePR: true },",
    "  });",
    '  const resumed = Agent.resume("", { apiKey: "k" });',
    '  const run = await agent.send("hi");',
    "  for await (const event of run.stream()) { console.log(event.type); }",
    "  return [agent, resumed, run];",
    "}",
]
TRAPS = "\n".join(TRAP_LINES) + "\n"

EXPECTED_IDS = [
    "sdk/auth-missing",
    "sdk/cloud-without-workspace",
    "sdk/resume-without-id",
    "sdk/unhandled-stream-error",
]


def scan(text: str, path: str="src/main.ts") -> dict[str, Any]:
    report: dict[str, Any] = scanner.scan_sources([{"path": path, "text": text}])
    return report


def finding_ids(report: dict[str, Any]) -> list[str]:
    return [finding["id"] for finding in report["findings"]]


class ScannerCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)

    def write(self, rel: str, text: str) -> Path:
        path = self.base / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_cli(self, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            input=stdin, capture_output=True, text=True, check=False,
        )


class TestPlantedTraps(ScannerCase):
    def test_fixture_tree_yields_expected_ids_counts_and_lines(self) -> None:
        self.write("src/traps.ts", TRAPS)
        self.write("src/clean.ts", CLEAN)
        report = scanner.scan_sources(scanner.collect_root(self.base))
        self.assertEqual(sorted(set(finding_ids(report))), EXPECTED_IDS)
        self.assertEqual(
            report["counts"],
            {"by_id": {finding_id: 1 for finding_id in EXPECTED_IDS}},
        )
        by_id = {finding["id"]: finding for finding in report["findings"]}
        self.assertEqual(by_id["sdk/auth-missing"]["line"], 3)
        self.assertEqual(by_id["sdk/cloud-without-workspace"]["line"], 3)
        self.assertEqual(by_id["sdk/resume-without-id"]["line"], 7)
        self.assertEqual(by_id["sdk/unhandled-stream-error"]["line"], 9)
        for finding in report["findings"]:
            self.assertEqual(finding["file"], "src/traps.ts")
            self.assertTrue(finding["severity"])
            self.assertTrue(finding["summary"])

    def test_findings_are_sorted_and_deterministic(self) -> None:
        sources = [
            {"path": "b.ts", "text": TRAPS},
            {"path": "a.ts", "text": TRAPS},
        ]
        first = scanner.scan_sources(sources)
        second = scanner.scan_sources(list(reversed(sources)))
        order = [(f["file"], f["line"], f["id"]) for f in first["findings"]]
        self.assertEqual(order, sorted(order))
        self.assertEqual(
            json.dumps(first, sort_keys=True),
            json.dumps(second, sort_keys=True),
        )

    def test_report_shape(self) -> None:
        report = scan(TRAPS)
        self.assertEqual(set(report), {"findings", "counts"})
        self.assertEqual(set(report["counts"]), {"by_id"})
        for finding in report["findings"]:
            self.assertEqual(set(finding), {"id", "severity", "file", "line", "summary"})


class TestImportGate(ScannerCase):
    def test_without_sdk_import_yields_zero_findings(self) -> None:
        no_import = TRAPS.replace(IMPORT_LINE + "\n", "")
        self.assertEqual(scan(no_import)["findings"], [])

    def test_non_sdk_agent_identifier_yields_zero_findings(self) -> None:
        text = (
            'import { Agent } from "./local-agent";\n'
            "const agent = Agent.create({});\n"
        )
        self.assertEqual(scan(text)["findings"], [])

    def test_import_mentioned_only_in_comment_yields_zero_findings(self) -> None:
        text = '// migrated from "@cursor/sdk" to a local agent\n' + TRAPS.replace(IMPORT_LINE + "\n", "")
        self.assertEqual(scan(text)["findings"], [])

    def test_trap_text_inside_string_literal_yields_zero_findings(self) -> None:
        text = (
            IMPORT_LINE + "\n"
            'const example = "Agent.create({ model: {} }); run.stream()";\n'
        )
        self.assertEqual(scan(text)["findings"], [])


class TestCleanUsage(ScannerCase):
    def test_canonical_usage_yields_zero_findings(self) -> None:
        self.assertEqual(scan(CLEAN)["findings"], [])

    def test_env_fallback_reference_suppresses_auth_missing(self) -> None:
        text = (
            IMPORT_LINE + "\n"
            "const hasKey = Boolean(process.env.CURSOR_API_KEY);\n"
            'const agent = Agent.create({ model: { id: "composer-2" } });\n'
            "void hasKey; void agent;\n"
        )
        self.assertEqual(finding_ids(scan(text)), [])


class TestRuleVariants(ScannerCase):
    def test_resume_without_any_id_argument(self) -> None:
        for call in (
            "Agent.resume()",
            'Agent.resume(null, { apiKey: "k" })',
            'Agent.resume("", { apiKey: "k" })',
            'Agent.resume({ apiKey: "k" })',
        ):
            text = IMPORT_LINE + "\nconst a = " + call + ";\n"
            self.assertIn("sdk/resume-without-id", finding_ids(scan(text)), call)

    def test_resume_with_identifier_id_is_clean(self) -> None:
        text = (
            IMPORT_LINE + "\n"
            'Agent.resume(previousAgentId, { apiKey: "k" });\n'
        )
        self.assertEqual(finding_ids(scan(text)), [])

    def test_cloud_flag_without_repos_is_flagged(self) -> None:
        text = (
            IMPORT_LINE + "\n"
            'Agent.create({ apiKey: "k", cloud: true });\n'
        )
        self.assertEqual(finding_ids(scan(text)), ["sdk/cloud-without-workspace"])

    def test_cloud_object_without_repos_is_flagged(self) -> None:
        text = (
            IMPORT_LINE + "\n"
            'Agent.create({ apiKey: "k", cloud: { autoCreatePR: true } });\n'
        )
        self.assertEqual(finding_ids(scan(text)), ["sdk/cloud-without-workspace"])

    def test_cloud_falsy_literals_are_not_flagged(self) -> None:
        for value in ("false", "null", "undefined", "0", "''", '""'):
            with self.subTest(value=value):
                text = (
                    IMPORT_LINE + "\n"
                    'Agent.create({ apiKey: "k", cloud: %s });\n' % value
                )
                self.assertNotIn(
                    "sdk/cloud-without-workspace", finding_ids(scan(text)), value
                )
                self.assertEqual(finding_ids(scan(text)), [], value)

    def test_stream_in_try_finally_without_catch_still_fires(self) -> None:
        text = (
            IMPORT_LINE + "\n"
            "async function consume(run) {\n"
            "  try {\n"
            "    for await (const e of run.stream()) { console.log(e); }\n"
            "  } finally { console.log('done'); }\n"
            "}\n"
        )
        self.assertEqual(finding_ids(scan(text)), ["sdk/unhandled-stream-error"])

    def test_prompt_without_options_or_key_is_auth_missing(self) -> None:
        text = IMPORT_LINE + "\n" + 'Agent.prompt("hi");\n'
        self.assertEqual(finding_ids(scan(text)), ["sdk/auth-missing"])

    def test_options_object_with_api_key_is_clean(self) -> None:
        text = (
            IMPORT_LINE + "\n"
            'Agent.create({ apiKey: "k", local: { cwd: "/tmp" } });\n'
        )
        self.assertEqual(finding_ids(scan(text)), [])


class TestRootScan(ScannerCase):
    def test_root_scans_only_ts_js_mjs_and_skips_node_modules(self) -> None:
        self.write("src/traps.ts", TRAPS)
        self.write("src/traps.js", TRAPS)
        self.write("src/traps.tsx", TRAPS)
        self.write("src/traps.py", TRAPS)
        self.write("node_modules/pkg/traps.ts", TRAPS)
        report = scanner.scan_sources(scanner.collect_root(self.base))
        files = sorted({finding["file"] for finding in report["findings"]})
        self.assertEqual(files, ["src/traps.js", "src/traps.ts"])


class TestCli(ScannerCase):
    def test_cli_root_exit_zero_with_expected_ids(self) -> None:
        self.write("tree/src/traps.mjs", TRAPS)
        proc = self.run_cli("--root", str(self.base / "tree"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(sorted(set(finding_ids(report))), EXPECTED_IDS)

    def test_cli_stdin_input_array(self) -> None:
        proc = self.run_cli(
            "--input", "-",
            stdin=json.dumps([{"path": "a.ts", "text": TRAPS}]),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(sorted(set(finding_ids(report))), EXPECTED_IDS)
        self.assertEqual(report["findings"][0]["file"], "a.ts")

    def test_cli_missing_root_exit_2(self) -> None:
        proc = self.run_cli("--root", str(self.base / "absent"))
        self.assertEqual(proc.returncode, 2)

    def test_cli_malformed_json_exit_2(self) -> None:
        proc = self.run_cli("--input", "-", stdin="{not json")
        self.assertEqual(proc.returncode, 2)

    def test_cli_non_object_json_payloads_exit_2_without_traceback(self) -> None:
        for payload in ("123", "null", '"str"'):
            with self.subTest(payload=payload, mode="--input -"):
                proc = self.run_cli("--input", "-", stdin=payload)
                self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
                self.assertNotIn("Traceback", proc.stderr)
                self.assertIn("cursor_sdk_scan:", proc.stderr)
            with self.subTest(payload=payload, mode="stdin"):
                proc = self.run_cli(stdin=payload)
                self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
                self.assertNotIn("Traceback", proc.stderr)
                self.assertIn("cursor_sdk_scan:", proc.stderr)

    def test_self_test_exit_zero(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
