"""Only a named passing status passes an artifact; anything else asks for evidence."""

from __future__ import annotations

import unittest

from laya.engine import DecisionEngine
from laya.policy import judged_evidence
from laya.schema import DecisionContext, Evidence
from laya.tests.support import Answering, engine_with


def verify(*entries, criteria=("the total includes tax",)):
    return DecisionEngine(backend="deterministic").decide(
        {"decision_type": "verification", "task": {"acceptance_criteria": list(criteria)}, "evidence": list(entries)}
    )


def run(status=None, *, ref="run", summary="", **fields):
    return {"kind": "command", "ref": ref, "criterion": "1", "summary": summary, **({} if status is None else {"status": status}), **fields}


class EvidenceStatusTests(unittest.TestCase):
    def test_each_passing_word_is_accepted_in_any_case(self):
        for status in ("pass", "passed", "ok", "success", "succeeded", "completed", "PASSED", " Ok "):
            with self.subTest(status):
                result = verify(run(status))
                self.assertEqual((result.action, result.fork), ("accept", "sharp"))

    def test_each_failing_word_is_a_failure(self):
        for status in ("fail", "failed", "failing", "failure", "error", "errored", "FAILURE"):
            with self.subTest(status):
                result = verify(run(status))
                self.assertEqual((result.action, result.fork), ("request-evidence", "sharp"))
                self.assertEqual(result.outputs["failing_evidence"], ["run"])

    def test_an_unfinished_or_unknown_status_needs_evidence(self):
        for status in ("pending", "skipped", "not run", "timeout", "cancelled", "partial", "in_progress", "banana"):
            with self.subTest(status):
                result = verify(run(status))
                self.assertEqual((result.action, result.fork), ("request-evidence", "sharp"))
                self.assertFalse(result.outputs["sufficient"])
                self.assertEqual((result.outputs["unproven_evidence"], result.outputs["failing_evidence"]), (["run"], []))
                self.assertIn(status, result.rationale)

    def test_an_unfinished_run_beside_a_passing_one_still_needs_evidence(self):
        result = verify(run("pass"), run("cancelled", ref="second run"))
        self.assertEqual(result.action, "request-evidence")
        self.assertEqual(result.required_evidence, ("a passing result for second run",))

    def test_a_failing_summary_overrides_a_passing_status(self):
        for summary in ("3 tests failed", "exit code 2", "Traceback (most recent call last)"):
            with self.subTest(summary):
                result = verify(run("pass", summary=summary))
                self.assertEqual(result.action, "request-evidence")
                self.assertEqual(result.outputs["failing_evidence"], ["run"])
        self.assertEqual(verify(run("pass", summary="12 passed, 0 failed")).action, "accept")

    def test_an_unavailable_target_still_blocks(self):
        for status in ("unavailable", "unreachable", "blocked"):
            self.assertEqual(verify(run(status, summary="3 tests failed")).action, "block", status)

    def test_an_unproven_artifact_is_never_handed_to_a_model(self):
        context = DecisionContext.from_dict(
            {
                "decision_type": "verification",
                "task": {"acceptance_criteria": ["a", "b"]},
                "evidence": [run("pending", ref="one"), run(ref="two", output="2 passed", criterion="2")],
            }
        )
        self.assertEqual([item.ref for _, item, _ in judged_evidence(context)], ["two"])


