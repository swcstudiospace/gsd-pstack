"""Conformance harness (Core W2(b)): the REG-01..REG-30 register replay.

Runs omp-plugin/scripts/conformance_harness.py as a subprocess against
throwaway scratch repos and asserts the whole register corpus replays
clean: every executable case PASSes against the live Python baseline,
and the two cases whose system under test lives in claude-ultrathink
(REG-19/REG-20) report NOT-RUN with their reason recorded.
"""

from __future__ import annotations

import importlib.util
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "omp-plugin" / "scripts" / "conformance_harness.py"


def load_harness() -> Any:
    spec = importlib.util.spec_from_file_location("conformance_harness_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class ConformanceHarnessTest(unittest.TestCase):
    def test_full_corpus_replays_clean(self) -> None:
        if not SCRIPT.is_file():
            self.skipTest("conformance harness not present in this tree (Bazel runfiles)")
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.json"
            proc = subprocess.Popen(
                [sys.executable, str(SCRIPT), "--self-test", "--report", str(report)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                start_new_session=True,
            )
            try:
                # Whole-corpus budget: hundreds of subprocesses (REG-04/05/06
                # alone >100). Per-call timeouts inside the harness are 30s;
                # this outer budget only bounds the sum on slow CI runners.
                # On expiry the except block sweeps descendants by
                # /proc parentage: run_cli starts each CLI call in its
                # own session, so those grandchildren are NOT in the
                # harness process group and a plain killpg(proc.pid)
                # cannot reach them.
                stdout, stderr = proc.communicate(timeout=600)
            except subprocess.TimeoutExpired:
                children: dict[int, list[int]] = {}
                try:
                    proc_entries = os.listdir("/proc")
                except OSError:
                    proc_entries = []
                for entry in proc_entries:
                    if not entry.isdigit():
                        continue
                    try:
                        stat_text = Path("/proc", entry, "stat").read_text(encoding="utf-8")
                        fields = stat_text.rsplit(")", 1)[-1].split()
                        ppid = int(fields[1])
                    except (OSError, ValueError, IndexError):
                        continue
                    children.setdefault(ppid, []).append(int(entry))
                descendants: list[int] = []
                frontier = [proc.pid]
                while frontier:
                    batch, frontier = frontier, []
                    for pid in batch:
                        for child_pid in children.get(pid, []):
                            descendants.append(child_pid)
                            frontier.append(child_pid)
                for pid in reversed(descendants):
                    try:
                        os.killpg(os.getpgid(pid), signal.SIGKILL)
                    except (ProcessLookupError, PermissionError, OSError):
                        try:
                            os.kill(pid, signal.SIGKILL)
                        except (ProcessLookupError, PermissionError, OSError):
                            pass
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError, OSError):
                    proc.kill()
                stdout, stderr = proc.communicate()
                self.fail(
                    f"conformance harness timed out after 600s (process group killed): {(stdout + stderr)[-2000:]}"
                )
            done = subprocess.CompletedProcess(proc.args, proc.returncode, stdout, stderr)
            combined = done.stdout + done.stderr
            # Preserve head (failing REG- ids print first) as well as tail.
            diag = (
                combined
                if len(combined) <= 8000
                else combined[:4000] + "\n...[truncated middle]...\n" + combined[-4000:]
            )
            self.assertEqual(done.returncode, 0, msg=diag)
            self.assertTrue(report.is_file(), msg=f"harness wrote no report (exit {done.returncode}): {diag}")
            data = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(len(data["cases"]), 30)
            statuses = {case["id"]: case["status"] for case in data["cases"]}
            self.assertEqual(set(statuses), {f"REG-{n:02d}" for n in range(1, 31)})
            reasons = {case["id"]: case.get("reason", "") for case in data["cases"]}
            for cid, status in statuses.items():
                if cid in ("REG-19", "REG-20"):
                    self.assertEqual(status, "NOT-RUN", msg=cid)
                    self.assertTrue(reasons[cid], msg=f"{cid} NOT-RUN without a reason")
                else:
                    self.assertEqual(status, "PASS", msg=f"{cid}: {status} (only REG-19/REG-20 may be NOT-RUN)")

    def test_report_creates_missing_parent_dirs(self) -> None:
        if not SCRIPT.is_file():
            self.skipTest("conformance harness not present in this tree (Bazel runfiles)")
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "nested" / "deep" / "report.json"
            done = subprocess.run(
                [sys.executable, str(SCRIPT), "--only", "REG-19", "--report", str(report)],
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
            self.assertEqual(done.returncode, 0, msg=(done.stdout + done.stderr)[-2000:])
            self.assertTrue(report.is_file())

    def test_run_cli_timeout_kills_process_group(self) -> None:
        if not SCRIPT.is_file():
            self.skipTest("conformance harness not present in this tree (Bazel runfiles)")
        harness = load_harness()
        with tempfile.TemporaryDirectory() as tmp:
            # Deterministic synchronisation, no sleep race: the child
            # (deliberately in the parent's process group, so the
            # harness killpg can reach it) writes `started`, then waits
            # for `release` before writing `ran`. The harness timeout
            # (5s, generous for interpreter startup under load) kills
            # the group; only then does this test create `release`. A
            # surviving orphan would observe it and write `ran`; a
            # killed child never can. If startup was so slow that the
            # child never spawned (`started` absent), retry once in a
            # fresh dir instead of passing vacuously. The child's
            # bounded poll also means a survivor self-terminates.
            for attempt in range(2):
                case = Path(tmp) / f"attempt{attempt}"
                case.mkdir()
                started = case / "child-started.txt"
                ran = case / "child-ran.txt"
                release = case / "release.txt"
                child = (
                    f"import time\n"
                    f"open({str(started)!r}, 'w').write('started')\n"
                    f"for _ in range(150):\n"
                    f"    import os\n"
                    f"    if os.path.exists({str(release)!r}): break\n"
                    f"    time.sleep(0.1)\n"
                    f"open({str(ran)!r}, 'w').write('ran')\n"
                )
                parent = case / "parent.py"
                parent.write_text(
                    f"import subprocess, sys, time, os\n"
                    # No start_new_session: the child must stay in the
                    # harness-run parent's process group to be killpg'd.
                    f"subprocess.Popen([sys.executable, '-c', {child!r}])\n"
                    f"for _ in range(100):\n"
                    f"    if os.path.exists({str(started)!r}): break\n"
                    f"    time.sleep(0.05)\n"
                    f"time.sleep(30)\n",
                    encoding="utf-8",
                )
                with self.assertRaises(TimeoutError):
                    harness.run_cli(parent, [], case, timeout=5)
                if not started.exists() and attempt == 0:
                    continue
                self.assertTrue(
                    started.exists(), "child never spawned before the timeout kill (startup exceeded budget)"
                )
                release.write_text("go", encoding="utf-8")
                # Poll for the child's whole remaining lifetime
                # (its poll loop ends ~15s after spawn, and spawn
                # precedes release), not a fixed 2s sleep that a
                # descheduled survivor could outwait and pass vacuously.
                deadline = time.time() + 16
                while time.time() < deadline and not ran.exists():
                    time.sleep(0.1)
                self.assertFalse(ran.exists(), "orphaned verify child survived the timeout kill")
                break

    def test_forged_source_event_finds_unique_succeeded(self) -> None:
        if not SCRIPT.is_file():
            self.skipTest("conformance harness not present in this tree (Bazel runfiles)")
        harness = load_harness()
        parsed = [
            {"type": "unit.succeeded", "event_id": "dup"},
            {"type": "run.finished", "event_id": "r1"},
            {"type": "unit.succeeded", "event_id": "dup"},
            {"type": "unit.succeeded", "event_id": "unique"},
            {"type": "note", "event_id": "n1"},
        ]
        source = harness.forged_source_event(parsed)
        self.assertIsNotNone(source)
        assert source is not None
        self.assertEqual(source["event_id"], "unique")
        self.assertIsNone(harness.forged_source_event(parsed[:3]))
        self.assertIsNone(harness.forged_source_event(parsed[1:2]))
        # Canonical form must match the reducer's dumps defaults exactly,
        # including ensure_ascii escaping (REG-18 winner derivation).
        event = {"type": "unit.succeeded", "event_id": "u:1", "note": "café ☃"}
        self.assertEqual(harness.canonical_event_json(event), json.dumps(event, sort_keys=True))
        self.assertIn("\\u", harness.canonical_event_json(event))

    def test_tree_snapshot_detects_empty_and_pruned_dirs(self) -> None:
        if not SCRIPT.is_file():
            self.skipTest("conformance harness not present in this tree (Bazel runfiles)")
        harness = load_harness()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "file.txt").write_text("x", encoding="utf-8")
            before = harness.tree_snapshot(root)
            (root / "empty").mkdir()
            after_empty = harness.tree_snapshot(root)
            self.assertNotEqual(after_empty, before)
            (root / "__pycache__").mkdir()
            (root / "__pycache__" / "mod.pyc").write_bytes(b"x")
            (root / ".git").mkdir()
            (root / ".git" / "config").write_text("x", encoding="utf-8")
            after_pruned = harness.tree_snapshot(root)
            self.assertNotEqual(after_pruned, after_empty)
            (root / "link").symlink_to(root / "file.txt")
            self.assertNotEqual(harness.tree_snapshot(root), after_pruned)

    def test_tree_snapshot_fifo_and_mtime_contract(self) -> None:
        if not SCRIPT.is_file():
            self.skipTest("conformance harness not present in this tree (Bazel runfiles)")
        import os

        harness = load_harness()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fifo = root / "fifo"
            os.mkfifo(fifo)  # snapshot must record type, not block opening it
            snap = harness.tree_snapshot(root)
            self.assertTrue(snap["fifo"].startswith("other:"))
            target = root / "f.txt"
            target.write_text("x", encoding="utf-8")
            before = harness.tree_snapshot(root)
            st = target.stat()
            os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
            # Fully-hashed entries carry no mtime: a touch with identical
            # content is not a content change (the hash is the evidence).
            self.assertEqual(harness.tree_snapshot(root), before)
            # Truncated (prefix-only) entries still record mtime.
            saved_cap = harness.SNAPSHOT_HASH_CAP_BYTES
            harness.SNAPSHOT_HASH_CAP_BYTES = 0
            try:
                truncated_before = harness.tree_snapshot(root)
                self.assertTrue(truncated_before["f.txt"].startswith("truncated:"))
                st = target.stat()
                os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
                self.assertNotEqual(harness.tree_snapshot(root), truncated_before)
            finally:
                harness.SNAPSHOT_HASH_CAP_BYTES = saved_cap

    def test_unsafe_registry_leg_rejected(self) -> None:
        if not SCRIPT.is_file():
            self.skipTest("conformance harness not present in this tree (Bazel runfiles)")
        harness = load_harness()
        for bad in (
            "/etc/passwd",
            "../../x/playbooks/y.md",
            "a/../../playbooks/y.md",
            ".",
            "a/./playbooks/y.md",
            "playbooks/",
            "a//playbooks/y.md",
        ):
            self.assertIsNone(harness.Ctx._safe_leg(bad), msg=bad)
        # A leg ending AT 'playbooks' (or with no file under it) names
        # no file: selection must skip it, planting must refuse it.
        for bad in ("playbooks", "a/playbooks", "playbooks/", "./x", "."):
            with self.assertRaises(RuntimeError, msg=bad):
                harness.Ctx._select_fixture_tool({"tools": [{"name": "t", "verification": {"playbooks": [bad]}}]})
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            (repo / "playbooks").mkdir(parents=True)
            ctx = object.__new__(harness.Ctx)
            with self.assertRaises(ValueError):
                ctx._plant_playbook(repo, "playbooks")
        with tempfile.TemporaryDirectory() as tmp:
            ctx = object.__new__(harness.Ctx)
            ctx.leg = "/etc/playbooks/passwd"
            ctx._scratch_dirs = []
            ctx.keep_scratch = False
            with self.assertRaises(ValueError):
                ctx.repo(Path(tmp), with_playbook=True)
        with self.assertRaises(RuntimeError):
            harness.Ctx._select_fixture_tool(
                {"tools": [{"name": "t", "verification": {"playbooks": ["/etc/playbooks/x"]}}]}
            )

    def test_reg25_unsafe_second_leg_not_planted(self) -> None:
        if not SCRIPT.is_file():
            self.skipTest("conformance harness not present in this tree (Bazel runfiles)")
        harness = load_harness()
        if not harness.REGISTRY_PATH.is_file():
            self.skipTest("conformance registry not present in this tree (Bazel runfiles)")
        registry = json.loads(harness.REGISTRY_PATH.read_text(encoding="utf-8"))
        tool, leg = harness.Ctx._select_fixture_tool(registry)
        with tempfile.TemporaryDirectory() as tmp:
            escape = Path(tmp) / "escape" / "playbooks" / "evil.md"
            ctx = object.__new__(harness.Ctx)
            ctx.tool, ctx.leg = tool, leg
            ctx.registry = {
                "tools": [
                    {"name": tool, "verification": {"playbooks": [leg]}},
                    {"name": "zz-unsafe", "verification": {"playbooks": [str(escape)]}},
                ]
            }
            ctx._scratch_dirs = []
            ctx.keep_scratch = False
            ctx._modules = {}
            result = harness.CaseResult("REG-25", "FAIL")
            try:
                harness.reg_25(ctx, harness.Tester(result))
            finally:
                ctx.cleanup()
            self.assertTrue(result.failures, "REG-25 accepted an absolute second registry leg")
            self.assertFalse(escape.exists(), "REG-25 wrote the second fixture outside the scratch repo")

    def test_reg25_shared_leg_not_replanted(self) -> None:
        # ctx.repo(with_playbook=True) already plants ctx.leg; a second
        # tool sharing that leg (here via a "./" spelling) must not be
        # re-planted into an O_EXCL "already exists" false failure.
        # fanout is stubbed: this pins the plant step, not CLI binding
        # against the real registry (whose second-tool leg differs).
        if not SCRIPT.is_file():
            self.skipTest("conformance harness not present in this tree (Bazel runfiles)")
        harness = load_harness()
        if not harness.REGISTRY_PATH.is_file():
            self.skipTest("conformance registry not present in this tree (Bazel runfiles)")
        registry = json.loads(harness.REGISTRY_PATH.read_text(encoding="utf-8"))
        tool, leg = harness.Ctx._select_fixture_tool(registry)
        second_name = next(
            str(t["name"])
            for t in harness.Ctx._sorted_tools(registry.get("tools"))
            if len((t.get("verification") or {}).get("playbooks") or []) == 1 and str(t["name"]) != tool
        )
        with tempfile.TemporaryDirectory():
            ctx = object.__new__(harness.Ctx)
            ctx.tool, ctx.leg = tool, leg
            ctx.registry = {
                "tools": [
                    {"name": tool, "verification": {"playbooks": [leg]}},
                    {"name": second_name, "verification": {"playbooks": ["./" + leg]}},
                ]
            }
            ctx._scratch_dirs = []
            ctx.keep_scratch = False
            ctx._modules = {}
            ctx.fanout = lambda repo, *args: harness.Proc(0, "{}\n", "")
            result = harness.CaseResult("REG-25", "FAIL")
            try:
                harness.reg_25(ctx, harness.Tester(result))
            finally:
                ctx.cleanup()
            self.assertFalse(result.failures, msg=str(result.failures))

    def test_load_module_failure_unregisters_partial_module(self) -> None:
        if not SCRIPT.is_file():
            self.skipTest("conformance harness not present in this tree (Bazel runfiles)")
        harness = load_harness()
        name = "conformance_bad_probe"
        sys.modules.pop(name, None)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / f"{name}.py"
            path.write_text("raise RuntimeError('boom')\n", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                harness.load_module(name, path)
            self.assertNotIn(name, sys.modules)
            path.write_text("VALUE = 1\n", encoding="utf-8")
            try:
                module = harness.load_module(name, path)
                self.assertEqual(module.VALUE, 1)
                self.assertIs(sys.modules[name], module)
            finally:
                sys.modules.pop(name, None)

    def test_reg15_restores_transitions_in_place(self) -> None:
        if not SCRIPT.is_file():
            self.skipTest("conformance harness not present in this tree (Bazel runfiles)")
        harness = load_harness()
        saved = {n: sys.modules.get(n) for n in ("runner", "lifecycle_fsm")}
        try:
            ctx = object.__new__(harness.Ctx)
            ctx._modules = {}
            sys.modules.pop("runner", None)
            sys.modules.pop("lifecycle_fsm", None)
            runner_mod = ctx.module("runner")
            canonical_table = runner_mod.TRANSITIONS
            nested_before = dict(canonical_table)
            consumer = ModuleType("consumer_probe_reg15")
            consumer.TRANSITIONS = canonical_table  # type: ignore[attr-defined]
            result = harness.CaseResult("REG-15", "FAIL")
            harness.reg_15(ctx, harness.Tester(result))
            self.assertFalse(result.failures, msg=str(result.failures))
            self.assertIs(runner_mod.TRANSITIONS, canonical_table)
            self.assertIs(consumer.TRANSITIONS, canonical_table)
            self.assertEqual(consumer.TRANSITIONS, harness.TRANSITIONS)
            # Nested values keep identity too, not just the top-level dict.
            for key, value in nested_before.items():
                self.assertIs(consumer.TRANSITIONS[key], value, msg=key)
        finally:
            for mod_name, previous in saved.items():
                if previous is None:
                    sys.modules.pop(mod_name, None)
                else:
                    sys.modules[mod_name] = previous

    def test_load_module_and_run_cli_write_no_bytecode(self) -> None:
        if not SCRIPT.is_file():
            self.skipTest("conformance harness not present in this tree (Bazel runfiles)")
        harness = load_harness()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bytecode_helper_probe.py").write_text("VALUE = 1\n", encoding="utf-8")
            script = root / "bytecode_main_probe.py"
            script.write_text(
                "import os, sys\n"
                "sys.path.insert(0, os.path.dirname(__file__))\n"
                "import bytecode_helper_probe\n"
                "print(bytecode_helper_probe.VALUE)\n"
                "print(sys.dont_write_bytecode)\n"
                "print(os.environ.get('PYTHONDONTWRITEBYTECODE'))\n",
                encoding="utf-8",
            )
            proc = harness.run_cli(script, [], root)
            self.assertEqual(proc.code, 0, msg=proc.err)
            self.assertEqual(proc.out.split(), ["1", "True", "1"])
            self.assertFalse((root / "__pycache__").exists())
            name = "bytecode_load_probe"
            sys.modules.pop(name, None)
            path = root / f"{name}.py"
            path.write_text("VALUE = 2\n", encoding="utf-8")
            before = sys.dont_write_bytecode
            try:
                self.assertEqual(harness.load_module(name, path).VALUE, 2)
            finally:
                sys.modules.pop(name, None)
            self.assertEqual(sys.dont_write_bytecode, before)
            self.assertFalse((root / "__pycache__").exists())

    def test_ctx_module_cache_hit_reregisters_and_reg15_keeps_runner(self) -> None:
        if not SCRIPT.is_file():
            self.skipTest("conformance harness not present in this tree (Bazel runfiles)")
        harness = load_harness()
        saved = {n: sys.modules.get(n) for n in ("runner", "lifecycle_fsm")}
        try:
            ctx = object.__new__(harness.Ctx)
            ctx._modules = {}
            sys.modules.pop("runner", None)
            sys.modules.pop("lifecycle_fsm", None)
            runner_mod = ctx.module("runner")
            # Cache-hit after registration is lost must re-register.
            sys.modules.pop("runner", None)
            self.assertIs(ctx.module("runner"), runner_mod)
            self.assertIs(sys.modules.get("runner"), runner_mod)
            # REG-15 cleanup must not lose the canonical registration.
            sys.modules.pop("runner", None)
            result = harness.CaseResult("REG-15", "FAIL")
            harness.reg_15(ctx, harness.Tester(result))
            self.assertFalse(result.failures, msg=str(result.failures))
            self.assertIs(sys.modules.get("runner"), runner_mod)
        finally:
            for mod_name, previous in saved.items():
                if previous is None:
                    sys.modules.pop(mod_name, None)
                else:
                    sys.modules[mod_name] = previous

    def test_merge_partial_cumulative_and_incremental(self) -> None:
        if not SCRIPT.is_file():
            self.skipTest("conformance harness not present in this tree (Bazel runfiles)")
        harness = load_harness()
        m = harness._merge_partial
        self.assertEqual(m("hello\n", "hello\nworld\n"), "hello\nworld\n")  # cumulative
        self.assertEqual(m("hello\nworld\n", "hello\n"), "hello\nworld\n")  # covered
        self.assertEqual(m("x\n", "x\n"), "x\n")
        # Fresh chunk that is a substring of accumulated must NOT be dropped.
        self.assertEqual(m("abcabc\n", "abc\n"), "abcabc\nabc\n")
        self.assertEqual(m("", "a"), "a")
        self.assertEqual(m("a", ""), "a")

    def test_tree_snapshot_truncation_at_and_over_cap(self) -> None:
        if not SCRIPT.is_file():
            self.skipTest("conformance harness not present in this tree (Bazel runfiles)")
        harness = load_harness()
        saved = harness.SNAPSHOT_HASH_CAP_BYTES
        harness.SNAPSHOT_HASH_CAP_BYTES = 4
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                p = root / "f.bin"
                p.write_bytes(b"1234")
                self.assertFalse(
                    harness.tree_snapshot(root)["f.bin"].startswith("truncated:"),
                    "exactly-at-cap must not be truncated",
                )
                p.write_bytes(b"12345")
                self.assertTrue(
                    harness.tree_snapshot(root)["f.bin"].startswith("truncated:"), "over-cap must be truncated"
                )
        finally:
            harness.SNAPSHOT_HASH_CAP_BYTES = saved

    def test_plant_playbook_rejects_symlinked_parent(self) -> None:
        if not SCRIPT.is_file():
            self.skipTest("conformance harness not present in this tree (Bazel runfiles)")
        harness = load_harness()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = base / "repo"
            outside = base / "outside"
            repo.mkdir()
            outside.mkdir()
            (repo / "playbooks").symlink_to(outside, target_is_directory=True)
            ctx = object.__new__(harness.Ctx)
            with self.assertRaises(ValueError):
                ctx._plant_playbook(repo, "playbooks/fix.md")
            self.assertFalse((outside / "fix.md").exists())

    def test_ctx_module_rebinds_from_import_reference(self) -> None:
        if not SCRIPT.is_file():
            self.skipTest("conformance harness not present in this tree (Bazel runfiles)")
        harness = load_harness()
        saved = sys.modules.get("runner")
        forked_table = {"done": ("stale",)}
        purged = ModuleType("runner")
        purged.TRANSITIONS = forked_table  # type: ignore[attr-defined]
        consumer = ModuleType("consumer_probe")
        consumer.TRANSITIONS = forked_table  # type: ignore[attr-defined]
        consumer.runner = purged  # type: ignore[attr-defined]
        try:
            sys.modules["runner"] = purged
            ctx = object.__new__(harness.Ctx)
            ctx._modules = {"consumer_probe": consumer}
            canonical = ctx.module("runner")
            self.assertIsNot(canonical, purged)
            self.assertIs(consumer.runner, canonical)
            self.assertIs(consumer.TRANSITIONS, canonical.TRANSITIONS)
            self.assertIs(sys.modules.get("runner"), canonical)
        finally:
            if saved is None:
                sys.modules.pop("runner", None)
            else:
                sys.modules["runner"] = saved

    def test_sorted_tools_rejects_nameless_entry(self) -> None:
        if not SCRIPT.is_file():
            self.skipTest("conformance harness not present in this tree (Bazel runfiles)")
        harness = load_harness()
        with self.assertRaisesRegex(RuntimeError, "missing/invalid 'name'"):
            harness.Ctx._sorted_tools([{"name": "a"}, {"verification": {}}])
        with self.assertRaisesRegex(RuntimeError, "missing/invalid 'name'"):
            harness.Ctx._select_fixture_tool({"tools": [{"verification": {"playbooks": ["playbooks/x.md"]}}]})

    def test_main_rejects_unknown_only_mixed_with_valid(self) -> None:
        if not SCRIPT.is_file():
            self.skipTest("conformance harness not present in this tree (Bazel runfiles)")
        harness = load_harness()
        self.assertEqual(harness.main(["--only", "REG-19", "--only", "REG-99"]), 2)


if __name__ == "__main__":
    unittest.main()
