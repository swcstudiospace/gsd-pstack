#!/usr/bin/env python3
"""Differential conformance harness for the Core lifecycle register (W2(b)).

Purpose
    Replay the register edge-case corpus REG-01..REG-30 (designed in the
    Core Continuum / Rust / Rattle programme's W1(b) record,
    SPIKE-AND-CENSUS-B section 2) against the live Python surfaces of
    this repo -- the runner CLI (``runner.py``), the phase-gate CLI
    (``agentic_verify.py``), the fan-out CLI (``fanout_dispatch.py``) and
    the in-process mirrors (``lifecycle_fsm.py``, ``dispatch_events.py``)
    -- and diff every observed outcome against an expectation model
    encoded from the register design, not from the code under test. Any
    divergence is a FAIL with expected-vs-observed recorded; nothing is
    silently skipped. Cases whose system under test lives outside this
    repo (REG-19/REG-20: the claude-ultrathink review loop and its
    findings-return path) report NOT-RUN with the reason, never a quiet
    pass.

    The harness complements ``lifecycle_fsm.py --self-test`` (which
    exercises the transition table over fixtures in-process): this
    harness drives the deployed CLI surfaces end to end -- argument
    parsing, exit codes, JSON payloads, on-disk records -- including the
    verdict gate, corrupt records, concurrency, idempotency and the
    phase gate. W3's Rust twin and W4's identity gate replay this same
    corpus.

Scratch discipline
    Every case runs in its own throwaway directory tree; no case writes
    into this repo. Fan-out cases plant the fixture tool's real playbook
    file at its registry path inside the scratch repo, because binding
    requires the workbook to resolve there.

Usage
    conformance_harness.py [--self-test] [--only REG-04 ...]
                           [--report PATH] [--keep-scratch]

    ``--self-test`` runs the full corpus (the CI entry point). Exit
    codes: 0 = no case failed (NOT-RUN allowed), 1 = at least one FAIL,
    2 = usage error.

Standard library only, like the rest of the Core tooling.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

SCRIPTS = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS.parents[1]
RUNNER = SCRIPTS / "runner.py"
AGENTIC = SCRIPTS / "agentic_verify.py"
FANOUT = SCRIPTS / "fanout_dispatch.py"
REGISTRY_PATH = SCRIPTS.parent / "registry" / "tools.json"

# Playbook binding checks that the leg file exists, never its content, so
# the harness plants synthetic bytes at the registry-resolved leg path.
# That keeps the corpus hermetic: it runs identically in a bare checkout
# (the Bazel job does not fetch the plugins submodule).
PLAYBOOK_FIXTURE = b"# conformance fixture playbook (content is not under test)\n"

# ---------------------------------------------------------------------------
# Expectation model, encoded from the register design (SPIKE-AND-CENSUS-B
# section 2): 7 states, 15 legal edges, terminal = done/blocked/failed.
# REG-15 asserts this model still equals the live runner table.
# ---------------------------------------------------------------------------

STATES = ("selected", "running", "verifying", "parked-hitl", "done", "blocked", "failed")
TERMINAL = ("done", "blocked", "failed")
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "selected": ("running", "blocked", "failed", "parked-hitl"),
    "running": ("verifying", "blocked", "failed", "parked-hitl"),
    "verifying": ("done", "running", "blocked", "failed"),
    "parked-hitl": ("running", "blocked", "failed"),
    "done": (),
    "blocked": (),
    "failed": (),
}
LEGAL_EDGES = {(src, dst) for src, targets in TRANSITIONS.items() for dst in targets}

# Exit-code contract (runner): 0 ok, 1 fallback selection, 2 usage,
# 3 blocked / parked-HITL / gate refusal, 4 run complete. A transition
# INTO done returns 4, into blocked/parked-hitl returns 3, else 0.
TRANSITION_EXIT = {"done": 4, "blocked": 3, "parked-hitl": 3}

# Review-round cap carried as data (REG-19/REG-20): live 10, incoming 5
# once the sibling programme's cap change lands. The cap is data for a
# future harness surface; the cases themselves are NOT-RUN here.
CAP_LIVE = 10
CAP_INCOMING = 5

HEX64 = "a" * 64

# Per-CLI-call budget. A single runner/agentic/fanout invocation normally
# finishes in well under a second; 30s is generous headroom that still
# surfaces a hang promptly instead of masking it for minutes.
CLI_TIMEOUT_SECONDS = 30

# tree_snapshot hashes at most this many bytes per file (streamed, never
# fully loaded): a runaway CLI that writes a multi-GB scratch file must
# not OOM/hang the harness itself. Oversized files are recorded by a
# prefix digest plus size+mtime_ns (best-effort beyond the prefix; see
# tree_snapshot for why mtime is not part of fully-hashed entries).
SNAPSHOT_HASH_CAP_BYTES = 16 * 1024 * 1024
SNAPSHOT_CHUNK_BYTES = 64 * 1024


class NotRun(Exception):
    """The case's system under test is not executable from this repo."""


@dataclass
class Proc:
    code: int
    out: str
    err: str

    def payload(self) -> dict[str, Any] | None:
        try:
            data = json.loads(self.out)
        except ValueError:
            return None
        return data if isinstance(data, dict) else None


@dataclass
class CaseResult:
    case_id: str
    status: str  # PASS | FAIL | NOT-RUN
    checks: int = 0
    failures: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    reason: str = ""


class Tester:
    """Per-case assertion accumulator: a failed check never aborts the case."""

    def __init__(self, result: CaseResult) -> None:
        self.result = result

    def check(self, condition: bool, label: str) -> bool:
        self.result.checks += 1
        if not condition:
            self.result.failures.append(label)
        return condition

    def note(self, text: str) -> None:
        self.result.evidence.append(text)


def _merge_partial(accumulated: str, partial: str) -> str:
    """Merge a TimeoutExpired partial into already-captured output.

    communicate() retries may report cumulative output (each partial is
    a prefix-extension of the last) or incremental chunks. Substring
    containment is unsafe as a dedup key: a fresh chunk that happens to
    occur inside earlier output would be dropped. Prefix relations are
    the only safe dedup: a cumulative partial replaces its prefix, a
    partial already covered by the accumulated prefix adds nothing,
    anything else is a new incremental chunk and is appended verbatim.
    """
    if not partial:
        return accumulated
    if partial.startswith(accumulated):
        return partial
    if accumulated.startswith(partial):
        return accumulated
    return accumulated + partial


