"""The shared redaction corpus.

Canaries are assembled at runtime so no tracked line
carries a secret-shaped literal.
Run: python3 -m unittest tests.test_quality_gate
"""

import importlib.util
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "omp-plugin" / "scripts"


def _load(name):
    spec = importlib.util.spec_from_file_location(f"{name}_qg_ut", SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


cursor_brief = _load("cursor_brief")
review_gate = _load("review_gate")
pr_merge = _load("pr_merge")

GH = "gh" + "p_" + "A" * 36
PAT = "github_" + "pat_" + "B" * 40
PEM_BODY = "MIIEowIBAAKCAQEA" + "q" * 40
PEM = "\n".join(["-----BEGIN " + "RSA PRIVATE KEY-----", PEM_BODY,
                 "-----END " + "RSA PRIVATE KEY-----"])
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
    def test_every_redactor_catches_the_corpus(self):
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
                # Only the secret is masked: the words around it stay.
                for shown in ("\n".join(brief), review_gate.redact(text), merged):
                    self.assertTrue(shown.startswith("value "), shown)
                    self.assertTrue(shown.endswith(" end"), shown)

    def test_a_token_right_after_a_hyphen_is_caught(self):
        # xoxe- is a slack prefix outside the classic a/b/p/r/s set.
        for secret in (CORPUS["api_key_sk"], CORPUS["slack_token"],
                       "xox" + "e-" + "J" * 20):
            with self.subTest(secret=secret[:4]):
                text = "-" + secret
                self.assertNotIn(secret, cursor_brief.redact([text])[0][0])
                self.assertNotIn(secret, review_gate.redact(text))
                self.assertTrue(review_gate.has_secret(text))
                self.assertNotIn(secret, pr_merge.redact(text))

    def test_cursor_brief_counts_each_input_line_once(self):
        lines = ("password" + ": x " + PEM).split("\n")
        self.assertEqual(cursor_brief.redact(lines)[1], len(lines))
        self.assertEqual(cursor_brief.redact([]), ([], 0))


if __name__ == "__main__":
    unittest.main()
