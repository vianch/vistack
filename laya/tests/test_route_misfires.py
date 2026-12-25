from __future__ import annotations

import unittest

from laya.draft import PolicyDraft
from laya.engine import DecisionEngine
from laya.gates import safe_model_draft
from laya.policy import evaluate
from laya.routing import _NOT_A_TICKET, _TICKET_REFERENCE, candidate_playbooks
from laya.schema import PLAYBOOKS, DecisionContext
from laya.tests.support import Answering, engine_with, finishes


RECORDED_UNATTENDED_ANALYSIS = (
    "unattended \n\nanalyze the current stack, search what can improved \nthen take a look if the following "
    "patterns are correct and make updates:\n\ndraft → test → inspect → correct → repeat\n\n"
    "check teh analysis skill where we interrogate verify and correct [Image #2]\n\n"
    "04. Supervisor: catch the failures\nOne supervising agent hands tasks to workers, checks every result, and "
    "sends failures back with a reason. Use it for long jobs where something will break, like building and "
    "testing a tool. Every agent's first step is to read all three. Analyse the following if it's secure"
)
RECORDED_IMPROVE_RUN_PASTE = (
    "unattended \n\nwe need to update our process to improve the performance of our agents and our skills see "
    "what went well and what went wrong \ndo not use github for creating PR, rising PR, commit, push, etc\n\n"
    "And extract the better for those skills and create a skill that is called `improve` where the principal "
    "obejctive is Find the mistakes agents keep repeating in this repo and make each one impossible. Try "
    "architecture first, then types, then a lint whose error names the fix, then a test, and write docs last. "
    "Prove each check fails on a real past mistake. Use for /improve \n\nonce this is completed we need revisit "
    "our decision layer strategy[Image #1] and evaluete or improve the questions on the loop\n\nIs this safe to "
    "run?\nis this done?\n\nclient = TypeSafeClient(model=\"jev-1.13.0\")"
)
RECORDED_IMPROVE_RUN = (
    "unattended. we need to update our process to improve the performance of our agents and our skills see what "
    "went well and what went wrong. do not use github for creating PR, rising PR, commit, push, etc however we "
    "need to read some repos to make improvements to the stack. read the retro SKILL, writing-for-agents SKILL and "
    "SKILL-MECHANICS, the correct SKILL, and create a skill called improve: Find the mistakes agents keep "
    "repeating in this repo and make each one impossible. Try architecture first, then types, then a lint whose "
    "error names the fix, then a test, and write docs last. Prove each check fails on a real past mistake. Use "
    "for /improve. Then revisit the decision layer strategy: which model to use, which files to read, is this "
    "safe to run, is this done, keep or drop. analyse, evaluate and improve the flow"
)
RECORDED_SKILL_WITH_PASTE = (
    "we need to create a skill and analyse if an agent with the following \"You are doing ONE high-value "
    "maintenance change, autonomously. Pick by RISK to the codebase's long-term integrity — the chance of a "
    "production incident — NOT by line count.\" also we need to identify which verbs or words trigger this, as "
    "refactor, change, update object update constant variable, etc. Also create a loop, or skill to do the "
    "following loop or cron job. Each night: 1. Boot the real app. 2. Send it random and malformed HTTP requests "
    "until it crashes. 3. Find the root cause of one new crash, then fix it. 4. Prove the fix and open one draft "
    "PR. Read every rule that applies, especially `testing-standards.md` and `error-codes.md`. Never fake a "
    "crash or a fix."
)


def route(request, **task):
    return DecisionEngine(backend="deterministic").decide({"decision_type": "playbook-selection", "task": {"request": request, **task}})


