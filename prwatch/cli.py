"""Watch one PR or a PR set until the run has something to do, or the watch times out.

Output is NDJSON: one line when any PR's verdict changes, and a final `verdict` line. The
process exit code is the final verdict's exit code, so a host can wake on process exit.
The watcher never writes to GitHub and never merges.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime
import json
import sys
import time
from typing import Callable, TextIO

from .github import QueryError, read_snapshot, resolve_repo
from .policy import (
    EXIT_QUERY_FAILURE,
    EXIT_TIMEOUT,
    EXIT_USAGE,
    Gates,
    Snapshot,
    Verdict,
    classify,
    combine,
    utc_time,
    watch_ends,
)


BACKOFF_CAP_S = 300


def backoff(interval: int, failures: int) -> int:
    """Seconds to wait after the nth consecutive query failure."""
    return min(max(interval, 60) * 2 ** (failures - 1), BACKOFF_CAP_S)


def _pr_number(value: str) -> int:
    text = value.strip().lstrip("#")
    if not text.isdigit():
        raise argparse.ArgumentTypeError(f"not a PR number: {value!r}")
    return int(text)


def _pr_numbers(value: str) -> list[int]:
    return [_pr_number(part) for part in value.split(",")]


def _comment_marks(value: str) -> dict[int, datetime]:
    marks: dict[int, datetime] = {}
    for pair in value.split(","):
        pr, _, time_text = pair.partition("=")
        number = _pr_number(pr)
        if number in marks:
            raise argparse.ArgumentTypeError(f"PR {number} has two times")
        try:
            marks[number] = utc_time(time_text.strip()).replace(microsecond=0)
        except ValueError as exc:
            raise argparse.ArgumentTypeError(f"not <pr>=<ISO-8601 UTC time>: {pair!r}") from exc
    return marks


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        self.print_usage(sys.stderr)
        self.exit(EXIT_USAGE, f"watch-pr: {message}\n")


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="watch-pr", description=__doc__.splitlines()[0])
    parser.add_argument("--pr", required=True, type=_pr_numbers, help="PR number or comma-separated set, e.g. 12,#13")
    parser.add_argument("--repo", help="owner/name; defaults to the working directory's repository")
    parser.add_argument("--interval", type=int, default=60, help="seconds between polls")
    parser.add_argument("--timeout", type=int, default=0, help="overall deadline in seconds; 0 disables it")
    parser.add_argument("--max-query-errors", type=int, default=5, help="consecutive query failures before exit 7")
    parser.add_argument("--approval-check", help="exact name of the check that stays red until approvals are in")
    parser.add_argument("--final-review-check", help="exact name of the check that wants the last independent review")
    parser.add_argument(
        "--comments-seen",
        type=_comment_marks,
        default={},
        help="<pr>=<ISO-8601 UTC time>, comma-separated; a person's comment on that PR at or after its time blocks",
    )
    parser.add_argument("--status-only", action="store_true", help="read once and print; exit 0, or 7 if the read fails")
    return parser


def _emit(out: TextIO, event: str, overall: Verdict, verdicts: list[Verdict]) -> None:
    record = {"event": event, "overall": asdict(overall), "prs": [asdict(item) for item in verdicts]}
    out.write(json.dumps(record, sort_keys=True) + "\n")
    out.flush()


def main(
    argv: list[str] | None = None,
    *,
    read: Callable[[int], Snapshot] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    out: TextIO = sys.stdout,
) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    unwatched = sorted(set(args.comments_seen) - set(args.pr))
    if unwatched:
        parser.error(f"argument --comments-seen: not in --pr: {', '.join(map(str, unwatched))}")
    gates = Gates(approval=args.approval_check, final_review=args.final_review_check)
    if read is None:
        try:
            repo = args.repo or resolve_repo()
        except QueryError as exc:
            out.write(json.dumps({"event": "query-error", "error": str(exc)}) + "\n")
            return EXIT_QUERY_FAILURE

        def read(number: int) -> Snapshot:
            return read_snapshot(number, repo)

    started = clock()
    failures = 0
    last_seen: list[tuple[str, str]] = []
    verdicts: list[Verdict] = []
    while True:
        try:
            verdicts = [classify(read(number), gates, args.comments_seen.get(number)) for number in args.pr]
        except QueryError as exc:
            failures += 1
            out.write(json.dumps({"event": "query-error", "error": str(exc), "failures": failures}) + "\n")
            if args.status_only or failures >= args.max_query_errors:
                return EXIT_QUERY_FAILURE
            pause = backoff(args.interval, failures)
        else:
            failures = 0
            overall = combine(verdicts)
            if args.status_only:
                _emit(out, "verdict", overall, verdicts)
                return 0
            if watch_ends(verdicts):
                _emit(out, "verdict", overall, verdicts)
                return overall.exit_code
            seen = [(item.kind, item.reason) for item in verdicts]
            if seen != last_seen:
                _emit(out, "progress", overall, verdicts)
                last_seen = seen
            pause = args.interval
        if args.timeout:
            time_left = args.timeout - (clock() - started)
            if time_left <= 0:
                timed_out = Verdict(0, "timeout", f"no final verdict within {args.timeout}s", EXIT_TIMEOUT)
                _emit(out, "verdict", timed_out, verdicts)
                return EXIT_TIMEOUT
            pause = min(pause, time_left)
        sleep(pause)
