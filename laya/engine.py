"""Decision engine: deterministic policy, a refinement ladder, and safety gates.

The deterministic policy answers every fork first. A sharp answer runs in code without a
model turn. Only a split answer climbs the ladder — Jev when opted in, then Cloudflare Workers
AI when opted in and inside the free daily Neurons, then the local Ollama model — and the first
typed answer that clears the confidence threshold and every safety gate makes the fork sharp.
Anything else stays split and goes back to the main session.
"""

from __future__ import annotations

from dataclasses import replace
import os
import sys
from typing import Any, Mapping
import uuid

from .config import CONSULT_MODES as CONSULT_MODES, FALLBACKS as FALLBACKS, FALSE_VALUES, choice_error, environment_choice
from .draft import PolicyDraft
from .errors import LayaUnavailable
from .gates import requested_actions
from .history import HistoryStore, recorded_id
from .outages import Outages
from .policy import evaluate
from .redaction import scrub_secrets
from .schema import Alternative, Decision, DecisionContext
from .tier_report import UNAVAILABLE, Declined, NearMiss, tally
from .tiers import UnavailableTier, cloudflare_tier, is_on, jev_tier, milliseconds, model_setting, ollama_tier, tolerant, unit_interval


BACKENDS = ("auto", "deterministic", "jev", "cloudflare", "ollama")
# Every refinement tier, best first: ``auto`` makes the first configured one the primary and the
# others follow. Opted-in Jev leads: it settled 7 of 10 labelled split forks, all correctly, at
# about 340 ms. Opted-in Cloudflare answers what Jev leaves, with clef-flash on Workers AI, only
# while the day's free Neurons last (``laya.cloudflare``). The local Ollama model answers the
# rest and everything after the cap, held to its own floor (``laya.ollama_models``); clef-flash
# alone settled 7 of 10 at that floor, none wrongly.
LADDER = ("jev", "cloudflare", "ollama")
# The 2000 ms engine default timed out an earlier 9B decision model 11 times on the
# three-question intake and grooming schemas. clef-flash's warm split forks took at most
# 1.28 s; its load runs outside this timer.
OLLAMA_MIN_TIMEOUT_MS = 8000


