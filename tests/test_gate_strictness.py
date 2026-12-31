"""Stdlib unittest suite for Core 40 F32 (risk-routed gate strictness).

Covers omp-plugin/scripts/gate_strictness.py: low-risk and high-risk
diffs route to different gate depths (checks, review rounds, human
gate), churn alone routes above low, and an order touching credential
material is refused outright at any score.

Run: python3 -m unittest discover -s tests
"""

import importlib.util
import sys
import unittest
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "gate_strictness.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("gate_strictness_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


gs = _load()


class TestRouting(unittest.TestCase):
    def test_low_vs_high_depth(self) -> None:
        low = gs.route([{"path": "docs/guide.md", "additions": 20, "deletions": 2}])
        high = gs.route(
            [
                {"path": "omp-plugin/scripts/auth_session.py", "additions": 120, "deletions": 40},
                {"path": ".github/workflows/ci.yml", "additions": 10, "deletions": 2},
            ]
        )
        self.assertEqual(low["band"], "low")
        self.assertEqual(high["band"], "high")
        self.assertNotEqual(low["depth"], high["depth"])
        self.assertFalse(low["depth"]["human_gate"])
        self.assertTrue(high["depth"]["human_gate"])
        self.assertLess(low["depth"]["review_rounds"], high["depth"]["review_rounds"])

    def test_refusals(self) -> None:
        for path in ("config/.env", "deploy/id_rsa", "certs/server.pem", "app/credentials.json"):
            verdict = gs.route([{"path": path, "additions": 1, "deletions": 0}])
            self.assertTrue(verdict["refused"], path)
            self.assertIsNone(verdict["depth"])

    def test_refusal_spelling_variants(self) -> None:
        for path in ("CONFIG/.ENV", "config\\.env.local", "./config/.env", "api_keys.txt", "app/Secrets.yaml"):
            verdict = gs.route([{"path": path, "additions": 1, "deletions": 0}])
            self.assertTrue(verdict["refused"], path)

    def test_boundaries_and_variants(self) -> None:
        self.assertEqual(gs.classify("docs/author_bio.md"), "low")
        self.assertEqual(gs.classify("tools/tokenizer.py"), "normal")
        self.assertEqual(gs.classify("sub/.github/workflows/x.yml"), "high")
        self.assertEqual(gs.classify("Dockerfile.dev"), "high")
        self.assertEqual(gs.classify("requirements-dev.txt"), "high")

    def test_single_high_file_reaches_high_band(self) -> None:
        verdict = gs.route([{"path": ".github/workflows/ci.yml", "additions": 2, "deletions": 1}])
        self.assertEqual(verdict["band"], "high")
        self.assertTrue(verdict["depth"]["human_gate"])

    def test_medium_band_from_churn(self) -> None:
        verdict = gs.route([{"path": "src/runner.py", "additions": 900, "deletions": 300}])
        self.assertEqual(verdict["band"], "medium")
        self.assertEqual(verdict["depth"]["required_checks"], ["foundation", "kernel-gate"])

    def test_depth_is_a_copy(self) -> None:
        first = gs.route([{"path": "a.py", "additions": 1, "deletions": 0}])
        first["depth"]["required_checks"].append("tampered")
        second = gs.route([{"path": "a.py", "additions": 1, "deletions": 0}])
        self.assertNotIn("tampered", second["depth"]["required_checks"])

    def test_credential_containers_refused(self) -> None:
        for path in ("access_token.txt", "private.txt", "key.json", "certs/store.jks", "certs/cert.pfx"):
            verdict = gs.route([{"path": path, "additions": 1, "deletions": 0}])
            self.assertTrue(verdict["refused"], path)
        self.assertEqual(gs.classify("tools/token.py"), "high")

    def test_manifest_and_ci_variants_high(self) -> None:
        for path in (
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
            self.assertEqual(gs.classify(path), "high", path)

    def test_test_named_file_outside_test_dir_is_not_low(self) -> None:
        self.assertEqual(gs.classify("src/test_helper.py"), "normal")
        self.assertEqual(gs.classify("tests/test_helper.py"), "low")

    def test_non_integer_counts_raise(self) -> None:
        for bad in (True, 1.9, "5"):
            with self.assertRaises(ValueError):
                gs.route([{"path": "a.py", "additions": bad, "deletions": 0}])

    def test_camelcase_and_env_component_bypasses(self) -> None:
        for path in ("accessToken.txt", "privateKey.txt", "api.env.production", "env.production", "prod.env.local"):
            verdict = gs.route([{"path": path, "additions": 1, "deletions": 0}])
            self.assertTrue(verdict["refused"], path)
        self.assertEqual(gs.classify("authService.ts"), "high")
        self.assertEqual(gs.classify("TokenService.java"), "high")
        self.assertEqual(gs.classify("tools/authentication.py"), "high")
        self.assertEqual(gs.classify("tools/private.py"), "high")

    def test_gate_scripts_and_more_ci_surfaces_high(self) -> None:
        self.assertEqual(gs.classify("omp-plugin/scripts/gate_strictness.py"), "high")
        self.assertEqual(gs.classify("setup.py"), "high")
        self.assertEqual(gs.classify("bitbucket-pipelines.yml"), "high")
        self.assertEqual(gs.classify(".travis.yml"), "high")

    def test_credential_words_in_directory_segments(self) -> None:
        for path in ("private_key/data.json", "secrets/config.yaml", "tokens/dump.txt"):
            verdict = gs.route([{"path": path, "additions": 1, "deletions": 0}])
            self.assertTrue(verdict["refused"], path)

    def test_code_and_docs_about_credentials_are_not_refused(self) -> None:
        self.assertEqual(gs.classify("docs/password-policy.md"), "low")
        self.assertEqual(gs.classify("src/password_policy.py"), "high")
        self.assertEqual(gs.classify("tools/secret_scan.py"), "high")

    def test_credential_synonyms_refused(self) -> None:
        for path in ("creds.txt", "config/.dotenv", "keystore.json", "environment.txt"):
            verdict = gs.route([{"path": path, "additions": 1, "deletions": 0}])
            self.assertTrue(verdict["refused"], path)

    def test_malformed_rows_raise_value_error(self) -> None:
        with self.assertRaises(ValueError):
            gs.route([{"path": "a.py", "additions": "many"}])
        with self.assertRaises(ValueError):
            gs.route([{"additions": 1}])


if __name__ == "__main__":
    unittest.main()
