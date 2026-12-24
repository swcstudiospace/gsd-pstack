"""Global checkpoint capture/rollback (manifest schema frozen, phase 19).

One checkpoint captures every registered project: per project the files
(excluding ``.git/``, ``node_modules/`` and ``__pycache__/``) are blobbed
by sha256, a snapshot record is persisted, and a single manifest ties
the projects together with the triggering PR, the Solana devnet anchor
and the substrate adapter entries. Rollback is two-phase all-or-none:
every snapshot and blob is verified before any project is touched.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

__all__ = ["capture_checkpoint", "rollback_checkpoint", "validate_manifest"]

_EXCLUDED_DIRS = frozenset({".git", "node_modules", "__pycache__"})
_HEX40 = re.compile(r"^[0-9a-fA-F]{40}$")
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


def _canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_iso8601(value: Any) -> bool:
    if not isinstance(value, str) or not value:
        return False
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return False
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return False
    return parsed.utcoffset().total_seconds() == 0


def _check_exact_keys(obj: Any, expected: frozenset, label: str, errors: List[str]) -> bool:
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


def _git_head_and_dirty(project_path: Path) -> tuple:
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


def _is_safe_project_name(name: Any) -> bool:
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


def _enumerate_project_files(project_root: Path, store_root: Path) -> List[Path]:
    """Regular files under project_root, excluding machinery dirs/store."""
    found: List[Path] = []
    if not project_root.is_dir():
        return found
    for dirpath, dirnames, filenames in os.walk(project_root):
        current = Path(dirpath)
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d not in _EXCLUDED_DIRS
            and not _is_relative_to((current / d).resolve(), store_root)
            and (current / d) != store_root
        )
        if current == store_root or _is_relative_to(current, store_root):
            dirnames[:] = []
            continue
        for filename in sorted(filenames):
            candidate = current / filename
            if candidate.is_symlink() or not candidate.is_file():
                continue
            if _is_relative_to(candidate.resolve(), store_root):
                continue
            found.append(candidate)
    found.sort(key=lambda p: p.relative_to(project_root).as_posix())
    return found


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
    anchor: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    store_root = Path(store_dir).expanduser().resolve()
    blobs_dir = store_root / "blobs"
    blobs_dir.mkdir(parents=True, exist_ok=True)

    created_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    sessions = sessions or {}

    # F-1/F-2/F-3: validate project names, duplicates, and sessions types
    # before any filesystem use.
    if not isinstance(projects, list) or not projects:
        raise ValueError("projects must be a non-empty list")
    seen_names: set = set()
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

        files: List[Dict[str, str]] = []
        for full_path in _enumerate_project_files(project_root, store_root):
            data = full_path.read_bytes()
            digest = _sha256_hex(data)
            blob_path = blobs_dir / digest
            if not blob_path.exists():
                blob_path.write_bytes(data)
            rel = full_path.relative_to(project_root).as_posix()
            files.append({"path": rel, "sha256": digest})

        # F-2: record symlinks and (empty) directories so rollback can
        # restore the captured tree byte-identically instead of deleting
        # symlinks/empty dirs that were never recorded.
        symlinks: List[Dict[str, str]] = []
        empty_dirs: List[str] = []
        for dirpath, dirnames, filenames in os.walk(project_root):
            current = Path(dirpath)
            dirnames[:] = sorted(
                d
                for d in dirnames
                if d not in _EXCLUDED_DIRS
                and not _is_relative_to((current / d).resolve(), store_root)
                and (current / d) != store_root
            )
            if current == store_root or _is_relative_to(current, store_root):
                dirnames[:] = []
                continue
            for filename in sorted(filenames):
                candidate = current / filename
                if candidate.is_symlink():
                    try:
                        if _is_relative_to(candidate.resolve(), store_root):
                            continue
                    except (OSError, RuntimeError):
                        pass
                    rel = candidate.relative_to(project_root).as_posix()
                    try:
                        target = os.readlink(candidate)
                    except OSError:
                        continue
                    symlinks.append({"path": rel, "target": target})
            for d in dirnames:
                full = current / d
                if full.is_dir() and not full.is_symlink():
                    rel_dir = full.relative_to(project_root).as_posix()
                    empty_dirs.append(rel_dir)
        symlinks.sort(key=lambda e: e["path"])
        empty_dirs.sort()

        record = {
            "name": name,
            "path": raw_path,
            "head_sha": head_sha,
            "dirty": dirty,
            "session_ids": session_ids,
            "files": files,
            "symlinks": symlinks,
            "empty_dirs": empty_dirs,
            "directories": list(empty_dirs),
        }
        snapshot_records.append(record)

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
        snapshot_path.write_text(
            json.dumps(record, sort_keys=True, indent=2) + "\n", encoding="utf-8"
        )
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
        "anchors": {"solana": _normalize_anchor(anchor)},
        "substrate": substrate,
    }
    (checkpoint_dir / "manifest.json").write_text(
        json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def _check_snapshot_path(rel: str, root: Path) -> None:
    """Raise ValueError if a snapshot path could escape ``root``."""
    if (
        not rel
        or rel == "."
        or rel.startswith("/")
        or rel.startswith("\\")
        or Path(rel).is_absolute()
    ):
        raise ValueError("unsafe path in snapshot: %s" % rel)
    parts = Path(rel).parts
    if ".." in parts or "." in parts or not parts:
        raise ValueError("unsafe path in snapshot: %s" % rel)
    resolved_root = root.resolve()
    accum = root
    for part in parts[:-1]:
        accum = accum / part
        if accum.is_symlink():
            raise ValueError("symlinked parent in snapshot: %s" % rel)
        if accum.exists():
            try:
                accum.resolve().relative_to(resolved_root)
            except ValueError as exc:
                raise ValueError("path escapes project root: %s" % rel) from exc
    target = root / rel
    try:
        check_path = target if target.exists() or target.is_symlink() else target.parent
        check_path.resolve().relative_to(resolved_root)
        if target.exists() or target.is_symlink():
            target.resolve().relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError("path escapes project root: %s" % rel) from exc
    if target.is_dir() and not target.is_symlink():
        try:
            target.resolve().relative_to(resolved_root)
            if target.resolve() == resolved_root:
                raise ValueError("unsafe path in snapshot: %s" % rel)
        except ValueError as ve:
            if "unsafe path" in str(ve) or "escapes" in str(ve):
                raise
            raise ValueError("path escapes project root: %s" % rel) from ve


def _snapshot_tree(root: Path, store_root: Path) -> Dict[str, Any]:
    """Record the pre-restore state of one project for undo."""
    files: Dict[str, bytes] = {}
    symlinks: Dict[str, str] = {}
    dirs: List[str] = []
    if root.is_dir():
        for dirpath, dirnames, filenames in os.walk(root):
            current = Path(dirpath)
            dirnames[:] = [
                d
                for d in dirnames
                if d not in _EXCLUDED_DIRS
                and not _is_relative_to((current / d).resolve(), store_root)
            ]
            if _is_relative_to(current.resolve(), store_root):
                dirnames[:] = []
                continue
            for filename in filenames:
                candidate = current / filename
                rel = candidate.relative_to(root).as_posix()
                if candidate.is_symlink():
                    try:
                        symlinks[rel] = os.readlink(candidate)
                    except OSError:
                        continue
                elif candidate.is_file():
                    try:
                        files[rel] = candidate.read_bytes()
                    except OSError:
                        continue
            for d in dirnames:
                full = current / d
                if full.is_dir() and not full.is_symlink():
                    dirs.append(full.relative_to(root).as_posix())
    head_sha, _dirty = _git_head_and_dirty(root) if root.is_dir() else (None, False)
    dirs.sort()
    return {"exists": root.is_dir(), "files": files, "symlinks": symlinks, "head_sha": head_sha, "dirs": dirs, "empty_dirs": list(dirs), "directories": list(dirs)}


def _revert_tree(root: Path, store_root: Path, backup: Dict[str, Any]) -> None:
    """Undo a partial restore, best-effort, for one project."""
    try:
        if not backup.get("exists"):
            if root.is_dir() and root != store_root and root != Path(root.anchor):
                shutil.rmtree(root, ignore_errors=True)
            return
        root.mkdir(parents=True, exist_ok=True)
        if root.is_dir():
            for dirpath, dirnames, filenames in os.walk(root):
                current = Path(dirpath)
                dirnames[:] = [
                    d
                    for d in dirnames
                    if d not in _EXCLUDED_DIRS
                    and not _is_relative_to((current / d).resolve(), store_root)
                ]
                if _is_relative_to(current.resolve(), store_root):
                    dirnames[:] = []
                    continue
                for filename in filenames:
                    candidate = current / filename
                    if candidate.is_file() or candidate.is_symlink():
                        try:
                            candidate.unlink()
                        except OSError:
                            pass
            _prune_empty_dirs(root, store_root)
        # F-2: restore the pre-rollback HEAD without touching file
        # contents; ``reset --soft`` moves only the HEAD commit so
        # dirty/deleted tracked files stay byte-identical to the
        # backup restored below.
        backup_head = backup.get("head_sha")
        if (
            isinstance(backup_head, str)
            and _HEX40.match(backup_head)
            and root.is_dir()
            and (root / ".git").exists()
        ):
            try:
                subprocess.run(
                    ["git", "-C", str(root), "reset", "--soft", backup_head],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
            except Exception:  # noqa: code-quality(swallowed-exception) - best-effort cleanup
                pass
        for rel, data in sorted((backup.get("files") or {}).items()):
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.is_dir() and not target.is_symlink():
                shutil.rmtree(target, ignore_errors=True)
            elif target.is_symlink():
                try:
                    target.unlink()
                except OSError:
                    pass
            target.write_bytes(data)
        for rel, link in sorted((backup.get("symlinks") or {}).items()):
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.is_dir() and not target.is_symlink():
                shutil.rmtree(target, ignore_errors=True)
            elif target.is_symlink() or target.exists():
                try:
                    target.unlink()
                except OSError:
                    pass
            try:
                os.symlink(link, target)
            except OSError:
                pass
        for rel in sorted(backup.get("dirs") or backup.get("empty_dirs") or backup.get("directories") or []):
            target = root / rel
            try:
                target.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
        # F-1: file/symlink restore above is authoritative. A
        # ``git checkout -f`` here would clobber dirty pre-rollback
        # files with HEAD contents and resurrect deleted tracked
        # files, violating byte-identical all-or-none revert.
    except Exception:  # noqa: code-quality(swallowed-exception) - best-effort cleanup
        pass


def _rollback_failure(checkpoint_id: Any, error: str) -> Dict[str, Any]:
    return {
        "checkpoint_id": checkpoint_id,
        "success": False,
        "restored": [],
        "error": error,
    }


def _prune_empty_dirs(root: Path, store_root: Path) -> None:
    for dirpath, _dirnames, _filenames in os.walk(root, topdown=False):
        current = Path(dirpath)
        if current == root:
            continue
        if current.name in _EXCLUDED_DIRS:
            continue
        if _is_relative_to(current.resolve(), store_root):
            continue
        try:
            if not any(current.iterdir()):
                current.rmdir()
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
            if not isinstance(entry, dict) or "path" not in entry or "sha256" not in entry:
                errors.append("invalid file entry in snapshot for project %s" % name)
                bad = True
                break
            blob_path = blobs_dir / str(entry["sha256"])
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
        for entry in record.get("files", []):
            try:
                _check_snapshot_path(str(entry["path"]), root)
            except ValueError as exc:
                errors.append(
                    "restore failed for project %s: %s" % (name, exc)
                )
                break
        if errors:
            break
        for entry in record.get("symlinks", []) or []:
            if not isinstance(entry, dict) or not isinstance(entry.get("path"), str) or not entry.get("target"):
                errors.append("invalid symlink entry in snapshot for project %s" % name)
                break
            try:
                _check_snapshot_path(str(entry["path"]), root)
            except ValueError as exc:
                errors.append("restore failed for project %s: %s" % (name, exc))
                break
        if errors:
            break
        for rel in record.get("empty_dirs", []) or record.get("directories", []) or []:
            if not isinstance(rel, str) or not rel:
                errors.append("invalid empty_dir in snapshot for project %s" % name)
                break
            try:
                _check_snapshot_path(rel, root)
            except ValueError as exc:
                errors.append("restore failed for project %s: %s" % (name, exc))
                break
        if errors:
            break

    if errors:
        return _rollback_failure(checkpoint_id, "; ".join(errors))

    # PHASE 2: restore every project to its snapshot exactly. Back up the
    # pre-restore state of every project first so a mid-restore failure
    # reverts all projects and restores nothing (all-or-none).
    backups: Dict[str, Dict[str, Any]] = {}
    try:
        for project in manifest.get("projects", []):
            record = snapshots[project["name"]]
            raw_path = project.get("path") or record.get("path") or ""
            root = Path(str(raw_path)).expanduser().resolve()
            backups[project["name"]] = _snapshot_tree(root, store_root)
    except Exception as exc:
        return _rollback_failure(
            checkpoint_id, "restore failed: could not back up projects: %s" % exc
        )
    restored: List[str] = []
    for project in manifest.get("projects", []):
        name = project["name"]
        record = snapshots[name]
        raw_path = project.get("path") or record.get("path") or ""
        root = Path(str(raw_path)).expanduser().resolve()
        try:
            head_sha = project.get("head_sha")
            if (
                isinstance(head_sha, str)
                and _HEX40.match(head_sha)
                and root.is_dir()
            ):
                try:
                    subprocess.run(
                        ["git", "-C", str(root), "checkout", "-f", head_sha],
                        capture_output=True,
                        text=True,
                        timeout=30,
                    )
                except Exception:  # noqa: code-quality(swallowed-exception) - file restore below is authoritative
                    pass  # guarded: file restore below is authoritative

            root.mkdir(parents=True, exist_ok=True)
            _keep_files = {str(entry["path"]) for entry in record.get("files", [])}
            _keep_symlinks = {str(entry["path"]) for entry in record.get("symlinks", []) or [] if isinstance(entry, dict) and isinstance(entry.get("path"), str)}
            keep = _keep_files.union(_keep_symlinks)

            # Delete project files not in the snapshot (machinery excluded).
            for dirpath, dirnames, filenames in os.walk(root):
                current = Path(dirpath)
                dirnames[:] = [
                    d
                    for d in dirnames
                    if d not in _EXCLUDED_DIRS
                    and not _is_relative_to((current / d).resolve(), store_root)
                ]
                if _is_relative_to(current.resolve(), store_root):
                    dirnames[:] = []
                    continue
                for filename in filenames:
                    candidate = current / filename
                    rel = candidate.relative_to(root).as_posix()
                    if rel not in keep:
                        try:
                            candidate.unlink()
                        except OSError:
                            pass
            _prune_empty_dirs(root, store_root)

            for entry in record.get("files", []):
                rel = str(entry["path"])
                _check_snapshot_path(rel, root)
                target = root / rel
                if target.is_dir() and not target.is_symlink():
                    shutil.rmtree(target)
                elif target.is_symlink():
                    target.unlink()
                target.parent.mkdir(parents=True, exist_ok=True)
                data = (blobs_dir / str(entry["sha256"])).read_bytes()
                target.write_bytes(data)
            for entry in record.get("symlinks", []) or []:
                rel = str(entry["path"])
                _check_snapshot_path(rel, root)
                target = root / rel
                if target.is_dir() and not target.is_symlink():
                    shutil.rmtree(target)
                elif target.is_symlink() or target.exists():
                    target.unlink()
                target.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(str(entry["target"]), target)
            for rel in record.get("empty_dirs", []) or record.get("directories", []) or []:
                _check_snapshot_path(rel, root)
                (root / rel).mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            # All-or-none: revert every project touched so far (including
            # the failing one) to its pre-restore state and restore nothing.
            for done_name in list(restored) + [name]:
                done_record = snapshots.get(done_name)
                if done_record is None:
                    continue
                done_path = manifest.get("projects", []) and next(
                    (p.get("path") for p in manifest.get("projects", []) if p.get("name") == done_name),
                    None,
                ) or done_record.get("path") or ""
                done_root = Path(str(done_path)).expanduser().resolve()
                _revert_tree(done_root, store_root, backups.get(done_name) or {"exists": False, "files": {}, "symlinks": {}, "head_sha": None})
            return {
                "checkpoint_id": checkpoint_id,
                "success": False,
                "restored": [],
                "error": "restore failed for project %s: %s" % (name, exc),
            }
        restored.append(name)

    return {
        "checkpoint_id": checkpoint_id,
        "success": True,
        "restored": restored,
        "error": None,
    }
