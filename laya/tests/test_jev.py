"""Jev as the only model: what it is sent, how its answer comes back, and what every failure leaves.
Nothing here reaches the network; the hosted call is replaced or pointed at a stub."""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from laya.engine import DecisionEngine
from laya.errors import InferenceTimeout
from laya.outages import OUTAGES_NAME, Outages
from laya.system_one import JEV_REFUSAL_COOLDOWN_S
from laya.tests.support import ProjectCase


FORK = {"decision_type": "tier-selection", "task": {"request": "Update the order summary panel"}}
KEY = {"TYPESAFE_API_KEY": "test-key"}
URL = "https://api.typesafe.ai/v1/systemone"
TOO_LONG = '{"error": "prompt 0 has 9000 tokens; expected 1–4096"}'.encode()
SECRETS = ("fake-value-one", "fake-value-two")


def tool_fork(tools, request="Fix the refresh bug"):
    return {"decision_type": "tool-selection", "task": {"request": request, "tools": tools}, "available_actions": list(tools)}


def choosing(choice, confidence=0.95, question="tier", **extra):
    return {"answers": {question: {"type": "choice", "choice": choice, "confidence": confidence, **extra}}}


class JevCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cache = Path(directory.name)
        cleared = ("TYPESAFE_KEY", "TYPESAFE_BASE_URL", "VISTACK_LAYA_JEV", "VISTACK_LAYA_JEV_MODEL", "VISTACK_LAYA_CLOUDFLARE", "VISTACK_LAYA_OLLAMA_MODEL", "VISTACK_LAYA_FALLBACK")
        environment = patch.dict(os.environ, {**dict.fromkeys(cleared, ""), **KEY, "VISTACK_LAYA_CACHE_DIR": str(self.cache)})
        environment.start()
        self.addCleanup(environment.stop)
        self.bodies = []

    def ask(self, context, reply, **options):
        """One decision from a new engine, as each CLI call makes one. ``reply`` is an answer, the
        bytes of one, an error, or a function of the request body."""

        def transport(request, timeout=None):
            self.assertEqual(request.full_url, URL)
            self.bodies.append(json.loads(request.data))
            found = reply(self.bodies[-1]) if callable(reply) else reply
            if isinstance(found, Exception):
                raise found
            return contextlib.closing(io.BytesIO(found if isinstance(found, bytes) else json.dumps(found).encode()))

        options.setdefault("outages", Outages(self.cache / OUTAGES_NAME))
        with patch("laya.system_one.urlopen", side_effect=transport):
            engine = DecisionEngine(backend="auto", jev=True, **options)
            self.assertEqual([name for name, _ in engine.ladder()], ["jev"])
            return engine.decide(context)


class RequestTests(JevCase):
    def test_a_request_without_secrets_is_sent_as_written(self):
        tools = {
            "token-guard": "checks the size of a staged file",
            "src/auth/session.ts": "refreshes the session",
            "read": "opens a file; the password field is documented there",
        }
        self.ask(tool_fork(tools), {"answers": {}})
        body = self.bodies[0]
        self.assertEqual(sorted(body), ["model", "questions", "state"])
        self.assertEqual(body["model"], "jev-latest")
        self.assertEqual(body["state"]["task"], {"request": "Fix the refresh bug", "tools": tools})
        self.assertEqual(body["state"]["available_actions"], list(tools))
        self.assertEqual(
            body["questions"],
            {
                "tool": {
                    "type": "choice",
                    "instructions": "Which tool should the step in `task.request` use?",
                    "criteria": {**tools, "none": "no listed tool fits the step"},
                }
            },
        )

    def test_a_file_question_keeps_its_path_and_summary(self):
        files = {"src/auth/session.ts": "refreshes the session", "src/secrets/token.ts": "reads the key ring"}
        self.ask({"decision_type": "file-selection", "task": {"request": "Fix the bug", "file_summaries": files}, "available_actions": list(files)}, {"answers": {}})
        body = self.bodies[0]
        self.assertEqual(body["state"]["task"]["file_summaries"], files)
        asked = " ".join(question["instructions"] for question in body["questions"].values())
        for path in files:
            self.assertIn(f'"{path}"', asked)

    def test_a_secret_leaves_in_no_part_of_the_body(self):
        tools = {f"fetch --token {SECRETS[0]}": f"sends password={SECRETS[1]}", "read": "opens a file"}
        self.ask({**tool_fork(tools, f"Use Cookie: a={SECRETS[0]}; b={SECRETS[1]}"), "current_state": {"auth": SECRETS[0]}}, {"answers": {}})
        text = json.dumps(self.bodies[0])
        for secret in SECRETS:
            self.assertNotIn(secret, text)
        self.assertEqual(
            self.bodies[0]["questions"]["tool"]["criteria"],
            {"fetch --token [REDACTED]": "sends password=[REDACTED]", "read": "opens a file", "none": "no listed tool fits the step"},
        )

    def test_a_credential_named_like_an_option_is_still_blanked_outside_the_options(self):
        self.ask({**tool_fork({"auth-token": "prints who is signed in", "read": "opens a file"}), "current_state": {"headers": {"auth-token": SECRETS[0]}}}, {"answers": {}})
        state = self.bodies[0]["state"]
        self.assertEqual((state["current_state"]["headers"]["auth-token"], state["task"]["tools"]["auth-token"]), ("[REDACTED]", "prints who is signed in"))


