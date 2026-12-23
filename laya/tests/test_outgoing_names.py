"""Option names, paths, and refs are redacted like any other text before a model or a file gets
them, and the model's answer still picks the caller's option."""

from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from laya.engine import DecisionEngine
from laya.gates import safe_model_draft
from laya.policy import evaluate
from laya.redaction import redact, safe_names
from laya.schema import DecisionContext
from laya.tests.support import Answering, StubServer, engine_with


FAKE = ("fake-value-one", "fake-value-two")
TOOLS = [f"fetch password={FAKE[0]}", f"fetch password={FAKE[1]}", "read"]
PATHS = [f"notes/token={FAKE[0]}.md", f"notes/token={FAKE[1]}.md"]


def step(options, key, texts=("downloads the page", "uploads the page", "opens a file")):
    # The descriptions are listed in another order than the options.
    described = dict(reversed(list(zip(options, texts))))
    return {"task": {"request": "Get the page", key: described}, "available_actions": options}


class Picks(Answering):
    """Chooses the option at ``index`` by the name it was sent."""

    def __init__(self, index):
        super().__init__({})
        self.index = index

    def predict(self, state, questions):
        super().predict(state, questions)
        names = list(questions["tool"]["criteria"])
        shares = {name: 0.95 if position == self.index else 0.01 for position, name in enumerate(names)}
        return {"answers": {"tool": {"type": "choice", "choice": names[self.index], "confidence": 0.95, "probabilities": shares}}}


class ToolTests(unittest.TestCase):
    def choose(self, index, **options):
        backend = Picks(index)
        decision = engine_with(backend, **options).decide(step(TOOLS, "tools"), decision_type="tool-selection")
        return backend, decision

    def assert_clean(self, value):
        text = value if isinstance(value, str) else json.dumps(value)
        for secret in FAKE:
            self.assertNotIn(secret, text)

    def test_a_secret_in_an_option_never_reaches_the_model(self):
        backend, _ = self.choose(0)
        self.assert_clean(backend.states[0])
        self.assert_clean(backend.questions)

    def test_the_model_reads_one_name_for_an_option_with_its_own_description(self):
        backend, _ = self.choose(0)
        criteria = backend.questions["tool"]["criteria"]
        self.assertEqual(list(criteria.values())[:3], ["downloads the page", "uploads the page", "opens a file"])
        self.assertEqual(list(criteria)[:3], backend.states[0]["available_actions"])
        self.assertEqual({name: criteria[name] for name in list(criteria)[:3]}, backend.states[0]["task"]["tools"])

    def test_the_answer_names_the_callers_option(self):
        for index, option in enumerate(TOOLS):
            with self.subTest(option):
                _, decision = self.choose(index)
                self.assertEqual((decision.fork, decision.action, decision.outputs["tool"]), ("sharp", option, option))
                self.assertEqual(max(decision.probabilities, key=decision.probabilities.get), option)

    def test_options_that_redact_alike_stay_apart_where_they_are_printed_and_stored(self):
        with tempfile.TemporaryDirectory() as directory:
            history = Path(directory) / "h.jsonl"
            printed = [self.choose(index, history_path=str(history))[1].to_dict() for index in range(3)]
            rows = [json.loads(line) for line in history.read_text().splitlines()]
        self.assertEqual(len({decision["action"] for decision in printed}), 3)
        self.assertEqual([len(decision["probabilities"]) for decision in printed], [4, 4, 4])
        for decision, row in zip(printed, rows):
            self.assert_clean(decision)
            self.assert_clean(row)
            self.assertEqual(row["decision"], decision)
            self.assertIn(decision["action"], row["context"]["available_actions"])
            self.assertIn(decision["action"], row["context"]["task"]["tools"])
        self.assertNotIn("names", printed[0])

    def test_an_irreversible_description_is_found_under_a_redacted_name(self):
        options = [f"ship password={FAKE[0]}", "read"]
        context = step(options, "tools", ("deploy to production", "opens a file"))
        decision = engine_with(Picks(0)).decide(context, decision_type="tool-selection")
        self.assertEqual((decision.fork, decision.outputs["irreversible_options"]), ("split", options[:1]))
        self.assertIn("an irreversible option stays with the main session", decision.fallback_reason)

    def test_the_gate_reads_a_description_whichever_name_it_sits_under(self):
        for kind, key in (("tool-selection", "tools"), ("file-selection", "file_summaries")):
            options = [f"ship password={FAKE[0]}", "read"]
            value = {**step(options, key, ("deploy to production", "opens a file")), "decision_type": kind}
            for context in (DecisionContext.from_dict(value), DecisionContext(kind, task=value["task"], available_actions=tuple(options))):
                with self.subTest(kind, described_as=list(context.task[key])[-1]):
                    baseline = evaluate(context)
                    draft = replace(baseline, action=options[0], confidence=0.99)
                    self.assertEqual(safe_model_draft(context, baseline, draft, 0.65), "an irreversible option stays with the main session")

    def test_a_tool_that_failed_is_not_offered_first_under_a_redacted_name(self):
        context = {**step(TOOLS, "tools"), "current_state": {"failed_tools": TOOLS[:1]}}
        decision = DecisionEngine(backend="deterministic").decide(context, decision_type="tool-selection")
        self.assertEqual(decision.action, TOOLS[1])

    def test_the_request_body_is_clean(self):
        server = StubServer({"answers": {}})
        self.addCleanup(server.close)
        with tempfile.TemporaryDirectory() as cache:
            env = {"TYPESAFE_API_KEY": "test-key", "TYPESAFE_BASE_URL": server.url, "VISTACK_LAYA_CACHE_DIR": cache}
            with patch.dict(os.environ, env):
                engine = DecisionEngine(backend="jev")
                engine.decide(step(TOOLS, "tools"), decision_type="tool-selection")
                engine.decide(step(PATHS, "file_summaries"), decision_type="file-selection")
        self.assertEqual(len(server.bodies), 2)
        self.assert_clean("".join(server.bodies))


