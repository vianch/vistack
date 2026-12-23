"""An option keeps its name and description when the state is shortened and when it is recorded."""

from __future__ import annotations

import json
import unittest

from laya.schema import DecisionContext
from laya.state import size_of, state_for_laya
from laya.tests.test_jev import SECRETS, JevCase, choosing, tool_fork


class ShortenedStateTests(JevCase):
    FILES = {
        "src/auth/session.ts": "holds the session expiry check",
        f"fetch --token {SECRETS[0]}": "downloads the page",
        f"fetch --token {SECRETS[1]}": "uploads the page",
    }
    SENT = {
        "src/auth/session.ts": "holds the session expiry check",
        "fetch --token [REDACTED]": "downloads the page",
        "fetch --token [REDACTED] (2)": "uploads the page",
    }

    def test_both_shortening_steps_keep_each_option_and_its_description(self):
        fork = {"decision_type": "file-selection", "task": {"request": "Fix the expiry bug. " * 90, "file_summaries": self.FILES}, "available_actions": list(self.FILES)}
        whole = DecisionContext.from_dict(fork)
        direct = DecisionContext("file-selection", task=fork["task"], available_actions=tuple(self.FILES))
        for context in (whole, direct):
            for limit, has_history, longest in ((12000, True, 1800), (1500, True, 420), (800, False, 220)):
                with self.subTest(limit=limit, direct=context is direct):
                    state = state_for_laya(context, max_chars=limit)
                    self.assertLessEqual(size_of(state), limit)
                    self.assertEqual("history" in state, has_history)
                    self.assertLessEqual(len(state["task"]["request"]), longest)
                    self.assertEqual(state["task"]["file_summaries"], self.SENT)
                    self.assertEqual(state["available_actions"], list(self.SENT))

    def test_the_choice_keys_match_the_shortened_state(self):
        fork = {**tool_fork(self.FILES), "constraints": {f"rule {index}": "Keep the public interface. " * 50 for index in range(14)}}
        self.ask(fork, {"answers": {}})
        body = self.bodies[0]
        self.assertLessEqual(max(len(rule) for rule in body["state"]["constraints"].values()), 420)
        self.assertEqual(body["state"]["task"]["tools"], self.SENT)
        self.assertEqual(body["questions"]["tool"]["criteria"], {**self.SENT, "none": "no listed tool fits the step"})
        self.assertEqual(body["state"]["available_actions"], list(self.SENT))

    def test_a_shortened_state_still_blanks_a_credential_outside_the_options(self):
        fork = {**tool_fork({"auth-token": "prints who is signed in", "read": "opens a file"}, "pad " * 450), "constraints": {"auth-token": SECRETS[0]}}
        for limit in (1500, 600):
            state = state_for_laya(DecisionContext.from_dict(fork), max_chars=limit)
            self.assertEqual(state["constraints"], {"auth-token": "[REDACTED]"})


class HistoryTests(JevCase):
    def test_a_row_keeps_the_descriptions_and_odds_the_decision_printed(self):
        path = self.cache / "history.jsonl"
        files = ShortenedStateTests.FILES
        keys = list(ShortenedStateTests.SENT)
        odds = {keys[0]: 0.95, keys[1]: 0.03, keys[2]: 0.02}
        decision = self.ask(tool_fork(files), choosing(keys[0], question="tool", probabilities=odds), history_path=str(path))
        row = json.loads(path.read_text())
        self.assertEqual(row["context"]["task"]["tools"], ShortenedStateTests.SENT)
        self.assertEqual((row["decision"]["probabilities"], decision.to_dict()["probabilities"]), (odds, odds))
        self.assertNotIn(SECRETS[0], path.read_text())


if __name__ == "__main__":
    unittest.main()
