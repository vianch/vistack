"""The bounded, redacted state a model reads: one decision context, cut to a backend's budget."""

from __future__ import annotations

import json
from typing import Any, Mapping

from .evidence import deciding_entries, judged_evidence
from .redaction import redact, trim_output
from .schema import DecisionContext


# The state budget for a backend that does not declare its own ``max_state_chars``.
MAX_STATE_CHARS = 12000
MIN_OUTPUT_TAIL_CHARS = 200


def payload_of(context: DecisionContext) -> dict[str, Any]:
    criteria = {position: text for position, _, text in judged_evidence(context) if text} if context.decision_type == "verification" else {}
    # A question names an output by its ref, so only the entry that decides the ref carries one.
    current = {position for position, _ in deciding_entries(context)}
    return {
        "decision_type": context.decision_type,
        "task": context.task,
        "playbook": context.playbook,
        "current_state": context.current_state,
        "evidence": [
            {
                key: value
                for key, value in (
                    ("kind", item.kind),
                    ("ref", item.ref),
                    ("summary", item.summary),
                    ("criterion", criteria.get(position, item.criterion)),
                    ("status", item.status),
                    ("output", item.output if position in current else None),
                )
                if value
            }
            for position, item in enumerate(context.evidence)
        ],
        "constraints": context.constraints,
        "history": list(context.history[-3:]),
        "available_actions": list(context.available_actions),
    }


def _values(state: Any, path: str) -> list[Any]:
    found = [state]
    for part in path.replace("[]", ".[]").split("."):
        step: list[Any] = []
        for value in found:
            if part == "[]":
                step.extend(value if isinstance(value, list) else [])
            elif isinstance(value, Mapping) and part in value:
                step.append(value[part])
        found = step
    return found


def present(state: Mapping[str, Any], path: str) -> bool:
    return any(value not in (None, "", [], {}) for value in _values(state, path))


def size_of(value: Any) -> int:
    return len(json.dumps(value, sort_keys=True, ensure_ascii=False))


def _with_output_tails(state: dict[str, Any], outputs: list[str | None], max_chars: int, *, drop_last_outputs: bool = False) -> dict[str, Any]:
    outputs = list(outputs)
    while True:
        count = sum(1 for output in outputs if output)
        if not count:
            return state
        share = max(MIN_OUTPUT_TAIL_CHARS, (max_chars - size_of(state)) // count)
        while True:
            fitted = {
                **state,
                "evidence": [{**entry, "output": trim_output(output, max_chars=share)} if output else entry for entry, output in zip(state["evidence"], outputs)],
            }
            if size_of(fitted) <= max_chars:
                return fitted
            if share == MIN_OUTPUT_TAIL_CHARS:
                break
            share = max(MIN_OUTPUT_TAIL_CHARS, share * 3 // 4)
        if not drop_last_outputs:
            return fitted
        outputs[max(index for index, output in enumerate(outputs) if output)] = None


def state_for_laya(context: DecisionContext, *, max_chars: int = MAX_STATE_CHARS) -> dict[str, Any]:
    """Build a bounded state payload; avoid sending whole ledgers or secrets to the model."""

    payload = redact(payload_of(context), names=context.names)
    if size_of(payload) <= max_chars:
        return payload
    # Shorten long strings first; the acceptance criteria and state flags drive the answer
    # and the safety gates, so they survive before whole sections are dropped. Shortening keeps
    # the head of a string, so evidence output, whose verdict is at its end, is cut separately.
    outputs = [entry.get("output") for entry in payload["evidence"]]
    bare = {**payload, "evidence": [{key: value for key, value in entry.items() if key != "output"} for entry in payload["evidence"]]}
    shortened = _with_output_tails(redact(bare, max_string=400, names=context.names), outputs, max_chars)
    if size_of(shortened) <= max_chars:
        return shortened
    keep_state = ("phase", "status", "blockers", "stalled", "attempts", "dependencies_satisfied", "next_action")
    judged = {position: text for position, _, text in judged_evidence(context) if text} if context.decision_type == "verification" else {}
    smallest = redact(
        {
            "decision_type": context.decision_type,
            "task": {
                key: context.task.get(key)
                for key in ("title", "request", "acceptance_criteria", "finish_condition", "estimated_changed_lines", "file_summaries")
                if context.task.get(key) is not None
            },
            "playbook": context.playbook,
            "current_state": {key: context.current_state.get(key) for key in keep_state if key in context.current_state},
            "evidence": [
                {"kind": item.kind, "ref": item.ref, **({"criterion": judged[position]} if position in judged else {})}
                for position, item in enumerate(context.evidence[:20])
            ],
            "constraints": context.constraints,
            "available_actions": list(context.available_actions),
        },
        max_string=200,
        names=context.names,
    )
    tails = [item.output if position in judged else None for position, item in enumerate(context.evidence[:20])]
    return _with_output_tails(smallest, tails, max_chars, drop_last_outputs=True)