class AnswerTests(JevCase):
    def test_the_answer_names_the_original_option_also_when_two_redact_alike(self):
        options = [f"fetch --token {secret}" for secret in SECRETS]
        for index, option in enumerate(options):
            with self.subTest(index):

                def pick(body):
                    names = list(body["questions"]["tool"]["criteria"])
                    self.assertEqual(names[:2], ["fetch --token [REDACTED]", "fetch --token [REDACTED] (2)"])
                    return choosing(names[index], question="tool", probabilities={names[index]: 0.95, names[1 - index]: 0.05})

                decision = self.ask(tool_fork(dict(zip(options, ("downloads the page", "uploads the page")))), pick)
                self.assertEqual((decision.backend, decision.fork, decision.action), ("jev", "sharp", option))
                self.assertEqual(decision.probabilities, {option: 0.95, options[1 - index]: 0.05})

    def test_the_odds_of_an_option_named_like_a_credential_are_printed(self):
        odds = {"token-guard": 0.9, "read": 0.1}
        decision = self.ask(tool_fork({"token-guard": "checks sizes", "read": "opens a file"}), choosing("token-guard", question="tool", probabilities=odds))
        self.assertEqual(decision.to_dict()["probabilities"], odds)


class WordingTests(JevCase):
    def reason(self, reply, context=FORK):
        decision = self.ask(context, reply)
        self.assertEqual((decision.backend, decision.fork, decision.fallback_used), ("deterministic-fallback", "split", True))
        self.assertNotIn("unavailable or rejected", decision.fallback_reason)
        return decision.fallback_reason

    def test_an_answer_that_leaves_the_decision_to_the_main_session(self):
        self.assertEqual(self.reason(choosing("not-a-slice", 0.98)), "jev answered 'not-a-slice' to tier at 0.98, so the main session decides")

    def test_an_answer_below_its_limit(self):
        self.assertEqual(self.reason(choosing("complex", 0.42)), "jev answered below its limit: confidence 0.420 is below 0.650; agrees: complex")
        self.assertEqual(self.reason(choosing("not-a-slice", 0.3)), "jev answered below its limit: 'not-a-slice' to tier at 0.300 is below 0.650")

    def test_an_answer_a_gate_or_an_undecided_reading_sets_aside(self):
        tools = {"merge-pr": "merges the pull request", "read": "opens a file"}
        self.assertEqual(
            self.reason(choosing("merge-pr", question="tool"), tool_fork(tools)),
            "jev answered but was not used: an irreversible option stays with the main session",
        )
        done = {
            "decision_type": "verification",
            "task": {"acceptance_criteria": ["the total includes tax"]},
            "evidence": [{"kind": "test", "ref": "run", "output": "3 passed"}],
        }
        unsure = {"holds_1": {"type": "noul", "noul": 0.5}, "unjudgeable": {"type": "noul", "noul": 0.02}}
        self.assertRegex(self.reason({"answers": unsure}, done), r"^jev answered but was not used: the output of 'run' reads 0\.50 .* cannot tell$")

    def test_no_usable_answer(self):
        self.assertRegex(self.reason(URLError("refused")), r"^jev unavailable: .*refused")
        self.assertEqual(self.reason({"answers": {}}), "jev unavailable: invalid typed tier answer")
        self.assertRegex(self.reason(choosing("bogus")), r"^jev unavailable: answered 'bogus' to tier, which the question did not offer$")


