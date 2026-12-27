"""Global checkpoint capture/rollback (manifest schema frozen, phase 19).

One checkpoint captures every registered project: per project the files
(excluding ``.git/``, ``node_modules/`` and ``__pycache__/``) are blobbed
by sha256, a snapshot record is persisted, and a single manifest ties
the projects together with the triggering PR, the Solana devnet anchor
and the substrate adapter entries. Rollback is two-phase all-or-none:
every snapshot and blob is verified before any project is touched.

Before a rollback mutates anything, the pre-rollback state of every
project is persisted as an ordinary checkpoint and an intent record is
written under ``<store>/rollbacks/`` (``proposed`` -> ``active`` ->
``landed`` or ``held``). A rollback that was interrupted is marked
``held`` by the next operation on the store; rolling back to its
``backup_checkpoint_id`` recovers the earlier state.

Restoring replaces only what differs, each file through a same-directory
temporary file, and deletes unrecorded files only after every write from the
snapshot has succeeded. Tracked files under excluded directories are rewritten
from the index after those deletions, so that a ``.gitattributes`` or a file
about to be deleted does not affect them. Git ``HEAD`` and the index move
without touching the worktree.

The snapshot store and the project trees are untrusted: every write, delete
and mode change goes through a directory descriptor opened without following
links. Only permission bits are restored, and ``.git`` and the store are never
written to.
"""

from __future__ import annotations

import contextlib
import fcntl
import functools
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import stat
import subprocess
import tempfile
import unicodedata
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import (
    Any,
    Callable,
    Dict,
    Iterable,
    Iterator,
    List,
    Optional,
    Set,
    Tuple,
    TypeGuard,
)

__all__ = ["capture_checkpoint", "rollback_checkpoint", "validate_manifest"]

_EXCLUDED_DIRS = frozenset({".git", "node_modules", "__pycache__"})
_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
# Restore never sets set-id or sticky bits, whatever a record says.
_PERMISSION_BITS = 0o777
_HEX40 = re.compile(r"^[0-9a-fA-F]{40}$")
_HEX64 = re.compile(r"[0-9a-f]{64}")
_TOP_KEYS = frozenset(
    {"checkpoint_id", "created_at", "trigger_pr", "projects", "anchors", "substrate"}
)
_TRIGGER_PR_KEYS = frozenset({"repo", "number", "sha", "url"})
_PROJECT_KEYS = frozenset(
    {"name", "path", "head_sha", "dirty", "session_ids", "manifest_digest"}
)
_SOLANA_KEYS = frozenset({"network", "signature", "slot", "status"})
_SUBSTRATE_ENTRY_KEYS = frozenset({"digest", "status"})
_SOLANA_STATUSES = frozenset({"live", "simulated", "unavailable"})
_SUBSTRATE_STATUSES = frozenset({"live", "simulated", "unavailable"})
_OPEN_STATES = ("proposed", "active")

logger = logging.getLogger(__name__)


def _canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_int(value: Any) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _atomic_write(path: Path, data: bytes) -> None:
    """Write ``data`` so ``path`` holds the old or the new bytes, never a part."""
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise


def _fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_json(path: Path, obj: Any) -> None:
    text = json.dumps(obj, sort_keys=True, indent=2) + "\n"
    _atomic_write(path, text.encode("utf-8"))
    _fsync_dir(path.parent)


def _record_state(
    store_root: Path, intent: Dict[str, Any], state: str, reason: Optional[str] = None
) -> None:
    """Persist one rollback intent transition."""
    intent["state"] = state
    entry = {"state": state, "at": _utc_now()}
    if reason:
        entry["reason"] = reason
    intent["history"].append(entry)
    directory = store_root / "rollbacks"
    directory.mkdir(exist_ok=True)
    _write_json(directory / ("%s.json" % intent["rollback_id"]), intent)


def _hold_interrupted(store_root: Path) -> None:
    """Mark intents left open by a dead process as held (caller has the lock)."""
    for path in sorted((store_root / "rollbacks").glob("*.json")):
        try:
            intent = json.loads(path.read_text(encoding="utf-8"))
            state = intent["state"]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            logger.warning("unreadable rollback record %s: %s", path, exc)
            continue
        if state not in _OPEN_STATES:
            continue
        reason = "interrupted; pre-rollback checkpoint: %s" % intent.get(
            "backup_checkpoint_id"
        )
        logger.warning("rollback %s held: %s", intent.get("rollback_id"), reason)
        _record_state(store_root, intent, "held", reason)


