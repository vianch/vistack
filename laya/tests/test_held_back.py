from __future__ import annotations

import unittest

from laya.engine import DecisionEngine


def route(request):
    return DecisionEngine(backend="deterministic").decide({"decision_type": "playbook-selection", "task": {"request": request}})


class ConditionTests(unittest.TestCase):
    def test_a_condition_on_shipping_is_split(self):
        for request in (
            "no need to mark my PR ready",
            "take my PR to merge unless legal objects",
            "take my PR to merge once legal signs off",
            "mark my PR ready only if Sam agrees",
            "mark my PR ready after the demo",
            "wait for the release, then take my PR to merge",
        ):
            result = route(request)
            self.assertEqual((result.action, result.fork), ("pr-stack", "split"), request)

    def test_an_unattended_ask_and_look_alike_words_stay_sharp(self):
        for request in (
            "take my PR to merge without checking in",
            "take my PR to merge when you can",
            "take my PR to merge this afternoon",
        ):
            result = route(request)
            self.assertEqual((result.action, result.fork), ("pr-stack", "sharp"), request)


if __name__ == "__main__":
    unittest.main()