class FailureTests(JevCase):
    def http(self, status, body=b'{"error": "no"}'):
        return HTTPError(URL, status, "failed", {}, io.BytesIO(body))

    def test_every_failure_leaves_the_policy_with_a_reason_that_names_jev(self):
        policy = DecisionEngine(backend="deterministic").decide(FORK)
        failures = {
            **{f"HTTP {status}": lambda status=status: self.http(status) for status in (400, 401, 402, 403, 404, 408, 413, 422, 429, 500, 503, 529)},
            "context too long": lambda: self.http(400, TOO_LONG),
            "timeout": lambda: TimeoutError("timed out"),
            "refused": lambda: URLError(ConnectionRefusedError("refused")),
            "reset": lambda: ConnectionResetError("reset"),
            "not JSON": lambda: b"<html>busy</html>",
            "not text": lambda: b"\xff\xfe",
            "deep JSON": lambda: b"[" * 200_000,
            "a list": lambda: [],
            "no answers": lambda: {"model": "jev"},
            "answers of the wrong type": lambda: {"answers": [1]},
            "an answer of the wrong type": lambda: {"answers": {"tier": 5}},
            "a huge confidence": lambda: b'{"answers": {"tier": {"choice": "complex", "confidence": 1' + b"0" * 400 + b"}}}",
        }
        for name, failure in failures.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as cache, patch.dict(os.environ, {"VISTACK_LAYA_CACHE_DIR": cache}):
                decision = self.ask(FORK, failure(), outages=Outages(Path(cache) / OUTAGES_NAME))
                self.assertEqual((decision.action, decision.confidence, decision.fork), (policy.action, policy.confidence, "split"))
                self.assertEqual((decision.backend, decision.fallback_used), ("deterministic-fallback", True))
                self.assertRegex(decision.fallback_reason, r"^jev (?:unavailable|answered)")

    def test_a_context_too_long_is_sent_once_more_and_shorter(self):
        long = {**FORK, "task": {"request": "Update the order summary panel. " * 400}}
        self.assertEqual(self.ask(long, lambda body: self.http(400, TOO_LONG) if len(self.bodies) == 1 else choosing("mechanical")).backend, "jev")
        first, second = (len(json.dumps(body["state"])) for body in self.bodies)
        self.assertLess(second, first / 2)
        self.assertRegex(self.ask(long, lambda body: self.http(400, TOO_LONG)).fallback_reason, r"^jev unavailable: .*9000 tokens")
        self.assertEqual(len(self.bodies), 4)

    def test_a_timeout_reads_the_same_whichever_timer_ends_it(self):
        for error in (TimeoutError("timed out"), URLError(TimeoutError("timed out")), InferenceTimeout("inference exceeded 700 ms")):
            with self.subTest(repr(error)), tempfile.TemporaryDirectory() as cache:
                record = Path(cache) / OUTAGES_NAME
                decision = self.ask(FORK, error, timeout_ms=700, outages=Outages(record))
                self.assertEqual(decision.fallback_reason, "jev unavailable: inference exceeded 700 ms")
                self.assertTrue(record.exists())

    def test_a_missing_key_is_named(self):
        with patch.dict(os.environ, {"TYPESAFE_API_KEY": ""}):
            decision = self.ask(FORK, AssertionError("nothing is sent without a key"))
        self.assertRegex(decision.fallback_reason, r"^jev unavailable: .*TYPESAFE_API_KEY")
        self.assertEqual(self.bodies, [])

    def test_a_rejected_request_does_not_hold_jev_in_the_next_process(self):
        for status in (400, 404, 422):
            for _ in range(3):
                self.assertIn(f"HTTP {status}", self.ask(FORK, self.http(status)).fallback_reason)
        self.assertEqual(self.ask(FORK, choosing("mechanical")).backend, "jev")
        self.assertEqual(len(self.bodies), 10)

    def test_an_outage_holds_jev_and_says_so(self):
        for _ in range(2):
            self.ask(FORK, self.http(503))
        held = self.ask(FORK, choosing("mechanical"))
        self.assertRegex(held.fallback_reason, r"^jev unavailable: skipped for \d+s after repeated failures; last: .*HTTP 503")
        self.assertEqual(len(self.bodies), 2)

    def test_a_recorded_opinion_waits_too(self):
        sharp = {"decision_type": "tier-selection", "task": {"request": "Add unit tests", "pattern": "lib/date.test.ts:3"}}
        self.assertEqual(self.ask(sharp, choosing("complex"), consult="always").outputs["model_opinion"]["backend"], "jev")
        for _ in range(2):
            self.ask(sharp, self.http(503), consult="always")
        opinion = self.ask(sharp, choosing("complex"), consult="always").outputs["model_opinion"]
        self.assertRegex(opinion["error"], r"^jev: skipped for ")
        self.assertEqual(len(self.bodies), 3)

    def test_a_refused_key_or_spent_credits_hold_jev_for_the_cooldown(self):
        status = self.cache / "jev-status.json"
        for code in (401, 402, 403):
            with self.subTest(code):
                status.unlink(missing_ok=True)
                self.bodies.clear()
                self.assertIn(f"HTTP {code}", self.ask(FORK, self.http(code)).fallback_reason)
                record = json.loads(status.read_text())
                self.assertEqual(record["status"], code)
                self.assertAlmostEqual(record["refused_until"], time.time() + JEV_REFUSAL_COOLDOWN_S, delta=30)
                self.assertRegex(self.ask(FORK, choosing("mechanical")).fallback_reason, r"^jev unavailable: jev refused recently \(auth or credits\); retry in \d+ min$")
                self.assertEqual(len(self.bodies), 1)

    def test_a_stale_or_damaged_status_file_holds_nothing(self):
        until = [time.time() - 5, time.time() + JEV_REFUSAL_COOLDOWN_S + 60, 1e300, "soon", True, None, [], {}]
        damaged = [json.dumps({"refused_until": value, "status": 402}) for value in until]
        damaged += ['{"refused_until": Infinity}', '{"refused_until": NaN}', '{"refused_until": 1' + "0" * 400 + "}", "", "{", "[]", "null", "\x00\x01"]
        for text in damaged:
            with self.subTest(text[:60]):
                (self.cache / "jev-status.json").write_text(text)
                self.assertEqual(self.ask(FORK, choosing("mechanical")).backend, "jev")


