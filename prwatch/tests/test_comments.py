from __future__ import annotations

import contextlib
from datetime import datetime, timedelta, timezone
import io
import json
import unittest

from prwatch import policy
from prwatch.cli import main
from prwatch.github import QueryError
from prwatch.policy import Check, classify

from .test_policy import snapshot
from .test_review_read import BOT, OWNER, REVIEWER, page, read


SEEN = datetime(2026, 1, 2, 10, 0, tzinfo=timezone.utc)
LATER = SEEN + timedelta(seconds=1)
EARLIER = SEEN - timedelta(seconds=1)
OWNER_USER = {"login": "owner", "__typename": "User"}
SECRET = "do not repeat this text"


def stamp(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def connection(*nodes, more=False):
    return {"pageInfo": {"hasPreviousPage": more}, "nodes": list(nodes)}


def comment(author=REVIEWER, at=LATER, **overrides):
    return {"author": author, "createdAt": stamp(at), "url": "https://pr/c1", **overrides}


def review(author=REVIEWER, at=LATER, body=SECRET, state="COMMENTED", **overrides):
    return {
        "author": author, "submittedAt": stamp(at), "url": "https://pr/r1", "state": state, "body": body, **overrides,
    }


def replied_thread(author=REVIEWER, at=LATER, state="SUBMITTED", resolved=True, **overrides):
    last = {
        "state": state,
        "createdAt": stamp(at),
        "url": "https://pr/t1",
        "author": author,
        "pullRequestReview": {"submittedAt": stamp(at)},
        **overrides,
    }
    return {
        "isResolved": resolved,
        "comments": {"nodes": [{"path": "b.ts", "line": 7, "author": BOT}]},
        "latest": {"nodes": [last]},
    }


class CommentVerdictTests(unittest.TestCase):
    def classify_comment(self, commenter="reviewer", at=LATER, by_bot=False, seen=SEEN, **overrides):
        item = policy.Comment(commenter, "https://pr/c1", at, by_bot=by_bot)
        return classify(snapshot(**{"author": "owner", "comments": (item,), **overrides}), comments_seen=seen)

    def test_a_persons_comment_in_or_after_the_marks_second_blocks(self):
        for at in (SEEN, LATER):
            with self.subTest(at=at):
                verdict = self.classify_comment(at=at)
                self.assertEqual(
                    (verdict.kind, verdict.exit_code, verdict.reason), ("blocked", 3, "comments to answer")
                )
                self.assertEqual(verdict.details, ("reviewer https://pr/c1",))

    def test_a_comment_before_the_mark_was_handled(self):
        verdict = self.classify_comment(at=EARLIER)
        self.assertEqual((verdict.kind, verdict.details), ("merge-ready", ()))

    def test_the_pr_author_is_skipped(self):
        for by_bot in (False, True):
            for seen in (SEEN, None):
                with self.subTest(by_bot=by_bot, seen=seen):
                    verdict = self.classify_comment("owner", by_bot=by_bot, seen=seen)
                    self.assertEqual((verdict.kind, verdict.details), ("merge-ready", ()))

    def test_a_bot_comment_after_the_mark_is_listed_and_never_blocks(self):
        note = ("bot comment: lint https://pr/c1",)
        for overrides, kind in (
            ({}, "merge-ready"),
            ({"is_draft": True}, "draft-clean"),
            ({"review_decision": "REVIEW_REQUIRED"}, "awaiting-approval"),
        ):
            with self.subTest(kind=kind):
                verdict = self.classify_comment("lint", by_bot=True, **overrides)
                self.assertEqual((verdict.kind, verdict.exit_code, verdict.details), (kind, 0, note))
        for at, seen, details in ((SEEN, SEEN, note), (EARLIER, SEEN, ()), (LATER, None, ())):
            with self.subTest(at=at, seen=seen):
                self.assertEqual(self.classify_comment("lint", at, by_bot=True, seen=seen).details, details)

    def test_every_blocked_verdict_on_an_open_pr_lists_open_threads_and_comments(self):
        open_thread = policy.Thread("b.ts", 7, "reviewer", last_author="reviewer")
        still_open = ("b.ts:7 reviewer", "reviewer https://pr/c1")
        for overrides, exit_code, reason, own_details in (
            ({"mergeable": "CONFLICTING"}, 2, "merge conflicts with the base branch", ()),
            ({"review_decision": "CHANGES_REQUESTED"}, 6, "changes requested", ()),
            ({"checks": (Check("unit", "fail"),)}, 4, "failing checks", ("unit",)),
        ):
            with self.subTest(reason):
                verdict = self.classify_comment(unresolved_threads=(open_thread,), **overrides)
                self.assertEqual((verdict.kind, verdict.exit_code, verdict.reason), ("blocked", exit_code, reason))
                self.assertEqual(verdict.details, (*own_details, *still_open))
                self.assertEqual(self.classify_comment(at=EARLIER, **overrides).details, own_details)

    def test_a_closed_or_merged_pr_lists_no_open_items(self):
        open_thread = policy.Thread("b.ts", 7, "reviewer", last_author="reviewer")
        for state in ("CLOSED", "MERGED"):
            with self.subTest(state=state):
                self.assertEqual(self.classify_comment(state=state, unresolved_threads=(open_thread,)).details, ())

    def test_an_unknown_commenter_is_a_person_even_when_the_pr_author_is_unknown(self):
        for pr_author in ("owner", None):
            with self.subTest(pr_author=pr_author):
                verdict = self.classify_comment(None, author=pr_author)
                self.assertEqual((verdict.exit_code, verdict.details), (3, ("unknown https://pr/c1",)))

    def test_without_a_seen_time_people_are_only_counted(self):
        verdict = self.classify_comment(seen=None)
        self.assertEqual((verdict.kind, verdict.details), ("merge-ready", ("comments not checked: 1 from people",)))

    def test_comments_rank_with_unresolved_threads(self):
        self.assertEqual(self.classify_comment(checks=(Check("unit", "fail"),)).exit_code, 4)
        self.assertEqual(self.classify_comment(checks=(Check("unit", "pending"),)).exit_code, 3)
        self.assertEqual(self.classify_comment(is_draft=True).exit_code, 3)

    def test_threads_and_comments_are_reported_together(self):
        open_thread = policy.Thread("b.ts", 7, "reviewer", last_author="reviewer")
        verdict = self.classify_comment(unresolved_threads=(open_thread,))
        self.assertEqual(verdict.reason, "unresolved review threads and comments to answer")
        self.assertEqual(verdict.details, ("b.ts:7 reviewer", "reviewer https://pr/c1"))

    def test_an_answered_thread_is_still_reported_beside_comments(self):
        answered = policy.Thread("b.ts", 7, "reviewer", last_author="owner")
        verdict = self.classify_comment(unresolved_threads=(answered,))
        self.assertEqual(verdict.details, ("reviewer https://pr/c1", "awaiting reviewer: b.ts:7 reviewer"))

    def test_comments_left_unread_after_the_seen_time_block(self):
        for read_from, exit_code in ((LATER, 3), (SEEN, 3), (EARLIER, 0), (None, 0)):
            with self.subTest(read_from=read_from):
                verdict = classify(snapshot(comments_read_from=read_from), comments_seen=SEEN)
                self.assertEqual(verdict.exit_code, exit_code)
        verdict = classify(snapshot(comments_read_from=LATER), comments_seen=SEEN)
        self.assertEqual(verdict.details, ("comments before 2026-01-02T10:00:01+00:00 were not read",))


class CommentReadTests(unittest.TestCase):
    def read_comments(self, *comments, reviews=()):
        return read(page(comments=connection(*comments), reviews=connection(*reviews)))

    def test_conversation_comments_and_written_reviews_are_read(self):
        for state in ("COMMENTED", "APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            with self.subTest(state=state):
                facts = self.read_comments(comment(), comment(BOT), reviews=[review(None, state=state)])
                self.assertEqual(facts.comments, (
                    policy.Comment("reviewer", "https://pr/c1", LATER),
                    policy.Comment("lint", "https://pr/c1", LATER, by_bot=True),
                    policy.Comment(None, "https://pr/r1", LATER),
                ))

    def test_reviews_without_text_are_not_comments(self):
        for body in ("", " \n"):
            with self.subTest(body=body):
                facts = self.read_comments(reviews=[review(body=body, state="APPROVED"), review(body=body)])
                self.assertEqual(facts.comments, ())

    def test_pending_reviews_are_skipped(self):
        self.assertEqual(self.read_comments(reviews=[review(state="PENDING", submittedAt=None)]).comments, ())

    def test_review_text_never_leaves_the_reader(self):
        facts = self.read_comments(reviews=[review(OWNER_USER), review()])
        out = io.StringIO()
        main(["--pr", "12", "--comments-seen", f"12={stamp(SEEN)}"], read=lambda number: facts, out=out)
        self.assertIn("https://pr/r1", out.getvalue())
        self.assertNotIn(SECRET, repr(facts) + out.getvalue())

    def test_a_cut_list_records_the_oldest_time_read(self):
        old, new = comment(at=SEEN), comment(at=LATER)
        whole = page(comments=connection(new, old), reviews=connection())
        cut_comments = page(comments=connection(new, old, more=True), reviews=connection(review()))
        cut_both = page(comments=connection(old, more=True), reviews=connection(review(body=""), more=True))
        for pull, read_from in ((whole, None), (cut_comments, SEEN), (cut_both, LATER)):
            with self.subTest(read_from=read_from):
                self.assertEqual(read(pull).comments_read_from, read_from)

    def test_malformed_comments_are_a_query_error(self):
        no_page_info = {"nodes": []}
        for name, pull in (
            ("no comments field", page(comments=None)),
            ("comments not a list", page(comments={"pageInfo": {"hasPreviousPage": False}, "nodes": None})),
            ("comments as an empty object", page(comments={"pageInfo": {"hasPreviousPage": False}, "nodes": {}})),
            ("reviews as an empty object", page(reviews={"pageInfo": {"hasPreviousPage": False}, "nodes": {}})),
            ("comments with an unknown cut", page(comments=connection(comment(), more=None))),
            ("cut list with nothing read", page(comments=connection(more=True))),
            ("comments without page info", page(comments=no_page_info)),
            ("null comment", page(comments=connection(None))),
            ("comment without a time", page(comments=connection(comment(createdAt=None)))),
            ("comment with a bad time", page(comments=connection(comment(createdAt="yesterday")))),
            ("comment without a zone", page(comments=connection(comment(createdAt="2026-01-02T10:00:00")))),
            ("comment without a url", page(comments=connection(comment(url=None)))),
            ("comment author without a type", page(comments=connection(comment(OWNER)))),
            ("no reviews field", page(reviews=None)),
            ("reviews without page info", page(reviews=no_page_info)),
            ("review without a state", page(reviews=connection(review(state=None)))),
            ("review without a body", page(reviews=connection(review(body=None)))),
            ("submitted review without a time", page(reviews=connection(review(submittedAt=None)))),
        ):
            with self.subTest(name), self.assertRaises(QueryError):
                read(pull)


class ResolvedThreadTests(unittest.TestCase):
    def test_a_persons_last_word_counts_from_the_mark(self):
        for author, login in ((REVIEWER, "reviewer"), (None, "unknown")):
            for at, exit_code, details in (
                (EARLIER, 0, ()), (SEEN, 3, (f"{login} https://pr/t1",)), (LATER, 3, (f"{login} https://pr/t1",)),
            ):
                with self.subTest(login=login, at=at):
                    verdict = classify(read(page([replied_thread(author, at)])), comments_seen=SEEN)
                    self.assertEqual((verdict.exit_code, verdict.details), (exit_code, details))

    def test_a_reply_drafted_before_the_mark_counts_from_when_it_was_sent(self):
        for review, exit_code in (({"submittedAt": stamp(LATER)}, 3), ({"submittedAt": stamp(EARLIER)}, 0), (None, 0)):
            with self.subTest(review=review):
                thread = replied_thread(at=EARLIER, pullRequestReview=review)
                self.assertEqual(classify(read(page([thread])), comments_seen=SEEN).exit_code, exit_code)

    def test_without_a_mark_it_is_only_counted(self):
        verdict = classify(read(page([replied_thread()])))
        self.assertEqual((verdict.kind, verdict.details), ("merge-ready", ("comments not checked: 1 from people",)))

    def test_a_bot_the_pr_author_and_an_unsent_reply_are_ignored(self):
        for name, thread in (
            ("bot", replied_thread(BOT)),
            ("PR author", replied_thread(OWNER_USER)),
            ("pending", replied_thread(state="PENDING")),
        ):
            for seen in (SEEN, None):
                with self.subTest(name, seen=seen):
                    verdict = classify(read(page([thread])), comments_seen=seen)
                    self.assertEqual((verdict.kind, verdict.details), ("merge-ready", ()))

    def test_an_unresolved_thread_is_listed_once_as_a_thread(self):
        verdict = classify(read(page([replied_thread(resolved=False)])), comments_seen=SEEN)
        self.assertEqual((verdict.reason, verdict.details), ("unresolved review threads", ("b.ts:7 lint",)))

    def test_replies_on_every_page_are_kept_beside_other_comments(self):
        last = page([replied_thread(url="https://pr/t2")], comments=connection(comment()))
        facts = read(page([replied_thread()], cursor="next=="), last)
        self.assertEqual(
            classify(facts, comments_seen=SEEN).details,
            ("reviewer https://pr/c1", "reviewer https://pr/t1", "reviewer https://pr/t2"),
        )

    def test_a_malformed_last_comment_is_a_query_error(self):
        no_latest = replied_thread()
        del no_latest["latest"]
        for name, thread in (
            ("no last comment", no_latest),
            ("unknown state", replied_thread(state=None)),
            ("no time", replied_thread(createdAt=None)),
            ("no url", replied_thread(url=None)),
            ("submitted without a time", replied_thread(pullRequestReview={"submittedAt": None})),
            ("author without a type", replied_thread(OWNER)),
        ):
            with self.subTest(name), self.assertRaises(QueryError):
                read(page([thread]))


class CommentsSeenOptionTests(unittest.TestCase):
    def watch(self, *argv, numbers="12"):
        def read(number):
            comment = policy.Comment("reviewer", f"https://pr/{number}", LATER)
            return snapshot(number=number, author="owner", comments=(comment,))

        out = io.StringIO()
        code = main(["--pr", numbers, *argv], read=read, out=out)
        return code, json.loads(out.getvalue())["prs"]

    def test_the_mark_decides_what_is_new(self):
        self.assertEqual(self.watch()[0], 0)
        for mark, exit_code in (
            ("2026-01-02T10:00:00Z", 3),
            ("2026-01-02T10:00:00+00:00", 3),
            ("2026-01-02T10:00:01Z", 3),
            ("2026-01-02T10:00:01.900Z", 3),
            ("2026-01-02T10:00:02Z", 0),
        ):
            with self.subTest(mark=mark):
                self.assertEqual(self.watch("--comments-seen", f"12={mark}")[0], exit_code)

    def test_each_pr_keeps_its_own_mark(self):
        unchecked = ["comments not checked: 1 from people"]
        for marks, details in (
            ("12=2026-01-02T10:00:00Z,13=2026-01-02T10:00:02Z", [["reviewer https://pr/12"], []]),
            (" #13=2026-01-02T10:00:00Z , 12=2026-01-02T10:00:02Z", [[], ["reviewer https://pr/13"]]),
            ("13=2026-01-02T10:00:00Z", [unchecked, ["reviewer https://pr/13"]]),
        ):
            with self.subTest(marks=marks):
                code, prs = self.watch("--comments-seen", marks, numbers="12,13")
                self.assertEqual((code, [item["details"] for item in prs]), (3, details))

    def test_a_malformed_mark_is_a_usage_error(self):
        time = "2026-01-02T10:00:00Z"
        for marks in (
            "", time, f"={time}", f"abc={time}", "12=", "12=yesterday", "12=2026-01-02", "12=2026-01-02T10:00:00",
            "12=2026-01-02T10:00:00+02:00", f"14={time}", f"12={time},14={time}", f"12={time},12={time}",
            f"12={time},#12={time}", f"12={time},",
        ):
            with self.subTest(marks=marks), contextlib.redirect_stderr(io.StringIO()) as errors:
                with self.assertRaises(SystemExit) as raised:
                    self.watch("--comments-seen", marks, numbers="12,13")
                self.assertEqual(raised.exception.code, 64)
                self.assertIn("--comments-seen", errors.getvalue().splitlines()[-1])


if __name__ == "__main__":
    unittest.main()
