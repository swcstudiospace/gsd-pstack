"""quality_gate secret/link gates and the shared redaction corpus.

Temp directories only; canaries are assembled at runtime so no tracked line
carries a secret-shaped literal.
Run: python3 -m unittest tests.test_quality_gate
"""

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "omp-plugin" / "scripts"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"{name}_qg_ut", SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    import cursor_brief
    import integration_gate
    import pr_merge
    import quality_gate
    import review_gate
else:
    quality_gate = _load("quality_gate")
    integration_gate = _load("integration_gate")
    cursor_brief = _load("cursor_brief")
    review_gate = _load("review_gate")
    pr_merge = _load("pr_merge")

GH = "gh" + "p_" + "A" * 36
PAT = "github_" + "pat_" + "B" * 40
PEM_BODY = "MIIEowIBAAKCAQEA" + "q" * 40
PEM = "\n".join(["-----BEGIN " + "RSA PRIVATE KEY-----", PEM_BODY, "-----END " + "RSA PRIVATE KEY-----"])
CORPUS = {
    "github_token": GH,
    "github_pat": PAT,
    "api_key_sk": "sk" + "-" + "C" * 32,
    "aws_access_key": "AS" + "IA" + "D" * 16,
    "slack_token": "xox" + "b-" + "E" * 20,
    "private_key": PEM,
    "jwt": ".".join(["ey" + "J" + "F" * 12, "G" * 12, "H" * 12]),
    "bearer_token": "bea" + "rer " + "I" * 30,
}


class RedactorCorpusTest(unittest.TestCase):
    def test_every_redactor_and_the_scan_catch_the_corpus(self) -> None:
        for kind, secret in CORPUS.items():
            leaked = PEM_BODY if kind == "private_key" else secret.split()[-1]
            with self.subTest(kind=kind):
                text = f"value {secret} end"
                brief, count = cursor_brief.redact(text.split("\n"))
                self.assertNotIn(leaked, "\n".join(brief))
                self.assertEqual(count, secret.count("\n") + 1)
                self.assertNotIn(leaked, review_gate.redact(text))
                self.assertTrue(review_gate.has_secret(text))
                merged = pr_merge.redact(text)
                self.assertNotIn(leaked, merged)
                self.assertIn(f"secret_scan_hit:{kind}", integration_gate.scan_payload_secrets(text))
                # Only the secret is masked: the words around it stay.
                for shown in ("\n".join(brief), review_gate.redact(text), merged):
                    self.assertTrue(shown.startswith("value "), shown)
                    self.assertTrue(shown.endswith(" end"), shown)

    def test_a_token_right_after_a_hyphen_is_caught(self) -> None:
        # xoxe- is a slack prefix outside the classic a/b/p/r/s set.
        for secret in (CORPUS["api_key_sk"], CORPUS["slack_token"], "xox" + "e-" + "J" * 20):
            with self.subTest(secret=secret[:4]):
                text = "-" + secret
                self.assertNotIn(secret, cursor_brief.redact([text])[0][0])
                self.assertNotIn(secret, review_gate.redact(text))
                self.assertTrue(review_gate.has_secret(text))
                self.assertNotIn(secret, pr_merge.redact(text))

    def test_cursor_brief_counts_each_input_line_once(self) -> None:
        lines = ("password" + ": x " + PEM).split("\n")
        self.assertEqual(cursor_brief.redact(lines)[1], len(lines))
        self.assertEqual(cursor_brief.redact([]), ([], 0))


class TreeCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "repo"
        self.root.mkdir()

    def write(self, rel: str, data: str | bytes) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        return Path(rel)


class SecretScanTest(TreeCase):
    def test_every_tracked_location_encoding_and_format_is_scanned(self) -> None:
        word = "pass" + "word"
        value = "hunter" + "2-real"
        cases: dict[str, tuple[str | bytes, str]] = {
            "core_app/config.py": (f"T = '{GH}'\n", "github_token"),
            "rust/gsd-run/src/main.rs": (f"// {PAT}\n", "github_pat"),
            "docs/latin1.md": (b"caf\xe9 " + GH.encode() + b"\n", "github_token"),
            "win.env": (f"T={GH}\r\n".encode("utf-16"), "github_token"),
            "blob.cfg": (b"\0" + GH.encode() + b"\n", "github_token"),
            ".env": (f"DB_{word.upper()}={value}\n", "password-assignment"),
            "conf.json": (f'{{"{word}": "{value}"}}\n', "password-assignment"),
            "rattle/a.toml": ("k = '" + "AI" + "za" + "J" * 35 + "'\n", "google_api_key"),
            "package.ini": ("//r/:_authToken=" + "np" + "m_" + "K" * 36 + "\n", "npm_token"),
        }
        for rel, (data, name) in cases.items():
            with self.subTest(rel=rel):
                found = quality_gate.check_secrets(self.root, [self.write(rel, data)])
                self.assertEqual(found, [f"{rel}:1: {name}"])

    def test_multi_line_key_is_reported_on_its_header_line(self) -> None:
        rel = self.write("keys.txt", "x\n" + PEM + "\n")
        self.assertEqual(quality_gate.check_secrets(self.root, [rel]), ["keys.txt:2: private_key"])

    def test_hung_git_is_an_io_error(self) -> None:
        hang = subprocess.TimeoutExpired("git", 1)
        with mock.patch.object(subprocess, "run", side_effect=hang):
            with self.assertRaises(OSError):
                quality_gate.tracked_files(self.root)


