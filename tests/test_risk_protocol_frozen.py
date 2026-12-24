"""R-17 protocol-freeze fixtures (design-n7 R-17; AC-RISK-16).

Pins the pre-freeze honesty of the Muse provider skeleton at
the transport surface: PROTOCOL_FROZEN is exported exactly
``false`` in every shipped file, the live stream routes to the
unavailable transport while it is false, and a planted fake
capture in a tempfile tree changes nothing — the transport
reads no files and opens no connections, so fabrication has
no surface to act on in this code.
"""

import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PROVIDER_DIR = REPO_ROOT / "omp-plugin" / "providers" / "muse-app"
SHIPPED_TS = ("index.ts", "transport.ts", "auth.ts", "stream-map.ts",
              "mock-transport.ts")


def _read(name: str) -> str:
    return (PROVIDER_DIR / name).read_text(encoding="utf-8")


class TestProtocolFrozenPin(unittest.TestCase):
    def test_exported_exactly_false_in_transport(self) -> None:
        self.assertRegex(
            _read("transport.ts"),
            r"export const PROTOCOL_FROZEN:\s*boolean\s*=\s*false\s*;")

    def test_never_true_in_any_shipped_ts(self) -> None:
        for name in SHIPPED_TS:
            path = PROVIDER_DIR / name
            if not path.exists():
                continue
            with self.subTest(file=name):
                self.assertNotRegex(
                    _read(name), r"PROTOCOL_FROZEN[^=\n]*=\s*true\b")

    def test_unavailable_transport_reports_unavailable(self) -> None:
        transport = _read("transport.ts")
        self.assertIn("class UnavailableTransport", transport)
        self.assertIn('code: "unavailable"', transport)
        self.assertIn("no Muse wire protocol has been captured", transport)

    def test_index_routes_to_unavailable_while_unfrozen(self) -> None:
        index = _read("index.ts")
        self.assertIn("!PROTOCOL_FROZEN", index)
        self.assertIn("UnavailableTransport", index)


class TestFakeCaptureChangesNothing(unittest.TestCase):
    def test_planted_capture_tree_still_false_and_unavailable(self) -> None:
        transport = _read("transport.ts")
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "capture.har"
            fake.write_text(
                '{"log": {"entries": [{"serverIPAddress": "127.0.0.1"}]}}'
                "\nPROTOCOL_FROZEN = true\nPOST https://example.invalid/v1/chat\n",
                encoding="utf-8")
            # The planted tree is inert input the shipped code never reads.
            self.assertTrue(fake.is_file())
            self.assertRegex(
                transport,
                r"export const PROTOCOL_FROZEN:\s*boolean\s*=\s*false\s*;")
        for token in ("readFile", "node:fs", "fetch(", "http://", "https://"):
            self.assertNotIn(token, transport)


if __name__ == "__main__":
    unittest.main()