class PathTests(unittest.TestCase):
    def test_a_file_question_names_the_redacted_path_and_the_answer_the_callers(self):
        backend = Answering(
            {
                "file_1": {"type": "score", "score": 0.0, "probabilities": {"0": 0.97, "1": 0.02, "2": 0.01}},
                "file_2": {"type": "score", "score": 2.0, "probabilities": {"0": 0.01, "1": 0.02, "2": 0.97}},
            }
        )
        decision = engine_with(backend).decide(step(PATHS, "file_summaries"), decision_type="file-selection")
        asked = json.dumps([backend.questions, backend.states])
        for secret in FAKE:
            self.assertNotIn(secret, asked)
        self.assertNotEqual(backend.questions["file_1"]["instructions"], backend.questions["file_2"]["instructions"])
        self.assertEqual((decision.action, decision.outputs["file"]), (PATHS[1], PATHS[1]))
        printed = decision.to_dict()
        self.assertEqual(len({item["path"] for item in printed["outputs"]["ranking"]}), 2)
        self.assertNotIn(FAKE[1], json.dumps(printed))


class EvidenceTests(unittest.TestCase):
    def test_a_ref_is_redacted_in_the_question_and_its_output_is_still_read(self):
        ref = f"curl password={FAKE[0]} /health"
        backend = Answering({"holds_1": {"type": "noul", "noul": 0.97}, "unjudgeable": {"type": "noul", "noul": 0.02}})
        context = {
            "task": {"acceptance_criteria": ["the health check answers"]},
            "evidence": [{"kind": "command", "ref": ref, "output": "200 OK"}],
        }
        decision = engine_with(backend).decide(context, decision_type="verification")
        self.assertEqual(backend.calls, 1, decision.fallback_reason)
        self.assertNotIn(FAKE[0], json.dumps([backend.questions, backend.states]))
        self.assertEqual((decision.action, decision.fork), ("accept", "sharp"))


class KeyTests(unittest.TestCase):
    def test_a_mapping_key_is_redacted_and_two_alike_stay_two(self):
        cleaned = redact({f"run password={secret}": {"n": number} for number, secret in enumerate(FAKE)})
        self.assertEqual([value["n"] for value in cleaned.values()], [0, 1])
        self.assertNotIn("fake-value", json.dumps(cleaned))

    def test_ordinary_keys_and_a_second_pass_change_nothing(self):
        value = {"task": {"src/app.py": "the app", "Write": "writes", "42": 1, "a password=x": 1, "a password=y": 2}}
        once = redact(value)
        self.assertEqual(redact(once), once)
        self.assertEqual(list(once["task"])[:3], ["src/app.py", "Write", "42"])

    def test_names_are_unique_even_beside_one_that_is_already_redacted(self):
        names = ["x password=[REDACTED]", "x password=one", "x password=two", "plain"]
        found = safe_names(names)
        self.assertEqual(list(found), names)
        self.assertEqual(len(set(found.values())), 4)
        self.assertEqual((found[names[0]], found["plain"]), (names[0], "plain"))

    def test_a_context_built_directly_is_redacted_too(self):
        context = DecisionContext(
            "tool-selection", task={"request": "Get it", "tools": dict(zip(TOOLS, ("a page", f"password={FAKE[1]}", "a file")))}, available_actions=tuple(TOOLS)
        )
        backend = Picks(1)
        self.assertEqual(engine_with(backend).decide(context).action, TOOLS[1])
        self.assertNotIn("fake-value", json.dumps([backend.questions, backend.states]))


if __name__ == "__main__":
    unittest.main()
