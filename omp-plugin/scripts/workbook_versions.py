#!/usr/bin/env python3
"""Workbook versioning + canary rollout (Core 40 F11).

Workbooks only. A versioned store keeps every registered version of a
workbook (content addressed by sha256) and two channels:

* ``stable`` -- the version normal dispatch resolves;
* ``canary`` -- a candidate version promoted alongside stable, with a
  traffic fraction, before it may become stable.

Lifecycle (each step is appended to the store's promotion log -- the
canary run records the F11 exercise files as evidence):

    register(name, content)          -> new immutable version N
    promote_canary(name, N, frac)    -> canary = N at fraction frac
    promote_stable(name)             -> stable = canary, canary cleared
    rollback(name)                   -> stable = previous stable,
                                        canary cleared

Rollback is refused when there is no previous stable. Resolution for a
deterministic routing key sends ``fraction`` of keys to the canary
version (sha256 bucket), the rest to stable -- the same key always
resolves to the same version, so a canary exercise is reproducible.

The store is one JSON file written atomically; versions are content
hashes plus metadata, never workbook bodies, and only workbook names
matching the registry pattern are accepted.

Standard library only. Exit codes: 0 ok, 1 failure, 2 usage error.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import re
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:  # non-POSIX: the lock is a no-op, reload discipline still applies
    fcntl = None  # type: ignore[assignment]

__all__ = ["VersionError", "WorkbookVersions", "exercise", "self_test", "main"]

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
STORE_VERSION = 1


class VersionError(RuntimeError):
    """A versioning operation was refused."""


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


class WorkbookVersions:
    """Version store over one JSON file (created on first write).

    Every operation (reads included) reloads the state from disk
    first, so two instances pointed at the same store (used
    alternately, the normal CLI pattern) never silently lose each
    other's writes; the save is an atomic replace. Mutations hold an
    exclusive advisory lock (fcntl.flock on a sibling .lock file) for
    the whole reload-mutate-save cycle, so concurrent writers
    serialise instead of overwriting each other with stale snapshots.
    """

    def __init__(self, store_path: Path) -> None:
        self.path = Path(store_path)
        self._state: dict[str, Any] = self._load()

    def _reload(self) -> None:
        self._state = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {"store_version": STORE_VERSION, "workbooks": {}, "log": []}
        try:
            state = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise VersionError(f"cannot read version store {self.path}: {exc}") from exc
        if not isinstance(state, dict) or state.get("store_version") != STORE_VERSION:
            raise VersionError(f"unsupported version store shape at {self.path}")
        if not isinstance(state.get("workbooks"), dict) or not isinstance(state.get("log"), list):
            raise VersionError(
                f"unsupported version store shape at {self.path}: workbooks must be an object, log a list"
            )
        for wb_name, wb in state["workbooks"].items():
            if not isinstance(wb, dict) or not isinstance(wb.get("versions"), dict):
                raise VersionError(f"unsupported version store shape at {self.path}: workbook {wb_name!r} is malformed")
            registered = set(wb["versions"])
            for field in ("stable",):
                if wb.get(field) is not None and str(wb[field]) not in registered:
                    raise VersionError(
                        f"inconsistent version store at {self.path}: workbook {wb_name!r} {field} points at an unregistered version"
                    )
            canary = wb.get("canary")
            if canary is not None and (not isinstance(canary, dict) or str(canary.get("version")) not in registered):
                raise VersionError(
                    f"inconsistent version store at {self.path}: workbook {wb_name!r} canary points at an unregistered version"
                )
            history = wb.get("history")
            if not isinstance(history, list) or any(str(v) not in registered for v in history):
                raise VersionError(
                    f"inconsistent version store at {self.path}: workbook {wb_name!r} history names an unregistered version"
                )
        for wb_name, wb in state["workbooks"].items():
            nxt = wb.get("next")
            if not isinstance(nxt, int) or isinstance(nxt, bool) or nxt < 1:
                raise VersionError(
                    f"unsupported version store shape at {self.path}: workbook {wb_name!r} next is not a positive int"
                )
            numeric = [int(v) for v in wb["versions"] if str(v).isdigit()]
            if numeric and nxt <= max(numeric):
                raise VersionError(
                    f"inconsistent version store at {self.path}: workbook {wb_name!r} next would overwrite a registered version"
                )
            for ver, meta in wb["versions"].items():
                if (
                    not isinstance(meta, dict)
                    or not isinstance(meta.get("sha256"), str)
                    or not isinstance(meta.get("bytes"), int)
                    or isinstance(meta.get("bytes"), bool)
                    or meta["bytes"] < 0
                ):
                    raise VersionError(
                        f"unsupported version store shape at {self.path}: workbook {wb_name!r} version {ver!r} metadata is malformed"
                    )
            canary = wb.get("canary")
            if canary is not None:
                fraction = canary.get("fraction") if isinstance(canary, dict) else None
                if (
                    not isinstance(fraction, (int, float))
                    or isinstance(fraction, bool)
                    or not 0.0 < float(fraction) <= 1.0
                ):
                    raise VersionError(
                        f"unsupported version store shape at {self.path}: workbook {wb_name!r} canary fraction is not in (0, 1]"
                    )
        seqs = [e.get("seq") for e in state["log"] if isinstance(e, dict)]
        if len(seqs) != len(state["log"]) or seqs != list(range(1, len(seqs) + 1)):
            raise VersionError(
                f"inconsistent version store at {self.path}: promotion log sequence is not 1..n in order"
            )
        return state

    @contextlib.contextmanager
    def _locked(self) -> Iterator[None]:
        """Hold the store's advisory lock for one mutation cycle."""
        if fcntl is None:
            yield
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            lock_path = self.path.with_name(self.path.name + ".lock")
            fh = lock_path.open("a", encoding="utf-8")
        except OSError as exc:
            raise VersionError(f"cannot lock version store {self.path}: {exc}") from exc
        with fh:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX)
            except OSError as exc:
                raise VersionError(f"cannot lock version store {self.path}: {exc}") from exc
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)

    def _save(self) -> None:
        tmp: Path | None = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            text = json.dumps(self._state, indent=2, sort_keys=True) + "\n"
            with tempfile.NamedTemporaryFile("w", dir=self.path.parent, delete=False, encoding="utf-8") as fh:
                tmp = Path(fh.name)
                fh.write(text)
            tmp.replace(self.path)
        except OSError as exc:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
            raise VersionError(f"cannot write version store {self.path}: {exc}") from exc

    def _workbook(self, name: str) -> dict[str, Any]:
        if not NAME_RE.fullmatch(name or ""):
            raise VersionError(f"invalid workbook name {name!r}")
        wb: dict[str, Any] = self._state["workbooks"].setdefault(
            name, {"versions": {}, "next": 1, "stable": None, "canary": None, "history": []}
        )
        return wb

    def _log(self, event: dict[str, Any]) -> None:
        event = {"seq": len(self._state["log"]) + 1, **event}
        self._state["log"].append(event)

    # -- operations ------------------------------------------------------
    def _register(self, name: str, content: bytes) -> int:
        self._reload()
        wb = self._workbook(name)
        version = int(wb["next"])
        if str(version) in wb["versions"]:
            raise VersionError(f"workbook {name!r} next counter {version} would overwrite a registered version")
        digest = _digest(content)
        for existing, meta in wb["versions"].items():
            if meta["sha256"] == digest:
                raise VersionError(f"workbook {name!r} content already registered as version {existing}")
        wb["versions"][str(version)] = {"sha256": digest, "bytes": len(content)}
        wb["next"] = version + 1
        if wb["stable"] is None:
            wb["stable"] = version
            wb["history"].append(version)
        self._log({"event": "register", "workbook": name, "version": version, "sha256": digest})
        self._save()
        return version

    def _promote_canary(self, name: str, version: int, *, fraction: float) -> None:
        self._reload()
        wb = self._workbook(name)
        if str(version) not in wb["versions"]:
            raise VersionError(f"workbook {name!r} has no version {version}")
        if version == wb["stable"]:
            raise VersionError(f"version {version} is already stable for {name!r}")
        if not 0.0 < fraction <= 1.0:
            raise VersionError("canary fraction must be in (0, 1]")
        wb["canary"] = {"version": version, "fraction": fraction}
        self._log({"event": "promote_canary", "workbook": name, "version": version, "fraction": fraction})
        self._save()

    def _promote_stable(self, name: str) -> int:
        self._reload()
        wb = self._workbook(name)
        canary = wb.get("canary")
        if not canary:
            raise VersionError(f"workbook {name!r} has no canary to promote")
        wb["stable"] = canary["version"]
        wb["history"].append(canary["version"])
        wb["canary"] = None
        self._log({"event": "promote_stable", "workbook": name, "version": wb["stable"]})
        self._save()
        return int(wb["stable"])

    def _rollback(self, name: str) -> int:
        self._reload()
        wb = self._workbook(name)
        history = wb["history"]
        if len(history) < 2:
            raise VersionError(f"workbook {name!r} has no previous stable to roll back to")
        history.pop()
        wb["stable"] = history[-1]
        wb["canary"] = None
        self._log({"event": "rollback", "workbook": name, "version": wb["stable"]})
        self._save()
        return int(wb["stable"])

    # -- locked mutation entry points --------------------------------------
    def register(self, name: str, content: bytes) -> int:
        with self._locked():
            return self._register(name, content)

    def promote_canary(self, name: str, version: int, *, fraction: float) -> None:
        with self._locked():
            self._promote_canary(name, version, fraction=fraction)

    def promote_stable(self, name: str) -> int:
        with self._locked():
            return self._promote_stable(name)

    def rollback(self, name: str) -> int:
        with self._locked():
            return self._rollback(name)

    # -- reads ------------------------------------------------------------
    def status(self, name: str) -> dict[str, Any]:
        self._reload()
        wb = self._workbook(name)
        return {
            "workbook": name,
            "versions": dict(wb["versions"]),
            "stable": wb["stable"],
            "canary": wb["canary"],
            "history": list(wb["history"]),
        }

    def promotion_log(self) -> list[dict[str, Any]]:
        self._reload()
        return list(self._state["log"])

    def resolve(self, name: str, routing_key: str) -> int | None:
        """Deterministic channel resolution for one routing key."""
        self._reload()
        wb = self._workbook(name)
        canary = wb.get("canary")
        if canary and str(canary.get("version")) in wb["versions"]:
            bucket = int(hashlib.sha256(routing_key.encode("utf-8")).hexdigest()[:8], 16)
            if bucket / 2**32 < float(canary["fraction"]):
                return int(canary["version"])
        stable: int | None = wb["stable"]
        return stable


