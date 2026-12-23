"""Reading a model's typed answers: each is checked, clamped, and turned into an action, or into
the reason it cannot be used."""

from __future__ import annotations

import math
from typing import Any, Callable, Mapping, NamedTuple

from .draft import PolicyDraft
from .evidence import judged_evidence
from .model_selection import move_for, resolved as model_outputs
from .questions import ACTION_QUESTION, EXIT_OPTIONS, FILE_LEVELS, file_question, holds_question
from .redaction import output_trimmed
from .schema import ACTIONS_BY_TYPE, OPEN_ACTION_TYPES, TIER_ROLES, DecisionContext
from .state import state_for_laya


NOUL_NO = 0.4
NOUL_YES = 0.6
# Jev reports file scores to two decimals; closer scores are one reading.
SCORE_TIE = 0.05


def answer_to(result: Mapping[str, Any], name: str) -> Mapping[str, Any] | None:
    value = result.get("answers", {}).get(name)
    return value if isinstance(value, Mapping) else None


def choice_of(answer: Mapping[str, Any] | None) -> str | None:
    value = answer.get("choice") if answer else None
    return value if isinstance(value, str) else None


def offered_answers(result: Mapping[str, Any], asked: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    answers = result.get("answers") if isinstance(result.get("answers"), Mapping) else {}
    kept: dict[str, Any] = {}
    not_offered: dict[str, Any] = {}
    for name, answer in answers.items():
        if name not in asked:
            continue
        criteria = asked[name].get("criteria")
        if isinstance(criteria, Mapping) and isinstance(answer, Mapping) and answer.get("choice") not in criteria:
            not_offered[name] = answer.get("choice")
            continue
        kept[name] = answer
    return {**result, "answers": kept, **({"not_offered": not_offered} if not_offered else {})}


def in_callers_names(result: Mapping[str, Any], context: DecisionContext) -> Mapping[str, Any]:
    """The answers with each option back in the caller's spelling; the model saw its safe name."""

    original = {safe: item for item in context.available_actions if (safe := context.names[item]) != item}
    if not original:
        return result

    def restored(answer: Any) -> Any:
        if not isinstance(answer, Mapping) or not isinstance(answer.get("choice"), str):
            return answer
        found = {**answer, "choice": original.get(answer["choice"], answer["choice"])}
        if isinstance(answer.get("probabilities"), Mapping):
            found["probabilities"] = {original.get(name, name): value for name, value in answer["probabilities"].items()}
        return found

    return {**result, "answers": {name: restored(answer) for name, answer in result["answers"].items()}}


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _unit(value: Any) -> float | None:
    number = _finite_number(value)
    return None if number is None else max(0.0, min(1.0, number))


def noul_probability(answer: Mapping[str, Any] | None) -> float | None:
    return _unit(answer.get("noul")) if answer else None


def parsed_noul(answer: Mapping[str, Any] | None) -> dict[str, Any] | None:
    return {**answer, "noul": noul_probability(answer)} if answer else None


def confidence_of(answer: Mapping[str, Any] | None) -> float:
    if not answer:
        return 0.0
    if "confidence" not in answer:
        # Hosted Jev returns only P(true) for a noul; its confidence is the distance from 0.5.
        probability = noul_probability(answer)
        return max(probability, 1.0 - probability) if probability is not None else 0.0
    return _unit(answer.get("confidence")) or 0.0


def probabilities_of(answer: Mapping[str, Any] | None) -> dict[str, float]:
    if not answer or not isinstance(answer.get("probabilities"), Mapping):
        return {}
    found = {str(key): _unit(value) for key, value in answer["probabilities"].items()}
    return {} if None in found.values() else found


def _level(answer: Mapping[str, Any], levels: int) -> tuple[int, dict[int, float]]:
    found: dict[int, float] = {}
    for key, value in probabilities_of(answer).items():
        if key.isdigit() and int(key) < levels:
            found[int(key)] = value
    if found:
        return max(found, key=lambda level: (found[level], -level)), found
    level = max(0, min(levels - 1, round(_finite_number(answer.get("score")) or 0.0)))
    return level, {level: confidence_of(answer)}


def _ranking(context: DecisionContext, result: Mapping[str, Any]) -> list[dict[str, Any]] | None:
    found = []
    for index, path in enumerate(context.available_actions):
        answer = answer_to(result, file_question(index))
        score = _finite_number(answer.get("score")) if answer else None
        if score is None:
            return None
        level, probabilities = _level(answer, len(FILE_LEVELS))
        found.append({"path": path, "score": round(score, 4), "level": level, "probabilities": probabilities})
    return sorted(found, key=lambda item: (-item["score"], -item["level"], item["path"]))


def _ranking_tie(ranking: list[dict[str, Any]]) -> list[str]:
    top = ranking[0]
    return [item["path"] for item in ranking if item["level"] >= top["level"] or top["score"] - item["score"] <= SCORE_TIE]


def _ranking_confidence(ranking: list[dict[str, Any]]) -> list[float]:
    level = ranking[0]["level"]
    top_at_its_level = ranking[0]["probabilities"].get(level, 0.0)
    others_below_it = [sum(value for below, value in item["probabilities"].items() if below < level) for item in ranking[1:]]
    return [top_at_its_level, *others_below_it]


def _sent_output(state: Mapping[str, Any], position: int, ref: str) -> str | None:
    entries = state.get("evidence") or []
    entry = entries[position] if position < len(entries) else None
    return entry.get("output") if isinstance(entry, Mapping) and entry.get("ref") == ref else None


class Undecided(str):
    """Why valid answers settle nothing, unlike a plain string, which says they cannot be read."""


class Reading(NamedTuple):
    """What the answers amount to. The lowest of ``confidences`` is the draft's."""

    action: str
    confidences: list[float]
    outputs: dict[str, Any]
    probabilities: Mapping[str, float] = {}


def _verdict(context: DecisionContext, result: Mapping[str, Any], state: Mapping[str, Any]) -> Reading | str:
    brief_answer = answer_to(result, "unjudgeable")
    unjudgeable = noul_probability(brief_answer)
    reads = []
    unread = []
    for position, item, criterion in judged_evidence(context):
        output = _sent_output(state, position, context.names[item.ref])
        if not output:
            unread.append(item.ref)
            continue
        answer = answer_to(result, holds_question(position))
        value = noul_probability(answer)
        if value is None:
            return f"missing typed answer for {item.ref!r}"
        reads.append({"ref": item.ref, "criterion": criterion, "noul": value, "confidence": confidence_of(answer), "trimmed": output_trimmed(output)})
    if unjudgeable is None:
        return "missing typed answer on whether the criteria can be judged"
    outputs = {"output_reads": [{key: read[key] for key in ("ref", "criterion", "noul")} for read in reads], "unjudgeable": unjudgeable}
    brief = confidence_of(brief_answer)
    if unjudgeable >= NOUL_YES:
        return Reading("escalate", [brief], outputs)
    if unjudgeable >= NOUL_NO:
        return Undecided(f"the unjudgeable answer {unjudgeable:.2f} is between {NOUL_NO} and {NOUL_YES}, so the model cannot tell")
    failing = [read for read in reads if read["noul"] < NOUL_NO]
    if failing:
        return Reading("request-evidence", [brief, max(read["confidence"] for read in failing)], outputs)
    unsure = next((read for read in reads if read["noul"] < NOUL_YES), None)
    if unsure:
        return Undecided(
            f"the output of {unsure['ref']!r} reads {unsure['noul']:.2f} against its criterion, between {NOUL_NO} and {NOUL_YES}, so the model cannot tell"
        )
    if unread:
        return Undecided(f"the output of {unread[0]!r} is not in the state sent, so it was never read")
    trimmed = next((read for read in reads if read["trimmed"]), None)
    if trimmed:
        return Undecided(f"the output of {trimmed['ref']!r} was trimmed before it was read, so a passing read cannot accept it")
    return Reading("accept", [brief, *(read["confidence"] for read in reads)], outputs)


def exit_answer(context: DecisionContext, result: Mapping[str, Any]) -> tuple[str, str, float] | None:
    if context.decision_type == "file-selection":
        ranking = _ranking(context, result)
        if ranking and all(item["level"] == 0 for item in ranking):
            return "file", "none", min(item["probabilities"].get(0, 0.0) for item in ranking)
        return None
    name = ACTION_QUESTION[context.decision_type]
    answer = answer_to(result, name)
    choice = choice_of(answer)
    return (name, choice, confidence_of(answer)) if choice in EXIT_OPTIONS else None


def _read_intake(result: Mapping[str, Any], baseline: PolicyDraft) -> Reading | str:
    task_type_answer = answer_to(result, "task_type")
    readiness_answer = answer_to(result, "readiness")
    task_type = choice_of(task_type_answer)
    readiness = choice_of(readiness_answer)
    if not task_type or not readiness:
        return "missing typed intake answer"
    ambiguity = noul_probability(answer_to(result, "ambiguity"))
    if ambiguity is not None and NOUL_NO <= ambiguity < NOUL_YES:
        return Undecided(f"the ambiguity answer {ambiguity:.2f} is between {NOUL_NO} and {NOUL_YES}, so the model cannot tell")
    if ambiguity is not None and ambiguity >= NOUL_YES:
        readiness = "needs-clarification"
    if readiness == "needs-clarification":
        action = "clarify"
    elif readiness == "needs-investigation":
        action = "investigate"
    elif readiness == "ready" and baseline.action == "ready-for-implementation":
        action = "ready-for-implementation"
    else:
        action = "ready-for-grooming"
    # The action follows readiness and ambiguity; the task class is reported, not decided.
    confidences = [confidence_of(readiness_answer)]
    if ambiguity is not None:
        confidences.append(confidence_of(answer_to(result, "ambiguity")))
    return Reading(
        action,
        confidences,
        {"classification": task_type, "classification_confidence": round(confidence_of(task_type_answer), 4), "readiness": readiness},
        probabilities_of(readiness_answer),
    )


def _read_ranking(context: DecisionContext, result: Mapping[str, Any]) -> Reading | str:
    ranking = _ranking(context, result)
    if not ranking:
        return "missing typed file score"
    tied = _ranking_tie(ranking)
    outputs = {"file": ranking[0]["path"], "ranking": [{"path": item["path"], "score": item["score"]} for item in ranking]}
    return Reading(ranking[0]["path"], _ranking_confidence(ranking), {**outputs, **({"ranking_tie": tied} if len(tied) > 1 else {})})


_CHOICE_OUTPUTS: Mapping[str, Callable[[str, Mapping[str, Any]], dict[str, Any]]] = {
    "grooming": lambda action, _: {"ready": action == "ready"},
    "playbook-selection": lambda action, _: {"playbook": action},
    "decomposition": lambda action, _: {"shape": action},
    "tier-selection": lambda action, result: {
        "tier": action,
        "role": TIER_ROLES[action],
        "model_contract_change": parsed_noul(answer_to(result, "contract_change")),
    },
    "seat-model": lambda action, _: {"model_seat": action},
    "dispatch-readiness": lambda action, _: {"ready": action == "dispatch"},
    "runtime-progress": lambda _action, _result: {},
    "verification": lambda action, _: {"model_result": action},
    "skill-improvement": lambda action, _: {"model_change": action},
    "tool-selection": lambda action, _: {"tool": action},
}
_SHORT_ERROR_NAMES = {"tier-selection": "tier", "dispatch-readiness": "dispatch", "runtime-progress": "runtime", "tool-selection": "tool"}


def _read_choice(context: DecisionContext, result: Mapping[str, Any], baseline: PolicyDraft) -> Reading | str:
    decision_type = context.decision_type
    answer = answer_to(result, ACTION_QUESTION[decision_type])
    choice = action = choice_of(answer)
    if decision_type == "playbook-selection" and not action:
        return "missing typed playbook answer"
    if decision_type == "model-selection":
        action = move_for(baseline.outputs, choice)
    allowed = context.available_actions if decision_type in OPEN_ACTION_TYPES else ACTIONS_BY_TYPE[decision_type]
    # A route outside the table is left to the gate, which names it as unavailable.
    if action is None or (action not in allowed and decision_type != "playbook-selection"):
        return f"invalid typed {_SHORT_ERROR_NAMES.get(decision_type, decision_type)} answer"
    if decision_type == "model-selection":
        outputs = {**model_outputs(baseline.outputs, action), "model_situation": choice}
    else:
        outputs = _CHOICE_OUTPUTS[decision_type](action, result)
    return Reading(action, [confidence_of(answer)], outputs, probabilities_of(answer))


def _read(context: DecisionContext, result: Mapping[str, Any], baseline: PolicyDraft, state: Mapping[str, Any] | None) -> Reading | str:
    if context.decision_type == "intake-analysis":
        return _read_intake(result, baseline)
    if context.decision_type == "file-selection":
        return _read_ranking(context, result)
    if context.decision_type == "verification" and judged_evidence(context):
        verdict = _verdict(context, result, state_for_laya(context) if state is None else state)
        return verdict if isinstance(verdict, str) else verdict._replace(outputs={**verdict.outputs, "model_result": verdict.action})
    return _read_choice(context, result, baseline)


def model_draft(
    context: DecisionContext,
    result: Mapping[str, Any],
    baseline: PolicyDraft,
    backend_name: str,
    state: Mapping[str, Any] | None = None,
) -> tuple[PolicyDraft | None, str | None]:
    """The policy's draft with the model's action in it, or why the answers cannot be used."""

    reading = _read(context, result, baseline, state)
    if isinstance(reading, str):
        return None, reading
    return (
        PolicyDraft(
            action=reading.action,
            confidence=min(reading.confidences),
            rationale=f"A typed model answer selected {reading.action}; deterministic safety gates remain authoritative.",
            risks=baseline.risks,
            required_evidence=baseline.required_evidence,
            alternatives=baseline.alternatives,
            change_conditions=baseline.change_conditions,
            outputs={**dict(baseline.outputs), **reading.outputs, "model": backend_name},
            probabilities=dict(reading.probabilities),
        ),
        None,
    )
