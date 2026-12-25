from __future__ import annotations

import json
import unittest

from prwatch import policy
from prwatch.github import QueryError, read_snapshot
from prwatch.policy import classify

from .test_policy import PR_VIEW, fake_gh


OWNER = {"login": "owner"}
REVIEWER = {"login": "reviewer", "__typename": "User"}
BOT = {"login": "lint", "__typename": "Bot"}
READY_VIEW = {**PR_VIEW, "isDraft": False, "reviewDecision": "APPROVED"}


def thread(opener, last, state="SUBMITTED"):
    return {
        "isResolved": False,
        "comments": {"nodes": [{"path": "b.ts", "line": 7, "author": opener}]},
        "latest": {"nodes": [{"state": state, "author": last}]},
    }


def approval(oid="abc123", **overrides):
    return {"state": "APPROVED", "author": {"login": "reviewer"}, "commit": {"oid": oid}, **overrides}


def page(threads=(), opinions=(), cursor=None, **overrides):
    return {
        "author": OWNER,
        "comments": {"pageInfo": {"hasPreviousPage": False}, "nodes": []},
        "reviews": {"pageInfo": {"hasPreviousPage": False}, "nodes": []},
        "latestOpinionatedReviews": {"pageInfo": {"hasNextPage": False}, "nodes": list(opinions)},
        "reviewThreads": {
            "pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor},
            "nodes": list(threads),
        },
        **overrides,
    }


def read(*pages, view=READY_VIEW):
    remaining = iter(pages)

    def run(args, ok):
        if args[0] == "pr":
            return json.dumps(view) if args[1] == "view" else "[]"
        return json.dumps({"data": {"repository": {"pullRequest": next(remaining)}}})

    return read_snapshot(12, "org/repo", run)


class ReviewReadTests(unittest.TestCase):
    def test_draft_state_reaches_the_verdict(self):
        for is_draft, kind in ((True, "draft-clean"), (False, "merge-ready")):
            with self.subTest(is_draft=is_draft):
                snapshot = read(page(), view={**READY_VIEW, "isDraft": is_draft})
                self.assertEqual(classify(snapshot).kind, kind)

    def test_a_missing_merge_state_is_never_merge_ready(self):
        for value in (None, "", "UNKNOWN"):
            with self.subTest(value=value):
                self.assertEqual(classify(read(page(), view={**READY_VIEW, "mergeStateStatus": value})).kind, "waiting")

    def test_answered_person_thread_does_not_block(self):
        verdict = classify(read(page([thread(REVIEWER, OWNER)])))
        self.assertEqual((verdict.kind, verdict.details), ("merge-ready", ("awaiting reviewer: b.ts:7 reviewer",)))

    def test_unanswered_bot_and_author_threads_block(self):
        author_opened = thread({"login": "owner", "__typename": "User"}, OWNER)
        for case in (thread(REVIEWER, {"login": "reviewer"}), thread(BOT, OWNER), author_opened):
            with self.subTest(case=case):
                self.assertEqual(classify(read(page([case]))).exit_code, 3)

    def test_only_a_submitted_reply_answers_a_thread(self):
        for state, kind, exit_code in (("SUBMITTED", "merge-ready", 0), ("PENDING", "blocked", 3)):
            with self.subTest(state=state):
                verdict = classify(read(page([thread(REVIEWER, OWNER, state)])))
                self.assertEqual((verdict.kind, verdict.exit_code), (kind, exit_code))

    def test_a_missing_or_unknown_reply_state_is_a_query_error(self):
        stateless = thread(REVIEWER, OWNER)
        del stateless["latest"]["nodes"][0]["state"]
        for case in (stateless, thread(REVIEWER, OWNER, None), thread(REVIEWER, OWNER, "DRAFT")):
            with self.subTest(latest=case["latest"]), self.assertRaises(QueryError):
                read(page([case]))

    def test_deleted_accounts_are_unknown_people(self):
        self.assertEqual(classify(read(page([thread(None, OWNER)]))).kind, "merge-ready")
        self.assertEqual(classify(read(page([thread(REVIEWER, None)], author=None))).exit_code, 3)

    def test_an_answered_thread_does_not_hide_a_blocking_one_on_a_later_page(self):
        first = page([thread(REVIEWER, OWNER)], cursor="next==")
        self.assertEqual(classify(read(first, page([thread(BOT, OWNER)]))).details, ("b.ts:7 lint",))

    def test_only_approvals_are_kept_with_their_commit(self):
        reviews = [approval(), approval("old"), approval(commit=None), approval(state="DISMISSED"),
                   approval(state="CHANGES_REQUESTED")]
        self.assertEqual(
            read(page(opinions=reviews)).approvals,
            tuple(policy.Approval("reviewer", sha) for sha in ("abc123", "old", None)),
        )

    def test_an_approval_on_an_older_head_is_reported(self):
        verdict = classify(read(page(opinions=[approval("old")])))
        self.assertEqual(verdict.kind, "merge-ready")
        self.assertEqual(verdict.details, ("approval by reviewer on old predates the head (abc123)",))

    def test_malformed_review_data_is_a_query_error(self):
        no_author = page()
        del no_author["author"]
        no_latest = thread(REVIEWER, OWNER)
        del no_latest["latest"]
        authorless = {**no_latest, "latest": {"nodes": [{"state": "SUBMITTED"}]}}
        more_reviews = {"pageInfo": {"hasNextPage": True}, "nodes": []}
        for name, broken in (
            ("no PR author field", no_author),
            ("PR author without a login", page(author={})),
            ("opener without a type", page([thread({"login": "lint"}, OWNER)])),
            ("no last comment field", page([no_latest])),
            ("last comment without an author field", page([authorless])),
            ("null comment", page([{**no_latest, "latest": {"nodes": [None]}}])),
            ("empty comment list", page([{**thread(REVIEWER, OWNER), "comments": {"nodes": []}}])),
            ("no reviews", page(latestOpinionatedReviews=None)),
            ("reviews left unread", page(latestOpinionatedReviews=more_reviews)),
            ("review without a state", page(opinions=[approval(state=None)])),
            ("approval commit without an oid", page(opinions=[approval(commit={})])),
        ):
            with self.subTest(name), self.assertRaises(QueryError):
                read(broken)

    def test_missing_draft_state_is_a_query_error(self):
        for value in (None, "false"):
            with self.subTest(value=value), self.assertRaises(QueryError):
                read(page(), view={**READY_VIEW, "isDraft": value})

    def test_query_asks_for_both_ends_of_a_thread_and_each_approval_commit(self):
        run = fake_gh({
            "pr view": json.dumps(READY_VIEW),
            "pr checks": "[]",
            "api graphql": json.dumps({"data": {"repository": {"pullRequest": page()}}}),
        })
        read_snapshot(12, "org/repo", run)
        query = " ".join(next(arg for arg in run.calls[2] if arg.startswith("query=")).split())
        for selection in (
            "comments(first: 1) { nodes { author { login __typename } path line } }",
            "latest: comments(last: 1) { nodes { "
            "state createdAt url author { login __typename } pullRequestReview { submittedAt } } }",
            "nodes { state author { login } commit { oid } }",
            "comments(last: 100) { pageInfo { hasPreviousPage } "
            "nodes { createdAt url author { login __typename } } }",
            "reviews(last: 100) { pageInfo { hasPreviousPage } "
            "nodes { submittedAt url state body author { login __typename } } }",
        ):
            self.assertIn(selection, query)
        self.assertEqual(query.lower().count("body"), 1)


if __name__ == "__main__":
    unittest.main()