class UnattendedIsNoShortcutTests(unittest.TestCase):
    def test_recorded_unattended_requests_are_not_autopilot(self):
        for request in (RECORDED_UNATTENDED_ANALYSIS, RECORDED_IMPROVE_RUN_PASTE, RECORDED_IMPROVE_RUN):
            result = route(request)
            self.assertNotEqual(result.action, "autopilot-stack", request[:60])
            self.assertEqual(result.fork, "split", request[:60])
            self.assertEqual(result.outputs["route_source"], "signals", request[:60])

    def test_unattended_or_autopilot_as_a_noun_routes_by_its_signals(self):
        labelled = {
            "why did the unattended run fail last night": "investigation",
            "the autopilot docs are wrong, fix the typo": "bug-fix",
            "add an unattended flag to the cron script": "feature",
            "the autopilot-stack playbook skips step 3": "authoring-skill",
        }
        for request, expected in labelled.items():
            result = route(request)
            self.assertEqual((result.action, result.fork), (expected, "sharp"), request)

    def test_a_playbook_name_or_a_failure_on_autopilot_is_not_the_run_mode(self):
        for request in (
            "autopilot-stack docs are stale, fix them",
            "run the autopilot-stack tests",
            "handle the autopilot-full edge case",
            "fix autopilot mode detection",
            "why did it fail on autopilot this morning",
        ):
            self.assertNotEqual(route(request).action, "autopilot-stack", request)

    def test_an_image_placeholder_or_a_pr_number_is_not_a_ticket_reference(self):
        for request in ("unattended: look at [Image #2] and analyze the stack", "PR #12 is broken, run it unattended"):
            self.assertNotEqual(route(request).action, "autopilot-stack", request)

    def test_a_past_tense_why_asks_for_an_explanation(self):
        self.assertEqual(route("Why did the build fail on CI").action, "investigation")
        self.assertEqual(route("Why does the build fail on CI").action, "bug-fix")

    def test_unattended_with_a_groomed_unit_is_autopilot(self):
        for request, task in (
            ("Run #42 unattended", {}),
            ("Run PROJ-12 unattended", {}),
            ("run this unattended", {"acceptance_criteria": ["the export button downloads a CSV"]}),
        ):
            result = route(request, **task)
            self.assertEqual((result.action, result.fork, result.outputs["route_source"]), ("autopilot-stack", "sharp", "handoff"), request)

    def test_autopilot_named_as_the_run_mode_needs_no_ticket(self):
        for request in ("Run the queue autopilot and give me a dashboard page at the end", "autopilot it", "Put the auth refactor on autopilot"):
            result = route(request)
            self.assertEqual((result.action, result.fork), ("autopilot-stack", "sharp"), request)


class QuotedTextTests(unittest.TestCase):
    def test_quoted_backticked_and_fenced_words_do_not_route(self):
        for request in (
            'Add a "Report a bug" button to the help menu',
            "Add a `--fix` flag to the lint script",
            "Add this snippet to the README:\n```\nnpm run fix -- broken\n```",
        ):
            self.assertEqual(route(request).action, "feature", request)

    def test_a_pasted_prompt_does_not_make_a_skill_request_a_sharp_bug_fix(self):
        result = route(RECORDED_SKILL_WITH_PASTE)
        self.assertEqual(result.fork, "split")
        self.assertIn("authoring-skill", result.probabilities)


class MultiAskTests(unittest.TestCase):
    def test_three_kinds_of_work_leave_the_pick_to_the_fork_layer(self):
        result = route("Fix the broken login redirect, refactor the cart module, and investigate why exports are slow")
        self.assertEqual(result.fork, "split")
        self.assertIn("kinds of work", result.rationale)

    def test_state_and_handoff_routes_ignore_the_cap(self):
        many = "fix the broken login redirect, refactor the cart module, and investigate why exports are slow"
        self.assertEqual((route(f"I'm going to bed: {many}").action, route(f"I'm going to bed: {many}").fork), ("overnight", "sharp"))
        blocked = DecisionEngine(backend="deterministic").decide(
            {"decision_type": "playbook-selection", "task": {"request": many}, "current_state": {"phase": "blocked"}}
        )
        self.assertEqual((blocked.action, blocked.fork), ("blocker", "sharp"))


class ImproveAndAuthoringTests(unittest.TestCase):
    def test_improve_is_a_playbook_reached_by_phrases(self):
        self.assertIn("improve", PLAYBOOKS)
        for request in (
            "Find the mistakes agents keep repeating in this repo and make each one impossible",
            "/improve the coordinator keeps making the same mistake: it waives the 500-line limit every run",
            "Agents keep running git in this repo despite the rule; make it impossible to repeat",
        ):
            result = route(request)
            self.assertEqual((result.action, result.fork), ("improve", "sharp"), request)

    def test_a_bare_improve_or_a_correct_path_is_not_the_improve_route(self):
        self.assertEqual(route("Improve performance of the checkout page").action, "perf-issue")
        self.assertNotEqual(route("read pstack/skills/correct/SKILL.md").action, "improve")

    def test_creating_or_changing_a_skill_is_a_strong_authoring_signal(self):
        for request in ("Create a skill called improve", "Update the commit skill to run the linter first"):
            result = route(request)
            self.assertEqual((result.action, result.fork), ("authoring-skill", "sharp"), request)
            self.assertGreaterEqual(result.confidence, 0.85, request)