class DecisionEngine:
    """A safe advisory decision engine.

    ``backend='auto'`` uses deterministic policy unless an opted-in hosted tier (Jev,
    Cloudflare) or an Ollama model is configured. A single instance keeps its backends and
    their failure counts, which the JSONL server and library callers that make repeated
    decisions reuse.
    """

    def __init__(
        self,
        *,
        backend: str = "auto",
        fallback: str | None = None,
        jev: bool | None = None,
        jev_model: str | None = None,
        cloudflare: bool | None = None,
        cloudflare_timeout_ms: int | None = None,
        ollama_model: str | None = None,
        ollama_url: str | None = None,
        ollama_keep_alive: str | None = None,
        ollama_timeout_ms: int | None = None,
        ollama_min_confidence: float | None = None,
        consult: str | None = None,
        min_confidence: float = 0.65,
        timeout_ms: int = 2000,
        history_path: str | None = None,
        failure_threshold: int = 2,
        cooldown_s: float = 30.0,
        outages: Outages | None = None,
        settings_problem: str | None = None,
        unapproved: Mapping[str, str] | None = None,
    ) -> None:
        if backend not in BACKENDS:
            raise ValueError(f"backend must be one of: {', '.join(BACKENDS)}")
        for error in (choice_error("fallback", fallback), choice_error("consult", consult)):
            if error:
                raise ValueError(error)
        if not 0.0 <= min_confidence <= 1.0:
            raise ValueError("min_confidence must be between 0 and 1")
        if timeout_ms < 0:
            raise ValueError("timeout_ms must be zero or positive")
        if failure_threshold < 1 or cooldown_s < 0:
            raise ValueError("failure_threshold must be positive and cooldown_s zero or positive")
        env_enabled = os.environ.get("VISTACK_LAYA_ENABLED", "").strip().lower()
        # The environment switch is an emergency/CI-safe off switch.  It must
        # win even when a library caller explicitly requested a model backend;
        # otherwise a host-wide disable could be bypassed accidentally.
        disabled = env_enabled in FALSE_VALUES
        problems = [settings_problem]
        if not fallback:
            fallback, problem = environment_choice("fallback")
            problems.append(problem)
        if not consult:
            consult, problem = environment_choice("consult")
            problems.append(problem)
        # Bad settings may hide an off switch, so no tier runs on them; the decision says why.
        self.problem = None if disabled else next((item for item in problems if item), None)
        self.backend_mode = "deterministic" if disabled or self.problem else backend
        # Tiers the project asked for and the user has not approved, each with what to do about it.
        self.unapproved = dict(unapproved or {}) if self.backend_mode == "auto" else {}
        self.fallback_mode = fallback
        # Jev sends the bounded, redacted state to TypeSafe, so it joins the ladder only when
        # asked for: the setting, VISTACK_LAYA_JEV, or --fallback jev. A key alone is not intent.
        self.jev = (is_on(os.environ.get("VISTACK_LAYA_JEV")) if jev is None else jev) or self.fallback_mode == "jev" or backend == "jev"
        self.jev_model = jev_model or os.environ.get("VISTACK_LAYA_JEV_MODEL")
        # Cloudflare also sends the state off the machine, so it joins the same way: the
        # setting, VISTACK_LAYA_CLOUDFLARE, --fallback cloudflare, or --backend cloudflare.
        self.cloudflare = (
            (is_on(os.environ.get("VISTACK_LAYA_CLOUDFLARE")) if cloudflare is None else cloudflare)
            or self.fallback_mode == "cloudflare"
            or backend == "cloudflare"
        )
        self.cloudflare_timeout_ms = cloudflare_timeout_ms
        self.ollama_model = model_setting(ollama_model, "VISTACK_LAYA_OLLAMA_MODEL")
        self.ollama_url = ollama_url or os.environ.get("VISTACK_LAYA_OLLAMA_URL")
        self.ollama_keep_alive = ollama_keep_alive or os.environ.get("VISTACK_LAYA_OLLAMA_KEEP_ALIVE")
        budget, budget_problem = tolerant(milliseconds, ollama_timeout_ms, "VISTACK_LAYA_OLLAMA_TIMEOUT_MS", "ollama_timeout_ms")
        floor, floor_problem = tolerant(unit_interval, ollama_min_confidence, "VISTACK_LAYA_OLLAMA_MIN_CONFIDENCE", "ollama_min_confidence")
        self.ollama_timeout_ms = budget or max(timeout_ms, OLLAMA_MIN_TIMEOUT_MS)
        self.ollama_min_confidence = floor
        self.ollama_problem = budget_problem or floor_problem
        self.consult = consult or "split"
        self.min_confidence = min_confidence
        self.timeout_ms = timeout_ms
        self.history = HistoryStore(history_path) if history_path else None
        # A backend that keeps failing is skipped for ``cooldown_s``, so an outage does not cost a
        # connect or inference timeout on every request.
        self.failure_threshold = failure_threshold
        self.cooldown_s = cooldown_s
        self.outages = outages or Outages()
        self._warned: set[str] = set()
        if self.problem:
            self._warn(self.problem)
        self._backend_name, self._backend = self._make_backend(self.backend_mode)
        self._fallbacks = self._make_fallbacks(self._backend_name) if self._backend_name else []

    def _warn(self, message: str) -> None:
        if message not in self._warned:
            self._warned.add(message)
            print(f"vistack-decision: {message}", file=sys.stderr)

    def _configured(self, mode: str) -> bool:
        if mode == "jev":
            return self.jev
        if mode == "cloudflare":
            return self.cloudflare
        return bool(self.ollama_model)

    def _make_backend(self, mode: str) -> tuple[str | None, Any]:
        if mode == "deterministic":
            return None, None
        if mode == "auto":
            configured = [tier for tier in LADDER if self._configured(tier)]
            if not configured:
                return None, None
            mode = configured[0]
        if mode == "ollama" and not self.ollama_model:
            raise ValueError("ollama backend requires --ollama-model or VISTACK_LAYA_OLLAMA_MODEL")
        return self._tier(mode)

    def _tier(self, mode: str) -> tuple[str, Any]:
        """Ollama and Cloudflare are named for their model, so history and the ladder show
        ``ollama:clef-flash`` and ``cloudflare:clef-flash``."""

        if mode == "jev":
            return "jev", jev_tier(model=self.jev_model, timeout_ms=self.timeout_ms)
        if mode == "cloudflare":
            from .cloudflare import BODY_MODEL

            return f"cloudflare:{BODY_MODEL}", cloudflare_tier(timeout_ms=self.cloudflare_timeout_ms)
        if self.ollama_problem:
            return f"ollama:{self.ollama_model}", UnavailableTier(self.ollama_problem)
        backend = ollama_tier(
            self.ollama_model or "",
            url=self.ollama_url,
            keep_alive=self.ollama_keep_alive,
            timeout_ms=self.ollama_timeout_ms,
            min_confidence=self.ollama_min_confidence,
        )
        return f"ollama:{self.ollama_model}", backend

    def _make_fallbacks(self, primary_name: str | None) -> list[tuple[str, Any]]:
        """Every configured tier after the primary, in ``LADDER`` order."""

        if self.fallback_mode == "none":
            return []
        tiers = (self._tier(mode) for mode in LADDER if self._configured(mode))
        return [tier for tier in tiers if tier[0] != primary_name]

    def ladder(self) -> list[tuple[str, Any]]:
        """The refinement tiers a split fork climbs, in order."""

        if self._backend is None or self._backend_name is None:
            return []
        return [(self._backend_name, self._backend), *self._fallbacks]

    def _decision(
        self,
        context: DecisionContext,
        draft: PolicyDraft,
        *,
        backend: str,
        fallback_used: bool,
        fallback_reason: str | None,
        decision_id: str,
        fork: str,
    ) -> Decision:
        decision = Decision(
            decision_id=decision_id,
            decision_type=context.decision_type,
            action=draft.action,
            confidence=round(float(draft.confidence), 4),
            rationale=draft.rationale,
            evidence_considered=tuple(item.ref for item in context.evidence),
            risks=tuple(draft.risks),
            required_evidence=tuple(draft.required_evidence),
            alternatives=tuple(Alternative(action=item[0], reason=item[1]) for item in draft.alternatives),
            change_conditions=tuple(draft.change_conditions),
            outputs=draft.outputs,
            probabilities=draft.probabilities,
            backend=backend,
            fallback_used=fallback_used,
            fallback_reason=fallback_reason,
            fork=fork,
            names=context.names,
        )
        decision.validate(available_actions=requested_actions(context))
        return decision

    def _fallback(
        self,
        context: DecisionContext,
        draft: PolicyDraft,
        *,
        reason: str,
        decision_id: str,
        near_misses: tuple[NearMiss, ...] = (),
        declined: Declined | None = None,
    ) -> Decision:
        outputs = {**dict(draft.outputs), "fallback": True, **tally(draft.action, near_misses)}
        if declined is not None:
            outputs.update(declined.outputs(context.decision_type))
        fallback_draft = replace(draft, outputs=outputs)
        return self._decision(
            context,
            fallback_draft,
            backend="deterministic-fallback",
            fallback_used=True,
            fallback_reason=reason,
            decision_id=decision_id,
            fork="split",
        )

    def warm(self) -> None:
        """Load configured local models before the first request; failures stay fallbackable."""

        for _, backend in self.ladder():
            warm = getattr(backend, "warm", None)
            if callable(warm):
                try:
                    warm()
                except LayaUnavailable:
                    continue

    def _climb(self, context: DecisionContext, baseline: PolicyDraft, ladder: list[tuple[str, Any]]) -> Any:
        from .climb import Climb

        return Climb(
            context,
            baseline,
            ladder,
            min_confidence=self.min_confidence,
            timeout_ms=self.timeout_ms,
            outages=self.outages,
            failure_threshold=self.failure_threshold,
            cooldown_s=self.cooldown_s,
        )

    def decide(
        self,
        context: DecisionContext | Mapping[str, Any],
        *,
        decision_type: str | None = None,
        request_id: str | None = None,
    ) -> Decision:
        ctx = context if isinstance(context, DecisionContext) else DecisionContext.from_dict(context, decision_type=decision_type)
        decision_id = recorded_id(request_id) if request_id else f"dec_{uuid.uuid4().hex}"
        baseline = evaluate(ctx)
        sharp = baseline.confidence >= self.min_confidence
        ladder = [] if baseline.outputs.get("slice_like") is False else self.ladder()
        waiting: list[str] = []
        if not sharp and baseline.outputs.get("slice_like") is not False:
            asked = {name.split(":")[0] for name, _ in ladder}
            waiting = [f"{tier} {UNAVAILABLE}: {why}" for tier, why in self.unapproved.items() if tier not in asked]
        final: Decision
        if sharp or not ladder:
            # A sharp fork runs in code without a model turn. ``consult=always`` still asks the
            # ladder so history can compare the policy with a model, but never applies the answer.
            draft = baseline
            if sharp and ladder and self.consult == "always":
                draft = replace(baseline, outputs={**dict(baseline.outputs), "model_opinion": self._climb(ctx, baseline, ladder).opinion()})
            final = self._decision(
                ctx,
                draft,
                backend="deterministic",
                fallback_used=self.problem is not None or bool(waiting),
                fallback_reason=f"settings: {self.problem}" if self.problem else "; ".join(waiting) or None,
                decision_id=decision_id,
                fork="sharp" if sharp else "split",
            )
        else:
            settled = self._climb(ctx, baseline, ladder).settle()
            reason = "; ".join([*settled.errors, *waiting])
            if settled.draft is not None and settled.backend is not None:
                final = self._decision(
                    ctx,
                    settled.draft,
                    backend=settled.backend,
                    fallback_used=bool(reason),
                    fallback_reason=reason or None,
                    decision_id=decision_id,
                    fork="sharp",
                )
            else:
                final = self._fallback(
                    ctx, baseline, reason=reason, decision_id=decision_id, near_misses=settled.near_misses, declined=settled.declined
                )
        return self._recorded(final, ctx, generated_id=not request_id)

    def _recorded(self, decision: Decision, context: DecisionContext, *, generated_id: bool) -> Decision:
        """Append the decision to the history. One that cannot be written is still an answer."""

        if self.history is None:
            return decision
        try:
            self.history.append_decision(decision, context, generated_id=generated_id)
        except (OSError, ValueError) as exc:
            message = scrub_secrets(str(exc))
            self._warn(f"the decision history was not written: {message}")
            return replace(decision, outputs={**dict(decision.outputs), "history_error": message})
        return decision
