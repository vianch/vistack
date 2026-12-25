from __future__ import annotations

import unittest

from prwatch import policy
from prwatch.policy import Check, classify

from .test_policy import snapshot


APPROVAL, FINAL = "approvals", "final review"


def gated(approval="pass", final="pass", unit="pass", **overrides):
    buckets = ((APPROVAL, approval), (FINAL, final), ("unit", unit))
    checks = tuple(Check(name, bucket) for name, bucket in buckets if bucket)
    gates = policy.Gates(approval=APPROVAL, final_review=FINAL)
    return classify(snapshot(**{"checks": checks, **overrides}), gates)


def outcome(verdict):
    return verdict.kind, verdict.exit_code


class GateCheckTests(unittest.TestCase):
    def test_red_gates_on_a_draft_are_not_failing_ci(self):
        self.assertEqual(outcome(gated("fail", "fail", is_draft=True)), ("draft-clean", 0))

    def test_red_approval_gate_on_a_ready_pr_waits_for_the_approval(self):
        verdict = gated("fail", "fail")
        self.assertEqual((outcome(verdict), verdict.reason), (("awaiting-approval", 0), "approval outstanding"))

    def test_red_final_review_gate_is_due_once_approvals_are_in(self):
        self.assertEqual(outcome(gated("pass", "fail")), ("final-review-due", 0))

    def test_pending_gates_read_like_red_ones(self):
        self.assertEqual(gated("pending", "pending", is_draft=True).kind, "draft-clean")
        self.assertEqual(gated("pending", "pass").reason, "approval outstanding")
        self.assertEqual(gated("pass", "pending").kind, "final-review-due")

    def test_cancelled_gates_are_not_failing_ci(self):
        self.assertEqual(gated("cancel", "pass").reason, "approval outstanding")
        self.assertEqual(gated("pass", "cancel").kind, "final-review-due")

    def test_skipped_gates_are_satisfied(self):
        self.assertEqual(gated("skipping", "skipping").kind, "merge-ready")

    def test_a_real_failure_beside_red_gates_is_the_only_one_listed(self):
        verdict = gated("fail", "fail", unit="fail")
        self.assertEqual((verdict.exit_code, verdict.details), (4, ("unit",)))

    def test_missing_gate_is_reported_and_holds_a_ready_pr(self):
        for missing, kind, detail in (
            ({"approval": None}, "waiting", "approval check not found: approvals"),
            ({"final": None}, "final-review-due", "final-review check not found: final review"),
        ):
            with self.subTest(detail):
                ready, draft = gated(**missing), gated(**missing, is_draft=True)
                self.assertEqual((ready.kind, draft.kind), (kind, "draft-clean"))
                self.assertIn(detail, ready.details)
                self.assertIn(detail, draft.details)

    def test_an_unreported_approval_check_waits_even_when_a_review_is_required(self):
        self.assertEqual(gated(None, review_decision="REVIEW_REQUIRED").kind, "waiting")

    def test_an_unreported_final_review_matters_only_after_the_approval(self):
        self.assertEqual(gated("fail", None).kind, "awaiting-approval")
        self.assertEqual(outcome(gated("pass", None)), ("final-review-due", 0))

    def test_every_check_sharing_the_gate_name_must_pass(self):
        checks = (Check(APPROVAL, "pass"), Check(APPROVAL, "fail"), Check(FINAL, "pass"))
        self.assertEqual(gated(checks=checks).reason, "approval outstanding")

    def test_a_passed_approval_gate_needs_no_requested_reviewer(self):
        self.assertEqual(outcome(gated(reviewer_requested=False)), ("merge-ready", 0))
        self.assertEqual(outcome(gated(final="fail", reviewer_requested=False)), ("final-review-due", 0))

    def test_an_unpassed_approval_gate_holds_and_mentions_the_missing_reviewer(self):
        for approval, kind, reason in (
            ("fail", "awaiting-approval", "approval outstanding"),
            ("pending", "awaiting-approval", "approval outstanding"),
            (None, "waiting", "approval check not reported"),
        ):
            with self.subTest(approval=approval):
                verdict = gated(approval, reviewer_requested=False)
                self.assertEqual((verdict.kind, verdict.reason), (kind, reason))
                self.assertIn("no reviewer requested yet", verdict.details)
                self.assertNotIn("no reviewer requested yet", gated(approval).details)

    def test_a_required_review_waits_even_when_the_approval_gate_passed(self):
        verdict = gated(review_decision="REVIEW_REQUIRED", reviewer_requested=False)
        self.assertEqual((verdict.kind, verdict.details), ("awaiting-approval", ("no reviewer requested yet",)))

    def test_without_an_approval_gate_a_missing_reviewer_blocks(self):
        for gates in (policy.Gates(), policy.Gates(final_review=FINAL)):
            for review_decision in ("APPROVED", "REVIEW_REQUIRED", None):
                with self.subTest(gates=gates, review_decision=review_decision):
                    facts = snapshot(reviewer_requested=False, review_decision=review_decision)
                    self.assertEqual(outcome(classify(facts, gates)), ("blocked", 8))

    def test_gate_names_match_exactly(self):
        checks = (Check("Approvals", "fail"), Check(FINAL, "pass"))
        self.assertEqual(gated(checks=checks).exit_code, 4)

    def test_without_named_gates_a_red_gate_still_fails(self):
        for is_draft in (True, False):
            with self.subTest(is_draft=is_draft):
                verdict = classify(snapshot(checks=(Check(APPROVAL, "fail"),), is_draft=is_draft))
                self.assertEqual(outcome(verdict), ("blocked", 4))


