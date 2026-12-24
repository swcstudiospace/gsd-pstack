#!/usr/bin/env python3
"""Check whether a PR fixture adds exactly one new third-party plugin.

Ports the qualification rules of upstream
``plugins/scripts/check-new-plugin-pr.mjs`` (reimplemented in Python,
stdlib-only) from git objects to a JSON fixture, per the v6 row:
``{"name": ..., "source": ..., "files": [...], "manifest": {...}}``
plus an optional ``--root``.

Fixture mapping:

- ``name`` -- the plugin name; must match the upstream shape
  ``^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$``.
- ``source`` -- the marketplace entry source; must be
  ``"third_party/" + name``.
- ``files`` -- added paths. Repo-relative (``third_party/NAME/...``)
  and plugin-relative (``README.md``, ``assets/icon.png``) spellings
  are both accepted; the repo marketplace file
  ``.cursor-plugin/marketplace.json`` is an allowed special file.
  Blocked first folders (hooks, commands, agents, skills, rules) and
  file types outside the upstream allowlist are reasons. The file
  ``.cursor-plugin/plugin.json`` (relative to the plugin folder) must
  be present.
- ``manifest`` -- the plugin.json object. Blocked keys (hooks,
  commands, agents, skills, rules) are reasons, as are a name
  mismatch, ``logo``/``mcpServers`` paths pointing outside the plugin
  folder, ``mcpServers`` file references the PR does not add, and
  inline MCP server configs that run a local ``command`` or lack a
  fixed ``https://`` url. File contents of a referenced ``mcp.json``
  are not part of the fixture, so only inline manifest server configs
  are checked (upstream also parses the added ``mcp.json``).

With ``--root REPO``, ``REPO/third_party/NAME`` already existing is a
reason (upstream: already exists on main).

Output ``{"qualifies": bool, "reasons": [...]}``. Exit 0 = qualifies,
1 = reasons listed, 2 = malformed fixture or usage error; JSON on
stdout for 0/1, errors on stderr for 2. ``--self-test`` uses tempfile
fixtures. Read-only outside ``--self-test`` temp dirs.
"""

from __future__ import annotations

import argparse
import json
import posixpath
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

MARKETPLACE = ".cursor-plugin/marketplace.json"
NAME_RE = re.compile(r"^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$")
BLOCKED_MANIFEST_KEYS = ["hooks", "commands", "agents", "skills", "rules"]
BLOCKED_FOLDERS = ["hooks", "commands", "agents", "skills", "rules"]
PLUGIN_FILES = [
    re.compile(p)
    for p in [
        r"README\.md",
        r"CHANGELOG\.md",
        r"LICENSE",
        r"mcp\.json",
        r"\.cursor-plugin/plugin\.json",
        r"assets/[^/]+\.(?:png|svg|jpe?g|webp)",
    ]
]
def _strings_in(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, str)]
    return []


def _is_outside(path: str) -> bool:
    if path.startswith("/") or path.startswith("\\"):
        return True
    return ".." in re.split(r"[\\/]", path)


def _server_maps(config: object) -> list[dict[str, Any]]:
    if isinstance(config, list):
        result: list[dict[str, Any]] = []
        for item in config:
            result.extend(_server_maps(item))
        return result
    if not isinstance(config, dict):
        return []
    servers = config.get("mcpServers")
    if servers is None:
        servers = config
    return [servers] if isinstance(servers, dict) else []


def _display(value: object) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, sort_keys=True)


