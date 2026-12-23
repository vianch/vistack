"""Question schemas sent to Laya's typed decision API.

The question ID is never sent, so meaning lives in the instructions and the option
descriptions, and each question names in backticks the state fields its answer depends on.
Counting, comparing numbers, set intersection, presence checks, and dates stay in code.
``laya/tests/test_question_rules.py`` holds every question to these rules.
"""

from __future__ import annotations

import re
from typing import Any, Mapping

from .draft import callers_descriptions
from .evidence import judged_evidence
from .redaction import redact
from .routing import candidate_playbooks, route_descriptions
from .schema import MAX_CHOICE_OPTIONS, OPEN_ACTION_TYPES, DecisionContext
from .state import MAX_STATE_CHARS, payload_of, present, size_of, state_for_laya


EXIT_OPTIONS = frozenset({"ask", "no-change", "none", "not-a-slice", "unclear"})
ACTION_QUESTION = {
    "intake-analysis": "readiness",
    "grooming": "readiness",
    "playbook-selection": "playbook",
    "decomposition": "shape",
    "tier-selection": "tier",
    "model-selection": "rung",
    "seat-model": "seat",
    "dispatch-readiness": "readiness",
    "runtime-progress": "next",
    "verification": "result",
    "skill-improvement": "change",
    "tool-selection": "tool",
    "file-selection": "file",
}
_STATE_PATH = re.compile(r"`((?:task|current_state|evidence|constraints|history|playbook|available_actions)(?:\[\])?(?:\.[A-Za-z_][\w-]*(?:\[\])?)*)`")


class NoQuestion(ValueError):
    """The fork is not asked of a model on purpose; the message says why."""


def _choice(instructions: str, criteria: dict[str, str]) -> dict[str, Any]:
    return {"type": "choice", "instructions": instructions, "criteria": criteria}


def _noul(instructions: str) -> dict[str, Any]:
    return {"type": "noul", "instructions": instructions}


def _score(instructions: str, levels: tuple[str, ...]) -> dict[str, Any]:
    return {"type": "score", "instructions": instructions, "criteria": list(levels)}


# Lowest first: the engine reads a file's level by its index here.
FILE_LEVELS = (
    "the file covers the same topic, and the edit is written elsewhere",
    "the file holds code or text the edit reads or calls",
    "the edit is written into this file",
)


def holds_question(position: int) -> str:
    return f"holds_{position + 1}"


def file_question(index: int) -> str:
    return f"file_{index + 1}"


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + f" and {items[-1]}"


def _fields(context: DecisionContext, *paths: str) -> str:
    """The named paths the context carries, in backticks; the first path when it carries none."""

    payload = payload_of(context)
    found = [path for path in paths if present(payload, path)] or [paths[0]]
    return _join([f"`{path}`" for path in found])


def _has(context: DecisionContext, path: str) -> bool:
    return present(payload_of(context), path)


def _option_texts(question: Mapping[str, Any]) -> list[Any]:
    criteria = question.get("criteria") or {}
    return list(criteria.values()) if isinstance(criteria, Mapping) else list(criteria)


def named_paths(questions: Mapping[str, Mapping[str, Any]]) -> tuple[str, ...]:
    texts = [str(text) for question in questions.values() for text in (question.get("instructions"), *_option_texts(question))]
    return tuple(dict.fromkeys(path for text in texts for path in _STATE_PATH.findall(text)))


def _exit_for(options: Mapping[str, str]) -> str:
    return next(item for item in ("none", "unclear", "ask") if item not in options)