class LifecycleTests(unittest.TestCase):
    def test_clearing_each_problem_reveals_the_next_verdict_in_order(self):
        facts = {
            "state": "CLOSED", "mergeable": "CONFLICTING", "review_decision": "CHANGES_REQUESTED",
            "merge_state": "BEHIND",
            "unresolved_threads": (policy.Thread("a.ts", 3, "reviewer"),), "is_draft": True,
            "reviewer_requested": False, "approval": "fail", "final": "fail", "unit": "fail",
        }
        steps = (
            ({}, "blocked", 6, "closed without merge"),
            ({"state": "OPEN"}, "blocked", 2, "merge conflicts with the base branch"),
            ({"mergeable": "UNKNOWN"}, "blocked", 6, "changes requested"),
            ({"review_decision": "REVIEW_REQUIRED"}, "blocked", 4, "failing checks"),
            ({"unit": "pending"}, "blocked", 3, "unresolved review threads"),
            ({"unresolved_threads": ()}, "waiting", 0, "checks or mergeability still computing"),
            ({"unit": "pass"}, "waiting", 0, "checks or mergeability still computing"),
            ({"mergeable": "MERGEABLE"}, "draft-clean", 0, "clean draft"),
            ({"is_draft": False}, "awaiting-approval", 0, "approval outstanding"),
            ({"reviewer_requested": True}, "awaiting-approval", 0, "approval outstanding"),
            ({"review_decision": "APPROVED"}, "awaiting-approval", 0, "approval outstanding"),
            ({"approval": "pass"}, "blocked", 6, "the base branch must be merged in first"),
            ({"merge_state": "BLOCKED"}, "final-review-due", 0, "final review due"),
            ({"final": "pass"}, "blocked", 6, "the host blocks the merge"),
            ({"merge_state": "CLEAN"}, "merge-ready", 0, "checks green and no approval outstanding"),
            ({"state": "MERGED"}, "merged", 0, "merged by a person"),
        )
        for change, kind, exit_code, reason in steps:
            facts.update(change)
            with self.subTest(change=change):
                verdict = gated(**facts)
                self.assertEqual((verdict.kind, verdict.exit_code, verdict.reason), (kind, exit_code, reason))

    def test_required_review_is_awaited_without_a_named_gate(self):
        self.assertEqual(classify(snapshot(review_decision="REVIEW_REQUIRED")).kind, "awaiting-approval")

    def test_a_merge_the_host_holds_blocks_without_named_gates(self):
        for merge_state in ("BEHIND", "BLOCKED"):
            with self.subTest(merge_state=merge_state):
                self.assertEqual(outcome(classify(snapshot(merge_state=merge_state))), ("blocked", 6))
                self.assertEqual(classify(snapshot(merge_state=merge_state, is_draft=True)).kind, "draft-clean")

    def test_an_unknown_merge_state_holds_only_a_pr_with_nothing_else_outstanding(self):
        verdict = gated(merge_state="UNKNOWN")
        self.assertEqual((verdict.kind, verdict.reason), ("waiting", "checks or mergeability still computing"))
        for facts, kind in (
            ({"merge_state": "CLEAN"}, "merge-ready"),
            ({"approval": "fail"}, "awaiting-approval"),
            ({"review_decision": "REVIEW_REQUIRED"}, "awaiting-approval"),
            ({"final": "fail"}, "final-review-due"),
            ({"is_draft": True}, "draft-clean"),
            ({"state": "MERGED"}, "merged"),
        ):
            with self.subTest(facts=facts):
                self.assertEqual(gated(**{"merge_state": "UNKNOWN", **facts}).kind, kind)

    def test_a_stale_base_comes_before_an_unreported_final_review(self):
        self.assertEqual(outcome(gated("pass", None, merge_state="BEHIND")), ("blocked", 6))

    def test_a_blocked_merge_keeps_answered_threads_in_view(self):
        answered = policy.Thread("b.ts", 7, "reviewer", last_author="owner")
        verdict = classify(snapshot(merge_state="BLOCKED", author="owner", unresolved_threads=(answered,)))
        self.assertEqual((verdict.exit_code, verdict.details), (6, ("awaiting reviewer: b.ts:7 reviewer",)))

    def test_a_repository_that_requires_no_review_is_merge_ready(self):
        self.assertEqual(classify(snapshot(review_decision=None)).kind, "merge-ready")

    def test_draft_mentions_a_missing_reviewer_only_when_true(self):
        for requested, details in ((False, ("no reviewer requested yet",)), (True, ())):
            with self.subTest(requested=requested):
                verdict = classify(snapshot(is_draft=True, reviewer_requested=requested))
                self.assertEqual((verdict.kind, verdict.details), ("draft-clean", details))


