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
`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/watch-pr.py" --pr <n,…> --status-only`.
Alternatively use one long-running watcher with `--interval <s> --timeout <s>` in place of
`--status-only`. Its exit wakes the coordinator. Record it as the mechanism when the host
lacks one. Never run two monitors or watchers. The watcher only reads GitHub.

| Exit | Meaning |
|---|---|
| 0 | Merge-ready or merged in watch mode. In status-only mode read the verdict. |
| 2 / 3 / 4 | Conflicts / unresolved review threads / failing checks |
| 5 / 6 | Timeout / changes requested or closed |
| 7 / 8 / 64 | Query failure / no reviewer / invalid arguments |

On pause or when every slice is merge-ready or fenced, stop the monitor, set
`monitor.status` to `stopped`, record terminal state and follow Exit. Reclaim on pickup.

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

`<state-root>/<slug>.json` is the resume point. Update it on every transition. Its fields
are additive to the existing schema, so pickup reads older runs. `phase` is one of
`planned`, `dispatched`, `implementing`, `pr-open`, `qa`, `audit`, `merge-ready`, `blocked`,
or `paused`. The full example, the `qa` lane fields, and the `monitor` fields are in
`skills/coordinate/references/state-file.md`; read it at Setup.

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
- Assign one owner, worktree and branch per slice. Route even unnamed steps. Tier owners
  handle code, tests and contracts. Use `unblocker` for blockers, `agent-designer` for agents,
  `report-writer` for pages, `pr-author` for PR text, `qa-verifier` for QA evidence and
  `crash-hunter` for crash evidence, known list and replays.
- Write only the state file, ledger, session record, lane `otp.txt` and
  `<state-root>/maintenance/dropped.jsonl` (maintenance step 8). On Codex adopt the owning
  role before other writes per the router's Host adapter.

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

- Run the advisor `plan` checkpoint before the first wave and the `done` checkpoint before
  reporting merge-ready (`skills/advisor/SKILL.md`). Record `advisor-consulted` or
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
- Every PR is one concern, at most 500 changed lines excluding lockfiles and generated
  files, assigned to the configured reviewers, and left as a draft.
- No owner, coordinator, or monitor merges. Merging is FENCE 3.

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

Stop when every slice is merge-ready or a fence is reached. At exit, a pause, or a fence,
delete every `auth.json` under `<state-root>/qa/<slug>/`; it is a session credential.
When the router's Final report rule applies, render the run report
(`skills/html-report/SKILL.md`) before the advisor `done` checkpoint and refresh it at exit.
The coordinator records `report-rendered` with the page path, and `report-published` with
the artifact URL once published. Report the PR set, evidence per PR, ledger path, run report
path, monitor status, and open work. Leave every PR a draft. Never merge.
