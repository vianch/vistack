"""A model on this machine is reached directly, and one on another machine only when the user said so."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch
from urllib.request import Request

from laya.endpoints import default_ollama_url, is_loopback_url, open_url
from laya.tests.support import ProjectCase


MODEL = {"ollama_model": "clef-flash"}


class ProxyTests(ProjectCase):
    def test_a_loopback_model_is_never_called_through_a_proxy(self):
        proxy, server = self.stub(), self.stub()
        env = {name: proxy.url for name in ("http_proxy", "HTTP_PROXY", "all_proxy")}
        self.switch({**MODEL, "ollama_url": server.url})
        self.assertEqual(self.fork(env=env)["backend"], "ollama:clef-flash")
        self.assertTrue(self.status("--probe", env=env)["ollama"]["probe"]["ok"])
        self.assertEqual(proxy.requests, [])
        self.assertEqual(server.requests.count("POST /v1/systemone"), 2)

    def test_another_machine_is_still_reached_through_the_proxy(self):
        proxy = self.stub()
        with patch.dict(os.environ, {"http_proxy": proxy.url, "no_proxy": ""}):
            open_url(Request("http://model.example/api/version"), timeout=5).close()
        self.assertEqual(proxy.requests, ["GET http://model.example/api/version"])


class RemoteHostTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.server = self.stub()
        # The stub answers here too, but the rule cannot tell that this spelling is loopback.
        self.remote = self.server.url.replace("127.0.0.1", "127.1")

    def posts(self):
        return self.server.requests.count("POST /v1/systemone")

    def test_a_committed_model_name_does_not_send_state_to_a_remote_ollama_host(self):
        self.switch(MODEL)
        env = {"OLLAMA_HOST": self.remote}
        report = self.status("--probe", env=env)
        self.assertEqual((report["ladder"], report["approval"]), (["deterministic"], {"approved": {}, "ignored": MODEL}))
        self.assertIn("OLLAMA_HOST", report["hint"])
        self.assertIn(f"run `decisions on --ollama-url '{self.remote}'`", report["hint"])
        self.assertEqual(self.fork(env=env)["backend"], "deterministic")
        self.assertEqual(self.posts(), 0)

    def test_the_printed_command_approves_that_address_only(self):
        self.switch(MODEL)
        env = {"OLLAMA_HOST": self.remote}
        self.cli_json("decisions", "on", "--ollama-url", self.remote, env=env)
        self.assertEqual(self.fork(env=env)["backend"], "ollama:clef-flash")
        self.switch(MODEL)
        self.assertEqual(self.fork(env=env)["backend"], "ollama:clef-flash")
        self.assertEqual(self.status(env={"OLLAMA_HOST": "http://gpu.example:1"})["ladder"], ["deterministic"])

    def test_a_remote_url_variable_is_held_to_the_same_rule(self):
        self.switch(MODEL)
        self.assertEqual(self.status(env={"VISTACK_LAYA_OLLAMA_URL": self.remote})["ladder"], ["deterministic"])

    def test_a_model_the_user_named_outside_the_file_needs_no_approval(self):
        env = {"OLLAMA_HOST": self.remote}
        self.switch(MODEL)
        self.assertEqual(self.fork(env={**env, "VISTACK_LAYA_OLLAMA_MODEL": "clef-flash"})["backend"], "ollama:clef-flash")
        self.assertEqual(self.fork("--ollama-model", "clef-flash", env=env)["backend"], "ollama:clef-flash")

    def test_a_url_typed_for_one_command_needs_no_approval(self):
        self.switch(MODEL)
        env = {"OLLAMA_HOST": "http://gpu.example:1"}
        for url in (self.remote, self.server.url):
            with self.subTest(url):
                self.assertEqual(self.fork("--ollama-url", url, env=env)["backend"], "ollama:clef-flash")

    def test_the_url_in_the_file_is_the_one_to_approve(self):
        self.switch({**MODEL, "ollama_url": self.remote})
        hint = self.status(env={"OLLAMA_HOST": "http://gpu.example:1"})["hint"]
        self.assertIn(f"run `decisions on --ollama-url '{self.remote}'`", hint)

    def test_a_secret_in_the_host_variable_is_not_repeated(self):
        self.switch(MODEL)
        hint = self.status(env={"OLLAMA_HOST": "http://user:fake-value@127.1:1"})["hint"]
        self.assertIn("run `decisions on --ollama-url <the URL in OLLAMA_HOST>`", hint)
        self.assertNotIn("fake-value", hint)

    def test_a_loopback_host_needs_no_approval(self):
        port = self.server.url.rsplit(":", 1)[1]
        for host in (self.server.url, f"127.0.0.1:{port}", f"0.0.0.0:{port}", f"localhost:{port}"):
            with self.subTest(host):
                self.switch(MODEL)
                self.assertEqual(self.fork(env={"OLLAMA_HOST": host})["backend"], "ollama:clef-flash")


class AddressTests(unittest.TestCase):
    def test_every_bind_all_address_is_dialled_as_loopback(self):
        for value, expected in {
            "0.0.0.0": "http://127.0.0.1:11434",
            "[::]:11500": "http://[::1]:11500",
            ":11500": "http://127.0.0.1:11500",
        }.items():
            with self.subTest(value), patch.dict(os.environ, {"OLLAMA_HOST": value}):
                self.assertEqual(default_ollama_url(), expected)
                self.assertTrue(is_loopback_url(default_ollama_url()))

    def test_an_address_that_cannot_be_read_is_not_loopback_and_does_not_fail(self):
        with patch.dict(os.environ, {"OLLAMA_HOST": "http://[bad"}):
            self.assertFalse(is_loopback_url(default_ollama_url()))

    def test_look_alike_letters_and_digits_are_not_loopback(self):
        for url in ("http://localho\u017ft:11434", "http://127.\u0660.\u0660.\u0661:11434"):
            with self.subTest(ascii(url)):
                self.assertFalse(is_loopback_url(url))


if __name__ == "__main__":
    unittest.main()