class ThreadTests(unittest.TestCase):
    def classify_thread(self, opener, last_author, opened_by_bot=False, **overrides):
        thread = policy.Thread("b.ts", 7, opener, opened_by_bot=opened_by_bot, last_author=last_author)
        return classify(snapshot(**{"author": "owner", "unresolved_threads": (thread,), **overrides}))

    def test_a_persons_thread_the_author_answered_awaits_its_reviewer(self):
        verdict = self.classify_thread("reviewer", "owner")
        self.assertEqual(verdict.kind, "merge-ready")
        self.assertEqual(verdict.details, ("awaiting reviewer: b.ts:7 reviewer",))

    def test_every_other_thread_blocks(self):
        for name, opener, last_author, opened_by_bot in (
            ("unanswered", "reviewer", "reviewer", False),
            ("answered by someone else", "reviewer", "colleague", False),
            ("bot thread the author answered", "bot", "owner", True),
            ("opened by the author", "owner", "owner", False),
            ("last commenter unknown", "reviewer", None, False),
        ):
            with self.subTest(name):
                verdict = self.classify_thread(opener, last_author, opened_by_bot)
                self.assertEqual((verdict.exit_code, verdict.details), (3, (f"b.ts:7 {opener}",)))

    def test_an_unsent_reply_leaves_the_thread_blocking(self):
        unsent = policy.Thread("b.ts", 7, "reviewer", last_author="owner", last_comment_pending=True)
        verdict = classify(snapshot(author="owner", unresolved_threads=(unsent,)))
        self.assertEqual((verdict.exit_code, verdict.details), (3, ("b.ts:7 reviewer",)))

    def test_an_unknown_opener_counts_as_a_person(self):
        verdict = self.classify_thread(None, "owner")
        self.assertEqual(verdict.details, ("awaiting reviewer: b.ts:7 unknown",))

    def test_two_unknown_logins_never_match(self):
        self.assertEqual(self.classify_thread("reviewer", None, author=None).exit_code, 3)
        self.assertEqual(self.classify_thread("reviewer", None, author="unknown").exit_code, 3)

    def test_awaiting_threads_are_reported_on_every_verdict_not_about_threads(self):
        note = "awaiting reviewer: b.ts:7 reviewer"
        for overrides, kind in (
            ({"mergeable": "CONFLICTING"}, "blocked"),
            ({"checks": (Check("unit", "fail"),)}, "blocked"),
            ({"checks": (Check("unit", "pending"),)}, "waiting"),
            ({"is_draft": True}, "draft-clean"),
            ({"review_decision": "REVIEW_REQUIRED"}, "awaiting-approval"),
        ):
            with self.subTest(overrides=overrides):
                verdict = self.classify_thread("reviewer", "owner", **overrides)
                self.assertEqual(verdict.kind, kind)
                self.assertIn(note, verdict.details)

    def test_a_blocking_thread_is_listed_without_the_awaiting_ones(self):
        answered = policy.Thread("b.ts", 7, "reviewer", last_author="owner")
        open_thread = policy.Thread("c.ts", None, "reviewer", last_author="reviewer")
        verdict = classify(snapshot(author="owner", unresolved_threads=(answered, open_thread)))
        self.assertEqual((verdict.exit_code, verdict.details), (3, ("c.ts:- reviewer",)))


class ApprovalTests(unittest.TestCase):
    def test_only_an_approval_off_the_head_is_reported(self):
        head = "abc1234def"
        for sha, details in (
            (head, ()),
            ("0" * 10, ("approval by reviewer on 0000000 predates the head (abc1234)",)),
            (None, ("approval by reviewer on an unknown commit predates the head (abc1234)",)),
        ):
            with self.subTest(sha=sha):
                verdict = classify(snapshot(head_sha=head, approvals=(policy.Approval("reviewer", sha),)))
                self.assertEqual((verdict.kind, verdict.details), ("merge-ready", details))


if __name__ == "__main__":
    unittest.main()
