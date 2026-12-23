"""A dead tier costs one timeout per outage, not one per process."""

from __future__ import annotations

import json
import threading
import time
import unittest

from laya.engine import DecisionEngine
from laya.errors import LayaUnavailable
from laya.files import locked
from laya.outages import FORGET_AFTER_S, OUTAGES_NAME, Outages
from laya.tests.support import MECHANICAL, SPLIT_FORK, ProjectCase


FORK = {"decision_type": "tier-selection", **SPLIT_FORK}
JEV = ("--backend", "jev")


class TimeoutTests(ProjectCase):
    def test_a_zero_timeout_sets_no_limit_of_ours(self):
        server = self.stub(delay_s=0.3)
        env = {"TYPESAFE_API_KEY": "test-key", "TYPESAFE_BASE_URL": server.url}
        self.assertEqual(self.fork(*JEV, "--timeout-ms", "0", env=env)["backend"], "jev")
        self.assertIn("50 ms", self.fork(*JEV, "--timeout-ms", "50", env=env)["fallback_reason"])


class ProcessTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.server = self.stub(delay_s=30)
        self.jev = {"TYPESAFE_API_KEY": "test-key", "TYPESAFE_BASE_URL": self.server.url}

    def short_fork(self, *, env=None):
        return self.fork(*JEV, "--timeout-ms", "300", env=env or self.jev)

    def record(self):
        return json.loads((self.cache / OUTAGES_NAME).read_text())

    def test_the_third_process_does_not_wait_for_a_dead_tier(self):
        for _ in range(2):
            self.assertIn("300 ms", self.short_fork()["fallback_reason"])
        result = self.short_fork()
        self.assertEqual(len(self.server.requests), 2)
        self.assertRegex(result["fallback_reason"], r"^jev unavailable: skipped for \d+s after repeated failures; last: .*300 ms")
        self.assertNotIn(self.server.url, json.dumps(self.record()))

    def test_another_server_is_not_held_by_this_ones_outage(self):
        for _ in range(3):
            self.short_fork()
        other = self.stub()
        self.assertEqual(self.short_fork(env={**self.jev, "TYPESAFE_BASE_URL": other.url})["backend"], "jev")

    def test_a_record_that_makes_no_sense_holds_nothing(self):
        for _ in range(2):
            self.short_fork()
        key = next(iter(self.record()))
        for value in ({key: {"failures": 9, "until": time.time() + 10**9}}, {key: 5}, {key: {"until": "soon"}}, [], {key: {"until": float("nan")}}):
            with self.subTest(str(value)[:60]):
                (self.cache / OUTAGES_NAME).write_text(json.dumps(value))
                self.server.requests.clear()
                self.short_fork()
                self.assertEqual(len(self.server.requests), 1)

    def test_a_cache_that_cannot_be_written_only_loses_the_record(self):
        blocker = self.root / "blocker"
        blocker.write_text("")
        env = {**self.jev, "VISTACK_LAYA_CACHE_DIR": str(blocker)}
        for _ in range(3):
            self.assertIn("300 ms", self.short_fork(env=env)["fallback_reason"])


class KindTests(ProjectCase):
    """The record is shared by every project, so one project's bad request must not enter it."""

    def ask(self, server_url, times=3):
        env = {"TYPESAFE_API_KEY": "test-key", "TYPESAFE_BASE_URL": server_url}
        return [self.fork(*JEV, env=env)["fallback_reason"] for _ in range(times)]

    def test_a_refused_request_is_not_an_outage(self):
        for status in (400, 404, 413, 422):
            with self.subTest(status):
                server = self.stub({"error": "unknown model"}, status=status)
                reasons = self.ask(server.url)
                self.assertEqual(len(server.requests), 3)
                self.assertIn(f"HTTP {status}: unknown model", reasons[-1])
                self.assertFalse((self.cache / OUTAGES_NAME).exists())

    def test_an_unusable_reply_is_not_an_outage(self):
        for reply in (b"<html>", {"no": "answers"}, b"[" * 100_000):
            with self.subTest(str(reply)[:20]):
                server = self.stub(reply)
                self.ask(server.url)
                self.assertEqual(len(server.requests), 3)
                self.assertFalse((self.cache / OUTAGES_NAME).exists())

    def test_a_busy_or_broken_server_is_an_outage(self):
        for status in (429, 500, 503):
            with self.subTest(status):
                server = self.stub({"error": "busy"}, status=status)
                self.assertIn("skipped for", self.ask(server.url)[-1])
                self.assertEqual(len(server.requests), 2)

    def test_a_refused_connection_is_an_outage(self):
        self.assertIn("skipped for", self.ask("http://127.0.0.1:1")[-1])

    def test_a_recorded_opinion_waits_for_a_dead_tier_no_longer_than_a_fork(self):
        server = self.stub(delay_s=30)
        env = {"TYPESAFE_API_KEY": "test-key", "TYPESAFE_BASE_URL": server.url, "VISTACK_LAYA_JEV": "1", "VISTACK_LAYA_CONSULT": "always"}
        context = {"task": {"request": "rename the helper", "brief": "b"}}
        for _ in range(3):
            result = self.fork("--timeout-ms", "300", decision_type="dispatch-readiness", context=context, env=env)
            self.assertEqual(result["fork"], "sharp")
        self.assertEqual(len(server.requests), 2)
        self.assertIn("skipped for", result["outputs"]["model_opinion"]["error"])


