"""Typed records shared by the local decision engine and its adapters."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from functools import cached_property
from typing import Any, Mapping

from .redaction import redact, safe_names, trim_output


SCHEMA_VERSION = "1"

DECISION_TYPES = (
    "intake-analysis",
    "grooming",
    "playbook-selection",
    "decomposition",
    "tier-selection",
    "model-selection",
    "dispatch-readiness",
    "runtime-progress",
    "verification",
    "skill-improvement",
    "tool-selection",
    "file-selection",
    "seat-model",
)

# These forks choose among options the caller supplies in ``available_actions``: the tools a
# step may use, or the candidate files it may open. They have no fixed vocabulary.
OPEN_ACTION_TYPES = ("tool-selection", "file-selection")
FORKS = ("sharp", "split")

# Decision models degrade with large option sets (the Laya model card names 20), and confidence
# from 11 or more options measured uncalibrated. Keep each choice at 10 options or fewer, well
# inside Ollama's 2 to 26.
MAX_CHOICE_OPTIONS = 10
PLAYBOOKS = (
    "usage",
    "intake",
    "investigation",
    "feature",
    "bug-fix",
    "refactor",
    "design-implementation",
    "perf-issue",
    "maintenance",
    "crash-hunt",
    "prototype",
    "blocker",
    "pr-stack",
    "qa-verification",
    "autopilot-stack",
    "autopilot-full",
    "overnight",
    "multi-phase-plan",
    "session-pickup",
    "pause-safely",
    "babysit",
    "worktree-cleanup",
    "authoring-skill",
    "automate-me",
    "agent-design",
    "html-report",
    "improve",
)

ROLES = (
    "groomer",
    "analyst",
    "researcher",
    "planner",
    "implementer",
    "senior-implementer",
    "design-implementer",
    "unblocker",
    "pr-author",
    "qa-verifier",
    "health-check",
    "coordinator",
    "design-runner",
    "reviewer",
    "agent-designer",
    "advisor",
    "report-writer",
)

ACTIONS_BY_TYPE = {
    "intake-analysis": (
        "classify",
        "investigate",
        "clarify",
        "ready-for-grooming",
        "ready-for-implementation",
    ),
    "grooming": ("ready", "needs-information", "needs-decision", "split"),
    "playbook-selection": PLAYBOOKS,
    "decomposition": ("single-slice", "sequence", "parallelize", "split"),
    "tier-selection": ("mechanical", "complex"),
    "model-selection": ("keep", "step-up", "step-down"),
    "dispatch-readiness": ("dispatch", "hold", "clarify", "serialize"),
    "runtime-progress": ("continue", "retry", "rescope", "block", "pause", "escalate"),
    "verification": ("accept", "request-evidence", "block", "escalate"),
    "skill-improvement": ("no-change", "collect-evidence", "propose-change"),
    "tool-selection": (),
    "file-selection": (),
    "seat-model": ("opus", "fable-advisor", "fable"),
}

TIER_ROLES = {"mechanical": "implementer", "complex": "senior-implementer"}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class Evidence:
    """An observed input. A model cannot create evidence; callers supply it."""

    kind: str
    ref: str
    summary: str = ""
    criterion: str | None = None
    status: str | None = None
    # An excerpt of a command's output captured after the last change.
    output: str | None = None

    def __post_init__(self) -> None:
        if self.status is not None and not self.status.strip():
            object.__setattr__(self, "status", None)

    @classmethod
    def from_value(cls, value: Any) -> "Evidence":
        if isinstance(value, str):
            return cls(kind="reference", ref=value)
        if not isinstance(value, Mapping):
            raise ValueError("evidence entries must be strings or objects")
        kind = value.get("kind", "reference")
        ref = value.get("ref")
        if not isinstance(kind, str) or not isinstance(ref, str) or not ref:
            raise ValueError("evidence entries require non-empty string kind and ref")
        criterion = value.get("criterion")
        status = value.get("status")
        output = value.get("output")
        return cls(
            kind=kind,
            ref=ref,
            summary=str(value.get("summary", "")),
            criterion=None if criterion is None else str(criterion),
            status=None if status is None else str(status),
            output=(trim_output(str(output)) or None) if output is not None else None,
        )


@dataclass(frozen=True)
class DecisionContext:
    """The bounded, serializable input presented to a decision policy."""

    decision_type: str
    task: Mapping[str, Any] = field(default_factory=dict)
    playbook: str | None = None
    current_state: Mapping[str, Any] = field(default_factory=dict)
    evidence: tuple[Evidence, ...] = ()
    constraints: Mapping[str, Any] = field(default_factory=dict)
    history: tuple[Mapping[str, Any], ...] = ()
    available_actions: tuple[str, ...] = ()
    metadata: Mapping[str, Any] = field(default_factory=dict)
    schema_version: str = SCHEMA_VERSION

    @cached_property
    def names(self) -> dict[str, str]:
        """What each option and evidence ref is called wherever it is sent, printed, or stored. The
        context keeps the caller's own spelling, so an answer names the caller's option."""

        return safe_names([*self.available_actions, *(item.ref for item in self.evidence)])

    @classmethod
    def from_dict(cls, value: Mapping[str, Any], *, decision_type: str | None = None) -> "DecisionContext":
        if not isinstance(value, Mapping):
            raise ValueError("decision context must be a JSON object")
        selected_type = decision_type or value.get("decision_type")
        if selected_type not in DECISION_TYPES:
            raise ValueError(f"decision_type must be one of {', '.join(DECISION_TYPES)}")
        supplied_version = value.get("schema_version", SCHEMA_VERSION)
        if supplied_version != SCHEMA_VERSION:
            raise ValueError(f"unsupported decision context schema_version {supplied_version!r}")
        evidence = tuple(Evidence.from_value(item) for item in value.get("evidence", ()))
        available = value.get("available_actions", ())
        if not isinstance(available, (list, tuple)) or not all(isinstance(item, str) for item in available):
            raise ValueError("available_actions must be a list of strings")
        if selected_type in OPEN_ACTION_TYPES and not available:
            raise ValueError(f"{selected_type} requires the candidate options in available_actions")
        names = safe_names([*available, *(item.ref for item in evidence)])
        return cls(
            decision_type=selected_type,
            task=redact(value.get("task", {}), names=names),
            playbook=value.get("playbook"),
            current_state=redact(value.get("current_state", {}), names=names),
            evidence=evidence,
            constraints=redact(value.get("constraints", {}), names=names),
            history=tuple(redact(item, names=names) for item in value.get("history", ())),
            available_actions=tuple(available),
            metadata=redact(value.get("metadata", {}), names=names),
            schema_version=SCHEMA_VERSION,
        )

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["evidence"] = [asdict(item) for item in self.evidence]
        return redact(result, names=self.names)


@dataclass(frozen=True)
class Alternative:
    action: str
    reason: str


@dataclass(frozen=True)
class Decision:
    """A machine-consumable advisory result. It never authorizes execution."""

    decision_id: str
    decision_type: str
    action: str
    confidence: float
    rationale: str
    evidence_considered: tuple[str, ...]
    risks: tuple[str, ...]
    required_evidence: tuple[str, ...]
    alternatives: tuple[Alternative, ...]
    change_conditions: tuple[str, ...]
    outputs: Mapping[str, Any]
    probabilities: Mapping[str, float]
    backend: str
    fallback_used: bool
    fallback_reason: str | None
    # ``sharp`` runs in code; ``split`` goes back to the main session to decide.
    fork: str = "split"
    created_at: str = field(default_factory=utc_now)
    schema_version: str = SCHEMA_VERSION
    authority: str = "advisory-only"
    # The context's safe names, for ``to_dict``; never printed themselves.
    names: Mapping[str, str] = field(default_factory=dict, compare=False, repr=False)

    def validate(self, *, available_actions: tuple[str, ...] = ()) -> None:
        if self.schema_version != SCHEMA_VERSION:
            raise ValueError(f"unsupported decision schema_version {self.schema_version!r}")
        if self.decision_type not in DECISION_TYPES:
            raise ValueError(f"unknown decision type {self.decision_type!r}")
        if self.decision_type in OPEN_ACTION_TYPES:
            if self.action not in available_actions:
                raise ValueError(f"action {self.action!r} is not one of the supplied options")
        elif self.action not in ACTIONS_BY_TYPE[self.decision_type]:
            raise ValueError(f"action {self.action!r} is not valid for {self.decision_type}")
        if self.fork not in FORKS:
            raise ValueError("fork must be sharp or split")
        if available_actions and self.action not in available_actions:
            raise ValueError(f"action {self.action!r} is not available in this context")
        if not 0.0 <= float(self.confidence) <= 1.0:
            raise ValueError("confidence must be between 0 and 1")
        if self.authority != "advisory-only":
            raise ValueError("decision authority must remain advisory-only")
        for label, probability in self.probabilities.items():
            if not isinstance(label, str) or not 0.0 <= float(probability) <= 1.0:
                raise ValueError("probabilities must map labels to values between 0 and 1")

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        names = result.pop("names")
        result["alternatives"] = [asdict(item) for item in self.alternatives]
        result["evidence_considered"] = list(self.evidence_considered)
        result["risks"] = list(self.risks)
        result["required_evidence"] = list(self.required_evidence)
        result["change_conditions"] = list(self.change_conditions)
        result["probabilities"] = dict(self.probabilities)
        return redact(result, names=names)


def default_actions(decision_type: str) -> tuple[str, ...]:
    if decision_type not in ACTIONS_BY_TYPE:
        raise ValueError(f"unknown decision type {decision_type!r}")
    return tuple(ACTIONS_BY_TYPE[decision_type])
