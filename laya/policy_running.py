"""Policies for the forks while work runs: dispatch, progress, verification, skill changes, and
the open choice among tools or files."""

from __future__ import annotations

import re

from .draft import PolicyDraft, acceptance_criteria, first_int, irreversible, items_of, option_descriptions, recommend, request_text
from .evidence import assess_evidence, evidence_refs, judged_evidence
from .schema import ROLES, DecisionContext


UNBLOCK_ATTEMPT_LIMIT = 20
IDENTICAL_RESULT_LIMIT = 3


def dispatch(context: DecisionContext) -> PolicyDraft:
    criteria = acceptance_criteria(context)
    dependencies = items_of(context.task.get("dependencies"))
    files = context.task.get("writable_files") or context.task.get("files")
    missing = []
    if not context.task.get("brief"):
        missing.append("standalone slice brief")
    if not criteria:
        missing.append("acceptance checks")
    if not context.task.get("verification_command"):
        missing.append("verification command")
    if not files:
        missing.append("writable file list")
    if missing:
        return recommend(
            action="hold",
            confidence=0.99,
            rationale=f"The dispatch brief is incomplete: {', '.join(missing)}.",
            risks=("An incomplete brief causes scope drift and unverifiable completion.",),
            required=tuple(missing),
            outputs={"ready": False, "missing": missing},
        )
    if dependencies and not context.current_state.get("dependencies_satisfied", False):
        return recommend(
            action="serialize",
            confidence=0.94,
            rationale=f"Declared dependencies are not satisfied: {', '.join(str(item) for item in dependencies[:5])}.",
            risks=("Dispatching now would make the lane depend on unfinished work.",),
            required=("evidence that all declared dependencies are satisfied",),
            outputs={"ready": False, "missing": [], "dependencies_satisfied": False},
        )
    if context.task.get("shared_file_conflict"):
        return recommend(
            action="serialize",
            confidence=0.97,
            rationale="The slice has a shared-file conflict with another lane.",
            required=("the predecessor lane's completion evidence",),
            outputs={"ready": False, "missing": [], "dependencies_satisfied": True},
        )
    role = context.task.get("role") if context.task.get("role") in ROLES else "implementer"
    return recommend(
        action="dispatch",
        confidence=0.87,
        rationale="The slice brief, writable files, acceptance checks, and verification command are present.",
        outputs={"ready": True, "missing": [], "role": role},
        conditions=("Hold if the conflict matrix changes before dispatch.",),
    )


def progress(context: DecisionContext) -> PolicyDraft:
    state = context.current_state
    phase = str(state.get("phase", "")).lower()
    blockers = items_of(state.get("blockers"))
    attempts = first_int(state.get("attempts")) or 0
    identical = first_int(state.get("identical_results")) or 0
    next_action = str(state.get("next_action") or "").lower()
    base = {"phase": phase, "attempts": attempts}
    fence: tuple[int, str] | None = None
    if state.get("credentials_missing") or state.get("credentials_expired"):
        fence = (4, "Credentials are missing or expired.")
    elif next_action and irreversible(next_action):
        fence = (3, f"The next action {next_action!r} is irreversible.")
    elif state.get("unblock_exhausted") or attempts >= UNBLOCK_ATTEMPT_LIMIT or identical >= IDENTICAL_RESULT_LIMIT:
        fence = (1, "The bounded unblock loop is exhausted or repeating identical results.")
    elif state.get("contract_ambiguity"):
        fence = (2, "Two interpretations change acceptance criteria or a public contract.")
    if fence:
        return recommend(
            action="escalate",
            confidence=0.97,
            rationale=f"FENCE {fence[0]}: {fence[1]}",
            required=("the fence dossier for the human",),
            outputs={**base, "stalled": bool(state.get("stalled")), "fence": fence[0]},
        )
    if blockers or phase == "blocked":
        return recommend(
            action="block",
            confidence=0.96,
            rationale="The lane has a recorded blocker and cannot silently continue.",
            required=("exact blocker text and the bounded unblock attempt log",),
            alternatives=(("escalate", f"Escalate after {UNBLOCK_ATTEMPT_LIMIT} attempts or {IDENTICAL_RESULT_LIMIT} identical results."),),
            outputs={**base, "stalled": True},
        )
    if state.get("stalled"):
        return recommend(
            action="retry",
            confidence=0.82,
            rationale="The lane is marked stalled without a completed side effect.",
            risks=("Retry only with a distinct hypothesis or route to unblocker.",),
            required=("a new hypothesis and one changed variable",),
            alternatives=(("block", "Route to the unblocker when no distinct hypothesis remains."),),
            outputs={**base, "stalled": True},
        )
    if phase == "paused":
        return recommend(
            action="pause",
            confidence=0.98,
            rationale="The lane is already at a safe paused state.",
            outputs={**base, "stalled": False},
        )
    return recommend(
        action="continue",
        confidence=0.75,
        rationale="The lane has no recorded blocker, stall, or fence condition.",
        required=("a commit, check delta, captured artifact, or completed unit",),
        outputs={**base, "stalled": False},
    )


