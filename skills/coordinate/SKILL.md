---
name: coordinate
description: "Dispatch per-role agents through a playbook, maintain resumable state and an append-only decision ledger, and report at phase boundaries. Use when a slice plan exists or a run needs a state transition."
---

# coordinate

Own state, dispatch and evidence. The coordinator never edits product code or performs a
worker's job. Assign code to its tier owner and QA to a background `qa-verifier` lane.

## Host paths

Resolve these once at startup.

| Host | State root | Worktree root | Recurring monitor |
|---|---|---|---|
| Claude Code | `.claude/state/` | `.claude/worktrees/` | self-paced `/loop` (see Monitor) |
| Codex | `.codex/vistack/state/` | `.codex/vistack/worktrees/` | the host's recurring-task or background equivalent, or one `scripts/watch-pr.py` process |

Below, `<state-root>` and `<worktree-root>` mean the resolved paths. Do not mix roots in
one run. A run resumes only on the host that created it.

## Startup invariant

Establish exactly one live monitor before dispatching a slice or reviewing a PR. A persisted
`monitor.status: active` value is only a claim. Verify the current owner and live mechanism.
If either is missing, start one monitor and record it. If verification fails, record a
blocker and do not dispatch.

## Monitor

- Host-tracked work wakes on completion. Set one fallback heartbeat 20 to 30 minutes out
  for missing events. Apply the stall rule then.
- For external state, poll about every 5 minutes during CI or preview builds and every
  20 to 30 minutes for reviewers.
- On Claude Code use self-paced `/loop /vistack:vistack babysit <slug>` with those intervals.
  Fall back to `/loop 10m /vistack:vistack babysit <slug>`. A headless session waits for completion
  events itself and records `monitor.mechanism` as `headless-session`.

Read PRs once per pass with
`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/watch-pr.py" --pr <n,…> --approval-check <name> --final-review-check <name> --status-only`.
This form exits 0, or 7 when the read fails, so take each PR's own `exit_code` and `kind` from
the output. The gate names come from the state file's `review_gates`. Leave a flag out only
where its value is `null`, because without it an unmet review gate reads as failing CI. This
form and the long-running one both take `--comments-seen <pr>=<time>,…`, one pair per PR from
its `review.comments_seen_at` (`skills/coordinate/references/state-file.md`). For a PR without
a pair the watcher only counts people's comments, so one is never reported as work and never
ends a wait. On the first pass over an open PR, read every comment, handle or list it, and set
the mark. The watcher only reads GitHub.

The long-running watcher is the same command with `--interval <s> --timeout <s>` in place of
`--status-only`. Its exit wakes the coordinator. Use it, and record it as the mechanism, when
the host lacks a recurring monitor or when every PR left waits only on an approval. It goes on
only while every PR is `waiting` or `awaiting-approval`, so pass it only those, and drop one
that is merged, held, or `merge-ready`. Always pass `--timeout`, because a wait on a misnamed
approval check may never end without one. Never run two monitors or watchers.

| `exit_code` | Meaning |
|---|---|
| 0 | Nothing to repair. Read `kind`. |
| 2 / 3 / 4 | Conflicts / unresolved review threads, or a person's comment after the PR's mark, a reply in a resolved thread included / failing checks |
| 5 / 6 | Timeout / changes requested, closed, `BEHIND`, or `BLOCKED` |
| 7 / 8 / 64 | Query failure / a ready PR with no reviewer requested, only when no approval check is named / invalid arguments |

| `kind`, read per PR, never only the combined one | Next, by the gates in `skills/pr-to-merge/SKILL.md` |
|---|---|
| `draft-clean` | The draft has nothing open. Check gate 4. |
| `waiting` | Checks or the merge state are still computing, or the approval check is not reported yet. Read `details`. |
| `awaiting-approval` | Only the approval is outstanding. When `details` says `no reviewer requested yet`, finish gate 4 first, unless the repository's approval check requests reviewers itself. Gate 6, then Waiting on a person. |
| `final-review-due` | Only the final review is left: its check has not passed, is still running, or is not reported yet, because it may appear only when the review starts. If one runs, start no second one, and restart the watcher only when it ends. Otherwise gate 7. |
| `merge-ready` | Read any `bot comment` in `details`, then gate 8. |
| `merged` | After the human merges. |
| `blocked` | Act on its `exit_code`. |
| `timeout` | Read each PR's `kind` first. Start the watcher again only when every one is still `waiting` or `awaiting-approval`. |

A person's thread whose last comment is the PR author's reply is reported as awaiting the
reviewer and does not block. `details` names the commit each stale approval is on: record the
oldest as `approved_head` and apply After a late push. A skipped gate check counts as passed.
`bot comment: <login> <url>` never blocks and wakes nobody, so read those in each round too.
The watcher also skips the PR author's comments, so while a PR's `comments_awaiting` is not
empty, each pass reads this account's newer comments on it and takes off the URLs they answer.
`comments before <time> were not read` means the list was cut: read those by hand, then move
the PR's mark.

