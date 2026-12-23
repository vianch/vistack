"""Which tiers keep failing, so a fork does not wait out a timeout an earlier one already paid.

Given a path, tiers that talk to a server share their outages across processes and projects; the
CLI runs one process per fork. The file names a server only by a short hash of its URL. A failure
that is one request's own stays in this process.
"""

from __future__ import annotations

from pathlib import Path
import time
from typing import Any, Callable, Iterator

from .files import locked, number, read_record, write_json
from .redaction import scrub_secrets


OUTAGES_NAME = "tier-outages.json"
# Failures further apart than this are separate outages.
FORGET_AFTER_S = 3600.0
MAX_REASON_CHARS = 200


class Outages:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path
        self._memory: dict[str, Any] = {}

    @staticmethod
    def key(tier: str, backend: Any) -> tuple[str, bool]:
        """The record's name, and whether other processes meet the same server."""

        url = getattr(backend, "url", None)
        if not isinstance(url, str):
            return tier, False
        # Imported here: the deterministic path never names a server.
        import hashlib

        return f"{tier}@{hashlib.sha256(url.encode('utf-8', 'replace')).hexdigest()[:12]}", True

    def _records(self, tier: str, backend: Any) -> Iterator[dict[str, Any]]:
        name, shared = self.key(tier, backend)
        found = [self._memory.get(name), read_record(self.path).get(name) if shared and self.path is not None else None]
        return (record for record in found if isinstance(record, dict))

    def _update(self, shared: bool, change: Callable[[dict[str, Any]], None]) -> None:
        if shared and self.path is not None:
            try:
                with locked(self.path):
                    records = read_record(self.path)
                    change(records)
                    write_json(self.path, records)
                return
            except OSError:
                self.path = None
        change(self._memory)

    @staticmethod
    def _count(record: Any) -> int:
        if not isinstance(record, dict) or not 0 <= time.time() - number(record.get("at")) < FORGET_AFTER_S:
            return 0
        return int(number(record.get("failures")))

    def failures(self, tier: str, backend: Any) -> int:
        return max((self._count(record) for record in self._records(tier, backend)), default=0)

    def held(self, tier: str, backend: Any, *, cooldown_s: float) -> str | None:
        """Why ``tier`` is skipped now, if it is."""

        for record in self._records(tier, backend):
            remaining = number(record.get("until")) - time.time()
            # Longer than one cooldown is a clock that moved or a damaged record, not an outage.
            if 0 < remaining <= cooldown_s:
                return f"skipped for {remaining:.0f}s after repeated failures; last: {record.get('reason')}"
        return None

    def failed(self, tier: str, backend: Any, reason: str, *, threshold: int, cooldown_s: float, outage: bool = True) -> None:
        name, shared = self.key(tier, backend)

        def change(records: dict[str, Any]) -> None:
            failures = self._count(records.get(name)) + 1
            now = time.time()
            records[name] = {
                "at": now,
                "failures": failures,
                "reason": scrub_secrets(reason)[:MAX_REASON_CHARS],
                "until": now + cooldown_s if failures >= threshold else 0.0,
            }

        self._update(shared and outage, change)

    def answered(self, tier: str, backend: Any) -> None:
        name, shared = self.key(tier, backend)
        self._memory.pop(name, None)
        if any(True for _ in self._records(tier, backend)):
            self._update(shared, lambda records: records.pop(name, None))
