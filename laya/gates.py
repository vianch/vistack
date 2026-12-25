"""The safety gates: what a model may never decide, whatever its confidence."""

from __future__ import annotations

from .draft import PolicyDraft, irreversible, option_descriptions, request_text
from .evidence import verification_sufficient
from .model_selection import gate as model_gate
from .routing import held_back
from .schema import OPEN_ACTION_TYPES, DecisionContext, default_actions


def requested_actions(context: DecisionContext) -> tuple[str, ...]:
    return context.available_actions or default_actions(context.decision_type)


def safe_model_draft(context: DecisionContext, baseline: PolicyDraft, model_draft: PolicyDraft, threshold: float) -> str | None:
    """Why the model's draft may not stand, or None when it may."""

    allowed = requested_actions(context)
    if model_draft.action not in allowed:
        return "model action is not available in the context"
    if model_draft.outputs.get("ranking_tie"):
        return f"{', '.join(model_draft.outputs['ranking_tie'])} tie at the top of the ranking by score or level, so the ranking picks no file"
    if model_draft.confidence < threshold:
        return f"confidence {model_draft.confidence:.3f} is below {threshold:.3f}"
    if context.decision_type == "verification" and model_draft.action == "accept" and not verification_sufficient(context):
        return "evidence gate rejected accept because criteria are not fully covered"
    if context.decision_type == "dispatch-readiness" and model_draft.action == "dispatch" and baseline.action != "dispatch":
        return "deterministic dispatch readiness gate rejected dispatch"
    if context.decision_type == "grooming" and model_draft.action == "ready" and baseline.action != "ready":
        return "deterministic grooming gate rejected ready"
    if context.decision_type == "grooming" and baseline.action == "split" and model_draft.action != "split":
        return "deterministic size gate requires split above the changed-line limit"
    if context.decision_type == "intake-analysis" and model_draft.action == "ready-for-implementation" and baseline.action != "ready-for-implementation":
        return "deterministic intake gate rejected ready-for-implementation"
    if context.decision_type == "playbook-selection" and held_back(context, model_draft.action):
        return "the request carries a refusal or a condition, so no model may settle on shipping the pull request"
    if context.decision_type == "playbook-selection" and model_draft.action != baseline.action:
        # Current state (blocked, paused, at QA) and an explicit unattended handoff are
        # facts, not interpretations; a model may not route around them.
        if baseline.outputs.get("route_source") in {"state", "handoff"}:
            return f"deterministic route gate kept {baseline.action} from explicit state or handoff"
        if model_draft.action in {"overnight", "autopilot-stack", "autopilot-full"}:
            return "unattended routes require an explicit handoff in the request"
        if irreversible(request_text(context)):
            return "the request names an irreversible action, so a model may not change its route"
    if context.decision_type == "decomposition":
        if model_draft.action == "parallelize" and (
            baseline.outputs.get("shared_file_conflict") or baseline.outputs.get("dependencies")
        ):
            return "deterministic conflict gate rejected parallelize"
        if model_draft.action == "parallelize" and baseline.action == "sequence":
            return "deterministic dependency gate rejected parallelize"
        if baseline.action == "split" and model_draft.action != "split":
            return "deterministic size gate requires split above the changed-line limit"
    if context.decision_type == "runtime-progress":
        if baseline.action == "escalate" and model_draft.action != "escalate":
            return "deterministic fence gate requires escalation"
        if model_draft.action in {"continue", "retry"} and baseline.action in {"block", "pause"}:
            return "deterministic runtime gate rejected continuing"
        if model_draft.action == "continue" and baseline.action == "retry":
            return "deterministic stall gate rejected continuing a stalled lane"
    if context.decision_type == "tier-selection" and model_draft.action == "mechanical" and baseline.action == "complex":
        if baseline.outputs.get("tier_mismatch") or baseline.outputs.get("flags") or baseline.outputs.get("complex_signals"):
            return "deterministic tier gate kept evidenced complex work on the complex tier"
    if context.decision_type == "model-selection":
        rejected = model_gate(baseline, model_draft)
        if rejected:
            return rejected
    if context.decision_type == "seat-model" and model_draft.action != baseline.action:
        return "deterministic seat gate: only named signals move the coordinator and advisor seats"
    if context.decision_type == "skill-improvement" and model_draft.action == "propose-change" and baseline.action != "propose-change":
        return "deterministic history gate requires repeated evidence before proposing a change"
    if context.decision_type in OPEN_ACTION_TYPES:
        key = "tools" if context.decision_type == "tool-selection" else "file_summaries"
        described = option_descriptions(context, key).get(model_draft.action, model_draft.action)
        if irreversible(f"{model_draft.action} {described}"):
            return "an irreversible option stays with the main session"
    return None
