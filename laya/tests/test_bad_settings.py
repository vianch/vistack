"""Bad settings cost the model tiers, never the fork: it runs on policy and says why."""

from __future__ import annotations

import contextlib
import io
import json
import os
import unittest
from unittest.mock import patch

from laya.engine import DecisionEngine
from laya.tests.support import HISTORY, SPLIT_FORK, ProjectCase


ALL_TIERS = {"TYPESAFE_API_KEY": "test-key", "VISTACK_LAYA_JEV": "1", "VISTACK_LAYA_OLLAMA_MODEL": "clef-flash"}


class ForkTests(ProjectCase):
    def assert_policy_answers(self, reason, *argv, env=None):
        result = self.run_cli("decision", "tier-selection", *argv, stdin=json.dumps(SPLIT_FORK), env=env)
        self.assertEqual(result.returncode, 0, result.stderr[-1500:])
        decision = json.loads(result.stdout)
        self.assertEqual((decision["backend"], decision["fork"], decision["fallback_used"]), ("deterministic", "split", True))
        self.assertIn(reason, decision["fallback_reason"])
        self.assertIn(reason, result.stderr)
        self.assertNotIn("unavailable", decision["fallback_reason"])
        self.assertEqual(len(result.stderr.splitlines()), 1, result.stderr)

    def test_a_damaged_switch_file_never_turns_a_model_on(self):
        for text, reason in (
            ('{"enabled": true, "jev": tru', "is not valid JSON"),
            ("[1]", "must be a JSON object"),
            ("[" * 100_000, "is not valid JSON"),
            ('{"enabled": "no"}', "enabled must be boolean"),
            ('{"ollama_model": 5}', "ollama_model must be a string"),
            ('{"fallback": "kev"}', "fallback must be one of"),
            ('{"consult": "sometimes"}', "consult must be one of"),
        ):
            self.switch(text)
            for argv in ((), ("--jev",)):
                with self.subTest(text[:30], argv=argv):
                    self.assert_policy_answers(reason, *argv, env=ALL_TIERS)

    def test_an_unreadable_switch_file_is_a_damaged_one(self):
        (self.project / ".claude/vistack/decisions.json").mkdir(parents=True)
        self.assert_policy_answers("decisions.json", env=ALL_TIERS)

    def test_an_unknown_choice_in_the_environment_names_its_variable(self):
        for name in ("VISTACK_LAYA_FALLBACK", "VISTACK_LAYA_CONSULT"):
            with self.subTest(name):
                self.assert_policy_answers(f"{name}: ", env={**ALL_TIERS, name: "kev"})

    def test_status_shows_the_problem_and_the_off_switch_needs_no_repair(self):
        self.switch("{")
        report = self.status(env=ALL_TIERS)
        self.assertEqual((report["enabled"], report["ladder"]), (False, ["deterministic"]))
        self.assertIn("is not valid JSON", report["problem"])
        self.assertIn("is not valid JSON", report["hint"])
        off = {**ALL_TIERS, "VISTACK_LAYA_ENABLED": "0", "VISTACK_LAYA_CONSULT": "kev"}
        self.assertNotIn("problem", self.status(env=off))
        self.assertIsNone(self.fork(env=off)["fallback_reason"])

    def test_decisions_on_repairs_a_wrong_value_and_keeps_an_unreadable_file(self):
        self.switch({"fallback": "kev", "cloudflare": "yes", "ollama_keep_alive": "1h"})
        self.assertNotIn("problem", self.cli_json("decisions", "on"))
        target = self.project / ".claude/vistack/decisions.json"
        self.assertEqual(json.loads(target.read_text()), {"enabled": True, "ollama_keep_alive": "1h", "schema_version": 1})
        self.switch("{")
        result = self.run_cli("decisions", "on")
        self.assertEqual((result.returncode, len(result.stderr.splitlines())), (1, 1), result.stderr[-500:])
        self.assertIn("fix or delete it, then run `decisions on`", result.stderr)
        self.assertEqual(target.read_text(), "{")

    def test_a_mistyped_ollama_variable_turns_only_that_tier_off(self):
        for name in ("VISTACK_LAYA_OLLAMA_TIMEOUT_MS", "VISTACK_LAYA_OLLAMA_MIN_CONFIDENCE"):
            for value in ("fast", "-1"):
                with self.subTest(name, value=value):
                    result = self.fork(env={"VISTACK_LAYA_OLLAMA_MODEL": "clef-flash", name: value})
                    self.assertIn("ollama:clef-flash unavailable: ", result["fallback_reason"])
                    self.assertIn(name, result["fallback_reason"])
                    self.assertIn(name, self.status(env={"VISTACK_LAYA_OLLAMA_MODEL": "clef-flash", name: value})["ollama"]["hint"])
        self.assertEqual(self.status(env={"VISTACK_LAYA_OLLAMA_MIN_CONFIDENCE": "0.95"})["ollama"]["min_confidence"], 0.95)


class HistoryTests(ProjectCase):
    def test_an_unwritable_history_is_reported_beside_the_decision(self):
        blocker = self.project / "file"
        blocker.write_text("")
        for path in (blocker / "h.jsonl", self.project):
            with self.subTest(path.name):
                result = self.run_cli("decision", "tier-selection", "--history", str(path), stdin=json.dumps(SPLIT_FORK))
                self.assertEqual(result.returncode, 0, result.stderr[-1500:])
                self.assertIn(str(self.project), json.loads(result.stdout)["outputs"]["history_error"])
                self.assertIn("decision history", result.stderr)

    def test_text_that_cannot_be_encoded_does_not_lose_the_decision(self):
        with contextlib.redirect_stderr(io.StringIO()):
            decision = DecisionEngine(backend="deterministic", history_path=str(self.outside / "h.jsonl")).decide(
                {"decision_type": "tier-selection", "task": {"request": "Fix \ud800"}}
            )
        self.assertIn("surrogates", decision.outputs["history_error"])

    def test_a_server_warns_once_for_one_problem(self):
        requests = "".join(json.dumps({"id": f"r{index}", "decision_type": "tier-selection", "context": SPLIT_FORK}) + "\n" for index in range(3))
        result = self.run_cli("serve", "--history", str(self.project), stdin=requests)
        replies = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([reply["ok"] for reply in replies], [True] * 3)
        self.assertEqual(len(result.stderr.splitlines()), 1, result.stderr)

    def test_status_survives_a_history_it_cannot_read(self):
        (self.project / HISTORY).mkdir(parents=True)
        report = self.status()
        self.assertEqual(report["forks"]["forks"], 0)
        self.assertIn("decision-history.jsonl", report["forks"]["error"])


class LibraryTests(unittest.TestCase):
    def test_an_explicit_bad_argument_is_still_a_programming_error(self):
        for options in ({"fallback": "kev"}, {"consult": "sometimes"}, {"ollama_timeout_ms": 0}, {"ollama_min_confidence": 2.0}):
            with self.subTest(options), self.assertRaises(ValueError):
                DecisionEngine(**options)

    def test_a_good_argument_outranks_a_bad_variable(self):
        with patch.dict(os.environ, {"VISTACK_LAYA_FALLBACK": "kev"}):
            self.assertIsNone(DecisionEngine(fallback="none").decide({"decision_type": "tier-selection", **SPLIT_FORK}).fallback_reason)


if __name__ == "__main__":
    unittest.main()