class OwnPullRequestShippingTests(unittest.TestCase):
    def test_carrying_your_own_pr_to_merge_is_pr_stack(self):
        for request in (
            "take my PR to merge",
            "can you get my pull request merge-ready",
            "address the review comments on my PR",
            "fix the review feedback on my PR and push",
            "my PR is green, flip it to ready for review",
            "get reviewers and approvals on my PR",
            "push my pull request through review",
        ):
            result = route(request)
            self.assertEqual((result.action, result.fork), ("pr-stack", "sharp"), request)

    def test_controlling_the_run_outranks_shipping_the_pr(self):
        for request, expected in (
            ("stop safely before you take my PR to merge", "pause-safely"),
            ("pause the run, then get my PR ready to merge", "pause-safely"),
            ("resume the run and take my PR to merge", "session-pickup"),
            ("why did the run fail to get my PR ready to merge", "investigation"),
        ):
            self.assertEqual(route(request).action, expected, request)

    def test_a_pr_that_only_modifies_the_subject_or_is_not_being_shipped_keeps_its_route(self):
        for request in (
            "get the PR list page to show merge status",
            "get this pull request webhook to handle merge events",
            "fix the reviewers dropdown on our PR form",
            "mark the PR ready state in the database",
            "review this PR from a teammate",
            "get me a summary of the review comments on my PR",
            "add a panel showing unresolved review comments on a PR",
            "babysit my PRs until they merge",
            "pause, don't take my PR to merge yet",
        ):
            self.assertNotEqual(route(request).action, "pr-stack", request)


class NamedPullRequestWithoutARouteTests(unittest.TestCase):
    def test_the_default_answer_is_split_and_offers_the_pull_request_routes(self):
        for request in (
            "have a look at my PR",
            "sort out the pull request",
            "PR 12 again",
            "this pull request needs attention",
        ):
            result = route(request)
            self.assertEqual((result.action, result.fork), ("intake", "split"), request)
            self.assertIn("names an existing pull request", result.rationale, request)
            context = DecisionContext.from_dict({"task": {"request": request}}, decision_type="playbook-selection")
            self.assertLessEqual({"intake", "pr-stack", "babysit", "qa-verification"}, set(candidate_playbooks(context)), request)

    def test_a_request_with_no_pull_request_stays_a_sharp_intake(self):
        for request in ("make the dashboard better", "we should have a PR checklist", 'rework the "my PR" heading'):
            result = route(request)
            self.assertEqual((result.action, result.fork), ("intake", "sharp"), request)

    def test_a_pr_link_does_not_hide_the_shipping_verb(self):
        link = "https://github.com/acme/shop/pull/1234"
        for request in (f"take my PR {link} to merge", f"get this PR {link} ready to merge", f"mark my PR {link} ready"):
            result = route(request)
            self.assertEqual((result.action, result.fork), ("pr-stack", "sharp"), request)
        self.assertNotEqual(route(f"have a look at my PR {link}").action, "pr-stack")

    def test_a_pull_request_link_reads_as_the_pull_request(self):
        link = "https://github.com/acme/shop/pull/1234"
        for request in (
            f"take my PR: {link} to merge",
            f"my PR {link} is green, flip it to ready",
            f"take {link} to merge",
            f"take <{link}/files> to merge",
        ):
            result = route(request)
            self.assertEqual((result.action, result.fork), ("pr-stack", "sharp"), request)
        for request in (f"review {link}", f"look at {link}"):
            result = route(request)
            self.assertEqual((result.action, result.fork), ("intake", "split"), request)
        held = route(f"don't take {link} to merge")
        self.assertEqual((held.action, held.fork), ("pr-stack", "split"))
        issue = route("take https://github.com/acme/shop/issues/12 to merge")
        self.assertEqual((issue.action, issue.fork), ("intake", "sharp"))


