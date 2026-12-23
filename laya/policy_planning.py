"""Policies for the forks before work starts: intake, grooming, routing, slicing, and the tier."""

from __future__ import annotations

import re
from typing import Any, Mapping

from .draft import (
    COMPLEX_WORK,
    MECHANICAL_WORK,
    TIER_FLAGS,
    PolicyDraft,
    acceptance_criteria,
    first_int,
    has_finish_condition,
    items_of,
    recommend,
    request_text,
)
from .routing import route, runner_up_alternative, score_classes, signal_phrase
from .schema import TIER_ROLES, DecisionContext
from .slice import NOT_A_SLICE, slice_like


MAX_CHANGED_LINES = 500
_NEEDS_DECISION = re.compile(r"\b(?:product decision|choose between|ambiguous|tbd|to be decided|undecided)\b|\beither\b.{1,80}\bor\b")
_SPLIT = re.compile(r"\b(?:split|decompose)\b")
_INDEPENDENT = re.compile(r"\b(?:independent|separate directories|parallel(?:ize)?|disjoint)\b")


def _slice_conflicts(context: DecisionContext) -> list[str]:
    slices = context.task.get("slices")
    if not isinstance(slices, (list, tuple)):
        return []
    owners: dict[str, int] = {}
    shared: set[str] = set()
    for item in slices:
        if not isinstance(item, Mapping):
            continue
        for path in items_of(item.get("files") or item.get("writable_files")):
            owners[str(path)] = owners.get(str(path), 0) + 1
            if owners[str(path)] > 1:
                shared.add(str(path))
    return sorted(shared)


def _slice_dependencies(context: DecisionContext) -> bool:
    slices = context.task.get("slices")
    if not isinstance(slices, (list, tuple)):
        return False
    return any(isinstance(item, Mapping) and items_of(item.get("depends_on") or item.get("dependencies")) for item in slices)


def _tier_outputs(base: Mapping[str, Any], tier: str) -> dict[str, Any]:
    return {**base, "tier": tier, "role": TIER_ROLES[tier]}


def intake(context: DecisionContext) -> PolicyDraft:
    criteria = acceptance_criteria(context)
    classification = score_classes(context)
    label = classification.label
    if not request_text(context):
        return recommend(
            action="clarify",
            confidence=0.99,
            rationale="No request text was provided.",
            required=("a one-sentence request",),
            outputs={"classification": "unclear", "readiness": "needs-clarification"},
        )
    if label == "unclear":
        return recommend(
            action="clarify",
            confidence=0.77,
            rationale="The request does not match a single known task class.",
            risks=("Routing before classification can select the wrong playbook.",),
            required=("task type or an investigation goal",),
            alternatives=(("investigate", "Use investigation when the user wants understanding."),),
            outputs={"classification": label, "readiness": "needs-clarification", "signals": {}},
            probabilities=classification.probabilities(),
        )
    if label == "investigation" and not criteria:
        return recommend(
            action="investigate",
            confidence=classification.confidence,
            rationale=f"{signal_phrase(classification)} Repository facts come before a ticket.",
            required=("a question the investigation must answer",),
            alternatives=(("ready-for-grooming", "Groom instead when the user already wants a code change."),),
            outputs={"classification": label, "readiness": "needs-investigation", "signals": dict(classification.signals)},
            probabilities=classification.probabilities(),
        )
    ready = bool(criteria) and has_finish_condition(context)
    return recommend(
        action="ready-for-implementation" if ready else "ready-for-grooming",
        confidence=0.86 if ready else 0.74,
        rationale=signal_phrase(classification),
        risks=() if criteria else ("Acceptance criteria are not yet explicit.",),
        required=() if ready else tuple(
            item for item, present in (("acceptance criteria", criteria), ("a finish condition", has_finish_condition(context))) if not present
        ),
        alternatives=(("investigate", "Use investigation if repository facts are still unknown."),) + runner_up_alternative(classification),
        conditions=("Change to clarify if the acceptance criteria alter a public contract.",),
        outputs={"classification": label, "readiness": "ready" if ready else "needs-grooming", "signals": dict(classification.signals)},
        probabilities=classification.probabilities(),
    )


