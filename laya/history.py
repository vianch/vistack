"""Append-only local decision history and human feedback records."""

from __future__ import annotations

from collections import Counter
import fcntl
import json
import os
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping

from .schema import Decision, DecisionContext, redact, utc_now


class HistoryStore:
    """A small JSONL store. Replaying the same event id is idempotent.

    Event ids already on disk are indexed incrementally: each append reads only the bytes
    written since this store last looked, so append cost stays flat as the history grows.
    Decisions with generated IDs skip the index. A later retry can still index those rows.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._ids: set[str] = set()
        self._offset = 0
        self._identity: tuple[int, int] | None = None

    def iter_records(self) -> Iterator[dict[str, Any]]:
        """Yield valid JSON objects without retaining earlier rows or their contexts."""
        try:
            stream = self.path.open(encoding="utf-8", errors="replace")
        except FileNotFoundError:
            return
        with stream:
            for line in stream:
                try:
                    value = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(value, dict):
                    yield value

    def records(self) -> list[dict[str, Any]]:
        return list(self.iter_records())

    def _index_new_lines(self, stream: Any) -> None:
        info = os.fstat(stream.fileno())
        identity = (info.st_dev, info.st_ino)
        if identity != self._identity or info.st_size < self._offset:
            # A replaced or truncated file invalidates the index.
            self._ids.clear()
            self._offset = 0
            self._identity = identity
        stream.seek(self._offset)
        for line in stream:
            if not line.endswith(b"\n"):
                break
            self._offset += len(line)
            try:
                value = json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if isinstance(value, dict) and value.get("event_id"):
                self._ids.add(str(value["event_id"]))

    def _append(self, event: Mapping[str, Any], *, deduplicate: bool = True) -> bool:
        event = redact(event)
        event_id = event.get("event_id")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "ab+", opener=lambda path, flags: os.open(path, flags, 0o600)) as stream:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            try:
                if deduplicate:
                    self._index_new_lines(stream)
                    if event_id and str(event_id) in self._ids:
                        return False
                encoded = (json.dumps(event, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
                end = stream.seek(0, os.SEEK_END)
                if end:
                    # A crash can leave a final line without its newline. Terminate it so
                    # the new event starts on its own line instead of corrupting both.
                    stream.seek(end - 1)
                    if stream.read(1) != b"\n":
                        encoded = b"\n" + encoded
                    stream.seek(0, os.SEEK_END)
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
                if deduplicate:
                    self._offset = stream.tell()
                    if event_id:
                        self._ids.add(str(event_id))
            finally:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        return True

    def append_decision(self, decision: Decision, context: DecisionContext, *, generated_id: bool = False) -> bool:
        return self._append(
            {
                "event_id": f"decision:{decision.decision_id}",
                "kind": "decision",
                "timestamp": decision.created_at,
                "decision_id": decision.decision_id,
                "decision": decision.to_dict(),
                "context": context.to_dict(),
                "result": None,
                "human_override": None,
            },
            deduplicate=not generated_id,
        )

    def record_override(
        self,
        decision_id: str,
        human_action: str,
        reason: str,
        outcome: str | None = None,
        recommended_action: str | None = None,
    ) -> bool:
        if recommended_action is None:
            for record in self.iter_records():
                if record.get("kind") == "decision" and record.get("decision_id") == decision_id:
                    recommended_action = record.get("decision", {}).get("action")
        return self._append(
            {
                "event_id": f"override:{decision_id}:{human_action}:{reason}",
                "kind": "human-override",
                "timestamp": utc_now(),
                "decision_id": decision_id,
                "recommended_action": recommended_action,
                "human_action": human_action,
                "reason": reason,
                "outcome": outcome,
            }
        )

    def record_outcome(self, decision_id: str, outcome: str, evidence: Iterable[str] = ()) -> bool:
        evidence_list = list(evidence)
        return self._append(
            {
                "event_id": f"outcome:{decision_id}:{outcome}:{','.join(evidence_list)}",
                "kind": "outcome",
                "timestamp": utc_now(),
                "decision_id": decision_id,
                "outcome": outcome,
                "evidence": evidence_list,
            }
        )

    def summary(self) -> dict[str, Any]:
        records = 0
        kinds = Counter()
        backends, types, actions = Counter(), Counter(), Counter()
        pairs, outcomes = Counter(), Counter()
        for row in self.iter_records():
            records += 1
            kind = row.get("kind")
            kinds[kind] += 1
            if kind == "decision":
                decision = row.get("decision", {})
                backends[decision.get("backend")] += 1
                types[decision.get("decision_type")] += 1
                actions[decision.get("action")] += 1
            elif kind == "human-override":
                pairs[f"{row.get('recommended_action')}->{row.get('human_action')}"] += 1
            elif kind == "outcome":
                outcomes[row.get("outcome")] += 1
        return {
            "path": str(self.path),
            "records": records,
            "decisions": kinds["decision"],
            "overrides": kinds["human-override"],
            "outcomes": kinds["outcome"],
            "backend_counts": dict(backends),
            "decision_type_counts": dict(types),
            "action_counts": dict(actions),
            "override_pairs": dict(pairs),
            "outcome_counts": dict(outcomes),
        }