@contextlib.contextmanager
def _store_lock(store_root: Path) -> Iterator[None]:
    """Serialise captures and rollbacks on one store, across processes."""
    store_root.mkdir(parents=True, exist_ok=True)
    with open(store_root / ".lock", "a", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        _hold_interrupted(store_root)
        yield


def _is_iso8601(value: Any) -> bool:
    if not isinstance(value, str) or not value:
        return False
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return False
    offset = parsed.utcoffset()
    if parsed.tzinfo is None or offset is None:
        return False
    return offset.total_seconds() == 0


def _check_exact_keys(
    obj: Any, expected: frozenset[str], label: str, errors: List[str]
) -> TypeGuard[Dict[str, Any]]:
    if not isinstance(obj, dict):
        errors.append("invalid field: %s must be an object" % label)
        return False
    for key in sorted(expected):
        if key not in obj:
            errors.append("missing field: %s.%s" % (label, key))
    for key in sorted(obj):
        if key not in expected:
            errors.append("invalid field: %s.%s is not allowed" % (label, key))
    return True


def validate_manifest(manifest: Any) -> None:
    """Raise ValueError naming missing/invalid fields if manifest is off-schema."""
    errors: List[str] = []
    if not isinstance(manifest, dict):
        raise ValueError("invalid field: manifest must be an object")
    _check_exact_keys(manifest, _TOP_KEYS, "manifest", errors)

    checkpoint_id = manifest.get("checkpoint_id")
    if "checkpoint_id" in manifest and not _is_safe_checkpoint_id(checkpoint_id):
        errors.append("invalid field: checkpoint_id must be a non-empty string")

    if "created_at" in manifest and not _is_iso8601(manifest.get("created_at")):
        errors.append(
            "invalid field: created_at must be an ISO8601 UTC timestamp string"
        )

    trigger_pr = manifest.get("trigger_pr")
    if _check_exact_keys(trigger_pr, _TRIGGER_PR_KEYS, "trigger_pr", errors):
        repo = trigger_pr.get("repo")
        if "repo" in trigger_pr and not (isinstance(repo, str) and repo):
            errors.append("invalid field: trigger_pr.repo must be a non-empty string")
        number = trigger_pr.get("number")
        if "number" in trigger_pr and not (_is_int(number) and number >= 0):
            errors.append("invalid field: trigger_pr.number must be an integer")
        for field in ("sha", "url"):
            value = trigger_pr.get(field)
            if field in trigger_pr and not (isinstance(value, str) and value):
                errors.append(
                    "invalid field: trigger_pr.%s must be a non-empty string" % field
                )

    projects = manifest.get("projects")
    if "projects" in manifest and not isinstance(projects, list):
        errors.append("invalid field: projects must be a list")
        projects = None
    if isinstance(projects, list):
        for index, project in enumerate(projects):
            label = "projects[%d]" % index
            if not _check_exact_keys(project, _PROJECT_KEYS, label, errors):
                continue
            for field in ("name", "path", "manifest_digest"):
                value = project.get(field)
                if field in project and not (isinstance(value, str) and value):
                    errors.append(
                        "invalid field: %s.%s must be a non-empty string"
                        % (label, field)
                    )
            head_sha = project.get("head_sha")
            if "head_sha" in project and not (
                head_sha is None or (isinstance(head_sha, str) and head_sha)
            ):
                errors.append(
                    "invalid field: %s.head_sha must be a string or null" % label
                )
            if "dirty" in project and not isinstance(project.get("dirty"), bool):
                errors.append("invalid field: %s.dirty must be a boolean" % label)
            session_ids = project.get("session_ids")
            if "session_ids" in project and not (
                isinstance(session_ids, list)
                and all(isinstance(v, str) for v in session_ids)
            ):
                errors.append(
                    "invalid field: %s.session_ids must be a list of strings" % label
                )

    anchors = manifest.get("anchors")
    if _check_exact_keys(anchors, frozenset({"solana"}), "anchors", errors):
        solana = anchors.get("solana")
        if _check_exact_keys(solana, _SOLANA_KEYS, "anchors.solana", errors):
            if "network" in solana and solana.get("network") != "devnet":
                errors.append(
                    "invalid field: anchors.solana.network must be exactly 'devnet'"
                )
            status = solana.get("status")
            if "status" in solana and status not in _SOLANA_STATUSES:
                errors.append(
                    "invalid field: anchors.solana.status must be one of "
                    "live/simulated/unavailable"
                )
            if status == "live":
                signature = solana.get("signature")
                if not (isinstance(signature, str) and signature):
                    errors.append(
                        "invalid field: anchors.solana.signature must be a "
                        "non-empty string when status is live"
                    )
                slot = solana.get("slot")
                if not (_is_int(slot) and slot >= 0):
                    errors.append(
                        "invalid field: anchors.solana.slot must be an integer "
                        "when status is live"
                    )
            elif status in _SOLANA_STATUSES:
                if solana.get("signature") is not None:
                    errors.append(
                        "invalid field: anchors.solana.signature must be null "
                        "when status is not live"
                    )
                if solana.get("slot") is not None:
                    errors.append(
                        "invalid field: anchors.solana.slot must be null "
                        "when status is not live"
                    )

    substrate = manifest.get("substrate")
    if "substrate" in manifest and not isinstance(substrate, dict):
        errors.append("invalid field: substrate must be an object")
    elif isinstance(substrate, dict):
        for resource in sorted(substrate):
            entry = substrate[resource]
            label = "substrate.%s" % resource
            if not _check_exact_keys(entry, _SUBSTRATE_ENTRY_KEYS, label, errors):
                continue
            digest = entry.get("digest")
            if "digest" in entry and not (isinstance(digest, str) and digest):
                errors.append(
                    "invalid field: %s.digest must be a non-empty string" % label
                )
            if "status" in entry and entry.get("status") not in _SUBSTRATE_STATUSES:
                errors.append(
                    "invalid field: %s.status must be one of "
                    "live/simulated/unavailable" % label
                )

    if errors:
        raise ValueError("; ".join(errors))


def _git_head_and_dirty(project_path: Path) -> Tuple[Optional[str], bool]:
    """Return (head_sha, dirty); (None, False) when not a git repository."""
    try:
        head = subprocess.run(
            ["git", "-C", str(project_path), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except Exception:
        return None, False
    if head.returncode != 0:
        return None, False
    head_sha = (head.stdout or "").strip() or None
    dirty = False
    try:
        status = subprocess.run(
            ["git", "-C", str(project_path), "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if status.returncode == 0:
            dirty = bool((status.stdout or "").strip())
    except Exception:
        dirty = False
    return head_sha, dirty


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def _is_safe_checkpoint_id(value: Any) -> bool:
    """True when ``value`` is a safe single path component."""
    if not isinstance(value, str) or not value:
        return False
    if value in (".", ".."):
        return False
    if "/" in value or "\\" in value or "\0" in value:
        return False
    try:
        if Path(value).is_absolute():
            return False
    except Exception:
        return False
    if ".." in Path(value).parts or "." in Path(value).parts:
        return False
    return True


def _is_safe_project_name(name: Any) -> TypeGuard[str]:
    if not isinstance(name, str) or not name:
        return False
    # F-2: "manifest" is reserved for checkpoint_dir/manifest.json; a
    # project with that name would have its snapshot overwritten.
    if name == "manifest":
        return False
    if name in (".", ".."):
        return False
    if "/" in name or "\\" in name or "\0" in name:
        return False
    try:
        if Path(name).is_absolute():
            return False
    except Exception:
        return False
    if ".." in Path(name).parts or "." in Path(name).parts:
        return False
    return True


def _excluded(name: str) -> bool:
    # A case-insensitive filesystem opens NODE_MODULES as node_modules.
    return name.casefold() in _EXCLUDED_DIRS


def _raise_walk_error(error: OSError) -> None:
    raise error


def _walk_project(
    root: Path, store_root: Path
) -> Iterator[Tuple[Path, List[str], List[str]]]:
    """``os.walk`` minus machinery dirs and the store; unreadable dirs raise."""
    for dirpath, dirnames, filenames in os.walk(root, onerror=_raise_walk_error):
        current = Path(dirpath)
        if _is_relative_to(current.resolve(), store_root):
            dirnames[:] = []
            continue
        dirnames[:] = sorted(
            d
            for d in dirnames
            if not _excluded(d)
            and not _is_relative_to((current / d).resolve(), store_root)
        )
        yield current, dirnames, sorted(filenames)


def _resolves_into(path: Path, parent: Path) -> bool:
    try:
        return _is_relative_to(path.resolve(), parent)
    except (OSError, RuntimeError):  # symlink loop
        return False


def _scan_project(
    root: Path, store_root: Path
) -> Tuple[List[Tuple[str, Path]], List[Dict[str, str]], List[str]]:
    """Return sorted (files, symlinks, directories) of one project tree."""
    files: List[Tuple[str, Path]] = []
    symlinks: List[Dict[str, str]] = []
    dirs: List[str] = []
    for current, dirnames, filenames in _walk_project(root, store_root):
        for filename in filenames:
            # A ".git" file is git metadata: never captured, so never restored.
            if filename.casefold() == ".git":
                continue
            candidate = current / filename
            is_link = candidate.is_symlink()
            if not is_link and not candidate.is_file():
                continue
            if _resolves_into(candidate, store_root):
                continue
            rel = candidate.relative_to(root).as_posix()
            if is_link:
                symlinks.append({"path": rel, "target": os.readlink(candidate)})
            else:
                files.append((rel, candidate))
        for d in dirnames:
            full = current / d
            if full.is_symlink():
                symlinks.append(
                    {
                        "path": full.relative_to(root).as_posix(),
                        "target": os.readlink(full),
                    }
                )
            elif full.is_dir():
                dirs.append(full.relative_to(root).as_posix())
    files.sort()
    symlinks.sort(key=lambda e: e["path"])
    dirs.sort()
    return files, symlinks, dirs


def _normalize_anchor(anchor: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if anchor is None:
        return {
            "network": "devnet",
            "signature": None,
            "slot": None,
            "status": "simulated",
        }
    return {
        "network": anchor.get("network", "devnet"),
        "signature": anchor.get("signature"),
        "slot": anchor.get("slot"),
        "status": anchor.get("status", "simulated"),
    }


def capture_checkpoint(
    *,
    projects: List[Dict[str, Any]],
    trigger_pr: Dict[str, Any],
    store_dir: str,
    sessions: Optional[Dict[str, Any]] = None,
    adapters: Optional[Dict[str, Any]] = None,
    anchor: Optional[Callable[[str, str], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Capture one checkpoint.

    ``anchor(digest, checkpoint_id)`` is called once the capture is complete;
    ``digest`` is the sha256 of the canonical manifest without ``anchors``.
    """
    store_root = Path(store_dir).expanduser().resolve()
    with _store_lock(store_root):
        manifest, _records = _capture(
            store_root,
            projects=projects,
            trigger_pr=trigger_pr,
            sessions=sessions,
            adapters=adapters,
            anchor=anchor,
        )
    return manifest


def _capture(
    store_root: Path,
    *,
    projects: List[Dict[str, Any]],
    trigger_pr: Dict[str, Any],
    sessions: Optional[Dict[str, Any]] = None,
    adapters: Optional[Dict[str, Any]] = None,
    anchor: Optional[Callable[[str, str], Dict[str, Any]]] = None,
) -> Tuple[Dict[str, Any], Dict[str, Dict[str, Any]]]:
    """Persist a checkpoint; return (manifest, snapshot records by name)."""
    blobs_dir = store_root / "blobs"
    blobs_dir.mkdir(parents=True, exist_ok=True)

    created_at = _utc_now()
    sessions = sessions or {}

    # F-1/F-2/F-3: validate project names, duplicates, and sessions types
    # before any filesystem use.
    if not isinstance(projects, list) or not projects:
        raise ValueError("projects must be a non-empty list")
    seen_names: Set[str] = set()
    for project in projects:
        if not isinstance(project, dict):
            raise ValueError("project must be an object")
        raw_name = project.get("name")
        if not _is_safe_project_name(raw_name):
            raise ValueError("invalid project name: %r" % (raw_name,))
        if raw_name in seen_names:
            raise ValueError("duplicate project name: %r" % (raw_name,))
        seen_names.add(raw_name)
        if not isinstance(project.get("path"), str) or not project.get("path"):
            raise ValueError("project path must be a non-empty string")
    if sessions is not None and not isinstance(sessions, dict):
        raise ValueError("sessions must be an object")
    if isinstance(sessions, dict):
        for key, value in sessions.items():
            if not isinstance(key, str):
                raise ValueError("sessions keys must be strings")
            if value is None:
                continue
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise ValueError("sessions values must be a list of strings")

    snapshot_records: List[Dict[str, Any]] = []
    for project in projects:
        name = str(project["name"])
        raw_path = str(project["path"])
        project_root = Path(raw_path).expanduser().resolve()
        # F-1: missing/non-directory projects are invalid; a typo path
        # inside allowed roots must not silently capture [].
        if not project_root.is_dir():
            raise ValueError(
                "project path does not exist or is not a directory: %s" % raw_path
            )
        if project_root == store_root or _is_relative_to(project_root, store_root):
            raise ValueError("project path overlaps store directory: %s" % raw_path)
        head_sha, dirty = _git_head_and_dirty(project_root)
        session_ids = list(sessions.get(name, []) or [])

        # F-2: symlinks and (empty) directories are recorded so rollback can
        # restore the captured tree byte-identically.
        # "directories" is every directory, empty or not; "empty_dirs" is only
        # the frozen name of the record key.
        found, symlinks, directories = _scan_project(project_root, store_root)
        files: List[Dict[str, Any]] = []
        for rel, full_path in found:
            # One descriptor, so the mode and the bytes belong to the same file.
            with full_path.open("rb") as handle:
                mode = stat.S_IMODE(os.fstat(handle.fileno()).st_mode) & _PERMISSION_BITS
                data = handle.read()
            digest = _sha256_hex(data)
            blob_path = blobs_dir / digest
            # Re-write a blob whose bytes do not match its name.
            if not blob_path.is_file() or blob_path.read_bytes() != data:
                _atomic_write(blob_path, data)
            files.append({"path": rel, "sha256": digest, "mode": mode})

        # Through no-follow descriptors: a directory swapped for a symlink since
        # the scan fails the capture instead of lending its target's mode.
        dir_modes: Dict[str, int] = {}
        for rel in directories:
            with _open_dir(project_root, PurePosixPath(rel).parts) as fd:
                dir_modes[rel] = stat.S_IMODE(os.fstat(fd).st_mode)

        record = {
            "name": name,
            "path": raw_path,
            "head_sha": head_sha,
            "dirty": dirty,
            "session_ids": session_ids,
            "files": files,
            "symlinks": symlinks,
            "empty_dirs": directories,
            "directories": list(directories),
            "dir_modes": dir_modes,
            # Directory symlinks are listed in "symlinks"; records without
            # this mark must not delete the ones found at restore time.
            "dir_symlinks": True,
        }
        if (project_root / ".git").exists():
            record["branch"] = _git_optional(
                project_root, "symbolic-ref", "-q", "--short", "HEAD"
            )
        snapshot_records.append(record)
    _fsync_dir(blobs_dir)

    digests = [
        _sha256_hex(_canonical(record)) for record in snapshot_records
    ]
    checkpoint_core = {
        "trigger_pr": trigger_pr,
        "created_at": created_at,
        "project_digests": sorted(digests),
    }
    checkpoint_id = "ckpt-" + _sha256_hex(_canonical(checkpoint_core))[:16]

    checkpoint_dir = store_root / checkpoint_id
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    manifest_projects: List[Dict[str, Any]] = []
    for record, digest in zip(snapshot_records, digests):
        snapshot_path = checkpoint_dir / ("%s.json" % record["name"])
        _write_json(snapshot_path, record)
        manifest_projects.append(
            {
                "name": record["name"],
                "path": record["path"],
                "head_sha": record["head_sha"],
                "dirty": record["dirty"],
                "session_ids": record["session_ids"],
                "manifest_digest": digest,
            }
        )

    substrate: Dict[str, Any] = {}
    if adapters:
        payload = {
            "checkpoint_id": checkpoint_id,
            "trigger_pr": {
                field: trigger_pr.get(field)
                for field in ("repo", "number", "sha", "url")
            }
            if isinstance(trigger_pr, dict)
            else trigger_pr,
            "projects": [
                {"name": p["name"], "manifest_digest": p["manifest_digest"]}
                for p in manifest_projects
            ],
        }
        fallback_digest = _sha256_hex(_canonical(payload))
        for resource, adapter in adapters.items():
            try:
                result = adapter.capture(payload)
            except Exception:
                substrate[str(resource)] = {
                    "digest": fallback_digest,
                    "status": "unavailable",
                }
                continue
            if isinstance(result, dict):
                digest_value = result.get("digest") or fallback_digest
                status_value = result.get("status")
                if status_value not in _SUBSTRATE_STATUSES:
                    status_value = "unavailable"
                substrate[str(resource)] = {
                    "digest": str(digest_value),
                    "status": status_value,
                }
            else:
                substrate[str(resource)] = {
                    "digest": fallback_digest,
                    "status": "unavailable",
                }

    manifest = {
        "checkpoint_id": checkpoint_id,
        "created_at": created_at,
        "trigger_pr": {
            field: (trigger_pr.get(field) if isinstance(trigger_pr, dict) else None)
            for field in ("repo", "number", "sha", "url")
        },
        "projects": manifest_projects,
        "substrate": substrate,
    }
    anchored: Optional[Dict[str, Any]] = None
    if anchor is not None:
        try:
            anchored = anchor(_sha256_hex(_canonical(manifest)), checkpoint_id)
        except Exception as exc:
            logger.warning("anchor failed: %s", exc)
        if not isinstance(anchored, dict):
            anchored = {"status": "unavailable"}
    manifest["anchors"] = {"solana": _normalize_anchor(anchored)}
    # Written last: a checkpoint exists once its manifest does.
    _write_json(checkpoint_dir / "manifest.json", manifest)
    _fsync_dir(store_root)
    return manifest, {record["name"]: record for record in snapshot_records}


def _check_snapshot_path(
    rel: str, root: Path, directory: bool = False, digest: Optional[str] = None
) -> None:
    """Raise ValueError unless ``rel`` is lexically inside the project.

    ``digest`` is the recorded sha256 of a file entry.
    """
    if (
        not rel
        or "\0" in rel
        or rel == "."
        or rel.startswith("/")
        or rel.startswith("\\")
        or Path(rel).is_absolute()
        # "./a", "a//b" and "a/" would be written, then deleted as unrecorded.
        or rel != PurePosixPath(rel).as_posix()
    ):
        raise ValueError("unsafe path in snapshot: %s" % rel)
    parts = Path(rel).parts
    if ".." in parts or "." in parts or not parts:
        raise ValueError("unsafe path in snapshot: %s" % rel)
    # Capture never descends into these, so writing there is tampering. A file
    # or link may be *named* node_modules or __pycache__, but never .git.
    if any(map(_excluded, parts if directory else parts[:-1])):
        raise ValueError("unsafe path in snapshot: %s" % rel)
    if parts[-1].casefold() == ".git":
        # Older captures recorded ".git" link files. Rewriting one with the
        # bytes it already holds is harmless; anything else is tampering.
        link = root / rel
        if not (
            link.is_file()
            and not link.is_symlink()
            and _sha256_hex(link.read_bytes()) == digest
        ):
            raise ValueError("unsafe path in snapshot: %s" % rel)


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, timeout=30
    )
    if result.returncode != 0:
        raise OSError("git %s failed: %s" % (args[0], result.stderr.strip()))
    return result.stdout.strip()


def _git_optional(root: Path, *args: str) -> Optional[str]:
    try:
        return _git(root, *args) or None
    except (OSError, subprocess.SubprocessError):
        return None


def _restore_head(
    root: Path,
    record: Dict[str, Any],
    keep_ref: Optional[str] = None,
    moved: Optional[List[Tuple[str, Optional[str], str]]] = None,
    expect: Optional[str] = None,
) -> None:
    """Point HEAD and the index at the recorded commit, leaving files alone.

    The recorded branch is re-attached when there is one, and moved only while
    it holds ``expect`` (default: what it holds now). With ``keep_ref``,
    commits that the move would leave behind stay reachable under it. A moved
    branch is appended to ``moved`` as ``(branch, previous tip, new tip)`` at
    once, so it is known even when a later step fails.
    """
    head_sha = _recorded_head(root, record)
    if head_sha is None:
        return
    current = _git_optional(root, "rev-parse", "--verify", "-q", "HEAD")
    if keep_ref and current and current != head_sha:
        _git(root, "update-ref", keep_ref + "/HEAD", current)
    branch = record.get("branch")
    if branch:
        ref = "refs/heads/%s" % branch
        tip = _git_optional(root, "rev-parse", "--verify", "-q", ref)
        # HEAD is per worktree: a match means this worktree holds the branch.
        # Otherwise let git say whether another one does (checked out, rebasing,
        # bisecting): forcing the branch onto itself changes nothing.
        if (
            tip
            and _git_optional(root, "symbolic-ref", "-q", "HEAD") != ref
            and not _held_by_own_operation(root, ref)
        ):
            try:
                _git(root, "branch", "-f", "--no-track", "--", branch, ref)
            except OSError as exc:
                raise OSError("refusing to move branch %s: %s" % (branch, exc)) from exc
        if keep_ref and tip and tip != head_sha:
            _git(root, "update-ref", keep_ref + "/branch", tip)
        # Fails rather than drop a commit made since "tip" was read.
        _git(root, "update-ref", ref, head_sha, expect or tip or "")
        if moved is not None and tip != head_sha:
            moved.append((branch, tip, head_sha))
        _git(root, "symbolic-ref", "HEAD", ref)
    # A record without a "branch" key says nothing about attachment: stay on
    # the current branch when it already points at the commit.
    elif not (
        "branch" not in record
        and current == head_sha
        and _git_optional(root, "symbolic-ref", "-q", "HEAD")
    ):
        _git(root, "update-ref", "--no-deref", "HEAD", head_sha)
    # A successful rollback leaves nothing staged, by design. A failed one gets
    # the previous index back in _revert; the refs under keep_ref stay.
    _git(root, "reset", "-q")


def _held_by_own_operation(root: Path, ref: str) -> bool:
    """True when this worktree's own rebase or bisect is what holds ``ref``."""
    names = {ref, ref[len("refs/heads/") :]}
    for state in (
        "rebase-merge/head-name",
        # "rebase --update-refs" holds the branches lower in the stack too.
        "rebase-merge/update-refs",
        "rebase-apply/head-name",
        "BISECT_START",
    ):
        path = root / _git(root, "rev-parse", "--git-path", state)
        if path.is_file():
            held = path.read_text(encoding="utf-8", errors="surrogateescape")
            if names.intersection(held.splitlines()):
                return True
    return False


def _recorded_head(root: Path, record: Dict[str, Any]) -> Optional[str]:
    """The commit to restore, when ``root`` is a repository and one is recorded."""
    head_sha = record.get("head_sha")
    if (
        isinstance(head_sha, str)
        and _HEX40.match(head_sha)
        and (root / ".git").exists()
    ):
        return head_sha
    return None


def _is_excluded(rel: str) -> bool:
    """True inside an excluded directory; a *file* of that name is captured."""
    return any(map(_excluded, PurePosixPath(rel).parts[:-1]))


def _blocking_parent(root: Path, rel: str) -> Optional[Path]:
    """The first parent of ``rel`` that is a symlink or a non-directory."""
    current = root
    for part in PurePosixPath(rel).parts[:-1]:
        current = current / part
        if current.is_symlink() or (current.exists() and not current.is_dir()):
            return current
    return None


def _git_bytes(root: Path, *args: str) -> bytes:
    result = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, timeout=30
    )
    if result.returncode != 0:
        raise OSError(
            "git %s failed: %s" % (args[0], os.fsdecode(result.stderr).strip())
        )
    return result.stdout


def _ls_files(root: Path, listing: str) -> List[bytes]:
    listed = _git_bytes(root, "ls-files", "-z", listing)
    return [raw for raw in listed.split(b"\0") if raw]


def _skip_worktree(root: Path) -> Set[bytes]:
    """Index paths git leaves alone in the worktree."""
    return {line[2:] for line in _ls_files(root, "-t") if line.startswith(b"S ")}


def _index_executables(root: Path) -> Dict[str, bool]:
    """Executable bit of every regular file in the index."""
    result: Dict[str, bool] = {}
    for line in _ls_files(root, "--stage"):
        info, _, raw = line.partition(b"\t")
        if info.startswith((b"100644 ", b"100755 ")):
            result[os.fsdecode(raw)] = info.startswith(b"100755 ")
    return result


def _index_parts(rel: str) -> Tuple[str, ...]:
    """Components of an index path restore may act on."""
    parts = PurePosixPath(rel).parts
    # A crafted index can name anything: stay inside root and out of .git.
    if rel.startswith("/") or any(
        part == ".." or part.casefold() == ".git" for part in parts
    ):
        raise OSError("unsafe path in index: %s" % rel)
    return parts


def _index_only_excluded(root: Path, head_sha: str) -> List[str]:
    """Excluded files the index holds and ``head_sha`` lacks."""
    listed = _git_bytes(root, "ls-tree", "-r", "-z", "--name-only", head_sha)
    extra = set(_ls_files(root, "--cached")) - set(listed.split(b"\0"))
    extra -= _skip_worktree(root)
    return [rel for rel in map(os.fsdecode, sorted(extra)) if _is_excluded(rel)]


def _drop_excluded(
    root: Path, store_root: Path, rels: List[str], record: Dict[str, Any]
) -> None:
    """Delete those files, and directories left empty, as a checkout would.

    Runs before ``_restore_tree``: they can stand where it writes, and capture
    never holds them. A revert rewrites them from the saved index. Directories
    ``record`` holds stay.
    """
    if not rels:
        return
    keep = set(record.get("empty_dirs", []) or record.get("directories", []) or [])
    for rel in rels:
        parts = _index_parts(rel)
        if _blocking_parent(root, rel) or _is_relative_to(root / rel, store_root):
            continue
        with contextlib.suppress(FileNotFoundError):
            with _open_dir(root, parts[:-1]) as fd:
                status = _lstat_at(fd, parts[-1])
                # A directory is a submodule or holds someone else's files.
                if status is None or stat.S_ISDIR(status.st_mode):
                    continue
                os.unlink(parts[-1], dir_fd=fd)
            for depth in range(len(parts) - 1, 0, -1):
                with _open_dir(root, parts[: depth - 1]) as fd:
                    if "/".join(parts[:depth]) in keep:
                        break
                    try:
                        os.rmdir(parts[depth - 1], dir_fd=fd)
                    except OSError:  # not empty
                        break


def _restore_tracked_excluded(
    root: Path,
    store_root: Path,
    recorded: Optional[Set[str]] = None,
    errors: Optional[List[str]] = None,
) -> None:
    """Rewrite from the index the modified tracked files capture never holds.

    Git only supplies the bytes; they are written like any other restored file.
    A file or symlink where a parent directory belongs is never followed. With
    ``recorded`` (the record's files and links) it fails the restore unless it
    is one of them; without, the entries under it are skipped. A failure on one
    file raises; with ``errors`` it is collected there and the rest still run.
    """
    modified = set(_ls_files(root, "--modified"))
    skipped = _skip_worktree(root)
    for line in _ls_files(root, "--stage"):
        info, _, raw = line.partition(b"\t")
        kind, sha, stage = info.decode("ascii").split()
        rel = os.fsdecode(raw)
        if (
            # A failed rollback puts a conflicted index back; no one side of
            # a conflict is the file to write.
            stage != "0"
            or raw in skipped
            or kind == "160000"  # a submodule
            or not _is_excluded(rel)
        ):
            continue
        with _tolerate(rel, errors):
            parts = _index_parts(rel)
            # Before "modified": git can read the file through a symlinked parent.
            blocker = _blocking_parent(root, rel)
            if blocker is not None:
                if recorded is None or blocker.relative_to(root).as_posix() in recorded:
                    continue
                raise OSError("refusing to replace %s" % blocker)
            if raw not in modified:
                continue
            path = root / rel
            if _is_relative_to(path, store_root) or (
                path.is_dir() and not path.is_symlink()
            ):
                raise OSError("refusing to replace %s" % path)
            with _open_dir(root, parts[:-1], make_for=store_root) as fd:
                if kind == "120000":
                    target = os.fsdecode(_git_bytes(root, "cat-file", "blob", sha))
                    create = functools.partial(os.symlink, target, dir_fd=fd)
                else:
                    data = _git_bytes(
                        root, "cat-file", "--filters", "--path=" + rel, sha
                    )
                    create = functools.partial(
                        _create_file,
                        fd,
                        data=data,
                        mode=None,
                        executable=kind == "100755",
                    )
                _replace(fd, parts[-1], path, store_root, create)


def _index_path(root: Path) -> Path:
    return root / _git(root, "rev-parse", "--git-path", "index")


def _read_index(root: Path) -> Optional[bytes]:
    path = _index_path(root)
    return path.read_bytes() if path.is_file() else None


def _write_index(root: Path, data: bytes) -> None:
    """Put a saved index back, under git's own ``index.lock`` protocol."""
    path = _index_path(root)
    if path.is_file() and path.read_bytes() == data:
        return
    lock = path.with_name(path.name + ".lock")
    fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(lock, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(lock)
        raise


@contextlib.contextmanager
def _tolerate(rel: str, errors: Optional[List[str]]) -> Iterator[None]:
    """Collect a failure on one path into ``errors``; raise it without one."""
    try:
        yield
    # SubprocessError: a git that times out (a hung smudge filter, say).
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        if errors is None:
            raise
        errors.append("%s: %s" % (rel, exc))


def _lstat_at(dir_fd: int, name: str) -> Optional[os.stat_result]:
    try:
        return os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    except FileNotFoundError:
        return None


def _make_dir(dir_fd: int, name: str, path: Path, store_root: Path) -> None:
    """Make ``name`` a real directory, removing only what a backup holds."""
    status = _lstat_at(dir_fd, name)
    if status is not None:
        if stat.S_ISDIR(status.st_mode):
            return
        # Backups hold regular files, and links that do not lead into the store.
        # Anything created meanwhile makes mkdir raise below: fail closed.
        if not (stat.S_ISREG(status.st_mode) or stat.S_ISLNK(status.st_mode)) or (
            stat.S_ISLNK(status.st_mode) and _resolves_into(path, store_root)
        ):
            raise OSError("refusing to remove %s: no backup holds it" % path)
        os.unlink(name, dir_fd=dir_fd)
    os.mkdir(name, dir_fd=dir_fd)


@contextlib.contextmanager
def _open_dir(
    root: Path, parts: Tuple[str, ...], make_for: Optional[Path] = None
) -> Iterator[int]:
    """A descriptor of ``root/parts``, reached without following any symlink.

    With ``make_for`` (the store root), missing components are created.
    """
    fd = os.open(root, _DIR_FLAGS)
    try:
        current = root
        for part in parts:
            current = current / part
            if make_for is not None:
                _make_dir(fd, part, current, make_for)
            child = os.open(part, _DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
            # By inode, so no other spelling of the store gets written into.
            if make_for is not None and os.path.samestat(
                os.fstat(fd), os.stat(make_for)
            ):
                raise OSError("refusing to write into the store: %s" % current)
        yield fd
    finally:
        os.close(fd)


def _chmod_dir(root: Path, parts: Tuple[str, ...], mode: int) -> None:
    with _open_dir(root, parts) as fd:
        current = stat.S_IMODE(os.fstat(fd).st_mode)
        # Special bits the directory already has stay; none are ever added.
        wanted = (current & ~_PERMISSION_BITS) | (mode & _PERMISSION_BITS)
        if current != wanted:
            os.fchmod(fd, wanted)


def _restore_parts(
    root: Path,
    store_root: Path,
    rel: str,
    directory: bool = False,
    digest: Optional[str] = None,
) -> Tuple[str, ...]:
    """Components of a recorded path that restore may write to."""
    _check_snapshot_path(rel, root, directory, digest)
    parts = PurePosixPath(rel).parts
    # Both sides are resolved and _open_dir follows no link, so comparing the
    # spellings is enough here.
    if _is_relative_to(root.joinpath(*parts), store_root):
        raise OSError("refusing to write into the store: %s" % rel)
    return parts


def _check_disposable(directory: Path) -> None:
    """Raise OSError when removing ``directory`` would lose what no backup holds."""
    if _excluded(directory.name):
        raise OSError("refusing to remove %s" % directory)
    for current, dirnames, filenames in os.walk(directory, onerror=_raise_walk_error):
        found = [n for n in dirnames + filenames if _excluded(n)]
        if found:
            raise OSError(
                "refusing to remove %s: it holds %s"
                % (directory, Path(current, min(found)))
            )


def _replace(
    dir_fd: int,
    name: str,
    path: Path,
    store_root: Path,
    create: Callable[[str], None],
) -> None:
    """Swap what ``create`` builds beside ``name`` (in ``dir_fd``) into its place.

    ``path`` is where ``name`` is, for checks and messages.
    """
    tmp = ".tmp-restore-" + secrets.token_hex(8)
    try:
        create(tmp)
        status = _lstat_at(dir_fd, name)
        if status is not None and stat.S_ISDIR(status.st_mode):
            # Its files are in the backup; _check_disposable covers the rest.
            if any(
                os.path.samestat(status, os.stat(held))
                for held in (store_root, *store_root.parents)
            ):
                raise OSError("refusing to remove %s: it holds the store" % path)
            _check_disposable(path)
            shutil.rmtree(name, dir_fd=dir_fd)
        os.replace(tmp, name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp, dir_fd=dir_fd)
        raise


def _create_file(
    dir_fd: int,
    name: str,
    data: bytes,
    mode: Optional[int],
    executable: bool = False,
) -> None:
    """Create ``name``, never more permissive than ``mode`` (None: umask default)."""
    default = 0o777 if executable else 0o666
    fd = os.open(
        name,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL,
        default if mode is None else mode & 0o600,
        dir_fd=dir_fd,
    )
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
        if mode is not None:
            os.fchmod(handle.fileno(), mode)


def _read_blob(blobs_dir: Path, digest: str) -> bytes:
    if not _HEX64.fullmatch(digest):
        raise OSError("blob digest is not sha256 hex: %r" % digest)
    data = (blobs_dir / digest).read_bytes()
    # Verified again here: the store may have changed since pre-validation.
    if _sha256_hex(data) != digest:
        raise OSError("blob digest mismatch: %s" % digest)
    return data


def _restore_file(
    dir_fd: int,
    name: str,
    path: Path,
    entry: Dict[str, Any],
    blobs_dir: Path,
    store_root: Path,
    executable: Optional[bool] = None,
) -> None:
    """Restore one file; ``executable`` is git's bit, for records without modes."""
    digest = str(entry["sha256"])
    mode: Optional[int] = entry.get("mode")
    status = _lstat_at(dir_fd, name)
    if status is not None and stat.S_ISREG(status.st_mode):
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=dir_fd)
        with os.fdopen(fd, "rb") as handle:
            status = os.fstat(fd)
            current_mode = stat.S_IMODE(status.st_mode)
            unchanged = _sha256_hex(handle.read()) == digest
            # A record without a mode says nothing about access: keep what the
            # file has (new files get the umask default, as git gives them).
            # Recorded modes were readable enough for capture to read the file.
            if mode is None:
                # Git's executable bit is all such a record can still ask for.
                if unchanged and (
                    executable is None
                    or executable == bool(current_mode & stat.S_IXUSR)
                ):
                    return
                mode = current_mode
                if executable is True:
                    mode |= (mode & 0o444) >> 2
                elif executable is False:
                    mode &= ~0o111
            mode &= _PERMISSION_BITS
            if unchanged:
                # All of current_mode: set-id bits the record lacks must go.
                if current_mode == mode:
                    return
                # chmod would reach every other hard link: replace those instead.
                if status.st_nlink == 1:
                    # Refused for another user's file: replace that one too.
                    with contextlib.suppress(PermissionError):
                        os.fchmod(fd, mode)
                        return
    elif mode is not None:
        mode &= _PERMISSION_BITS
    _replace(
        dir_fd,
        name,
        path,
        store_root,
        lambda tmp: _create_file(
            dir_fd, tmp, _read_blob(blobs_dir, digest), mode, bool(executable)
        ),
    )


def _restore_tree(
    root: Path,
    record: Dict[str, Any],
    blobs_dir: Path,
    store_root: Path,
    errors: Optional[List[str]] = None,
    rewrite_excluded: bool = True,
    fail_blocked: bool = False,
) -> None:
    """Make the files under ``root`` match ``record``.

    Any failure raises. With ``errors``, per-path failures are collected there
    and the remaining paths are still restored. Nothing unrecorded is deleted
    unless every write succeeded and ``errors`` came in empty: a caller that
    already failed (to move HEAD back, say) gets writes only. Without
    ``rewrite_excluded``, tracked files under excluded directories are left as
    they are. With ``fail_blocked``, an unrecorded blocker of such a file is a
    failure too.
    """
    files = record.get("files", [])
    links = record.get("symlinks", []) or []
    keep = {str(entry["path"]) for entry in [*files, *links]}
    dirs = sorted(record.get("empty_dirs", []) or record.get("directories", []) or [])
    dir_modes = record.get("dir_modes") or {}

    for rel in dirs:
        with _tolerate(rel, errors):
            parts = _restore_parts(root, store_root, rel, directory=True)
            with _open_dir(root, parts, make_for=store_root):
                pass
            if rel in dir_modes:
                # Stays writable by the owner until everything is in place.
                # Another user's directory refuses; a write that needs it
                # still raises.
                with contextlib.suppress(PermissionError):
                    _chmod_dir(root, parts, dir_modes[rel] | stat.S_IRWXU)

    has_head = _recorded_head(root, record) is not None
    executables: Dict[str, bool] = {}
    # Records without modes take the executable bit from git: rollback has just
    # reset the index to the recorded commit. Without ``errors`` a git failure
    # raises; only backups use ``errors``, and they record modes.
    if has_head and any("mode" not in entry for entry in files):
        with _tolerate("git", errors):
            executables = _index_executables(root)

    for entry in files:
        rel = str(entry["path"])
        with _tolerate(rel, errors):
            digest = str(entry["sha256"])
            parts = _restore_parts(root, store_root, rel, digest=digest)
            with _open_dir(root, parts[:-1], make_for=store_root) as fd:
                _restore_file(
                    fd,
                    parts[-1],
                    root / rel,
                    entry,
                    blobs_dir,
                    store_root,
                    executables.get(rel),
                )
    for entry in links:
        rel = str(entry["path"])
        with _tolerate(rel, errors):
            parts = _restore_parts(root, store_root, rel)
            name = parts[-1]
            with _open_dir(root, parts[:-1], make_for=store_root) as fd:
                destination = str(entry["target"])
                status = _lstat_at(fd, name)
                if not (
                    status is not None
                    and stat.S_ISLNK(status.st_mode)
                    and os.readlink(name, dir_fd=fd) == destination
                ):
                    _replace(
                        fd,
                        name,
                        root / rel,
                        store_root,
                        functools.partial(os.symlink, destination, dir_fd=fd),
                    )

    if not errors:
        _delete_unrecorded(root, record, store_root, errors)
        _prune_empty_dirs(root, store_root, {root / rel for rel in dirs})
    if has_head and rewrite_excluded:
        # Tracked files the snapshot never holds (node_modules and such). After
        # the deletions: an unrecorded .gitattributes changes their bytes, and
        # an unrecorded file or link may stand where their directory belongs.
        with _tolerate("git", errors):
            _restore_tracked_excluded(
                root, store_root, keep if fail_blocked else None, errors
            )

    for rel in reversed(dirs):
        if rel in dir_modes:
            with _tolerate(rel, errors):
                parts = _restore_parts(root, store_root, rel, directory=True)
                _chmod_dir(root, parts, dir_modes[rel])


def _delete_unrecorded(
    root: Path,
    record: Dict[str, Any],
    store_root: Path,
    errors: Optional[List[str]],
) -> None:
    """Delete project files and links not in the snapshot (machinery excluded)."""
    keep = {str(entry["path"]) for entry in record.get("files", [])}
    keep.update(str(entry["path"]) for entry in record.get("symlinks", []) or [])
    # Recorded spellings may collide (README, Readme) on a case-sensitive
    # filesystem. Every one is in ``keep``, and ``_is_alias`` needs lstat to
    # find the recorded name: a hard link under another spelling is listed by
    # that name, so it is unlinked, not renamed over the recorded file.
    spellings = {_fold(rel): rel for rel in keep}
    dir_links = bool(record.get("dir_symlinks"))
    for current, dirnames, filenames in _walk_project(root, store_root):
        if dir_links:
            # os.walk tests islink again after this step and would descend
            # into a link unlinked here, so take links out of the walk.
            links = [d for d in dirnames if (current / d).is_symlink()]
            dirnames[:] = [d for d in dirnames if d not in links]
            filenames = filenames + links
        for filename in filenames:
            # A ".git" file links a submodule or worktree to its repository.
            if filename.casefold() == ".git":
                continue
            candidate = current / filename
            if candidate.is_symlink():
                if _resolves_into(candidate, store_root):
                    continue
            elif not candidate.is_file():
                continue
            rel = candidate.relative_to(root).as_posix()
            if rel not in keep:
                parts = PurePosixPath(rel).parts
                with _tolerate(rel, errors), _open_dir(root, parts[:-1]) as fd:
                    recorded = spellings.get(_fold(rel))
                    if recorded and _is_alias(candidate, root / recorded):
                        to = PurePosixPath(recorded).parts
                        with _open_dir(root, to[:-1]) as to_fd:
                            os.rename(filename, to[-1], src_dir_fd=fd, dst_dir_fd=to_fd)
                    else:
                        os.unlink(filename, dir_fd=fd)


def _fold(rel: str) -> str:
    return unicodedata.normalize("NFC", rel).casefold()


def _is_alias(candidate: Path, recorded: Path) -> bool:
    """True when both spellings name one entry (case-insensitive filesystem)."""
    try:
        # The same parent too: a hard link in another directory is its own entry.
        same = os.path.samestat(
            os.lstat(candidate), os.lstat(recorded)
        ) and os.path.samestat(os.lstat(candidate.parent), os.lstat(recorded.parent))
    except FileNotFoundError:
        return False
    return same and (
        candidate.name == recorded.name
        or recorded.name not in os.listdir(candidate.parent)
    )


def _revert(
    names: List[str],
    roots: Dict[str, Path],
    backups: Dict[str, Dict[str, Any]],
    moved: Dict[str, List[Tuple[str, Optional[str], str]]],
    indexes: Dict[str, Optional[bytes]],
    headed: Set[str],
    blobs_dir: Path,
    store_root: Path,
) -> List[str]:
    """Return every named project to its pre-rollback state; report failures.

    Files under excluded directories are dropped or rewritten only for the
    projects in ``headed``, those whose HEAD the failed rollback got to move:
    elsewhere it never touched them, and they may hold edits no backup has.
    """
    errors: List[str] = []

    def report(name: str, exc: object) -> None:
        logger.warning("revert failed for project %s: %s", name, exc)
        errors.append("%s: %s" % (name, exc))

    for name in names:
        root = roots[name]
        backup = backups.get(name)
        if backup is None:  # did not exist before the rollback
            try:
                if root.is_dir() and root != Path(root.anchor):
                    shutil.rmtree(root)
            except OSError as exc:
                report(name, exc)
            continue
        # Any failure so far makes _restore_tree write without deleting.
        failures: List[str] = []
        try:
            # A branch moves back only while it holds what this rollback set:
            # a commit made on it since is not ours to drop.
            branch = backup.get("branch")
            tip = None
            if branch:
                tip = _git_optional(
                    root, "rev-parse", "--verify", "-q", "refs/heads/%s" % branch
                )
                ours = {new for b, _, new in moved.get(name, []) if b == branch}
                if tip and tip not in ours:
                    backup = dict(backup, head_sha=tip)
                    if ours:
                        failures.append("branch %s changed, left at %s" % (branch, tip))
            # What the failed restore added; read before the reset below.
            dropped: List[str] = []
            try:
                head_sha = _recorded_head(root, backup)
                if head_sha is not None:
                    dropped = _index_only_excluded(root, head_sha)
            except Exception as exc:
                failures.append(str(exc))
            # Excluded files are rewritten from the index, never from HEAD: the saved
            # index put back, or one reset to the backup commit, holds their state from
            # before the rollback even when HEAD itself could not be moved back.
            index_ok = index_back = False
            try:
                _restore_head(root, backup, expect=tip)
                index_ok = True
            except Exception as exc:
                failures.append(str(exc))
            # "git reset" rebuilt the index from HEAD: put the staged state
            # back. A failure here (another git holds index.lock) must not stop
            # the rest.
            if name in indexes:
                try:
                    index = indexes[name]
                    if index is None:
                        _index_path(root).unlink(missing_ok=True)
                    else:
                        _write_index(root, index)
                    index_ok = index_back = True
                except (OSError, subprocess.SubprocessError) as exc:
                    failures.append(str(exc))
            # Also when HEAD could not be moved back: branches go back.
            for other, previous, new in moved.get(name, []):
                if other == backup.get("branch"):
                    continue
                ref = "refs/heads/%s" % other
                try:
                    if previous:
                        _git(root, "update-ref", ref, previous, new)
                    else:
                        _git(root, "update-ref", "-d", ref, new)
                except (OSError, subprocess.SubprocessError) as exc:
                    failures.append(str(exc))
            # Without the saved index, staged files could not be written back.
            if index_back and name in headed and not failures:
                try:
                    _drop_excluded(root, store_root, dropped, backup)
                except Exception as exc:
                    failures.append(str(exc))
            _restore_tree(
                root,
                backup,
                blobs_dir,
                store_root,
                failures,
                rewrite_excluded=index_ok and name in headed,
            )
        except Exception as exc:
            report(name, exc)
        for failure in failures:
            report(name, failure)
    return errors


def _rollback_failure(checkpoint_id: Any, error: str) -> Dict[str, Any]:
    return {
        "checkpoint_id": checkpoint_id,
        "success": False,
        "restored": [],
        "error": error,
    }


def _prune_empty_dirs(root: Path, store_root: Path, keep: Set[Path]) -> None:
    """Remove empty directories that the snapshot does not list."""
    folded = {_fold(str(d)): d for d in keep}
    for dirpath, _dirnames, _filenames in os.walk(root, topdown=False):
        current = Path(dirpath)
        if current == root or current in keep:
            continue
        # A case-insensitive filesystem lists a recorded directory as spelled
        # on disk.
        kept = folded.get(_fold(str(current)))
        if kept is not None and kept.is_dir() and current.samefile(kept):
            continue
        if any(map(_excluded, current.relative_to(root).parts)):
            continue
        if _is_relative_to(current.resolve(), store_root):
            continue
        try:
            with _open_dir(root, current.relative_to(root).parts[:-1]) as fd:
                os.rmdir(current.name, dir_fd=fd)  # fails unless empty
        except OSError:
            continue


def rollback_checkpoint(
    manifest: Dict[str, Any],
    store_dir: str,
    fail_projects: Iterable[str] = (),
) -> Dict[str, Any]:
    raw_checkpoint_id = manifest.get("checkpoint_id") if isinstance(manifest, dict) else None
    checkpoint_id = raw_checkpoint_id if isinstance(raw_checkpoint_id, str) else None

    # PHASE 1: verify everything; modify no project on any failure.
    errors: List[str] = []
    try:
        validate_manifest(manifest)
    except Exception as exc:  # malformed manifest: fail before touching disk
        return _rollback_failure(
            checkpoint_id, "invalid manifest: %s" % exc
        )
    if not checkpoint_id:
        return _rollback_failure(checkpoint_id, "invalid manifest: checkpoint_id")
    if not _is_safe_checkpoint_id(checkpoint_id):
        return _rollback_failure(checkpoint_id, "invalid manifest: checkpoint_id")

    store_root = Path(store_dir).expanduser().resolve()
    blobs_dir = store_root / "blobs"
    checkpoint_dir = store_root / checkpoint_id
    try:
        checkpoint_dir.resolve().relative_to(store_root)
    except ValueError:
        return _rollback_failure(checkpoint_id, "invalid manifest: checkpoint_id")
    fail_set = set(fail_projects or ())

    snapshots: Dict[str, Dict[str, Any]] = {}
    for project in manifest.get("projects", []):
        name = project.get("name")
        if name in fail_set:
            errors.append("project %s forced to fail" % name)
            continue
        if not _is_safe_project_name(name):
            errors.append("invalid project name: %r" % (name,))
            continue
        snapshot_path = checkpoint_dir / ("%s.json" % name)
        if not snapshot_path.is_file():
            errors.append("missing snapshot for project %s" % name)
            continue
        try:
            record = json.loads(snapshot_path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append("unreadable snapshot for project %s: %s" % (name, exc))
            continue
        if not isinstance(record, dict):
            errors.append("invalid snapshot for project %s" % name)
            continue
        if _sha256_hex(_canonical(record)) != project.get("manifest_digest"):
            errors.append("manifest_digest mismatch for project %s" % name)
            continue
        files = record.get("files")
        if not isinstance(files, list):
            errors.append("invalid files in snapshot for project %s" % name)
            continue
        bad = False
        for entry in files:
            if not (
                isinstance(entry, dict)
                and isinstance(entry.get("path"), str)
                and isinstance(entry.get("sha256"), str)
                and _HEX64.fullmatch(entry["sha256"])
            ):
                errors.append("invalid file entry in snapshot for project %s" % name)
                bad = True
                break
            mode = entry.get("mode", 0)
            if not (_is_int(mode) and 0 <= mode <= 0o7777):
                errors.append("invalid file mode in snapshot for project %s" % name)
                bad = True
                break
            blob_path = blobs_dir / entry["sha256"]
            if not blob_path.is_file():
                errors.append(
                    "missing blob %s for project %s" % (entry["sha256"], name)
                )
                bad = True
                break
            try:
                actual = _sha256_hex(blob_path.read_bytes())
            except OSError as exc:
                errors.append(
                    "unreadable blob %s for project %s: %s"
                    % (entry["sha256"], name, exc)
                )
                bad = True
                break
            if actual != entry["sha256"]:
                errors.append(
                    "blob digest mismatch %s for project %s"
                    % (entry["sha256"], name)
                )
                bad = True
                break
        if bad:
            continue
        snapshots[name] = record

    # Pre-validate every snapshot path for every project so a bad path
    # anywhere fails before any project is mutated.
    for project in manifest.get("projects", []):
        name = project.get("name")
        record = snapshots.get(name)
        if record is None:
            continue
        raw_path = project.get("path") or record.get("path") or ""
        root = Path(str(raw_path)).expanduser().resolve()
        links = record.get("symlinks", []) or []
        if not isinstance(links, list) or not all(
            isinstance(entry, dict)
            and isinstance(entry.get("path"), str)
            and isinstance(entry.get("target"), str)
            and entry["target"]
            and "\0" not in entry["target"]
            for entry in links
        ):
            errors.append("invalid symlink entry in snapshot for project %s" % name)
            continue
        dirs = record.get("empty_dirs", []) or record.get("directories", []) or []
        if not isinstance(dirs, list) or not all(
            isinstance(rel, str) and rel for rel in dirs
        ):
            errors.append("invalid empty_dir in snapshot for project %s" % name)
            continue
        dir_modes = record.get("dir_modes") or {}
        if not isinstance(dir_modes, dict) or not all(
            _is_int(mode) and 0 <= mode <= 0o7777 for mode in dir_modes.values()
        ):
            errors.append("invalid dir_modes in snapshot for project %s" % name)
            continue
        digests = {entry["path"]: entry["sha256"] for entry in record["files"]}
        recorded = [(entry["path"], False) for entry in record["files"]]
        recorded += [(entry["path"], False) for entry in links]
        # Nothing can live under a recorded file or symlink.
        leaves = {PurePosixPath(rel) for rel, _ in recorded}
        recorded += [(rel, True) for rel in dirs]
        # A path is one thing: a file, a link or a directory.
        if len({PurePosixPath(rel) for rel, _ in recorded}) != len(recorded):
            errors.append("duplicate path in snapshot for project %s" % name)
            continue
        for rel, directory in recorded:
            try:
                _check_snapshot_path(rel, root, directory, digests.get(rel))
                if not leaves.isdisjoint(PurePosixPath(rel).parents):
                    raise ValueError("symlinked or file parent in snapshot: %s" % rel)
            except (OSError, ValueError) as exc:
                errors.append("restore failed for project %s: %s" % (name, exc))
                break

    if errors:
        return _rollback_failure(checkpoint_id, "; ".join(errors))

    # PHASE 2: restore every project to its snapshot exactly. The pre-restore
    # state of every project is persisted first, so a mid-restore failure
    # reverts all projects and restores nothing (all-or-none), and a killed
    # process leaves a checkpoint to recover from.
    with _store_lock(store_root):
        return _apply_rollback(manifest, snapshots, store_root)


def _apply_rollback(
    manifest: Dict[str, Any],
    snapshots: Dict[str, Dict[str, Any]],
    store_root: Path,
) -> Dict[str, Any]:
    checkpoint_id = manifest["checkpoint_id"]
    blobs_dir = store_root / "blobs"
    targets = [
        {
            "name": project["name"],
            "path": str(project.get("path") or snapshots[project["name"]].get("path")),
        }
        for project in manifest["projects"]
    ]
    roots = {t["name"]: Path(t["path"]).expanduser().resolve() for t in targets}
    intent: Dict[str, Any] = {
        "rollback_id": "rb-" + secrets.token_hex(8),
        "checkpoint_id": checkpoint_id,
        "projects": targets,
        "backup_checkpoint_id": None,
        "history": [],
    }
    _record_state(store_root, intent, "proposed")

    def held(error: str, revert_errors: Optional[List[str]] = None) -> Dict[str, Any]:
        _record_state(store_root, intent, "held", error)
        result = _rollback_failure(checkpoint_id, error)
        result["rollback_id"] = intent["rollback_id"]
        result["backup_checkpoint_id"] = intent["backup_checkpoint_id"]
        if revert_errors:
            result["revert_errors"] = revert_errors
        return result

    backups: Dict[str, Dict[str, Any]] = {}
    existing = [t for t in targets if roots[t["name"]].is_dir()]
    if existing:
        try:
            backup, backups = _capture(
                store_root, projects=existing, trigger_pr=manifest["trigger_pr"]
            )
        except Exception as exc:
            return held("restore failed: could not back up projects: %s" % exc)
        intent["backup_checkpoint_id"] = backup["checkpoint_id"]
    _record_state(store_root, intent, "active")

    keep_ref = "refs/core-rollback/%s" % intent["rollback_id"]
    moved: Dict[str, List[Tuple[str, Optional[str], str]]] = {}
    indexes: Dict[str, Optional[bytes]] = {}
    headed: Set[str] = set()
    restored: List[str] = []
    for target in targets:
        name = target["name"]
        try:
            roots[name].mkdir(parents=True, exist_ok=True)
            head_sha = _recorded_head(roots[name], snapshots[name])
            dropped: List[str] = []
            if head_sha is not None:
                indexes[name] = _read_index(roots[name])
                # Read now: _restore_head resets the index to head_sha.
                dropped = _index_only_excluded(roots[name], head_sha)
            _restore_head(
                roots[name], snapshots[name], keep_ref, moved.setdefault(name, [])
            )
            # Without a recorded commit nothing moved, nor will files under
            # excluded directories be rewritten.
            if head_sha is not None:
                headed.add(name)
            _drop_excluded(roots[name], store_root, dropped, snapshots[name])
            _restore_tree(
                roots[name], snapshots[name], blobs_dir, store_root, fail_blocked=True
            )
        except Exception as exc:
            errors = _revert(
                restored + [name],
                roots,
                backups,
                moved,
                indexes,
                headed,
                blobs_dir,
                store_root,
            )
            message = "restore failed for project %s: %s" % (name, exc)
            if errors:
                message += "; revert incomplete: %s" % "; ".join(errors)
            return held(message, errors)
        restored.append(name)

    _record_state(store_root, intent, "landed")
    return {
        "checkpoint_id": checkpoint_id,
        "success": True,
        "restored": restored,
        "error": None,
        "rollback_id": intent["rollback_id"],
        "backup_checkpoint_id": intent["backup_checkpoint_id"],
    }