def verification(context: DecisionContext) -> PolicyDraft:
    assessment = assess_evidence(context)
    outputs = {
        "sufficient": assessment["sufficient"],
        "criteria_count": assessment["criteria_count"],
        "evidence_count": len(evidence_refs(context)),
        "failing_evidence": assessment["failed"],
        "unproven_evidence": [ref for ref, _ in assessment["unproven"]],
        "uncovered_criteria": assessment["uncovered"],
    }
    if assessment["unavailable"]:
        return recommend(
            action="block",
            confidence=0.93,
            rationale=f"The verification target is unavailable: {', '.join(assessment['unavailable'][:3])}.",
            required=("a reachable verification target",),
            outputs=outputs,
        )
    if assessment["failed"]:
        return recommend(
            action="request-evidence",
            confidence=0.97,
            rationale=f"Captured artifacts report failures: {', '.join(assessment['failed'][:3])}.",
            risks=("A failing artifact disproves the criterion it covers.",),
            required=tuple(f"a passing re-run of {ref}" for ref in assessment["failed"][:5]),
            outputs=outputs,
        )
    if assessment["unproven"]:
        return recommend(
            action="request-evidence",
            confidence=0.97,
            rationale=f"Artifacts have no passing result: {', '.join(f'{ref} ({status})' for ref, status in assessment['unproven'][:3])}.",
            risks=("An unfinished, skipped, or cancelled run proves nothing about the criterion it covers.",),
            required=tuple(f"a passing result for {ref}" for ref, _ in assessment["unproven"][:5]),
            outputs=outputs,
        )
    if not assessment["sufficient"]:
        uncovered = assessment["uncovered"]
        return recommend(
            action="request-evidence",
            confidence=0.99,
            rationale=(
                f"Acceptance criteria {', '.join(str(item) for item in uncovered)} have no captured artifact."
                if uncovered
                else "The supplied artifacts do not cover the acceptance criteria."
            ),
            risks=("A green test command alone does not prove behavior not exercised by that test.",),
            required=tuple(f"evidence for acceptance criterion {index}" for index in uncovered) or ("at least one captured artifact",),
            outputs=outputs,
        )
    judged = [item.ref for _, item, _ in judged_evidence(context)]
    if judged:
        return recommend(
            action="request-evidence",
            confidence=0.6,
            rationale=f"{len(judged)} artifact(s) carry captured output and no status, so the output must be read against its criterion.",
            required=tuple(f"a reading of {ref} against its criterion" for ref in judged[:5]),
            outputs={**outputs, "judged_evidence": judged},
        )
    return recommend(
        action="accept",
        confidence=0.79,
        rationale="Each acceptance criterion has a distinct passing artifact of an allowed kind.",
        outputs=outputs,
        conditions=("Reopen verification if an artifact does not assert the named predicate.",),
    )


def skill_change(context: DecisionContext) -> PolicyDraft:
    overrides = first_int(context.current_state.get("human_overrides")) or 0
    repeated = bool(context.current_state.get("repeated_pattern", False))
    if repeated or overrides >= 3:
        return recommend(
            action="propose-change",
            confidence=0.83,
            rationale=f"{'A repeated failure pattern' if repeated else f'{overrides} human overrides'} are recorded.",
            risks=("The proposal must be reviewed and applied explicitly; model output cannot rewrite the skill.",),
            required=("the affected decision IDs and final outcomes",),
            outputs={"override_count": overrides, "repeated_pattern": repeated},
        )
    return recommend(
        action="collect-evidence",
        confidence=0.78,
        rationale="There is not yet enough outcome evidence to change a workflow rule.",
        required=("more decisions with recorded outcomes or overrides",),
        outputs={"override_count": overrides, "repeated_pattern": repeated},
    )


def _named_options(request: str, options: tuple[str, ...], *, basenames: bool = False) -> list[str]:
    text = request.lower()
    named = []
    for option in options:
        forms = {option.lower()}
        if basenames:
            forms.add(option.lower().rsplit("/", 1)[-1])
        if any(re.search(rf"(?<![\w./-]){re.escape(form)}(?![\w/-])", text) for form in forms):
            named.append(option)
    return named


def _open_choice(context: DecisionContext, *, noun: str, key: str, basenames: bool = False) -> PolicyDraft:
    options = context.available_actions
    descriptions = option_descriptions(context, key)
    unsafe = [item for item in options if irreversible(f"{item} {descriptions[item]}")]
    failed = {str(item) for item in items_of(context.current_state.get(f"failed_{noun}s"))}
    uniform = {item: round(1.0 / len(options), 4) for item in options}
    base = {"options": list(options), "irreversible_options": unsafe}
    if len(options) == 1 and not unsafe:
        return recommend(
            action=options[0],
            confidence=0.95,
            rationale=f"Only one {noun} is available.",
            outputs={**base, "signal": "single-option"},
        )
    named = _named_options(request_text(context), options, basenames=basenames)
    if len(named) == 1 and named[0] not in unsafe:
        exact = named[0].lower() in request_text(context).lower()
        return recommend(
            action=named[0],
            confidence=0.95 if exact else 0.88,
            rationale=f"The request names the {noun} {named[0]!r}.",
            outputs={**base, "signal": "named"},
        )
    preferred = [item for item in options if item not in unsafe and not failed & {item, context.names[item]}] or list(options)
    risks = (f"Irreversible {noun}s stay with the main session: {', '.join(unsafe)}.",) if unsafe else ()
    return recommend(
        action=preferred[0],
        confidence=0.5,
        rationale=f"No explicit signal picks one {noun}; the fork layer or the main session chooses.",
        risks=risks,
        required=(f"the {noun} a step needs, from its intent",),
        alternatives=tuple((item, f"Candidate {noun}.") for item in preferred[1:3]),
        outputs={**base, "signal": "none", "failed": sorted(failed)},
        probabilities=uniform,
    )


def tool(context: DecisionContext) -> PolicyDraft:
    return _open_choice(context, noun="tool", key="tools")


def file(context: DecisionContext) -> PolicyDraft:
    return _open_choice(context, noun="file", key="file_summaries", basenames=True)
