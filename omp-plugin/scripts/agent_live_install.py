#!/usr/bin/env python3
"""Wire agent_live.py into this account's agents, so their sessions show up in Duet.

  agent_live_install.py [--write | --remove] [claude-code] [codex] [omp]

Without ``--write`` it only says what would change. ``--write`` adds the hooks and
keeps the previous file beside each changed one. ``--remove`` takes them out again.
Running it twice is safe. Hook files can hold credentials, so no file's contents
are ever printed.

Each agent also needs its own token file, ``~/.config/substrate/<surface>.token``
(agent-substrate ``infra/vps/enable-agents.sh`` writes them).
"""

from __future__ import annotations

import json
import os
import shlex
import stat
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "agent_live.py"
EXTENSION = Path(__file__).resolve().parent.parent / "extensions" / "substrate-live.ts"
PLACEHOLDER = '"__AGENT_LIVE_SCRIPT__"'
MARKER = "substrate-live:"
BACKUP_SUFFIX = ".substrate-live-backup"
HOOK_TIMEOUT_S = 30
JSON_HOSTS = {
    "claude-code": (
        ".claude/settings.json",
        {"SessionStart": "start", "UserPromptSubmit": "turn", "PostToolUse": "tool", "SessionEnd": "end"},
    ),
    # Codex has no session-end hook; an idle session's lease lapses on its own.
    "codex": (".codex/hooks.json", {"SessionStart": "start", "UserPromptSubmit": "turn", "PostToolUse": "tool"}),
}
OMP_TARGET = ".omp/agent/extensions/substrate-live.ts"
SURFACES = (*JSON_HOSTS, "omp")


class InstallError(Exception):
    pass


def command(surface: str, event: str) -> str:
    return f"python3 {shlex.quote(str(SCRIPT))} {surface} {event}"


def is_ours(hook: object, surface: str, event: str) -> bool:
    """Any checkout's agent_live for this surface and event, so a moved checkout replaces the old hook."""
    if not isinstance(hook, dict) or not isinstance(hook.get("command"), str):
        return False
    try:
        words = shlex.split(hook["command"])
    except ValueError:
        return False
    return len(words) == 4 and Path(words[1]).name == SCRIPT.name and words[2:] == [surface, event]


def merge(settings: dict, surface: str, remove: bool) -> bool:
    """Add or remove this surface's hooks in place. Returns whether anything changed."""
    hooks = settings.get("hooks", {})
    if not isinstance(hooks, dict):
        raise InstallError("`hooks` must be an object")
    changed = False
    for name, event in JSON_HOSTS[surface][1].items():
        groups = hooks.get(name, [])
        if not isinstance(groups, list):
            raise InstallError(f"`hooks.{name}` must be an array")
        kept = []
        wanted = command(surface, event)
        present = False
        for group in groups:
            entries = group.get("hooks") if isinstance(group, dict) else None
            if not isinstance(entries, list):
                kept.append(group)
                continue
            left = [
                hook
                for hook in entries
                if not is_ours(hook, surface, event) or (not remove and hook.get("command") == wanted)
            ]
            present = present or any(is_ours(hook, surface, event) for hook in left)
            changed = changed or len(left) != len(entries)
            if left or not entries:
                kept.append({**group, "hooks": left})
        if not remove and not present:
            group = {"hooks": [{"type": "command", "command": wanted, "timeout": HOOK_TIMEOUT_S}]}
            if name == "PostToolUse":
                group = {"matcher": "*", **group}
            kept.append(group)
            changed = True
        if kept:
            hooks[name] = kept
        else:
            hooks.pop(name, None)
    if changed:
        settings["hooks"] = hooks
    return changed


def replace_file(path: Path, text: str) -> None:
    """Write through a temporary file and a rename, keeping the previous file and its mode."""
    if path.is_symlink():
        raise InstallError(f"{path} is a symbolic link; edit the file it names")
    mode = 0o600
    if path.exists():
        mode = stat.S_IMODE(path.stat().st_mode)
        backup = path.with_name(path.name + BACKUP_SUFFIX)
        fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
        with os.fdopen(fd, "wb") as handle:
            handle.write(path.read_bytes())
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.tmp-{os.getpid()}")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.replace(temporary, path)


def install_json(home: Path, surface: str, write: bool, remove: bool) -> str:
    path = home / JSON_HOSTS[surface][0]
    settings: object = {}
    if path.exists():
        try:
            settings = json.loads(path.read_text(encoding="utf-8") or "{}")
        except ValueError:
            raise InstallError(f"{path} is not valid JSON; nothing was changed") from None
    elif remove:
        return f"{surface}: nothing to remove"
    if not isinstance(settings, dict):
        raise InstallError(f"{path} must hold a JSON object; nothing was changed")
    if not merge(settings, surface, remove):
        return f"{surface}: already {'clear' if remove else 'set up'}"
    if not (write or remove):
        return f"{surface}: would add hooks to {path}"
    replace_file(path, json.dumps(settings, indent=2) + "\n")
    return f"{surface}: hooks {'removed from' if remove else 'added to'} {path}"


def install_omp(home: Path, write: bool, remove: bool) -> str:
    path = home / OMP_TARGET
    current = path.read_text(encoding="utf-8") if path.exists() else None
    if current is not None and MARKER not in current:
        raise InstallError(f"{path} exists and is not this extension; nothing was changed")
    if remove:
        if current is None:
            return "omp: nothing to remove"
        path.unlink()
        return f"omp: extension removed from {path}"
    template = EXTENSION.read_text(encoding="utf-8")
    if PLACEHOLDER not in template:
        raise InstallError(f"{EXTENSION} has no script placeholder")
    wanted = template.replace(PLACEHOLDER, json.dumps(str(SCRIPT)))
    if current == wanted:
        return "omp: already set up"
    if not write:
        return f"omp: would write {path}"
    replace_file(path, wanted)
    return f"omp: extension written to {path}"


def main(argv: list[str]) -> int:
    flags = {arg for arg in argv if arg.startswith("--")}
    surfaces = [arg for arg in argv if not arg.startswith("--")] or list(SURFACES)
    if flags - {"--write", "--remove"} or len(flags) > 1 or any(surface not in SURFACES for surface in surfaces):
        print(f"usage: agent_live_install.py [--write | --remove] [{'|'.join(SURFACES)}]...", file=sys.stderr)
        return 2
    write, remove = "--write" in flags, "--remove" in flags
    failed = False
    for surface in surfaces:
        try:
            run = install_omp(Path.home(), write, remove) if surface == "omp" else install_json(Path.home(), surface, write, remove)
            print(run)
        except (InstallError, OSError) as error:
            print(f"{surface}: {error}", file=sys.stderr)
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
