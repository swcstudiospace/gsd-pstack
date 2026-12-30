"""Stdlib unittest suite for omp-plugin/scripts/lifecycle_next.py.

Import by path via importlib for the pure observe/select/apply_decision
units; CLI behavior is pinned via ``[sys.executable, script, ...]``
subprocesses (mirrors tests/test_progress_report.py and
tests/test_workbook_sync.py). All fixtures live in TemporaryDirectory;
no network, no clock dependence, no writes outside temp dirs.
Run: python3 -m unittest tests.test_lifecycle_next
"""

import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Iterable, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "lifecycle_next.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("lifecycle_next_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


ln = _load()

REGISTRY_NAMES = [
    "discuss",
    "plan",
    "execute",
    "complete-phase",
    "audit",
    "complete",
    "cleanup",
    "planning-health",
    "progress-report",
    "lifecycle-next",
    "poteto-explain",
]


def tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        digest.update(str(path.relative_to(root)).encode() + b"\0")
        if path.is_file():
            digest.update(path.read_bytes())
    return digest.hexdigest()


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


class LifecycleNextCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "repo"
        self.names = list(REGISTRY_NAMES)
        self.registry = self.tmp / "registry.json"
        self.registry.write_text(
            json.dumps({"tools": [{"name": n} for n in self.names]}),
            encoding="utf-8",
        )
        self.base_args = ["--root", str(self.root), "--registry", str(self.registry)]

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_roadmap(self, phases: Iterable[tuple[int, bool]]) -> None:
        lines = ["# Roadmap", ""]
        for num, checked in phases:
            mark = "x" if checked else " "
            lines.append(f"- [{mark}] Phase {num}: P{num}")
        self.write(".planning/ROADMAP.md", "\n".join(lines) + "\n")

    def write_state(self, text: str = "# State\n") -> None:
        self.write(".planning/STATE.md", text)

    def write_artifacts(
        self,
        num: int,
        context: bool = False,
        plans: Sequence[int] = (),
        summaries: Sequence[int] = (),
        dirname: str | None = None,
    ) -> str:
        dirname = dirname or f"{num:02d}-p{num}"
        base = f".planning/phases/{dirname}/"
        if context:
            self.write(base + f"{num:02d}-CONTEXT.md", "context\n")
        for p in plans:
            self.write(base + f"{num:02d}-{p:02d}-PLAN.md", "plan\n")
        for s in summaries:
            self.write(base + f"{num:02d}-{s:02d}-SUMMARY.md", "summary\n")
        return dirname

    def observe(self) -> dict[str, Any]:
        snapshot: dict[str, Any] = ln.observe(self.root)
        return snapshot

    def select(
        self,
        phase: object = None,
        sub: object = None,
        obs: dict[str, Any] | None = None,
        names: list[str] | None = None,
    ) -> dict[str, Any]:
        selected: dict[str, Any] = ln.select(
            self.observe() if obs is None else obs,
            {"phase": phase, "subcommand": sub},
            self.names if names is None else names,
        )
        return selected

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def payload(self, proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
        data: dict[str, Any] = json.loads(proc.stdout)
        return data

    def dispatch_log(self) -> Path:
        return self.root / ".gsd" / "_dispatch" / "lifecycle.jsonl"


class TestObserve(LifecycleNextCase):
    def test_snapshot_keys_and_sorted_lists(self) -> None:
        self.write_roadmap([(2, False), (1, True)])
        self.write_state()
        self.write_artifacts(1, context=True, plans=[1], summaries=[1])
        self.write_artifacts(2, context=True, plans=[2, 1])
        obs = self.observe()
        self.assertEqual(
            set(obs),
            {"bad_names", "blockers", "complete", "dirs", "markers", "roadmap_present", "state_present", "total"},
        )
        self.assertEqual(obs["total"], [1, 2])
        self.assertEqual(obs["complete"], [1])
        self.assertEqual(obs["bad_names"], [])
        self.assertEqual(obs["blockers"], [])
        self.assertEqual([d["num"] for d in obs["dirs"]], [1, 2])
        self.assertEqual(obs["dirs"][1]["plans"], ["02-01-@", "02-02-@"])
        self.assertEqual(set(obs["markers"]), {"audit", "complete", "cleanup"})

    def test_snapshot_is_deterministic(self) -> None:
        self.write_roadmap([(1, False), (2, False)])
        self.write_state()
        self.write_artifacts(1, context=True, plans=[1])
        self.write_artifacts(2, context=True)
        first = self.observe()
        second = self.observe()
        self.assertEqual(first, second)
        self.assertEqual(canonical(first), canonical(second))

    def test_observe_is_read_only(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        self.write_artifacts(1, context=True, plans=[1])
        before = tree_hash(self.root)
        self.observe()
        self.assertEqual(tree_hash(self.root), before)

    def test_accepts_planning_dir_as_root(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        self.assertEqual(ln.observe(self.root / ".planning"), self.observe())

    def test_nonexistent_root_yields_empty_snapshot(self) -> None:
        obs = ln.observe(self.tmp / "nope")
        self.assertFalse(obs["roadmap_present"])
        self.assertFalse(obs["state_present"])
        self.assertEqual(obs["total"], [])
        self.assertEqual(obs["complete"], [])
        self.assertEqual(obs["dirs"], [])
        self.assertEqual(obs["bad_names"], [])
        self.assertEqual(obs["blockers"], [])
        self.assertEqual(obs["markers"], {"audit": False, "complete": False, "cleanup": False})

    def test_dirs_sorted_by_num_then_name(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        self.write_artifacts(1, context=True, dirname="01-zeta")
        self.write_artifacts(1, context=True, dirname="01-alpha")
        obs = self.observe()
        self.assertEqual([d["name"] for d in obs["dirs"]], ["01-alpha", "01-zeta"])

    def test_markers_reflect_done_files_and_reject_symlinks(self) -> None:
        self.write_roadmap([(1, True)])
        self.write_state()
        self.write_artifacts(1, context=True)
        dispatch = self.root / ".gsd" / "_dispatch"
        dispatch.mkdir(parents=True)
        (dispatch / "milestone-audit.done").write_text("", encoding="utf-8")
        target = self.tmp / "outside.done"
        target.write_text("", encoding="utf-8")
        (dispatch / "milestone-complete.done").symlink_to(target)
        obs = self.observe()
        self.assertTrue(obs["markers"]["audit"])
        self.assertFalse(obs["markers"]["complete"])
        self.assertFalse(obs["markers"]["cleanup"])

    def test_bad_names_flagged_dotfiles_ignored(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        self.write_artifacts(1, context=True)
        phase = self.root / ".planning" / "phases" / "01-p1"
        (phase / ".gitkeep").write_text("", encoding="utf-8")
        (phase / "weird name.md").write_text("x", encoding="utf-8")
        (phase / "link.md").symlink_to(phase / "01-CONTEXT.md")
        obs = self.observe()
        self.assertEqual(obs["bad_names"], ["01-p1/link.md", "01-p1/weird name.md"])

    def test_blockers_extracted_and_empty_texts_filtered(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state("# State\n\n## Blockers\n\n- none\n- N/A\n- (none)\n- waiting on vendor key\n")
        obs = self.observe()
        self.assertEqual(obs["blockers"], ["waiting on vendor key"])

    def test_blockers_sorted_and_capped_length(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state("# State\n\n## Unresolved items\n\n- zebra\n- apple\n")
        obs = self.observe()
        self.assertEqual(obs["blockers"], ["apple", "zebra"])


class TestSelectStates(LifecycleNextCase):
    def test_not_started_discusses(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        d = self.select()
        self.assertEqual(d["state"], "not_started")
        self.assertEqual(d["step"], "discuss")
        self.assertEqual(d["subcommand"], "discuss")
        self.assertEqual(d["action"], "run")
        self.assertEqual(d["reason_code"], "NO_ARTIFACTS")
        self.assertEqual(d["phase"], 1)
        self.assertEqual(d["source"], "auto")

    def test_discussing_plans(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        self.write_artifacts(1, context=True)
        d = self.select()
        self.assertEqual(d["state"], "discussing")
        self.assertEqual(d["step"], "plan")
        self.assertEqual(d["subcommand"], "plan")
        self.assertEqual(d["reason_code"], "CONTEXT_ONLY")

    def test_planned_executes(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        self.write_artifacts(1, context=True, plans=[1])
        d = self.select()
        self.assertEqual(d["state"], "planned")
        self.assertEqual(d["step"], "execute")
        self.assertEqual(d["reason_code"], "PLANS_NOT_EXECUTED")
        self.assertEqual(d["missing_plans"], ["01-01"])

    def test_executing_lists_missing_plans(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        self.write_artifacts(1, context=True, plans=[1, 2], summaries=[1])
        d = self.select()
        self.assertEqual(d["state"], "executing")
        self.assertEqual(d["step"], "execute")
        self.assertEqual(d["reason_code"], "PLANS_PARTIAL")
        self.assertEqual(d["missing_plans"], ["01-02"])

    def test_phase_complete_remaining_completes_phase(self) -> None:
        self.write_roadmap([(1, False), (2, False)])
        self.write_state()
        self.write_artifacts(1, context=True, plans=[1], summaries=[1])
        d = self.select()
        self.assertEqual(d["state"], "phase_complete_remaining")
        self.assertEqual(d["step"], "complete-phase")
        self.assertEqual(d["subcommand"], "complete-phase")
        self.assertEqual(d["reason_code"], "PHASE_ARTIFACTS_COMPLETE")
        self.assertEqual(d["phase"], 1)

    def test_all_complete_marker_progression_then_noop(self) -> None:
        self.write_roadmap([(1, True)])
        self.write_state()
        self.write_artifacts(1, context=True)
        dispatch = self.root / ".gsd" / "_dispatch"
        for step in ("audit", "complete", "cleanup"):
            d = self.select()
            self.assertEqual(d["state"], "all_complete")
            self.assertEqual(d["action"], "run")
            self.assertEqual(d["step"], step)
            self.assertEqual(d["subcommand"], step)
            self.assertEqual(d["reason_code"], "MILESTONE_" + step.upper())
            self.assertIsNone(d["phase"])
            dispatch.mkdir(parents=True, exist_ok=True)
            (dispatch / f"milestone-{step}.done").write_text("", encoding="utf-8")
        d = self.select()
        self.assertEqual(d["state"], "all_complete")
        self.assertEqual(d["action"], "noop")
        self.assertIsNone(d["step"])
        self.assertIsNone(d["subcommand"])
        self.assertEqual(d["reason_code"], "MILESTONE_DONE")

    def test_blocked_awaits_hitl(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state("# State\n\n## Blockers\n\n- waiting on vendor key\n")
        d = self.select()
        self.assertEqual(d["state"], "blocked")
        self.assertEqual(d["action"], "await_hitl")
        self.assertEqual(d["step"], "await_hitl")
        self.assertEqual(d["reason_code"], "BLOCKED_STATE")
        self.assertIsNotNone(d["hitl"])
        self.assertEqual(d["hitl"]["default"], "resolve-blocker")
        self.assertIn("resolve-blocker", d["hitl"]["options"])

    def test_inconsistent_diagnoses_with_hitl(self) -> None:
        self.write_roadmap([(1, False)])
        d = self.select()
        self.assertEqual(d["state"], "inconsistent")
        self.assertEqual(d["action"], "diagnose")
        self.assertEqual(d["step"], "diagnose")
        self.assertEqual(d["subcommand"], "planning-health")
        self.assertEqual(d["reason_code"], "E_STATE_MISSING")
        self.assertIn("E_STATE_MISSING", d["checks_failed"])
        self.assertIsNotNone(d["hitl"])
        self.assertEqual(d["hitl"]["default"], "run-planning-health")


class TestSelectAdvance(LifecycleNextCase):
    def test_checked_focus_advances_to_next_incomplete(self) -> None:
        self.write_roadmap([(1, True), (2, False)])
        self.write_state()
        self.write_artifacts(1, context=True, plans=[1], summaries=[1])
        d = self.select(phase=1)
        self.assertEqual(d["phase"], 2)
        self.assertEqual(d["state"], "phase_complete_remaining")
        self.assertEqual(d["step"], "discuss")
        self.assertEqual(d["reason_code"], "ADVANCED_NO_ARTIFACTS")
        self.assertIn("advanced", d["reason_text"])

    def test_checked_focus_wraps_to_earlier_incomplete(self) -> None:
        self.write_roadmap([(1, False), (2, True)])
        self.write_state()
        self.write_artifacts(2, context=True)
        d = self.select(phase=2)
        self.assertEqual(d["phase"], 1)
        self.assertEqual(d["reason_code"], "ADVANCED_NO_ARTIFACTS")

    def test_checked_focus_with_no_incomplete_reaches_closeout(self) -> None:
        self.write_roadmap([(1, True)])
        self.write_state()
        self.write_artifacts(1, context=True)
        d = self.select(phase=1)
        self.assertEqual(d["state"], "all_complete")
        self.assertEqual(d["step"], "audit")

    def test_unchecked_focus_is_honoured(self) -> None:
        self.write_roadmap([(1, False), (2, False)])
        self.write_state()
        self.write_artifacts(2, context=True)
        d = self.select(phase=2)
        self.assertEqual(d["phase"], 2)
        self.assertEqual(d["state"], "discussing")
        self.assertEqual(d["reason_code"], "CONTEXT_ONLY")


class TestSelectValidation(LifecycleNextCase):
    def setUp(self) -> None:
        super().setUp()
        self.write_roadmap([(1, False)])
        self.write_state()

    def test_unknown_subcommand_is_error_with_valid_list(self) -> None:
        d = self.select(sub="nope")
        self.assertEqual(d["action"], "error")
        self.assertEqual(d["error"], "UnknownSubcommand")
        self.assertEqual(d["valid_subcommands"], sorted(self.names))

    def test_subcommand_regex_violations(self) -> None:
        for sub in ("Plan", "-lead", "a/b", "x" * 42, "", "a b"):
            with self.subTest(sub=sub[:12]):
                d = self.select(sub=sub)
                self.assertEqual(d["action"], "error")
                self.assertEqual(d["error"], "UnknownSubcommand")

    def test_valid_format_but_unregistered_subcommand_is_error(self) -> None:
        d = self.select(sub="not-registered", names=["plan"])
        self.assertEqual(d["action"], "error")
        self.assertEqual(d["error"], "UnknownSubcommand")

    def test_bool_phase_is_rejected(self) -> None:
        # bool is an int subclass; True must not pass as phase 1.
        d = self.select(phase=True)
        self.assertEqual(d["action"], "error")
        self.assertEqual(d["error"], "UnknownPhase")

    def test_non_positive_or_non_int_phase_is_rejected(self) -> None:
        for phase in (0, -1, "1", 1.5):
            with self.subTest(phase=phase):
                d = self.select(phase=phase)
                self.assertEqual(d["action"], "error")
                self.assertEqual(d["error"], "UnknownPhase")

    def test_phase_not_in_roadmap_is_error_with_valid_phases(self) -> None:
        d = self.select(phase=9)
        self.assertEqual(d["action"], "error")
        self.assertEqual(d["error"], "UnknownPhase")
        self.assertEqual(d["valid_phases"], [1])

    def test_registered_subcommand_and_valid_phase_pass_validation(self) -> None:
        d = self.select(phase=1, sub="plan")
        self.assertEqual(d["action"], "run")
        self.assertEqual(d["source"], "explicit")


class TestSelectExplicit(LifecycleNextCase):
    def test_explicit_override_honoured_when_consistent(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        d = self.select(sub="plan")
        self.assertEqual(d["action"], "run")
        self.assertEqual(d["source"], "explicit")
        self.assertEqual(d["step"], "explicit")
        self.assertEqual(d["subcommand"], "plan")
        self.assertEqual(d["reason_code"], "EXPLICIT_OVERRIDE")
        self.assertEqual(d["state"], "not_started")

    def test_diagnostic_runs_despite_inconsistent(self) -> None:
        self.write_roadmap([(1, False)])
        d = self.select(sub="planning-health")
        self.assertEqual(d["action"], "run")
        self.assertEqual(d["state"], "inconsistent")
        self.assertEqual(d["source"], "explicit")
        self.assertEqual(d["reason_code"], "EXPLICIT_DIAGNOSTIC")
        self.assertIn("E_STATE_MISSING", d["checks_failed"])

    def test_diagnostic_runs_while_blocked(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state("# State\n\n## Blockers\n\n- waiting\n")
        d = self.select(sub="progress-report")
        self.assertEqual(d["action"], "run")
        self.assertEqual(d["state"], "blocked")
        self.assertEqual(d["reason_code"], "EXPLICIT_DIAGNOSTIC")

    def test_non_diagnostic_explicit_refused_when_inconsistent(self) -> None:
        self.write_roadmap([(1, False)])
        d = self.select(sub="plan")
        self.assertEqual(d["action"], "diagnose")
        self.assertEqual(d["state"], "inconsistent")
        self.assertIn("explicit plan refused", d["reason_text"])

    def test_non_diagnostic_explicit_refused_when_blocked(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state("# State\n\n## Blockers\n\n- waiting\n")
        d = self.select(sub="plan")
        self.assertEqual(d["action"], "await_hitl")
        self.assertEqual(d["state"], "blocked")
        self.assertIn("explicit plan refused", d["reason_text"])

    def test_diagnostic_name_still_requires_registry_membership(self) -> None:
        self.write_roadmap([(1, False)])
        d = self.select(sub="planning-health", names=["plan"])
        self.assertEqual(d["action"], "error")
        self.assertEqual(d["error"], "UnknownSubcommand")


class TestSelectPurity(LifecycleNextCase):
    def test_select_does_not_mutate_observation(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        obs = self.observe()
        before = canonical(obs)
        ln.select(obs, {"phase": None, "subcommand": None}, self.names)
        self.assertEqual(canonical(obs), before)

    def test_select_does_not_mutate_args_or_registry(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        obs = self.observe()
        args = {"phase": None, "subcommand": None}
        names = list(self.names)
        args_before, names_before = dict(args), list(names)
        ln.select(obs, args, names)
        self.assertEqual(args, args_before)
        self.assertEqual(names, names_before)

    def test_decision_is_deterministic(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        obs = self.observe()
        first = ln.select(obs, {"phase": None, "subcommand": None}, self.names)
        second = ln.select(obs, {"phase": None, "subcommand": None}, self.names)
        self.assertEqual(first, second)
        self.assertEqual(first["input_hash"], second["input_hash"])

    def test_input_hash_sensitive_to_inputs(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        obs = self.observe()
        base = ln.select(obs, {"phase": None, "subcommand": None}, self.names)
        phased = ln.select(obs, {"phase": 1, "subcommand": None}, self.names)
        subbed = ln.select(obs, {"phase": None, "subcommand": "plan"}, self.names)
        self.assertNotEqual(base["input_hash"], phased["input_hash"])
        self.assertNotEqual(base["input_hash"], subbed["input_hash"])
        self.write_artifacts(1, context=True)
        changed = ln.select(self.observe(), {"phase": None, "subcommand": None}, self.names)
        self.assertNotEqual(base["input_hash"], changed["input_hash"])


class TestIntegrity(LifecycleNextCase):
    def codes(self, **kw: Any) -> list[str]:
        failed: list[str] = self.select(**kw)["checks_failed"]
        return failed

    def test_consistent_tree_has_no_findings(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        self.write_artifacts(1, context=True)
        self.assertEqual(ln.integrity_findings(self.observe()), [])

    def test_roadmap_missing(self) -> None:
        self.write_state()
        self.assertEqual(self.codes(), ["E_ROADMAP_MISSING"])

    def test_roadmap_with_no_entries_is_missing(self) -> None:
        self.write(".planning/ROADMAP.md", "# Roadmap\n\nNo phases here.\n")
        self.write_state()
        self.assertEqual(self.codes(), ["E_ROADMAP_MISSING"])

    def test_state_missing(self) -> None:
        self.write_roadmap([(1, False)])
        self.assertEqual(self.codes(), ["E_STATE_MISSING"])

    def test_bad_filename(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        self.write_artifacts(1, context=True)
        (self.root / ".planning" / "phases" / "01-p1" / "bad name.md").write_text("x")
        self.assertEqual(self.codes(), ["E_BAD_FILENAME"])

    def test_dup_phase(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        # Empty duplicate dirs isolate E_DUP_PHASE from E_MULTI_IN_PROGRESS.
        phases = self.root / ".planning" / "phases"
        (phases / "01-alpha").mkdir(parents=True)
        (phases / "01-beta").mkdir(parents=True)
        self.assertEqual(self.codes(), ["E_DUP_PHASE"])

    def test_phase_dir_without_roadmap_entry(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        self.write_artifacts(2, context=True)
        self.assertEqual(self.codes(), ["E_PHASE_DIR_NO_ROADMAP"])

    def test_complete_phase_without_dir(self) -> None:
        self.write_roadmap([(1, True)])
        self.write_state()
        self.assertEqual(self.codes(), ["E_COMPLETE_NO_DIR"])

    def test_summary_without_plan(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        self.write_artifacts(1, context=True, summaries=[1])
        self.assertEqual(self.codes(), ["E_SUMMARY_WITHOUT_PLAN"])

    def test_plan_without_context(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        self.write_artifacts(1, plans=[1])
        self.assertEqual(self.codes(), ["E_PLAN_WITHOUT_CONTEXT"])

    def test_multi_in_progress(self) -> None:
        self.write_roadmap([(1, False), (2, False)])
        self.write_state()
        self.write_artifacts(1, context=True, plans=[1])
        self.write_artifacts(2, context=True, plans=[1])
        self.assertEqual(self.codes(), ["E_MULTI_IN_PROGRESS"])

    def test_findings_follow_integrity_order(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_artifacts(1, plans=[1])
        findings = ln.integrity_findings(self.observe())
        self.assertEqual(
            [f["code"] for f in findings],
            ["E_STATE_MISSING", "E_PLAN_WITHOUT_CONTEXT"],
        )
        ordered = [c for c in ln.INTEGRITY_ORDER if c in {f["code"] for f in findings}]
        self.assertEqual([f["code"] for f in findings], ordered)


class TestApply(LifecycleNextCase):
    def decision(self, phase: object = None, sub: object = None) -> dict[str, Any]:
        self.write_roadmap([(1, False)])
        self.write_state()
        return self.select(phase=phase, sub=sub)

    def test_appends_one_json_line_with_record_fields(self) -> None:
        d = self.decision()
        result = ln.apply_decision(self.root, d)
        self.assertTrue(result["written"])
        self.assertFalse(result["deduped"])
        self.assertEqual(result["seq"], 1)
        self.assertEqual(result["path"], ".gsd/_dispatch/lifecycle.jsonl")
        lines = self.dispatch_log().read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        record = json.loads(lines[0])
        self.assertEqual(set(record), set(ln.RECORD_FIELDS) | {"schema_version", "seq"})
        self.assertEqual(record["schema_version"], ln.SCHEMA_VERSION)
        self.assertEqual(record["seq"], 1)
        self.assertEqual(record["state"], "not_started")
        self.assertEqual(record["subcommand"], "discuss")
        self.assertNotIn("action", record)
        self.assertNotIn("missing_plans", record)

    def test_never_writes_under_planning(self) -> None:
        d = self.decision()
        before = tree_hash(self.root / ".planning")
        ln.apply_decision(self.root, d)
        self.assertEqual(tree_hash(self.root / ".planning"), before)

    def test_dedupe_on_last_input_hash_and_subcommand(self) -> None:
        d = self.decision()
        first = ln.apply_decision(self.root, d)
        second = ln.apply_decision(self.root, d)
        self.assertTrue(first["written"])
        self.assertFalse(second["written"])
        self.assertTrue(second["deduped"])
        self.assertEqual(second["seq"], first["seq"])
        self.assertEqual(len(self.dispatch_log().read_text().splitlines()), 1)

    def test_seq_increments_across_distinct_decisions(self) -> None:
        d1 = self.decision()
        d2 = self.decision(phase=1)
        self.assertEqual(ln.apply_decision(self.root, d1)["seq"], 1)
        self.assertEqual(ln.apply_decision(self.root, d2)["seq"], 2)
        self.assertEqual(len(self.dispatch_log().read_text().splitlines()), 2)

    def test_dedupe_compares_only_the_last_record(self) -> None:
        d1 = self.decision()
        d2 = self.decision(phase=1)
        ln.apply_decision(self.root, d1)
        ln.apply_decision(self.root, d2)
        again = ln.apply_decision(self.root, d1)
        self.assertTrue(again["written"])
        self.assertEqual(again["seq"], 3)

    def test_corrupt_lines_skipped_and_trailing_newline_added(self) -> None:
        d = self.decision()
        ln.apply_decision(self.root, d)
        log = self.dispatch_log()
        log.write_text(log.read_text().rstrip("\n") + "\n{corrupt\n", encoding="utf-8")
        d2 = self.decision(phase=1)
        result = ln.apply_decision(self.root, d2)
        self.assertTrue(result["written"])
        self.assertEqual(result["seq"], 2)
        self.assertTrue(log.read_text().endswith("\n"))

    def test_symlinked_gsd_is_refused(self) -> None:
        d = self.decision()
        outside = self.tmp / "outside"
        outside.mkdir()
        (self.root / ".gsd").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ln.ApplyRefused):
            ln.apply_decision(self.root, d)
        self.assertEqual(list(outside.iterdir()), [])

    def test_symlinked_dispatch_is_refused(self) -> None:
        d = self.decision()
        (self.root / ".gsd").mkdir()
        outside = self.tmp / "outside"
        outside.mkdir()
        (self.root / ".gsd" / "_dispatch").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ln.ApplyRefused):
            ln.apply_decision(self.root, d)
        self.assertEqual(list(outside.iterdir()), [])

    def test_symlinked_log_is_refused_and_target_untouched(self) -> None:
        d = self.decision()
        (self.root / ".gsd" / "_dispatch").mkdir(parents=True)
        target = self.tmp / "target.jsonl"
        target.write_text("original\n", encoding="utf-8")
        self.dispatch_log().symlink_to(target)
        with self.assertRaises(ln.ApplyRefused):
            ln.apply_decision(self.root, d)
        self.assertEqual(target.read_text(), "original\n")

    def test_no_temp_files_left_behind(self) -> None:
        d = self.decision()
        ln.apply_decision(self.root, d)
        dispatch = self.root / ".gsd" / "_dispatch"
        names = sorted(p.name for p in dispatch.iterdir())
        self.assertIn("lifecycle.jsonl", names)
        self.assertFalse(any(n.endswith(".tmp") for n in names))


class TestCli(LifecycleNextCase):
    def test_auto_decision_exits_0(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        proc = self.run_cli(*self.base_args)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = self.payload(proc)
        self.assertEqual(out["state"], "not_started")
        self.assertEqual(out["subcommand"], "discuss")

    def test_without_apply_nothing_is_written(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        before = tree_hash(self.root)
        proc = self.run_cli(*self.base_args)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(tree_hash(self.root), before)
        self.assertFalse(self.dispatch_log().exists())

    def test_apply_appends_then_dedupes(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        first = self.run_cli(*self.base_args, "--apply")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertTrue(self.payload(first)["apply"]["written"])
        second = self.run_cli(*self.base_args, "--apply")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertTrue(self.payload(second)["apply"]["deduped"])
        self.assertEqual(len(self.dispatch_log().read_text().splitlines()), 1)

    def test_blocked_exits_1(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state("# State\n\n## Blockers\n\n- waiting\n")
        proc = self.run_cli(*self.base_args)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(self.payload(proc)["action"], "await_hitl")

    def test_inconsistent_exits_1(self) -> None:
        self.write_roadmap([(1, False)])
        proc = self.run_cli(*self.base_args)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(self.payload(proc)["action"], "diagnose")

    def test_unknown_subcommand_exits_2(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        proc = self.run_cli(*self.base_args, "--subcommand", "nope")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        out = self.payload(proc)
        self.assertEqual(out["action"], "error")
        self.assertEqual(out["error"], "UnknownSubcommand")

    def test_unknown_phase_exits_2(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        proc = self.run_cli(*self.base_args, "--phase", "9")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertEqual(self.payload(proc)["error"], "UnknownPhase")

    def test_non_integer_phase_exits_2_via_argparse(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        proc = self.run_cli(*self.base_args, "--phase", "x")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertNotEqual(proc.stderr, "")

    def test_missing_root_exits_2(self) -> None:
        proc = self.run_cli("--registry", str(self.registry))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertIn("--root", json.loads(proc.stderr)["error"])

    def test_nonexistent_root_exits_2(self) -> None:
        proc = self.run_cli("--root", str(self.tmp / "nope"), "--registry", str(self.registry))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")

    def test_malformed_registry_exits_2(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        bad = self.tmp / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        proc = self.run_cli("--root", str(self.root), "--registry", str(bad))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("registry", json.loads(proc.stderr)["error"])

    def test_registry_missing_tools_key_exits_2(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        wrong = self.tmp / "wrong.json"
        wrong.write_text('{"no_tools": []}', encoding="utf-8")
        proc = self.run_cli("--root", str(self.root), "--registry", str(wrong))
        self.assertEqual(proc.returncode, 2)

    def test_apply_with_error_decision_writes_nothing(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        proc = self.run_cli(*self.base_args, "--subcommand", "nope", "--apply")
        self.assertEqual(proc.returncode, 2)
        self.assertFalse(self.dispatch_log().exists())

    def test_output_is_deterministic(self) -> None:
        self.write_roadmap([(1, False)])
        self.write_state()
        first = self.run_cli(*self.base_args)
        second = self.run_cli(*self.base_args)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, second.stdout)

    def test_load_registry_names_sorts_and_dedupes(self) -> None:
        reg = self.tmp / "dup.json"
        reg.write_text(
            json.dumps({"tools": [{"name": "b"}, {"name": "a"}, {"name": "b"}]}),
            encoding="utf-8",
        )
        self.assertEqual(ln.load_registry_names(reg), ["a", "b"])


class TestSelfTest(LifecycleNextCase):
    def test_self_test_exits_0(self) -> None:
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)
        self.assertIn("self-test: PASS", proc.stdout)


if __name__ == "__main__":
    unittest.main()
