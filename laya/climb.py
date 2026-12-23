"""One fork's climb up the refinement tiers: ask each, read and gate its answer, and say why it
did not settle the fork."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
import json
from typing import Any, Mapping, NamedTuple

from .answers import Undecided, exit_answer, in_callers_names, model_draft, offered_answers
from .draft import PolicyDraft
from .errors import ContextOverflow, LayaUnavailable, RequestRejected
from .gates import safe_model_draft
from .outages import Outages
from .questions import NoQuestion, questions_for, sent
from .schema import DecisionContext
from .state import MAX_STATE_CHARS
from .tier_report import BELOW_LIMIT, NOT_USED, UNAVAILABLE, Declined, NearMiss, near_miss_note, served_model
from .tiers import floor_of, positive_int, predict_within


# After a context overflow the state is shrunk to the reported window with this headroom,
# since the questions share the window and do not shrink with the state.
OVERFLOW_HEADROOM = 0.85
MIN_STATE_CHARS = 800

Questions = Mapping[str, Mapping[str, Any]]


class Attempt(NamedTuple):
    """One tier's answer: a draft that cleared every gate, an exit, or the reason for neither."""

    draft: PolicyDraft | None = None
    error: str | None = None
    outcome: str = UNAVAILABLE
    near_miss: NearMiss | None = None
    declined: Declined | None = None


class Outcome(NamedTuple):
    draft: PolicyDraft | None
    backend: str | None
    errors: list[str]
    near_misses: tuple[NearMiss, ...] = ()
    declined: Declined | None = None