`details` says `not found` for a gate name that matches no check. With a misspelled name the
real check is read as CI, so the PR shows exit 4 when it fails and `waiting` while it is
pending, and a misspelled approval name keeps it at `waiting` for good once it passes. So on
`not found`, before triaging or waiting, compare the name with the PR's checks, and correct
`review_gates` when one of them is clearly the gate. Only when none is, the check has not
appeared yet, which for the final review is normal until gate 7 runs. When `final_review_head`
is already this head, the name is wrong: correct it, and do not run the review again.

On exit 6, `BEHIND` means the tier owner merges the base branch in first. `BLOCKED` means the
host refuses the merge for a reason nothing else explains, such as conversations it requires
resolved. The run never resolves a person's thread, so record `awaiting: answer` and wait on
that person. When no thread explains it, a required check may not have registered yet: look
again on the next pass, and only if it is still blocked record `awaiting: hold` and tell the
operator. Requested changes keep exit 6 until that reviewer looks again, and their answer shows
only in `details`. So on any `blocked` PR read `details` for comments and threads too.

On pause, or when every slice is at an end under Exit, stop the monitor, set `monitor.status`
to `stopped`, and record terminal state. Reclaim on pickup.

## Setup, once per run

1. Derive a stable slug from the issue and a short kebab descriptor.
2. Ensure `<state-root>` and `<worktree-root>` are git-ignored in the consuming repository.
   Do not commit run bookkeeping.
3. Confirm `git remote -v` stays inside the consuming project's approved repositories.
4. Write the initial state file and open the ledger before dispatch.
5. Record the objective, finish condition, unchanged behavior, host, monitor mechanism,
   permissions, and escape hatch, preserving unknown keys in an existing state file. Record
   the request verbatim as `request`. If the router enhanced it, also record `request_enhanced`
   and append a `prompt-enhanced` row. Pickup reuses the recorded text.
6. Run the glossary check (`skills/understanding-with-docs/references/glossary-check.md`) and
   record its result as `glossary` in the state file; every brief's context names it.

## State file

`<state-root>/<slug>.json` is the resume point. Update it on every transition. Its fields are
additive to the existing schema, so pickup reads older runs. `phase` is one of `planned`,
`dispatched`, `implementing`, `pr-open`, `qa`, `audit`, `merge-ready`, `blocked`, or `paused`.
The full example, the `qa` lane fields, the `review` gate fields, and the `monitor` fields are
in `skills/coordinate/references/state-file.md`; read it at Setup.

## Ledger

`<state-root>/<slug>.tsv` is append-only and keeps the existing seven columns:

```text
ts	phase	slice	decision	reason	evidence	result
```

Log every decision and transition, including skips (`step-skipped`), attempts, dispatches,
QA supersessions, side fixes, deviations, pilots, escalations, advisor calls, triage,
monitor restarts, reconciliation, verification and reports. Use the vocabulary in
`docs/guide/ledger-format.md`. Point to a path, URL, SHA, output or artifact.

## Dispatch rules

- For a requested second opinion or one that could change a disputed design or blocker,
  see `skills/coordinate/references/peer-consultation.md`. Ownership and checks stay fixed.
- Assign one owner, worktree and branch per slice. Route even unnamed steps. Tier owners handle
  code, tests and contracts. Use `unblocker` for blockers, `agent-designer` for agents,
  `report-writer` for pages, `pr-author` for PR text and replies, `qa-verifier` for QA evidence
  and `crash-hunter` for crash evidence, known list and replays.
- Write only the state file, ledger, session record, lane `otp.txt` and
  `<state-root>/maintenance/dropped.jsonl` (maintenance step 8), and under
  `skills/pr-to-merge/SKILL.md` start the final review and remove the run's own merged
  worktree. On Codex adopt the owning role before other writes per the router's Host adapter.

- Dispatch each slice to its tier's owner: mechanical work (repetitive edits, basic
  utilities, unit tests, a change that follows a named pattern) to `implementer`, complex
  work (a changed data shape or public contract, a boundary crossing, concurrency, auth,
  money, a measured hot path, or no pattern to follow) to `senior-implementer`.
  The planner sets the tier. Where no planner ran, call `tier-selection`
  (`skills/laya-decision/SKILL.md`) with the original request, the named pattern, and the
  analyst's tier flags, or the blast radius the playbook recorded. An unclear tier is
  complex. A `tier-mismatch` report re-dispatches the same slice, worktree, and branch to
  `senior-implementer`; record `tier-escalated`.
- Before dispatch call `model-selection` with role, original request, brief,
  `estimated_changed_lines`, writable files, acceptance criteria, pattern, tier flags and
  `retries`. Increment retries first after a stall or failure. On Codex skip this call.
  For a sharp change (`outputs.changed`), pass `outputs.dispatch_model` and
  `outputs.dispatch_effort` as `model` and `effort`. Decide split answers yourself.
  Omit both overrides when unchanged, uncertain or unavailable to keep agent defaults.
  Record the actual model in the slice and the model, effort and decision id in the
  `dispatched` reason.
