"""Append-only local decision history and human feedback records."""

from __future__ import annotations

from contextlib import contextmanager, suppress
import fcntl
import json
import os
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping

from .files import cache_dir, check_state_directory, locked, open_state, project_of, read_record, write_json
from .redaction import redact, scrub_secrets
from .schema import Decision, DecisionContext, utc_now


# The length ``redact`` keeps, so the mark at the end survives it.
MAX_ID_CHARS = 2400
ID_MARK_CHARS = 12
_UNSAVED_KEY = os.urandom(32).hex()


def _id_key() -> str:
    """A random key of this machine's own, made on first need."""

    path = cache_dir() / "id-key.json"

    def saved() -> str | None:
        key = read_record(path, private=True).get("key")
        return key if isinstance(key, str) and len(key) == len(_UNSAVED_KEY) else None

    try:
        key = saved()
        if key is None:
            with locked(path):
                key = saved()
                if key is None:
                    key = os.urandom(32).hex()
                    write_json(path, {"key": key})
        return key
    except OSError:
        return _UNSAVED_KEY


def recorded_id(raw: Any) -> Any:
    """The name a decision is printed and stored under: the caller's own, unless redaction changes
    it. Then a keyed hash tells it from others that redact alike. The hash of a short secret could
    be guessed; with the key, a history file alone gives nothing to test a guess against."""

    if not isinstance(raw, str):
        return raw
    safe = scrub_secrets(raw)
    if safe == raw and len(raw) <= MAX_ID_CHARS:
        return raw
    import hmac

    mark = hmac.new(_id_key().encode(), raw.encode("utf-8", "surrogatepass"), "sha256").hexdigest()[:ID_MARK_CHARS]
    return f"{safe[: MAX_ID_CHARS - ID_MARK_CHARS - 1]}#{mark}"


def _encoded(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")


def _row(line: str | bytes) -> dict[str, Any] | None:
    try:
        value = json.loads(line)
    except (ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def decision_of(row: Mapping[str, Any]) -> Mapping[str, Any]:
    """The row's decision. A damaged or hand-written row can hold something else."""

    value = row.get("decision")
    return value if isinstance(value, dict) else {}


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
        self._looked = False

    def iter_records(self) -> Iterator[dict[str, Any]]:
        """Yield valid JSON objects without retaining earlier rows or their contexts."""
        try:
            stream = open_state(self.path, "r", errors="replace")
        except FileNotFoundError:
            return
        with stream:
            for line in stream:
                value = _row(line)
                if value is not None:
                    yield value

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
            value = _row(line)
            if value and value.get("event_id"):
                self._ids.add(str(value["event_id"]))

    def _rows_naming(self, stream: Any, *ids: str) -> Iterator[dict[str, Any]]:
        """The rows holding one of ``ids`` as the writer encodes it. Only those are parsed: a
        long history costs a byte search per row, not a JSON parse."""

        needles = [_encoded(value) for value in ids]
        stream.seek(0)
        for line in stream:
            if any(needle in line for needle in needles):
                value = _row(line)
                if value is not None:
                    yield value

    def _known(self, stream: Any, event_id: str) -> bool:
        """One process mostly asks once, so the first question searches and later ones index."""

        if not self._looked:
            self._looked = True
            return any(row.get("event_id") == event_id for row in self._rows_naming(stream, event_id))
        self._index_new_lines(stream)
        return event_id in self._ids

    def _ignore_in_git(self) -> None:
        """The history holds task text, so a new one starts ignored; an existing file is kept."""

        with suppress(OSError), open(self.path.with_name(".gitignore"), "x", encoding="utf-8") as stream:
            stream.write(f"{self.path.name}\n")

    @contextmanager
    def _locked(self) -> Iterator[Any]:
        check_state_directory(self.path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if project_of(self.path) is not None and not os.path.lexists(self.path):
            self._ignore_in_git()
        with open_state(self.path, "ab+") as stream:
            # Closing the stream releases the lock.
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            yield stream

    @staticmethod
    def _write(stream: Any, event: Mapping[str, Any]) -> None:
        encoded = _encoded(event) + b"\n"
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

    def _append(self, event: Mapping[str, Any], *, deduplicate: bool = True, names: Mapping[str, str] | None = None) -> bool:
        event = redact(event, names=names)
        with self._locked() as stream:
            if deduplicate and self._known(stream, event["event_id"]):
                return False
            self._write(stream, event)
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
            names=context.names,
        )

    def record_override(
        self,
        decision_id: str,
        human_action: str,
        reason: str,
        outcome: str | None = None,
        recommended_action: str | None = None,
    ) -> bool:
        decision_id = recorded_id(decision_id)
        event = redact(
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
        with self._locked() as stream:
            for row in self._rows_naming(stream, event["event_id"], event["decision_id"]):
                if row.get("event_id") == event["event_id"]:
                    return False
                if recommended_action is None and row.get("kind") == "decision" and row.get("decision_id") == event["decision_id"]:
                    event["recommended_action"] = decision_of(row).get("action")
            self._write(stream, event)
        return True

    def record_outcome(self, decision_id: str, outcome: str, evidence: Iterable[str] = ()) -> bool:
        evidence_list = list(evidence)
        decision_id = recorded_id(decision_id)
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
