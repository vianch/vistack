"""Deterministic viStack policy used as the baseline and safety fallback.

``POLICIES`` names the one function that answers each decision type.
"""

from __future__ import annotations

from typing import Callable, Mapping

from . import policy_planning as planning, policy_running as running
from .draft import TIER_FLAGS, PolicyDraft, irreversible, option_descriptions
from .evidence import assess_evidence, evidence_refs, judged_evidence, verification_sufficient
from .model_selection import select_model
from .routing import CLASS_SIGNALS, Classification, score_classes, select_playbook
from .schema import DecisionContext
from .seat_model import select_seat


__all__ = [
    "CLASS_SIGNALS",
    "POLICIES",
    "TIER_FLAGS",
    "Classification",
    "PolicyDraft",
    "assess_evidence",
    "evaluate",
    "evidence_refs",
    "irreversible",
    "judged_evidence",
    "option_descriptions",
    "score_classes",
    "select_playbook",
    "verification_sufficient",
]

POLICIES: Mapping[str, Callable[[DecisionContext], PolicyDraft]] = {
    "intake-analysis": planning.intake,
    "grooming": planning.grooming,
    "playbook-selection": planning.playbook,
    "decomposition": planning.decomposition,
    "tier-selection": planning.tier,
    "model-selection": select_model,
    "dispatch-readiness": running.dispatch,
    "runtime-progress": running.progress,
    "verification": running.verification,
    "skill-improvement": running.skill_change,
    "tool-selection": running.tool,
    "file-selection": running.file,
    "seat-model": select_seat,
}


def evaluate(context: DecisionContext) -> PolicyDraft:
    """Evaluate a context without importing a model adapter or making external calls."""

    policy = POLICIES.get(context.decision_type)
    if policy is None:
        raise ValueError(f"unknown decision type {context.decision_type!r}")
    return policy(context)