class ApprovalTests(ProjectCase):
    NOTICE = "jev unavailable: not approved for this project; run `decisions on --jev`"

    def test_a_split_fork_and_the_status_both_say_jev_needs_approval_once(self):
        self.switch({"enabled": True, "jev": True})
        server = self.stub(choosing("mechanical"))
        env = {**KEY, "TYPESAFE_BASE_URL": server.url}
        fork = self.fork(env=env)
        self.assertEqual((fork["backend"], fork["fork"], fork["fallback_used"], fork["fallback_reason"]), ("deterministic", "split", True, self.NOTICE))
        report = self.status(env=env)
        self.assertEqual((report["ladder"], report["jev"]["enabled"]), (["deterministic"], False))
        self.assertEqual(report["hint"], "ignoring jev, which only the project's switch file sets; to approve, run `decisions on --jev`")
        self.assertEqual(server.requests, [])
        self.assertEqual(self.run_cli("decisions", "on", "--jev", env=env).returncode, 0)
        self.assertEqual(self.fork(env=env)["backend"], "jev")

    def test_a_tier_the_users_environment_turns_on_needs_no_approval(self):
        server = self.stub(choosing("mechanical"))
        env = {**KEY, "TYPESAFE_BASE_URL": server.url, "VISTACK_LAYA_JEV": "1"}
        for switch in (None, {"enabled": True}, {"enabled": True, "jev": True}):
            with self.subTest(switch=switch):
                if switch:
                    self.switch(switch)
                fork, report = self.fork(env=env), self.status(env=env)
                self.assertEqual((fork["backend"], fork["fork"], fork["fallback_reason"]), ("jev", "sharp", None))
                self.assertEqual((report["ladder"], report["approval"]["ignored"], report.get("hint")), (["deterministic", "jev"], {}, None))
        self.assertFalse((self.cache / "decision-approvals.json").exists())

    def test_the_notice_is_for_a_fork_jev_would_have_answered(self):
        self.switch({"enabled": True, "jev": True})
        self.assertIsNone(self.fork("--no-jev", env=KEY)["fallback_reason"])
        self.assertIsNone(self.fork("--backend", "deterministic", env=KEY)["fallback_reason"])
        self.assertIsNone(self.fork("--disable-laya", env=KEY)["fallback_reason"])
        self.assertNotIn("approved", self.fork("--jev", env=KEY)["fallback_reason"])
        sharp = json.dumps({"task": {"request": "Add unit tests", "pattern": "lib/date.test.ts:3"}})
        result = self.run_cli("decision", "tier-selection", "--no-history", stdin=sharp, env=KEY)
        self.assertIsNone(json.loads(result.stdout)["fallback_reason"])


if __name__ == "__main__":
    unittest.main()
