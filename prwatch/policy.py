"""Pure classification of pull-request state. No process, network, or clock access."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal


EXIT_READY = 0
EXIT_CONFLICTS = 2
EXIT_REVIEW_THREADS = 3
EXIT_FAILING_CHECKS = 4
EXIT_TIMEOUT = 5
EXIT_MERGE_GATE = 6
EXIT_QUERY_FAILURE = 7
EXIT_NO_REVIEWER = 8
EXIT_USAGE = 64

MAX_CHANGED_LINES = 500
FAILING_BUCKETS = frozenset({"fail", "cancel"})
PENDING_BUCKETS = frozenset({"pending"})
PASSING_BUCKETS = frozenset({"pass", "skipping"})
CONFLICT_STATES = frozenset({"CONFLICTING", "DIRTY"})

Kind = Literal[
    "blocked",
    "final-review-due",
    "waiting",
    "draft-clean",
    "awaiting-approval",
    "merge-ready",
    "merged",
    "timeout",
]
UNBLOCKED_KINDS: tuple[Kind, ...] = (
    "final-review-due", "waiting", "draft-clean", "awaiting-approval", "merge-ready", "merged",
)


@dataclass(frozen=True)
class Check:
    name: str
    bucket: str
    link: str = ""


@dataclass(frozen=True)
class Gates:
    """Exact names of the checks that report review progress instead of CI health."""

    approval: str | None = None
    final_review: str | None = None


@dataclass(frozen=True)
class Thread:
    path: str
    line: int | None
    author: str | None
    opened_by_bot: bool = False
    last_author: str | None = None
    last_comment_pending: bool = False

    @property
    def label(self) -> str:
        return f"{self.path}:{self.line if self.line is not None else '-'} {self.author or 'unknown'}"

    def awaits_reviewer(self, pr_author: str | None) -> bool:
        opened_by_reviewer = not self.opened_by_bot and self.author != pr_author
        answered = pr_author is not None and self.last_author == pr_author and not self.last_comment_pending
        return opened_by_reviewer and answered


@dataclass(frozen=True)
class Approval:
    author: str | None
    sha: str | None


@dataclass(frozen=True)
class Comment:
    """A conversation comment, or a submitted review that carries a summary."""

    author: str | None
    url: str
    at: datetime
    by_bot: bool = False


@dataclass(frozen=True)
class Snapshot:
    number: int
    state: str
    mergeable: str
    merge_state: str
    review_decision: str | None
    head_sha: str
    changed_lines: int
    reviewer_requested: bool
    checks: tuple[Check, ...] = ()
    unresolved_threads: tuple[Thread, ...] = ()
    is_draft: bool = False
    author: str | None = None
    approvals: tuple[Approval, ...] = ()
    comments: tuple[Comment, ...] = ()
    comments_read_from: datetime | None = None

    @property
    def comments_from_others(self) -> tuple[Comment, ...]:
        return tuple(comment for comment in self.comments if comment.author is None or comment.author != self.author)


@dataclass(frozen=True)
class Verdict:
    number: int
    kind: Kind
    reason: str
    exit_code: int
    head_sha: str = ""
    details: tuple[str, ...] = ()


def utc_time(text: str) -> datetime:
    """Parse an ISO-8601 UTC time. Python before 3.11 does not read the trailing Z."""
    value = datetime.fromisoformat(f"{text[:-1]}+00:00" if text.endswith("Z") else text)
    if value.utcoffset() != timedelta(0):
        raise ValueError(f"not a UTC time: {text!r}")
    return value


def _gate(checks: tuple[Check, ...], name: str | None) -> Literal["passed", "outstanding", "not reported"]:
    if name is None:
        return "passed"
    buckets = [check.bucket for check in checks if check.name == name]
    if not buckets:
        return "not reported"
    return "passed" if all(bucket in PASSING_BUCKETS for bucket in buckets) else "outstanding"


def _comments_to_answer(snapshot: Snapshot, seen: datetime | None) -> tuple[str, ...]:
    if seen is None:
        return ()
    items = [
        f"{comment.author or 'unknown'} {comment.url}"
        for comment in snapshot.comments_from_others
        if comment.at >= seen and not comment.by_bot
    ]
    if snapshot.comments_read_from is not None and snapshot.comments_read_from >= seen:
        items.append(f"comments before {snapshot.comments_read_from.isoformat()} were not read")
    return tuple(items)


def _informational_notes(snapshot: Snapshot, gates: Gates, comments_seen: datetime | None) -> tuple[str, ...]:
    notes = [
        f"approval by {approval.author or 'unknown'} on {approval.sha[:7] if approval.sha else 'an unknown commit'} "
        f"predates the head ({snapshot.head_sha[:7]})"
        for approval in snapshot.approvals
        if approval.sha != snapshot.head_sha
    ]
    for title, name in (("approval", gates.approval), ("final-review", gates.final_review)):
        if _gate(snapshot.checks, name) == "not reported":
            notes.append(f"{title} check not found: {name}")
    others = snapshot.comments_from_others
    if comments_seen is not None:
        from_bots = [item for item in others if item.by_bot and item.at >= comments_seen]
        notes += [f"bot comment: {item.author} {item.url}" for item in from_bots]
    elif from_people := sum(not item.by_bot for item in others):
        notes.append(f"comments not checked: {from_people} from people")
    if snapshot.changed_lines > MAX_CHANGED_LINES:
        notes.append(f"oversized: {snapshot.changed_lines} changed lines")
    return tuple(notes)


def classify(snapshot: Snapshot, gates: Gates = Gates(), comments_seen: datetime | None = None) -> Verdict:
    """Return the one verdict a babysit pass acts on. Blockers win over waiting.

    A clean draft is never merge-ready. A gate that is not green is review work left on a
    ready PR, never failing CI.
    """
    threads = snapshot.unresolved_threads
    blocking = tuple(thread.label for thread in threads if not thread.awaits_reviewer(snapshot.author))
    awaiting = tuple(
        f"awaiting reviewer: {thread.label}" for thread in threads if thread.awaits_reviewer(snapshot.author)
    )
    to_answer = _comments_to_answer(snapshot, comments_seen)
    ci_checks = tuple(check for check in snapshot.checks if check.name not in (gates.approval, gates.final_review))

    def verdict(
        kind: Kind,
        reason: str,
        exit_code: int,
        details: tuple[str, ...] = (),
        thread_notes: tuple[str, ...] = awaiting,
    ) -> Verdict:
        still_open = (*blocking, *to_answer) if kind == "blocked" and snapshot.state == "OPEN" else ()
        notes = (*details, *still_open, *thread_notes, *_informational_notes(snapshot, gates, comments_seen))
        return Verdict(snapshot.number, kind, reason, exit_code, snapshot.head_sha, notes)

    if snapshot.state == "MERGED":
        return verdict("merged", "merged by a person", EXIT_READY)
    if snapshot.state == "CLOSED":
        return verdict("blocked", "closed without merge", EXIT_MERGE_GATE)
    if snapshot.mergeable in CONFLICT_STATES or snapshot.merge_state in CONFLICT_STATES:
        return verdict("blocked", "merge conflicts with the base branch", EXIT_CONFLICTS)
    if snapshot.review_decision == "CHANGES_REQUESTED":
        return verdict("blocked", "changes requested", EXIT_MERGE_GATE)
    failing = tuple(
        f"{check.name}: {check.link}" if check.link else check.name
        for check in ci_checks
        if check.bucket in FAILING_BUCKETS
    )
    if failing:
        return verdict("blocked", "failing checks", EXIT_FAILING_CHECKS, failing)
    if blocking:
        reason = "unresolved review threads" + (" and comments to answer" if to_answer else "")
        return verdict("blocked", reason, EXIT_REVIEW_THREADS, thread_notes=())
    if to_answer:
        return verdict("blocked", "comments to answer", EXIT_REVIEW_THREADS)
    pending = tuple(check.name for check in ci_checks if check.bucket in PENDING_BUCKETS)
    if pending or snapshot.mergeable == "UNKNOWN":
        return verdict("waiting", "checks or mergeability still computing", EXIT_READY, pending)
    no_reviewer = () if snapshot.reviewer_requested else ("no reviewer requested yet",)
    if snapshot.is_draft:
        return verdict("draft-clean", "clean draft", EXIT_READY, no_reviewer)
    if gates.approval is None and not snapshot.reviewer_requested:
        return verdict("blocked", "no reviewer requested", EXIT_NO_REVIEWER)
    approval, final_review = _gate(snapshot.checks, gates.approval), _gate(snapshot.checks, gates.final_review)
    if approval == "not reported":
        return verdict("waiting", "approval check not reported", EXIT_READY, no_reviewer)
    if approval == "outstanding" or snapshot.review_decision == "REVIEW_REQUIRED":
        return verdict("awaiting-approval", "approval outstanding", EXIT_READY, no_reviewer)
    if snapshot.merge_state == "BEHIND":
        return verdict("blocked", "the base branch must be merged in first", EXIT_MERGE_GATE)
    if final_review != "passed":
        return verdict("final-review-due", "final review due", EXIT_READY)
    if snapshot.merge_state == "BLOCKED":
        return verdict("blocked", "the host blocks the merge", EXIT_MERGE_GATE)
    if snapshot.merge_state == "UNKNOWN":
        return verdict("waiting", "checks or mergeability still computing", EXIT_READY)
    return verdict("merge-ready", "checks green and no approval outstanding", EXIT_READY)


def combine(verdicts: list[Verdict]) -> Verdict:
    """Fold a PR set into the first blocker, else the first of UNBLOCKED_KINDS present, with counts."""

    if not verdicts:
        raise ValueError("combine needs at least one verdict")
    for item in verdicts:
        if item.kind == "blocked":
            return item
    counts = Counter(item.kind for item in verdicts)
    present = [kind for kind in UNBLOCKED_KINDS if counts[kind]]
    overall: Kind = "merge-ready" if present == ["merged"] else present[0]
    return Verdict(0, overall, ", ".join(f"{counts[kind]} {kind}" for kind in present), EXIT_READY)


def watch_ends(verdicts: list[Verdict]) -> bool:
    """Whether the run has something to do now. An approval alone is a person's to give."""
    return any(item.kind not in ("waiting", "awaiting-approval") for item in verdicts)
