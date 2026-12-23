"""A value nobody meant to write, in a settings, cache, or history file, costs a tier or a number
and says why. It never ends a command with a traceback."""

from __future__ import annotations

import hashlib
import json
import time

from laya.outages import Outages
from laya.tests.support import HISTORY, SPLIT_FORK, ProjectCase


HUGE = "1" + "0" * 400
NUMBERS = (HUGE, "-" + HUGE, "Infinity", "-Infinity", "NaN", "1e300", '"soon"', "[]", "true")
MODEL = {"ollama_model": "clef-flash"}


def strict(text):
    def refuse(name):
        raise AssertionError(f"{name} is not JSON")

    return json.loads(text, parse_constant=refuse)


class HostileCase(ProjectCase):
    def answers(self, *argv, env=None, stdin=""):
        result = self.run_cli(*argv, env=env, stdin=stdin)
        self.assertEqual(result.returncode, 0, result.stderr[-800:])
        self.assertNotIn("Traceback", result.stderr)
        return strict(result.stdout)

    def every_command(self, env=None):
        """What a fork, the server, and the switch's own commands print for the settings as they are."""

        request = json.dumps({"id": "r", "decision_type": "tier-selection", "context": SPLIT_FORK})
        fork = self.answers("decision", "tier-selection", stdin=json.dumps(SPLIT_FORK), env=env)
        served = self.answers("serve", stdin=request + "\n", env=env)
        self.assertTrue(served["ok"], served)
        self.assertEqual((fork["fork"], served["decision"]["fork"]), ("split", "split"))
        status = self.answers("decisions", "status", "--probe", env=env)
        self.answers("decisions", "on", env=env)
        return fork, status


class AddressTests(HostileCase):
    def test_an_address_no_request_can_use(self):
        for url in ("http://127.0.0.1:9/\x7f", "http://127.0.0.1:9/\x01", "http://127.0.0.1:99999", "http://127.0.0.1:9/é"):
            with self.subTest(ascii(url)):
                self.switch({**MODEL, "ollama_url": url})
                fork, status = self.every_command()
                self.assertIn("ollama:clef-flash unavailable: ", fork["fallback_reason"])
                self.assertFalse(status["ollama"]["probe"]["ok"])
                self.assertTrue(status["ollama"]["probe"]["reason"])

    def test_a_host_variable_no_request_can_use(self):
        for value in ("http://[bad", "127.0.0.1:abc", "\x7f"):
            with self.subTest(ascii(value)):
                self.switch(MODEL)
                self.every_command(env={"OLLAMA_HOST": value})

    def test_a_server_that_does_not_speak_http(self):
        import socket
        import threading

        listener = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(listener.close)

        def garbage():
            while True:
                try:
                    connection, _ = listener.accept()
                except OSError:
                    return
                with connection:
                    connection.sendall(b"\x00\x01 not http\r\n\r\n")

        threading.Thread(target=garbage, daemon=True).start()
        self.switch({**MODEL, "ollama_url": f"http://127.0.0.1:{listener.getsockname()[1]}"})
        fork, status = self.every_command()
        self.assertIn("ollama:clef-flash unavailable: ", fork["fallback_reason"])
        self.assertFalse(status["ollama"]["probe"]["ok"])


class TextTests(HostileCase):
    def test_a_model_name_no_stream_can_hold(self):
        self.switch({"ollama_model": "\ud800"})
        fork, status = self.every_command()
        self.assertIn("is not a supported Ollama decision model", fork["fallback_reason"])
        self.assertIn("is not a supported Ollama decision model", status["ollama"]["hint"])

    def test_a_request_no_stream_can_hold(self):
        broken = '{"id": "\\ud800", "decision_type": "tier-selection", "context": {"task": {"request": "Fix \\ud83d"}, "metadata": {"\\ud800": "\\ud800"}}}'
        self.assertEqual(self.answers("serve", stdin=broken + "\n")["id"], "\ud800")
        context = '{"task": {"acceptance_criteria": ["a"]}, "evidence": ["x\\ud83d"]}'
        self.assertEqual(self.answers("decision", "verification", stdin=context)["evidence_considered"], ["x\ud83d"])


class RecordTests(HostileCase):
    def jev(self, server):
        return {"TYPESAFE_API_KEY": "test-key", "TYPESAFE_BASE_URL": server.url, "VISTACK_LAYA_JEV": "1"}

    def test_a_number_no_clock_or_counter_holds_in_the_outage_record(self):
        server = self.stub()
        name, _ = Outages.key("jev", type("Backend", (), {"url": server.url}))
        for number in NUMBERS:
            for field in ("until", "at", "failures"):
                with self.subTest(number=number[:10], field=field):
                    record = {"until": "0", "at": str(time.time()), "failures": "1", field: number}
                    text = ", ".join(f'"{key}": {value}' for key, value in record.items())
                    (self.cache / "tier-outages.json").write_text(f'{{"{name}": {{{text}}}}}')
                    fork = self.answers("decision", "tier-selection", stdin=json.dumps(SPLIT_FORK), env=self.jev(server))
                    self.assertEqual(fork["backend"], "jev", fork["fallback_reason"])

    def test_the_same_numbers_in_the_jev_refusal_record(self):
        server = self.stub()
        for number in NUMBERS:
            with self.subTest(number[:10]):
                (self.cache / "jev-status.json").write_text(f'{{"refused_until": {number}, "status": 402, "at": {number}}}')
                fork = self.answers("decision", "tier-selection", stdin=json.dumps(SPLIT_FORK), env=self.jev(server))
                self.assertEqual(fork["backend"], "jev", fork["fallback_reason"])
                self.assertIsNone(self.answers("decisions", "status", env=self.jev(server))["jev"]["refused"])

    def test_the_same_numbers_in_the_cloudflare_ledger(self):
        account = hashlib.sha256(b"test-account").hexdigest()[:12]
        day = time.strftime("%Y-%m-%d", time.gmtime())
        for number in NUMBERS:
            for field in ("refused_until", "exhausted_until", "neurons", "calls"):
                with self.subTest(number=number[:10], field=field):
                    (self.cache / "cloudflare-status.json").write_text(f'{{"{account}": {{"day": "{day}", "{field}": {number}}}}}')
                    budget = self.answers("decisions", "status", env={"CLOUDFLARE_ACCOUNT_ID": "test-account"})["cloudflare"]["budget"]
                    self.assertEqual((budget["exhausted"], budget["refused"]), (False, None))

    def test_the_same_numbers_in_the_history(self):
        good = '{"kind": "decision", "decision": {"decision_type": "grooming", "fork": "sharp", "confidence": 0.5}}'
        for number in (item for item in NUMBERS if item != "1e300"):
            with self.subTest(number[:10]):
                path = self.project / HISTORY
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"{good.replace('0.5', number)}\n{good}\n")
                self.assertEqual(self.answers("decisions", "status")["forks"]["sharp"], 2)
                bucket = self.answers("forks")["by_type"]["grooming"]
                self.assertEqual((bucket["forks"], bucket["mean_confidence"]), (2, 0.25))
                self.answers("feedback")

    def test_a_model_that_answers_with_a_number_no_float_holds(self):
        reply = '{"answers": {"tier": {"type": "choice", "choice": "mechanical", "confidence": %s}}}' % HUGE
        self.switch({**MODEL, "ollama_url": self.stub(reply.encode()).url})
        self.assertEqual(self.fork()["fork"], "split")