class HeldBackShippingTests(unittest.TestCase):
    def test_a_refusal_or_a_condition_anywhere_leaves_the_pr_to_the_main_session(self):
        for request in (
            "you shouldn't mark my PR ready yet",
            "we can't take this PR to merge until legal signs off",
            "hold off, wait before you mark my PR ready",
            "don't take my PR to merge yet",
            "don\u2019t take my PR to merge",
            "dont take my PR to merge",
            "do not take my PR to merge",
            "don't take my PR https://github.com/acme/shop/pull/1234 to merge",
            "don't mark my PR ready",
            "dont mark this PR ready for review",
            "do not address the review comments on my PR",
            "don't request reviewers on my PR",
            "never mark my PR ready",
            "don\u2019t push my PR through",
            "my PR is green, don't flip it to ready",
            "we cannot take this PR to merge",
            "mark my PR ready, but not the other one",
            "don't wait for me, mark my PR ready",
        ):
            result = route(request)
            self.assertEqual((result.action, result.fork), ("pr-stack", "split"), request)
            context = DecisionContext.from_dict({"task": {"request": request}}, decision_type="playbook-selection")
            self.assertIn("pr-stack", candidate_playbooks(context), request)

    def test_words_that_only_look_like_a_refusal_do_not_count(self):
        for request in (
            "address the review comments on my PR",
            "I want you to take my PR to merge",
            "take my PR to merge, the notes are in the ticket",
        ):
            result = route(request)
            self.assertEqual((result.action, result.fork), ("pr-stack", "sharp"), request)

    def test_the_rule_follows_the_winning_route_not_the_signal(self):
        result = route("don't open a PR yet")
        self.assertEqual((result.action, result.fork), ("pr-stack", "split"))
        for request, expected in (
            ("stop safely before you take my PR to merge", "pause-safely"),
            ("I'm going to bed, take my PR to merge and don't stop", "overnight"),
        ):
            result = route(request)
            self.assertEqual((result.action, result.fork), (expected, "sharp"), request)


class HeldBackModelDraftTests(unittest.TestCase):
    def decide(self, request):
        model = Answering({"playbook": {"type": "choice", "choice": "pr-stack", "confidence": 0.99}})
        context = {"decision_type": "playbook-selection", "task": {"request": request}}
        return engine_with(model, consult="always").decide(context), model

    def test_a_model_that_agrees_cannot_make_a_held_back_request_sharp(self):
        for request in ("don't mark my PR ready", "don't take my PR to merge yet"):
            result, model = self.decide(request)
            self.assertEqual((model.calls, result.fork, result.backend), (1, "split", "deterministic-fallback"), request)
            self.assertIn("refusal or a condition", result.fallback_reason, request)

    def test_a_model_cannot_pick_pr_stack_for_a_held_back_request(self):
        context = DecisionContext.from_dict({"task": {"request": "do not touch anything yet"}}, decision_type="playbook-selection")
        draft = PolicyDraft("pr-stack", 0.99, "", (), (), (), (), {}, {})
        self.assertIn("refusal or a condition", safe_model_draft(context, evaluate(context), draft, 0.65))

    def test_the_same_draft_passes_without_a_refusal(self):
        context = DecisionContext.from_dict({"task": {"request": "mark my PR ready"}}, decision_type="playbook-selection")
        draft = PolicyDraft("pr-stack", 0.99, "", (), (), (), (), {}, {})
        self.assertIsNone(safe_model_draft(context, evaluate(context), draft, 0.65))


class BoundedTimeTests(unittest.TestCase):
    def test_a_long_gap_after_a_ticket_word_finishes(self):
        engine = DecisionEngine(backend="deterministic")
        for word in ("pr", "pull request", "ticket", "issue", "pr #"):
            notes = [word, *[" " * 2400] * 40]
            with self.subTest(word), finishes():
                engine.decide({"task": {"request": "do it unattended", "notes": notes}}, decision_type="playbook-selection")

    def test_a_ticket_reference_is_found_however_it_is_spaced(self):
        for text in ("ticket 12", "ticket #12", "issue # 12", "issues  #  12", "Ticket\t12"):
            with self.subTest(text):
                self.assertIsNotNone(_TICKET_REFERENCE.search(text))
        for text in ("pr 12", "PR #12", "pull request # 12", "prs  #  12", "[Image #2]"):
            with self.subTest(text):
                self.assertEqual(_NOT_A_TICKET.sub("", text), "")


class UsageRouteTests(unittest.TestCase):
    def test_explicit_help_routes_even_when_the_topic_names_an_action(self):
        for request in (
            "usage",
            "/vistack:vistack usage: how do I pause a run?",
            "$vistack:run usage: ask the other coding agent for advice",
            "usage: take #42 unattended",
        ):
            result = route(request)
            self.assertEqual((result.action, result.fork), ("usage", "sharp"), request)

    def test_usage_in_a_work_request_keeps_its_existing_route(self):
        for request, expected in (
            ("Create a usage playbook", "authoring-skill"),
            ("usage examples are broken, fix them", "bug-fix"),
            ("Add a CPU usage panel", "perf-issue"),
        ):
            self.assertEqual(route(request).action, expected, request)


if __name__ == "__main__":
    unittest.main()
