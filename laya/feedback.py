"""Evidence-backed summaries for improving policies without auto-editing skills."""

from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .history import HistoryStore


def feedback(path: str | Path, *, minimum_repeats: int = 3) -> dict[str, Any]:
    """Build both reports from one scan. Overrides can precede their decisions."""
    decisions = {}
    overrides = []
    outcomes = Counter()
    for row in HistoryStore(path).iter_records():
        kind = row.get("kind")
        if kind == "decision":
            decision = row.get("decision", {})
            decisions[row.get("decision_id")] = (decision.get("action", "unknown"), decision.get("decision_type", "unknown"))
        elif kind == "human-override":
            overrides.append((row.get("decision_id"), row.get("human_action", "unknown")))
        elif kind == "outcome":
            outcomes[row.get("outcome", "unknown")] += 1

    by_type: defaultdict[str, Counter[str]] = defaultdict(Counter)
    by_pair: defaultdict[tuple[str, str], list[str]] = defaultdict(list)
    for decision_id, human in overrides:
        action, decision_type = decisions.get(decision_id, ("unknown", "unknown"))
        by_type[decision_type][human] += 1
        by_pair[action, human].append(str(decision_id))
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


def analyze(path: str | Path) -> dict[str, Any]:
    return feedback(path)["summary"]


def proposals(path: str | Path, *, minimum_repeats: int = 3) -> list[dict[str, Any]]:
    return feedback(path, minimum_repeats=minimum_repeats)["proposals"]


def fork_summary(path: str | Path) -> dict[str, Any]:
    """How many forks each decision type saw, how many ran in code, and who answered them."""

    by_type: dict[str, dict[str, Any]] = {}
    for row in HistoryStore(path).iter_records():
        if row.get("kind") != "decision":
            continue
        decision = row.get("decision", {})
        bucket = by_type.setdefault(
            decision.get("decision_type", "unknown"),
            {"forks": 0, "sharp": 0, "split": 0, "confidence_sum": 0.0, "backends": Counter()},
        )
        # Records written before the fork field existed count as neither.
        fork = decision.get("fork")
        bucket["forks"] += 1
        if fork in ("sharp", "split"):
            bucket[fork] += 1
        bucket["confidence_sum"] += float(decision.get("confidence", 0.0) or 0.0)
        bucket["backends"][decision.get("backend", "unknown")] += 1
    for bucket in by_type.values():
        bucket["mean_confidence"] = round(bucket.pop("confidence_sum") / bucket["forks"], 4)
        bucket["sharp_rate"] = round(bucket["sharp"] / bucket["forks"], 4)
        bucket["backends"] = dict(bucket["backends"])
    total = sum(bucket["forks"] for bucket in by_type.values())
    sharp = sum(bucket["sharp"] for bucket in by_type.values())
    split = sum(bucket["split"] for bucket in by_type.values())
    return {"forks": total, "sharp": sharp, "split": split, "by_type": dict(sorted(by_type.items()))}
