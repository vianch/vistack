"""Read pull-request facts through the gh CLI. The only I/O in the package."""

from __future__ import annotations

import json
import subprocess
from typing import Any, Callable, Sequence

from .policy import Check, Snapshot, Thread


Runner = Callable[[Sequence[str], frozenset[int]], str]

PR_FIELDS = ",".join(
    (
        "number",
        "url",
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
THREADS_QUERY = """query($owner: String!, $repo: String!, $number: Int!, $cursor: String) {
  repository(owner: $owner, name: $repo) {
    pullRequest(number: $number) {
      reviewThreads(first: 100, after: $cursor) {
        pageInfo { hasNextPage endCursor }
        nodes {
          isResolved
          comments(first: 1) { nodes { author { login } body path line } }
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


def _unresolved_threads(number: int, repo: str, run: Runner) -> tuple[Thread, ...]:
    owner, name = repo.split("/", 1)
    args = [
        "api", "graphql", "-f", f"query={THREADS_QUERY}", "-f", f"owner={owner}",
        "-f", f"repo={name}", "-F", f"number={number}",
    ]
    seen = set()
    cursor = None
    unresolved = []
    while True:
        fields = ["-f", f"cursor={cursor}"] if cursor else []
        result = _json(run([*args, *fields], OK), "gh api graphql")
        if not isinstance(result, dict) or result.get("errors"):
            raise QueryError("incomplete review thread response")
        try:
            page = result["data"]["repository"]["pullRequest"]["reviewThreads"]
            nodes, info = page["nodes"], page["pageInfo"]
            if not isinstance(nodes, list) or not isinstance(info["hasNextPage"], bool):
                raise QueryError("invalid review thread page")
            for node in nodes:
                if node["isResolved"] is True:
                    continue
                if node["isResolved"] is not False:
                    raise QueryError("missing review thread status")
                comments = (node.get("comments") or {}).get("nodes") or [{}]
                first = comments[0] or {}
                unresolved.append(Thread(
                    path=str(first.get("path") or ""),
                    line=first.get("line"),
                    author=str((first.get("author") or {}).get("login") or "unknown"),
                    body=str(first.get("body") or "")[:200],
                ))
            if not info["hasNextPage"]:
                return tuple(unresolved)
            cursor = info["endCursor"]
        except (KeyError, TypeError, AttributeError) as exc:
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
    output = run(["pr", "checks", str(number), "--repo", repo, "--json", "name,bucket,link"], CHECKS_OK)
    checks = _json(output, "gh pr checks") if output.strip() else []
    buckets = ("pass", "skipping", "fail", "cancel", "pending")
    if not isinstance(checks, list) or any(
        not isinstance(item, dict) or item.get("bucket") not in buckets for item in checks
    ):
        raise QueryError("invalid check status")
    return Snapshot(
        number=int(pr["number"]),
        url=str(pr.get("url") or ""),
        state=str(pr.get("state") or ""),
        is_draft=bool(pr.get("isDraft")),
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
        unresolved_threads=_unresolved_threads(number, repo, run),
    )
