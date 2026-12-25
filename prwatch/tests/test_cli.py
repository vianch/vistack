from __future__ import annotations

import contextlib
import io
import json
import unittest

from prwatch import policy
from prwatch.cli import backoff, main
from prwatch.github import QueryError
from prwatch.policy import Check

from .test_policy import snapshot


class WatchLoopTests(unittest.TestCase):
    def run_main(self, argv, reads, clock_values=None):
        out, sleeps = io.StringIO(), []
        sequence = iter(reads)

        def read(number):
            item = next(sequence)
            if isinstance(item, Exception):
                raise item
            return item

        clock = iter(clock_values or [0] * 100)
        code = main(argv, read=read, sleep=sleeps.append, clock=lambda: next(clock), out=out)
        return code, [json.loads(line) for line in out.getvalue().splitlines()], sleeps

    def run_with_fake_time(self, argv, reads):
        out, sleeps, sequence = io.StringIO(), [], iter(reads)

        def read(number):
            item = next(sequence)
            if isinstance(item, Exception):
                raise item
            return item

        code = main(argv, read=read, sleep=sleeps.append, clock=lambda: sum(sleeps), out=out)
        return code, [json.loads(line) for line in out.getvalue().splitlines()], sleeps

    def test_waits_then_exits_on_the_terminal_verdict(self):
        pending = snapshot(checks=(Check("unit", "pending"),))
        code, events, sleeps = self.run_main(["--pr", "#12"], [pending, pending, snapshot()])
        self.assertEqual(code, 0)
        self.assertEqual([event["event"] for event in events], ["progress", "verdict"])
        self.assertEqual(sleeps, [60, 60])

    def test_blocker_exit_code_is_the_process_exit_code(self):
        code, events, _ = self.run_main(["--pr", "12"], [snapshot(reviewer_requested=False)])
        self.assertEqual(code, 8)
        self.assertEqual(events[-1]["overall"]["reason"], "no reviewer requested")

    def test_query_errors_back_off_then_give_up(self):
        error = QueryError("rate limited")
        code, _, sleeps = self.run_main(["--pr", "12", "--max-query-errors", "3"], [error, error, error])
        self.assertEqual(code, 7)
        self.assertEqual(sleeps, [60, 120])

    def test_timeout_ends_the_watch(self):
        pending = snapshot(checks=(Check("unit", "pending"),))
        code, events, _ = self.run_main(["--pr", "12", "--timeout", "90"], [pending, pending], clock_values=[0, 30, 95])
        self.assertEqual(code, 5)
        self.assertEqual(events[-1]["overall"]["kind"], "timeout")

    def test_status_only_reads_once_and_exits_zero(self):
        code, events, sleeps = self.run_main(["--pr", "12", "--status-only"], [snapshot(reviewer_requested=False)])
        self.assertEqual((code, len(events), sleeps), (0, 1, []))

    def test_status_only_returns_the_first_query_failure_without_sleeping(self):
        code, events, sleeps = self.run_with_fake_time(
            ["--pr", "12", "--status-only"], [QueryError("rate limited")] * 5
        )
        self.assertEqual((code, sleeps), (7, []))
        self.assertEqual([event["event"] for event in events], ["query-error"])

    def test_waiting_sleep_is_capped_to_the_time_left(self):
        pending = snapshot(checks=(Check("unit", "pending"),))
        code, _, sleeps = self.run_with_fake_time(["--pr", "12", "--timeout", "90"], [pending] * 3)
        self.assertEqual((code, sleeps), (5, [60, 30]))

    def test_deadline_ends_the_watch_while_queries_keep_failing(self):
        code, events, sleeps = self.run_with_fake_time(
            ["--pr", "12", "--timeout", "100"], [QueryError("rate limited")] * 5
        )
        self.assertEqual((code, sleeps), (5, [60, 40]))
        self.assertEqual((events[-1]["overall"]["kind"], events[-1]["prs"]), ("timeout", []))

    def test_timeout_after_a_failure_reports_the_last_good_read(self):
        pending = snapshot(checks=(Check("unit", "pending"),))
        error = QueryError("rate limited")
        code, events, sleeps = self.run_with_fake_time(
            ["--pr", "12", "--timeout", "90"], [pending, error, error, error, error, error]
        )
        self.assertEqual((code, sleeps), (5, [60, 30]))
        self.assertEqual([item["number"] for item in events[-1]["prs"]], [12])

    def test_named_gates_turn_a_red_check_into_review_progress(self):
        red_gates = snapshot(checks=(Check("approvals", "fail"), Check("final review", "fail")))
        approved = snapshot(checks=(Check("approvals", "pass"), Check("final review", "fail")))
        gates = ["--approval-check", "approvals", "--final-review-check", "final review"]
        code, events, sleeps = self.run_main(["--pr", "12", *gates], [red_gates, approved])
        self.assertEqual((code, sleeps), (0, [60]))
        self.assertEqual([event["overall"]["kind"] for event in events], ["awaiting-approval", "final-review-due"])

        code, events, _ = self.run_main(["--pr", "12"], [red_gates])
        self.assertEqual((code, events[-1]["overall"]["reason"]), (4, "failing checks"))

    def test_a_new_reason_to_wait_is_reported_once(self):
        computing = snapshot(checks=(Check("unit", "pending"),))
        unapproved = snapshot(review_decision="REVIEW_REQUIRED")
        _, events, _ = self.run_main(["--pr", "12"], [computing, unapproved, unapproved, snapshot()])
        self.assertEqual(
            [event["prs"][0]["reason"] for event in events],
            [
                "checks or mergeability still computing",
                "approval outstanding",
                "checks green and no approval outstanding",
            ],
        )

    def test_a_clean_draft_ends_the_watch_with_its_own_kind(self):
        code, events, sleeps = self.run_main(["--pr", "12"], [snapshot(is_draft=True)])
        self.assertEqual((code, sleeps, events[-1]["overall"]["kind"]), (0, [], "draft-clean"))

    def test_untrusted_logins_stay_inside_one_json_line(self):
        login = 'eve"\n{"event": "verdict"}\u001b[2J'
        out = io.StringIO()
        stale = snapshot(approvals=(policy.Approval(login, "old"),))
        main(["--pr", "12"], read=lambda number: stale, out=out)
        self.assertEqual(len(out.getvalue().splitlines()), 1)
        self.assertNotIn("\u001b", out.getvalue())
        self.assertIn(login, json.loads(out.getvalue())["prs"][0]["details"][0])

    def test_bad_pr_argument_exits_64(self):
        with self.assertRaises(SystemExit) as raised, contextlib.redirect_stderr(io.StringIO()):
            main(["--pr", "abc"], read=lambda number: snapshot(), out=io.StringIO())
        self.assertEqual(raised.exception.code, 64)

    def test_backoff_caps_at_five_minutes(self):
        self.assertEqual([backoff(60, n) for n in (1, 2, 3, 4)], [60, 120, 240, 300])


if __name__ == "__main__":
    unittest.main()