class Backend:
    url = "http://127.0.0.1:1"

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    def predict(self, _state, _questions):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class RecordTests(ProjectCase):
    def engine(self, backend, **options):
        engine = DecisionEngine(backend="ollama", ollama_model="clef-flash", outages=Outages(self.cache / OUTAGES_NAME), **options)
        engine._backend = backend
        return engine

    def down(self, text="connection refused"):
        return LayaUnavailable(text)

    def test_only_consecutive_failures_count_and_a_success_clears_the_record(self):
        for outcome in (self.down(), MECHANICAL, self.down()):
            self.engine(Backend(outcome)).decide(FORK)
        self.assertEqual(self.engine(Backend(MECHANICAL)).decide(FORK).backend, "ollama:clef-flash")
        self.assertEqual(json.loads((self.cache / OUTAGES_NAME).read_text()), {})

    def test_the_skip_ends_after_the_cooldown_and_one_failure_renews_it(self):
        for _ in range(2):
            self.engine(Backend(self.down()), cooldown_s=1).decide(FORK)
        held = Backend()
        self.assertIn("skipped", self.engine(held, cooldown_s=1).decide(FORK).fallback_reason)
        self.assertEqual(held.calls, 0)
        time.sleep(1.1)
        self.engine(Backend(self.down()), cooldown_s=30).decide(FORK)
        self.assertIn("skipped", self.engine(Backend(), cooldown_s=30).decide(FORK).fallback_reason)

    def test_the_stored_reason_carries_no_secret(self):
        secret = "sk-" + "a1B2" * 8
        for _ in range(2):
            self.engine(Backend(self.down(f"bad key {secret}"))).decide(FORK)
        self.assertNotIn(secret, (self.cache / OUTAGES_NAME).read_text())

    def test_two_processes_that_fail_together_are_both_counted(self):
        outages = Outages(self.cache / OUTAGES_NAME)
        backend = Backend()
        name, _ = outages.key("jev", backend)
        thread = threading.Thread(target=outages.failed, args=("jev", backend, "down"), kwargs={"threshold": 2, "cooldown_s": 30})
        with locked(outages.path):
            thread.start()
            thread.join(0.3)
            outages.path.write_text(json.dumps({name: {"at": time.time(), "failures": 1, "reason": "down", "until": 0}}))
        thread.join()
        self.assertEqual(outages.failures("jev", backend), 2)

    def test_failures_far_apart_are_separate_outages(self):
        outages = Outages(self.cache / OUTAGES_NAME)
        backend = Backend()
        name, _ = outages.key("jev", backend)
        for age, counted in ((FORGET_AFTER_S - 60, 2), (FORGET_AFTER_S + 60, 1)):
            with self.subTest(age):
                outages.path.write_text(json.dumps({name: {"at": time.time() - age, "failures": 1, "until": 0}}))
                outages.failed("jev", backend, "down", threshold=2, cooldown_s=30)
                self.assertEqual(outages.failures("jev", backend), counted)

    def test_a_misconfigured_tier_is_not_an_outage(self):
        for _ in range(3):
            result = self.fork(*JEV)
        self.assertIn("TYPESAFE_API_KEY", result["fallback_reason"])
        self.assertFalse((self.cache / OUTAGES_NAME).exists())

    def test_a_library_engine_shares_nothing_unless_asked(self):
        engine = DecisionEngine(backend="ollama", ollama_model="clef-flash")
        engine._backend = Backend(self.down(), self.down())
        for _ in range(3):
            engine.decide(FORK)
        self.assertEqual(engine._backend.calls, 2)
        self.assertEqual(list(self.cache.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
