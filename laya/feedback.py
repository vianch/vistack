"""Evidence-backed summaries for improving policies without auto-editing skills."""

from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Mapping

from .files import number
from .history import HistoryStore, decision_of


def _name(row: Mapping[str, Any], key: str) -> str:
    return str(row.get(key) or "unknown")


def feedback(path: str | Path, *, minimum_repeats: int = 3) -> dict[str, Any]:
    """Build both reports from one scan. Overrides can precede their decisions."""
    decisions = {}
    overrides = []
    outcomes = Counter()
    for row in HistoryStore(path).iter_records():
        kind = row.get("kind")
        if kind == "decision":
            decision = decision_of(row)
            decisions[str(row.get("decision_id"))] = (_name(decision, "action"), _name(decision, "decision_type"))
        elif kind == "human-override":
            overrides.append((str(row.get("decision_id")), _name(row, "human_action")))
        elif kind == "outcome":
            outcomes[_name(row, "outcome")] += 1

    by_type: defaultdict[str, Counter[str]] = defaultdict(Counter)
    by_pair: defaultdict[tuple[str, str], list[str]] = defaultdict(list)
    for decision_id, human in overrides:
        action, decision_type = decisions.get(decision_id, ("unknown", "unknown"))
        by_type[decision_type][human] += 1
        by_pair[action, human].append(decision_id)
    summary = {
        "decision_count": len(decisions),
        "override_count": len(overrides),
        "outcome_count": sum(outcomes.values()),
        "override_pairs": {f"{a}->{b}": len(ids) for (a, b), ids in by_pair.items()},
        "overrides_by_type": {key: dict(value) for key, value in by_type.items()},
        "outcomes": dict(outcomes),
    }
    result = []
    for (recommended, human), decision_ids in sorted(by_pair.items()):
        if len(decision_ids) < minimum_repeats:
            continue
        result.append(
            {
                "type": "review-policy",
                "recommended_action": recommended,
                "human_action": human,
                "count": len(decision_ids),
                "evidence_decision_ids": decision_ids,
                "proposal": "Review the decision rule, threshold, and question schema for this repeated override. Do not apply automatically.",
            }
        )
    return {"summary": summary, "proposals": result}


def fork_summary(path: str | Path) -> dict[str, Any]:
    """How many forks each decision type saw, how many ran in code, and who answered them."""

    by_type: dict[str, dict[str, Any]] = {}
    for row in HistoryStore(path).iter_records():
        if row.get("kind") != "decision":
            continue
        decision = decision_of(row)
        bucket = by_type.setdefault(
            _name(decision, "decision_type"),
            {"forks": 0, "sharp": 0, "split": 0, "confidence_sum": 0.0, "backends": Counter()},
        )
        # Records written before the fork field existed count as neither.
        fork = decision.get("fork")
        bucket["forks"] += 1
        if fork in ("sharp", "split"):
            bucket[fork] += 1
        confidence = number(decision.get("confidence"))
        bucket["confidence_sum"] += confidence if 0.0 <= confidence <= 1.0 else 0.0
        bucket["backends"][_name(decision, "backend")] += 1
    for bucket in by_type.values():
        bucket["mean_confidence"] = round(bucket.pop("confidence_sum") / bucket["forks"], 4)
        bucket["sharp_rate"] = round(bucket["sharp"] / bucket["forks"], 4)
        bucket["backends"] = dict(bucket["backends"])
    total = sum(bucket["forks"] for bucket in by_type.values())
    sharp = sum(bucket["sharp"] for bucket in by_type.values())
    split = sum(bucket["split"] for bucket in by_type.values())
    return {"forks": total, "sharp": sharp, "split": split, "by_type": dict(sorted(by_type.items()))}