- Use the Boundaries table in `skills/laya-decision/SKILL.md` once per decision. Reuse
  the planner's `decomposition` id for the same plan. Call it if missing or the plan changed.
  Check `dispatch-readiness` before each `dispatched` row and `runtime-progress` per monitor pass.
  For more than three file pointers, rank up to nine described candidates via `file-selection`
  and `outputs.ranking`. Keep required pointers even if unranked.
- Before merge-ready call `verification` with a distinct evidence ref per criterion and
  command output captured after the last commit. An `escalate` needs human judgment.
  Recheck the governing rule on `hold`, `block` or `request-evidence`. A failed call never
  supplies evidence or blocks dispatch.

- Run the advisor `plan` checkpoint before the first wave and the `done` checkpoint before a PR
  goes ready for review (`skills/advisor/SKILL.md`). Record `advisor-consulted` or
  `advisor-unavailable`.
- Before each wave, the worktree directory count must equal the in-flight slice count, or
  dispatch stops. A QA lane is not a slice and is not counted.
- Read the conflict matrix before every wave. Shared files serialize. Disjoint slices may
  run in parallel.
- The glossary files and any ADR have one owning slice per run; other slices report term
  changes to it (`skills/understanding-with-docs/references/glossary-check.md`, In a run).
- A wave or queue of five or more lanes dispatches one pilot lane first. Fan out after the
  pilot's first side effect (a commit, captured artifact, or check delta) proves the brief,
  and record `pilot-passed`. A pilot that fails gets its brief fixed before any other lane
  starts, so a brief defect costs one lane instead of the wave.
- Write a standalone brief in two parts per `skills/guard-the-context-window/SKILL.md`.
  Keep the header identical for the role. Include role, the absolute plugin root that contract
  paths resolve against, forbidden actions, stop rules and report format. Append only this
  slice's goal, allowed and excluded files, `file:line` context, checks, exact commands and
  timebox. Reuse plan fields. Use `skills/prompt-enhancer/SKILL.md` only for restructuring.
- A worker reports once, in the shape its agent file gives under Outputs or Exit criteria. It
  adds **Decisions** (choice and reason) and **Open questions** (including unverified checks)
  when it has any and that shape allows more. Keep full logs at their paths. Read them and log
  decisions before dispatching dependent work. Pass on only relevant changes and evidence pointers.
- Drain each completion in Transition order, then dispatch eligible work.
- No commit, artifact, check delta or report by the expected runtime means a stall.
  Route to `unblock` or replace the lane after the playbook limit. If two iterations produce
  side effects without moving the predicate, stop for flattened returns and choose another
  approach.
- After serializing the same pair on the same file twice, re-cut via `slice-plan`.
- A finished slice raises its PR immediately. Never batch.
- Every PR opens as a draft with one concern and at most 500 changed lines excluding lockfiles
  and generated files. Every step after that is `skills/pr-to-merge/SKILL.md`.
- No owner, coordinator, or monitor merges a PR. Merging a PR is FENCE 3.

## QA lanes

Dispatch QA, screenshots, and reproduction videos to a background `qa-verifier` lane.
Before planning or dispatching browser evidence, load
`skills/coordinate/references/qa-lanes.md`. It owns the one-lane-per-head rule,
preview readiness, evidence isolation, credentials, and host launch instructions.

## Transition order

For every phase transition, write in this order.

1. State file.
2. Ledger row.
3. Session comment, or a host-local equivalent when the host has no issue-comment surface.

Reconcile before acting after a restart. Compare state with worktrees, branches, PRs,
comments, and live agent status. Record each divergence as `decision: reconciled`.

## Reporting

Report per the router's Final report. Do not narrate tool calls or ask for confirmation
outside the four fences.

## Exit

Stop when every slice is at one of these ends.

- `merge-ready`: it passed every gate in `skills/pr-to-merge/SKILL.md`.
- `merge-ready` with the PR held as a draft, by the operator or by the router's Merge boundary:
  its playbook's checks and the advisor `done` checkpoint passed. Report it as a held draft,
  never as ready to merge.
- The one gate the operator asked for is done (that skill, Grant). Its `phase` is `paused`,
  because the rest needs their word.
- Waiting on a person (that skill), only in a run its host cannot wake, such as a headless or
  scheduled one. Any other run is not at an end: it waits as that section says and goes on when
  the person acts.
- Fenced.

At exit, a pause, or a fence, and when only a person is left to act, release a held shared
environment and delete every `auth.json` under `<state-root>/qa/<slug>/`; it is a session
credential. When the router's Final report rule applies, render the run report
(`skills/html-report/SKILL.md`) before the advisor `done` checkpoint and refresh it at exit.
The coordinator records `report-rendered` with the page path, and `report-published` with the
artifact URL once published. Report the PR set, evidence per PR, ledger path, run report path,
monitor status, and open work. Never merge.
