"""PR/merge module (v18 phase 77): evaluate, bypass, body, ensure_pr, merge_pr."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Iterable
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "omp-plugin" / "scripts" / "pr_merge.py"
spec = importlib.util.spec_from_file_location("pr_merge_ut", SCRIPT)
assert spec is not None and spec.loader is not None
pm = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = pm
spec.loader.exec_module(pm)

HEAD = "a" * 40
OTHER_HEAD = "b" * 40
REF = "feat/v18-74-demo"
MUSE = pm.MUSE_CHECK
REQUIRED = ["foundation", MUSE]


def make_pr(**over: object) -> dict[str, Any]:
    base = {"number": 7, "head_ref": REF, "head_sha": HEAD,
            "mergeable": True, "merge_state_status": "CLEAN"}
    base.update(over)
    return base


def run(ctx: str, state: str="success", head: str=HEAD) -> dict[str, str]:
    return {"context": ctx, "state": state, "head_sha": head}


def make_muse(**over: object) -> dict[str, Any]:
    base = {"score": 5, "head_sha": HEAD, "comments_open": 0, "armed": True}
    base.update(over)
    return base


def make_bypass(**over: object) -> dict[str, Any]:
    base: dict[str, Any] = {"type": pm.BYPASS_TYPE, "check": MUSE, "scope": f"branch:{REF}",
            "authorised_by": "owner", "recorded_at": "2026-12-19T00:00:00+00:00",
            "reason": "Muse quota exhausted; owner authorised"}
    base.update(over)
    return base


def codes(decision: dict[str, Any]) -> list[str]:
    return [b["code"] for b in decision["blockers"]]


class FakeClient:
    def __init__(self, existing: dict[str, Any] | None = None) -> None:
        self.existing = existing
        self.created = 0
        self.created_args: tuple[str, str, str, str] | None = None
        self.merged_with: tuple[int, str, str] | None = None
        self.merge_error: Exception | None = None
        self.pr = make_pr()
        self.checks = [run("foundation"), run(MUSE)]
        self.muse: dict[str, Any] | None = make_muse()
        self.hitl: list[str] = []

    def find_pr(self, head_ref: str) -> dict[str, Any] | None:
        if self.existing is not None and self.existing.get("head_ref") == head_ref:
            return self.existing
        return None

    def create_pr(self, head_ref: str, base: str, title: str, body: str) -> dict[str, Any]:
        self.created += 1
        self.created_args = (head_ref, base, title, body)
        return {"number": 7, "head_ref": head_ref, "head_sha": HEAD,
                "url": "https://example.invalid/pr/7"}

    def pr_state(self, number: int) -> dict[str, Any]:
        return self.pr

    def check_runs(self, number: int) -> list[dict[str, str]]:
        return self.checks

    def muse_review(self, number: int) -> dict[str, Any] | None:
        return self.muse

    def open_hitl(self) -> list[str]:
        return self.hitl

    def merge(self, number: int, head_sha: str, method: str) -> dict[str, str]:
        if self.merge_error is not None:
            raise self.merge_error
        self.merged_with = (number, head_sha, method)
        return {"merge_commit": "c" * 40}


class FakeGuard:
    def __init__(self) -> None:
        self.required: list[str] = list(REQUIRED)
        self.relax_calls: list[tuple[str, str]] = []
        self.restore_calls: list[tuple[str, ...]] = []

    def snapshot(self) -> tuple[str, ...]:
        return tuple(self.required)

    def relax(self, check: str, scope: str) -> tuple[str, ...]:
        self.relax_calls.append((check, scope))
        saved = tuple(self.required)
        self.required = [c for c in self.required if c != check]
        return saved

    def restore(self, saved: Iterable[str]) -> None:
        self.restore_calls.append(tuple(saved))
        self.required = list(saved)


class BranchTests(unittest.TestCase):
    def test_branch_name_deterministic_and_validated(self) -> None:
        self.assertEqual(pm.branch_name("v18", "74-demo"), "feat/v18-74-demo")
        with self.assertRaises(pm.PRMergeError):
            pm.branch_name("Bad Key", "74-demo")
        with self.assertRaises(pm.PRMergeError):
            pm.branch_name("v18", "x" * 80)


class EvaluateTests(unittest.TestCase):
    def test_happy_path(self) -> None:
        d = pm.evaluate(make_pr(), REQUIRED, [run("foundation"), run(MUSE)],
                        make_muse(), None, [])
        self.assertTrue(d["eligible"])
        self.assertEqual(d["blockers"], [])
        self.assertFalse(d["bypass_applied"])

    def test_required_check_red_and_pending(self) -> None:
        d = pm.evaluate(make_pr(), REQUIRED,
                        [run("foundation", "failure"), run(MUSE)], make_muse(), None, [])
        self.assertIn("required_check_red:foundation:failure", codes(d))
        d = pm.evaluate(make_pr(), REQUIRED,
                        [run("foundation", "pending"), run(MUSE)], make_muse(), None, [])
        self.assertIn("required_check_red:foundation:pending", codes(d))

    def test_required_check_must_be_on_head_sha(self) -> None:
        d = pm.evaluate(make_pr(), REQUIRED,
                        [run("foundation", "success", OTHER_HEAD), run(MUSE)],
                        make_muse(), None, [])
        self.assertIn("required_check_missing:foundation", codes(d))
        self.assertIn("found on", d["blockers"][0]["detail"])

    def test_merge_conflict(self) -> None:
        d = pm.evaluate(make_pr(mergeable=False), REQUIRED,
                        [run("foundation"), run(MUSE)], make_muse(), None, [])
        self.assertIn("merge_conflict", codes(d))
        d = pm.evaluate(make_pr(merge_state_status="CONFLICTING"), REQUIRED,
                        [run("foundation"), run(MUSE)], make_muse(), None, [])
        self.assertIn("merge_conflict", codes(d))

    def test_hitl_open_blocks(self) -> None:
        d = pm.evaluate(make_pr(), REQUIRED, [run("foundation"), run(MUSE)],
                        make_muse(), None, ["b1", "a2"])
        self.assertIn("hitl_open", codes(d))
        self.assertIn("a2, b1", d["blockers"][0]["detail"])

    def test_muse_rules(self) -> None:
        base_checks = [run("foundation"), run(MUSE)]
        self.assertIn("muse_unverified",
                      codes(pm.evaluate(make_pr(), REQUIRED, base_checks, None, None, [])))
        self.assertIn("muse_below_5",
                      codes(pm.evaluate(make_pr(), REQUIRED, base_checks,
                                        make_muse(score=4), None, [])))
        self.assertIn("muse_stale_head",
                      codes(pm.evaluate(make_pr(), REQUIRED, base_checks,
                                        make_muse(head_sha=OTHER_HEAD), None, [])))
        self.assertIn("muse_open_comments",
                      codes(pm.evaluate(make_pr(), REQUIRED, base_checks,
                                        make_muse(comments_open=1), None, [])))
        self.assertIn("muse_not_armed",
                      codes(pm.evaluate(make_pr(), REQUIRED, base_checks,
                                        make_muse(armed=False), None, [])))

    def test_invalid_head_sha_and_missing_head_ref_block(self) -> None:
        checks = [run("foundation"), run(MUSE)]
        d = pm.evaluate(make_pr(head_sha=None), REQUIRED, checks, make_muse(),
                        None, [])
        self.assertIn("pr_head_sha_invalid", codes(d))
        d = pm.evaluate(make_pr(head_sha="abc"), REQUIRED, checks, make_muse(),
                        None, [])
        self.assertIn("pr_head_sha_invalid", codes(d))
        d = pm.evaluate(make_pr(head_ref=None), REQUIRED, checks, make_muse(),
                        make_bypass(scope="branch:None"), [])
        self.assertIn("bypass_invalid", codes(d))
        self.assertFalse(d["bypass_applied"])

    def test_muse_comments_and_armed_must_be_well_formed(self) -> None:
        checks = [run("foundation"), run(MUSE)]
        muse = make_muse()
        muse.pop("comments_open")
        self.assertIn("muse_invalid",
                      codes(pm.evaluate(make_pr(), REQUIRED, checks, muse, None, [])))
        self.assertIn("muse_invalid",
                      codes(pm.evaluate(make_pr(), REQUIRED, checks,
                                        make_muse(comments_open=True), None, [])))
        muse = make_muse()
        muse.pop("armed")
        self.assertIn("muse_not_armed",
                      codes(pm.evaluate(make_pr(), REQUIRED, checks, muse, None, [])))


class RequiredChecksTests(unittest.TestCase):
    def test_missing_or_malformed_required_checks_never_eligible(self) -> None:
        for required in (None, [], (), [""], [1], True, "foundation"):
            with self.subTest(required=required):
                decision = pm.evaluate(make_pr(), required, [], make_muse(), None, [])
                self.assertFalse(decision["eligible"])
                self.assertEqual(codes(decision), ["required_checks_missing"])


class BypassTests(unittest.TestCase):
    def test_valid_bypass_excludes_only_the_muse_check(self) -> None:
        checks = [run("foundation"), run(MUSE, "cancelled")]
        d = pm.evaluate(make_pr(), REQUIRED, checks, None, make_bypass(), [])
        self.assertTrue(d["eligible"], d)
        self.assertTrue(d["bypass_applied"])
        self.assertTrue(pm.bypass_applies(make_bypass(), make_pr(), REQUIRED))
        self.assertFalse(pm.bypass_applies(None, make_pr(), REQUIRED))

    def test_invalid_bypass_never_weakens_the_gate(self) -> None:
        cases = {
            "scope": make_bypass(scope="branch:other"),
            "check": make_bypass(check="foundation"),
            "type": make_bypass(type="other"),
            "authorised": make_bypass(authorised_by=""),
            "recorded": make_bypass(recorded_at=""),
            "reason": make_bypass(reason=""),
        }
        checks = [run("foundation", "success"), run(MUSE, "cancelled")]
        for name, bypass in cases.items():
            with self.subTest(case=name):
                d = pm.evaluate(make_pr(), REQUIRED, checks, None, bypass, [])
                self.assertFalse(d["eligible"])
                self.assertFalse(d["bypass_applied"])
                self.assertIn("bypass_invalid", codes(d))
                self.assertTrue(any("bypass" in b["detail"] for b in d["blockers"]))
        d = pm.evaluate(make_pr(), ["foundation"], [run("foundation")], None,
                        make_bypass(), [])
        self.assertIn("bypass_invalid", codes(d))


class BodyTests(unittest.TestCase):
    def spec(self, **over: object) -> dict[str, Any]:
        base: dict[str, Any] = {
            "milestone": "v18", "phase": "74-demo", "title": "Phase 74",
            "summary": "Agentic verification gate.",
            "linear_issue": "SPE-51966",
            "linear_sub_issues": ["SPE-51975"],
            "verification": [{"claim_id": "V-01", "verdict": "pass",
                              "evidence_id": "VE-74-demo-V-01-a1"}],
            "hitl_answers": [{"key": "abc123", "statement": "Which?",
                              "option": "keep"}],
            "muse": {"score": 5, "head_sha": HEAD},
            "bypass": None, "known_gaps": "none",
        }
        base.update(over)
        return base

    def test_body_sections_and_determinism(self) -> None:
        body = pm.render_pr_body(self.spec())
        self.assertEqual(body, pm.render_pr_body(self.spec()))
        self.assertIn("Fixes SPE-51966", body)
        self.assertIn("SPE-51975", body)
        self.assertIn("VE-74-demo-V-01-a1", body)
        self.assertIn("abc123", body)
        self.assertIn("keep", body)
        self.assertIn("Muse 5/5", body)
        self.assertIn("## Verification", body)
        self.assertIn("## HITL answers", body)

    def test_bypass_is_rendered(self) -> None:
        body = pm.render_pr_body(self.spec(bypass=make_bypass()))
        self.assertIn("Muse Code Review bypassed", body)
        self.assertIn("Ultrathink Muse Review", body)
        self.assertIn(f"branch:{REF}", body)
        self.assertIn("authorised by owner", body)
        self.assertNotIn("Muse 5/5", body)

    def test_tokens_are_redacted(self) -> None:
        token = "ghp_" + "abcdefghijklmnop1234567890"
        body = pm.render_pr_body(self.spec(title="fix " + token,
                                            summary="Bearer abcdefgh12345678",
                                            known_gaps="sk-" + "abcdefgh12345678"))
        self.assertNotIn(token, body)
        self.assertIn("[REDACTED]", body)

    def test_redact_word_boundary_and_gh_prefixes(self) -> None:
        self.assertEqual(pm.redact("task-12345678"), "task-12345678")
        self.assertEqual(pm.redact("gho_" + "abcdefgh1234"), "[REDACTED]")
        self.assertEqual(pm.redact("sk-" + "abcdefgh1234"), "[REDACTED]")
        # A removed diff line puts a hyphen right before the fragment.
        self.assertEqual(pm.redact("-sk-" + "abcdefgh1234"), "-[REDACTED]")

    def test_non_dict_body_items_do_not_crash(self) -> None:
        body = pm.render_pr_body(self.spec(verification=["bogus"],
                                           hitl_answers=[None]))
        self.assertIn("## Verification", body)
        self.assertIn("## HITL answers", body)


class EnsurePrTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_create_then_adopt_existing(self) -> None:
        client = FakeClient()
        state = pm.load_state(self.root, "74-demo")
        code, out = pm.ensure_pr(self.root, "74-demo", state, client,
                                 milestone_key="v18", title="t", body="b")
        self.assertEqual(code, pm.EXIT_OK)
        self.assertTrue(out["created"])
        self.assertEqual(client.created, 1)
        assert client.created_args is not None
        self.assertEqual(client.created_args[0], REF)
        saved = pm.load_state(self.root, "74-demo")
        self.assertEqual(saved["pr_number"], 7)
        self.assertEqual(saved["branch"], REF)
        client2 = FakeClient(existing={"number": 7, "head_ref": REF,
                                       "head_sha": HEAD,
                                       "url": "https://example.invalid/pr/7"})
        code, out = pm.ensure_pr(self.root, "74-demo", saved, client2,
                                 milestone_key="v18", title="t", body="b")
        self.assertEqual(code, pm.EXIT_OK)
        self.assertFalse(out["created"])
        self.assertEqual(client2.created, 0)


class MergePrTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.client = FakeClient()
        state = pm.load_state(self.root, "74-demo")
        _, out = pm.ensure_pr(self.root, "74-demo", state, self.client,
                              milestone_key="v18", title="t", body="b")
        self.state = out["state"]

    def audit(self) -> list[dict[str, Any]]:
        path = self.root / ".gsd" / "_pr" / "audit.jsonl"
        return [json.loads(line) for line in
                path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def test_happy_path_merges_with_bound_head_sha(self) -> None:
        guard = FakeGuard()
        code, out = pm.merge_pr(self.root, "74-demo", self.state, self.client,
                                guard, required_checks=REQUIRED)
        self.assertEqual(code, pm.EXIT_OK)
        self.assertTrue(out["eligible"])
        self.assertFalse(out["bypass_applied"])
        self.assertEqual(self.client.merged_with, (7, HEAD, "squash"))
        audit = self.audit()
        self.assertEqual(audit[-1]["kind"], "merged")
        self.assertFalse(audit[-1]["bypass_applied"])
        saved = pm.load_state(self.root, "74-demo")
        self.assertTrue(saved["merged"])
        self.assertEqual(saved["merge_commit"], "c" * 40)

    def test_red_check_refuses_without_merging(self) -> None:
        self.client.checks = [run("foundation", "failure"), run(MUSE)]
        guard = FakeGuard()
        code, out = pm.merge_pr(self.root, "74-demo", self.state, self.client,
                                guard, required_checks=REQUIRED)
        self.assertEqual(code, pm.EXIT_REFUSED)
        self.assertIsNone(self.client.merged_with)
        audit = self.audit()
        self.assertEqual(audit[-1]["kind"], "merge_refused")
        self.assertIn("required_check_red:foundation:failure",
                      [b["code"] for b in audit[-1]["blockers"]])
        self.assertFalse(pm.load_state(self.root, "74-demo")["merged"])

    def test_bypass_relaxes_restores_and_is_audited(self) -> None:
        self.client.checks = [run("foundation"), run(MUSE, "cancelled")]
        self.client.muse = None
        guard = FakeGuard()
        code, out = pm.merge_pr(self.root, "74-demo", self.state, self.client,
                                guard, required_checks=REQUIRED,
                                bypass=make_bypass())
        self.assertEqual(code, pm.EXIT_OK)
        self.assertTrue(out["bypass_applied"])
        self.assertTrue(out["restore_ok"])
        self.assertEqual(guard.relax_calls, [(MUSE, f"branch:{REF}")])
        self.assertEqual(guard.restore_calls, [tuple(REQUIRED)])
        self.assertEqual(guard.required, REQUIRED)
        audit = self.audit()[-1]
        self.assertTrue(audit["bypass_applied"])
        self.assertTrue(audit["restore_ok"])
        self.assertEqual(audit["bypass"]["check"], MUSE)
        self.assertEqual(self.client.merged_with, (7, HEAD, "squash"))

    def test_bypass_restored_when_merge_raises(self) -> None:
        self.client.checks = [run("foundation"), run(MUSE, "cancelled")]
        self.client.muse = None
        self.client.merge_error = RuntimeError("boom")
        guard = FakeGuard()
        with self.assertRaises(RuntimeError):
            pm.merge_pr(self.root, "74-demo", self.state, self.client, guard,
                        required_checks=REQUIRED, bypass=make_bypass())
        self.assertEqual(guard.restore_calls, [tuple(REQUIRED)])
        self.assertEqual(guard.required, REQUIRED)
        self.assertFalse(pm.load_state(self.root, "74-demo")["merged"])

    def test_second_merge_is_refused_as_already_merged(self) -> None:
        guard = FakeGuard()
        code, _ = pm.merge_pr(self.root, "74-demo", self.state, self.client,
                              guard, required_checks=REQUIRED)
        self.assertEqual(code, pm.EXIT_OK)
        code, out = pm.merge_pr(self.root, "74-demo",
                                pm.load_state(self.root, "74-demo"),
                                self.client, guard, required_checks=REQUIRED)
        self.assertEqual(code, pm.EXIT_REFUSED)
        self.assertIn("already_merged", [b["code"] for b in out["blockers"]])
        merged_lines = [r for r in self.audit() if r["kind"] == "merged"]
        self.assertEqual(len(merged_lines), 1)

    def test_restore_failure_returns_refused(self) -> None:
        self.client.checks = [run("foundation"), run(MUSE, "cancelled")]
        self.client.muse = None

        class LazyGuard(FakeGuard):
            def restore(self, saved: Iterable[str]) -> None:
                self.restore_calls.append(tuple(saved))

        guard = LazyGuard()
        code, out = pm.merge_pr(self.root, "74-demo", self.state, self.client,
                                guard, required_checks=REQUIRED,
                                bypass=make_bypass())
        self.assertEqual(code, pm.EXIT_REFUSED)
        self.assertFalse(out["restore_ok"])
        self.assertIn("restore_failed", [b["code"] for b in out["blockers"]])
        self.assertTrue(pm.load_state(self.root, "74-demo")["merged"])


class ProtectionRecoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.client = FakeClient()
        self.client.checks = [run("foundation"), run(MUSE, "cancelled")]
        self.client.muse = None
        state = pm.load_state(self.root, "74-demo")
        _, out = pm.ensure_pr(self.root, "74-demo", state, self.client,
                              milestone_key="v18", title="t", body="b")
        self.state = out["state"]

        class DeadGuard(FakeGuard):
            def restore(self, saved: Iterable[str]) -> None:
                raise RuntimeError("process lost the API")

        self.guard = DeadGuard()
        with self.assertRaises(RuntimeError):
            pm.merge_pr(self.root, "74-demo", self.state, self.client, self.guard,
                        required_checks=REQUIRED, bypass=make_bypass())

    def test_a_later_run_restores_protection_left_relaxed(self) -> None:
        fresh = FakeGuard()
        fresh.required = list(self.guard.required)
        self.assertEqual(pm.recover_protection(self.root, fresh), [])
        self.assertEqual(fresh.required, REQUIRED)
        self.assertEqual(pm.open_intents(self.root), [])

    def test_merge_is_refused_while_protection_stays_relaxed(self) -> None:
        code, out = pm.merge_pr(self.root, "74-demo", self.state, self.client,
                                self.guard, required_checks=REQUIRED,
                                bypass=make_bypass())
        self.assertEqual(code, pm.EXIT_REFUSED)
        self.assertEqual([b["code"] for b in out["blockers"]],
                         ["protection_unrestored"])


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(SCRIPT), *args],
                              capture_output=True, text=True, check=False)

    def test_branch_cli(self) -> None:
        proc = self.run_cli("branch", "--milestone", "v18", "--phase", "74-demo")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout.strip(), "feat/v18-74-demo")
        proc = self.run_cli("branch", "--milestone", "Bad Key", "--phase", "74-demo")
        self.assertEqual(proc.returncode, 2)

    def test_evaluate_cli_exit_codes(self) -> None:
        snapshot = {"pr": make_pr(), "required_checks": REQUIRED,
                    "check_runs": [run("foundation"), run(MUSE)],
                    "muse": make_muse(), "bypass": None, "hitl_open": []}
        infile = self.root / "snapshot.json"
        infile.write_text(json.dumps(snapshot), encoding="utf-8")
        proc = self.run_cli("evaluate", "--input", str(infile))
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertTrue(json.loads(proc.stdout)["eligible"])
        snapshot["hitl_open"] = ["q1"]
        infile.write_text(json.dumps(snapshot), encoding="utf-8")
        proc = self.run_cli("evaluate", "--input", str(infile))
        self.assertEqual(proc.returncode, 1)
        self.assertFalse(json.loads(proc.stdout)["eligible"])
        proc = self.run_cli("evaluate", "--input", str(self.root / "missing.json"))
        self.assertEqual(proc.returncode, 2)

    def test_evaluate_cli_separates_bad_input_from_refusal(self) -> None:
        base = {"pr": make_pr(), "required_checks": REQUIRED,
                "check_runs": [run("foundation"), run(MUSE)], "muse": make_muse()}
        infile = self.root / "snapshot.json"
        for key in ("required_checks", "check_runs", "hitl_open"):
            for bad in (True, 0, "x"):
                with self.subTest(key=key, bad=bad):
                    infile.write_text(json.dumps({**base, key: bad}), encoding="utf-8")
                    proc = self.run_cli("evaluate", "--input", str(infile))
                    self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        del base["required_checks"]
        infile.write_text(json.dumps(base), encoding="utf-8")
        proc = self.run_cli("evaluate", "--input", str(infile))
        self.assertEqual(proc.returncode, 1, proc.stdout)

    def test_body_cli_and_self_test(self) -> None:
        spec_file = self.root / "spec.json"
        spec_file.write_text(json.dumps({
            "title": "Phase 74", "linear_issue": "SPE-51966",
            "bypass": make_bypass(), "verification": [], "hitl_answers": []}),
            encoding="utf-8")
        proc = self.run_cli("body", "--input", str(spec_file))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        body = json.loads(proc.stdout)["body"]
        self.assertIn("Fixes SPE-51966", body)
        self.assertIn("Muse Code Review bypassed", body)
        proc = self.run_cli("--self-test")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("ok", proc.stdout)


if __name__ == "__main__":
    unittest.main()
