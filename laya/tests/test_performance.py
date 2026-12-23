from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from laya.engine import DecisionEngine
from laya.feedback import feedback, fork_summary
from laya.history import HistoryStore
from laya.errors import LayaUnavailable


MECHANICAL = {"answers": {"tier": {"type": "choice", "choice": "mechanical", "confidence": 0.9}}}
# An unclear tier is a split fork (0.6), so it climbs the refinement ladder.
SPLIT_FORK = {"decision_type": "tier-selection", "task": {"request": "Update the order summary panel"}}


class HistoryIndexTests(unittest.TestCase):
    def test_streamed_history_skips_bad_rows_and_uses_the_latest_action(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.jsonl"
            store = HistoryStore(path)
            self.assertEqual(list(store.iter_records()), [])
            path.write_bytes(b'{"kind":"decision","decision_id":"d","decision":{"action":"old"}}\n'
                             b'invalid\nnull\n{"other":true}\n'
                             b'{"kind":"decision","decision_id":"d","decision":{"action":"new","fork":"sharp"}}\n')
            with patch.object(Path, "read_text", side_effect=AssertionError("bulk read")):
                self.assertTrue(store.record_override("d", "stop", "reason"))
                self.assertTrue(store.record_outcome("d", "complete"))
                self.assertEqual(fork_summary(path)["sharp"], 1)
                rows = list(store.iter_records())
                self.assertEqual(len(rows), 5)
                self.assertEqual([row.get("kind") for row in rows].count("decision"), 2)
                self.assertEqual(rows[3]["recommended_action"], "new")
                summary = feedback(path)["summary"]
                self.assertEqual(summary["override_pairs"], {"new->stop": 1})
                self.assertEqual(summary["outcomes"], {"complete": 1})

    def test_generated_decision_skips_index_but_retry_still_deduplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.jsonl"
            original = DecisionEngine(backend="deterministic", history_path=str(path))
            original.decide(SPLIT_FORK, request_id="stable")
            fresh = DecisionEngine(backend="deterministic", history_path=str(path))
            with patch.object(HistoryStore, "_index_new_lines", side_effect=AssertionError("history scan")):
                generated = fresh.decide(SPLIT_FORK)
            fresh.decide(SPLIT_FORK, request_id="stable")
            fresh.decide(SPLIT_FORK, request_id=generated.decision_id)
            self.assertEqual([row["decision_id"] for row in fresh.history.iter_records()], ["stable", generated.decision_id])

    def test_second_store_sees_ids_written_by_another_writer(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.jsonl"
            first, second = HistoryStore(path), HistoryStore(path)
            self.assertTrue(first.record_outcome("dec_1", "completed"))
            self.assertTrue(second.record_outcome("dec_2", "completed"))
            self.assertFalse(first.record_outcome("dec_2", "completed"))
            self.assertFalse(second.record_outcome("dec_1", "completed"))
            self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 2)

    def test_truncated_history_resets_the_index(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.jsonl"
            store = HistoryStore(path)
            store.record_outcome("dec_1", "completed")
            path.write_text("", encoding="utf-8")
            self.assertTrue(store.record_outcome("dec_1", "completed"))

    def test_append_after_a_torn_final_line_starts_a_new_line(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.jsonl"
            path.write_text('{"event_id":"a"}\n{"event_id":"b"', encoding="utf-8")
            store = HistoryStore(path)
            self.assertTrue(store.record_outcome("dec_c", "completed"))
            self.assertFalse(store.record_outcome("dec_c", "completed"))
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 3)
            self.assertEqual(json.loads(lines[2])["decision_id"], "dec_c")
            self.assertEqual([item.get("event_id") for item in store.iter_records()], ["a", "outcome:dec_c:completed:"])

    def test_append_cost_does_not_grow_with_history(self):
        with tempfile.TemporaryDirectory() as directory:
            engine = DecisionEngine(backend="deterministic", history_path=str(Path(directory) / "h.jsonl"))
            timings = []
            for _ in range(1500):
                started = time.perf_counter()
                engine.decide(SPLIT_FORK)
                timings.append(time.perf_counter() - started)
            early = sum(timings[:200]) / 200
            late = sum(timings[-200:]) / 200
            # The previous full-file rescan made late appends roughly 20x slower here.
            self.assertLess(late, early * 4)


class BackendLifecycleTests(unittest.TestCase):
    def test_model_load_is_not_charged_to_the_inference_timeout(self):
        class SlowLoadBackend:
            loads = 0

            def warm(self):
                if not self.loads:
                    time.sleep(0.05)
                self.loads += 1

            def predict(self, state, questions):
                self.warm()
                return MECHANICAL

        engine = DecisionEngine(backend="ollama", ollama_model="clef-flash", timeout_ms=20)
        engine._backend = SlowLoadBackend()
        result = engine.decide(SPLIT_FORK)
        self.assertEqual(result.backend, "ollama:clef-flash")
        self.assertFalse(result.fallback_used)

    def test_repeatedly_failing_backend_is_skipped_during_cooldown(self):
        class FailingBackend:
            calls = 0

            def predict(self, state, questions):
                self.calls += 1
                raise LayaUnavailable("connection refused")

        engine = DecisionEngine(backend="ollama", ollama_model="clef-flash", failure_threshold=2, cooldown_s=60)
        failing = FailingBackend()
        engine._backend = failing
        results = [engine.decide(SPLIT_FORK) for _ in range(4)]
        self.assertEqual(failing.calls, 2)
        self.assertTrue(all(item.action == "complex" and item.fallback_used for item in results))
        self.assertIn("skipped", results[-1].fallback_reason)

    def test_backend_recovers_after_cooldown(self):
        class FlakyBackend:
            calls = 0

            def predict(self, state, questions):
                self.calls += 1
                if self.calls <= 1:
                    raise LayaUnavailable("connection refused")
                return MECHANICAL

        engine = DecisionEngine(backend="ollama", ollama_model="clef-flash", failure_threshold=1, cooldown_s=0)
        engine._backend = FlakyBackend()
        self.assertTrue(engine.decide(SPLIT_FORK).fallback_used)
        self.assertEqual(engine.decide(SPLIT_FORK).backend, "ollama:clef-flash")

    def test_deterministic_cli_imports_neither_the_climb_nor_a_network_adapter(self):
        root = Path(__file__).resolve().parents[2]
        code = (
            "import sys; import laya.cli; "
            "print(','.join(m for m in ('laya.climb', 'laya.system_one', 'urllib.request') if m in sys.modules))"
        )
        output = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True, check=True)
        self.assertEqual(output.stdout.strip(), "")


class BriefOutputTests(unittest.TestCase):
    def test_sharp_fork_keeps_gate_fields_and_full_history(self):
        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as directory:
            history = Path(directory) / "history.jsonl"
            command = [sys.executable, str(root / "scripts/vistack-decision.py"), "decision",
                       "tier-selection", "--backend", "deterministic", "--history", str(history), "--brief"]
            result = subprocess.run(command, input=json.dumps(SPLIT_FORK), text=True, capture_output=True, check=True)
            self.assertEqual(json.loads(result.stdout)["fork"], "split")
            self.assertIn("alternatives", json.loads(result.stdout))

            context = {"task": {"request": "Fix the broken login button"}}
            command[3] = "playbook-selection"
            result = subprocess.run(command, input=json.dumps(context), text=True, capture_output=True, check=True)
            reply = json.loads(result.stdout)
            self.assertEqual(reply["fork"], "sharp")
            recorded = json.loads(history.read_text().splitlines()[-1])["decision"]
            self.assertIn("alternatives", recorded)
            self.assertNotIn("alternatives", reply)
            for key in ("action", "authority", "decision_id", "outputs", "required_evidence", "risks"):
                self.assertEqual(reply[key], recorded[key])


if __name__ == "__main__":
    unittest.main()