def open_options(context: DecisionContext) -> dict[str, str]:
    """The caller's candidates by safe name with the caller's descriptions; never cut, never
    self-described."""

    noun, key = ("tool", "tools") if context.decision_type == "tool-selection" else ("file", "file_summaries")
    options = {context.names[item]: text.strip() for item, text in callers_descriptions(context, key).items()}
    if len(options) > MAX_CHOICE_OPTIONS - 1:
        raise NoQuestion(f"{len(options)} candidate {noun}s exceed the {MAX_CHOICE_OPTIONS - 1} a choice carries beside its exit; narrow the candidates")
    bare = [item for item, text in options.items() if not text or text.lower() == item.lower()]
    if bare:
        raise NoQuestion(f"`task.{key}` describes no {noun} for {', '.join(bare[:3])}; a model sees only the name")
    return options


def questions_for(context: DecisionContext) -> dict[str, dict[str, Any]]:
    decision_type = context.decision_type
    request = _fields(context, "task.request")
    if decision_type == "intake-analysis":
        if not _has(context, "task.request"):
            raise NoQuestion("`task.request` is empty, so there is nothing to classify")
        return {
            "task_type": _choice(
                f"Which kind of work does {request} ask for?",
                {
                    "bug-fix": "reported wrong behavior, regression, or failing behavior",
                    "feature": "new behavior with an implementation request",
                    "refactor": "structure changes while behavior stays the same",
                    "design-implementation": "implementation sourced from visual design",
                    "perf-issue": "measured slowness or resource use",
                    "maintenance": "one change the agent picks by production-incident risk, none named",
                    "investigation": "understanding or recommendation without code change",
                    "prototype": "a bounded experiment to settle an empirical question",
                    "blocker": "an existing lane is stuck on one obstacle",
                    "unclear": "the request does not identify one of these kinds of work",
                },
            ),
            "readiness": _choice(
                f"What does the request in {_fields(context, 'task.request', 'task.acceptance_criteria', 'task.finish_condition')} need before work starts?",
                {
                    "ready": "acceptance criteria and a finish condition are explicit",
                    "needs-grooming": "the request is actionable but still needs a specified ticket",
                    "needs-investigation": "repository facts must be established before classification",
                    "needs-clarification": "two readings could change behavior or a public contract",
                    "unclear": "the text is not a request for work",
                },
            ),
            "ambiguity": _noul(f"Can {request} be read two ways that lead to different acceptance criteria or a different public contract?"),
        }
    if decision_type == "grooming":
        return {
            "readiness": _choice(
                "Can the ticket in "
                f"{_fields(context, 'task.request', 'task.acceptance_criteria', 'task.finish_condition', 'task.verification_command', 'task.open_questions', 'task.estimated_changed_lines')}"
                " go to an implementer as written?",
                {
                    "ready": "the request, acceptance criteria, finish condition, and verification are present",
                    "needs-information": "a required ticket field is missing",
                    "needs-decision": "a product or public-contract choice is unresolved",
                    "split": "the unit exceeds 500 changed lines or bundles several concerns",
                    "unclear": "the text is not a ticket for work",
                },
            ),
        }
    if decision_type == "playbook-selection":
        routes = route_descriptions()
        candidates = candidate_playbooks(context)
        missing = [item for item in candidates if item not in routes]
        if missing:
            raise NoQuestion(f"the router's route table has no Match-when text for {', '.join(missing)}")
        notes = "".join(
            note
            for path, note in (
                ("task.acceptance_criteria", " `task.acceptance_criteria` lists what done means."),
                ("current_state.phase", " `current_state.phase` is where an earlier run stopped."),
            )
            if _has(context, path)
        )
        return {
            "playbook": _choice(
                f"Which route matches {request}?{notes}",
                {**{item: routes[item] for item in candidates}, "none": "the request fits none of these routes"},
            ),
        }
    if decision_type == "decomposition":
        return {
            "shape": _choice(
                f"How should the work in {_fields(context, 'task.request', 'task.slices', 'task.files', 'task.dependencies', 'task.estimated_changed_lines')} be cut into slices?",
                {
                    "single-slice": "one independently mergeable and verifiable concern",
                    "sequence": "multiple slices with dependencies or shared files",
                    "parallelize": "independent slices with disjoint writable files",
                    "split": "the current unit is too large or has multiple concerns",
                    "unclear": "the text is not work to implement",
                },
            ),
        }
    if decision_type == "tier-selection":
        pattern = " `task.pattern` names an existing example the work may copy." if _has(context, "task.pattern") else ""
        return {
            "tier": _choice(
                f"Which kind of work does {request} ask an implementer to do?{pattern}",
                {
                    "mechanical": "an edit that copies something the code already does: a rename, the same change repeated across files, a test, a helper function, a text, copy, or config change, or a version bump",
                    "complex": "work that needs a design decision: a new or changed data shape or public contract, a change across modules, services, or processes, concurrency, auth, money, a hot path, or new behavior with no example to copy",
                    "not-a-slice": "no code to write: a question, an explanation, a review, an analysis or research task, a status message, or a report or reply handed back from another agent",
                },
            ),
            "contract_change": _noul(
                f"Does {request} change the shape of stored or exchanged data, or a contract other code or people rely on, such as an API, a schema, a file format, or a command's flags?"
            ),
        }
    if decision_type == "model-selection":
        from .model_selection import question

        return {"rung": question(context)}
    if decision_type == "seat-model":
        return {
            "seat": _choice(
                f"Which seats should run the main session and the advisor for the work in {_fields(context, 'task.request', 'current_state.moment')}?",
                {
                    "opus": "Opus runs the main session and the advisor: routine work",
                    "fable-advisor": "an Opus main session with a Fable advisor: tough work that needs a stronger reviewer",
                    "fable": "Fable runs the main session and the advisor: tough work that keeps failing",
                    "unclear": "the text says too little about the work to place it",
                },
            ),
        }
    if decision_type == "dispatch-readiness":
        return {
            "readiness": _choice(
                "What should the coordinator do with the dispatch described by "
                f"{_fields(context, 'task.brief', 'task.request', 'task.acceptance_criteria', 'task.verification_command', 'task.writable_files', 'task.files', 'task.dependencies')}?",
                {
                    "dispatch": "the brief, files, dependencies, role, and checks are complete",
                    "hold": "the brief is missing required scope or evidence fields",
                    "clarify": "a behavior or public contract is ambiguous",
                    "serialize": "a dependency or shared-file conflict requires ordering",
                    "unclear": "the text says too little about the dispatch to judge it",
                },
            ),
        }
    if decision_type == "runtime-progress":
        return {
            "next": _choice(
                "What should the lane do next, given "
                f"{_fields(context, 'current_state.phase', 'current_state.next_action', 'current_state.blockers', 'current_state.stalled', 'task.request')}?",
                {
                    "continue": "a side effect or evidence update shows progress",
                    "retry": "one distinct hypothesis can be tried safely",
                    "rescope": "the brief needs a reversible scope correction",
                    "block": "an obstacle needs the bounded unblocker contract",
                    "pause": "the lane can stop at a resumable safe point",
                    "escalate": "the next step needs a human: an irreversible action, missing credentials, two readings of a contract, or a recovery loop that keeps repeating",
                    "unclear": "the state says too little about the lane to judge it",
                },
            ),
        }
    if decision_type == "verification":
        judged = judged_evidence(context)
        unread = [context.names[item.ref] for _, item, text in judged if text is None]
        if unread:
            raise NoQuestion(f"{', '.join(unread[:3])} carries output but covers no acceptance criterion, so no question would read it")
        if judged:
            return {
                **{
                    holds_question(position): _noul(
                        f'Does the output captured from "{context.names[item.ref]}", in `evidence[].output`, show that the criterion beside it in `evidence[].criterion` holds?'
                    )
                    for position, item, _ in judged
                },
                "unjudgeable": _noul(
                    "Does any item in `task.acceptance_criteria` describe how something feels or seems to a person, instead of a result a test, command, or screenshot can show?"
                ),
            }
        return {
            "result": _choice(
                f"Does the captured evidence in {_fields(context, 'evidence', 'task.request')} support the acceptance criteria in {_fields(context, 'task.acceptance_criteria', 'task.request')}?",
                {
                    "accept": "each criterion is asserted by a captured artifact",
                    "request-evidence": "one or more criteria lack sufficient evidence",
                    "block": "verification cannot proceed because the target is unavailable",
                    "escalate": "the evidence exposes an ambiguity or irreversible next action",
                    "unclear": "the state is not a verification of work against criteria",
                },
            ),
        }
    if decision_type == "skill-improvement":
        return {
            "change": _choice(
                f"What should change after the outcomes recorded in {_fields(context, 'current_state.human_overrides', 'current_state.repeated_pattern', 'history', 'task.request')}?",
                {
                    "no-change": "the evidence does not show a repeatable problem",
                    "collect-evidence": "more outcomes are needed before changing a rule",
                    "propose-change": "a reviewable, evidence-backed rule change is warranted",
                },
            ),
        }
    if decision_type in OPEN_ACTION_TYPES:
        options = open_options(context)
        if decision_type == "tool-selection":
            return {"tool": _choice(f"Which tool should the step in {request} use?", {**options, _exit_for(options): "no listed tool fits the step"})}
        if not _has(context, "task.request"):
            raise NoQuestion("`task.request` is empty, so there is no edit to place")
        return {
            file_question(index): _score(f'Where does the edit that {request} asks for happen, relative to the file "{path}" described in `task.file_summaries`?', FILE_LEVELS)
            for index, path in enumerate(options)
        }
    raise ValueError(f"no Laya question schema for {decision_type!r}")