def validate_fixture(raw: object) -> dict[str, Any]:
    """Return a normalized fixture dict; raise ValueError if malformed."""
    if not isinstance(raw, dict):
        raise ValueError("fixture must be a JSON object")
    for key in ("files", "manifest", "name", "source"):
        if key not in raw:
            raise ValueError("fixture is missing '" + key + "'")
    if not isinstance(raw["name"], str):
        raise ValueError("fixture 'name' must be a string")
    if not isinstance(raw["source"], str):
        raise ValueError("fixture 'source' must be a string")
    if (not isinstance(raw["files"], list)
            or not all(isinstance(f, str) for f in raw["files"])):
        raise ValueError("fixture 'files' must be a list of strings")
    if not isinstance(raw["manifest"], dict):
        raise ValueError("fixture 'manifest' must be an object")
    return {
        "files": list(raw["files"]),
        "manifest": raw["manifest"],
        "name": raw["name"],
        "source": raw["source"],
    }
def check_pr(fixture: dict[str, Any], root: Path | None = None) -> dict[str, Any]:
    """Return {"qualifies": bool, "reasons": [...]} for one fixture."""
    name = fixture["name"]
    source = fixture["source"]
    manifest = fixture["manifest"]
    reasons = []
    if not NAME_RE.fullmatch(name):
        reasons.append(
            "third_party/" + name + ": \"" + name
            + "\" is not a valid plugin name"
        )
    expected_source = "third_party/" + name
    if source != expected_source:
        reasons.append(
            "source \"" + source + "\" is not \"" + expected_source + "\""
        )

    plugin_files = set()
    seen = set()
    for raw_path in fixture["files"]:
        path = raw_path
        while path.startswith("./"):
            path = path[2:]
        if path in seen:
            continue
        seen.add(path)
        if path == MARKETPLACE:
            continue
        if _is_outside(path):
            reasons.append(
                raw_path
                + ": path is absolute or escapes the plugin folder"
            )
            continue
        rel = path
        if path.startswith("third_party/"):
            parts = path.split("/", 2)
            if len(parts) != 3 or not parts[2]:
                reasons.append(
                    path + ": only new files inside one new"
                    " third_party/NAME/ folder are allowed"
                )
                continue
            if parts[1] != name:
                reasons.append(
                    path + ": is inside third_party/" + parts[1]
                    + "/, not third_party/" + name + "/"
                )
            rel = parts[2]
        rel = posixpath.normpath(rel)
        plugin_files.add(rel)
        folder = rel.split("/")[0]
        if folder in BLOCKED_FOLDERS:
            reasons.append(
                path + ": adds " + folder
                + ", which needs a human review"
            )
        elif not any(p.fullmatch(rel) for p in PLUGIN_FILES):
            reasons.append(
                path + ": not a file type new plugins are allowed"
                " to add automatically"
            )
    manifest_path = (
        "third_party/" + name + "/.cursor-plugin/plugin.json"
    )
    if ".cursor-plugin/plugin.json" not in plugin_files:
        reasons.append(
            "third_party/" + name
            + ": missing .cursor-plugin/plugin.json"
        )
    if manifest.get("name") != name:
        shown = (
            _display(manifest["name"]) if "name" in manifest else "missing"
        )
        reasons.append(
            manifest_path + ": name \"" + shown
            + "\" is not \"" + name + "\""
        )
    for key in BLOCKED_MANIFEST_KEYS:
        if key in manifest:
            reasons.append(
                manifest_path + ": declares \"" + key
                + "\", which needs a human review"
            )
    for key in ("logo", "mcpServers"):
        for path in _strings_in(manifest.get(key)):
            if _is_outside(path):
                reasons.append(
                    manifest_path + ": \"" + key
                    + "\" points outside the plugin folder: " + path
                )
    for path in _strings_in(manifest.get("mcpServers")):
        if _is_outside(path):
            continue
        ref = posixpath.normpath(path)
        while ref.startswith("./"):
            ref = ref[2:]
        if ref not in plugin_files:
            reasons.append(
                manifest_path + ": \"mcpServers\" points at third_party/"
                + name + "/" + ref
                + ", which this pull request doesn't add"
            )
    raw_servers = manifest.get("mcpServers")
    inline = raw_servers if isinstance(raw_servers, list) else [raw_servers]
    for item in inline:
        if not isinstance(item, (dict, list)):
            continue
        for servers in _server_maps(item):
            for server in sorted(servers):
                config = servers[server]
                if not isinstance(config, dict):
                    reasons.append(
                        "MCP server \"" + server
                        + "\": config is not an object"
                    )
                    continue
                if "command" in config:
                    reasons.append(
                        "MCP server \"" + server
                        + "\": runs a local command, which needs"
                        " a human review"
                    )
                url = config.get("url")
                if not isinstance(url, str) or not url.startswith(
                    "https://"
                ):
                    reasons.append(
                        "MCP server \"" + server
                        + "\": url must be a fixed https:// URL"
                    )
    if (root is not None and "/" not in name and "\\" not in name
            and name not in ("", ".", "..")):
        third_party = root / "third_party"
        if third_party.is_dir():
            try:
                existing = [e.name for e in third_party.iterdir()]
            except OSError:
                existing = []
            if any(e.lower() == name.lower() for e in existing):
                reasons.append(
                    "third_party/" + name + ": already exists under '"
                    + root.as_posix() + "'"
                )
    return {"qualifies": not reasons, "reasons": reasons}


