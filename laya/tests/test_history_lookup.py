"""One retry or override in a long history parses its own rows, not all of them."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from laya.engine import DecisionEngine
from laya.feedback import feedback, fork_summary
from laya.history import HistoryStore, recorded_id


FORK = {"decision_type": "tier-selection", "task": {"request": "Update the order summary panel"}}
SECRET = "sk-" + "a1B2" * 8


class LookupTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "h.jsonl"

    def fill(self, rows=400):
        engine = DecisionEngine(backend="deterministic", history_path=str(self.path))
        for index in range(rows):
            engine.decide(FORK, request_id=f"req-{index}")

    def count_parsed(self, call):
        with patch("laya.history.json.loads", side_effect=json.loads) as loads:
            result = call(HistoryStore(self.path))
        return result, loads.call_count

    def test_a_lookup_parses_only_the_rows_that_name_the_id(self):
        self.fill()
        added, parsed = self.count_parsed(lambda store: store.record_outcome("req-7", "completed"))
        self.assertTrue(added)
        self.assertLess(parsed, 5)
        added, parsed = self.count_parsed(lambda store: store.record_override("req-7", "complex", "wider than it looked"))
        self.assertTrue(added)
        self.assertLess(parsed, 5)
        row = json.loads(self.path.read_text().splitlines()[-1])
        self.assertEqual((row["recommended_action"], row["human_action"]), ("complex", "complex"))
        added, parsed = self.count_parsed(lambda store: store.record_override("req-7", "complex", "wider than it looked"))
        self.assertFalse(added)
        self.assertLess(parsed, 6)

    def test_an_id_is_found_as_the_writer_encoded_it(self):
        for name in ('quote " and \\ slash', "línea ñ 日本", "tab\tnewline\n", f"key {SECRET}", "x" * 3000):
            with self.subTest(name[:24]):
                DecisionEngine(backend="deterministic", history_path=str(self.path)).decide(FORK, request_id=name)
                rows = len(self.path.read_text().splitlines())
                DecisionEngine(backend="deterministic", history_path=str(self.path)).decide(FORK, request_id=name)
                self.assertEqual(len(self.path.read_text().splitlines()), rows)
                self.assertTrue(HistoryStore(self.path).record_override(name, "mechanical", "small"))
                self.assertEqual(json.loads(self.path.read_text().splitlines()[-1])["recommended_action"], "complex")
        self.assertNotIn(SECRET, self.path.read_text())

    def test_ids_that_redact_alike_keep_their_own_rows(self):
        names = ("token-refresh:slice-1", "token-refresh:slice-2")
        printed = [self.decide(name) for name in names]
        self.assertEqual(len(set(printed)), 2)
        self.assertEqual(self.rows("decision"), printed)
        for name in (*names, *printed):
            self.decide(name)
        long = "x" * 3000
        self.assertEqual(recorded_id(recorded_id(long)), recorded_id(long))
        self.assertNotEqual(recorded_id(long), recorded_id(long + "y"))
        self.assertEqual(self.rows("decision"), printed, "a retry adds no row, whichever spelling it uses")
        self.assertTrue(HistoryStore(self.path).record_override(names[1], "mechanical", "small"))
        self.assertFalse(HistoryStore(self.path).record_override(printed[1], "mechanical", "small"))
        self.assertTrue(HistoryStore(self.path).record_outcome(printed[0], "completed"))
        self.assertFalse(HistoryStore(self.path).record_outcome(names[0], "completed"))
        self.assertEqual((self.rows("human-override"), self.rows("outcome")), ([printed[1]], [printed[0]]))
        self.assertNotIn("slice-", self.path.read_text())

    def test_an_ordinary_id_is_kept_as_it_is(self):
        for name in ("req-1", "slice/a:2", "línea ñ"):
            self.assertEqual(self.decide(name), name)

    def test_the_mark_on_a_redacted_id_cannot_be_matched_to_a_guess_without_this_machines_key(self):
        with tempfile.TemporaryDirectory() as other:
            marks = []
            for cache in (self.path.parent, self.path.parent, Path(other)):
                with patch.dict(os.environ, {"VISTACK_LAYA_CACHE_DIR": str(cache)}):
                    marks.append(recorded_id("token:abc"))
            key = Path(other) / "id-key.json"
            self.assertEqual(stat.S_IMODE(key.stat().st_mode), 0o600)
        self.assertEqual(marks[0], marks[1])
        self.assertNotEqual(marks[0], marks[2])
        plain = hashlib.sha256(b"token:abc").hexdigest()
        self.assertNotIn(marks[0].rsplit("#", 1)[1], plain)

    def test_an_id_is_still_recorded_when_no_key_can_be_kept(self):
        blocker = self.path.parent / "blocker"
        blocker.write_text("")
        with patch.dict(os.environ, {"VISTACK_LAYA_CACHE_DIR": str(blocker)}):
            printed = [self.decide(f"token-refresh:slice-{index}") for index in range(2)]
        self.assertEqual(self.rows("decision"), printed)
        self.assertEqual(len(set(printed)), 2)

    def decide(self, name):
        engine = DecisionEngine(backend="deterministic", history_path=str(self.path))
        return engine.decide(FORK, request_id=name).to_dict()["decision_id"]

    def rows(self, kind):
        found = (json.loads(line) for line in self.path.read_text().splitlines())
        return [row["decision_id"] for row in found if row["kind"] == kind]

    def test_an_override_uses_the_latest_decision_and_ignores_look_alikes(self):
        rows = (
            {"kind": "decision", "decision_id": "d", "decision": {"action": "old"}},
            {"kind": "decision", "decision_id": "d", "decision": {"action": "new"}},
            {"kind": "decision", "decision_id": "d2", "decision": {"action": "other", "rationale": "see d"}},
            {"kind": "outcome", "decision_id": "d", "outcome": "done"},
        )
        self.path.write_text("".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows))
        HistoryStore(self.path).record_override("d", "stop", "reason")
        self.assertEqual(json.loads(self.path.read_text().splitlines()[-1])["recommended_action"], "new")

    def test_a_row_without_a_decision_object_crashes_no_report(self):
        self.path.write_text(
            '{"kind":"decision","decision_id":"d","decision":null}\n{"kind":"decision","decision_id":"e","decision":[1]}\n'
            '{"kind":"decision","decision_id":"f","decision":{"action":"keep","decision_type":"model-selection","confidence":"high"}}\n'
            '{"kind":"decision","decision_id":"g","decision":{"action":null,"decision_type":null}}\n'
            '{"kind":"human-override","decision_id":"g","human_action":null}\n{"kind":"outcome","outcome":null}\n'
        )
        self.assertTrue(HistoryStore(self.path).record_override("d", "stop", "reason"))
        self.assertEqual(feedback(self.path)["summary"]["override_pairs"], {"unknown->stop": 1, "unknown->unknown": 1})
        self.assertEqual(fork_summary(self.path)["forks"], 4)


if __name__ == "__main__":
    unittest.main()
