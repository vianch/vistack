"""The policy's answer, and how every policy reads a context.

This module imports only the schema, so the routing, evidence, and per-type policies can share it.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping

from .schema import DecisionContext


TIER_FLAGS = ("changes_data_shape", "changes_public_contract", "crosses_boundary")
# Tier signals decide which implementer owns a slice. Complex terms win over mechanical ones,
# and a request with neither stays complex at a confidence below the refinement threshold.
COMPLEX_WORK = re.compile(
    r"\b(?:concurren(?:t|cy)|race conditions?|deadlocks?|locking|auth(?:entication|orization)?|"
    r"(?:auth|access|refresh) tokens?|permissions?|payments?|billing|refunds?|money|currency|"
    r"migrations?|schema|data (?:shape|model)|public (?:api|contract)|breaking change|hot path|"
    r"latency|performance|security|encryption)\b"
)
MECHANICAL_WORK = re.compile(
    r"\b(?:rename|repetitive|boilerplate|utils?|utilit(?:y|ies)|helpers?|unit tests?|add tests?|"
    r"test coverage|typos?|copy change|lint(?:ing)?|formatting|constants?)\b"
)
_IRREVERSIBLE = re.compile(
    r"\b(?:merge|force[- ]push|history rewrite|rewrite history|deploy(?: to)? prod(?:uction)?|production deploy|"
    r"drop (?:table|database)|delete (?:data|rows|records|the database)|rotate (?:the )?secrets?|secret rotation|"
    r"shared[- ]environment migration|major (?:version )?bump)\b"
)


@dataclass(frozen=True)
class PolicyDraft:
    action: str
    confidence: float
    rationale: str
    risks: tuple[str, ...]
    required_evidence: tuple[str, ...]
    alternatives: tuple[tuple[str, str], ...]
    change_conditions: tuple[str, ...]
    outputs: Mapping[str, Any]
    probabilities: Mapping[str, float]


def recommend(
    *,
    action: str,
    confidence: float,
    rationale: str,
    risks: tuple[str, ...] = (),
    required: tuple[str, ...] = (),
    alternatives: tuple[tuple[str, str], ...] = (),
    conditions: tuple[str, ...] = (),
    outputs: Mapping[str, Any] | None = None,
    probabilities: Mapping[str, float] | None = None,
) -> PolicyDraft:
    return PolicyDraft(
        action=action,
        confidence=confidence,
        rationale=rationale,
        risks=risks,
        required_evidence=required,
        alternatives=alternatives,
        change_conditions=conditions,
        outputs=outputs or {},
        probabilities=dict(probabilities) if probabilities else {action: confidence},
    )


def observed_text(value: Any) -> list[str]:
    if isinstance(value, Mapping):
        return [item for child in value.values() for item in observed_text(child)]
    if isinstance(value, (list, tuple)):
        return [item for child in value for item in observed_text(child)]
    return [] if value is None or isinstance(value, bool) else [str(value)]


def request_text(context: DecisionContext) -> str:
    task = context.task
    values = [task.get(key, "") for key in ("request", "title", "description", "summary")]
    return " ".join(str(value) for value in values if value).strip()


def acceptance_criteria(context: DecisionContext) -> list[Any]:
    value = context.task.get("acceptance_criteria", ())
    if isinstance(value, str):
        return [value] if value.strip() else []
    return [item for item in value if str(item).strip()] if isinstance(value, (list, tuple)) else []


def has_finish_condition(context: DecisionContext) -> bool:
    task = context.task
    return bool(task.get("finish_condition") or task.get("done") or task.get("done_means"))


def first_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    match = re.search(r"\d+", str(value or "").replace(",", ""))
    return int(match.group()) if match else None


def items_of(value: Any) -> list[Any]:
    if isinstance(value, (list, tuple)):
        return list(value)
    if isinstance(value, Mapping):
        return list(value)
    return [value] if value else []


def irreversible(text: str) -> bool:
    return bool(_IRREVERSIBLE.search(text.lower()))


def callers_descriptions(context: DecisionContext, key: str) -> dict[str, str]:
    """The caller's description of each candidate option, empty where there is none. It sits under
    the option's safe name, or under its own in a context built without ``from_dict``."""

    described = context.task.get(key)
    described = described if isinstance(described, Mapping) else {}
    return {item: str(described.get(item) or described.get(context.names[item]) or "") for item in context.available_actions}


def option_descriptions(context: DecisionContext, key: str) -> dict[str, str]:
    """Map each candidate option to the caller's description, or to itself."""

    return {item: text or item for item, text in callers_descriptions(context, key).items()}
