from __future__ import annotations

import io
from itertools import product
import json
import unittest

from prwatch import policy
from prwatch.cli import main
from prwatch.policy import Check, Verdict, classify, combine

from .test_policy import snapshot


KINDS_BY_RANK = (
    "blocked", "final-review-due", "waiting", "draft-clean", "awaiting-approval", "merge-ready", "merged",
)
SETS_THE_WATCH_STAYS_ON = ({"waiting"}, {"waiting", "awaiting-approval"}, {"awaiting-approval"})
DAY_S = 24 * 60 * 60


def verdict(kind, number=1):
    return Verdict(number, kind, kind, 4 if kind == "blocked" else 0)


class CombineTests(unittest.TestCase):
    def test_every_pair_folds_to_the_kind_that_needs_attention_first(self):
        for left, right in product(KINDS_BY_RANK, repeat=2):
            with self.subTest(left=left, right=right):
                first = min(left, right, key=KINDS_BY_RANK.index)
                expected = "merge-ready" if first == "merged" else first
                self.assertEqual(combine([verdict(left), verdict(right)]).kind, expected)

    def test_the_first_blocker_is_returned_whole(self):
        blockers = [verdict("merged"), verdict("blocked", 7), verdict("blocked", 8)]
        self.assertIs(combine(blockers), blockers[1])

    def test_the_reason_counts_each_kind(self):
        kinds = ("merged", "awaiting-approval", "draft-clean", "awaiting-approval", "merge-ready")
        self.assertEqual(
            combine([verdict(kind) for kind in kinds]).reason,
            "1 draft-clean, 2 awaiting-approval, 1 merge-ready, 1 merged",
        )


class WatchEndTests(unittest.TestCase):
    def test_every_pair_of_kinds_ends_the_watch_or_not(self):
        for left, right in product(KINDS_BY_RANK, repeat=2):
            with self.subTest(left=left, right=right):
                self.assertEqual(
                    policy.watch_ends([verdict(left), verdict(right)]),
                    {left, right} not in SETS_THE_WATCH_STAYS_ON,
                )


class FakeDayTests(unittest.TestCase):
    unapproved = snapshot(review_decision="REVIEW_REQUIRED")
    computing = snapshot(checks=(Check("unit", "pending"),))

    def watch(self, *numbers, facts, options=()):
        out, sleeps = io.StringIO(), []

        def read(number):
            self.assertLessEqual(sum(sleeps), DAY_S, "the watch never ended")
            return facts(number, sum(sleeps))

        code = main(
            ["--pr", ",".join(numbers), *options],
            read=read,
            sleep=sleeps.append,
            clock=lambda: sum(sleeps),
            out=out,
        )
        return code, [json.loads(line) for line in out.getvalue().splitlines()], sum(sleeps)

    def test_a_day_of_waiting_for_approval_is_one_quiet_watch(self):
        def facts(number, elapsed):
            return snapshot(number=number) if number == 12 and elapsed >= DAY_S else self.unapproved

        for numbers, kind in ((("12",), "merge-ready"), (("12", "13"), "awaiting-approval")):
            with self.subTest(numbers=numbers):
                code, events, elapsed = self.watch(*numbers, facts=facts)
                self.assertEqual((code, elapsed), (0, DAY_S))
                self.assertEqual([event["event"] for event in events], ["progress", "verdict"])
                self.assertEqual(events[-1]["overall"]["kind"], kind)

    def test_work_beside_an_unapproved_pr_ends_the_watch_at_once(self):
        for other, code, kind in (
            (snapshot(is_draft=True), 0, "draft-clean"),
            (snapshot(), 0, "awaiting-approval"),
            (snapshot(state="MERGED"), 0, "awaiting-approval"),
            (snapshot(checks=(Check("unit", "fail"),)), 4, "blocked"),
        ):
            with self.subTest(kind=kind, state=other.state):
                result = self.watch("12", "13", facts=lambda number, _: other if number == 13 else self.unapproved)
                self.assertEqual((result[0], result[1][-1]["overall"]["kind"], result[2]), (code, kind, 0))

    def test_the_watch_ends_when_one_pr_changes_whatever_the_other_is_doing(self):
        changes = (
            (snapshot(is_draft=True), "draft-clean", 0),
            (snapshot(), "merge-ready", 0),
            (snapshot(state="MERGED"), "merged", 0),
            (snapshot(checks=(Check("unit", "fail"),)), "blocked", 4),
        )
        for other in (self.computing, self.unapproved):
            for changed, kind, exit_code in changes:
                with self.subTest(other=classify(other).kind, changed=kind):
                    code, events, elapsed = self.watch(
                        "12", "13",
                        facts=lambda number, now: changed if number == 13 and now >= 60 else other,
                        options=("--timeout", "3600"),
                    )
                    self.assertEqual((code, elapsed), (exit_code, 60))
                    self.assertEqual([event["event"] for event in events], ["progress", "verdict"])
                    self.assertEqual(events[-1]["prs"][1]["kind"], kind)

    def test_the_watch_goes_on_when_checks_finish_into_an_approval_wait(self):
        code, events, elapsed = self.watch(
            "12", "13",
            facts=lambda number, now: self.unapproved if number == 13 and now >= 60 else self.computing,
            options=("--timeout", "600"),
        )
        self.assertEqual((code, elapsed, events[-1]["overall"]["kind"]), (5, 600, "timeout"))

    def test_an_approval_makes_an_unreported_final_review_due_and_ends_the_watch(self):
        def facts(number, now):
            return snapshot(checks=(Check("unit", "pass"), Check("approvals", "pass" if now >= 60 else "fail")))

        code, events, elapsed = self.watch(
            "12",
            facts=facts,
            options=("--approval-check", "approvals", "--final-review-check", "final review", "--timeout", "3600"),
        )
        self.assertEqual((code, elapsed, events[-1]["prs"][0]["kind"]), (0, 60, "final-review-due"))
        self.assertEqual(events[-1]["prs"][0]["details"], ["final-review check not found: final review"])


if __name__ == "__main__":
    unittest.main()