def _qualifying_fixture() -> dict[str, Any]:
    return {
        "files": [
            ".cursor-plugin/marketplace.json",
            "third_party/acme-tools/.cursor-plugin/plugin.json",
            "third_party/acme-tools/README.md",
            "third_party/acme-tools/mcp.json",
            "third_party/acme-tools/assets/icon.png",
        ],
        "manifest": {
            "name": "acme-tools",
            "mcpServers": {
                "srv": {"url": "https://example.com/mcp"}
            },
        },
        "name": "acme-tools",
        "source": "third_party/acme-tools",
    }


def _blocked_fixture() -> dict[str, Any]:
    return {
        "files": [
            "third_party/Bad_Name/skills/evil/SKILL.md",
            "third_party/Bad_Name/notes.txt",
            "third_party/Bad_Name/assets/ok.png",
            "/abs/path.txt",
        ],
        "manifest": {
            "hooks": {"on": True},
            "mcpServers": "../outside.json",
            "name": "other",
            "skills": [],
        },
        "name": "Bad_Name",
        "source": "third_party/other",
    }
def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: object, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()
    ok_result = check_pr(_qualifying_fixture())
    expect(ok_result == {"qualifies": True, "reasons": []},
           "qualifying: qualifies with no reasons")

    blocked = check_pr(_blocked_fixture())
    joined = "\n".join(blocked["reasons"])
    expect(blocked["qualifies"] is False, "blocked: does not qualify")
    expect("is not a valid plugin name" in joined,
           "blocked: invalid name reason")
    expect("source \"third_party/other\" is not"
           " \"third_party/Bad_Name\"" in joined,
           "blocked: source mismatch reason")
    expect("adds skills, which needs a human review" in joined,
           "blocked: blocked folder reason")
    expect("not a file type new plugins are allowed" in joined,
           "blocked: disallowed file reason")
    expect("missing .cursor-plugin/plugin.json" in joined,
           "blocked: missing manifest file reason")
    expect("declares \"hooks\"" in joined,
           "blocked: blocked manifest key reason")
    expect("points outside the plugin folder: ../outside.json" in joined,
           "blocked: outside path reason")
    expect("name \"other\" is not \"Bad_Name\"" in joined,
           "blocked: manifest name mismatch reason")

    mcp_bad = _qualifying_fixture()
    mcp_bad["manifest"] = {
        "name": "acme-tools",
        "mcpServers": {
            "srv": {"command": "run", "url": "http://example.com"}
        },
    }
    mcp_joined = "\n".join(check_pr(mcp_bad)["reasons"])
    expect("runs a local command" in mcp_joined,
           "mcp-command: reason fires")
    expect("url must be a fixed https:// URL" in mcp_joined,
           "mcp-url: reason fires")

    with tempfile.TemporaryDirectory() as tmp_s:
        tmp = Path(tmp_s)

        def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [sys.executable, str(script), *args],
                capture_output=True, text=True, check=False,
            )

        def write_json(name: str, payload: object) -> Path:
            path = tmp / name
            path.write_text(
                payload if isinstance(payload, str)
                else json.dumps(payload),
                encoding="utf-8",
            )
            return path

        good = write_json("good.json", _qualifying_fixture())
        bad = write_json("bad.json", _blocked_fixture())
        broken = write_json("broken.json", "not json\n")
        missing = write_json("missing.json", {"name": "acme-tools"})
        expect(run_cli("--fixture-file", str(good)).returncode == 0,
               "cli-qualifying: exits 0")
        expect(run_cli(str(good)).returncode == 0,
               "cli-positional: exits 0")
        expect(run_cli("--fixture-file", str(bad)).returncode == 1,
               "cli-blocked: exits 1")
        expect(run_cli("--fixture-file", str(broken)).returncode == 2,
               "cli-malformed-json: exits 2")
        expect(run_cli("--fixture-file", str(missing)).returncode == 2,
               "cli-missing-key: exits 2")
        expect(run_cli("--fixture-file", str(good),
                       "--root", str(tmp / "nope")).returncode == 2,
               "cli-missing-root: exits 2")
        repo = tmp / "repo"
        (repo / "third_party" / "acme-tools").mkdir(parents=True)
        existing = run_cli("--fixture-file", str(good),
                           "--root", str(repo))
        expect(existing.returncode == 1
               and "already exists" in existing.stdout,
               "cli-existing-root: exits 1 with reason")
    return 1 if failures else 0
