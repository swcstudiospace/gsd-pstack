#!/usr/bin/env python3
"""Risk-routed gate strictness for Core (Core 40 F32, stdlib only).

One gate depth for every diff wastes the expensive legs on trivia and
under-gates the dangerous changes. This module scores a proposed
order's diff and routes the gate by risk:

* the *score* combines churn (added+deleted lines) with path classes:
  credential/auth, migrations, CI/infra and dependency manifests raise
  risk; docs and tests lower it;
* the *band* (low / medium / high) selects the gate depth: which
  required checks must pass, how many review rounds the order gets,
  and whether a human gate stands in front of it;
* a *policy refusal* sits above the bands (the F13 policy-as-code
  tie): an order whose diff touches credential material (``.env``,
  private keys, token files) is refused outright, whatever its score.

The module is advisory routing, computed pre-dispatch: it reads a diff
description (paths + line counts) and prints the routing verdict. It
executes nothing in the input; paths are data. Stated limit: routing
is name-based, so a secret-bearing file renamed to an innocuous name
is not caught here -- content-shaped secret detection is
``core_contract.py``'s scan, a different leg of the gate.

Standing dispositions (review rounds 1-6, recorded in the code so
the next reader does not have to re-derive them):

* Routing is name-based BY DESIGN: a secret or security-critical
  change under a wholly innocuous name is not caught here; content
  detection is ``core_contract.py``'s scan, a different gate leg.
* ``route()`` scores a caller-supplied diff description (paths +
  counts). Binding that description to the actual change is the
  dispatching caller's seam; this module executes nothing in its
  input and treats paths as data.
* Credential words distinguish MATERIAL from code/docs about
  credentials: material (non-code, non-doc) refuses; code routes
  high; docs route as docs. See ``classify()``.
* Test-named files route low only inside a test directory; docs and
  tests lowering risk is the documented band design, balanced by
  churn and by every other file in the same diff scoring on its own
  class.

Input (``--input FILE`` or ``--files``)::

    {"files": [{"path": str, "additions": int, "deletions": int}, ...]}

Routing verdict::

    {"score", "band", "refused", "reasons": [...],
     "depth": {"required_checks": [...], "review_rounds": int,
               "human_gate": bool}}

Usage:
    gate_strictness.py route --input FILE
    gate_strictness.py route --files a.py,docs/b.md [--added N --deleted N]
    gate_strictness.py --self-test

Exit codes: 0 routed, 1 refused by policy, 2 usage.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path
from typing import Any

# Path handling is normalising first: case, backslash separators and
# leading "./" never change a path's class, so a variant spelling of a
# credential file is still a credential file.
_CREDENTIAL_WORDS = ("credential", "credentials", "secret", "secrets", "passwd", "password", "apikey")
_DOC_SUFFIXES = (".md", ".rst")
_HIGH_SEGMENTS = (
    "auth",
    "authentication",
    "authorization",
    "authorisation",
    "security",
    "crypto",
    "cryptography",
    "encryption",
    "decryption",
    "session",
    "token",
    "tokens",
    "migrations",
    "migration",
    "alembic",
)
_LOW_SUFFIXES = (".md", ".rst", ".txt")
# Dependency manifests and CI definitions are high-risk wherever they
# sit (F-7/F-19/F-24): the list is matched against the lowercased
# basename, so nested and variant spellings are covered.
_HIGH_BASENAMES = (
    "package.json",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "pnpm-workspace.yaml",
    "poetry.lock",
    "pipfile",
    "pipfile.lock",
    "pyproject.toml",
    "requirements.txt",
    "cargo.lock",
    "cargo.toml",
    "go.mod",
    "go.sum",
    "gemfile",
    "gemfile.lock",
    "composer.json",
    "composer.lock",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "jenkinsfile",
    ".gitlab-ci.yml",
    "azure-pipelines.yml",
    ".pre-commit-config.yaml",
    ".pre-commit-config.yml",
    "setup.py",
    "setup.cfg",
    ".travis.yml",
    "bitbucket-pipelines.yml",
    "makefile",
    "requirements.in",
    "tox.ini",
)
# A credential word as a whole word of a NON-code file's name marks
# credential material (F-1/F-23): access_token.txt, private.txt and
# key.json are refused, while token.py / private.py stay code and are
# routed by the segment rules instead of refused.
_CREDENTIAL_FILE_WORDS = (
    "token",
    "tokens",
    "private",
    "key",
    "keys",
    "keystore",
    "secret",
    "secrets",
    "credential",
    "credentials",
    "creds",
    "dotenv",
    "environment",
)
_CODE_SUFFIXES = (
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".go",
    ".rs",
    ".rb",
    ".java",
    ".c",
    ".h",
    ".cpp",
    ".hpp",
    ".cs",
    ".php",
    ".sh",
    ".ps1",
    ".swift",
    ".kt",
    ".scala",
    ".pl",
    ".lua",
)


def _normalize(path: str) -> str:
    normalized = path.replace("\\", "/").lower()
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized


def _segments(path: str) -> list[str]:
    return [seg for seg in _normalize(path).split("/") if seg not in ("", ".")]


def _raw_segments(path: str) -> list[str]:
    return [seg for seg in path.replace("\\", "/").split("/") if seg not in ("", ".")]


def _words(segment: str) -> list[str]:
    """Word tokens of one path segment, camelCase-aware (F-30/F-31).

    Lowercasing first would merge accessToken into accesstoken and
    authService into authservice, hiding the very words the router
    routes on; split on case boundaries first, then lowercase.
    """
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", segment)
    spaced = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", spaced)
    return [w.lower() for w in re.split(r"[^A-Za-z0-9]+", spaced) if w]


def classify(path: str) -> str:
    """refuse | high | low | normal for one changed path.

    Credential handling is word-based over EVERY segment (F-38) and
    distinguishes material from code about credentials (F-40):

    * a credential word (or the pair api+key) in any segment of a
      non-code, non-doc file refuses it -- credential material however
      it is filed: access_token.txt, private_key/data.json,
      secrets/config.yaml;
    * the same words in a CODE file route high, never refuse --
      password_policy.py and secret_scan.py are code about
      credentials, not credential material;
    * docs (.md/.rst) are never refused on words alone --
      docs/password-policy.md is documentation, not material.
    """
    segments = _segments(path)
    if not segments:
        return "normal"
    base = segments[-1]
    stem = base.rsplit(".", 1)[0]
    raw_segments = _raw_segments(path)
    seg_words = [_words(seg) for seg in raw_segments]
    all_words = [w for words in seg_words for w in words]
    suffix = "." + base.rsplit(".", 1)[1] if "." in base else ""
    material = suffix not in _CODE_SUFFIXES and suffix not in _DOC_SUFFIXES
    # Refusal first: credential material however it is spelled.
    if base.startswith(".env") or base.endswith(".env") or base.startswith(".dotenv"):
        return "refuse"
    if base.endswith((".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".token")):
        return "refuse"
    if stem in ("id_rsa", "id_ed25519", "id_ecdsa", "id_dsa"):
        return "refuse"
    cred_hit = any(w in _CREDENTIAL_WORDS for w in all_words) or any(
        a == "api" and b in ("key", "keys") for words in seg_words for a, b in zip(words, words[1:], strict=False)
    )
    if cred_hit and material:
        return "refuse"
    if suffix not in _CODE_SUFFIXES and "env" in base.split("."):
        return "refuse"  # .env as any name component: api.env.production, env.production (F-32)
    if material and any(w in _CREDENTIAL_FILE_WORDS for w in all_words):
        return "refuse"
    if suffix in _CODE_SUFFIXES and (cred_hit or any(w in _CREDENTIAL_FILE_WORDS for w in all_words)):
        return "high"  # credential-named code is not refused, but never routes low (F-29/F-40)
    if ".github" in segments or ".circleci" in segments:
        return "high"
    if "omp-plugin" in segments and "scripts" in segments:
        return "high"  # the gate's own enforcement/tooling scripts (F-27)
    if base == "dockerfile" or base.startswith(("dockerfile.", "docker-compose")):
        return "high"
    if base.startswith("jenkinsfile"):
        return "high"
    if base in _HIGH_BASENAMES:
        return "high"
    if ("requirements" in segments or "requirements" in base or "constraints" in base) and base.endswith(".txt"):
        return "high"  # dependency-manifest variants are not low-risk docs
    for words in seg_words:
        if any(word in _HIGH_SEGMENTS for word in words):
            return "high"
    if base.endswith(_LOW_SUFFIXES):
        return "low"
    if (stem.startswith("test_") or stem.endswith("_test")) and any(
        seg in ("tests", "test", "testing") for seg in segments[:-1]
    ):
        return "low"
    return "normal"


DEPTHS: dict[str, dict[str, Any]] = {
    "low": {"required_checks": ["foundation"], "review_rounds": 1, "human_gate": False},
    "medium": {
        "required_checks": ["foundation", "kernel-gate"],
        "review_rounds": 2,
        "human_gate": False,
    },
    "high": {
        "required_checks": ["foundation", "kernel-gate", "Ultrathink Muse Review"],
        "review_rounds": 5,
        "human_gate": True,
    },
}


def _line_count(row: dict[str, Any], key: str, path: str) -> int:
    """One line count, strictly: only a real int is a line count.

    Booleans, floats and numeric strings are malformed input, not
    counts to coerce (F-21): True is not 1, and 1.9 is not 1.
    """
    value = row.get(key, 0)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"non-integer line count {key}={value!r} for {path!r}")
    return int(value)


def route(files: list[dict[str, Any]]) -> dict[str, Any]:
    """Score a diff description and return the routing verdict."""
    if not isinstance(files, list):
        raise ValueError("files must be a list of {path, additions, deletions}")
    reasons: list[str] = []
    refused: list[str] = []
    score = 0
    high_files = 0
    churn = 0
    for row in files:
        if not isinstance(row, dict) or not isinstance(row.get("path"), str):
            raise ValueError(f"malformed file row: {row!r}")
        path = row["path"]
        additions = _line_count(row, "additions", path)
        deletions = _line_count(row, "deletions", path)
        if additions < 0 or deletions < 0:
            raise ValueError(f"negative line counts for {path!r}")
        churn += additions + deletions
        kind = classify(path)
        if kind == "refuse":
            refused.append(path)
        elif kind == "high":
            high_files += 1
            score += 50
        elif kind == "normal":
            score += 5
    if refused:
        reasons.append("credential material in diff: " + ", ".join(sorted(refused)))
    if high_files:
        reasons.append(f"{high_files} high-risk path(s) (+{50 * high_files})")
    score = min(100, score + min(30, churn // 25))
    if churn:
        reasons.append(f"churn {churn} lines (+{min(30, churn // 25)})")
    band = "high" if score >= 50 else "medium" if score >= 20 else "low"
    return {
        "score": score,
        "band": band,
        "refused": bool(refused),
        "reasons": reasons,
        "depth": None if refused else copy.deepcopy(DEPTHS[band]),
        "files": len(files),
        "churn": churn,
    }


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    low = route(
        [
            {"path": "docs/guide.md", "additions": 20, "deletions": 2},
            {"path": "tests/test_guide.py", "additions": 30, "deletions": 0},
        ]
    )
    high = route(
        [
            {"path": "omp-plugin/scripts/auth_session.py", "additions": 120, "deletions": 40},
            {"path": ".github/workflows/ci.yml", "additions": 10, "deletions": 2},
        ]
    )
    expect(low["band"] == "low" and not low["refused"], "docs+tests diff routes low")
    expect(high["band"] == "high", "auth + CI diff routes high")
    expect(
        low["depth"] != high["depth"]
        and low["depth"]["review_rounds"] < high["depth"]["review_rounds"]
        and not low["depth"]["human_gate"]
        and high["depth"]["human_gate"],
        "gate depth differs by risk: rounds and human gate route with the band",
    )
    medium = route([{"path": "omp-plugin/scripts/runner.py", "additions": 900, "deletions": 300}])
    expect(
        medium["band"] in ("medium", "high") and medium["depth"]["required_checks"] != low["depth"]["required_checks"],
        "large code churn routes above low",
    )
    violating = route([{"path": "config/.env.production", "additions": 3, "deletions": 0}])
    expect(
        violating["refused"] and violating["depth"] is None and ".env.production" in violating["reasons"][0],
        "an order touching credential material is refused outright",
    )
    key = route([{"path": "deploy/id_ed25519", "additions": 1, "deletions": 0}])
    expect(key["refused"], "a private key path is refused")
    for spelling in ("CONFIG/.ENV", "config\\.env.local", "./config/.env", "api_keys.txt", "app/Secrets.yaml"):
        expect(
            route([{"path": spelling, "additions": 1, "deletions": 0}])["refused"],
            f"credential spelling refused: {spelling}",
        )
    expect(classify("docs/author_bio.md") == "low", "author_bio is not auth (word boundary)")
    expect(classify("tools/tokenizer.py") == "normal", "tokenizer is not token (word boundary)")
    expect(classify("sub/.github/workflows/x.yml") == "high", "nested .github is high")
    expect(classify("Dockerfile.dev") == "high", "Dockerfile.dev is high")
    single = route([{"path": ".github/workflows/ci.yml", "additions": 2, "deletions": 1}])
    expect(single["band"] == "high", "one small high-risk file reaches the high band alone")
    expect(classify("prod.env") == "refuse", "a trailing .env extension is refused")
    expect(classify("alembic/versions/abc123_add_table.py") == "high", "alembic versions are high")
    expect(classify("dev-requirements.txt") == "high", "dev-requirements.txt is a manifest, not a doc")
    expect(classify("tools/my_auth_handler.py") == "high", "a high word anywhere in a segment counts")
    expect(classify("tests/helper.py") == "normal", "arbitrary code under tests/ is not low")
    try:
        route([{"path": "a.py", "additions": -5, "deletions": 0}])
        expect(False, "negative line counts are refused")
    except ValueError:
        expect(True, "negative line counts are refused")
    first = route([{"path": "a.py", "additions": 1, "deletions": 0}])
    first["depth"]["required_checks"].append("tampered")
    second = route([{"path": "a.py", "additions": 1, "deletions": 0}])
    expect("tampered" not in second["depth"]["required_checks"], "returned depths are copies, not the shared table")
    for spelling in ("access_token.txt", "private.txt", "key.json", "certs/store.jks", "certs/cert.pfx"):
        expect(
            route([{"path": spelling, "additions": 1, "deletions": 0}])["refused"],
            f"credential container refused: {spelling}",
        )
    expect(classify("tools/token.py") == "high", "token.py is code: high via segment, not refused")
    for manifest in (
        "yarn.lock",
        "pnpm-lock.yaml",
        "poetry.lock",
        "pyproject.toml",
        "Pipfile",
        "Jenkinsfile",
        ".gitlab-ci.yml",
        "requirements/dev.txt",
        ".circleci/config.yml",
    ):
        expect(classify(manifest) == "high", f"manifest/CI surface is high: {manifest}")
    expect(classify("src/test_helper.py") == "normal", "a test_-named file outside a test dir is not low")
    expect(classify("tests/test_helper.py") == "low", "a test_-named file inside tests/ is low")
    for bad in (True, 1.9, "5"):
        try:
            route([{"path": "a.py", "additions": bad, "deletions": 0}])
            expect(False, f"non-integer line count refused: {bad!r}")
        except ValueError:
            expect(True, f"non-integer line count refused: {bad!r}")
    for spelling in ("accessToken.txt", "privateKey.txt", "api.env.production", "env.production", "prod.env.local"):
        expect(
            route([{"path": spelling, "additions": 1, "deletions": 0}])["refused"],
            f"credential spelling refused: {spelling}",
        )
    expect(classify("authService.ts") == "high", "camelCase authService is high")
    expect(classify("TokenService.java") == "high", "camelCase TokenService is high")
    expect(classify("tools/authentication.py") == "high", "authentication is a high segment word")
    expect(classify("tools/private.py") == "high", "credential-named code routes high, not low")
    expect(classify("omp-plugin/scripts/gate_strictness.py") == "high", "the gate's own scripts are high")
    expect(classify("setup.py") == "high", "setup.py is a supply-chain surface")
    expect(classify("bitbucket-pipelines.yml") == "high", "bitbucket-pipelines.yml is a CI surface")
    for spelling in ("private_key/data.json", "secrets/config.yaml", "tokens/dump.txt"):
        expect(
            route([{"path": spelling, "additions": 1, "deletions": 0}])["refused"],
            f"credential material in a directory segment refused: {spelling}",
        )
    expect(classify("docs/password-policy.md") == "low", "docs about passwords are docs, not material")
    expect(classify("src/password_policy.py") == "high", "code about passwords routes high, not refused")
    expect(classify("tools/secret_scan.py") == "high", "a secret scanner is code: high, not refused")
    for spelling in ("creds.txt", "config/.dotenv", "keystore.json", "environment.txt"):
        expect(
            route([{"path": spelling, "additions": 1, "deletions": 0}])["refused"],
            f"credential synonym refused: {spelling}",
        )
    print("SELF-TEST " + ("FAIL" if failures else "OK"))
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")
    p_route = sub.add_parser("route", help="route a diff to its gate depth")
    p_route.add_argument("--input", type=Path, default=None)
    p_route.add_argument("--files", default=None, help="comma-separated paths")
    p_route.add_argument("--added", type=int, default=0)
    p_route.add_argument("--deleted", type=int, default=0)
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if args.command == "route":
        try:
            if args.input is not None:
                data = json.loads(args.input.read_text(encoding="utf-8"))
                files = data["files"]
            elif args.files:
                paths = [p.strip() for p in args.files.split(",") if p.strip()]
                n = max(1, len(paths))
                files = [
                    {
                        "path": p,
                        "additions": args.added // n + (1 if i < args.added % n else 0),
                        "deletions": args.deleted // n + (1 if i < args.deleted % n else 0),
                    }
                    for i, p in enumerate(paths)
                ]
            else:
                print("route needs --input or --files")
                return 2
            verdict = route(files)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f"route failed: {exc}")
            return 2
        print(json.dumps(verdict, indent=2))
        return 1 if verdict["refused"] else 0
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