class LatestEntryTests(unittest.TestCase):
    def test_the_latest_entry_for_a_ref_decides(self):
        for first, latest, action in (
            ("passed", "failed", "request-evidence"),
            ("passed", "cancelled", "request-evidence"),
            ("passed", "unavailable", "block"),
            ("failed", "passed", "accept"),
            ("unavailable", "passed", "accept"),
            ("skipped", "passed", "accept"),
        ):
            with self.subTest(first=first, latest=latest):
                self.assertEqual(verify(run(first), run(latest)).action, action)

    def test_another_ref_between_them_changes_nothing(self):
        result = verify(run("passed"), run("passed", ref="other"), run("failed"))
        self.assertEqual((result.action, result.outputs["failing_evidence"]), ("request-evidence", ["run"]))

    def test_a_later_mention_that_reports_nothing_hides_no_result(self):
        for status, action in (("failed", "request-evidence"), ("passed", "accept")):
            for mention in ("run", {"kind": "test", "ref": "run"}, {"kind": "test", "ref": "run", "status": " "}):
                with self.subTest(status=status, mention=mention):
                    self.assertEqual(verify(run(status), mention).action, action)

    def test_a_later_summary_alone_replaces_no_result(self):
        for status, action in (("failed", "request-evidence"), ("unavailable", "block"), ("passed", "accept")):
            for summary in ("looks fine", "3 tests failed"):
                for blank in ({}, {"status": " "}):
                    with self.subTest(status=status, summary=summary, blank=blank):
                        self.assertEqual(verify(run(status), run(summary=summary, **blank)).action, action)

    def test_a_later_summary_alone_replaces_no_output(self):
        output = run(output="3 failed, 2 passed")
        first, both = verify(output), verify(output, run(summary="looks fine"))
        self.assertEqual((both.action, both.fork, both.outputs), (first.action, first.fork, first.outputs))
        self.assertEqual((both.fork, both.outputs["judged_evidence"]), ("split", ["run"]))

    def test_a_result_replaces_an_earlier_summary(self):
        self.assertEqual(verify(run(summary="looks fine"), run("failed")).outputs["failing_evidence"], ["run"])
        self.assertEqual(verify(run(summary="3 tests failed"), run("passed")).action, "accept")
        self.assertEqual(verify(run(summary="3 tests failed"), run(output="5 passed")).outputs["judged_evidence"], ["run"])

    def test_a_summary_alone_still_counts_when_the_ref_has_no_other_entry(self):
        self.assertEqual(verify(run(summary="looks fine")).action, "accept")
        self.assertEqual(verify(run(summary="3 tests failed")).outputs["failing_evidence"], ["run"])

    def test_a_rerun_keeps_its_place_among_unlabelled_artifacts(self):
        def entry(ref, status):
            return {"kind": "test", "ref": ref, "status": status, "output": "2 passed"} if status else {"kind": "test", "ref": ref, "output": "2 passed"}

        context = DecisionContext.from_dict(
            {
                "decision_type": "verification",
                "task": {"acceptance_criteria": ["first", "second"]},
                "evidence": [entry("one", "failed"), entry("two", None), entry("one", None)],
            }
        )
        self.assertEqual([(position, item.ref, text) for position, item, text in judged_evidence(context)], [(2, "one", "first"), (1, "two", "second")])

    def test_a_model_reads_only_the_latest_output_of_a_ref(self):
        backend = Answering({"holds_2": {"type": "noul", "noul": 0.97}, "unjudgeable": {"type": "noul", "noul": 0.02}})
        context = {
            "task": {"acceptance_criteria": ["the total includes tax"]},
            "evidence": [run(output="1 failed, 0 passed"), run(output="1 passed")],
        }
        decision = engine_with(backend).decide(context, decision_type="verification")
        self.assertEqual((decision.action, decision.fork), ("accept", "sharp"), decision.fallback_reason)
        self.assertEqual([entry.get("output") for entry in backend.states[0]["evidence"]], [None, "1 passed"])


class BlankStatusTests(unittest.TestCase):
    def test_a_blank_status_is_no_status_so_the_output_is_read(self):
        for status in ("", " ", "\t\n"):
            with self.subTest(repr(status)):
                bare, blank = verify(run(output="3 failed, 2 passed")), verify(run(status, output="3 failed, 2 passed"))
                self.assertEqual((blank.action, blank.fork, blank.outputs), (bare.action, bare.fork, bare.outputs))
                self.assertEqual((blank.fork, blank.outputs["judged_evidence"]), ("split", ["run"]))

    def test_an_entry_built_without_a_mapping_follows_the_same_rule(self):
        evidence = (Evidence(kind="test", ref="run", status=" ", output="3 failed, 2 passed"),)
        context = DecisionContext("verification", task={"acceptance_criteria": ["the total includes tax"]}, evidence=evidence)
        self.assertEqual(DecisionEngine(backend="deterministic").decide(context).fork, "split")


if __name__ == "__main__":
    unittest.main()