def run_cli(script: Path, args: list[str], cwd: Path, timeout: float = CLI_TIMEOUT_SECONDS) -> Proc:
    # -B + env: CLI imports of repo modules must not write __pycache__
    # into the source tree; the env var also covers grandchildren the
    # CLI itself spawns.
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    proc = subprocess.Popen(
        [sys.executable, "-B", str(script), *args],
        cwd=str(cwd),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        # Kill the whole session/process group: a plain timeout only
        # reaps the direct python, orphaning any verify child it spawned.
        out, err = "", ""
        for _attempt in range(3):
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                try:
                    proc.kill()
                except (ProcessLookupError, PermissionError, OSError):
                    pass
            try:
                out, err = proc.communicate(timeout=5)
                break
            except subprocess.TimeoutExpired as exc:
                # Keep whatever partial output this attempt captured
                # rather than discarding it: a hang is exactly the case
                # whose stdout/stderr evidence matters most.
                partial_out = exc.output if isinstance(exc.output, str) else ""
                partial_err = exc.stderr if isinstance(exc.stderr, str) else ""
                out = _merge_partial(out, partial_out)
                err = _merge_partial(err, partial_err)
        if proc.poll() is None:
            try:
                proc.kill()
            except (ProcessLookupError, PermissionError, OSError):
                pass
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        # Verify the group is actually gone before reporting: killpg
        # reaches grandchildren that stayed in the session, but a
        # child that setsid'd away escapes it. Probe with signal 0
        # (retrying briefly while killed members are reaped) and say
        # so in the error instead of claiming the group was killed.
        group_empty = False
        for _check in range(20):
            try:
                os.killpg(proc.pid, 0)
            except ProcessLookupError:
                group_empty = True
                break
            except PermissionError:
                break
            except OSError:
                group_empty = True
                break
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                pass
            time.sleep(0.1)
        # Preserve stderr verbatim (no strip) and surface the hang as a
        # harness TimeoutError, not a synthesised CLI exit code: callers
        # compare proc.code against the CLI contract (0/1/2/3/4), so a
        # timeout reported as exit 124 would masquerade as an exit-code
        # mismatch and mask the hang. run_case records this as a harness
        # error FAIL with the captured stderr/stdout as evidence.
        group_state = (
            "process group verified empty" if group_empty else "process group NOT verified empty (possible survivors)"
        )
        note = f"conformance harness: {script.name} timed out after {timeout}s ({group_state})"
        detail = f"{err}\n{note}" if err else note
        if out:
            detail += f"\nstdout:\n{out}"
        raise TimeoutError(detail) from None
    return Proc(proc.returncode, out, err)


def canonical_event_json(event: dict[str, Any]) -> str:
    """Canonical JSON for reducer winner selection.

    Arguments spelled out to match dispatch_events.reduce_events
    exactly (sort_keys with the default separators/ensure_ascii):
    REG-18 derives its expected winner with this, so the form is
    explicit in one place rather than two implicit defaults.
    """
    return json.dumps(event, sort_keys=True, separators=(", ", ": "), ensure_ascii=True)


def forged_source_event(parsed: list[Any]) -> dict[str, Any] | None:
    """Last unit.succeeded whose event_id occurs exactly once in ``parsed``."""
    counts: dict[str, int] = {}
    for event in parsed:
        if isinstance(event, dict) and isinstance(event.get("event_id"), str):
            counts[event["event_id"]] = counts.get(event["event_id"], 0) + 1
    for event in reversed(parsed):
        if (
            isinstance(event, dict)
            and event.get("type") == "unit.succeeded"
            and isinstance(event.get("event_id"), str)
            and counts.get(event["event_id"], 0) == 1
        ):
            return event
    return None


def load_module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"module {name} not loadable from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    # In-process loads exec repo modules from the scripts directory:
    # suppress bytecode writes there (scratch-only discipline).
    previous_dont_write = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    except BaseException:
        if sys.modules.get(spec.name) is module:
            sys.modules.pop(spec.name, None)
        raise
    finally:
        sys.dont_write_bytecode = previous_dont_write
    return module


class Ctx:
    """Shared fixtures + scratch management for one harness run."""

    def __init__(self, keep_scratch: bool = False) -> None:
        self.keep_scratch = keep_scratch
        self._scratch_dirs: list[Path] = []
        registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        self.registry: dict[str, Any] = registry
        self.tool, self.leg = self._select_fixture_tool(registry)
        self._modules: dict[str, ModuleType] = {}

    @staticmethod
    def _safe_leg(leg: object) -> Path | None:
        """Relative, ``..``-free registry leg naming a file, or None.

        Absolute/escaping legs are rejected, as are ``.``/``..``/empty
        components in the raw spelling (Path alone normalizes embedded
        ``.`` and ``//`` away, hiding them). One leading ``./`` is the
        sole exception: Path normalizes it away and REG-25 relies on
        that spelling to recognise a leg shared with the fixture tool.
        A leg must also end in a file component: ``.`` and legs whose
        final component is ``.``/``..`` name no file.
        """
        if not isinstance(leg, str) or not leg.strip():
            return None
        raw_parts = leg.split("/")
        if raw_parts and raw_parts[0] == ".":
            raw_parts = raw_parts[1:]
        if not raw_parts or any(part in ("", ".", "..") for part in raw_parts):
            return None
        path = Path(leg)
        if path.is_absolute() or ".." in path.parts or not path.parts:
            return None
        if path.parts[-1] in (".", ".."):
            return None
        return path

    @staticmethod
    def _sorted_tools(tools: object) -> list[dict[str, Any]]:
        """Registry tools in name order, validating the schema up front.

        A nameless entry is a registry schema error: raise a clear
        RuntimeError naming it instead of letting a sort-key lambda
        raise a bare KeyError that main() would mask as a usage error.
        """
        if not isinstance(tools, list):
            raise RuntimeError(f"registry 'tools' is not a list: {tools!r}")
        for tool in tools:
            if not isinstance(tool, dict) or not isinstance(tool.get("name"), str) or not tool["name"].strip():
                raise RuntimeError(f"registry tool entry missing/invalid 'name': {tool!r}")
        return sorted((tool for tool in tools if isinstance(tool, dict)), key=lambda t: str(t["name"]))

    @classmethod
    def _select_fixture_tool(cls, registry: dict[str, Any]) -> tuple[str, str]:
        """First tool (name order) with exactly one steps-playbook leg."""
        for tool in cls._sorted_tools(registry.get("tools")):
            playbooks = (tool.get("verification") or {}).get("playbooks") or []
            if len(playbooks) != 1:
                continue
            leg = cls._safe_leg(playbooks[0])
            # 'playbooks' must be a directory component: a leg ending
            # at 'playbooks' names no file to plant.
            if leg is not None and "playbooks" in leg.parts[:-1]:
                return str(tool["name"]), str(playbooks[0])
        raise RuntimeError("no fixture tool with a single playbook leg in the registry")

    def _plant_playbook(self, repo: Path, leg_str: str) -> Path:
        """Plant the fixture playbook at ``repo / leg`` without following symlinks.

        Rejects absolute/``..`` legs, any symlinked component already
        present under ``repo`` (parent or final), and any target whose
        resolved path escapes ``repo``. The file is created with
        O_EXCL|O_NOFOLLOW so a pre-planted symlink at the target is
        refused instead of written through to outside the scratch repo.
        """
        leg = self._safe_leg(leg_str)
        if leg is None:
            raise ValueError(f"unsafe registry leg (absolute or '..'): {leg_str!r}")
        if "playbooks" not in leg.parts[:-1]:
            raise ValueError(f"registry leg names no file under a playbooks directory: {leg_str!r}")
        target = repo / leg
        if not target.resolve().is_relative_to(repo.resolve()):
            raise ValueError(f"registry leg escapes its root: {leg_str!r}")
        # No symlinked component (including the final one) may be followed.
        current = repo
        for part in leg.parts:
            current = current / part
            if current.is_symlink():
                raise ValueError(f"registry leg traverses a symlink in the scratch repo: {leg_str!r}")
        # Create parents component-by-component with a fresh lstat
        # before each mkdir, never mkdir(parents=True): that follows a
        # symlinked ancestor planted after the pre-check and, with
        # exist_ok=True, hides it. If a symlink lands between the lstat
        # and our mkdir, mkdir raises FileExistsError and we re-lstat
        # and refuse rather than descending through the link.
        current = repo
        for part in leg.parts[:-1]:
            current = current / part
            try:
                st = current.lstat()
            except FileNotFoundError:
                try:
                    os.mkdir(current)
                except FileExistsError:
                    st = current.lstat()
                else:
                    continue
            if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
                raise ValueError(f"registry leg traverses a non-directory/symlink in the scratch repo: {leg_str!r}")
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise ValueError(f"registry leg target is a symlink in the scratch repo: {leg_str!r}")
        if not target.resolve().is_relative_to(repo.resolve()):
            raise ValueError(f"registry leg escapes its root: {leg_str!r}")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        try:
            fd = os.open(target, flags, 0o644)
        except FileExistsError:
            raise ValueError(f"registry leg target already exists in the scratch repo: {leg_str!r}") from None
        except OSError as exc:
            # e.g. IsADirectoryError for a directory target: a clean
            # ValueError refusal, not a harness crash.
            raise ValueError(
                f"registry leg target cannot be created as a file in the scratch repo: {leg_str!r}: {exc}"
            ) from None
        with os.fdopen(fd, "wb") as handle:
            handle.write(PLAYBOOK_FIXTURE)
        return target

    def module(self, name: str) -> ModuleType:
        # Canonical names: modules under test do `import runner` etc., so
        # they must resolve to the same instance this harness holds, never
        # a second copy loaded under a conformance_* alias.
        if name in self._modules:
            # Re-register the canonical instance only when the slot is
            # empty or already holds it: blindly overwriting a different
            # live instance (or purging it below) would leave modules
            # that already bound that instance by reference (e.g.
            # lifecycle_fsm.runner) pointing at a second copy.
            if sys.modules.get(name) is None or sys.modules.get(name) is self._modules[name]:
                sys.modules[name] = self._modules[name]
            return self._modules[name]
        expected = SCRIPTS / f"{name}.py"
        existing = sys.modules.get(name)
        if existing is not None:
            # Never evict an instance this harness loaded: its __file__ may
            # differ textually under a symlinked SCRIPTS, and purging it
            # would create a duplicate instance. Reuse it as canonical.
            if any(existing is cached for cached in self._modules.values()):
                self._modules[name] = existing
                return existing
            try:
                if Path(str(getattr(existing, "__file__", ""))).resolve() == expected.resolve():
                    self._modules[name] = existing
                    return existing
            except OSError:
                pass
            sys.modules.pop(name, None)  # conflicting instance: purge it
            # Purging the slot does not unbind references already taken
            # (e.g. lifecycle_fsm.runner): rebind the same-named
            # attribute on already-cached modules to the canonical
            # instance once loaded, below.
            purged = existing
        else:
            purged = None
        self._modules[name] = load_module(name, expected)
        if purged is not None and purged is not self._modules[name]:
            canonical = self._modules[name]
            for cached in self._modules.values():
                if cached is canonical:
                    continue
                # Rebind not only `import name`-style module attributes
                # but also direct `from name import X` references: an
                # attribute whose value is exactly the purged module's
                # own attribute (e.g. a captured TRANSITIONS dict or a
                # function defined there) is rebound to the canonical
                # module's same-named attribute. A cached module whose
                # binding style cannot be rebound this way is left
                # detectable by its per-case identity checks (REG-15).
                purged_attrs = vars(purged)
                for attr, value in list(vars(cached).items()):
                    if value is purged:
                        setattr(cached, attr, canonical)
                    elif attr == name:
                        continue
                    # Rebind only attributes that ARE the purged module's
                    # own object (identity, not equality/__module__),
                    # and never interned scalars: small ints/strings are
                    # identical across modules by interning, and a
                    # consumer function merely claiming __module__ == name
                    # must not be overwritten. The identity+non-scalar
                    # gate still catches captured tables (dicts) and
                    # functions/classes actually defined by purged.
                    elif (
                        attr in purged_attrs
                        and purged_attrs[attr] is value
                        and not isinstance(value, (str, bytes, int, float, bool, type(None)))
                        and hasattr(canonical, attr)
                    ):
                        setattr(cached, attr, getattr(canonical, attr))
        return self._modules[name]

    def case_dir(self) -> Path:
        base = Path(tempfile.mkdtemp(prefix="conformance-case-"))
        self._scratch_dirs.append(base)
        return base

    def repo(self, base: Path, *, with_playbook: bool = False) -> Path:
        repo = base / "repo"
        repo.mkdir(parents=True, exist_ok=True)
        if with_playbook:
            leg = self._safe_leg(self.leg)
            if leg is None:
                raise ValueError(f"unsafe registry leg (absolute or '..'): {self.leg!r}")
            source = REPO_ROOT / leg
            # Defense in depth: the source leg must stay inside the repo root.
            if not source.resolve().is_relative_to(REPO_ROOT.resolve()):
                raise ValueError(f"registry leg escapes its root: {self.leg!r}")
            # _plant_playbook re-validates the target (incl. symlinks).
            self._plant_playbook(repo, self.leg)
        return repo

    def cleanup(self) -> None:
        if self.keep_scratch:
            return
        for path in self._scratch_dirs:
            shutil.rmtree(path, ignore_errors=True)
        self._scratch_dirs.clear()

    # -- runner CLI ------------------------------------------------------

    def runner(self, repo: Path, *args: str) -> Proc:
        return run_cli(RUNNER, ["--repo", str(repo), *args], cwd=repo)

    def dispatch(self, repo: Path, *args: str) -> Proc:
        return self.runner(repo, "dispatch", *args)

    def transition(self, repo: Path, run_id: str, to: str, verdict: Path | None = None) -> Proc:
        args = ["transition", "--run", run_id, "--to", to, "--json"]
        if verdict is not None:
            args += ["--verdict", str(verdict)]
        return self.runner(repo, *args)

    def status(self, repo: Path, run_id: str) -> Proc:
        return self.runner(repo, "status", "--run", run_id, "--json")

    def record_files(self, repo: Path) -> list[Path]:
        return sorted(repo.glob(".gsd/*/runs/*.json"))

    def only_record(self, repo: Path) -> Path:
        files = self.record_files(repo)
        if len(files) != 1:
            raise RuntimeError(f"expected exactly one run record, found {len(files)}")
        return files[0]

    def record_json(self, repo: Path, run_id: str) -> dict[str, Any]:
        for path in self.record_files(repo):
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("run_id") == run_id:
                return data
        raise RuntimeError(f"no record for run {run_id}")

    def write_verdict(self, base: Path, verdict: dict[str, Any], tag: str = "verdict") -> Path:
        path = base / f"{tag}.json"
        path.write_text(json.dumps(verdict), encoding="utf-8")
        return path

    def good_verdict(self) -> dict[str, Any]:
        return {
            "leg": self.leg,
            "result": "pass",
            "checks": [{"name": "conformance-check", "evidence": {"command": "true", "exit_code": 0}}],
        }

    def drive_to(self, t: Tester, repo: Path, state: str, base: Path) -> str:
        """Dispatch the fixture tool and walk it to ``state`` legally.

        Every drive step also asserts the transition exit-code contract.
        """
        proc = self.dispatch(repo, "--tool", self.tool, "--prompt", "conformance drive", "--json")
        t.check(proc.code == 0, f"drive: dispatch exit {proc.code} != 0 ({proc.out.strip()[:200]})")
        record_path = self.only_record(repo)
        run_id = str(json.loads(record_path.read_text(encoding="utf-8"))["run_id"])
        paths: dict[str, list[str]] = {
            "selected": [],
            "running": ["running"],
            "verifying": ["running", "verifying"],
            "parked-hitl": ["parked-hitl"],
            "done": ["running", "verifying", "done"],
            "blocked": ["blocked"],
            "failed": ["failed"],
        }
        for target in paths[state]:
            verdict = self.write_verdict(base, self.good_verdict(), f"drive-{target}") if target == "done" else None
            step = self.transition(repo, run_id, target, verdict)
            want = TRANSITION_EXIT.get(target, 0)
            t.check(step.code == want, f"drive: {target} exit {step.code} != {want}")
        record = self.record_json(repo, run_id)
        t.check(record.get("status") == state, f"drive: status {record.get('status')!r} != {state!r}")
        return run_id

    # -- agentic_verify CLI ------------------------------------------------

    def agentic(self, repo: Path, *args: str) -> Proc:
        return run_cli(AGENTIC, [*args, "--repo", str(repo)], cwd=repo)

    def write_claims(self, base: Path, claims: list[dict[str, Any]], tag: str = "claims") -> Path:
        path = base / f"{tag}.json"
        path.write_text(json.dumps(claims), encoding="utf-8")
        return path

    def agentic_open(self, t: Tester, repo: Path, base: Path, phase: str, claims: list[dict[str, Any]]) -> None:
        """init -> begin -> verify, asserting the happy path stays happy."""
        claims_path = self.write_claims(base, claims, f"claims-{phase}")
        proc = self.agentic(
            repo,
            "init",
            "--phase",
            phase,
            "--milestone",
            "v18",
            "--executor-id",
            "worker-1",
            "--claims",
            str(claims_path),
        )
        t.check(proc.code == 0, f"agentic init {phase}: exit {proc.code} != 0 ({proc.out.strip()[:200]})")
        proc = self.agentic(repo, "begin", "--phase", phase)
        t.check(proc.code == 0, f"agentic begin {phase}: exit {proc.code} != 0")
        proc = self.agentic(repo, "verify", "--phase", phase)
        t.check(proc.code == 0, f"agentic verify {phase}: exit {proc.code} != 0")

    def agentic_state(self, repo: Path, phase: str) -> dict[str, Any]:
        path = repo / ".gsd" / "_verify" / f"{phase}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise RuntimeError(f"agentic state for {phase} is not an object")
        return data

    # -- fanout CLI ----------------------------------------------------------

    def fanout(self, repo: Path, *args: str) -> Proc:
        return run_cli(FANOUT, ["--repo", str(repo), *args], cwd=repo)

    def write_assignment(self, base: Path, assignment: dict[str, Any], tag: str = "assignment") -> Path:
        path = base / f"{tag}.json"
        path.write_text(json.dumps(assignment), encoding="utf-8")
        return path


def claim(
    claim_id: str, *, fatal: bool = True, kind: str = "checks_pass", verifier_kind: str = "command"
) -> dict[str, Any]:
    return {
        "claim_id": claim_id,
        "kind": kind,
        "statement": f"statement for {claim_id}",
        "verifier_ref": "pytest",
        "verifier_kind": verifier_kind,
        "fatal": fatal,
        "expected": {"exit_code": 0},
    }


def tree_snapshot(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not root.exists() and not root.is_symlink():
        return out
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        # Record every directory (including .git/__pycache__) so creating
        # an empty or previously pruned tree changes the snapshot; never
        # descend symlinked dirs, so a planted link cannot pull in (or
        # loop over) files outside the scratch tree.
        for name in dirnames:
            path = Path(dirpath) / name
            rel = str(path.relative_to(root))
            if path.is_symlink():
                try:
                    out[rel] = f"symlink:{os.readlink(path)}"
                except OSError:
                    out[rel] = "symlink"
            else:
                out[rel] = "dir"
        dirnames[:] = [d for d in dirnames if not (Path(dirpath) / d).is_symlink()]
        for name in sorted(filenames):
            path = Path(dirpath) / name
            rel = str(path.relative_to(root))
            if path.is_symlink():
                try:
                    out[rel] = f"symlink:{os.readlink(path)}"
                except OSError:
                    out[rel] = "symlink"
                continue
            try:
                mode = path.lstat().st_mode
            except OSError:
                continue
            if stat.S_ISREG(mode):
                # Open O_NONBLOCK and fstat the fd: a path swapped for a
                # FIFO between lstat and open must not block the harness.
                try:
                    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
                except OSError:
                    continue
                with os.fdopen(fd, "rb") as handle:
                    opened = os.fstat(handle.fileno())
                    if not stat.S_ISREG(opened.st_mode):
                        out[rel] = f"other:{oct(opened.st_mode)}"
                    else:
                        # Stream bounded chunks instead of read(): a
                        # huge scratch file is hashed only up to the cap
                        # (prefix digest + size/mtime below), never fully
                        # loaded into memory.
                        hasher = hashlib.sha256()
                        # Hash exactly min(size-at-open, cap) bytes and
                        # record size/mtime from that same fstat: no
                        # probe read past the cap and no post-read fstat,
                        # so a concurrent append cannot flip the
                        # truncated flag or size between reads. The
                        # snapshot is of the quiescent tree; a file that
                        # is still being written is recorded as opened.
                        remaining = min(opened.st_size, SNAPSHOT_HASH_CAP_BYTES)
                        while remaining > 0:
                            chunk = handle.read(min(SNAPSHOT_CHUNK_BYTES, remaining))
                            if not chunk:
                                break
                            hasher.update(chunk)
                            remaining -= len(chunk)
                        truncated = opened.st_size > SNAPSHOT_HASH_CAP_BYTES
                        # The content hash is the purity evidence for
                        # fully-hashed files, so mtime is excluded there:
                        # coarse-grained filesystems can share one
                        # timestamp across a rewrite (mtime alone would
                        # miss it, the hash does not), and a mere touch
                        # must not fail a content-identical tree. Only
                        # truncated entries, whose hash covers a prefix,
                        # also record size+mtime_ns as supplementary,
                        # granularity-bound signals for the unhashed rest.
                        if truncated:
                            out[rel] = f"truncated:{hasher.hexdigest()}:{opened.st_size}:{opened.st_mtime_ns}"
                        else:
                            out[rel] = f"{hasher.hexdigest()}:{opened.st_size}"
            elif stat.S_ISDIR(mode):
                out[rel] = "dir"
            else:  # fifo/socket/device: record type without reading (could block)
                out[rel] = f"other:{oct(mode)}"
    return dict(sorted(out.items()))


# ---------------------------------------------------------------------------
# Cases REG-01..REG-12: runner lifecycle register + verdict gate.
# ---------------------------------------------------------------------------


def reg_01(ctx: Ctx, t: Tester) -> None:
    """Unknown state names are usage errors (exit 2); the record is unchanged."""
    base = ctx.case_dir()
    repo = ctx.repo(base)
    run_id = ctx.drive_to(t, repo, "selected", base)
    path = ctx.only_record(repo)
    before = path.read_bytes()
    for bad in ("don", "DONE", ""):
        proc = ctx.transition(repo, run_id, bad)
        t.check(proc.code == 2, f"REG-01: --to {bad!r} exit {proc.code} != 2")
        t.check(path.read_bytes() == before, f"REG-01: record mutated by --to {bad!r}")


def reg_02(ctx: Ctx, t: Tester) -> None:
    """Malformed or unknown run ids are refused (exit 2); nothing is created."""
    base = ctx.case_dir()
    repo = ctx.repo(base)
    # Positive control: a valid dispatch + transition must succeed first,
    # so exit 2 on bad ids below cannot pass under a blanket-broken runner.
    run_id = ctx.drive_to(t, repo, "running", base)
    proc = ctx.status(repo, run_id)
    t.check(proc.code == 0, f"REG-02: positive-control status exit {proc.code} != 0")
    for bad_id in ("../evil", "a/b", ""):
        proc = ctx.transition(repo, bad_id, "running")
        t.check(proc.code == 2, f"REG-02: transition run {bad_id!r} exit {proc.code} != 2")
    proc = ctx.status(repo, "run-does-not-exist")
    t.check(proc.code == 2, f"REG-02: status on unknown run exit {proc.code} != 2")
    proc = ctx.transition(repo, "run-does-not-exist", "running")
    t.check(proc.code == 2, f"REG-02: transition on unknown run exit {proc.code} != 2")
    t.check(len(ctx.record_files(repo)) == 1, "REG-02: a run record was created by refused calls")


def reg_03(ctx: Ctx, t: Tester) -> None:
    """Corrupt run records are refused (exit 2) and left byte-identical."""
    base = ctx.case_dir()
    repo = ctx.repo(base)
    run_id = ctx.drive_to(t, repo, "selected", base)
    path = ctx.only_record(repo)
    original = path.read_bytes()
    variants: dict[str, bytes] = {
        "truncated": b'{"run_id": ',
        "wrong-type": b"[1, 2, 3]",
    }
    tampered = json.loads(original)
    tampered["run_id"] = "run-000000000000000000idmismatch"
    variants["id-mismatch"] = json.dumps(tampered).encode("utf-8")
    tampered_tool = json.loads(original)
    tampered_tool["tool"] = "some-other-tool"
    variants["tool-mismatch"] = json.dumps(tampered_tool).encode("utf-8")
    for label, blob in variants.items():
        path.write_bytes(blob)
        proc = ctx.transition(repo, run_id, "running")
        t.check(proc.code == 2, f"REG-03: corrupt[{label}] exit {proc.code} != 2")
        t.check(path.read_bytes() == blob, f"REG-03: corrupt[{label}] file was rewritten")
        proc = ctx.status(repo, run_id)
        t.check(proc.code == 2, f"REG-03: status on corrupt[{label}] exit {proc.code} != 2")
    path.write_bytes(original)


def _illegal_attempts(ctx: Ctx, t: Tester, sources: tuple[str, ...], tag: str) -> int:
    """Attempt every illegal non-self edge from each source state.

    One run per source state is reused across its refused attempts: a
    refusal must leave the record byte-identical, which is itself the
    assertion that makes reuse sound.
    """
    attempts = 0
    for source in sources:
        base = ctx.case_dir()
        repo = ctx.repo(base)
        run_id = ctx.drive_to(t, repo, source, base)
        path = ctx.only_record(repo)
        before = path.read_bytes()
        for target in STATES:
            if target == source or (source, target) in LEGAL_EDGES:
                continue
            attempts += 1
            proc = ctx.transition(repo, run_id, target)
            t.check(proc.code == 3, f"{tag}: {source} -> {target} exit {proc.code} != 3")
            t.check(path.read_bytes() == before, f"{tag}: record mutated by refused {source} -> {target}")
    return attempts


def reg_04(ctx: Ctx, t: Tester) -> None:
    """Every illegal non-self edge (27) is refused, record byte-identical."""
    attempts = _illegal_attempts(ctx, t, STATES, "REG-04")
    t.check(attempts == 27, f"REG-04: attempted {attempts} illegal edges != 27")
    t.note("27 = 49 ordered pairs - 15 legal edges - 7 self-transitions")


def reg_05(ctx: Ctx, t: Tester) -> None:
    """Terminal states never mutate again: all 18 exits refused."""
    attempts = _illegal_attempts(ctx, t, TERMINAL, "REG-05")
    t.check(attempts == 18, f"REG-05: attempted {attempts} terminal exits != 18")


def reg_06(ctx: Ctx, t: Tester) -> None:
    """Self-transitions are refused for every state, incl. done -> done."""
    for source in STATES:
        base = ctx.case_dir()
        repo = ctx.repo(base)
        run_id = ctx.drive_to(t, repo, source, base)
        path = ctx.only_record(repo)
        before = path.read_bytes()
        proc = ctx.transition(repo, run_id, source)
        t.check(proc.code == 3, f"REG-06: {source} -> {source} exit {proc.code} != 3")
        t.check(path.read_bytes() == before, f"REG-06: record mutated by {source} -> {source}")


def _verifying_run(ctx: Ctx, t: Tester) -> tuple[Path, Path, str]:
    base = ctx.case_dir()
    repo = ctx.repo(base)
    run_id = ctx.drive_to(t, repo, "verifying", base)
    return base, repo, run_id


def _still_verifying(ctx: Ctx, t: Tester, repo: Path, run_id: str, tag: str) -> None:
    record = ctx.record_json(repo, run_id)
    t.check(record.get("status") == "verifying", f"{tag}: run left verifying (now {record.get('status')!r})")


def reg_07(ctx: Ctx, t: Tester) -> None:
    """verifying -> done with no verdict is a gate refusal (exit 3)."""
    _base, repo, run_id = _verifying_run(ctx, t)
    proc = ctx.transition(repo, run_id, "done")
    t.check(proc.code == 3, f"REG-07: done without verdict exit {proc.code} != 3")
    _still_verifying(ctx, t, repo, run_id, "REG-07")


def reg_08(ctx: Ctx, t: Tester) -> None:
    """A verdict with result != 'pass' is refused; the run stays verifying."""
    base, repo, run_id = _verifying_run(ctx, t)
    verdict = ctx.good_verdict()
    verdict["result"] = "fail"
    proc = ctx.transition(repo, run_id, "done", ctx.write_verdict(base, verdict, "fail-verdict"))
    t.check(proc.code == 3, f"REG-08: result=fail verdict exit {proc.code} != 3")
    _still_verifying(ctx, t, repo, run_id, "REG-08")


def reg_09(ctx: Ctx, t: Tester) -> None:
    """A verdict leg the tool does not declare is refused by the gate."""
    base, repo, run_id = _verifying_run(ctx, t)
    verdict = ctx.good_verdict()
    verdict["leg"] = "plugins/pstack/skills/poteto-mode/playbooks/not-a-leg.md"
    proc = ctx.transition(repo, run_id, "done", ctx.write_verdict(base, verdict, "wrong-leg"))
    t.check(proc.code == 3, f"REG-09: undeclared leg exit {proc.code} != 3")
    _still_verifying(ctx, t, repo, run_id, "REG-09")


def reg_10(ctx: Ctx, t: Tester) -> None:
    """Command evidence with exit_code != 0 is refused; the check is named."""
    base, repo, run_id = _verifying_run(ctx, t)
    verdict = ctx.good_verdict()
    verdict["checks"] = [{"name": "reg10-check", "evidence": {"command": "false", "exit_code": 1}}]
    proc = ctx.transition(repo, run_id, "done", ctx.write_verdict(base, verdict, "bad-exit"))
    t.check(proc.code == 3, f"REG-10: exit_code=1 evidence exit {proc.code} != 3")
    t.check("reg10-check" in proc.out, "REG-10: refusal does not name the failing check")
    _still_verifying(ctx, t, repo, run_id, "REG-10")


def reg_11(ctx: Ctx, t: Tester) -> None:
    """Artefact evidence pointing outside the repo's files is refused."""
    base, repo, run_id = _verifying_run(ctx, t)
    verdict = ctx.good_verdict()
    verdict["checks"] = [{"name": "reg11-check", "evidence": {"artefact": "no/such/artefact.txt"}}]
    proc = ctx.transition(repo, run_id, "done", ctx.write_verdict(base, verdict, "bad-artefact"))
    t.check(proc.code == 3, f"REG-11: missing artefact exit {proc.code} != 3")
    _still_verifying(ctx, t, repo, run_id, "REG-11")


def reg_12(ctx: Ctx, t: Tester) -> None:
    """An empty checks list is refused: a verdict must carry evidence."""
    base, repo, run_id = _verifying_run(ctx, t)
    verdict = ctx.good_verdict()
    verdict["checks"] = []
    proc = ctx.transition(repo, run_id, "done", ctx.write_verdict(base, verdict, "empty-checks"))
    t.check(proc.code == 3, f"REG-12: empty checks exit {proc.code} != 3")
    _still_verifying(ctx, t, repo, run_id, "REG-12")


# ---------------------------------------------------------------------------
# Cases REG-13..REG-18: phase gate, lifecycle mirror, verdict shapes, reducer.
# ---------------------------------------------------------------------------


def reg_13(ctx: Ctx, t: Tester) -> None:
    """Self-asserted evidence is refused (exit 1); a distinct verifier passes."""
    base = ctx.case_dir()
    repo = ctx.repo(base)
    phase = "w2b-reg13"
    ctx.agentic_open(t, repo, base, phase, [claim("V-01")])
    proc = ctx.agentic(
        repo,
        "record",
        "--phase",
        phase,
        "--claim",
        "V-01",
        "--classification",
        "pass",
        "--verifier-id",
        "worker-1",
        "--verifier-kind",
        "command",
        "--output-digest",
        HEX64,
    )
    t.check(proc.code == 1, f"REG-13: self-asserted record exit {proc.code} != 1")
    t.check("self_asserted" in proc.out, "REG-13: refusal does not name self_asserted")
    proc = ctx.agentic(
        repo,
        "record",
        "--phase",
        phase,
        "--claim",
        "V-01",
        "--classification",
        "pass",
        "--verifier-id",
        "verifier-2",
        "--verifier-kind",
        "command",
        "--output-digest",
        HEX64,
    )
    t.check(proc.code == 0, f"REG-13: distinct-verifier record exit {proc.code} != 0")


def reg_14(ctx: Ctx, t: Tester) -> None:
    """Evidence bound to a stale phase_digest cannot satisfy the gate."""
    base = ctx.case_dir()
    repo = ctx.repo(base)
    phase = "w2b-reg14"
    phase_dir = repo / ".planning" / "phases" / phase
    phase_dir.mkdir(parents=True)
    (phase_dir / "CONTEXT.md").write_text("# ctx v1\n", encoding="utf-8")
    (phase_dir / "PLAN.md").write_text("# plan\n", encoding="utf-8")
    ctx.agentic_open(t, repo, base, phase, [claim("V-01")])
    proc = ctx.agentic(
        repo,
        "record",
        "--phase",
        phase,
        "--claim",
        "V-01",
        "--classification",
        "pass",
        "--verifier-id",
        "verifier-2",
        "--verifier-kind",
        "command",
        "--output-digest",
        HEX64,
    )
    t.check(proc.code == 0, f"REG-14: record exit {proc.code} != 0")
    (phase_dir / "CONTEXT.md").write_text("# ctx v2 -- changed after evidence\n", encoding="utf-8")
    proc = ctx.agentic(repo, "gate", "--phase", phase)
    t.check(proc.code == 5, f"REG-14: gate on stale evidence exit {proc.code} != 5")
    payload = proc.payload()
    t.check(
        payload is not None and payload.get("status") == "verification_failed",
        "REG-14: gate did not land in verification_failed",
    )
    state = ctx.agentic_state(repo, phase)
    t.check(state.get("status") == "verification_failed", "REG-14: persisted status is not verification_failed")


def reg_15(ctx: Ctx, t: Tester) -> None:
    """Forged lifecycle pins are detected: digest mismatch + drift report."""
    runner_mod: Any = ctx.module("runner")
    # Canonical loading (Ctx.module) already makes lifecycle_fsm's
    # `import runner` resolve to this instance; the guard below keeps
    # sys.modules/fsm.runner/TRANSITIONS restored on every exit path,
    # including a raise from any check above the drift probe.
    # Snapshot content BEFORE lifecycle_fsm is imported (below), but
    # keep the canonical dict object itself: restore must mutate that
    # object in place, so any `from runner import TRANSITIONS`
    # capturer observes the restored table instead of a stale copy.
    original_table = runner_mod.TRANSITIONS
    original_snapshot = copy.deepcopy(original_table)

    def _restore_transitions() -> None:
        if runner_mod.TRANSITIONS is not original_table:
            runner_mod.TRANSITIONS = original_table
        # Per-key identity restore repairing only replaced/extra/
        # missing keys with the snapshot objects themselves: a blind
        # clear()+update(deepcopy(...)) would swap every nested tuple
        # for an equal-but-new object, breaking nested identity that
        # `from runner import TRANSITIONS` capturers may hold.
        for key in list(original_table):
            if key not in original_snapshot:
                del original_table[key]
        for key, value in original_snapshot.items():
            if original_table.get(key) is not value:
                original_table[key] = value

    fsm: Any = None
    _missing = object()
    previous_fsm_runner: Any = _missing
    try:
        sys.modules["runner"] = runner_mod
        fsm = ctx.module("lifecycle_fsm")
        previous_fsm_runner = getattr(fsm, "runner", _missing)
        if previous_fsm_runner is not runner_mod:
            fsm.runner = runner_mod
        t.check(
            getattr(fsm, "runner", None) is runner_mod and sys.modules.get("runner") is runner_mod,
            "REG-15: lifecycle_fsm does not read the conformance runner instance",
        )
        t.check(fsm.check_drift() == [], f"REG-15: live drift reported: {fsm.check_drift()}")
        live_table = {str(k): tuple(v) for k, v in runner_mod.TRANSITIONS.items()}
        t.check(live_table == TRANSITIONS, "REG-15: harness model table diverges from the live runner table")
        live_digest = str(fsm.table_digest())
        pin = str(fsm.pin_note())
        t.check(
            f"[lifecycle-table v{fsm.TABLE_VERSION} {live_digest[:12]}]" in pin,
            "REG-15: pin does not carry the live digest",
        )
        tampered = fsm.canonical_table()
        tampered["transitions"]["done"] = ["running"]
        # The tamper probe is only valid if canonical_table() handed
        # back a fresh structure: if it aliased live runner structures
        # the line above mutated the live table, which must fail here
        # loudly instead of being silently papered over by restore.
        t.check(
            dict(runner_mod.TRANSITIONS) == original_snapshot,
            "REG-15: canonical_table() aliases the live runner table (tamper probe mutated it)",
        )
        forged_digest = str(fsm.table_digest(tampered))
        t.check(forged_digest != live_digest, "REG-15: tampered table produced the live digest")
        # Drift probe without mutating the shared canonical module:
        # swap only fsm.runner for a stub carrying the drifted table.
        # This also verifies lifecycle_fsm's binding style in-process:
        # it must read runner.TRANSITIONS through its `import runner`
        # module attribute (production style, verified in
        # lifecycle_fsm.py), so a stub swap is observable to
        # check_drift(). A `from runner import TRANSITIONS` capture
        # would ignore the stub and fail loudly here. The canonical
        # runner_mod.TRANSITIONS and sys.modules['runner'] are never
        # mutated, so nothing can leak into later cases on a raise.
        drifted = copy.deepcopy(original_snapshot)
        drifted["done"] = ("running",)
        stub = ModuleType("runner_drift_stub")
        stub.TRANSITIONS = drifted  # type: ignore[attr-defined]
        stub.TERMINAL = runner_mod.TERMINAL  # type: ignore[attr-defined]
        saved_fsm_runner = fsm.runner
        try:
            fsm.runner = stub
            drift = fsm.check_drift()
        finally:
            fsm.runner = saved_fsm_runner
            _restore_transitions()
            sys.modules["runner"] = runner_mod
        t.check(runner_mod.TRANSITIONS is original_table, "REG-15: canonical TRANSITIONS object was replaced")
        t.check(
            all(runner_mod.TRANSITIONS.get(key) is value for key, value in original_snapshot.items()),
            "REG-15: nested TRANSITIONS values lost identity after restore",
        )
        t.check(
            sys.modules.get("runner") is runner_mod,
            "REG-15: sys.modules['runner'] is not the canonical instance after drift probe",
        )
        t.check(len(drift) > 0, "REG-15: check_drift stayed silent on a tampered runner table")
        t.note(f"live table digest {live_digest[:12]}; forged-table digest {forged_digest[:12]} detected as different")
    finally:
        _restore_transitions()
        # Always leave the harness-canonical instance registered and
        # bound: restoring a non-canonical previous_runner (in
        # sys.modules or fsm.runner) would let two runner instances
        # coexist across cases, so check_drift could read either.
        sys.modules["runner"] = runner_mod
        if fsm is not None:
            fsm.runner = runner_mod


def reg_16(ctx: Ctx, t: Tester) -> None:
    """Malformed verdict shapes are refused before any record write."""
    base, repo, run_id = _verifying_run(ctx, t)
    path = ctx.only_record(repo)
    before = path.read_bytes()
    bad_json = base / "verdict-bad-json.json"
    bad_json.write_text("{not json", encoding="utf-8")
    proc = ctx.transition(repo, run_id, "done", bad_json)
    t.check(proc.code == 2, f"REG-16: unparseable verdict file exit {proc.code} != 2")
    variants: dict[str, dict[str, Any]] = {
        "empty-object": {},
        "checks-not-list": {"leg": ctx.leg, "result": "pass", "checks": "nope"},
        "evidence-both": {
            "leg": ctx.leg,
            "result": "pass",
            "checks": [{"name": "c", "evidence": {"command": "true", "exit_code": 0, "artefact": "x.txt"}}],
        },
        "evidence-neither": {"leg": ctx.leg, "result": "pass", "checks": [{"name": "c", "evidence": {}}]},
        "check-no-name": {
            "leg": ctx.leg,
            "result": "pass",
            "checks": [{"evidence": {"command": "true", "exit_code": 0}}],
        },
    }
    for label, verdict in variants.items():
        proc = ctx.transition(repo, run_id, "done", ctx.write_verdict(base, verdict, f"verdict-{label}"))
        t.check(proc.code == 3, f"REG-16: verdict[{label}] exit {proc.code} != 3")
    t.check(path.read_bytes() == before, "REG-16: record mutated by malformed verdicts")
    _still_verifying(ctx, t, repo, run_id, "REG-16")


def reg_17(ctx: Ctx, t: Tester) -> None:
    """Malformed claims files are refused at init (exit 1); no state is created."""
    variants: dict[str, list[dict[str, Any]]] = {}
    unknown_key = claim("V-01")
    unknown_key["bogus"] = True
    variants["unknown-key"] = [unknown_key]
    missing_id = claim("V-01")
    del missing_id["claim_id"]
    variants["missing-claim-id"] = [missing_id]
    missing_ref = claim("V-01")
    del missing_ref["verifier_ref"]
    variants["missing-verifier-ref"] = [missing_ref]
    bad_kind = claim("V-01")
    bad_kind["kind"] = "not-a-kind"
    variants["unknown-kind"] = [bad_kind]
    for label, claims in variants.items():
        base = ctx.case_dir()
        repo = ctx.repo(base)
        phase = f"w2b-reg17-{label}"
        claims_path = ctx.write_claims(base, claims, f"claims-{label}")
        proc = ctx.agentic(
            repo,
            "init",
            "--phase",
            phase,
            "--milestone",
            "v18",
            "--executor-id",
            "worker-1",
            "--claims",
            str(claims_path),
        )
        t.check(proc.code == 1, f"REG-17: init[{label}] exit {proc.code} != 1")
        state_path = repo / ".gsd" / "_verify" / f"{phase}.json"
        t.check(not state_path.exists(), f"REG-17: state file created by refused init[{label}]")


def reg_18(ctx: Ctx, t: Tester) -> None:
    """Replayed/duplicated event-log lines cannot change the folded model."""
    base = ctx.case_dir()
    repo = ctx.repo(base, with_playbook=True)
    assignment = {
        "goal": "conformance reg18",
        "units": [{"id": "u1", "task": "conformance unit", "tool": ctx.tool, "verify": "exit 0"}],
    }
    assignment_path = ctx.write_assignment(base, assignment)
    proc = ctx.fanout(repo, "dispatch", "--assignment", str(assignment_path))
    payload = proc.payload()
    t.check(proc.code == 0 and payload is not None, f"REG-18: fanout dispatch exit {proc.code} != 0")
    if payload is None:
        return
    fanout_id = str(payload["fanout_id"])
    unit = payload["units"][0]
    results = {
        "fanout_id": fanout_id,
        "results": [
            {
                "id": "u1",
                "verdict": {
                    "leg": unit["workbook"],
                    "result": "pass",
                    "checks": [{"name": "verify", "evidence": {"command": "exit 0", "exit_code": 0}}],
                },
            }
        ],
    }
    results_path = ctx.write_assignment(base, results, "results")
    proc = ctx.fanout(repo, "join", "--fanout", fanout_id, "--results", str(results_path))
    t.check(proc.code == 0, f"REG-18: fanout join exit {proc.code} != 0")
    events_mod = ctx.module("dispatch_events")
    model1 = events_mod.load_model(str(repo), fanout_id)
    t.check(
        model1["units"] and model1["units"][0]["status"] == "succeeded",
        "REG-18: unit not succeeded in the folded model",
    )
    t.check(model1["duplicates"] == 0, f"REG-18: unexpected duplicates in the clean log ({model1['duplicates']})")
    log_path = repo / ".gsd" / "_events" / f"{fanout_id}.jsonl"
    lines = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    # Replay the last two unit events with *distinct* event_ids, wherever
    # they sit: last-two-lines assumptions break if non-unit/derived lines
    # interleave or the same id already appears twice.
    replay_lines: list[str] = []
    seen_ids: set[str] = set()
    for line in reversed(lines):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not (str(event.get("type", "")).startswith("unit.") and isinstance(event.get("event_id"), str)):
            continue
        if event["event_id"] in seen_ids:
            continue
        seen_ids.add(event["event_id"])
        replay_lines.append(line)
        if len(replay_lines) == 2:
            break
    t.check(len(replay_lines) == 2, "REG-18: fanout log carries <2 unit events with distinct event_ids to replay")
    t.check(len(seen_ids) == len(replay_lines), "REG-18: replay candidates do not have distinct event_ids")
    with log_path.open("a", encoding="utf-8") as handle:
        for line in replay_lines:
            handle.write(line + "\n")
    model2 = events_mod.load_model(str(repo), fanout_id)
    t.check(model2["units"] == model1["units"], "REG-18: replayed lines changed the folded units")
    # Reducer counts per-extra-occurrence, so appended replays add to any
    # duplicates already present in the clean log (model1), not replace them.
    expected_duplicates = model1["duplicates"] + len(replay_lines)
    t.check(
        model2["duplicates"] == expected_duplicates,
        f"REG-18: duplicates not detected (got {model2['duplicates']}, want {expected_duplicates})",
    )
    parsed = [json.loads(line) for line in lines]
    shuffled = list(reversed(parsed))
    model3 = events_mod.reduce_events(fanout_id, shuffled)
    t.check(model3["units"] == model1["units"], "REG-18: out-of-order lines changed the folded units")
    t.check(len(parsed) >= 2, f"REG-18: fanout log has {len(parsed)} events, need >= 2")
    source = forged_source_event(parsed)
    t.check(
        source is not None,
        "REG-18: no unit.succeeded event with a unique event_id to forge from",
    )
    if source is None:
        return
    forged = dict(source)
    forged["type"] = "unit.failed"
    model4 = events_mod.reduce_events(fanout_id, [*parsed, forged])
    # Baseline is the clean log's own duplicate count (model1), as with
    # the replay expectation above: a legitimately duplicated clean log
    # must not make the forged expectations spuriously fail.
    expected_forged_duplicates = model1["duplicates"] + 1
    t.check(
        model4["duplicates"] == expected_forged_duplicates,
        f"REG-18: conflicting event_id reuse not counted as a duplicate (got {model4['duplicates']}, want {expected_forged_duplicates})",
    )
    # Derive the expected winner from the reducer rule (lexicographically
    # smallest canonical JSON per event_id) instead of assuming
    # unit.failed always wins: source and forged differ only by type, so
    # the ordering is stable here, but deriving it keeps the expectation
    # honest if the construction changes (e.g. differing ts/payload).
    # canonical_event_json spells out the reducer's exact dumps form.
    expected_winner = "failed" if canonical_event_json(forged) < canonical_event_json(source) else "succeeded"
    t.check(
        model4["units"] and model4["units"][0]["status"] == expected_winner,
        f"REG-18: conflicting reuse did not resolve to the smallest-canonical event ({expected_winner})",
    )
    model5 = events_mod.reduce_events(fanout_id, [forged, *parsed])
    t.check(
        model5["units"]
        and model5["units"][0]["status"] == expected_winner
        and model5["duplicates"] == expected_forged_duplicates,
        "REG-18: conflicting reuse winner depends on arrival order",
    )


# ---------------------------------------------------------------------------
# Cases REG-19..REG-30: review-cap boundaries, dispatch semantics,
# idempotency, resume/status, phase-gate escalation.
# ---------------------------------------------------------------------------


def reg_19(ctx: Ctx, t: Tester) -> None:
    """Review rounds AT the cap: the SUT is the claude-ultrathink fix loop."""
    raise NotRun(
        f"system under test lives in claude-ultrathink (muse-fix-loop.ts + findings-return.ts), "
        f"not in this repo; cap carried as data (live {CAP_LIVE}, incoming {CAP_INCOMING}) "
        "for the sibling programme's harness surface"
    )


def reg_20(ctx: Ctx, t: Tester) -> None:
    """Review rounds ABOVE the cap + legacy cap-10 records under cap 5."""
    raise NotRun(
        "system under test lives in claude-ultrathink (fix-loop cap enforcement and "
        "ledger adoption at current counts), not in this repo; see REG-19"
    )


def reg_21(ctx: Ctx, t: Tester) -> None:
    """Transient failures retry below the budget (3); at the budget, ONE batched HITL."""
    base = ctx.case_dir()
    repo = ctx.repo(base)
    phase = "w2b-reg21"
    ctx.agentic_open(t, repo, base, phase, [claim("V-01")])
    for attempt in (1, 2):
        proc = ctx.agentic(
            repo,
            "record",
            "--phase",
            phase,
            "--claim",
            "V-01",
            "--classification",
            "fail_transient",
            "--verifier-id",
            "verifier-2",
            "--verifier-kind",
            "command",
        )
        payload = proc.payload()
        t.check(proc.code == 0, f"REG-21: transient #{attempt} exit {proc.code} != 0")
        t.check(payload is not None and payload.get("retry") is True, f"REG-21: transient #{attempt} not marked retry")
        state = ctx.agentic_state(repo, phase)
        t.check(
            state.get("status") == "verifying", f"REG-21: status after transient #{attempt} is {state.get('status')!r}"
        )
        t.check(state.get("hitl") == [], f"REG-21: HITL raised before budget exhaustion (#{attempt})")
    proc = ctx.agentic(
        repo,
        "record",
        "--phase",
        phase,
        "--claim",
        "V-01",
        "--classification",
        "fail_transient",
        "--verifier-id",
        "verifier-2",
        "--verifier-kind",
        "command",
    )
    payload = proc.payload()
    t.check(proc.code == 0, f"REG-21: transient #3 exit {proc.code} != 0")
    t.check(payload is not None and payload.get("escalated") is True, "REG-21: transient #3 not escalated at budget")
    state = ctx.agentic_state(repo, phase)
    t.check(state.get("status") == "blocked_hitl", f"REG-21: status after budget is {state.get('status')!r}")
    hitl = state.get("hitl") or []
    t.check(len(hitl) == 1, f"REG-21: expected exactly ONE batched HITL question, got {len(hitl)}")
    if hitl:
        ids = hitl[0].get("evidence_ids") or []
        t.check(len(ids) == 3, f"REG-21: HITL question carries {len(ids)} evidence ids != 3")
    proc = ctx.agentic(repo, "gate", "--phase", phase)
    t.check(proc.code == 3, f"REG-21: gate while blocked exit {proc.code} != 3")


def reg_22(ctx: Ctx, t: Tester) -> None:
    """Zero-match selection falls back (exit 1); reads on the only run succeed."""
    base = ctx.case_dir()
    repo = ctx.repo(base)
    proc = ctx.dispatch(repo, "--prompt", "zzqq xwv jjj kkk", "--json")
    payload = proc.payload()
    t.check(proc.code == 1, f"REG-22: zero-match dispatch exit {proc.code} != 1")
    selection = (payload or {}).get("selection") or {}
    t.check(selection.get("mode") == "fallback", f"REG-22: selection mode {selection.get('mode')!r} != 'fallback'")
    registry_names = {
        str(tool["name"])
        for tool in ctx.registry.get("tools", [])
        if isinstance(tool, dict) and isinstance(tool.get("name"), str)
    }
    t.check(
        str(selection.get("tool")) in registry_names,
        f"REG-22: fallback tool {selection.get('tool')!r} is not a registry tool",
    )
    record_path = ctx.only_record(repo)
    run_id = str(json.loads(record_path.read_text(encoding="utf-8"))["run_id"])
    proc = ctx.status(repo, run_id)
    payload = proc.payload()
    t.check(proc.code == 0, f"REG-22: status on the only run exit {proc.code} != 0")
    t.check(payload is not None and payload.get("status") == "selected", "REG-22: the only run is not in selected")
    base2 = ctx.case_dir()
    repo2 = ctx.repo(base2)
    before = tree_snapshot(repo2)
    proc = ctx.dispatch(repo2, "--prompt", "zzqq xwv jjj kkk", "--dry-run", "--json")
    t.check(proc.code == 1, f"REG-22: dry-run zero-match exit {proc.code} != 1")
    t.check(tree_snapshot(repo2) == before, "REG-22: dry-run dispatch wrote into the repo")


def reg_23(ctx: Ctx, t: Tester) -> None:
    """A prompt naming two registry tools parks ambiguously or picks one of them.

    The pair is derived from the live registry (fixture tool + the next
    named tool), not hardcoded tool names whose current heuristic scores
    were baked in as expectations: a registry rename or a legitimate
    selection-weight change must not fail this case spuriously. The
    invariants asserted per prompt, either way, are: never fallback,
    never a third unnamed tool, and a parked selection records NO run.
    """
    fallback = str(getattr(ctx.module("runner"), "FALLBACK_TOOL", "workbook-select"))
    names = [tool["name"] for tool in ctx._sorted_tools(ctx.registry.get("tools", [])) if tool["name"] != fallback]
    t.check(ctx.tool in names and len(names) >= 2, "REG-23: registry lacks the fixture tool plus a second tool")
    if ctx.tool not in names or len(names) < 2:
        return
    second = next(name for name in names if name != ctx.tool)
    pair = {ctx.tool, second}
    candidates = [
        f"please run {ctx.tool} and {second} together on this change",
        f"please run {second} and {ctx.tool} together on this change",
    ]
    for prompt in candidates:
        base = ctx.case_dir()
        repo = ctx.repo(base)
        proc = ctx.dispatch(repo, "--prompt", prompt, "--json")
        payload = proc.payload()
        selection = (payload or {}).get("selection") or {}
        observed = f"mode={selection.get('mode')!r} reason={selection.get('reason')!r} tool={selection.get('tool')!r} exit={proc.code}"
        t.note(f"{prompt!r}: {observed}")
        if selection.get("mode") == "parked":
            t.check(
                selection.get("reason") == "ambiguous-selection",
                f"REG-23: parked without ambiguous-selection for {prompt!r}, observed {observed}",
            )
            t.check(proc.code == 3, f"REG-23: expected exit 3 for parked {prompt!r}, observed exit {proc.code}")
            t.check(ctx.record_files(repo) == [], f"REG-23: parked prompt {prompt!r} created a run record")
        else:
            t.check(
                selection.get("mode") != "fallback" and str(selection.get("tool")) in pair,
                f"REG-23: expected parked-ambiguous or autonomous pick from {sorted(pair)} for {prompt!r}, observed {observed}",
            )
            t.check(proc.code == 0, f"REG-23: expected exit 0 for {prompt!r}, observed exit {proc.code}")
            t.check(len(ctx.record_files(repo)) == 1, f"REG-23: autonomous prompt {prompt!r} recorded != 1 run")


def reg_24(ctx: Ctx, t: Tester) -> None:
    """A second live run for the same tool is refused; the slot frees at terminal."""
    base = ctx.case_dir()
    repo = ctx.repo(base)
    first = ctx.dispatch(repo, "--tool", ctx.tool, "--prompt", "first", "--json")
    t.check(first.code == 0, f"REG-24: first dispatch exit {first.code} != 0")
    run1 = str(json.loads(ctx.only_record(repo).read_text(encoding="utf-8"))["run_id"])
    second = ctx.dispatch(repo, "--tool", ctx.tool, "--prompt", "second", "--json")
    payload = second.payload()
    t.check(second.code == 3, f"REG-24: colliding dispatch exit {second.code} != 3")
    refusal = (payload or {}).get("refusal") or {}
    t.check(refusal.get("reason") == "same-tool-non-terminal-run", f"REG-24: refusal reason {refusal.get('reason')!r}")
    t.check(refusal.get("existing_run_id") == run1, "REG-24: refusal does not name the holding run")
    proc = ctx.transition(repo, run1, "blocked")
    t.check(proc.code == 3, f"REG-24: blocking the holder exit {proc.code} != 3")
    third = ctx.dispatch(repo, "--tool", ctx.tool, "--prompt", "third", "--json")
    t.check(third.code == 0, f"REG-24: dispatch after terminal exit {third.code} != 0")
    t.check(len(ctx.record_files(repo)) == 2, "REG-24: expected two run records after the slot freed")


def reg_25(ctx: Ctx, t: Tester) -> None:
    """fanout plan and dispatch --dry-run are pure: zero writes, byte-identical."""
    base = ctx.case_dir()
    repo = ctx.repo(base, with_playbook=True)
    second_tool, second_leg = "", ""
    # The first single-playbook candidate (name order) is the second
    # tool: if its leg is unsafe, fail that candidate and stop rather
    # than silently falling through to a later safe tool, which would
    # mask a registry leg escaping the repo root.
    for tool in ctx._sorted_tools(ctx.registry.get("tools", [])):
        playbooks = (tool.get("verification") or {}).get("playbooks") or []
        if len(playbooks) != 1 or str(tool["name"]) == ctx.tool:
            continue
        second_tool, second_leg = str(tool["name"]), str(playbooks[0])
        break
    t.check(bool(second_tool), "REG-25: no second single-playbook tool in the registry")
    if not second_tool:
        return
    safe_second_leg = ctx._safe_leg(second_leg)
    t.check(
        safe_second_leg is not None and "playbooks" in safe_second_leg.parts[:-1],
        f"REG-25: unsafe second registry leg: {second_leg!r}",
    )
    if safe_second_leg is None or "playbooks" not in safe_second_leg.parts[:-1]:
        return
    # ctx.repo(with_playbook=True) above already planted ctx.leg: a
    # second tool sharing that leg (Path equality also catches a
    # leading "./" spelling) must not be re-planted, or _plant_playbook's
    # O_EXCL would false-fail a valid registry. Any other spelling,
    # including a symlink alias, still goes through _plant_playbook
    # and fails closed there.
    if safe_second_leg != ctx._safe_leg(ctx.leg):
        try:
            ctx._plant_playbook(repo, second_leg)
        except ValueError as exc:
            t.check(False, f"REG-25: {exc}")
            return
    assignment = {
        "goal": "conformance reg25",
        "units": [
            {"id": "u1", "task": "first unit", "tool": ctx.tool, "verify": "exit 0"},
            {"id": "u2", "task": "second unit", "tool": second_tool, "verify": "exit 0"},
        ],
    }
    assignment_path = ctx.write_assignment(base, assignment)
    before = tree_snapshot(repo)
    plans = []
    for _ in range(2):
        proc = ctx.fanout(repo, "plan", "--assignment", str(assignment_path))
        t.check(proc.code == 0, f"REG-25: plan exit {proc.code} != 0")
        plans.append(proc.out)
    t.check(plans[0] == plans[1], "REG-25: plan output differs across re-runs")
    t.check(tree_snapshot(repo) == before, "REG-25: plan wrote into the repo")
    dries = []
    for _ in range(2):
        proc = ctx.fanout(repo, "dispatch", "--dry-run", "--assignment", str(assignment_path))
        t.check(proc.code == 0, f"REG-25: dispatch --dry-run exit {proc.code} != 0")
        dries.append(proc.out)
    t.check(dries[0] == dries[1], "REG-25: dry-run output differs across re-runs")
    t.check(tree_snapshot(repo) == before, "REG-25: dispatch --dry-run wrote into the repo")
    t.check(not (repo / ".gsd").exists(), "REG-25: .gsd appeared after pure operations")


def reg_26(ctx: Ctx, t: Tester) -> None:
    """Join re-runs are idempotent: done stays done, predicates never re-execute."""
    base = ctx.case_dir()
    repo = ctx.repo(base, with_playbook=True)
    # Script file in scratch (never an interpolated python3 -c string):
    # the counter sits next to the script, so the assertion proves the
    # predicate ran wherever fanout verify's cwd is, with no path
    # quoting or shell-metacharacter exposure.
    predicate_script = repo / "predicate.py"
    predicate_script.write_text(
        "from pathlib import Path\n"
        "Path(__file__).with_name('predicate-runs.txt').open('a', encoding='utf-8').write('x' + chr(10))\n",
        encoding="utf-8",
    )
    # Fixed relative argv, no absolute path interpolated: fanout runs
    # the predicate with cwd=repo, so "predicate.py" needs no shell
    # quoting at all and no tmp-path metacharacters can leak into the
    # orchestrator-supplied verify string. (Fanout executes verify via
    # its own shell by design for trusted orchestrator predicates; the
    # harness supplies only this fixed literal, never repo/tmp data.)
    predicate = "python3 predicate.py"
    # Distinguish executor failure from join idempotency with an
    # independent probe run in exec-list form (no shell): if this
    # fails, the failure is labelled as executor, not join behaviour,
    # and the counter assertions below are not reached.
    probe_script = base / "reg26-probe.py"
    probe_counter = base / "reg26-probe-runs.txt"
    probe_script.write_text(
        f"open({str(probe_counter)!r}, 'a', encoding='utf-8').write('x' + chr(10))\n",
        encoding="utf-8",
    )
    probe = subprocess.run(
        [sys.executable, "-B", str(probe_script)],
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        cwd=str(repo),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    t.check(
        probe.returncode == 0 and probe_counter.exists(),
        f"REG-26: verify executor probe failed "
        f"(probe exit {probe.returncode}: {(probe.stderr or probe.stdout).strip()[:200]})",
    )
    if probe.returncode != 0 or not probe_counter.exists():
        return
    assignment = {
        "goal": "conformance reg26",
        "units": [{"id": "u1", "task": "counted unit", "tool": ctx.tool, "verify": predicate}],
    }
    assignment_path = ctx.write_assignment(base, assignment)
    proc = ctx.fanout(repo, "dispatch", "--assignment", str(assignment_path))
    payload = proc.payload()
    t.check(proc.code == 0 and payload is not None, f"REG-26: dispatch exit {proc.code} != 0")
    if payload is None:
        return
    fanout_id = str(payload["fanout_id"])
    unit = payload["units"][0]
    run_id = str(unit["run_id"])
    results = {
        "fanout_id": fanout_id,
        "results": [
            {
                "id": "u1",
                "verdict": {
                    "leg": unit["workbook"],
                    "result": "pass",
                    "checks": [{"name": "verify", "evidence": {"command": "exit 0", "exit_code": 0}}],
                },
            }
        ],
    }
    results_path = ctx.write_assignment(base, results, "results")
    proc = ctx.fanout(repo, "join", "--fanout", fanout_id, "--results", str(results_path))
    t.check(proc.code == 0, f"REG-26: first join exit {proc.code} != 0")
    counter = repo / "predicate-runs.txt"
    lines_after_first = len(counter.read_text(encoding="utf-8").splitlines()) if counter.exists() else 0
    t.check(lines_after_first == 1, f"REG-26: predicate ran {lines_after_first} times on first join != 1")
    record_path = ctx.only_record(repo)
    bytes_after_first = record_path.read_bytes()
    proc = ctx.fanout(repo, "join", "--fanout", fanout_id, "--results", str(results_path))
    payload = proc.payload()
    t.check(proc.code == 0, f"REG-26: re-join exit {proc.code} != 0")
    units = (payload or {}).get("units") or []
    reason = str(units[0].get("reason", "")) if units else ""
    t.check("idempotent re-join" in reason, f"REG-26: re-join reason {reason!r} does not report idempotence")
    lines_after_second = len(counter.read_text(encoding="utf-8").splitlines()) if counter.exists() else 0
    t.check(lines_after_second == 1, f"REG-26: predicate re-executed on re-join ({lines_after_second} runs)")
    t.check(record_path.read_bytes() == bytes_after_first, "REG-26: run record mutated by the re-join")
    t.check(ctx.record_json(repo, run_id).get("status") == "done", "REG-26: run not done after joins")
    base2 = ctx.case_dir()
    repo2 = ctx.repo(base2, with_playbook=True)
    assignment2 = {
        "goal": "conformance reg26 blocked",
        "units": [{"id": "u9", "task": "blocked unit", "tool": ctx.tool, "verify": "exit 0"}],
    }
    path2 = ctx.write_assignment(base2, assignment2, "assignment-blocked")
    proc = ctx.fanout(repo2, "dispatch", "--assignment", str(path2))
    payload2 = proc.payload()
    t.check(proc.code == 0 and payload2 is not None, f"REG-26: blocked-fixture dispatch exit {proc.code} != 0")
    if payload2 is None:
        return
    fanout2 = str(payload2["fanout_id"])
    unit2 = payload2["units"][0]
    proc = ctx.transition(repo2, str(unit2["run_id"]), "blocked")
    t.check(proc.code == 3, f"REG-26: blocking the fixture run exit {proc.code} != 3")
    results2 = {
        "fanout_id": fanout2,
        "results": [
            {
                "id": "u9",
                "verdict": {
                    "leg": unit2["workbook"],
                    "result": "pass",
                    "checks": [{"name": "verify", "evidence": {"command": "exit 0", "exit_code": 0}}],
                },
            }
        ],
    }
    results2_path = ctx.write_assignment(base2, results2, "results-blocked")
    proc = ctx.fanout(repo2, "join", "--fanout", fanout2, "--results", str(results2_path))
    payload2 = proc.payload()
    units2 = (payload2 or {}).get("units") or []
    reason2 = str(units2[0].get("reason", "")) if units2 else ""
    t.check(proc.code == 1, f"REG-26: join over a blocked run exit {proc.code} != 1")
    t.check("already blocked (terminal)" in reason2, f"REG-26: blocked-join reason {reason2!r}")


def reg_27(ctx: Ctx, t: Tester) -> None:
    """The same transition issued twice applies once; the replay is refused."""
    base = ctx.case_dir()
    repo = ctx.repo(base)
    run_id = ctx.drive_to(t, repo, "running", base)
    first = ctx.transition(repo, run_id, "verifying")
    t.check(first.code == 0, f"REG-27: first verifying exit {first.code} != 0")
    second = ctx.transition(repo, run_id, "verifying")
    t.check(second.code == 3, f"REG-27: replayed verifying exit {second.code} != 3")
    record = ctx.record_json(repo, run_id)
    entries = [tr for tr in record["transitions"] if tr.get("from") == "running" and tr.get("to") == "verifying"]
    t.check(len(entries) == 1, f"REG-27: {len(entries)} running->verifying entries != 1")
    t.check(len(record["transitions"]) == 3, f"REG-27: {len(record['transitions'])} transitions recorded != 3")


def reg_28(ctx: Ctx, t: Tester) -> None:
    """Status/resume read terminal and parked runs; parked exits only via declared edges."""
    base = ctx.case_dir()
    repo = ctx.repo(base)
    done_id = ctx.drive_to(t, repo, "done", base)
    for command in ("status", "resume"):
        proc = ctx.runner(repo, command, "--run", done_id, "--json")
        payload = proc.payload()
        t.check(proc.code == 0, f"REG-28: {command} on done exit {proc.code} != 0")
        t.check(payload is not None and payload.get("terminal") is True, f"REG-28: {command} on done not terminal")
        t.check(payload is not None and payload.get("next_allowed") == [], "REG-28: done run reports allowed exits")
    base2 = ctx.case_dir()
    repo2 = ctx.repo(base2)
    parked_id = ctx.drive_to(t, repo2, "parked-hitl", base2)
    proc = ctx.status(repo2, parked_id)
    payload = proc.payload()
    t.check(proc.code == 0, f"REG-28: status on parked exit {proc.code} != 0")
    allowed = set((payload or {}).get("next_allowed") or [])
    t.check(allowed == {"running", "blocked", "failed"}, f"REG-28: parked next_allowed {sorted(allowed)}")
    proc = ctx.transition(repo2, parked_id, "running")
    t.check(proc.code == 0, f"REG-28: parked -> running exit {proc.code} != 0")


def reg_29(ctx: Ctx, t: Tester) -> None:
    """Deterministic/human blocks land in blocked_hitl; resume is the only way back."""
    for classification in ("fail_deterministic", "unverifiable", "blocked_on_human"):
        base = ctx.case_dir()
        repo = ctx.repo(base)
        phase = f"w2b-reg29-{classification.replace('_', '-')}"
        ctx.agentic_open(t, repo, base, phase, [claim("V-01")])
        proc = ctx.agentic(
            repo,
            "record",
            "--phase",
            phase,
            "--claim",
            "V-01",
            "--classification",
            classification,
            "--verifier-id",
            "verifier-2",
            "--verifier-kind",
            "command",
        )
        payload = proc.payload()
        t.check(proc.code == 0, f"REG-29: record[{classification}] exit {proc.code} != 0")
        t.check(payload is not None and payload.get("escalated") is True, f"REG-29: [{classification}] not escalated")
        state = ctx.agentic_state(repo, phase)
        t.check(state.get("status") == "blocked_hitl", f"REG-29: [{classification}] status {state.get('status')!r}")
        proc = ctx.agentic(repo, "gate", "--phase", phase)
        t.check(proc.code == 3, f"REG-29: gate[{classification}] exit {proc.code} != 3")
        if classification == "fail_deterministic":
            proc = ctx.agentic(
                repo,
                "record",
                "--phase",
                phase,
                "--claim",
                "V-01",
                "--classification",
                "pass",
                "--verifier-id",
                "verifier-2",
                "--verifier-kind",
                "command",
                "--output-digest",
                HEX64,
            )
            t.check(proc.code == 1, f"REG-29: record while blocked exit {proc.code} != 1")
            proc = ctx.agentic(repo, "resume", "--phase", phase)
            t.check(proc.code == 0, f"REG-29: resume exit {proc.code} != 0")
            state = ctx.agentic_state(repo, phase)
            t.check(state.get("status") == "verifying", "REG-29: resume did not return the phase to verifying")
            t.check(state.get("hitl") == [], "REG-29: resume did not clear the pending HITL question")


def reg_30(ctx: Ctx, t: Tester) -> None:
    """Non-fatal claims without a pass mark the gate partial; the phase completes."""
    base = ctx.case_dir()
    repo = ctx.repo(base)
    phase = "w2b-reg30"
    ctx.agentic_open(t, repo, base, phase, [claim("V-01"), claim("V-02", fatal=False)])
    proc = ctx.agentic(
        repo,
        "record",
        "--phase",
        phase,
        "--claim",
        "V-01",
        "--classification",
        "pass",
        "--verifier-id",
        "verifier-2",
        "--verifier-kind",
        "command",
        "--output-digest",
        HEX64,
    )
    t.check(proc.code == 0, f"REG-30: record exit {proc.code} != 0")
    proc = ctx.agentic(repo, "gate", "--phase", phase)
    payload = proc.payload()
    t.check(proc.code == 0, f"REG-30: gate exit {proc.code} != 0")
    t.check(payload is not None and payload.get("status") == "complete", "REG-30: phase did not complete")
    t.check(
        payload is not None and payload.get("partial") == ["V-02"],
        f"REG-30: partial {(payload or {}).get('partial')} != ['V-02']",
    )


# ---------------------------------------------------------------------------
# Registry + main.
# ---------------------------------------------------------------------------

CASES: list[tuple[str, Any]] = [
    ("REG-01", reg_01),
    ("REG-02", reg_02),
    ("REG-03", reg_03),
    ("REG-04", reg_04),
    ("REG-05", reg_05),
    ("REG-06", reg_06),
    ("REG-07", reg_07),
    ("REG-08", reg_08),
    ("REG-09", reg_09),
    ("REG-10", reg_10),
    ("REG-11", reg_11),
    ("REG-12", reg_12),
    ("REG-13", reg_13),
    ("REG-14", reg_14),
    ("REG-15", reg_15),
    ("REG-16", reg_16),
    ("REG-17", reg_17),
    ("REG-18", reg_18),
    ("REG-19", reg_19),
    ("REG-20", reg_20),
    ("REG-21", reg_21),
    ("REG-22", reg_22),
    ("REG-23", reg_23),
    ("REG-24", reg_24),
    ("REG-25", reg_25),
    ("REG-26", reg_26),
    ("REG-27", reg_27),
    ("REG-28", reg_28),
    ("REG-29", reg_29),
    ("REG-30", reg_30),
]


def run_case(ctx: Ctx, case_id: str, fn: Any) -> CaseResult:
    result = CaseResult(case_id=case_id, status="PASS")
    tester = Tester(result)
    try:
        fn(ctx, tester)
    except NotRun as exc:
        result.status = "NOT-RUN"
        result.reason = str(exc)
        return result
    except Exception:  # a harness-level error is a FAIL, never a silent skip
        result.status = "FAIL"
        result.failures.append("harness error:\n" + traceback.format_exc(limit=5))
        return result
    if result.failures:
        result.status = "FAIL"
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="run the full corpus (the CI entry point)")
    parser.add_argument("--only", action="append", default=[], help="case id to run (repeatable)")
    parser.add_argument("--report", type=Path, default=None, help="write a JSON report to this path")
    parser.add_argument("--keep-scratch", action="store_true", help="keep the scratch trees for debugging")
    args = parser.parse_args(argv)

    wanted = {item.upper() for item in args.only}
    unknown = wanted - {cid for cid, _ in CASES}
    if unknown:
        print(f"ERROR: unknown --only case id(s) {sorted(unknown)}", file=sys.stderr)
        return 2
    selected = [(cid, fn) for cid, fn in CASES if not wanted or cid in wanted]
    if not selected:
        print(f"ERROR: no cases match {sorted(wanted)}", file=sys.stderr)
        return 2

    try:
        ctx = Ctx(keep_scratch=args.keep_scratch)
    except Exception as exc:  # registry/fixture load failure is a usage error (exit 2)
        print(f"ERROR: harness setup failed: {exc}", file=sys.stderr)
        return 2
    print(f"conformance harness: fixture tool {ctx.tool!r}, leg {ctx.leg!r}")
    results: list[CaseResult] = []
    try:
        for case_id, fn in selected:
            result = run_case(ctx, case_id, fn)
            results.append(result)
            line = f"{case_id} {result.status} ({result.checks} checks)"
            if result.reason:
                line += f" -- {result.reason}"
            print(line)
            for failure in result.failures:
                print(f"  FAIL: {failure}")
            for note in result.evidence:
                print(f"  note: {note}")
    finally:
        ctx.cleanup()

    counts = {status: sum(1 for r in results if r.status == status) for status in ("PASS", "FAIL", "NOT-RUN")}
    print(f"summary: {counts['PASS']} pass, {counts['FAIL']} fail, {counts['NOT-RUN']} not-run, {len(results)} cases")
    if args.report is not None:
        report = {
            "fixture_tool": ctx.tool,
            "fixture_leg": ctx.leg,
            "summary": counts,
            "cases": [
                {
                    "id": r.case_id,
                    "status": r.status,
                    "checks": r.checks,
                    "failures": r.failures,
                    "evidence": r.evidence,
                    "reason": r.reason,
                }
                for r in results
            ],
        }
        try:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
        except OSError as exc:
            print(f"ERROR: could not write report to {args.report}: {exc}", file=sys.stderr)
            return 2
    return 1 if counts["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
