"""What the captured evidence proves: which artifacts pass, fail, or prove nothing, and which
acceptance criteria they cover."""

from __future__ import annotations

import re
from typing import Any

from .draft import acceptance_criteria, first_int
from .schema import DecisionContext, Evidence


# Summaries are free text, so only unambiguous failure reports count; "shows the error
# message" describes behavior under test, not a failed run. Use ``status`` to be exact.
_FAILURE = re.compile(
    r"\b(?:[1-9]\d* (?:tests? )?(?:failed|failures?|errors?)|tests? failed|failed tests?|traceback|timed out|"
    r"exit (?:code|status) [1-9]\d*)\b"
)
_NO_FAILURE = re.compile(r"\b(?:0|no|zero) (?:tests? )?(?:failed|failures?|errors?)\b")
_TARGET_UNREACHED = re.compile(
    r"\b(?:connection refused|econnrefused|etimedout|could not connect)\b|\btimed out waiting\b[^\n]{0,60}\bwebserver\b",
    re.IGNORECASE,
)
_TESTS_RAN = re.compile(
    r"(?<![:.\w])(?<!port )[1-9]\d* (?:tests? )?(?:passed|passing|failed|failing|failures?)(?![:\w])|\bassertion ?error\b", re.IGNORECASE
)
_ACCEPTED_EVIDENCE = {"command", "test", "test-output", "artifact", "screenshot", "response", "file"}
_UNAVAILABLE = {"unavailable", "unreachable", "blocked"}
_FAILED = {"fail", "failed", "failing", "failure", "error", "errored"}
_PASSED = {"pass", "passed", "ok", "success", "succeeded", "completed"}


def evidence_refs(context: DecisionContext) -> tuple[str, ...]:
    return tuple(dict.fromkeys(item.ref for item in context.evidence))


def deciding_entries(context: DecisionContext) -> list[tuple[int, Evidence]]:
    """``(position, entry)`` for the latest entry of each ref that has a status or an output, else its
    first entry, in the order the refs first appear: a rerun replaces the earlier result, and a
    summary alone replaces nothing."""

    found: dict[str, tuple[int, Evidence]] = {}
    for position, item in enumerate(context.evidence):
        if item.ref not in found or item.status or item.output:
            found[item.ref] = (position, item)
    return list(found.values())


def _evidence_state(item: Evidence) -> str:
    status = (item.status or "").strip().lower()
    if status in _UNAVAILABLE:
        return "unavailable"
    if not status and item.output and _TARGET_UNREACHED.search(item.output) and not _TESTS_RAN.search(item.output):
        return "unavailable"
    if status in _FAILED or _FAILURE.search(_NO_FAILURE.sub(" ", item.summary.lower())):
        return "failed"
    return "passed" if not status or status in _PASSED else "unproven"


def _usable_kind(item: Evidence) -> bool:
    return item.kind in _ACCEPTED_EVIDENCE or bool(item.output and not item.status)


def _criterion_index(item: Evidence, criteria: list[Any]) -> int | None:
    if item.criterion is None:
        return None
    number = first_int(item.criterion) if str(item.criterion).strip().isdigit() else None
    if number is not None and 1 <= number <= len(criteria):
        return number - 1
    wanted = str(item.criterion).strip().lower()
    for index, criterion in enumerate(criteria):
        if str(criterion).strip().lower() == wanted:
            return index
    return None


def assess_evidence(context: DecisionContext) -> dict[str, Any]:
    """Map evidence onto acceptance criteria and flag failing, unavailable, or unproven artifacts."""

    criteria = acceptance_criteria(context)
    usable: list[Evidence] = []
    failed: list[str] = []
    unavailable: list[str] = []
    unproven: list[Evidence] = []
    for _, item in deciding_entries(context):
        state = _evidence_state(item)
        if state == "failed":
            failed.append(item.ref)
        elif state == "unavailable":
            unavailable.append(item.ref)
        elif state == "unproven":
            unproven.append(item)
        elif _usable_kind(item):
            usable.append(item)
    mapped = {index for item in usable if (index := _criterion_index(item, criteria)) is not None}
    unmapped = sum(1 for item in usable if _criterion_index(item, criteria) is None)
    # Artifacts without a criterion label cover the remaining criteria one-to-one; labelled
    # artifacts cover exactly the criterion they name.
    uncovered = [index for index in range(len(criteria)) if index not in mapped]
    uncovered = uncovered[unmapped:]
    return {
        "criteria_count": len(criteria),
        "usable": [item.ref for item in usable],
        "failed": failed,
        "unavailable": unavailable,
        "unproven": [(item.ref, item.status) for item in unproven],
        "uncovered": [index + 1 for index in uncovered],
        "sufficient": bool(criteria) and bool(usable) and not failed and not unavailable and not unproven and not uncovered,
    }


def verification_sufficient(context: DecisionContext) -> bool:
    return bool(assess_evidence(context)["sufficient"])


def judged_evidence(context: DecisionContext) -> list[tuple[int, Evidence, str | None]]:
    """``(position, entry, criterion text)`` for each entry with output and no status; the text
    is None when the entry covers no criterion. Coverage must match ``assess_evidence``: a label
    covers its criterion; the rest cover the remaining criteria in order."""

    criteria = acceptance_criteria(context)
    usable = [(position, item) for position, item in deciding_entries(context) if _evidence_state(item) == "passed" and _usable_kind(item)]
    mapped = {index for _, item in usable if (index := _criterion_index(item, criteria)) is not None}
    spare = iter(index for index in range(len(criteria)) if index not in mapped)
    found = []
    for position, item in usable:
        index = _criterion_index(item, criteria)
        if index is None:
            index = next(spare, None)
        if item.output and not item.status:
            found.append((position, item, None if index is None else str(criteria[index])))
    return found