class LinkGateTest(TreeCase):
    def test_outside_repo_and_reference_links_are_violations(self) -> None:
        (self.base / "outside.md").write_text("x\n", encoding="utf-8")
        rel = self.write("docs/a.md", "[x](../../outside.md)\n\n[r]: missing.md\n")
        self.assertEqual(
            quality_gate.check_links(self.root, [rel]),
            ["docs/a.md:1: outside-repo-link: ../../outside.md", "docs/a.md:3: broken-link: missing.md"],
        )

    def test_fenced_examples_are_skipped_and_line_numbers_kept(self) -> None:
        rel = self.write("a.md", "```md\n[x](nope.md)\n[r]: nope.md\n```\n[y](gone.md)\n")
        self.assertEqual(quality_gate.check_links(self.root, [rel]), ["a.md:5: broken-link: gone.md"])

    def test_indented_backticks_do_not_hide_a_dedented_link(self) -> None:
        rel = self.write("a.md", "    ```\n[x](gone.md)\n    ```\n\n- item\n\n\t```\n\t[y](nope.md)\n\t```\n")
        self.assertEqual(quality_gate.check_links(self.root, [rel]), ["a.md:2: broken-link: gone.md"])

    def test_reference_destination_may_wrap_but_prose_is_not_one(self) -> None:
        rel = self.write("a.md", '[note]: remember the docs\n\n[r]:\n  gone.md "title"\n')
        self.assertEqual(quality_gate.check_links(self.root, [rel]), ["a.md:3: broken-link: gone.md"])

    def test_angle_bracket_destination_keeps_its_spaces(self) -> None:
        self.write("my file.md", "x\n")
        rel = self.write("a.md", "[r]: <my file.md>\n[x](<my file.md>)\n[y](<no file.md>)\n")
        self.assertEqual(quality_gate.check_links(self.root, [rel]), ["a.md:3: broken-link: no file.md"])

    def test_links_after_listed_or_dedented_fences_are_still_checked(self) -> None:
        cases = {
            "dedent.md": "    ```\n\n> ```\n> make\n> ```\n> See [setup](missing.md).\n",
            "quoted-list.md": "> - ```sh\n>   make\n>   ```\n> See [setup](missing.md).\n",
            "list-quote.md": "- > ```\n  > make\n  > ```\n  > See [setup](missing.md).\n",
            "unclosed.md": "- ```\n  make\n\nSee [setup](missing.md).\n",
            "new-list.md": "> ```\n> make\n- > See [setup](missing.md).\n",
        }
        rels = [self.write(name, body) for name, body in cases.items()]
        self.assertEqual(
            quality_gate.check_links(self.root, rels),
            [f"{name}:{len(body.splitlines())}: broken-link: missing.md" for name, body in cases.items()],
        )

    def test_external_schemes_and_protocol_relative_urls_are_skipped(self) -> None:
        rel = self.write(
            "a.md",
            "[a]: ftp://h/x\n[b]: tel:+15550100\n[c]: data:text/plain,x\n[d]: //h/path\n[e]: file:///etc/passwd\n[f]: note:1.md\n",
        )
        self.assertEqual(
            quality_gate.check_links(self.root, [rel]),
            ["a.md:5: broken-link: file:///etc/passwd", "a.md:6: broken-link: note:1.md"],
        )

    def test_fences_in_blockquotes_are_skipped_until_the_quote_ends(self) -> None:
        rel = self.write(
            "a.md",
            "> ```\n> [x](nope.md)\n> > ```\n> [y](nope.md)\n> ```\n> [z](one.md)\n\n> > ~~~\n> > [x](nope.md)\n[w](two.md)\n",
        )
        self.assertEqual(
            quality_gate.check_links(self.root, [rel]),
            ["a.md:6: broken-link: one.md", "a.md:10: broken-link: two.md"],
        )


if __name__ == "__main__":
    unittest.main()