def state_for(context: DecisionContext, questions: Mapping[str, Mapping[str, Any]], *, max_chars: int = MAX_STATE_CHARS) -> dict[str, Any]:
    """The state sent with ``questions``."""

    return state_for_laya(context, max_chars=max_chars)


def _verdict_questions(context: DecisionContext, questions: Mapping[str, Mapping[str, Any]]) -> tuple[str, ...]:
    if context.decision_type == "file-selection":
        return tuple(questions)
    if context.decision_type == "intake-analysis":
        return ("task_type", "readiness")
    if "unjudgeable" in questions:
        return ("unjudgeable",)
    return (ACTION_QUESTION[context.decision_type],)


def _carries_output(state: Mapping[str, Any], position: int, ref: str) -> bool:
    entries = state.get("evidence") or []
    entry = entries[position] if position < len(entries) else None
    return isinstance(entry, Mapping) and entry.get("ref") == ref and bool(entry.get("output"))


def sent(
    context: DecisionContext, questions: Mapping[str, Mapping[str, Any]], *, max_chars: int = MAX_STATE_CHARS
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """The state sized to ``max_chars`` and the questions it can answer; ``NoQuestion`` when the
    state cannot fit the budget or the fork's verdict questions name what it does not carry."""

    state = state_for_laya(context, max_chars=max_chars)
    if size_of(state) > max_chars:
        raise NoQuestion(f"the state needs {size_of(state)} characters, over the {max_chars}-character budget")
    outputs = {name: (position, context.names[item.ref]) for position, item, _ in judged_evidence(context) if (name := holds_question(position)) in questions}
    kept: dict[str, dict[str, Any]] = {}
    dropped: list[str] = []
    for name, question in questions.items():
        absent = [path for path in named_paths({name: question}) if not present(state, path)]
        if absent or (name in outputs and not _carries_output(state, *outputs[name])):
            dropped.append(name)
        else:
            kept[name] = redact(question, max_string=None, names=context.names)
    missing = [name for name in _verdict_questions(context, questions) if name in dropped]
    if missing:
        raise NoQuestion(f"the {max_chars}-character state does not carry what {_join(missing)} names")
    if outputs and not any(name in kept for name in outputs):
        raise NoQuestion(f"the {max_chars}-character state carries none of the judged outputs")
    return state, kept