def exercise(store_path: Path) -> dict[str, Any]:
    """The F11 live exercise: register, canary, promote, roll back."""
    store = WorkbookVersions(store_path)
    v1 = store.register("fix", b"# fix workbook v1\n")
    v2 = store.register("fix", b"# fix workbook v2\n")
    store.promote_canary("fix", v2, fraction=0.5)
    canary_split = {"canary": 0, "stable": 0}
    for i in range(200):
        canary_split["canary" if store.resolve("fix", f"key-{i}") == v2 else "stable"] += 1
    promoted = store.promote_stable("fix")
    rolled_back = store.rollback("fix")
    return {
        "versions": {"v1": v1, "v2": v2},
        "canary_split_200_keys": canary_split,
        "promoted_stable": promoted,
        "rolled_back_to": rolled_back,
        "final": store.status("fix"),
        "promotion_log": store.promotion_log(),
    }


def _self_test() -> int:
    checks: list[tuple[str, bool]] = []

    def check(name: str, cond: bool) -> None:
        checks.append((name, bool(cond)))

    with tempfile.TemporaryDirectory() as tmp:
        report = exercise(Path(tmp) / "versions.json")
        check("two versions registered", report["versions"] == {"v1": 1, "v2": 2})
        split = report["canary_split_200_keys"]
        check("canary split is partial both ways", 0 < split["canary"] < 200 and split["stable"] > 0)
        check("promote_stable lands the canary", report["promoted_stable"] == 2)
        check("rollback restores the previous stable", report["rolled_back_to"] == 1)
        check(
            "final stable is v1, canary cleared", report["final"]["stable"] == 1 and report["final"]["canary"] is None
        )
        events = [e["event"] for e in report["promotion_log"]]
        check(
            "promotion log narrates the whole exercise",
            events == ["register", "register", "promote_canary", "promote_stable", "rollback"],
        )
        # Refusals.
        store = WorkbookVersions(Path(tmp) / "versions.json")
        for fn, label in (
            (lambda: store.register("fix", b"# fix workbook v1\n"), "duplicate content refused"),
            (lambda: store.promote_canary("fix", 99, fraction=0.5), "unknown version refused"),
            (lambda: store.promote_canary("fix", 2, fraction=0.0), "zero fraction refused"),
            (lambda: store.promote_stable("fix"), "promote with no canary refused"),
            (lambda: store.rollback("fix"), "second rollback refused (no previous stable)"),
            (lambda: store.register("Bad Name", b"x"), "invalid workbook name refused"),
        ):
            try:
                fn()
                check(label, False)
            except VersionError:
                check(label, True)
        # Deterministic resolution: same key, same answer, across stores.
        store.promote_canary("fix", 2, fraction=0.5)
        first = store.resolve("fix", "key-7")
        check("resolution is deterministic", first == WorkbookVersions(store.path).resolve("fix", "key-7"))
    failed = [name for name, ok in checks if not ok]
    for name, ok in checks:
        print(f"{'ok' if ok else 'FAIL'}: {name}")
    print(f"workbook_versions self-test: {len(checks) - len(failed)}/{len(checks)} checks ok")
    return 1 if failed else 0


def self_test() -> int:
    return _self_test()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Workbook versioning + canary rollout (Core 40 F11).")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--exercise", action="store_true", help="run the F11 canary exercise")
    parser.add_argument("--store", type=Path, default=None, help="store path for --exercise")
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if args.exercise:
        with tempfile.TemporaryDirectory() as tmp:
            try:
                report = exercise(args.store or Path(tmp) / "versions.json")
            except VersionError as exc:
                print(f"workbook_versions: {exc}", file=sys.stderr)
                return 1
        print(json.dumps(report, indent=2, sort_keys=True))
        ok = report["rolled_back_to"] == 1 and report["promoted_stable"] == 2
        return 0 if ok else 1
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
