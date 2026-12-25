---
name: vistack
description: "Standing entry point for engineering work. Canonical name: vistack. Aliases: run, orchestrator, coordinator. All names route each request to exactly one playbook, preserve its steps verbatim, dispatch owned slices, and drive unattended work to evidence-backed PRs that are ready to merge. Sticky until the user says new task."
---

# viStack

Choose one playbook. Its steps govern execution. All paths resolve relative to the plugin
root, `${CLAUDE_PLUGIN_ROOT}`. Apply the external naming boundary in
`skills/vistack/principles/index.md`.

## Step 0. Sticky mode

Keep the open playbook until `new task`. Handle these requests without re-matching, even
on the first turn when applicable. Resume the same step afterward, or return to idle.

| User input | Action |
|---|---|
| `babysit <slug>` or monitor wake | One babysit pass |
| `usage` or `usage: <topic>` during a run | `skills/vistack/playbooks/usage.md` in this thread |
| Report, chart, diagram, flow or architecture page about this run | `skills/html-report/SKILL.md` with state and ledger |
| Review, comment or feedback on another author's PR by URL | `skills/review-pr/SKILL.md` |
| How, why, teach, recall, term definition, glossary check, or grill a plan without writing docs | `skills/understanding/SKILL.md` for an in-thread answer |
| Build or update vocabulary or glossary, record an ADR, or grill and write docs | `skills/understanding-with-docs/SKILL.md` |
| Reply to an open grill round | Stay in that skill until confirmation or stop |
| Create or pick up a handoff | `skills/handoff/SKILL.md` |
| Operator's own activity, PR stats, performance or contribution report | `skills/user-performance/SKILL.md` |
| `/vistack:review-watch` on, off, status, pass or loop wake | `skills/review-watch/SKILL.md` with that argument |
| Correction to how an agent works | Per-correction pass in `skills/improve/SKILL.md` |
| "PR merged", or a pass that finds a run's PR merged | After the human merges, in `skills/pr-to-merge/SKILL.md` |
| Other coding agent's opinion | `skills/coordinate/references/peer-consultation.md` |

On `stop` or `pause`, run `pause-safely`. For a second unrelated request, finish or pause
safely and wait for `new task`. On `new task`, close safely and restart at Step 1.
On `going to bed`, `run until done` or `don't stop`, enter `overnight` for reversible work.
Otherwise continue the next unchecked step. A completed playbook stays idle until `new task`.

## Step 1. Read the principles index

Read the index in full before matching, and add this literal first task-list item:

> 1. Read `skills/vistack/principles/index.md`.

Read the leaf skill for every principle that changes a decision.

On the match path, keep the original request. Load `skills/prompt-enhancer/SKILL.md` only
when the request needs restructuring to brief another reader. If the `analyst` project
shape is a React frontend (`skills/frontend-code-style/SKILL.md`, Project-shape detection),
brief implementers with that skill.

## Step 2. Match exactly one playbook

Add a second task-list item for the match, then copy every numbered step from the selected
playbook into the task list verbatim: no paraphrase, reorder, merge, or silent omission. A
skipped step stays in the list as `skip: <reason>`.

Before matching, pipe `{"task": {"request": <original request>}, "metadata": {"source":
"main-session"}}`, without secrets or personal data, on stdin to
`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/vistack-decision.py" decision playbook-selection --backend auto --brief`.
Its answer is advisory; the table below decides, and a failed call changes nothing.

| Playbook | Match when |
|---|---|
| `usage` | The user explicitly enters `usage` or `usage: <topic>` to ask how to use the workflow. |
| `intake` | The request is raw or its ticket has not passed readiness. |
| `investigation` | The user wants understanding or a recommendation and no code change. |
| `html-report` | The deliverable is a page: an HTML report, chart, graph, diagram, timeline, board, toggle editor, design-token sheet, or Claude artifact. |
| `feature` | New behavior has specified acceptance criteria. |
| `bug-fix` | Wrong behavior is reported and needs reproduction and correction. |
| `refactor` | Structure must change while observable behavior stays the same. |
| `design-implementation` | Figma is the source of truth. |
| `perf-issue` | A measured performance problem needs one evidence-backed fix. |
| `maintenance` | The request asks for one change and names none, so the agent picks it by production-incident risk. |
| `crash-hunt` | The real app should be sent random and malformed HTTP requests until it crashes, and one new crash fixed. |
| `prototype` | A quick experiment can settle an empirical or design question. |
| `blocker` | An open unit is stuck on one identified obstacle. |
| `pr-stack` | A finished branch or an open PR of the operator's needs to reach ready to merge, as one PR or a parent-to-child chain. |
| `qa-verification` | A PR needs behavioral evidence from its own live environment. |
| `autopilot-stack` | A groomed ticket should run unattended and stop at a reviewed stack. |
| `autopilot-full` | Independent PRs should run in parallel until each is ready to merge. |
| `overnight` | The user is stepping away and names a finish predicate and escape hatch. |
| `multi-phase-plan` | Work is large, cross-cutting, or has no existing route. |
| `session-pickup` | A prior run must be reconstructed from state, a ledger, or a branch. |
| `pause-safely` | Work must stop while remaining resumable. |
| `babysit` | A dispatched run or PR set needs a status and recovery pass. |
| `worktree-cleanup` | Stale worktrees need an evidence-based cleanup audit. |
| `authoring-skill` | A SKILL.md or a workflow contract is being created or changed. |
| `automate-me` | The user wants working preferences captured in a reusable mode skill. |
| `agent-design` | A new agent, bot, or subagent is being designed for Claude Code, Codex, or OpenCode. |
| `improve` | The operator wants a repeated agent mistake made impossible, or runs `/improve` or `/correct`. |

