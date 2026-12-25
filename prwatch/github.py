"""Read pull-request facts through the gh CLI. The only I/O in the package."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
import json
import subprocess
from typing import Any, Callable, NamedTuple, Sequence

from .policy import Approval, Check, Comment, Snapshot, Thread, utc_time


Runner = Callable[[Sequence[str], frozenset[int]], str]

PR_FIELDS = ",".join(
    (
        "number",
        "state",
        "isDraft",
        "mergeable",
        "mergeStateStatus",
        "reviewDecision",
        "headRefOid",
        "additions",
        "deletions",
        "reviewRequests",
        "latestReviews",
    )
)
REVIEW_QUERY = """query($owner: String!, $repo: String!, $number: Int!, $cursor: String) {
  repository(owner: $owner, name: $repo) {
    pullRequest(number: $number) {
      author { login }
      latestOpinionatedReviews(first: 100) {
        pageInfo { hasNextPage }
        nodes { state author { login } commit { oid } }
      }
      comments(last: 100) {
        pageInfo { hasPreviousPage }
        nodes { createdAt url author { login __typename } }
      }
      reviews(last: 100) {
        pageInfo { hasPreviousPage }
        nodes { submittedAt url state body author { login __typename } }
      }
      reviewThreads(first: 100, after: $cursor) {
        pageInfo { hasNextPage endCursor }
        nodes {
          isResolved
          comments(first: 1) { nodes { author { login __typename } path line } }
          latest: comments(last: 1) {
            nodes { state createdAt url author { login __typename } pullRequestReview { submittedAt } }
          }
        }
      }
    }
  }
}"""
# `gh pr checks` exits 1 when a check failed and 8 while checks are pending; both carry JSON.
CHECKS_OK = frozenset({0, 1, 8})
OK = frozenset({0})


class QueryError(RuntimeError):
    """A gh call failed or returned something unreadable. The watcher may retry it."""


def gh(args: Sequence[str], ok: frozenset[int] = OK) -> str:
    try:
        completed = subprocess.run(["gh", *args], capture_output=True, text=True, check=False, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise QueryError(f"gh {' '.join(args[:2])}: {type(exc).__name__}") from exc
    if completed.returncode not in ok or (completed.returncode and not completed.stdout.strip()):
        detail = completed.stderr.strip() or f"exit {completed.returncode}"
        raise QueryError(f"gh {' '.join(args[:2])}: {detail}")
    return completed.stdout


def _json(text: str, what: str) -> Any:
    if not text.strip():
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise QueryError(f"{what} returned invalid JSON: {exc}") from exc


def resolve_repo(run: Runner = gh) -> str:
    value = run(["repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"], OK).strip()
    if "/" not in value:
        raise QueryError(f"could not resolve the repository from the working directory: {value!r}")
    return value


def _text(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise QueryError("missing text in the review response")
    return value


def _login(author: Any) -> str | None:
    """The account's login, or None for a deleted account, which GitHub returns as null."""
    return None if author is None else _text(author["login"])


def _is_bot(author: Any) -> bool:
    return author is not None and _text(author["__typename"]) == "Bot"


def _nodes(connection: Any) -> list[Any]:
    nodes = connection["nodes"]
    if not isinstance(nodes, list):
        raise QueryError("missing list in the review response")
    return nodes


def _only_comment(connection: Any) -> Any:
    nodes = _nodes(connection)
    if not nodes:
        raise QueryError("review thread without a comment")
    return nodes[0]


def _latest_comment(thread: Any) -> Any:
    latest = _only_comment(thread["latest"])
    if latest["state"] not in ("PENDING", "SUBMITTED"):
        raise QueryError("unknown review comment state")
    return latest


def _thread(node: Any) -> Thread:
    first, last = _only_comment(node["comments"]), _latest_comment(node)
    return Thread(
        path=str(first.get("path") or ""),
        line=first.get("line"),
        author=_login(first["author"]),
        opened_by_bot=_is_bot(first["author"]),
        last_author=_login(last["author"]),
        last_comment_pending=last["state"] == "PENDING",
    )


def _approvals(reviews: Any) -> tuple[Approval, ...]:
    if reviews["pageInfo"]["hasNextPage"] is not False:
        raise QueryError("incomplete review list")
    return tuple(
        Approval(
            author=_login(review["author"]),
            sha=None if review["commit"] is None else _text(review["commit"]["oid"]),
        )
        for review in _nodes(reviews)
        if _text(review["state"]) == "APPROVED"
    )


def _has_text(body: Any) -> bool:
    if not isinstance(body, str):
        raise QueryError("missing review body")
    return bool(body.strip())


def _comment(node: Any, time_field: str) -> Comment:
    author = node["author"]
    return Comment(_login(author), _text(node["url"]), utc_time(_text(node[time_field])), by_bot=_is_bot(author))


def _persons_last_word(resolved_thread: Any) -> tuple[Comment, ...]:
    latest = _latest_comment(resolved_thread)
    if latest["state"] == "PENDING" or _is_bot(latest["author"]):
        return ()
    reply, review = _comment(latest, "createdAt"), latest["pullRequestReview"]
    if review is None:
        return (reply,)
    return (replace(reply, at=max(reply.at, utc_time(_text(review["submittedAt"])))),)


