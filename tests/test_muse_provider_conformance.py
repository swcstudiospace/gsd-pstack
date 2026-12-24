"""Conformance tests for the pre-freeze Muse APP provider skeleton.

The muse.ai chat protocol is UNKNOWN (no capture yet; see
.planning/phases/25-muse-provider/PROTOCOL.md). Until the phase-26
capture freezes it, the shipped provider under
omp-plugin/providers/muse-app/ must:

- contain exactly the frozen skeleton layout,
- register exactly ONE model row (id ``muse-wonder-full``),
- contain no invented endpoint / credential-shaped literals, and no
  live network calls in the transport,
- keep ``PROTOCOL_FROZEN = false`` so nothing can claim a frozen wire
  protocol that has never been observed.

These are grep/file assertions over named paths (the verification
named in .planning/phases/25-muse-provider/REQUIREMENTS.md); they make
zero network calls. Behavioural coverage lives in the node:test suite
at omp-plugin/providers/muse-app/muse-app.test.ts.

Run: python3 -m unittest discover -s tests
"""

import re
import unittest
from pathlib import Path
from typing import Iterator

REPO_ROOT = Path(__file__).resolve().parents[1]
PROVIDER_DIR = REPO_ROOT / "omp-plugin" / "providers" / "muse-app"

# Shipped (non-test) TypeScript modules of the skeleton.
SHIPPED_TS = ("index.ts", "transport.ts", "auth.ts", "stream-map.ts", "mock-transport.ts")

# Literals that would mean an endpoint, credential name, or wire detail
# was invented before capture. None may appear in shipped TS.
FORBIDDEN = (
    "api.meta.ai",
    "MODEL_API_KEY",
    "wss://",
    "gateway.meta.ai",
    "edge-chat",
    "shortwave.meta.ai",
    "LLM_",
)


def _read(name: str) -> str:
    return (PROVIDER_DIR / name).read_text(encoding="utf-8")


def _code_lines(source: str) -> Iterator[str]:
    """Yield lines that are not comment-only, so a comment merely
    *mentioning* a banned call (e.g. "never calls fetch(") is not
    mistaken for a live call."""
    in_block = False
    for line in source.splitlines():
        stripped = line.strip()
        if in_block:
            if "*/" in stripped:
                in_block = False
            continue
        if stripped.startswith("/*"):
            if "*/" not in stripped[2:]:
                in_block = True
            continue
        if stripped.startswith(("//", "*")):
            continue
        yield line


class TestLayout(unittest.TestCase):
    def test_skeleton_files_exist(self) -> None:
        for name in (*SHIPPED_TS, "muse-app.test.ts", "README.md"):
            with self.subTest(file=name):
                self.assertTrue(
                    (PROVIDER_DIR / name).is_file(),
                    f"missing skeleton file: omp-plugin/providers/muse-app/{name}",
                )


class TestSingleModelRow(unittest.TestCase):
    def test_exactly_one_model_row_with_the_frozen_id(self) -> None:
        ids = []
        for name in SHIPPED_TS:
            ids += re.findall(r"""\bid\s*:\s*["']([^"']+)["']""", _read(name))
        model_ids = [i for i in ids if i.startswith("muse-")]
        self.assertEqual(
            model_ids,
            ["muse-wonder-full"],
            f"expected exactly one model row id 'muse-wonder-full', got {model_ids}",
        )

    def test_provider_registers_as_muse(self) -> None:
        self.assertRegex(
            _read("index.ts"),
            r"""registerProvider\(\s*["']muse["']""",
        )

    def test_model_row_display_metadata(self) -> None:
        index = _read("index.ts")
        # Display name and provisional display limits (metadata only,
        # not observed wire facts).
        self.assertIn("Muse Wonder Full", index)
        self.assertRegex(index, r"contextWindow\s*:\s*1048576\b")
        self.assertRegex(index, r"maxTokens\s*:\s*131072\b")


class TestNoInventedWire(unittest.TestCase):
    def test_forbidden_literals_absent_from_shipped_ts(self) -> None:
        for name in SHIPPED_TS:
            source = _read(name)
            for literal in FORBIDDEN:
                with self.subTest(file=name, literal=literal):
                    self.assertNotIn(
                        literal,
                        source,
                        f"{name} contains forbidden pre-freeze literal {literal!r} "
                        "(endpoints/credentials must not be invented before capture)",
                    )

    def test_no_live_network_calls_in_transport(self) -> None:
        code = "\n".join(_code_lines(_read("transport.ts")))
        self.assertNotIn("fetch(", code)
        self.assertNotIn("WebSocket(", code)

    def test_no_secret_shaped_fields_in_shipped_ts(self) -> None:
        # Stored sessions are opaque {label, obtainedAt}; shipped code
        # must not grow cookie/token/password fields before capture
        # names what a stored login actually persists (U-3 unknown).
        for name in SHIPPED_TS:
            code = "\n".join(_code_lines(_read(name)))
            for pattern in (r"\bcookie\b", r"\bpassword\b", r"\bapi[_-]?key\b"):
                with self.subTest(file=name, pattern=pattern):
                    self.assertIsNone(
                        re.search(pattern, code, flags=re.IGNORECASE),
                        f"{name} matches secret-shaped pattern {pattern!r}",
                    )


class TestProtocolFreezeFlag(unittest.TestCase):
    def test_protocol_frozen_is_declared_false(self) -> None:
        found = [
            name
            for name in SHIPPED_TS
            if re.search(r"\bPROTOCOL_FROZEN\b[^=\n]*=\s*false\b", _read(name))
        ]
        self.assertTrue(
            found,
            "no shipped TS file declares PROTOCOL_FROZEN = false; the "
            "skeleton must state the protocol is not frozen",
        )

    def test_protocol_frozen_is_never_true(self) -> None:
        for name in SHIPPED_TS:
            with self.subTest(file=name):
                self.assertIsNone(
                    re.search(r"\bPROTOCOL_FROZEN\b[^=\n]*=\s*true\b", _read(name)),
                    f"{name} claims PROTOCOL_FROZEN = true without a capture",
                )


class TestReadmeHonesty(unittest.TestCase):
    def test_readme_states_pre_freeze_and_no_live_chat(self) -> None:
        readme = _read("README.md").lower()
        self.assertIn("pre-freeze", readme)
        self.assertIn("live chat does not work", readme)
        self.assertIn(".planning/phases/25-muse-provider/", readme)


if __name__ == "__main__":
    unittest.main()