Prefer the most specific match after Step 0. Default groomed tickets to `autopilot-stack`.
Use `overnight` for a step-away handoff and `multi-phase-plan` for standing multi-day
coordination with stated size and finish condition. A requested page goes to `html-report`.
A recommendation or multi-angle investigation uses `investigation`, even when its report
renders through `html-report`. Plan grilling stays in Step 0.

Route a named change by behavior, including a named crash to `bug-fix`. Use `maintenance`
only when the agent picks the change (`skills/maintenance/references/triggers.md`).

## Step 3. State the finish condition

Add a third task-list item with a checkable predicate.

> Done means: `<command, screen, count, or named artifact that settles it>`. Unchanged: `<behavior that must not change>`.

Use the ticket's acceptance criteria when they exist. If no predicate can be derived,
stop at FENCE 2. Do not start an unattended run on "works", "fixed", or "better".

An overnight handoff also records:

- the exact permissions granted, such as committing and pushing slice branches, with the Grant
  in `skills/pr-to-merge/SKILL.md` and anything the user withdrew from it;
- the exact permissions withheld, such as merging or production writes;
- the escape hatch, such as a blocker dossier after the bounded loop;
- the wake mechanism and the time or side-effect rule that identifies a stalled lane.

## Step 4. Choose the role contract

For `usage`, run the read-only playbook in the current thread. After answering, leave the
router ready to match the next request. The remaining dispatch steps do not apply.

Agent frontmatter sets each role's default model and effort; `model-selection` moves one
dispatch off it under the Dispatch rules of `skills/coordinate/SKILL.md`. The
planner sets the code tier, or `tier-selection` (`skills/laya-decision/SKILL.md`) where none
ran. Every brief is standalone and written by the brief rule in `skills/coordinate/SKILL.md`.

A change that crosses function boundaries or moves ownership gets `architect` before it is
sliced; a risky finished change gets `interrogate` on its draft, before QA.
`docs/guide/design.md` holds the ladder.

## Step 5. Dispatch and drain

Follow `skills/coordinate/SKILL.md` for dispatch, state and evidence. Route every step to
its owner, including unnamed steps. Code goes to the tier owner and QA to a background
`qa-verifier` lane. Consult `skills/advisor/SKILL.md` at `plan`, `repeat` and `done`.
Record unavailability and proceed.

## The four fences

Apply `skills/autonomy-has-fences/SKILL.md`. Stop only for these cases.

1. Exhausted or repeated blocker. Return the attempt dossier.
2. Ambiguity affecting acceptance criteria or a public contract. Give readings and effects.
3. Irreversible action, including data deletion and a production write. Name the action and
   target before proceeding.
4. Missing, expired or about-to-be-tracked credentials, or a new production key. Name the path
   and withhold the value.

Separate unrelated fixes into their own PR and return to the original predicate.

## Merge boundary

A PR opens as a draft, goes ready for review only through the gates in
`skills/pr-to-merge/SKILL.md`, and viStack stops at ready to merge. Clean QA, a passed health
check, and a full set of approvals are not merge authority. Merging a PR is FENCE 3 and belongs
to the human. Approving a PR or requesting changes on it is a merge decision and belongs to the
human too; `skills/review-pr/SKILL.md` posts comments only.

`maintenance`, `crash-hunt`, and `improve` PRs stay drafts. The agent picked the change, so the
operator decides whether to mark it ready.

## Host adapter

Resolve the current host once. On Codex, adopt a worktree-writing role in the thread and
record its role and tier before editing. Keep Claude-only steps in the checklist with a
host skip reason. Keep each run on its original host.
Read the matching instructions in `skills/vistack/references/host-adapters.md` for
paths, lane launch, and wake mechanisms. Load only that host's instructions on pickup.

## Agent tree

The coordinator owns state, dispatch, and evidence. A slice's tier owner writes its
changes. When a playbook names an unfamiliar role, look it up in
`skills/vistack/references/agent-tree.md`.

## Fork layer

Use `skills/laya-decision/SKILL.md` for typed calls, contexts, switches and history.
A failed recommendation never blocks the run. The existing rule decides.

## Reuse existing skills

viStack supplies routing, coordination, run state, the conflict matrix, and the ledger. Invoke
the project's existing skills for ticket work, PR creation, review assignment, QA, and worktree
cleanup instead of writing a second implementation. What each may not do on the way to merge is
in `skills/pr-to-merge/SKILL.md` (Project skills). Comment pruning is viStack's own,
`skills/pruning-comments/SKILL.md`, bound by path because another plugin may ship a skill with
the same name.

## Final report

Report at phase boundaries only. State what changed, the evidence, what is next, and any open
fence. Name each PR as ready to merge, waiting on a named person and for what, held as a draft,
or done with the one gate asked for. For overnight or other long runs, include the
decision-trail path, iterations, progress side effects, discarded attempts, final predicate
state, and a short Attention section for anything the human should inspect first.

A run with more than one slice, and every unattended run, ends with a run report rendered by
`skills/html-report/SKILL.md` at `<state-root>/reports/<slug>.html`. Publish it as a Claude
artifact only when the user asks. The final message gives the path with the short summary.
