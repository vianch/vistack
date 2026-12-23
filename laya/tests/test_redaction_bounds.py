"""Redaction runs on text a repository or a command controls: it must finish, and miss no named shape."""

from __future__ import annotations

import unittest

from laya.redaction import scrub_secrets
from laya.tests.support import finishes


REDACTED = "[REDACTED]"
AWS_SECRET = "wJalrXUtnFEMI/K7MDENG/" + "bPxRfiCYEXAMPLEKEY"
SHA1 = "0123456789abcdef0123456789abcdef01234567"


class BoundedTimeTests(unittest.TestCase):
    def test_escaped_backslashes_after_a_key_finish(self):
        for tail in ("\\", '"x', "\\\nnext line", ""):
            with self.subTest(tail=tail), finishes():
                self.assertLess(len(scrub_secrets('Fix this: password=\\"' + "\\\\" * 2000 + tail)), 60)

    def test_an_escaped_value_cut_off_inside_an_escape_leaves_nothing(self):
        for text in ('password=\\"hunter2\\', '{\\"token\\": \\"hunter2\\\\\\', 'password=\\"hunter2\\\nnext line'):
            with self.subTest(text), finishes():
                self.assertNotIn("hunter2", scrub_secrets(text))

    def test_long_runs_that_only_resemble_a_url_finish(self):
        for unit in ("a+", "some-long-css-class-", "com.example.module."):
            text = unit * (400_000 // len(unit))
            with self.subTest(unit=unit), finishes():
                self.assertEqual(scrub_secrets(text), text)

    def test_a_long_run_of_key_words_finishes(self):
        for unit in ("token", "token-", "-auth"):
            text = unit * (200_000 // len(unit))
            with self.subTest(unit=unit), finishes():
                self.assertEqual(scrub_secrets(text), text)

    def test_long_runs_that_only_resemble_a_web_token_finish(self):
        for unit in ("eyJ-", "eyJaaaaaaaa-", "eyJaaaaaaaa.", "-eyJ", "eyJ"):
            text = unit * (400_000 // len(unit))
            with self.subTest(unit=unit), finishes():
                self.assertEqual(scrub_secrets(text) == text, unit != "eyJaaaaaaaa.")

    def test_a_web_token_is_redacted_whatever_comes_before_it(self):
        token = "eyJ" + "fakefake" + "." + "fakefake" + "." + "fake"
        for before in ("", "x-", "a.", "eyJ-", "eyJ-" * 50, "=", "session="):
            with self.subTest(before[:12]):
                self.assertNotIn("fakefake", scrub_secrets(f"sent {before}{token} on"))
        self.assertEqual(scrub_secrets(f"sent x-{token} on"), f"sent x-{REDACTED} on")

    def test_long_runs_that_only_resemble_a_header_or_a_flag_finish(self):
        for unit in ("--token ", "--token-", "--password\t", "cookie: a ", "cookie:", "authorization: ", "authorization: a\t", "db_pass", "pwd"):
            text = unit * (400_000 // len(unit))
            with self.subTest(unit=unit), finishes():
                scrub_secrets(text)
        for head in ("--token", "cookie:", "authorization:", "authorization: Custom"):
            with self.subTest(head=head), finishes():
                scrub_secrets(head + " " * 400_000)

    def test_many_counted_keys_finish(self):
        text = "password=1 errors " * 200_000
        with finishes():
            self.assertEqual(scrub_secrets(text), text)


class CredentialUrlTests(unittest.TestCase):
    def test_a_credential_url_is_redacted_whatever_comes_before_it(self):
        for scheme in ("postgres", "git+ssh", "a" * 60, "com.example." * 400 + "https", "x-" * 50 + "http", "_https"):
            with self.subTest(scheme=scheme[:20]):
                self.assertEqual(scrub_secrets(f"{scheme}://user:s3cr3t@db/x"), f"{scheme}://{REDACTED}@db/x")

    def test_a_password_without_a_user_name_is_redacted(self):
        self.assertEqual(scrub_secrets("redis://:s3cr3t@cache:6379/0"), f"redis://{REDACTED}@cache:6379/0")

    def test_a_url_without_a_credential_stays(self):
        for text in ("https://example.com:8080/a@b", "see http://localhost:3000 or mail me@example.com", "ssh://git@github.com/org/repo"):
            with self.subTest(text):
                self.assertEqual(scrub_secrets(text), text)


class ProviderShapeTests(unittest.TestCase):
    def test_each_provider_token_is_redacted(self):
        for name, secret in (
            ("google", "AIza" + "Sy_b-1" * 5 + "abcde"),
            ("npm", "npm_" + "a1B2" * 9),
            ("hugging face", "hf_" + "aB" * 17),
        ):
            with self.subTest(name):
                self.assertEqual(scrub_secrets(f"use {secret} now"), f"use {REDACTED} now")

    def test_a_slack_webhook_keeps_its_host_only(self):
        for kind in ("services", "workflows", "triggers"):
            url = f"https://hooks.slack.com/{kind}/"
            with self.subTest(kind):
                self.assertEqual(scrub_secrets(f"POST {url}T0AAA/B0BBB/" + "a1B2" * 6 + " 200"), f"POST {url}{REDACTED} 200")

    def test_an_aws_secret_beside_its_key_name_is_redacted(self):
        for head in (
            "aws configure set aws_secret_access_key ",
            "AWS Secret Access Key: ",
            "AWS Secret Access Key [None]: ",
            "AWS Secret Access Key [****************ABCD]: ",
            "Secret access key\n",
            "Secret key is ",
            "aws_secret_access_key | ",
            "aws_secret_access_key => ",
            "--secret-access-key ",
            "<SecretAccessKey>",
            "aws_secret_access_key=",
            '"SecretAccessKey": "',
        ):
            with self.subTest(head):
                scrubbed = scrub_secrets(head + AWS_SECRET)
                self.assertNotIn(AWS_SECRET[-8:], scrubbed)
                self.assertIn(REDACTED, scrubbed)

    def test_hashes_ids_and_prose_survive(self):
        for text in (
            f"commit {SHA1}",
            f"the secret key rotation landed in {SHA1}",
            "sha256:" + "0123456789abcdef" * 4,
            "request 3f2504e0-4f89-41d3-9a0c-0305e82c3301 failed",
            "npm_config_registry is set and npm_lifecycle_event is test",
            "call hf_hub_download from huggingface_hub",
            "AIza is the prefix Google uses",
            "docs at https://api.slack.com/messaging/webhooks",
            "the secret key is documented in the guide",
            f"checksum {AWS_SECRET[:20]} differs",
        ):
            with self.subTest(text):
                self.assertEqual(scrub_secrets(text), text)


if __name__ == "__main__":
    unittest.main()