@dataclass(frozen=True)
class Climb:
    context: DecisionContext
    baseline: PolicyDraft
    ladder: list[tuple[str, Any]]
    min_confidence: float
    timeout_ms: int
    outages: Outages
    failure_threshold: int
    cooldown_s: float
    _states_by_budget: dict[int, tuple[dict[str, Any], dict[str, dict[str, Any]]]] = field(default_factory=dict)

    def _ask(self, backend: Any, questions: Questions) -> tuple[Mapping[str, Any], dict[str, Any]]:
        """Predict on a state sized to the backend's budget, with only the questions that state
        can answer.

        A context overflow is retried once on a state shrunk to the reported window; only a
        failed retry reaches the caller, so an overflow alone never trips the breaker.
        """

        budget = positive_int(getattr(backend, "max_state_chars", None)) or MAX_STATE_CHARS
        if budget not in self._states_by_budget:
            self._states_by_budget[budget] = sent(self.context, questions, max_chars=budget)
        state, asked = self._states_by_budget[budget]

        def answers(state: dict[str, Any], asked: dict[str, dict[str, Any]]) -> Mapping[str, Any]:
            return in_callers_names(offered_answers(predict_within(self.timeout_ms, backend, state, asked), asked), self.context)

        try:
            return answers(state, asked), state
        except ContextOverflow as exc:
            size = len(json.dumps(state, sort_keys=True, ensure_ascii=False))
            ratio = exc.limit_tokens / max(exc.prompt_tokens, 1)
            smaller, asked = sent(self.context, questions, max_chars=max(MIN_STATE_CHARS, int(size * ratio * OVERFLOW_HEADROOM)))
            if smaller == state:
                raise
            return answers(smaller, asked), smaller

    def _consult(self, name: str, backend: Any, questions: Questions) -> tuple[Mapping[str, Any], dict[str, Any]] | str:
        """A tier's answers and the state it read, or why there are none. A tier that keeps
        failing is not asked."""

        held = self.outages.held(name, backend, cooldown_s=self.cooldown_s)
        if held:
            return held
        try:
            found = self._ask(backend, questions)
        except NoQuestion:
            raise
        except Exception as exc:  # An advisory engine must not break orchestration.
            reason = str(exc) or type(exc).__name__
            outage = isinstance(exc, LayaUnavailable) and not isinstance(exc, RequestRejected)
            self.outages.failed(name, backend, reason, threshold=self.failure_threshold, cooldown_s=self.cooldown_s, outage=outage)
            return reason
        self.outages.answered(name, backend)
        return found

    def _attempt(self, name: str, backend: Any, questions: Questions) -> Attempt:
        try:
            found = self._consult(name, backend, questions)
        except NoQuestion as exc:
            return Attempt(error=f"not asked: {exc}")
        if isinstance(found, str):
            return Attempt(error=found)
        raw, state = found
        floor = floor_of(backend)
        threshold = self.min_confidence if floor is None else max(self.min_confidence, floor)
        exited = exit_answer(self.context, raw)
        if exited is not None:
            question, answer, confidence = exited
            if confidence >= threshold:
                return Attempt(declined=Declined(name, question, answer, confidence))
            return Attempt(error=f"{answer!r} to {question} at {confidence:.3f} is below {threshold:.3f}", outcome=BELOW_LIMIT)
        try:
            draft, error = model_draft(self.context, raw, self.baseline, name, state)
        except Exception as exc:
            return Attempt(error=f"malformed typed model output: {exc}")
        if draft is None:
            unoffered = ", ".join(f"{choice!r} to {question}" for question, choice in raw.get("not_offered", {}).items())
            if unoffered:
                return Attempt(error=f"answered {unoffered}, which the question did not offer")
            return Attempt(error=error, outcome=NOT_USED if isinstance(error, Undecided) else UNAVAILABLE)
        served = served_model(raw, backend)
        if served:
            draft = replace(draft, outputs={**dict(draft.outputs), "backend_model": served})
        rejected = safe_model_draft(self.context, self.baseline, draft, threshold)
        if rejected is None:
            return Attempt(draft=draft)
        if draft.confidence < threshold and safe_model_draft(self.context, self.baseline, draft, 0.0) is None:
            miss = NearMiss(name, draft.action, draft.confidence)
            return Attempt(error=f"{rejected}; {near_miss_note(miss, self.baseline.action)}", outcome=BELOW_LIMIT, near_miss=miss)
        return Attempt(error=rejected, outcome=BELOW_LIMIT if rejected.startswith("confidence ") else NOT_USED)

    def settle(self) -> Outcome:
        """Ask each tier in order, up to the first answer that clears every gate or the first
        exit that clears the tier's floor."""

        try:
            questions = questions_for(self.context)
        except NoQuestion as exc:
            return Outcome(None, None, [f"not asked: {exc}"])
        errors: list[str] = []
        near_misses: list[NearMiss] = []
        for name, backend in self.ladder:
            attempt = self._attempt(name, backend, questions)
            if attempt.near_miss is not None:
                near_misses.append(attempt.near_miss)
            if attempt.declined is not None:
                return Outcome(None, None, [*errors, attempt.declined.reason()], tuple(near_misses), attempt.declined)
            draft = attempt.draft
            if draft is not None:
                if draft.action == self.baseline.action:
                    # Two independent reads of the same fork; keep the policy's explanation.
                    draft = replace(
                        draft,
                        confidence=max(draft.confidence, self.baseline.confidence),
                        rationale=f"{self.baseline.rationale} {name} agreed at {draft.confidence:.2f}.",
                    )
                return Outcome(draft, name, errors, tuple(near_misses))
            errors.append(f"{name} {attempt.outcome}: {attempt.error}")
        return Outcome(None, None, errors, tuple(near_misses))

    def opinion(self) -> dict[str, Any]:
        """A model's answer on a sharp fork, recorded for evaluation and never applied."""

        try:
            questions = questions_for(self.context)
        except NoQuestion as exc:
            return {"error": f"not asked: {exc}"}
        errors = []
        for name, backend in self.ladder:
            try:
                found = self._consult(name, backend, questions)
                if isinstance(found, str):
                    errors.append(f"{name}: {found}")
                    continue
                raw, state = found
                exited = exit_answer(self.context, raw)
                if exited is not None:
                    return {"backend": name, "exit": exited[1], "question": exited[0], "confidence": round(exited[2], 4)}
                draft, error = model_draft(self.context, raw, self.baseline, name, state)
            except Exception as exc:
                draft, error = None, str(exc) or type(exc).__name__
            if draft is not None:
                return {
                    "backend": name,
                    "action": draft.action,
                    "confidence": round(float(draft.confidence), 4),
                    "agrees": draft.action == self.baseline.action,
                }
            errors.append(f"{name}: {error}")
        return {"error": "; ".join(errors) or "no refinement backend is configured"}
