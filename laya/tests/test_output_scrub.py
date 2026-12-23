"""Command output leaves the machine for a model and a history file, so secrets in it are scrubbed first."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from laya.engine import DecisionEngine
from laya.questions import state_for_laya
from laya.redaction import OUTPUT_MAX_CHARS, redact, scrub_secrets, trim_output
from laya.schema import DecisionContext, Evidence

REDACTED = "[REDACTED]"
GITHUB_TOKEN = "ghp_" + "a1B2c3D4e5" * 4
AWS_KEY = "AKIAIOSFODNN7EXAMPLE"
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV"
PEM = "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEAxyz\nabcdefg\n-----END RSA PRIVATE KEY-----"
STRIPE_KEY = "sk_live_" + "4eC39HqLyjWDarjtT1zdp7dc"
OPENAI_KEY = "sk-" + "proj1234567890abcdefghij"
SLACK_KEY = "xoxb-123456789012-abcdefghijkl"


class SecretShapeTests(unittest.TestCase):
    def assertScrubbed(self, text, secret):
        scrubbed = scrub_secrets(text)
        self.assertNotIn(secret, scrubbed)
        self.assertIn(REDACTED, scrubbed)
        return scrubbed

    def test_a_sensitive_key_blanks_its_value_in_every_spelling(self):
        for text, secret in (
            ("password=hunter2", "hunter2"),
            ("DB_PASSWORD: hunter2", "hunter2"),
            ('{"api_key": "abc123def"}', "abc123def"),
            ("apiKey = abc123def", "abc123def"),
            ("x-api-key: abc123def", "abc123def"),
            ("client_secret='abc123def'", "abc123def"),
            ("GET /v1/items?token=abc123def&page=2", "abc123def"),
            ("auth: abc123def", "abc123def"),
            ("cookie=session-abc123", "session-abc123"),
            ("PRIVATE_KEY=abc123def", "abc123def"),
            ("secret=" + "0123456789abcdef" * 4, "0123456789abcdef"),
        ):
            with self.subTest(text):
                self.assertScrubbed(text, secret)

    def test_the_key_stays_so_the_reader_sees_what_was_blanked(self):
        self.assertEqual(scrub_secrets("password=hunter2 ok"), f"password={REDACTED} ok")
        self.assertEqual(scrub_secrets("page=2&token=abc123def&x=1"), f"page=2&token={REDACTED}&x=1")

    def test_an_authorization_header_blanks_the_scheme_and_the_credential(self):
        for text, secret in (
            ("Authorization: Bearer abcdefghijklmnop1234", "abcdefghijklmnop1234"),
            ("authorization: Basic dXNlcjpwYXNz", "dXNlcjpwYXNz"),
            ("Authorization: Token abc123def", "abc123def"),
            ("curl -H 'Bearer abcdefghijklmnop1234'", "abcdefghijklmnop1234"),
            ("sent Basic dXNlcjpwYXNzd29yZDEyMw==", "dXNlcjpwYXNzd29yZDEyMw"),
        ):
            with self.subTest(text):
                scrubbed = self.assertScrubbed(text, secret)
                self.assertNotIn("Bearer abc", scrubbed)

    def test_provider_token_shapes(self):
        for name, secret in (
            ("aws", AWS_KEY),
            ("github", GITHUB_TOKEN),
            ("github-pat", "github_pat_" + "11ABCDEFG0abcdefghij_klmnop"),
            ("stripe-live", STRIPE_KEY),
            ("stripe-publishable", "pk_live_" + "4eC39HqLyjWDarjtT1zdp7dc"),
            ("openai", OPENAI_KEY),
            ("slack", SLACK_KEY),
            ("jwt", JWT),
        ):
            with self.subTest(name):
                scrubbed = self.assertScrubbed(f"in the log: {secret} was sent", secret)
                self.assertEqual(scrubbed, f"in the log: {REDACTED} was sent")

    def test_a_pem_private_key_block_goes_whole(self):
        scrubbed = scrub_secrets(f"before\n{PEM}\nafter")
        self.assertEqual(scrubbed, f"before\n{REDACTED}\nafter")

    def test_a_pem_block_cut_off_by_the_end_of_the_text_still_goes(self):
        scrubbed = scrub_secrets("start\n-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQEFAASC")
        self.assertEqual(scrubbed, f"start\n{REDACTED}")

    def test_url_credentials_go_and_the_host_stays(self):
        scrubbed = scrub_secrets("clone postgres://admin:s3cr3t@db.internal:5432/orders failed")
        self.assertEqual(scrubbed, f"clone postgres://{REDACTED}@db.internal:5432/orders failed")

    def test_scrubbing_twice_changes_nothing(self):
        once = scrub_secrets(f"password=hunter2 {AWS_KEY} Authorization: Bearer abcdefghijklmnop1234")
        self.assertEqual(scrub_secrets(once), once)


class OrdinaryOutputTests(unittest.TestCase):
    def test_ordinary_test_output_is_untouched(self):
        for text in (
            "AssertionError: expected 3 got 4",
            "E       AssertionError: assert 2 == 1",
            "tests/auth.test.ts:41: Error",
            "tests/test_auth.py::test_login FAILED",
            "FAIL src/auth/session.test.ts",
            "token-guard check passed",
            "author: Victor",
            "Authentication failed for user",
            "Basic Authentication is documented in the guide",
            "a bearer of bad news",
            "Error: expected token to be valid",
            "https://example.com/docs/auth?page=2",
            "http://localhost:8080/health",
            "git@github.com:org/repo.git",
            "task-2025-11-20-checkout-flow-redesign",
            "risk-assessment-for-the-checkout-flow-redesign",
            "Tests:       1 failed, 3 passed, 4 total",
        ):
            with self.subTest(text):
                self.assertEqual(scrub_secrets(text), text)

    def test_a_long_hex_string_with_no_sensitive_key_stays(self):
        for text in (
            "at Object.<anonymous> (src/cart.ts:12) commit 0123456789abcdef0123456789abcdef01234567",
            "sha256: " + "0123456789abcdef" * 4,
            "checksum=" + "0123456789abcdef" * 4,
        ):
            with self.subTest(text):
                self.assertEqual(scrub_secrets(text), text)

    def test_a_key_word_without_an_assignment_stays(self):
        self.assertEqual(scrub_secrets("test_password_is_hashed PASSED"), "test_password_is_hashed PASSED")
        self.assertEqual(scrub_secrets("password:\nnext line"), "password:\nnext line")


class HeaderAndFlagTests(unittest.TestCase):
    def assertScrubs(self, cases):
        for text, expected in cases:
            with self.subTest(text):
                scrubbed = scrub_secrets(text)
                self.assertEqual(scrubbed, expected)
                self.assertEqual(scrub_secrets(scrubbed), scrubbed, "a second pass changes nothing")

    def test_a_cookie_header_is_blanked_to_the_end_of_its_line(self):
        self.assertScrubs(
            (
                ("Cookie: sid=fake-one; theme=fake-two\n200 OK", f"Cookie: {REDACTED}\n200 OK"),
                ("< set-cookie: sid=fake-one; Path=/; HttpOnly", f"< set-cookie: {REDACTED}"),
                ("Set-Cookie: fake-one; Path=/", f"Set-Cookie: {REDACTED}"),
                ("curl -H 'Cookie: a=fake-one; b=fake-two' https://example.com", f"curl -H 'Cookie: {REDACTED}"),
                ('{"cookie": "a=fake-one; b=fake-two", "status": 500}', f'{{"cookie": "{REDACTED}", "status": 500}}'),
            )
        )

    def test_an_authorization_header_is_blanked_under_any_scheme(self):
        self.assertScrubs(
            (
                ("Authorization: ApiKey fake-one HTTP/1.1", f"Authorization: {REDACTED} HTTP/1.1"),
                ("Authorization: Custom fakeword", f"Authorization: {REDACTED}"),
                ("authorization: apikey fakeword", f"authorization: {REDACTED}"),
                ("Proxy-Authorization: NTLM fake-one==", f"Proxy-Authorization: {REDACTED}"),
                ('curl -H "Authorization: SSO-KEY fake:one" https://example.com', f'curl -H "Authorization: {REDACTED}" https://example.com'),
                ('Authorization: Digest username="fake", response="fake-one"\nnext', f"Authorization: {REDACTED}\nnext"),
                ("Authorization: AWS4-HMAC-SHA256 Credential=fake/s3, Signature=fake-one", f"Authorization: {REDACTED}"),
                (f"Authorization: Custom {GITHUB_TOKEN}", f"Authorization: {REDACTED}"),
            )
        )
        self.assertNotIn("Custom", scrub_secrets(f"Authorization: Custom {REDACTED}"))

    def test_a_flag_takes_its_value_after_a_space(self):
        self.assertScrubs(
            (
                ("mysql --password fake-one --host db", f"mysql --password {REDACTED} --host db"),
                ("deploy --token fakeword now", f"deploy --token {REDACTED} now"),
                ("login --auth-token 'fake one' ok", f"login --auth-token '{REDACTED}' ok"),
                ('login --client_secret "fake one"', f'login --client_secret "{REDACTED}"'),
                ("run --api-key  fake-one", f"run --api-key  {REDACTED}"),
                ("run --passphrase \\\n  fake-one", f"run --passphrase \\\n  {REDACTED}"),
                ("run --token is-fake-one", f"run --token {REDACTED}"),
                ("run --password $DB_PASS", f"run --password {REDACTED}"),
            )
        )

    def test_the_other_names_of_a_password_are_keys(self):
        self.assertScrubs(
            (
                ("passphrase: fake-one", f"passphrase: {REDACTED}"),
                ("SSH_PASSPHRASE=fake-one", f"SSH_PASSPHRASE={REDACTED}"),
                ("Server=db;Uid=sa;Pwd=fake-one;", f"Server=db;Uid=sa;Pwd={REDACTED};"),
                ("MYSQL_PWD=/fake-one", f"MYSQL_PWD={REDACTED}"),
                ("DB_PASS=fake-one", f"DB_PASS={REDACTED}"),
                ('"smtpPass": "fake-one"', f'"smtpPass": "{REDACTED}"'),
                ("APP_ADMIN_PASS: fake-one", f"APP_ADMIN_PASS: {REDACTED}"),
            )
        )
        fields = {"passphrase": "fake-one", "pwd": "fake-one", "DB_PASS": "fake-one", "dbPwd": "fake-one"}
        self.assertEqual(redact(fields), dict.fromkeys(fields, REDACTED))

    def test_prose_paths_and_counts_beside_these_names_stay(self):
        for text in (
            "Cookie: required field missing",
            "the cookie: see the guide",
            "authorization: required for admins",
            "authorization: handled server-side by the gateway",
            "authorization: see https://example.com/docs",
            "pass --token to the script",
            "use --token or --password.",
            "--password is required, and --token must be set",
            "drop --token instead.",
            "the --token flag",
            "gh auth login --with-token < file",
            "--password <value>",
            "--password --host db",
            "--max-tokens 100",
            "--token-file fake/path",
            "--no-password fake",
            "PWD=/Users/fake/project",
            "OLDPWD=/Users/fake",
            "pwd: ~/project",
            "pwd=$(pwd)",
            "pwd: command not found",
            "tests_pass=12",
            "first_pass: 0.93",
            "PASS: checkout",
            "bypass=true compass=north",
            "db_passed=3",
        ):
            with self.subTest(text):
                self.assertEqual(scrub_secrets(text), text)
        fields = {"pwd": "/Users/fake/project", "pass": 12, "tests_pass": True, "passed": 3}
        self.assertEqual(redact(fields), fields)
        self.assertEqual(redact({"pwd": "/fake --token fake-one"}), {"pwd": f"/fake --token {REDACTED}"})


class HealthCheckScrubTests(unittest.TestCase):
    def test_a_value_on_the_line_after_its_key_is_blanked(self):
        for text in ("password:\nhunter2-long-secret-value", "DB_PASSWORD=\n  hunter2-long-secret-value\nnext line"):
            with self.subTest(text):
                scrubbed = scrub_secrets(text)
                self.assertNotIn("hunter2", scrubbed)
                self.assertIn(REDACTED, scrubbed)

    def test_json_with_escaped_quotes_leaves_no_secret_and_no_tail(self):
        for text in (
            '{"token\\": \\"abcdef0123456789xyz\\"}',
            '{\\"token\\": \\"abcdef0123456789xyz\\"}',
            '{"token": "abc\\"def0123456789xyz"}',
            "{'token': 'abc\\'def0123456789xyz'}",
            '{\\"token\\": \\"abcdef0123456789xyz\nnext line',
            '{\\"token\\": \\"abc\\\\\\"def0123456789xyz\\"}',
        ):
            with self.subTest(text):
                scrubbed = scrub_secrets(text)
                self.assertNotIn("0123456789xyz", scrubbed)
                self.assertNotIn("abc", scrubbed)
                self.assertIn(REDACTED, scrubbed)
                self.assertEqual(scrub_secrets(scrubbed), scrubbed)

    def test_a_count_or_a_plain_phrase_after_a_key_stays(self):
        for text in (
            "tokens: 0 failures, 12 passed",
            "auth: 0 failed; 14 passed",
            "secret: 2 checks failed",
            "password: required field missing (3 fields)",
        ):
            with self.subTest(text):
                self.assertEqual(scrub_secrets(text), text)

    def test_a_secret_shaped_value_beside_a_phrase_still_goes(self):
        for text, secret in (("password: hunter2 was rejected", "hunter2"), ("token: 12345678 checks", "12345678")):
            with self.subTest(text):
                self.assertNotIn(secret, scrub_secrets(text))


class TrimmedOutputTests(unittest.TestCase):
    def test_the_scrub_runs_before_the_trim(self):
        text = "noise\n" * 600 + f"token={'z' * 40}\n" + "tail line\n" * 3
        output = trim_output(text)
        self.assertNotIn("zzzz", output)
        self.assertLessEqual(len(output), OUTPUT_MAX_CHARS)

    def test_a_secret_straddling_the_trim_boundary_leaves_no_fragment(self):
        secret = GITHUB_TOKEN
        tail = "y" * (OUTPUT_MAX_CHARS - 40 - len("...[earlier output trimmed]\n"))
        text = "head " + secret + " " + tail
        cut = len(text) - (OUTPUT_MAX_CHARS - len("...[earlier output trimmed]\n"))
        self.assertTrue(text.index(secret) < cut < text.index(secret) + len(secret), "the cut must fall inside the secret")
        output = trim_output(text)
        self.assertNotIn(secret[-12:], output)
        self.assertNotIn("a1B2c3D4e5", output)

    def test_a_pem_block_longer_than_the_limit_is_scrubbed_before_any_slice(self):
        body = "\n".join("MIIEowIBAAKCAQEA" + str(index) * 20 for index in range(200))
        text = f"-----BEGIN PRIVATE KEY-----\n{body}\n-----END PRIVATE KEY-----\n3 passed"
        self.assertEqual(trim_output(text), f"{REDACTED}\n3 passed")

    def test_every_parse_path_scrubs_through_evidence(self):
        item = Evidence.from_value({"kind": "command", "ref": "npm test", "output": f"password=hunter2\n{AWS_KEY}\n1 passed"})
        self.assertEqual(item.output, f"password={REDACTED}\n{REDACTED}\n1 passed")


class HistoryTests(unittest.TestCase):
    def test_credential_flags_stay_boolean_without_leaking_credential_fields(self):
        for missing in [False, True]:
            state = {"credentials_missing": missing, "credentials_expired": False, "credentials": "sensitive"}
            context = DecisionContext.from_dict({"decision_type": "runtime-progress", "current_state": state})
            self.assertIs(context.current_state["credentials_missing"], missing)
            self.assertIs(context.current_state["credentials_expired"], False)
            self.assertEqual(context.current_state["credentials"], REDACTED)
            result = DecisionEngine(backend="deterministic").decide(context)
            self.assertEqual(result.outputs.get("fence") == 4, missing)

    def test_structured_and_inline_secrets_are_removed_before_history_and_model_state(self):
        context = {
            "decision_type": "tier-selection",
            "task": {"request": "Inspect " + GITHUB_TOKEN, "apiKey": "planted", "Authorization": "planted"},
            "current_state": {"X-Api-Key": "planted", "passwd": "planted", "auth": "planted"},
            "evidence": [{"ref": "run", "summary": "token=planted"}],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history"
            engine = DecisionEngine(backend="deterministic", history_path=str(path))
            engine.decide(context)
            self.assertEqual(path.stat().st_mode & 0o077, 0)
            self.assertTrue(engine.history.record_override("one", "retry", "api_key=planted"))
            self.assertFalse(engine.history.record_override("one", "retry", "api_key=planted"))
            payload = state_for_laya(DecisionContext.from_dict(context))
            for text in [json.dumps(payload), path.read_text()]:
                self.assertNotIn("planted", text)
                self.assertNotIn(GITHUB_TOKEN, text)

    def test_history_rows_written_through_the_engine_carry_no_planted_secret(self):
        planted = (GITHUB_TOKEN, AWS_KEY, JWT, STRIPE_KEY, "hunter2", "s3cr3t", "MIIEowIBAAKCAQEAxyz")
        output = (
            f"Authorization: Bearer {JWT}\npassword=hunter2\n{GITHUB_TOKEN}\n{AWS_KEY}\n{STRIPE_KEY}\n"
            f"connect postgres://admin:s3cr3t@db:5432/x\n{PEM}\nE   AssertionError: assert 2 == 1\n1 failed in 0.2s"
        )
        context = {
            "decision_type": "verification",
            "task": {"request": "Verify the change", "acceptance_criteria": ["a refund writes one ledger row"]},
            "evidence": [{"kind": "command", "ref": "pytest -q", "criterion": "1", "output": output}],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "decisions.jsonl"
            DecisionEngine(backend="deterministic", history_path=str(path)).decide(context)
            rows = path.read_text(encoding="utf-8")
        self.assertTrue(rows.strip())
        for secret in planted:
            self.assertNotIn(secret, rows)
        stored = json.loads(rows.splitlines()[0])["context"]["evidence"][0]["output"]
        self.assertIn("AssertionError: assert 2 == 1", stored)
        self.assertIn(REDACTED, stored)


if __name__ == "__main__":
    unittest.main()