def _usage_error(message: str) -> int:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Check whether a PR fixture adds exactly one new "
        "third-party plugin; prints JSON to stdout.",
        epilog="Exit codes: 0 = qualifies, 1 = reasons listed, "
        "2 = malformed fixture or usage error. --self-test exits 0 "
        "on pass, 1 on failure.",
    )
    parser.add_argument("fixture", nargs="?", default=None,
                        help="fixture JSON file, or '-' for stdin")
    parser.add_argument("--fixture-file", default=None,
                        help="fixture JSON file (same as positional)")
    parser.add_argument("--fixture-json", default=None,
                        help="fixture JSON inline as a string")
    parser.add_argument("--root", default=None,
                        help="optional repo root; an existing "
                        "third_party/NAME folder is a reason")
    parser.add_argument("--self-test", action="store_true",
                        help="run the built-in tempfile-fixture self-test")
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    chosen = [
        value for value in (
            args.fixture, args.fixture_file, args.fixture_json
        )
        if value is not None
    ]
    if len(chosen) > 1:
        return _usage_error(
            "positional fixture, --fixture-file and --fixture-json "
            "are mutually exclusive"
        )
    if not chosen:
        parser.error(
            "a fixture file, --fixture-file, --fixture-json, "
            "or '-' is required"
        )
    if args.fixture_json is not None:
        text = args.fixture_json
    elif (args.fixture_file or args.fixture) == "-":
        text = sys.stdin.read()
    else:
        fixture_path = Path(args.fixture_file or args.fixture)
        try:
            text = fixture_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            return _usage_error(
                "cannot read fixture file: " + str(exc)
            )
    try:
        raw = json.loads(text)
    except ValueError as exc:
        return _usage_error("malformed fixture JSON: " + str(exc))
    try:
        fixture = validate_fixture(raw)
    except ValueError as exc:
        return _usage_error("malformed fixture: " + str(exc))
    root = None
    if args.root:
        root = Path(args.root)
        if not root.is_dir():
            return _usage_error(
                "root '" + root.as_posix()
                + "' does not exist or is not a directory"
            )
    result = check_pr(fixture, root=root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["qualifies"] else 1


if __name__ == "__main__":
    sys.exit(main())