def grooming(context: DecisionContext) -> PolicyDraft:
    criteria = acceptance_criteria(context)
    request = request_text(context).lower()
    missing: list[str] = []
    if not request:
        missing.append("request summary")
    if not criteria:
        missing.append("acceptance criteria")
    if not has_finish_condition(context):
        missing.append("finish condition")
    if missing:
        return recommend(
            action="needs-information",
            confidence=0.98,
            rationale=f"The ticket is missing required readiness fields: {', '.join(missing)}.",
            risks=("Dispatching without a finish predicate makes completion unverifiable.",),
            required=tuple(missing),
            outputs={"missing": missing, "ready": False},
        )
    open_questions = items_of(context.task.get("open_questions"))
    decision_text = " ".join([request, *(str(item).lower() for item in criteria)])
    decision_match = _NEEDS_DECISION.search(decision_text)
    if open_questions or decision_match:
        cause = f"{len(open_questions)} open question(s) are recorded" if open_questions else f"the ticket says {decision_match.group()!r}"
        return recommend(
            action="needs-decision",
            confidence=0.9,
            rationale=f"The ticket contains an unresolved behavior choice: {cause}.",
            risks=("Choosing one reading would create an unapproved public contract.",),
            required=("a human decision recorded in the ticket",),
            outputs={"missing": [], "ready": False, "open_questions": open_questions},
        )
    parallel = bool(context.constraints.get("parallelizable")) or bool(_INDEPENDENT.search(request))
    estimated = first_int(context.task.get("estimated_changed_lines"))
    too_large = estimated is not None and estimated > MAX_CHANGED_LINES
    split = len(criteria) > 4 or bool(_SPLIT.search(request)) or too_large
    if split:
        reason = (
            f"the estimate of {estimated} changed lines exceeds {MAX_CHANGED_LINES}" if too_large
            else f"{len(criteria)} acceptance criteria exceed one reviewable concern" if len(criteria) > 4
            else "the request asks for decomposition"
        )
        rationale = f"The ticket is specified, but {reason}."
    else:
        rationale = "The ticket has a request, explicit acceptance criteria, and a finish condition."
    return recommend(
        action="split" if split else "ready",
        confidence=0.8,
        rationale=rationale,
        risks=("File ownership is still required before parallel dispatch.",) if parallel else (),
        required=("file-level ownership and a conflict matrix",) if parallel else (),
        alternatives=(("ready", "Keep the unit intact when splitting would not add an independent check."),) if split else (),
        outputs={"missing": [], "ready": not split, "parallel_candidate": parallel},
    )


def playbook(context: DecisionContext) -> PolicyDraft:
    playbook, confidence, rationale, classification, source = route(context)
    alternatives = [item for item in runner_up_alternative(classification) if item[0] != playbook]
    if playbook != "intake" and not acceptance_criteria(context):
        alternatives.append(("intake", "Use intake when the ticket has not passed readiness."))
    probabilities = classification.probabilities() if playbook == classification.label else {playbook: confidence}
    return recommend(
        action=playbook,
        confidence=confidence,
        rationale=rationale,
        risks=("The router must validate this recommendation against the route table.",),
        required=("the matched playbook's finish predicate",),
        alternatives=tuple(alternatives),
        conditions=("Change route when the request adds a different finish condition.",),
        outputs={
            "classification": classification.label,
            "playbook": playbook,
            "route_source": source,
            "signals": dict(classification.signals),
        },
        probabilities=probabilities,
    )


def decomposition(context: DecisionContext) -> PolicyDraft:
    request = request_text(context).lower()
    files = items_of(context.task.get("files") or context.task.get("touched_files"))
    shared = [str(item) for item in items_of(context.task.get("shared_files") or context.task.get("conflicts"))] + _slice_conflicts(context)
    shared = list(dict.fromkeys(shared))
    dependencies = items_of(context.task.get("dependencies")) or _slice_dependencies(context)
    estimated = first_int(context.task.get("estimated_changed_lines"))
    base = {"estimated_files": len(files), "shared_files": shared, "estimated_changed_lines": estimated}
    if estimated is not None and estimated > MAX_CHANGED_LINES:
        return recommend(
            action="split",
            confidence=0.99,
            rationale=f"The estimate of {estimated} changed lines exceeds the {MAX_CHANGED_LINES}-line slice boundary.",
            risks=("A large slice weakens reviewability and independent verification.",),
            required=("slice list, file ownership, and conflict matrix",),
            outputs={**base, "parallelizable": False, "shared_file_conflict": bool(shared)},
        )
    if shared:
        return recommend(
            action="sequence",
            confidence=0.95,
            rationale=f"Candidate slices share writable files ({', '.join(shared[:5])}), so they must be serialized.",
            risks=("Concurrent writers could corrupt the shared file.",),
            required=("a conflict matrix naming the shared files",),
            alternatives=(("parallelize", "Use only after file ownership becomes disjoint."),),
            outputs={**base, "parallelizable": False, "shared_file_conflict": True},
        )
    if dependencies:
        return recommend(
            action="sequence",
            confidence=0.92,
            rationale="A slice declares a dependency on earlier output, so the slices run in order.",
            risks=("Parallel dispatch would start a lane before its input exists.",),
            required=("the dependency order in the wave schedule",),
            alternatives=(("parallelize", "Use once no slice reads another slice's output."),),
            outputs={**base, "parallelizable": False, "shared_file_conflict": False, "dependencies": True},
        )
    if _INDEPENDENT.search(request) or (isinstance(context.task.get("slices"), (list, tuple)) and len(context.task["slices"]) > 1):
        return recommend(
            action="parallelize",
            confidence=0.84,
            rationale="The context names independent work with disjoint files and no declared dependency.",
            risks=("Parallelism is safe only with one worktree per slice.",),
            required=("one worktree and one owner per slice", "conflict matrix"),
            alternatives=(("sequence", "Serialize if a later slice reads an earlier output."),),
            outputs={**base, "parallelizable": True, "shared_file_conflict": False},
        )
    return recommend(
        action="single-slice",
        confidence=0.72,
        rationale="No independent boundary, dependency, or shared-file conflict is evidenced.",
        risks=("Re-cut if the implementation grows beyond one independently verifiable concern.",),
        required=("a check that passes without a later slice",),
        alternatives=(("split", "Split only when each part has its own acceptance check."),),
        outputs={**base, "parallelizable": False, "shared_file_conflict": False},
    )