def _unread_before(connection: Any, read: list[Comment]) -> datetime | None:
    truncated = connection["pageInfo"]["hasPreviousPage"]
    if not isinstance(truncated, bool):
        raise QueryError("invalid comment page")
    return min(comment.at for comment in read) if truncated else None


def _comments(conversation: Any, reviews: Any) -> tuple[tuple[Comment, ...], datetime | None]:
    posted = [_comment(node, "createdAt") for node in _nodes(conversation)]
    submitted = [node for node in _nodes(reviews) if _text(node["state"]) != "PENDING"]
    reviewed = [_comment(node, "submittedAt") for node in submitted]
    written = [comment for comment, node in zip(reviewed, submitted) if _has_text(node["body"])]
    unread = [time for time in (_unread_before(conversation, posted), _unread_before(reviews, reviewed)) if time]
    return (*posted, *written), max(unread, default=None)


class ReviewFacts(NamedTuple):
    author: str | None
    approvals: tuple[Approval, ...]
    unresolved_threads: tuple[Thread, ...]
    comments: tuple[Comment, ...]
    comments_read_from: datetime | None


def _review_facts(number: int, repo: str, run: Runner) -> ReviewFacts:
    owner, name = repo.split("/", 1)
    args = [
        "api", "graphql", "-f", f"query={REVIEW_QUERY}", "-f", f"owner={owner}",
        "-f", f"repo={name}", "-F", f"number={number}",
    ]
    seen = set()
    cursor = None
    unresolved = []
    replies: list[Comment] = []
    while True:
        fields = ["-f", f"cursor={cursor}"] if cursor else []
        result = _json(run([*args, *fields], OK), "gh api graphql")
        if not isinstance(result, dict) or result.get("errors"):
            raise QueryError("incomplete review thread response")
        try:
            pull = result["data"]["repository"]["pullRequest"]
            page = pull["reviewThreads"]
            nodes, info = page["nodes"], page["pageInfo"]
            if not isinstance(nodes, list) or not isinstance(info["hasNextPage"], bool):
                raise QueryError("invalid review thread page")
            for node in nodes:
                if node["isResolved"] is True:
                    replies.extend(_persons_last_word(node))
                    continue
                if node["isResolved"] is not False:
                    raise QueryError("missing review thread status")
                unresolved.append(_thread(node))
            if not info["hasNextPage"]:
                comments, comments_read_from = _comments(pull["comments"], pull["reviews"])
                return ReviewFacts(
                    _login(pull["author"]),
                    _approvals(pull["latestOpinionatedReviews"]),
                    tuple(unresolved),
                    (*comments, *replies),
                    comments_read_from,
                )
            cursor = info["endCursor"]
        except (KeyError, TypeError, AttributeError, ValueError) as exc:
            raise QueryError("malformed review thread response") from exc
        if not isinstance(cursor, str) or not cursor or cursor in seen:
            raise QueryError("review thread pagination did not advance")
        seen.add(cursor)


def read_snapshot(number: int, repo: str, run: Runner = gh) -> Snapshot:
    if len(repo.split("/")) != 2 or not all(repo.split("/")):
        raise QueryError("expected repository in owner/name form")
    pr = _json(run(["pr", "view", str(number), "--repo", repo, "--json", PR_FIELDS], OK), "gh pr view")
    if not isinstance(pr, dict) or pr.get("number") != number or pr.get("state") not in ("OPEN", "MERGED", "CLOSED"):
        raise QueryError(f"gh pr view returned incomplete data for #{number}")
    if not isinstance(pr.get("isDraft"), bool):
        raise QueryError(f"gh pr view returned no draft state for #{number}")
    output = run(["pr", "checks", str(number), "--repo", repo, "--json", "name,bucket,link"], CHECKS_OK)
    checks = _json(output, "gh pr checks") if output.strip() else []
    buckets = ("pass", "skipping", "fail", "cancel", "pending")
    if not isinstance(checks, list) or any(
        not isinstance(item, dict) or item.get("bucket") not in buckets for item in checks
    ):
        raise QueryError("invalid check status")
    review = _review_facts(number, repo, run)
    return Snapshot(
        number=int(pr["number"]),
        state=str(pr.get("state") or ""),
        is_draft=pr["isDraft"],
        mergeable=str(pr.get("mergeable") or "UNKNOWN"),
        merge_state=str(pr.get("mergeStateStatus") or "UNKNOWN"),
        review_decision=pr.get("reviewDecision") or None,
        head_sha=str(pr.get("headRefOid") or ""),
        changed_lines=int(pr.get("additions") or 0) + int(pr.get("deletions") or 0),
        reviewer_requested=bool(pr.get("reviewRequests") or pr.get("latestReviews")),
        checks=tuple(
            Check(name=str(item.get("name") or ""), bucket=str(item.get("bucket") or ""), link=str(item.get("link") or ""))
            for item in checks
        ),
        **review._asdict(),
    )