def tier(context: DecisionContext) -> PolicyDraft:
    request = request_text(context).lower()
    complex_terms = sorted({match.group(0) for match in COMPLEX_WORK.finditer(request)})
    mechanical_terms = sorted({match.group(0) for match in MECHANICAL_WORK.finditer(request)})
    flags = [name for name in TIER_FLAGS if context.task.get(name)]
    pattern = bool(context.task.get("pattern"))
    mismatch = bool(context.current_state.get("tier_mismatch"))
    base = {
        "complex_signals": complex_terms,
        "flags": flags,
        "mechanical_signals": mechanical_terms,
        "pattern": pattern,
        "tier_mismatch": mismatch,
    }
    base["slice_like"] = slice_like(str(context.task.get("request") or ""))
    if mismatch:
        return recommend(
            action="complex",
            confidence=0.99,
            rationale="The mechanical owner reported tier-mismatch, so the slice moves to the complex tier.",
            required=("the tier-mismatch report and its evidence",),
            outputs=_tier_outputs(base, "complex"),
        )
    if flags:
        return recommend(
            action="complex",
            confidence=0.95,
            rationale=f"The slice is flagged {', '.join(flags)}.",
            risks=("A contract, data-shape, or boundary change needs design judgment, not a pattern copy.",),
            outputs=_tier_outputs(base, "complex"),
        )
    if not base["slice_like"]:
        return recommend(
            action="complex",
            confidence=0.6,
            rationale=NOT_A_SLICE,
            outputs=_tier_outputs(base, "complex"),
        )
    if complex_terms and pattern:
        return recommend(
            action="complex",
            confidence=0.9,
            rationale=f"The request names complex-tier work ({', '.join(repr(term) for term in complex_terms[:3])}).",
            risks=("A mechanical owner would copy a pattern where the slice needs a design decision.",),
            alternatives=(("mechanical", "Use only when the named work follows an existing pattern unchanged."),),
            outputs=_tier_outputs(base, "complex"),
        )
    if mechanical_terms and pattern:
        return recommend(
            action="mechanical",
            confidence=0.9,
            rationale=f"The request is mechanical work ({', '.join(repr(term) for term in mechanical_terms[:3])}) that follows a named pattern.",
            conditions=("Report tier-mismatch if the slice turns out to change a contract or data shape.",),
            outputs=_tier_outputs(base, "mechanical"),
        )
    if pattern:
        return recommend(
            action="mechanical",
            confidence=0.8,
            rationale="The slice follows a named pattern and names no complex-tier work.",
            alternatives=(("complex", "Use if the named pattern does not cover the whole slice."),),
            conditions=("Report tier-mismatch if the slice turns out to change a contract or data shape.",),
            outputs=_tier_outputs(base, "mechanical"),
        )
    if complex_terms:
        return recommend(
            action="complex",
            confidence=0.6,
            rationale=f"The request names complex-tier work ({', '.join(repr(term) for term in complex_terms[:3])}) in its text only; a model may confirm it, and none may lower it.",
            risks=("A mechanical owner would copy a pattern where the slice needs a design decision.",),
            alternatives=(("mechanical", "Use only when the named work follows an existing pattern unchanged."),),
            outputs=_tier_outputs(base, "complex"),
        )
    if mechanical_terms:
        return recommend(
            action="mechanical",
            confidence=0.6,
            rationale=f"The request is mechanical work ({', '.join(repr(term) for term in mechanical_terms[:3])}), but no pattern is named.",
            required=("the pattern to follow, as file:line",),
            alternatives=(("complex", "Use if no existing file shows the pattern."),),
            outputs=_tier_outputs(base, "mechanical"),
        )
    return recommend(
        action="complex",
        confidence=0.6,
        rationale="No pattern or mechanical signal is evidenced; an unclear tier is complex.",
        required=("the pattern to follow, or the reason none exists",),
        alternatives=(("mechanical", "Use once a named pattern covers the whole slice."),),
        outputs=_tier_outputs(base, "complex"),
    )
